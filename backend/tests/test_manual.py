"""Simulação manual de entrada: preço pós-clique, saída no fechamento, custos, direção, duplicatas e "aguardando dados".

Só dados sintéticos e um cliente falso da Binance (nenhuma rede).
"""

from __future__ import annotations

import sqlite3

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import btcquant.api.main as api_main
from btcquant.config import Settings
from btcquant.papersim.manual import ManualError, ManualStore, net_return, outcome

T0 = int(pd.Timestamp("2026-12-08T14:00:00Z").timestamp() * 1000)  # início do candle previsto
MIN = 60_000


def pred(p_up=0.53, decision="flat", t0=T0, model="logistic_15m_h1_x", interval="15m"):
    step = {"5m": 5, "15m": 15}[interval] * MIN
    return {"model_id": model, "model_name": "logistic", "interval": interval, "horizon": 1,
            "decision_time": pd.Timestamp(t0, unit="ms", tz="UTC").isoformat(),
            "exit_time": pd.Timestamp(t0 + step, unit="ms", tz="UTC").isoformat(),
            "p_up": p_up, "p_down": 1 - p_up, "mu": 0.0001, "decision": decision}


class FakeClient:
    """Relógio controlável; um negócio 300 ms após cada consulta; candle fecha em ``close_px`` quando o tempo passa."""

    def __init__(self, now, trade_px=100.0, close_px=100.5, kline_ready=True):
        self.now, self.trade_px, self.close_px, self.kline_ready = now, trade_px, close_px, kline_ready
        self.trade_queries = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def server_time_ms(self):
        return self.now

    def first_trade_after(self, symbol, start_ms):
        self.trade_queries.append(start_ms)
        return start_ms + 300, self.trade_px

    def closed_kline(self, symbol, interval, open_ms):
        self.kline_intervals = [*getattr(self, "kline_intervals", []), interval]
        step = {"5m": 5, "15m": 15}[interval] * MIN
        if not self.kline_ready or self.now < open_ms + step:
            return None
        return {"open_time": open_ms, "open": 99.0, "high": 101.0, "low": 98.0, "close": self.close_px,
                "close_time": open_ms + step - 1}


def test_net_return_convention_exact():
    f, s = 0.001, 0.00015
    g, n, c = net_return(100.0, 100.5)
    assert g == pytest.approx(0.005)
    assert n == pytest.approx(100.5 * (1 - s) * (1 - f) / (100 * (1 + s)) * (1 - f) - 1)
    assert c == pytest.approx(g - n)
    _, n0, c0 = net_return(100.0, 100.0)
    assert n0 < 0 and c0 == pytest.approx(-n0)  # preço parado: só custos (~0,23%)
    assert c0 == pytest.approx(0.0023, abs=2e-5)


def test_direction_hit_is_separate_from_net_result():
    r = outcome("compra", "alta", 100.0, 100.1, 10, 1.5)  # acertou a alta, mas +0,10% não cobre ~0,23%
    assert r["hit"] == "acerto" and r["gross"] > 0 and r["net"] < 0
    assert outcome("compra", "alta", 100.0, 99.0, 10, 1.5)["hit"] == "erro"
    tie = outcome("compra", "alta", 100.0, 100.0, 10, 1.5)
    assert tie["hit"] == "empate" and tie["observed_direction"] == "empate"
    short = outcome("acompanhamento", "baixa", 100.0, 99.0, 10, 1.5)
    assert short["hit"] == "acerto" and short["gross"] is None and short["net"] is None  # sem venda a descoberto


