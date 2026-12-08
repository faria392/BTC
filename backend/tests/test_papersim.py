"""Paper trading com dinheiro fictício: ciclo, custos, saldo, persistência, duplicatas e "sem operação" (dados sintéticos)."""

from __future__ import annotations

import json
import sqlite3

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

import btcquant.api.main as api_main
from btcquant.blocked import BLOCK_END, BlockedPeriodError
from btcquant.config import Settings
from btcquant.data.dev_partition import fetch_dev_partition
from btcquant.papersim import sources
from btcquant.papersim.engine import Params, SimError, SimStore, b1b_forecast
from btcquant.papersim.sources import WARMUP, Candles

from .test_dev_partition import FakeClient, _rows

H = {"X-BQL-Client": "1"}


def flat_candles(n: int, price: float = 100.0, label: str = "teste") -> Candles:
    total = WARMUP + n
    t = pd.date_range("2000-01-01", periods=total, freq="15min", tz="UTC")
    o = np.full(total, price)
    return Candles(t, o, o * 1.001, o * 0.999, o.copy(), label)


def ramp_candles(n: int) -> Candles:
    """Abertura sobe 1 por candle; fechamento = próxima abertura."""
    total = WARMUP + n
    t = pd.date_range("2000-01-01", periods=total, freq="15min", tz="UTC")
    o = 100.0 + np.arange(total, dtype=float)
    c = o + 1
    return Candles(t, o, c + 0.5, o - 0.5, c, "rampa")


def make(store: SimStore, policy="engine_test_v1", mode="synthetic", n=20, **kw) -> str:
    return store.create(mode, policy, Params(**kw), {"seed": 1}, n)


def test_round_trip_prices_fees_and_cash_exact():
    store, c = SimStore(":memory:"), ramp_candles(20)
    sid = make(store, initial_cash=10_000, stake=1_000, fee_bps=10, slippage_bps=2, hold_candles=4)
    assert store.advance(sid, 0, 5, c)["applied"] == 5
    sm = store.summary(sid)
    tr = sm["trades"][0]
    i0, i4 = WARMUP, WARMUP + 4
    buy_px = c.open[i0] * 1.0002
    qty = (1_000 - 1_000 * 0.001) / buy_px
    sell_px = c.open[i4] * 0.9998
    proceeds = qty * sell_px * (1 - 0.001)
    assert tr["entry_price"] == pytest.approx(buy_px) and tr["exit_price"] == pytest.approx(sell_px)
    assert tr["qty"] == pytest.approx(qty)
    assert tr["pnl"] == pytest.approx(proceeds - 1_000)
    # no candle 4 vende na abertura e compra de novo (política mecânica)
    assert sm["position"] is not None
    cash_expected = 10_000 - 1_000 + proceeds - 1_000
    assert sm["cash"] == pytest.approx(cash_expected)
    assert sm["equity"] == pytest.approx(cash_expected + sm["position"]["qty"] * c.close[WARMUP + 4])


def test_costs_only_round_trip_on_flat_prices():
    store, c = SimStore(":memory:"), flat_candles(10)
    sid = make(store, initial_cash=1_000, stake=1_000, fee_bps=10, slippage_bps=1.5, hold_candles=2)
    store.advance(sid, 0, 3, c)
    sm = store.summary(sid)
    f, s = 0.001, 0.00015
    final = (1_000 * (1 - f) / (100 * (1 + s))) * 100 * (1 - s) * (1 - f)
    assert sm["trades"][0]["pnl"] == pytest.approx(final - 1_000)
    assert sm["costs_total"] == pytest.approx(1_000 - final, rel=1e-9)
    assert sm["realized_pnl"] < 0  # preço parado: só custos


def test_insufficient_cash_records_no_trade_instead_of_shrinking():
    store, c = SimStore(":memory:"), flat_candles(10)
    sid = make(store, initial_cash=1_000, stake=1_000, hold_candles=2)
    store.advance(sid, 0, 4, c)
    acts = [(d["action"], d["reason"]) for d in store.decisions(sid) if d["kind"] == "candle"]
    assert ("compra", acts[-1][1]) == acts[-1]  # primeira decisão (lista vem da mais recente)
    assert any(a == "sem operação" and "saldo fictício insuficiente" in r for a, r in acts)


def test_evidence_gate_never_trades_and_explains():
    store = SimStore(":memory:")
    c = sources.synthetic(7, 50)
    sid = make(store, policy="evidence_gate_v1", n=50)
    store.advance(sid, 0, 50, c)
    sm = store.summary(sid)
    assert sm["trades"] == [] and sm["costs_total"] == 0 and sm["equity"] == pytest.approx(10_000)
    ds = store.decisions(sid, limit=100)
    assert len(ds) == 50 and all(d["action"] == "sem operação" for d in ds)
    assert all("previsão sem validação" in d["reason"] for d in ds)
    assert all(d["forecast"]["validated"] is False and d["realized"] is not None for d in ds)


