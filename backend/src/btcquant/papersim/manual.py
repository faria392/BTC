"""Simulação manual de entrada vinculada a uma previsão ("Prever agora" → "Simular entrada").

Contrato (versão ``manual-entry-v1``):
- Toda previsão servida por ``/api/predict/latest`` é guardada aqui (somente inserção) e recebe um ``prediction_id``.
  A previsão foi feita na **abertura** do candle (com candles já fechados); ela não é refeita para o tempo restante.
- **Timeframe-base** vem da previsão (5m ou 15m; horizonte de 1 candle). Estatísticas de timeframes diferentes não se misturam.
- **Entrada:** o primeiro negócio da Binance com horário >= instante do clique (relógio do servidor da Binance).
  O candle-alvo é o candle do timeframe-base que contém essa entrada; a saída é o **fechamento desse candle**. Uma
  entrada às 14:07 num candle de 15m que fecha às 14:15 dura 8 minutos: só o movimento depois da entrada conta.
- **Escopo:** a previsão disponível é a do candle em andamento, feita na abertura dele. A simulação cobre só o
  **restante** desse candle; não é uma previsão do próximo candle completo (que só existe na abertura dele).
- **Saída:** preço de fechamento do candle-alvo (aproximação de execução), lido só quando o candle está fechado.
  Sem candle fechado → "aguardando dados"; nada é inventado.
- **Compra spot, sem alavancagem.** Previsão de alta → "compra simulada", com retorno bruto e líquido.
  Previsão de baixa → "acompanhamento": registra o acerto da direção, sem resultado financeiro (não existe venda a descoberto).
- **Custos (convenção de docs/PAPER_TRADING.md):** taxa ``f`` e slippage ``s`` por lado, multiplicativos:
  ``líquido = (saída·(1−s)·(1−f)) / (entrada·(1+s)) · (1−f) − 1``; custo considerado = bruto − líquido.
- Direção observada no intervalo simulado: alta se saída > entrada, baixa se saída < entrada, empate se iguais.
- Uma simulação por previsão (chave única): clicar de novo devolve a mesma simulação. Resultados ficam numa tabela à
  parte; previsões e entradas nunca são alteradas (triggers).
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

from ..data.schema import INTERVAL_MS

PROFILES = ("nenhum", "conservador", "equilibrado", "agressivo")  # rótulos experimentais; não alteram a entrada
VERSION = "manual-entry-v2"  # v2: timeframe-base variável (5m ou 15m); v1 era só 15m
SCOPE = "restante do candle em andamento"
FEE_BPS = 10.0
SLIPPAGE_BPS = 1.5

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS served_predictions (
    id INTEGER PRIMARY KEY AUTOINCREMENT, served_at_utc TEXT NOT NULL, model_id TEXT NOT NULL,
    decision_time TEXT NOT NULL, exit_time TEXT NOT NULL, payload_json TEXT NOT NULL,
    UNIQUE (model_id, decision_time)
);
CREATE TABLE IF NOT EXISTS manual_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT, prediction_id INTEGER NOT NULL UNIQUE REFERENCES served_predictions(id),
    version TEXT NOT NULL, kind TEXT NOT NULL CHECK (kind IN ('compra', 'acompanhamento')),
    click_ms INTEGER NOT NULL, entry_ms INTEGER NOT NULL, entry_price REAL NOT NULL,
    target_open_ms INTEGER NOT NULL, exit_ms INTEGER NOT NULL, predicted_direction TEXT NOT NULL,
    model_decision TEXT NOT NULL, fee_bps REAL NOT NULL, slippage_bps REAL NOT NULL, created_at_utc TEXT NOT NULL,
    interval TEXT NOT NULL DEFAULT '15m', scope TEXT NOT NULL DEFAULT 'restante do candle em andamento',
    profile TEXT NOT NULL DEFAULT 'nenhum'
);
CREATE TABLE IF NOT EXISTS manual_results (
    entry_id INTEGER PRIMARY KEY REFERENCES manual_entries(id), resolved_at_utc TEXT NOT NULL,
    exit_price REAL NOT NULL, observed_direction TEXT NOT NULL, hit TEXT NOT NULL,
    gross REAL, net REAL, costs REAL
);
"""
TRIGGERS = "".join(
    f"CREATE TRIGGER IF NOT EXISTS {t}_no_update BEFORE UPDATE ON {t} BEGIN SELECT RAISE(ABORT, '{t}: somente inserção'); END;"
    f"CREATE TRIGGER IF NOT EXISTS {t}_no_delete BEFORE DELETE ON {t} BEGIN SELECT RAISE(ABORT, '{t}: somente inserção'); END;"
    for t in ("served_predictions", "manual_entries", "manual_results")
)


