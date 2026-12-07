"""API HTTP (FastAPI). Somente leitura + cálculo de previsão; nenhuma ordem real.

Escuta em 127.0.0.1 por padrão e aceita CORS só das origens configuradas,
corrigindo o servidor da v5, que aceitava POSTs de qualquer página aberta no
navegador e treinava modelos com payloads de até 30 MB.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from .. import __version__
from ..config import Settings, get_settings
from ..data.binance import BinanceClient
from ..data.ingest import SOURCE
from ..data.quality import quality_report
from ..data.schema import INTERVAL_MS, interval_ms
from ..data.store import CandleStore, SeriesKey
from ..models.artifact import list_artifacts, load_artifact, predict_latest
from ..paper.ledger import Ledger

REPORT_ID = re.compile(r"^[0-9A-Za-z_\-]+$")
CLIENT_HEADER = "X-BQL-Client"


def require_client_header(x_bql_client: str | None = Header(default=None)) -> None:
    """Exige um cabeçalho próprio em POST.

    CORS sozinho não impede que outro site *dispare* um POST "simples" (ele só impede
    a leitura da resposta). Um cabeçalho customizado obriga o navegador a fazer
    preflight, que é negado para origens fora de BTCQ_CORS_ORIGINS.
    """
    if x_bql_client != "1":
        raise HTTPException(403, f"Cabeçalho {CLIENT_HEADER}: 1 obrigatório")


def create_app(settings: Settings | None = None) -> FastAPI:
    s = settings or get_settings()
    app = FastAPI(title="Bitcoin Quant Lab API", version=__version__)
    app.add_middleware(
        CORSMiddleware, allow_origins=list(s.cors_origins), allow_methods=["GET", "POST"], allow_headers=[CLIENT_HEADER]
    )
    store = CandleStore(s.raw_dir)

    @lru_cache(maxsize=1)
    def ledger() -> Ledger:
        return Ledger(s.db_path)

    def _interval(iv: str) -> str:
        if iv not in INTERVAL_MS:
            raise HTTPException(400, f"Intervalo inválido: {iv}")
        return iv

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok", "version": __version__, "real_orders": False}

    @app.get("/api/data/series")
    def series() -> list[dict]:
        out = []
        for iv in INTERVAL_MS:
            meta = store.meta(SeriesKey(SOURCE, s.symbol, iv))
            if meta:
                out.append(meta)
        return out

    @app.get("/api/data/quality")
    def quality(interval: str = "15m") -> dict:
        key = SeriesKey(SOURCE, s.symbol, _interval(interval))
        if not store.exists(key):
            raise HTTPException(404, "Série não baixada. Rode: btcquant fetch --interval " + interval)
        return {"meta": store.meta(key), "report": quality_report(store.load(key), interval)}

    @app.get("/api/candles")
    def candles(interval: str = "15m", limit: int = Query(500, ge=1, le=5000)) -> list[dict]:
        key = SeriesKey(SOURCE, s.symbol, _interval(interval))
        if not store.exists(key):
            raise HTTPException(404, "Série não baixada")
        df = store.load(key).tail(limit)
        return [
            {"time": int(r.open_time.timestamp()), "open": r.open, "high": r.high, "low": r.low,
             "close": r.close, "volume": r.volume}
            for r in df.itertuples()
        ]

    @app.get("/api/experiments")
    def experiments() -> list[dict]:
        out = []
        if not s.reports_dir.exists():
            return out
        for p in sorted(s.reports_dir.glob("*/report.json"), reverse=True):
            try:
                r = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            prof = r["config"]["primary_cost_profile"]
            out.append({
                "id": r["id"], "created_at_utc": r["created_at_utc"], "interval": r["config"]["interval"],
                "horizon": r["config"]["horizon"], "oos_start": r["data"]["oos_start"], "oos_end": r["data"]["oos_end"],
                "holdout_evaluated": r.get("holdout_evaluated", False), "notes": r["config"].get("notes", ""),
                "models": [{"model": m["model"], "auc": m["classification"]["roc_auc"],
                            "expectancy_net": m["by_cost"][prof]["expectancy_net"],
                            "total_return_net": m["by_cost"][prof]["total_return_net"]} for m in r["models"]],
            })
        return out

    @app.get("/api/experiments/{report_id}")
    def experiment(report_id: str) -> dict:
        if not REPORT_ID.match(report_id):
            raise HTTPException(400, "id inválido")
        p = s.reports_dir / report_id / "report.json"
        if not p.exists():
            raise HTTPException(404, "Relatório não encontrado")
        return json.loads(p.read_text(encoding="utf-8"))

    @app.get("/api/models")
    def models() -> list[dict]:
        return list_artifacts(s.models_dir)

    @app.post("/api/predict/latest", dependencies=[Depends(require_client_header)])
    def predict(model_id: str) -> dict:
        if not REPORT_ID.match(model_id):
            raise HTTPException(400, "id inválido")
        path = s.models_dir / f"{model_id}.joblib"
        if not path.exists():
            raise HTTPException(404, "Modelo não encontrado")
        art = load_artifact(Path(path))
        step = interval_ms(art.spec.interval)
        with BinanceClient(s.binance_rest_url) as client:
            now = client.server_time_ms()
            start = now - 1500 * step
            df = client.fetch_closed_klines(s.symbol, art.spec.interval, start - start % step)
        try:
            return {**predict_latest(art, df), "recorded_in_ledger": False}
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/paper/predictions")
    def paper_predictions(limit: int = Query(200, ge=1, le=5000), model_id: str | None = None) -> list[dict]:
        return ledger().rows(limit, model_id)

    @app.get("/api/paper/summary")
    def paper_summary(starting_capital: float = Query(10_000.0, gt=0)) -> dict:
        lg = ledger()
        return {"models": lg.summary(starting_capital), "chain": lg.verify_chain()}

    return app


app = create_app()