def test_entry_uses_first_trade_after_click_and_closes_at_candle_end():
    st = ManualStore(":memory:")
    pid = st.record_prediction(pred(p_up=0.6, decision="long"))
    cl = FakeClient(now=T0 + 7 * MIN)  # clique às 14:07
    e = st.enter(pid, cl, "BTCUSDT")
    assert cl.trade_queries == [T0 + 7 * MIN]  # só negócios a partir do clique
    assert e["entry_time"] == pd.Timestamp(T0 + 7 * MIN + 300, unit="ms", tz="UTC").isoformat()
    assert e["exit_time"] == pd.Timestamp(T0 + 15 * MIN, unit="ms", tz="UTC").isoformat()
    assert e["duration_s"] == pytest.approx(8 * 60 - 0.3)  # 14:07 → 14:15: oito minutos, não 15
    assert e["kind"] == "compra" and e["predicted_direction"] == "alta" and e["model_decision"] == "long"
    assert e["prediction"]["made_at_candle_open"] is True and e["prediction"]["p_up"] == 0.6
    assert st.entries(cl.now)[0]["status"] == "em andamento"


def test_result_uses_only_movement_after_entry():
    st = ManualStore(":memory:")
    pid = st.record_prediction(pred(p_up=0.6))
    cl = FakeClient(now=T0 + 7 * MIN, trade_px=100.0, close_px=100.5)
    st.enter(pid, cl, "BTCUSDT")
    cl.now = T0 + 16 * MIN
    assert st.resolve_pending(cl, "BTCUSDT", cl.now) == 1
    r = st.entries(cl.now)[0]["result"]
    assert r["exit_price"] == 100.5
    assert r["gross"] == pytest.approx(100.5 / 100.0 - 1)  # entrada (100,0), não a abertura do candle (99,0)


def test_awaiting_data_never_invents_result():
    st = ManualStore(":memory:")
    pid = st.record_prediction(pred())
    cl = FakeClient(now=T0 + 3 * MIN, kline_ready=False)
    st.enter(pid, cl, "BTCUSDT")
    cl.now = T0 + 20 * MIN
    assert st.resolve_pending(cl, "BTCUSDT", cl.now) == 0
    e = st.entries(cl.now)[0]
    assert e["status"] == "aguardando dados" and e["result"] is None


def test_repeated_click_does_not_duplicate():
    st = ManualStore(":memory:")
    pid = st.record_prediction(pred())
    cl = FakeClient(now=T0 + 2 * MIN)
    a = st.enter(pid, cl, "BTCUSDT")
    b = st.enter(pid, cl, "BTCUSDT")
    assert a["id"] == b["id"] and len(st.entries(cl.now)) == 1
    assert len(cl.trade_queries) == 1  # o segundo clique nem consulta preço


def test_same_prediction_is_stored_once_and_never_changed():
    st = ManualStore(":memory:")
    p1 = st.record_prediction(pred(p_up=0.53))
    p2 = st.record_prediction(pred(p_up=0.99))  # "Prever agora" de novo no mesmo candle
    assert p1 == p2 and st.prediction(p1)["p_up"] == 0.53
    cl = FakeClient(now=T0 + MIN)  # cria entrada e resultado para os triggers terem linhas
    st.enter(p1, cl, "BTCUSDT")
    cl.now = T0 + 16 * MIN
    st.resolve_pending(cl, "BTCUSDT", cl.now)
    for sql in ("UPDATE served_predictions SET payload_json = '{}'", "DELETE FROM manual_entries",
                "UPDATE manual_results SET net = 1"):
        with pytest.raises(sqlite3.DatabaseError):
            st._conn.execute(sql)


def test_expired_prediction_refused():
    st = ManualStore(":memory:")
    pid = st.record_prediction(pred())
    with pytest.raises(ManualError, match="expirada"):
        st.enter(pid, FakeClient(now=T0 + 15 * MIN), "BTCUSDT")


def test_down_prediction_is_tracked_without_financial_result():
    st = ManualStore(":memory:")
    pid = st.record_prediction(pred(p_up=0.4, decision="flat"))
    cl = FakeClient(now=T0 + MIN, close_px=99.0)
    e = st.enter(pid, cl, "BTCUSDT")
    assert e["kind"] == "acompanhamento" and e["model_decision"] == "flat"  # decisão original preservada
    cl.now = T0 + 16 * MIN
    st.resolve_pending(cl, "BTCUSDT", cl.now)
    r = st.entries(cl.now)[0]["result"]
    assert r["hit"] == "acerto" and r["net"] is None


