"""Ledger de paper trading: append-only, com cadeia de hashes.

Garantias contra reescrita retroativa:
1. Triggers SQLite abortam qualquer UPDATE ou DELETE em ``predictions`` e ``outcomes``.
2. Cada linha guarda ``row_hash = sha256(prev_hash || conteúdo canônico)``.
   ``verify_chain()`` detecta edição feita por fora do SQLite (ex.: editor de banco
   que remova os triggers).
3. Uma previsão só é aceita se for registrada até ``max_delay`` depois do início da
   janela de entrada; resultados só podem ser registrados depois do fim da janela.

Diferente da v5 (localStorage do navegador, apagável por um botão), o histórico
aqui é persistente e auditável. Para "recomeçar", crie um novo arquivo de banco;
o antigo continua sendo evidência.
"""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS predictions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at_utc TEXT NOT NULL,
    model_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    interval TEXT NOT NULL,
    horizon INTEGER NOT NULL,
    decision_time_utc TEXT NOT NULL,
    exit_time_utc TEXT NOT NULL,
    entry_price REAL NOT NULL,
    p_up REAL NOT NULL,
    mu REAL NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('long', 'short', 'flat')),
    cost_round_trip REAL NOT NULL,
    reason TEXT NOT NULL,
    features_json TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    row_hash TEXT NOT NULL UNIQUE,
    UNIQUE (model_id, symbol, interval, horizon, decision_time_utc)
);
CREATE TABLE IF NOT EXISTS outcomes (
    prediction_id INTEGER PRIMARY KEY REFERENCES predictions(id),
    settled_at_utc TEXT NOT NULL,
    exit_price REAL NOT NULL,
    realized_logret REAL NOT NULL,
    gross_return REAL NOT NULL,
    net_return REAL NOT NULL,
    prev_hash TEXT NOT NULL,
    row_hash TEXT NOT NULL UNIQUE
);
CREATE TRIGGER IF NOT EXISTS predictions_no_update BEFORE UPDATE ON predictions
BEGIN SELECT RAISE(ABORT, 'ledger append-only: UPDATE proibido'); END;
CREATE TRIGGER IF NOT EXISTS predictions_no_delete BEFORE DELETE ON predictions
BEGIN SELECT RAISE(ABORT, 'ledger append-only: DELETE proibido'); END;
CREATE TRIGGER IF NOT EXISTS outcomes_no_update BEFORE UPDATE ON outcomes
BEGIN SELECT RAISE(ABORT, 'ledger append-only: UPDATE proibido'); END;
CREATE TRIGGER IF NOT EXISTS outcomes_no_delete BEFORE DELETE ON outcomes
BEGIN SELECT RAISE(ABORT, 'ledger append-only: DELETE proibido'); END;
"""

GENESIS = "0" * 64
PRED_FIELDS = [
    "created_at_utc", "model_id", "symbol", "interval", "horizon", "decision_time_utc", "exit_time_utc",
    "entry_price", "p_up", "mu", "decision", "cost_round_trip", "reason", "features_json",
]
OUT_FIELDS = ["prediction_id", "settled_at_utc", "exit_price", "realized_logret", "gross_return", "net_return"]


class LedgerError(ValueError):
    pass


def _hash(prev: str, payload: dict) -> str:
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256((prev + body).encode()).hexdigest()


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat(timespec="seconds")


@dataclass(frozen=True)
class PredictionIn:
    model_id: str
    symbol: str
    interval: str
    horizon: int
    decision_time: datetime  # fechamento do candle t = início da janela de entrada
    exit_time: datetime
    entry_price: float  # cotação real observada no momento do registro
    p_up: float
    mu: float
    decision: str
    cost_round_trip: float
    reason: str
    features: dict


class Ledger:
    def __init__(self, path: Path | str, max_delay: timedelta = timedelta(seconds=120)):
        self.path = str(path)
        self.max_delay = max_delay
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(SCHEMA)

    def close(self) -> None:
        self._conn.close()

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        with self._conn:
            yield self._conn

    def _last_hash(self, table: str) -> str:
        row = self._conn.execute(f"SELECT row_hash FROM {table} ORDER BY rowid DESC LIMIT 1").fetchone()
        return row["row_hash"] if row else GENESIS

    # ------------------------------------------------------------------ write
    def record_prediction(self, pred: PredictionIn, now: datetime | None = None) -> int:
        now = now or datetime.now(UTC)
        if now > pred.decision_time + self.max_delay:
            raise LedgerError(
                f"Previsão atrasada: registrada {now - pred.decision_time} após o início da janela"
            )
        if now < pred.decision_time - timedelta(seconds=5):
            raise LedgerError("Previsão antes do fechamento do candle de decisão: features incompletas")
        if pred.exit_time <= pred.decision_time:
            raise LedgerError("exit_time deve ser posterior a decision_time")
        if not (0 <= pred.p_up <= 1) or not math.isfinite(pred.mu) or pred.entry_price <= 0:
            raise LedgerError("Valores de previsão inválidos")
        payload = {
            "created_at_utc": _iso(now),
            "model_id": pred.model_id,
            "symbol": pred.symbol,
            "interval": pred.interval,
            "horizon": int(pred.horizon),
            "decision_time_utc": _iso(pred.decision_time),
            "exit_time_utc": _iso(pred.exit_time),
            "entry_price": float(pred.entry_price),
            "p_up": float(pred.p_up),
            "mu": float(pred.mu),
            "decision": pred.decision,
            "cost_round_trip": float(pred.cost_round_trip),
            "reason": pred.reason,
            "features_json": json.dumps(pred.features, sort_keys=True, default=float),
        }
        with self._tx() as c:
            prev = self._last_hash("predictions")
            row_hash = _hash(prev, payload)
            try:
                cur = c.execute(
                    f"INSERT INTO predictions ({','.join(PRED_FIELDS)}, prev_hash, row_hash) "
                    f"VALUES ({','.join('?' * len(PRED_FIELDS))}, ?, ?)",
                    [payload[k] for k in PRED_FIELDS] + [prev, row_hash],
                )
            except sqlite3.IntegrityError as exc:
                raise LedgerError(f"Previsão duplicada para esse candle/modelo: {exc}") from exc
            return int(cur.lastrowid)

    def record_outcome(self, prediction_id: int, exit_price: float, now: datetime | None = None) -> dict:
        now = now or datetime.now(UTC)
        p = self._conn.execute("SELECT * FROM predictions WHERE id = ?", (prediction_id,)).fetchone()
        if p is None:
            raise LedgerError(f"Previsão {prediction_id} inexistente")
        if now < datetime.fromisoformat(p["exit_time_utc"]):
            raise LedgerError("Janela da previsão ainda não terminou")
        if exit_price <= 0:
            raise LedgerError("Preço de saída inválido")
        realized = math.log(exit_price / p["entry_price"])
        side = {"long": 1, "short": -1, "flat": 0}[p["decision"]]
        gross = side * (exit_price / p["entry_price"] - 1)
        net = gross - (p["cost_round_trip"] if side else 0.0)
        payload = {
            "prediction_id": prediction_id,
            "settled_at_utc": _iso(now),
            "exit_price": float(exit_price),
            "realized_logret": realized,
            "gross_return": gross,
            "net_return": net,
        }
        with self._tx() as c:
            prev = self._last_hash("outcomes")
            row_hash = _hash(prev, payload)
            try:
                c.execute(
                    f"INSERT INTO outcomes ({','.join(OUT_FIELDS)}, prev_hash, row_hash) "
                    f"VALUES ({','.join('?' * len(OUT_FIELDS))}, ?, ?)",
                    [payload[k] for k in OUT_FIELDS] + [prev, row_hash],
                )
            except sqlite3.IntegrityError as exc:
                raise LedgerError(f"Resultado já registrado para {prediction_id}") from exc
        return payload

    # ------------------------------------------------------------------- read
    def pending(self, now: datetime | None = None) -> list[sqlite3.Row]:
        now = now or datetime.now(UTC)
        return self._conn.execute(
            "SELECT p.* FROM predictions p LEFT JOIN outcomes o ON o.prediction_id = p.id "
            "WHERE o.prediction_id IS NULL AND p.exit_time_utc <= ? ORDER BY p.id",
            (_iso(now),),
        ).fetchall()

    def rows(self, limit: int = 200, model_id: str | None = None) -> list[dict]:
        q = (
            "SELECT p.*, o.settled_at_utc, o.exit_price, o.realized_logret, o.gross_return, o.net_return "
            "FROM predictions p LEFT JOIN outcomes o ON o.prediction_id = p.id "
        )
        args: list = []
        if model_id:
            q += "WHERE p.model_id = ? "
            args.append(model_id)
        q += "ORDER BY p.id DESC LIMIT ?"
        args.append(limit)
        return [dict(r) for r in self._conn.execute(q, args).fetchall()]

    def verify_chain(self) -> dict:
        result = {}
        for table, fields in (("predictions", PRED_FIELDS), ("outcomes", OUT_FIELDS)):
            prev = GENESIS
            bad = None
            n = 0
            for r in self._conn.execute(f"SELECT * FROM {table} ORDER BY rowid"):
                n += 1
                payload = {k: r[k] for k in fields}
                if r["prev_hash"] != prev or _hash(prev, payload) != r["row_hash"]:
                    bad = n
                    break
                prev = r["row_hash"]
            result[table] = {"rows": n, "ok": bad is None, "first_bad_row": bad}
        result["ok"] = all(v["ok"] for v in result.values() if isinstance(v, dict))
        return result

    def summary(self, starting_capital: float = 10_000.0) -> dict:
        """Métricas prospectivas por modelo, derivadas (nada de saldo mutável)."""
        out: dict[str, dict] = {}
        rows = self._conn.execute(
            "SELECT p.model_id, p.decision, p.p_up, p.mu, o.realized_logret, o.net_return, o.gross_return, "
            "p.decision_time_utc FROM predictions p LEFT JOIN outcomes o ON o.prediction_id = p.id ORDER BY p.id"
        ).fetchall()
        for r in rows:
            m = out.setdefault(r["model_id"], {"predictions": 0, "settled": 0, "trades": 0, "hits_dir": 0,
                                               "net": [], "equity": [], "capital": starting_capital,
                                               "abs_err": []})
            m["predictions"] += 1
            if r["realized_logret"] is None:
                continue
            m["settled"] += 1
            m["hits_dir"] += int((r["p_up"] >= 0.5) == (r["realized_logret"] > 0))
            m["abs_err"].append(abs(r["mu"] - r["realized_logret"]))
            if r["decision"] != "flat":
                m["trades"] += 1
                m["net"].append(r["net_return"])
                m["capital"] *= 1 + r["net_return"]
                m["equity"].append({"t": r["decision_time_utc"], "capital": m["capital"]})
        final = {}
        for k, m in out.items():
            net = m["net"]
            final[k] = {
                "predictions": m["predictions"],
                "settled": m["settled"],
                "trades": m["trades"],
                "directional_accuracy": m["hits_dir"] / m["settled"] if m["settled"] else None,
                "mae_return": sum(m["abs_err"]) / len(m["abs_err"]) if m["abs_err"] else None,
                "expectancy_net": sum(net) / len(net) if net else None,
                "win_rate": sum(x > 0 for x in net) / len(net) if net else None,
                "starting_capital": starting_capital,
                "capital": m["capital"],
                "equity": m["equity"][-500:],
                "sample_warning": "amostra pequena: não conclusiva" if m["trades"] < 100 else None,
            }
        return final