def test_no_trade_reasons_for_missing_history_and_invalid_candle():
    c = flat_candles(5)
    c.open[: WARMUP // 2] = np.nan  # metade do histórico ausente
    store = SimStore(":memory:")
    sid = make(store, policy="evidence_gate_v1", n=5)
    store.advance(sid, 0, 1, c)
    assert "histórico insuficiente" in store.decisions(sid)[0]["reason"]
    c2 = flat_candles(5)
    c2.open[WARMUP] = np.nan
    sid2 = make(store, policy="engine_test_v1", n=5)
    store.advance(sid2, 0, 1, c2)
    d = store.decisions(sid2)[0]
    assert d["action"] == "sem operação" and "sem preço executável" in d["reason"]


def test_forecast_uses_only_previous_candles():
    c = sources.synthetic(3, 10)
    i = WARMUP + 5
    before = b1b_forecast(c, i)
    c.high[i] *= 1.5
    c.low[i:] *= 0.5
    assert b1b_forecast(c, i) == before


def test_duplicate_requests_do_not_duplicate_decisions():
    store, c = SimStore(":memory:"), ramp_candles(10)
    sid = make(store)
    first = store.advance(sid, 0, 3, c)
    again = store.advance(sid, 0, 3, c)  # mesmo pedido repetido (atualizar a página, reenvio)
    assert first["applied"] == 3 and again == {"applied": 0, "conflict": True, "cursor": 3}
    assert len(store.decisions(sid, limit=100)) == len({(d["candle_index"], d["kind"]) for d in store.decisions(sid, limit=100)})
    assert store.summary(sid)["session"]["cursor"] == 3


def test_records_are_insert_only():
    store, c = SimStore(":memory:"), ramp_candles(5)
    sid = make(store)
    store.advance(sid, 0, 2, c)
    for sql in ("UPDATE decisions SET reason = 'x'", "DELETE FROM decisions", "UPDATE fills SET fee = 0",
                "DELETE FROM outcomes", "UPDATE equity SET equity = 0"):
        with pytest.raises(sqlite3.DatabaseError):
            store._conn.execute(sql)
    assert store.decisions(sid)[0]["session_id"] == sid


def test_persistence_across_restart(tmp_path):
    path, c = tmp_path / "sim.sqlite3", ramp_candles(12)
    s1 = SimStore(path)
    sid = make(s1, hold_candles=3)
    s1.advance(sid, 0, 4, c)
    before = s1.summary(sid)
    s1.close()
    s2 = SimStore(path)  # serviço reiniciado
    assert s2.summary(sid) == before
    assert s2.advance(sid, 0, 1, c)["conflict"] is True
    assert s2.advance(sid, 4, 2, c)["applied"] == 2


def test_close_sells_open_position_and_blocks_further_steps():
    store, c = SimStore(":memory:"), ramp_candles(10)
    sid = make(store, hold_candles=8)
    store.advance(sid, 0, 3, c)
    store.close_session(sid, c)
    sm = store.summary(sid)
    assert sm["position"] is None and sm["session"]["status"] == "closed"
    assert sm["trades"][0]["exit_price"] == pytest.approx(c.close[WARMUP + 2] * (1 - 1.5e-4))
    assert sm["equity"] == pytest.approx(sm["cash"])
    assert store.advance(sid, 3, 1, c)["applied"] == 0
    with pytest.raises(SimError):
        store.set_status(sid, "running")


def test_drawdown_and_finish():
    store = SimStore(":memory:")
    t = pd.date_range("2000-01-01", periods=WARMUP + 6, freq="15min", tz="UTC")
    o = np.r_[np.full(WARMUP, 100.0), [100, 100, 80, 80, 90, 90]]
    c = Candles(t, o, o * 1.001, o * 0.999, o.copy(), "queda")
    sid = make(store, initial_cash=1_000, stake=1_000, fee_bps=0, slippage_bps=0, hold_candles=96, n=6)
    store.advance(sid, 0, 6, c)
    sm = store.summary(sid)
    assert sm["max_drawdown"] == pytest.approx(-0.2)
    assert sm["session"]["status"] == "finished"


def test_policy_and_param_validation():
    store = SimStore(":memory:")
    with pytest.raises(SimError):
        store.create("replay", "engine_test_v1", Params(), {}, 10)  # teste do motor só no sintético
    with pytest.raises(SimError):
        store.create("synthetic", "engine_test_v1", Params(initial_cash=100, stake=200), {}, 10)  # sem alavancagem


def test_prospective_blocked_until_2027_and_needs_explicit_flag():
    ok, why = sources.prospective_status(True, pd.Timestamp("2026-12-08T12:00Z"), lifted=False)
    assert not ok and "01/01/2027" in why
    ok, why = sources.prospective_status(False, pd.Timestamp("2027-02-01T00:00Z"), lifted=False)
    assert not ok and "BTCQ_PAPER_PROSPECTIVE" in why
    assert sources.prospective_status(True, pd.Timestamp("2027-02-01T00:00Z"), lifted=False)[0]
    # desvio D3: sem bloqueio, só a ativação explícita continua exigida
    assert sources.prospective_status(True, pd.Timestamp("2026-12-08T12:00Z"))[0]
    assert not sources.prospective_status(False, pd.Timestamp("2026-12-08T12:00Z"))[0]


def test_prospective_requests_start_at_block_end_and_refuses_blocked_rows():
    class Fake:
        def __init__(self, start):
            self.start, self.calls = start, []

        def fetch_closed_klines(self, symbol, interval, start_ms, end_ms=None):
            self.calls.append(start_ms)
            t = pd.date_range(self.start, periods=3, freq="15min", tz="UTC")
            return pd.DataFrame({"open_time": t, "open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0})

    now = pd.Timestamp("2027-02-01T00:00Z")
    good = Fake("2027-01-01T00:00Z")
    sources.prospective(good, "BTCUSDT", True, now, lifted=False)
    assert good.calls == [int(BLOCK_END.timestamp() * 1000)]
    with pytest.raises(BlockedPeriodError):
        sources.prospective(Fake("2026-12-31T23:30Z"), "BTCUSDT", True, now, lifted=False)
    with pytest.raises(BlockedPeriodError):
        sources.prospective(good, "BTCUSDT", True, pd.Timestamp("2026-12-08T00:00Z"), lifted=False)


# ------------------------------------------------------------------------------------------------- API
@pytest.fixture
def api(tmp_path, monkeypatch):
    fetch_dev_partition(tmp_path, client=FakeClient(_rows("2025-11-20T00:00:00Z", 960)),
                        start=pd.Timestamp("2025-11-20T00:00:00Z"))

    class NoNetwork:
        def __init__(self, *a, **k):
            raise AssertionError("o simulador tentou consultar a Binance")

    monkeypatch.setattr(api_main, "BinanceClient", NoNetwork)
    import btcquant.api.sim as sim_mod
    monkeypatch.setattr(sim_mod, "BinanceClient", NoNetwork)
    return TestClient(api_main.create_app(Settings(data_dir=tmp_path)))


def test_api_synthetic_session_cycle(api):
    cfg = api.get("/api/sim/config").json()
    assert cfg["modes"]["synthetic"]["available"] and not cfg["modes"]["prospective"]["available"]
    sm = api.post("/api/sim/sessions", json={"mode": "synthetic", "policy_id": "engine_test_v1", "n_candles": 30}, headers=H).json()
    sid = sm["session"]["id"]
    assert api.post(f"/api/sim/sessions/{sid}/advance", json={"expected_cursor": 0, "steps": 5}).status_code == 403  # sem cabeçalho
    r1 = api.post(f"/api/sim/sessions/{sid}/advance", json={"expected_cursor": 0, "steps": 5}, headers=H).json()
    r2 = api.post(f"/api/sim/sessions/{sid}/advance", json={"expected_cursor": 0, "steps": 5}, headers=H).json()
    assert r1["applied"] == 5 and r2["conflict"] is True and r2["applied"] == 0
    ds = api.get(f"/api/sim/sessions/{sid}/decisions").json()
    assert ds[0]["data_source"].startswith("sintético") and ds[0]["policy_version"] == "engine-test-v1"
    assert ds[0]["forecast_version"] == "b1b-empirico-v1"
    st = api.post(f"/api/sim/sessions/{sid}/status", json={"action": "close"}, headers=H).json()
    assert st["session"]["status"] == "closed" and st["position"] is None


def test_api_replay_uses_only_authorized_partition(api):
    cfg = api.get("/api/sim/config").json()["modes"]["replay"]
    assert cfg["available"] and pd.Timestamp(cfg["last_start"]) < pd.Timestamp("2025-12-01T00:00Z")
    sm = api.post("/api/sim/sessions", json={"mode": "replay", "replay_start": cfg["first_start"], "n_candles": 5000},
                  headers=H).json()
    n = sm["session"]["n_candles"]
    assert n == 960 - WARMUP  # cortado no fim da partição, nunca além de 2025-11-30 23:45
    sid = sm["session"]["id"]
    api.post(f"/api/sim/sessions/{sid}/advance", json={"expected_cursor": 0, "steps": 500}, headers=H)
    ds = api.get(f"/api/sim/sessions/{sid}/decisions?limit=2000").json()
    assert all(pd.Timestamp(d["candle_time"]) < pd.Timestamp("2025-12-01T00:00Z") for d in ds)
    assert all(d["action"] == "sem operação" for d in ds)  # gate de evidência: nenhuma previsão validada
    bad = api.post("/api/sim/sessions", json={"mode": "replay", "policy_id": "engine_test_v1",
                                              "replay_start": cfg["first_start"]}, headers=H)
    assert bad.status_code == 422


def test_api_prospective_requires_explicit_activation(api):
    r = api.post("/api/sim/sessions", json={"mode": "prospective"}, headers=H)
    assert r.status_code == 423 and "BTCQ_PAPER_PROSPECTIVE" in r.json()["detail"]


def test_api_rejects_leverage(api):
    r = api.post("/api/sim/sessions", json={"mode": "synthetic", "initial_cash": 100, "stake": 500}, headers=H)
    assert r.status_code == 422 and "alavancagem" in json.dumps(r.json())