class ManualError(ValueError):
    pass


def _iso_ms(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, UTC).isoformat()


def _ms(iso: str) -> int:
    return int(datetime.fromisoformat(iso).timestamp() * 1000)


def net_return(entry: float, exit_: float, fee_bps: float = FEE_BPS, slippage_bps: float = SLIPPAGE_BPS) -> tuple[float, float, float]:
    """(bruto, líquido, custos) de uma compra spot na entrada e venda na saída, convenção multiplicativa."""
    f, s = fee_bps / 1e4, slippage_bps / 1e4
    gross = exit_ / entry - 1
    net = (exit_ * (1 - s) * (1 - f)) / (entry * (1 + s)) * (1 - f) - 1
    return gross, net, gross - net


def outcome(kind: str, predicted: str, entry: float, exit_: float, fee_bps: float, slippage_bps: float) -> dict:
    observed = "alta" if exit_ > entry else "baixa" if exit_ < entry else "empate"
    hit = "empate" if observed == "empate" else ("acerto" if observed == predicted else "erro")
    res = {"exit_price": exit_, "observed_direction": observed, "hit": hit, "gross": None, "net": None, "costs": None}
    if kind == "compra":
        res["gross"], res["net"], res["costs"] = net_return(entry, exit_, fee_bps, slippage_bps)
    return res