def test_summary_denominators():
    st = ManualStore(":memory:")
    cases = [(0.6, 100.5), (0.6, 99.5), (0.6, 100.0), (0.4, 99.0)]  # acerto, erro, empate, acompanhamento acertado
    for k, (p, close) in enumerate(cases):
        t0 = T0 + k * 15 * MIN
        pid = st.record_prediction(pred(p_up=p, t0=t0))
        cl = FakeClient(now=t0 + MIN, close_px=close)
        st.enter(pid, cl, "BTCUSDT")
        cl.now = t0 + 16 * MIN
        st.resolve_pending(cl, "BTCUSDT", cl.now)
    pend = st.record_prediction(pred(t0=T0 + 10 * 15 * MIN))
    st.enter(pend, FakeClient(now=T0 + 10 * 15 * MIN + MIN), "BTCUSDT")
    sm = st.summary(T0 + 10 * 15 * MIN + 2 * MIN)
    assert (sm["total"], sm["closed"], sm["pending"], sm["in_progress"]) == (5, 4, 1, 1)
    assert (sm["hits"], sm["misses"], sm["ties"]) == (2, 1, 1)
    assert sm["hit_rate"] == pytest.approx(2 / 3)  # empates fora do denominador
    assert sm["buys_closed"] == 3 and sm["tracking_closed"] == 1
    nets = [net_return(100.0, c)[1] for c in (100.5, 99.5, 100.0)]
    assert sm["mean_net_per_buy"] == pytest.approx(sum(nets) / 3)
    assert sm["buys_net_positive"] == 1


def test_history_survives_restart(tmp_path):
    path = tmp_path / "m.sqlite3"
    st = ManualStore(path)
    pid = st.record_prediction(pred())
    st.enter(pid, FakeClient(now=T0 + MIN), "BTCUSDT")
    st.close()
    st2 = ManualStore(path)
    assert len(st2.entries(T0 + 2 * MIN)) == 1
    assert st2.enter(pid, FakeClient(now=T0 + 2 * MIN), "BTCUSDT")["id"] == 1


def test_api_flow(tmp_path, monkeypatch):
    clock = {"now": T0 + 7 * MIN}

    class Fake(FakeClient):
        def __init__(self, *a, **k):
            super().__init__(now=clock["now"], trade_px=100.0, close_px=100.4)

    monkeypatch.setattr(api_main, "BinanceClient", Fake)
    app = api_main.create_app(Settings(data_dir=tmp_path))
    c = TestClient(app)
    pid = app.state.manual.record_prediction(pred(p_up=0.6))
    assert c.post("/api/manual/entries", json={"prediction_id": pid}).status_code == 403  # sem cabeçalho
    e = c.post("/api/manual/entries", json={"prediction_id": pid}, headers={"X-BQL-Client": "1"}).json()
    again = c.post("/api/manual/entries", json={"prediction_id": pid}, headers={"X-BQL-Client": "1"}).json()
    assert e["id"] == again["id"]
    body = c.get("/api/manual/entries").json()
    assert body["entries"][0]["status"] == "em andamento" and body["summary"]["pending"] == 1
    clock["now"] = T0 + 16 * MIN
    body = c.get("/api/manual/entries").json()
    assert body["entries"][0]["status"] == "encerrada" and body["summary"]["closed"] == 1
    assert body["conventions"] == {"version": "manual-entry-v2", "fee_bps_per_side": 10.0, "slippage_bps_per_side": 1.5}


