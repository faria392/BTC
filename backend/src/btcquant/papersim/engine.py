"""Motor de paper trading com dinheiro fictício: spot long/flat, sem alavancagem, uma posição por vez.

Regras de execução (fixas, gravadas em cada sessão como ``ENGINE_VERSION``):
- Um passo processa um candle de 15m ``i``. A decisão usa só candles ``< i`` (estimativa histórica B1b e política).
- **Entrada:** compra na abertura de ``i`` com slippage adverso: ``preço = open[i]·(1 + s)``. A taxa ``f`` sai do valor
  investido: ``qtd = valor·(1 − f) / preço``. O slippage inclui meio spread e latência (a abertura só é conhecida depois
  do primeiro negócio; a simulação não consegue entrar exatamente nela).
- **Saída:** venda na abertura do candle ``entrada + holding`` (o primeiro válido a partir dele):
  ``preço = open·(1 − s)``, ``recebido = qtd·preço·(1 − f)``. Encerrar a sessão vende no fechamento do último candle
  processado, com o mesmo custo.
- **Marcação:** patrimônio = caixa + qtd·close[i]. Resultado não realizado = qtd·close − custo da entrada (já inclui
  a taxa e o slippage da entrada; não desconta a taxa de saída).
- Candle ausente/inválido: sem preço executável → "sem operação" (ou saída adiada) e marcação no último preço válido.

Persistência (SQLite): cada passo é uma transação única; ``advance`` exige o cursor esperado, então repetir o pedido
(atualizar a página, reenviar, reiniciar o serviço) nunca duplica decisões. Decisões, previsões, execuções e resultados
são somente-inserção (triggers impedem UPDATE/DELETE): a previsão original fica preservada para comparação.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from .sources import WARMUP, Candles

ENGINE_VERSION = "papersim-engine-v1"
FORECAST_VERSION = "b1b-empirico-v1"  # estimativa histórica, nenhum modelo treinado
QUANTILES = (0.10, 0.50, 0.90)


class SimError(ValueError):
    pass


# ------------------------------------------------------------------------------------------- previsão B1b
def b1b_forecast(c: Candles, i: int) -> dict | None:
    """Quantis 10/50/90% de u, d, r nos 672 candles anteriores a ``i`` (só candles < i). None se < 90% válidos."""
    lo = max(0, i - WARMUP)
    idx = [j for j in range(lo, i) if c.valid(j)]
    if len(idx) < 0.9 * WARMUP:
        return None
    o = c.open[idx]
    out: dict = {"method": "estimativa histórica B1b", "version": FORECAST_VERSION, "validated": False,
                 "window_candles": len(idx), "window_start": c.times[lo].isoformat(), "window_end": c.times[i].isoformat()}
    for name, x in (("u", c.high[idx] / o - 1), ("d", c.low[idx] / o - 1), ("r", c.close[idx] / o - 1)):
        q = np.quantile(x, QUANTILES)  # interpolação linear (tipo 7)
        out[name] = {"q10": float(q[0]), "q50": float(q[1]), "q90": float(q[2])}
    for k in ("q10", "q50", "q90"):  # coerência: u ≥ 0, d ≤ 0, d ≤ r ≤ u
        out["u"][k] = max(out["u"][k], 0.0)
        out["d"][k] = min(out["d"][k], 0.0)
        out["r"][k] = min(max(out["r"][k], out["d"][k]), out["u"][k])
    return out


# -------------------------------------------------------------------------------------------------- políticas
@dataclass(frozen=True)
class Policy:
    id: str
    version: str
    label: str
    modes: tuple[str, ...]
    decide: Callable[[dict | None], tuple[bool, str]]  # (comprar?, motivo)


def _evidence_gate(forecast: dict | None) -> tuple[bool, str]:
    if forecast is None:
        return False, "Sem operação: histórico insuficiente para a estimativa (menos de 90% dos 672 candles anteriores)."
    if not forecast.get("validated"):
        return False, ("Sem operação: previsão sem validação. A estimativa histórica B1b ainda não passou na calibração "
                       "do E4, e a política só compra com previsão validada e margem líquida positiva após custos.")
    return False, "Sem operação: nenhuma regra de entrada validada está registrada para esta política."  # pragma: no cover


def _engine_test(forecast: dict | None) -> tuple[bool, str]:
    return True, "Teste do motor: compra mecânica para verificar execução, custos e saldo. Não é estratégia."


POLICIES: dict[str, Policy] = {
    "evidence_gate_v1": Policy("evidence_gate_v1", "evidence-gate-v1", "Gate de evidência (padrão)",
                               ("synthetic", "replay", "prospective"), _evidence_gate),
    "engine_test_v1": Policy("engine_test_v1", "engine-test-v1", "Teste do motor (só sintético)",
                             ("synthetic",), _engine_test),
}


@dataclass(frozen=True)
class Params:
    initial_cash: float = 10_000.0
    stake: float = 1_000.0  # valor por operação, em USDT fictícios
    fee_bps: float = 10.0  # por lado
    slippage_bps: float = 1.5  # por lado: meio spread (0,5) + slippage/latência (1,0) → 23 bps ida e volta com a taxa
    hold_candles: int = 4  # holding fixo (4 × 15m = 1h)

    def validate(self) -> None:
        if not (0 < self.initial_cash <= 1e9):
            raise SimError("Saldo inicial deve estar entre 0 e 1 bilhão.")
        if not (0 < self.stake <= self.initial_cash):
            raise SimError("Valor por operação deve ser positivo e no máximo o saldo inicial (sem alavancagem).")
        if not (0 <= self.fee_bps <= 100 and 0 <= self.slippage_bps <= 100):
            raise SimError("Taxa e slippage devem ficar entre 0 e 100 bps por lado.")
        if not (1 <= self.hold_candles <= 96):
            raise SimError("Holding deve ficar entre 1 e 96 candles.")


# ------------------------------------------------------------------------------------------------- banco
SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY, created_at_utc TEXT NOT NULL, mode TEXT NOT NULL, policy_id TEXT NOT NULL,
    policy_version TEXT NOT NULL, forecast_version TEXT NOT NULL, engine_version TEXT NOT NULL,
    source_json TEXT NOT NULL, params_json TEXT NOT NULL, status TEXT NOT NULL,
    cursor INTEGER NOT NULL DEFAULT 0, n_candles INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS decisions (
    session_id TEXT NOT NULL, seq INTEGER NOT NULL, kind TEXT NOT NULL, candle_index INTEGER NOT NULL,
    candle_time TEXT NOT NULL, recorded_at_utc TEXT NOT NULL, data_source TEXT NOT NULL,
    forecast_version TEXT NOT NULL, policy_version TEXT NOT NULL, forecast_json TEXT,
    action TEXT NOT NULL, reason TEXT NOT NULL, ref_price REAL,
    PRIMARY KEY (session_id, seq), UNIQUE (session_id, candle_index, kind)
);
CREATE TABLE IF NOT EXISTS outcomes (
    session_id TEXT NOT NULL, seq INTEGER NOT NULL, realized_json TEXT NOT NULL, PRIMARY KEY (session_id, seq)
);
CREATE TABLE IF NOT EXISTS fills (
    session_id TEXT NOT NULL, trade_no INTEGER NOT NULL, side TEXT NOT NULL CHECK (side IN ('buy', 'sell')),
    seq INTEGER NOT NULL, candle_time TEXT NOT NULL, ref_price REAL NOT NULL, fill_price REAL NOT NULL,
    qty REAL NOT NULL, gross REAL NOT NULL, fee REAL NOT NULL, slippage_cost REAL NOT NULL, cash_after REAL NOT NULL,
    reason TEXT NOT NULL, PRIMARY KEY (session_id, trade_no, side)
);
CREATE TABLE IF NOT EXISTS equity (
    session_id TEXT NOT NULL, candle_index INTEGER NOT NULL, candle_time TEXT NOT NULL, cash REAL NOT NULL,
    qty REAL NOT NULL, mark REAL, equity REAL NOT NULL, PRIMARY KEY (session_id, candle_index)
);
"""
_IMMUTABLE = ("decisions", "outcomes", "fills", "equity")
TRIGGERS = "".join(
    f"CREATE TRIGGER IF NOT EXISTS {t}_no_update BEFORE UPDATE ON {t} BEGIN SELECT RAISE(ABORT, '{t}: somente inserção'); END;"
    f"CREATE TRIGGER IF NOT EXISTS {t}_no_delete BEFORE DELETE ON {t} BEGIN SELECT RAISE(ABORT, '{t}: somente inserção'); END;"
    for t in _IMMUTABLE
)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class SimStore:
    def __init__(self, path: Path | str):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(SCHEMA + TRIGGERS)
        self._lock = threading.Lock()

    def close(self) -> None:
        self._conn.close()

    # ------------------------------------------------------------------ sessões
    def create(self, mode: str, policy_id: str, params: Params, source: dict, n_candles: int) -> str:
        if policy_id not in POLICIES:
            raise SimError(f"Política desconhecida: {policy_id}")
        pol = POLICIES[policy_id]
        if mode not in pol.modes:
            raise SimError(f"A política '{pol.label}' não está disponível no modo {mode}.")
        params.validate()
        sid = uuid.uuid4().hex[:12]
        with self._lock:
            self._conn.execute(
                "INSERT INTO sessions (id, created_at_utc, mode, policy_id, policy_version, forecast_version, engine_version,"
                " source_json, params_json, status, cursor, n_candles) VALUES (?,?,?,?,?,?,?,?,?,?,0,?)",
                (sid, _now(), mode, policy_id, pol.version, FORECAST_VERSION, ENGINE_VERSION, json.dumps(source),
                 json.dumps(asdict(params)), "paused", int(n_candles)),
            )
        return sid

    def session(self, sid: str) -> sqlite3.Row:
        row = self._conn.execute("SELECT * FROM sessions WHERE id = ?", (sid,)).fetchone()
        if row is None:
            raise SimError("Sessão inexistente.")
        return row

    def sessions(self) -> list[dict]:
        return [dict(r) for r in self._conn.execute("SELECT * FROM sessions ORDER BY created_at_utc DESC, rowid DESC")]

    def set_status(self, sid: str, status: str) -> None:
        if status not in ("running", "paused"):
            raise SimError("Estado inválido.")
        with self._lock:
            s = self.session(sid)
            if s["status"] in ("closed", "finished"):
                raise SimError("Sessão encerrada: crie uma nova.")
            self._conn.execute("UPDATE sessions SET status = ? WHERE id = ?", (status, sid))

    # ------------------------------------------------------------------ leitura de estado
    def _position(self, sid: str) -> sqlite3.Row | None:
        """Compra sem venda correspondente."""
        return self._conn.execute(
            "SELECT b.* FROM fills b LEFT JOIN fills s ON s.session_id = b.session_id AND s.trade_no = b.trade_no "
            "AND s.side = 'sell' WHERE b.session_id = ? AND b.side = 'buy' AND s.trade_no IS NULL", (sid,)).fetchone()

    def _last_equity(self, sid: str) -> sqlite3.Row | None:
        return self._conn.execute("SELECT * FROM equity WHERE session_id = ? ORDER BY candle_index DESC LIMIT 1",
                                  (sid,)).fetchone()

    def _cash(self, sid: str, params: Params) -> float:
        row = self._conn.execute("SELECT cash_after FROM fills WHERE session_id = ? ORDER BY seq DESC, side DESC LIMIT 1",
                                 (sid,)).fetchone()
        return float(row["cash_after"]) if row else params.initial_cash

    def _next_seq(self, sid: str) -> int:
        row = self._conn.execute("SELECT COALESCE(MAX(seq), -1) + 1 AS n FROM decisions WHERE session_id = ?", (sid,)).fetchone()
        return int(row["n"])

    def _next_trade(self, sid: str) -> int:
        row = self._conn.execute("SELECT COALESCE(MAX(trade_no), 0) + 1 AS n FROM fills WHERE session_id = ?", (sid,)).fetchone()
        return int(row["n"])

    # ------------------------------------------------------------------ execução
    def _insert_decision(self, sid, seq, kind, i, c: Candles, s, forecast, action, reason, ref) -> None:
        self._conn.execute(
            "INSERT INTO decisions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (sid, seq, kind, i, c.times[i].isoformat(), _now(), c.label, s["forecast_version"], s["policy_version"],
             json.dumps(forecast) if forecast is not None else None, action, reason, ref),
        )

    def _fill(self, sid, trade_no, side, seq, c: Candles, i, ref, price, qty, gross, fee, slip, cash_after, reason) -> None:
        self._conn.execute("INSERT INTO fills VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                           (sid, trade_no, side, seq, c.times[i].isoformat(), ref, price, qty, gross, fee, slip, cash_after, reason))

    def _sell(self, sid, pos, seq, c: Candles, i, ref: float, p: Params, cash: float, reason: str) -> float:
        s_, f = p.slippage_bps / 1e4, p.fee_bps / 1e4
        price = ref * (1 - s_)
        gross = pos["qty"] * price
        fee = gross * f
        slip = pos["qty"] * (ref - price)
        cash += gross - fee
        self._fill(sid, pos["trade_no"], "sell", seq, c, i, ref, price, pos["qty"], gross, fee, slip, cash, reason)
        return cash

    def _step(self, sid: str, s: sqlite3.Row, c: Candles) -> None:
        p = Params(**json.loads(s["params_json"]))
        pol = POLICIES[s["policy_id"]]
        cur = int(s["cursor"])
        i = WARMUP + cur
        seq = self._next_seq(sid)
        cash = self._cash(sid, p)
        pos = self._position(sid)
        valid = c.valid(i)
        forecast = b1b_forecast(c, i)  # só candles < i

        # 1) saída programada (na abertura do candle de saída)
        if pos is not None:
            entry_i = int(self._conn.execute("SELECT candle_index FROM decisions WHERE session_id = ? AND seq = ?",
                                             (sid, pos["seq"])).fetchone()["candle_index"])  # índice absoluto
            due = i >= entry_i + p.hold_candles
            if due and valid:
                cash = self._sell(sid, pos, seq, c, i, float(c.open[i]), p, cash,
                                  f"Saída programada: holding de {p.hold_candles} candle(s) cumprido.")
                self._insert_decision(sid, seq, "exit", i, c, s, None, "venda", "Saída programada após o holding fixo.",
                                      float(c.open[i]))
                seq += 1
                pos = None
            elif due:
                self._insert_decision(sid, seq, "exit", i, c, s, None, "saída adiada",
                                      "Candle ausente ou inválido: sem preço executável; a saída fica para o próximo candle válido.", None)
                seq += 1

        # 2) decisão de entrada
        if pos is not None:
            action, reason, ref = "manter", "Posição aberta: aguardando a saída programada.", None
        elif not valid:
            action, reason, ref = "sem operação", "Sem operação: candle ausente ou inválido na fonte (sem preço executável).", None
        else:
            buy, reason = pol.decide(forecast)
            ref = float(c.open[i])
            if buy and cash < p.stake:
                buy, reason = False, "Sem operação: saldo fictício insuficiente para o valor por operação (sem alavancagem)."
            action = "compra" if buy else "sem operação"
            if buy:
                s_, f = p.slippage_bps / 1e4, p.fee_bps / 1e4
                price = ref * (1 + s_)
                fee = p.stake * f
                qty = (p.stake - fee) / price
                slip = qty * (price - ref)
                cash -= p.stake
                self._fill(sid, self._next_trade(sid), "buy", seq, c, i, ref, price, qty, p.stake, fee, slip, cash, reason)
        self._insert_decision(sid, seq, "candle", i, c, s, forecast, action, reason, ref)
        if valid:  # resultado observado do candle, separado da previsão (que não muda)
            o = float(c.open[i])
            self._conn.execute("INSERT INTO outcomes VALUES (?,?,?)", (sid, seq, json.dumps({
                "u": float(c.high[i] / o - 1), "d": float(c.low[i] / o - 1), "r": float(c.close[i] / o - 1)})))

        # 3) marcação no fechamento
        pos = self._position(sid)
        last = self._last_equity(sid)
        mark = float(c.close[i]) if valid else (last["mark"] if last else None)
        qty = float(pos["qty"]) if pos is not None else 0.0
        equity = cash + (qty * mark if (qty and mark) else 0.0)
        self._conn.execute("INSERT INTO equity VALUES (?,?,?,?,?,?,?)",
                           (sid, cur, c.times[i].isoformat(), cash, qty, mark, equity))
        status = "finished" if cur + 1 >= int(s["n_candles"]) else s["status"]
        self._conn.execute("UPDATE sessions SET cursor = ?, status = ? WHERE id = ?", (cur + 1, status, sid))

    def advance(self, sid: str, expected_cursor: int, steps: int, candles: Candles) -> dict:
        """Processa até ``steps`` candles a partir de ``expected_cursor``. Cursor diferente → nada é aplicado."""
        steps = max(1, min(int(steps), 500))
        applied = 0
        with self._lock:
            s = self.session(sid)
            if s["status"] in ("closed", "finished"):
                return {"applied": 0, "conflict": False, "reason": "Sessão encerrada."}
            if int(s["cursor"]) != int(expected_cursor):
                return {"applied": 0, "conflict": True, "cursor": int(s["cursor"])}
            available = min(int(s["n_candles"]), len(candles) - WARMUP)
            for _ in range(steps):
                s = self.session(sid)
                if int(s["cursor"]) >= available or s["status"] == "finished":
                    break
                self._conn.execute("BEGIN IMMEDIATE")
                try:
                    self._step(sid, s, candles)
                    self._conn.execute("COMMIT")
                except Exception:
                    self._conn.execute("ROLLBACK")
                    raise
                applied += 1
        return {"applied": applied, "conflict": False, "cursor": int(self.session(sid)["cursor"])}

    def close_session(self, sid: str, candles: Candles) -> None:
        """Encerra: se houver posição, vende no fechamento do último candle processado (com custos)."""
        with self._lock:
            s = self.session(sid)
            if s["status"] == "closed":
                return
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                pos = self._position(sid)
                cur = int(s["cursor"])
                if pos is not None and cur > 0:
                    p = Params(**json.loads(s["params_json"]))
                    i = WARMUP + cur - 1
                    last = self._last_equity(sid)
                    ref = float(candles.close[i]) if candles.valid(i) else float(last["mark"])
                    seq = self._next_seq(sid)
                    cash = self._sell(sid, pos, seq, candles, i, ref, p, self._cash(sid, p),
                                      "Encerramento da sessão: venda no fechamento do último candle processado.")
                    self._insert_decision(sid, seq, "close", i, candles, s, None, "venda",
                                          "Encerramento da sessão pelo usuário.", ref)
                    self._conn.execute("INSERT INTO equity VALUES (?,?,?,?,?,?,?)",
                                       (sid, cur, candles.times[i].isoformat() + "#encerramento", cash, 0.0, ref, cash))
                self._conn.execute("UPDATE sessions SET status = 'closed' WHERE id = ?", (sid,))
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

    # ------------------------------------------------------------------ resumo
    def summary(self, sid: str) -> dict:
        s = self.session(sid)
        p = Params(**json.loads(s["params_json"]))
        eq = [dict(r) for r in self._conn.execute(
            "SELECT candle_index, candle_time, equity, cash, qty, mark FROM equity WHERE session_id = ? ORDER BY candle_index",
            (sid,))]
        fills = [dict(r) for r in self._conn.execute("SELECT * FROM fills WHERE session_id = ? ORDER BY trade_no, side", (sid,))]
        buys = {f["trade_no"]: f for f in fills if f["side"] == "buy"}
        sells = {f["trade_no"]: f for f in fills if f["side"] == "sell"}
        trades, realized = [], 0.0
        for k, b in buys.items():
            sl = sells.get(k)
            pnl = (sl["gross"] - sl["fee"] - b["gross"]) if sl else None
            if pnl is not None:
                realized += pnl
            trades.append({"trade_no": k, "entry_time": b["candle_time"], "entry_price": b["fill_price"], "qty": b["qty"],
                           "exit_time": sl["candle_time"] if sl else None, "exit_price": sl["fill_price"] if sl else None,
                           "costs": b["fee"] + b["slippage_cost"] + ((sl["fee"] + sl["slippage_cost"]) if sl else 0.0),
                           "pnl": pnl})
        costs = sum(f["fee"] + f["slippage_cost"] for f in fills)
        fees = sum(f["fee"] for f in fills)
        last = eq[-1] if eq else None
        pos = self._position(sid)
        unreal = (pos["qty"] * last["mark"] - pos["gross"]) if (pos is not None and last and last["mark"]) else 0.0
        peak, mdd = -np.inf, 0.0
        for e in eq:
            peak = max(peak, e["equity"])
            mdd = min(mdd, e["equity"] / peak - 1)
        counts = {r["action"]: r["n"] for r in self._conn.execute(
            "SELECT action, COUNT(*) AS n FROM decisions WHERE session_id = ? AND kind = 'candle' GROUP BY action", (sid,))}
        step = max(1, len(eq) // 400)
        return {
            "session": {**dict(s), "params": asdict(p), "source": json.loads(s["source_json"])},
            "equity": last["equity"] if last else p.initial_cash,
            "cash": self._cash(sid, p),
            "position": None if pos is None else {"qty": pos["qty"], "entry_price": pos["fill_price"], "entry_time": pos["candle_time"],
                                                  "cost": pos["gross"], "mark": last["mark"] if last else None},
            "realized_pnl": realized, "unrealized_pnl": unreal, "costs_total": costs, "fees_total": fees,
            "slippage_total": costs - fees, "max_drawdown": mdd, "trades": trades,
            "decision_counts": counts, "equity_curve": [{"t": e["candle_time"], "v": e["equity"]} for e in eq[::step]],
        }

    def decisions(self, sid: str, limit: int = 200, offset: int = 0, only_rejected: bool = False) -> list[dict]:
        q = ("SELECT d.*, o.realized_json FROM decisions d LEFT JOIN outcomes o ON o.session_id = d.session_id "
             "AND o.seq = d.seq WHERE d.session_id = ?")
        if only_rejected:
            q += " AND d.action = 'sem operação'"
        q += " ORDER BY d.seq DESC LIMIT ? OFFSET ?"
        out = []
        for r in self._conn.execute(q, (sid, limit, offset)):
            d = dict(r)
            d["forecast"] = json.loads(d.pop("forecast_json")) if d["forecast_json"] else None
            d["realized"] = json.loads(d.pop("realized_json")) if d["realized_json"] else None
            out.append(d)
        return out