class ManualStore:
    def __init__(self, path: Path | str):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(SCHEMA + TRIGGERS)
        cols = {r["name"] for r in self._conn.execute("PRAGMA table_info(manual_entries)")}
        for col, ddl in (("interval", "TEXT NOT NULL DEFAULT '15m'"),
                         ("scope", "TEXT NOT NULL DEFAULT 'restante do candle em andamento'"),
                         ("profile", "TEXT NOT NULL DEFAULT 'nenhum'")):
            if col not in cols:  # migração de bancos v1 (só 15m); ALTER não altera linhas existentes
                self._conn.execute(f"ALTER TABLE manual_entries ADD COLUMN {col} {ddl}")
        self._lock = threading.Lock()

    def close(self) -> None:
        self._conn.close()

    # --------------------------------------------------------------------------------------- previsões
    def record_prediction(self, pred: dict) -> int:
        """Guarda a previsão servida (a primeira versão vence) e devolve seu id."""
        payload = {k: v for k, v in pred.items() if k != "prediction_id"}
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT OR IGNORE INTO served_predictions (served_at_utc, model_id, decision_time, exit_time, payload_json) "
                "VALUES (?,?,?,?,?)",
                (datetime.now(UTC).isoformat(timespec="seconds"), pred["model_id"], pred["decision_time"], pred["exit_time"],
                 json.dumps(payload, default=float)),
            )
            row = self._conn.execute("SELECT id FROM served_predictions WHERE model_id = ? AND decision_time = ?",
                                     (pred["model_id"], pred["decision_time"])).fetchone()
        return int(row["id"])

    def prediction(self, pid: int) -> dict:
        row = self._conn.execute("SELECT * FROM served_predictions WHERE id = ?", (pid,)).fetchone()
        if row is None:
            raise ManualError("Previsão não encontrada: clique em “Prever agora” de novo.")
        return {"id": row["id"], **json.loads(row["payload_json"])}

    # ----------------------------------------------------------------------------------------- entrada
    def enter(self, pid: int, client, symbol: str, wait_s: float = 5.0, profile: str = "nenhum") -> dict:
        """Registra a entrada (idempotente por previsão). ``profile``: rótulo experimental, não altera a entrada."""
        if profile not in PROFILES:
            raise ManualError(f"Perfil desconhecido: {profile}")
        existing = self._conn.execute("SELECT id FROM manual_entries WHERE prediction_id = ?", (pid,)).fetchone()
        if existing:
            return self.entry(int(existing["id"]))
        pred = self.prediction(pid)
        click = client.server_time_ms()
        decision_ms, horizon_end = _ms(pred["decision_time"]), _ms(pred["exit_time"])
        if click >= horizon_end:
            raise ManualError("Previsão expirada: o horizonte dela já terminou. Clique em “Prever agora”.")
        if click < decision_ms:
            raise ManualError("Relógio inconsistente: clique antes do início do candle previsto.")
        trade, deadline = None, time.monotonic() + wait_s
        while trade is None and time.monotonic() < deadline:
            trade = client.first_trade_after(symbol, click)
            if trade is None:
                time.sleep(0.5)
        if trade is None:
            raise ManualError("Sem negócio na Binance logo após o clique. Tente de novo.")
        entry_ms, entry_px = trade
        interval = str(pred.get("interval", "15m"))
        if interval not in INTERVAL_MS:
            raise ManualError(f"Timeframe desconhecido na previsão: {interval}")
        step = INTERVAL_MS[interval]
        target_open = entry_ms - entry_ms % step
        exit_ms = target_open + step
        if exit_ms > horizon_end:
            raise ManualError("A entrada caiu depois do horizonte da previsão. Clique em “Prever agora”.")
        predicted = "alta" if float(pred["p_up"]) >= 0.5 else "baixa"
        kind = "compra" if predicted == "alta" else "acompanhamento"
        with self._lock:
            try:
                with self._conn:
                    cur = self._conn.execute(
                        "INSERT INTO manual_entries (prediction_id, version, kind, click_ms, entry_ms, entry_price, target_open_ms,"
                        " exit_ms, predicted_direction, model_decision, fee_bps, slippage_bps, created_at_utc, interval, scope, profile)"
                        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (pid, VERSION, kind, click, entry_ms, entry_px, target_open, exit_ms, predicted, pred["decision"],
                         FEE_BPS, SLIPPAGE_BPS, datetime.now(UTC).isoformat(timespec="seconds"), interval, SCOPE, profile))
                    eid = int(cur.lastrowid)
            except sqlite3.IntegrityError:  # clique simultâneo: a outra requisição já gravou
                eid = int(self._conn.execute("SELECT id FROM manual_entries WHERE prediction_id = ?", (pid,)).fetchone()["id"])
        return self.entry(eid)

    # ---------------------------------------------------------------------------------------- resultado
    def resolve_pending(self, client, symbol: str, now_ms: int) -> int:
        """Fecha as simulações cujo candle-alvo terminou e já tem candle fechado. Devolve quantas fechou."""
        rows = self._conn.execute(
            "SELECT e.* FROM manual_entries e LEFT JOIN manual_results r ON r.entry_id = e.id "
            "WHERE r.entry_id IS NULL AND e.exit_ms <= ?", (now_ms,)).fetchall()
        done = 0
        for e in rows:
            k = client.closed_kline(symbol, e["interval"], e["target_open_ms"])
            if k is None:
                continue  # aguardando dados
            res = outcome(e["kind"], e["predicted_direction"], e["entry_price"], k["close"], e["fee_bps"], e["slippage_bps"])
            with self._lock:
                try:
                    with self._conn:
                        self._conn.execute(
                            "INSERT INTO manual_results VALUES (?,?,?,?,?,?,?,?)",
                            (e["id"], datetime.now(UTC).isoformat(timespec="seconds"), res["exit_price"],
                             res["observed_direction"], res["hit"], res["gross"], res["net"], res["costs"]))
                    done += 1
                except sqlite3.IntegrityError:
                    pass  # resolvida em paralelo
        return done

    # ----------------------------------------------------------------------------------------- leitura
    def _row(self, r: sqlite3.Row, now_ms: int | None = None) -> dict:
        d = dict(r)
        pred = json.loads(d.pop("payload_json"))
        resolved = d.get("resolved_at_utc") is not None
        if resolved:
            status = "encerrada"
        elif now_ms is not None and now_ms < d["exit_ms"]:
            status = "em andamento"
        else:
            status = "aguardando dados"
        return {
            "id": d["id"], "status": status, "kind": d["kind"], "version": d["version"],
            "interval": d["interval"], "horizon_candles": int(pred.get("horizon", 1)), "scope": d["scope"], "profile": d["profile"],
            "next_full_candle_prediction_at": _iso_ms(d["exit_ms"]),
            "entry_time": _iso_ms(d["entry_ms"]), "click_time": _iso_ms(d["click_ms"]), "entry_price": d["entry_price"],
            "target_open": _iso_ms(d["target_open_ms"]), "exit_time": _iso_ms(d["exit_ms"]),
            "duration_s": (d["exit_ms"] - d["entry_ms"]) / 1000,
            "predicted_direction": d["predicted_direction"], "model_decision": d["model_decision"],
            "fee_bps": d["fee_bps"], "slippage_bps": d["slippage_bps"],
            "prediction": {"id": d["prediction_id"], "model_id": pred["model_id"], "model_name": pred.get("model_name"),
                           "made_at": pred["decision_time"], "p_up": pred["p_up"], "mu": pred.get("mu"),
                           "decision": pred["decision"], "made_at_candle_open": True},
            "result": None if not resolved else {
                "exit_price": d["exit_price"], "observed_direction": d["observed_direction"], "hit": d["hit"],
                "gross": d["gross"], "net": d["net"], "costs": d["costs"], "resolved_at": d["resolved_at_utc"]},
        }

    _SELECT = ("SELECT e.*, p.payload_json, r.resolved_at_utc, r.exit_price, r.observed_direction, r.hit, r.gross, r.net, r.costs "
               "FROM manual_entries e JOIN served_predictions p ON p.id = e.prediction_id "
               "LEFT JOIN manual_results r ON r.entry_id = e.id")

    def entry(self, eid: int, now_ms: int | None = None) -> dict:
        row = self._conn.execute(self._SELECT + " WHERE e.id = ?", (eid,)).fetchone()
        return self._row(row, now_ms if now_ms is not None else int(time.time() * 1000))

    def entries(self, now_ms: int, limit: int = 500, interval: str | None = None, model_id: str | None = None,
                profile: str | None = None) -> list[dict]:
        q, args, where = self._SELECT, [], []
        if interval:
            where.append("e.interval = ?")
            args.append(interval)
        if model_id:
            where.append("p.model_id = ?")
            args.append(model_id)
        if profile:
            where.append("e.profile = ?")
            args.append(profile)
        if where:
            q += " WHERE " + " AND ".join(where)
        q += " ORDER BY e.id DESC LIMIT ?"
        return [self._row(r, now_ms) for r in self._conn.execute(q, (*args, limit))]

    def summary(self, now_ms: int, interval: str | None = None, model_id: str | None = None, profile: str | None = None) -> dict:
        """Denominadores explícitos. Médias são por simulação; nunca soma de percentuais como carteira."""
        es = self.entries(now_ms, limit=100_000, interval=interval, model_id=model_id, profile=profile)
        closed = [e for e in es if e["status"] == "encerrada"]
        hits = sum(e["result"]["hit"] == "acerto" for e in closed)
        misses = sum(e["result"]["hit"] == "erro" for e in closed)
        ties = sum(e["result"]["hit"] == "empate" for e in closed)
        buys = [e for e in closed if e["kind"] == "compra"]
        nets = [e["result"]["net"] for e in buys]
        return {
            "total": len(es), "closed": len(closed), "pending": len(es) - len(closed),
            "in_progress": sum(e["status"] == "em andamento" for e in es),
            "awaiting_data": sum(e["status"] == "aguardando dados" for e in es),
            "hits": hits, "misses": misses, "ties": ties,
            "hit_rate": hits / (hits + misses) if hits + misses else None,  # empates fora do denominador
            "buys_closed": len(buys), "buys_net_positive": sum(n > 0 for n in nets),
            "mean_net_per_buy": sum(nets) / len(nets) if nets else None,
            "mean_gross_per_buy": sum(e["result"]["gross"] for e in buys) / len(buys) if buys else None,
            "tracking_closed": len(closed) - len(buys),
        }


def groups(store: ManualStore, now_ms: int, interval: str | None) -> list[dict]:
    """Resumo por (modelo, perfil) dentro de um timeframe: estatísticas nunca se misturam."""
    rows = store._conn.execute(
        "SELECT DISTINCT p.model_id, e.profile FROM manual_entries e JOIN served_predictions p ON p.id = e.prediction_id"
        + (" WHERE e.interval = ?" if interval else ""), (interval,) if interval else ()).fetchall()
    return [{"model_id": r["model_id"], "profile": r["profile"],
             "summary": store.summary(now_ms, interval, r["model_id"], r["profile"])} for r in rows]