# ----------------------------------------------------------------------------------------------- base 5m
def test_5m_entry_closes_at_end_of_5m_candle_and_reads_5m_kline():
    st = ManualStore(":memory:")
    pid = st.record_prediction(pred(p_up=0.6, interval="5m", model="logistic_5m_h1_x"))
    cl = FakeClient(now=T0 + 2 * MIN, close_px=100.2)  # clique 2 min depois da abertura do candle de 5m
    e = st.enter(pid, cl, "BTCUSDT")
    assert e["interval"] == "5m" and e["scope"] == "restante do candle em andamento"
    assert e["exit_time"] == pd.Timestamp(T0 + 5 * MIN, unit="ms", tz="UTC").isoformat()
    assert e["duration_s"] == pytest.approx(3 * 60 - 0.3)
    assert e["next_full_candle_prediction_at"] == e["exit_time"]  # o próximo candle completo só é previsto na abertura dele
    cl.now = T0 + 6 * MIN
    st.resolve_pending(cl, "BTCUSDT", cl.now)
    assert cl.kline_intervals == ["5m"]
    assert st.entries(cl.now)[0]["result"]["exit_price"] == 100.2


def test_5m_prediction_expires_after_5_minutes():
    st = ManualStore(":memory:")
    pid = st.record_prediction(pred(interval="5m", model="logistic_5m_h1_x"))
    with pytest.raises(ManualError, match="expirada"):
        st.enter(pid, FakeClient(now=T0 + 5 * MIN), "BTCUSDT")


def test_statistics_never_mix_timeframes():
    st = ManualStore(":memory:")
    for interval, model, close in (("5m", "m5", 100.5), ("15m", "m15", 99.0)):
        pid = st.record_prediction(pred(p_up=0.6, interval=interval, model=model))
        cl = FakeClient(now=T0 + MIN, close_px=close)
        st.enter(pid, cl, "BTCUSDT")
        cl.now = T0 + 16 * MIN
        st.resolve_pending(cl, "BTCUSDT", cl.now)
    now = T0 + 16 * MIN
    s5, s15, all_ = st.summary(now, "5m"), st.summary(now, "15m"), st.summary(now)
    assert (s5["closed"], s5["hits"], s5["misses"]) == (1, 1, 0)
    assert (s15["closed"], s15["hits"], s15["misses"]) == (1, 0, 1)
    assert all_["closed"] == 2
    assert [e["interval"] for e in st.entries(now, interval="5m")] == ["5m"]


def test_migrates_v1_database_without_touching_rows(tmp_path):
    path = tmp_path / "old.sqlite3"
    con = sqlite3.connect(path)
    con.executescript("""
    CREATE TABLE served_predictions (id INTEGER PRIMARY KEY AUTOINCREMENT, served_at_utc TEXT NOT NULL, model_id TEXT NOT NULL,
      decision_time TEXT NOT NULL, exit_time TEXT NOT NULL, payload_json TEXT NOT NULL, UNIQUE (model_id, decision_time));
    CREATE TABLE manual_entries (id INTEGER PRIMARY KEY AUTOINCREMENT, prediction_id INTEGER NOT NULL UNIQUE,
      version TEXT NOT NULL, kind TEXT NOT NULL, click_ms INTEGER NOT NULL, entry_ms INTEGER NOT NULL, entry_price REAL NOT NULL,
      target_open_ms INTEGER NOT NULL, exit_ms INTEGER NOT NULL, predicted_direction TEXT NOT NULL, model_decision TEXT NOT NULL,
      fee_bps REAL NOT NULL, slippage_bps REAL NOT NULL, created_at_utc TEXT NOT NULL);
    """)
    con.execute("INSERT INTO served_predictions VALUES (1, 'x', 'm', ?, ?, ?)",
                (pred()["decision_time"], pred()["exit_time"], __import__("json").dumps(pred())))
    con.execute("INSERT INTO manual_entries VALUES (1, 1, 'manual-entry-v1', 'compra', ?, ?, 100.0, ?, ?, 'alta', 'flat', 10, 1.5, 'x')",
                (T0 + MIN, T0 + MIN, T0, T0 + 15 * MIN))
    con.commit()
    con.close()
    st = ManualStore(path)
    e = st.entries(T0 + 2 * MIN)[0]
    assert e["interval"] == "15m" and e["version"] == "manual-entry-v1"
