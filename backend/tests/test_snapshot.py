"""Snapshots congelados (E6): caminho, corte exclusivo na origem, nunca sobrescreve, carregador recusa candles após o corte."""

from __future__ import annotations

import pandas as pd
import pytest

from btcquant.data.dev_partition import ReservedPeriodError, rows_to_dev_frame
from btcquant.data.snapshot import fetch_snapshot, load_snapshot, snapshot_path

STEP5 = 5 * 60_000
CUT = pd.Timestamp("2026-12-08T00:00:00Z")


def rows5(start: str, n: int) -> list[list]:
    t0 = int(pd.Timestamp(start).timestamp() * 1000)
    return [[t0 + i * STEP5, "100", "101", "99", "100.5", "10", t0 + (i + 1) * STEP5 - 1, "1000", 50, "5", "500", "0"]
            for i in range(n)]


class Fake:
    def __init__(self, rows):
        self.rows, self.calls = rows, []

    def iter_klines(self, symbol, interval, start_ms, end_ms=None):
        self.calls.append((interval, start_ms, end_ms))
        yield from self.rows


def test_fetch_5m_native_with_cutoff_at_source(tmp_path):
    fc = Fake(rows5("2026-12-07T23:30:00Z", 6))  # último candle 23:55 → fecha 23:59:59.999
    meta = fetch_snapshot(tmp_path, "e6", "5m", CUT, start=pd.Timestamp("2026-12-07T23:30:00Z"), client=fc)
    assert fc.calls == [("5m", int(pd.Timestamp("2026-12-07T23:30Z").timestamp() * 1000), int(CUT.timestamp() * 1000))]
    assert snapshot_path(tmp_path, "e6", "BTCUSDT", "5m").exists()
    assert meta["validation"]["rows"] == 6 and meta["interval"] == "5m"
    df = load_snapshot(tmp_path, "e6", "5m", CUT)
    assert df["open_time"].max() == pd.Timestamp("2026-12-07T23:55Z")
    with pytest.raises(FileExistsError):
        fetch_snapshot(tmp_path, "e6", "5m", CUT, start=pd.Timestamp("2026-12-07T23:30:00Z"), client=fc)


def test_loader_refuses_candles_after_cutoff(tmp_path):
    path = snapshot_path(tmp_path, "e6", "BTCUSDT", "5m")
    path.parent.mkdir(parents=True)
    rows_to_dev_frame(rows5("2026-12-07T23:50:00Z", 3)).to_parquet(path)  # inclui 2026-12-08 00:00
    with pytest.raises(ReservedPeriodError):
        load_snapshot(tmp_path, "e6", "5m", CUT)


def test_source_returning_rows_beyond_cutoff_writes_nothing(tmp_path):
    with pytest.raises(ReservedPeriodError):
        fetch_snapshot(tmp_path, "e6", "5m", CUT, start=pd.Timestamp("2026-12-07T23:50:00Z"),
                       client=Fake(rows5("2026-12-07T23:50:00Z", 3)))
    assert not snapshot_path(tmp_path, "e6", "BTCUSDT", "5m").exists()


def test_invalid_snapshot_name():
    with pytest.raises(ValueError):
        snapshot_path(pd.__file__, "../x", "BTCUSDT", "5m")
