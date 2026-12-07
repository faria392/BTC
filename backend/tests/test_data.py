from __future__ import annotations

import httpx
import pandas as pd

from btcquant.data.binance import BinanceClient
from btcquant.data.quality import quality_report
from btcquant.data.schema import interval_ms
from btcquant.data.store import CandleStore, SeriesKey

STEP = interval_ms("15m")
T0 = 1_700_000_100_000 - (1_700_000_100_000 % STEP)


def kline(t):
    return [t, "100", "101", "99", "100.5", "10", t + STEP - 1, "1005", 50, "6", "603", "0"]


def make_client(n_total: int, server_now: int, fail_first: bool = False) -> tuple[BinanceClient, list]:
    calls = []
    state = {"failed": not fail_first}

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req.url.path)
        if req.url.path == "/api/v3/time":
            return httpx.Response(200, json={"serverTime": server_now})
        if not state["failed"]:
            state["failed"] = True
            return httpx.Response(429, headers={"Retry-After": "0"})
        start = int(req.url.params["startTime"])
        limit = int(req.url.params["limit"])
        times = [T0 + i * STEP for i in range(n_total)]
        batch = [kline(t) for t in times if t >= start][:limit]
        return httpx.Response(200, json=batch)

    client = BinanceClient(client=httpx.Client(base_url="https://x", transport=httpx.MockTransport(handler)),
                           backoff_base=0)
    return client, calls


def test_pagination_and_open_candle_dropped():
    n = 2500
    last_open = T0 + (n - 1) * STEP
    client, calls = make_client(n, server_now=last_open + 60_000)  # último candle em formação
    df = client.fetch_closed_klines("BTCUSDT", "15m", T0)
    assert len(df) == n - 1
    assert calls.count("/api/v3/klines") == 3
    assert df["open_time"].is_monotonic_increasing and not df["open_time"].duplicated().any()


def test_retry_on_rate_limit():
    client, calls = make_client(10, server_now=T0 + 100 * STEP, fail_first=True)
    df = client.fetch_closed_klines("BTCUSDT", "15m", T0)
    assert len(df) == 10
    assert calls.count("/api/v3/klines") == 2


def test_quality_detects_gaps_and_bad_ohlc(candles):
    bad = candles.drop(index=[5, 6, 50]).reset_index(drop=True)
    bad.loc[10, "high"] = bad.loc[10, "low"] - 1
    rep = quality_report(bad, "15m")
    assert rep["missing_candles"] == 3 and rep["gap_count"] == 2
    assert rep["inconsistent_high_low"] >= 1 and not rep["ok"]
    assert quality_report(candles, "15m")["ok"]


def test_store_upsert_dedups(tmp_path, candles):
    store = CandleStore(tmp_path)
    key = SeriesKey("test", "BTCUSDT", "15m")
    store.upsert(key, candles.iloc[:100])
    revised = candles.iloc[50:150].copy()
    revised["close"] += 1
    merged = store.upsert(key, revised)
    assert len(merged) == 150
    assert merged.loc[merged["open_time"] == candles["open_time"].iloc[60], "close"].item() == candles["close"].iloc[60] + 1
    assert store.meta(key)["rows"] == 150
    assert isinstance(store.load(key)["open_time"].dtype, pd.DatetimeTZDtype)
