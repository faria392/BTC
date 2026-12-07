"""Proteções da partição autorizada (E3), só com dados sintéticos."""

from __future__ import annotations

import pandas as pd
import pytest

from btcquant.data.dev_partition import (
    DEV_CUTOFF,
    ReservedPeriodError,
    dev_path,
    fetch_dev_partition,
    load_dev_candles,
    rows_to_dev_frame,
    validate_dev_candles,
)

STEP = 15 * 60_000


def _rows(start: str, n: int, close_offset: int = STEP - 1) -> list[list]:
    t0 = int(pd.Timestamp(start).timestamp() * 1000)
    out = []
    for i in range(n):
        ot = t0 + i * STEP
        out.append([ot, "100", "101", "99", "100.5", "10", ot + close_offset, "1000", 50, "5", "500", "0"])
    return out


class FakeClient:
    def __init__(self, rows):
        self.rows = rows
        self.calls = []

    def iter_klines(self, symbol, interval, start_ms, end_ms=None):
        self.calls.append((start_ms, end_ms))
        yield from self.rows

    def close(self):
        pass


def test_fetch_limits_request_at_cutoff(tmp_path):
    rows = _rows("2025-11-30T22:00:00Z", 8)  # último candle 23:45 → fecha 23:59:59.999
    fc = FakeClient(rows)
    meta = fetch_dev_partition(tmp_path, client=fc, start=pd.Timestamp("2025-11-30T22:00:00Z"))
    assert fc.calls[0][1] == int(DEV_CUTOFF.timestamp() * 1000)  # endTime exclusivo na origem
    assert meta["validation"]["rows"] == 8
    df = load_dev_candles(tmp_path)
    assert df["open_time"].max() + pd.Timedelta("15min") <= DEV_CUTOFF


def test_fetch_aborts_without_writing_if_source_returns_reserved(tmp_path):
    rows = _rows("2025-11-30T23:30:00Z", 3)  # inclui o candle de 2025-12-01 00:00
    with pytest.raises(ReservedPeriodError):
        fetch_dev_partition(tmp_path, client=FakeClient(rows), start=pd.Timestamp("2025-11-30T23:30:00Z"))
    assert not dev_path(tmp_path, "BTCUSDT", "15m").exists()


def test_fetch_never_overwrites(tmp_path):
    start = pd.Timestamp("2025-11-01T00:00:00Z")
    fetch_dev_partition(tmp_path, client=FakeClient(_rows("2025-11-01", 4)), start=start)
    with pytest.raises(FileExistsError):
        fetch_dev_partition(tmp_path, client=FakeClient(_rows("2025-11-01", 4)), start=start)


def test_loader_refuses_instead_of_filtering(tmp_path):
    df = rows_to_dev_frame(_rows("2025-11-30T23:30:00Z", 3))  # último candle já é reservado
    p = dev_path(tmp_path, "BTCUSDT", "15m")
    p.parent.mkdir(parents=True)
    df.to_parquet(p, index=False)
    with pytest.raises(ReservedPeriodError):
        load_dev_candles(tmp_path)


def test_loader_rejects_misaligned_and_duplicate(tmp_path):
    p = dev_path(tmp_path, "BTCUSDT", "15m")
    p.parent.mkdir(parents=True)
    for bad in ("misaligned", "duplicate"):
        rows = _rows("2025-01-01", 8)
        if bad == "misaligned":
            rows[3][0] += 7 * 60_000
            rows[3][6] += 7 * 60_000
        else:
            rows[4] = list(rows[3])
        rows_to_dev_frame(rows).to_parquet(p, index=False)
        with pytest.raises(ValueError):
            load_dev_candles(tmp_path)


def test_early_close_and_zero_volume_marked_invalid(tmp_path):
    p = dev_path(tmp_path, "BTCUSDT", "15m")
    p.parent.mkdir(parents=True)
    rows = _rows("2025-01-01", 8)
    rows[2][6] -= 6_000  # fechou 6 s antes (incidente)
    rows[5][5] = "0"
    rows_to_dev_frame(rows).to_parquet(p, index=False)
    df = load_dev_candles(tmp_path)
    assert df["valid"].tolist() == [True, True, False, True, True, False, True, True]


def test_validation_reports_gaps_and_zero_volume():
    rows = _rows("2025-01-01", 10)
    del rows[5]
    rows[2][5] = "0"
    rep = validate_dev_candles(rows_to_dev_frame(rows), "15m")
    assert rep["missing_candles"] == 1 and rep["zero_volume_candles"] == 1 and rep["structurally_ok"]
