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

import pandas as pd
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from .. import __version__
from ..blocked import (
    BLOCK_END,
    BLOCK_START,
    MESSAGE,
    block_active,
    live_allowed,
    touches_block,
)
from ..config import Settings, get_settings
from ..data.binance import BinanceClient
from ..data.dev_partition import DEV_CUTOFF, dev_path, load_dev_candles, validate_dev_candles
from ..data.schema import INTERVAL_MS, interval_ms
from ..models.artifact import list_artifacts, load_artifact, predict_latest
from ..paper.ledger import Ledger
from ..papersim.manual import ManualStore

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
    # Só a partição autorizada (fechamento < 2025-12-01) é lida. data/raw nunca é aberto pela API.
    DEV_INTERVALS = ("15m",)

    def _blocked() -> None:
        if block_active():
            raise HTTPException(423, MESSAGE)

    def _report_blocked(r: dict) -> bool:
        d = r.get("data", {})
        return block_active() and touches_block(d.get("first"), d.get("last"))

    def _dev(interval: str):
        if interval not in DEV_INTERVALS:
            raise HTTPException(404, f"Intervalo {interval} não existe na partição autorizada (só 15m).")
        try:
            return load_dev_candles(s.data_dir, s.symbol, interval)
        except FileNotFoundError as exc:
            raise HTTPException(404, "Partição autorizada ausente em data/dev (ver docs/PREREG_E3_1H.md, correção 1).") from exc

    manual = ManualStore(s.manual_db_path)
    app.state.manual = manual

    @lru_cache(maxsize=1)
    def ledger() -> Ledger:
        return Ledger(s.db_path)

    def _interval(iv: str) -> str:
        if iv not in INTERVAL_MS:
            raise HTTPException(400, f"Intervalo inválido: {iv}")
        return iv

    @app.get("/api/health")
    def health() -> dict:
        return {
            "status": "ok", "version": __version__, "real_orders": False,
            "blocked_period": {"start": BLOCK_START.isoformat(), "end_exclusive": BLOCK_END.isoformat(),
                               "active": block_active(), "data_cutoff": DEV_CUTOFF.isoformat(),
                               "live_display_released": live_allowed()},
        }

    @app.get("/api/data/series")
    def series() -> list[dict]:
        out = []
        for iv in DEV_INTERVALS:
            meta_path = dev_path(s.data_dir, s.symbol, iv).with_suffix(".meta.json")
            if meta_path.exists():
                out.append({**json.loads(meta_path.read_text(encoding="utf-8")), "partition": "dev"})
        return out

    @app.get("/api/data/quality")
    def quality(interval: str = "15m") -> dict:
        _interval(interval)
        df = _dev(interval)
        rep = validate_dev_candles(df, interval)
        return {"partition": "dev", "cutoff": DEV_CUTOFF.isoformat(),
                "report": {k: v for k, v in rep.items() if not k.endswith("_times")}}

    @app.get("/api/candles")
    def candles(
        interval: str = "15m",
        limit: int = Query(500, ge=1, le=5000),
        end: int | None = Query(None, description="open_time máximo exclusivo, segundos UTC"),
    ) -> list[dict]:
        """Reprodução histórica: candles da partição autorizada (fechamento < 2025-12-01)."""
        _interval(interval)
        df = _dev(interval)
        if end is not None:
            df = df[df["open_time"] < pd.Timestamp(end, unit="s", tz="UTC")]
        df = df.tail(limit)
        return [
            {"time": int(r.open_time.timestamp()), "open": r.open, "high": r.high, "low": r.low,
             "close": r.close, "volume": r.volume, "valid": bool(r.valid)}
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
            if _report_blocked(r):
                out.append({"id": r["id"], "created_at_utc": r["created_at_utc"], "interval": r["config"]["interval"],
                            "horizon": r["config"]["horizon"], "blocked": True, "notes": MESSAGE, "models": []})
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
        r = json.loads(p.read_text(encoding="utf-8"))
        if _report_blocked(r):
            raise HTTPException(423, MESSAGE)
        return r

    @app.get("/api/models")
    def models() -> list[dict]:
        out = []
        for m in list_artifacts(s.models_dir):
            m["blocked"] = block_active() and touches_block(m.get("train_start"), m.get("train_end"))
            out.append(m)
        return out

    @app.post("/api/predict/latest", dependencies=[Depends(require_client_header)])
    def predict(model_id: str) -> dict:
        # Consulta candles atuais: só se a exibição ao vivo estiver liberada (desvio D1 do E4).
        if not live_allowed():
            raise HTTPException(423, MESSAGE)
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
            pred = predict_latest(art, df)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        # guarda a previsão servida (somente inserção) para a simulação manual de entrada
        return {**pred, "prediction_id": manual.record_prediction(pred), "recorded_in_ledger": False}

    @app.get("/api/predict/extremes")
    def predict_extremes(interval: str = Query("5m", pattern="^5m$")) -> dict:
        """Extremos do candle em andamento (modelo EXPERIMENTAL do E6). Features só com candles fechados."""
        import joblib

        from ..research.e6_live import latest_extremes, predict_extremes_live

        if not live_allowed():
            raise HTTPException(423, MESSAGE)
        path = latest_extremes(s.models_dir, interval)
        if path is None:
            raise HTTPException(404, f"Nenhum modelo de extremos de {interval} treinado.")
        bundle = joblib.load(path)
        step = interval_ms(interval)
        with BinanceClient(s.binance_rest_url) as client:
            now = client.server_time_ms()
            start = now - 40 * 24 * 3600 * 1000  # ~40 dias: janela sazonal de 28 dias + 7 dias + aquecimento
            df = client.fetch_closed_klines(s.symbol, interval, start - start % step)
            cur_open_ms, cur_open = client.current_open(s.symbol, interval)
        try:
            out = predict_extremes_live(bundle, df, cur_open)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        if out["decision_time"] != pd.Timestamp(cur_open_ms, unit="ms", tz="UTC").isoformat():
            raise HTTPException(409, "O último candle fechado não precede o candle em andamento; tente de novo em alguns segundos.")
        return out

    @app.get("/api/paper/predictions")
    def paper_predictions(limit: int = Query(200, ge=1, le=5000), model_id: str | None = None) -> list[dict]:
        _blocked()  # o ledger é gravado com candles atuais (período bloqueado)
        return ledger().rows(limit, model_id)

    @app.get("/api/paper/summary")
    def paper_summary(starting_capital: float = Query(10_000.0, gt=0)) -> dict:
        _blocked()
        lg = ledger()
        return {"models": lg.summary(starting_capital), "chain": lg.verify_chain()}

    from .manual import build_router as build_manual_router  # simulação manual de entrada
    from .sim import build_router  # paper trading com dinheiro fictício

    app.include_router(build_router(s, require_client_header))
    app.include_router(build_manual_router(s, manual, require_client_header, lambda: BinanceClient(s.binance_rest_url)))
    return app


app = create_app()
