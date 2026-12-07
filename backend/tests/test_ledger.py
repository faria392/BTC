from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from btcquant.paper.ledger import Ledger, LedgerError, PredictionIn

T0 = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def pred(t=T0, decision="long", model="m1"):
    return PredictionIn(model, "BTCUSDT", "15m", 1, t, t + timedelta(minutes=15), 100.0, 0.6, 0.003,
                        decision, 0.002, "teste", {"ret_1": 0.001})


@pytest.fixture
def ledger(tmp_path):
    lg = Ledger(tmp_path / "paper.sqlite3")
    yield lg
    lg.close()


def test_record_and_settle(ledger):
    pid = ledger.record_prediction(pred(), now=T0 + timedelta(seconds=5))
    with pytest.raises(LedgerError):  # janela ainda aberta
        ledger.record_outcome(pid, 101.0, now=T0 + timedelta(minutes=10))
    out = ledger.record_outcome(pid, 101.0, now=T0 + timedelta(minutes=16))
    assert out["net_return"] == pytest.approx(0.01 - 0.002)
    s = ledger.summary()["m1"]
    assert s["trades"] == 1 and s["capital"] == pytest.approx(10_000 * 1.008)


def test_late_and_early_predictions_rejected(ledger):
    with pytest.raises(LedgerError):
        ledger.record_prediction(pred(), now=T0 + timedelta(minutes=5))
    with pytest.raises(LedgerError):
        ledger.record_prediction(pred(), now=T0 - timedelta(minutes=1))


def test_duplicates_rejected(ledger):
    ledger.record_prediction(pred(), now=T0)
    with pytest.raises(LedgerError):
        ledger.record_prediction(pred(), now=T0)


def test_update_and_delete_blocked(ledger):
    pid = ledger.record_prediction(pred(), now=T0)
    with pytest.raises(sqlite3.DatabaseError):
        ledger._conn.execute("UPDATE predictions SET p_up = 0.99 WHERE id = ?", (pid,))
    with pytest.raises(sqlite3.DatabaseError):
        ledger._conn.execute("DELETE FROM predictions")


def test_hash_chain_detects_tampering(ledger):
    for i in range(3):
        t = T0 + timedelta(minutes=15 * i)
        ledger.record_prediction(pred(t), now=t)
    assert ledger.verify_chain()["ok"]
    c = ledger._conn
    c.execute("DROP TRIGGER predictions_no_update")
    c.execute("UPDATE predictions SET p_up = 0.99 WHERE id = 2")
    c.commit()
    v = ledger.verify_chain()
    assert not v["ok"] and v["predictions"]["first_bad_row"] == 2
