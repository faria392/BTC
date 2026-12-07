from __future__ import annotations

import numpy as np
import pandas as pd
import pytest


def make_candles(n: int = 3000, seed: int = 0, interval_min: int = 15, signal: float = 0.0,
                 start: str = "2024-01-01") -> pd.DataFrame:
    """Candles sintéticos OHLCV.

    ``signal > 0`` planta previsibilidade: o retorno do candle seguinte depende do
    desequilíbrio comprador (taker_buy) do candle atual — controle positivo.
    """
    rng = np.random.default_rng(seed)
    t = pd.date_range(start, periods=n, freq=f"{interval_min}min", tz="UTC", unit="us")  # igual aos dados reais (pandas 3)
    tbr = rng.uniform(0.3, 0.7, n)
    noise = rng.normal(0, 0.002, n)
    r = noise.copy()
    r[1:] += signal * (tbr[:-1] - 0.5)
    close = 50_000 * np.exp(np.cumsum(r))
    open_ = np.r_[50_000, close[:-1]]
    spread = np.abs(rng.normal(0, 0.001, n))
    high = np.maximum(open_, close) * (1 + spread)
    low = np.minimum(open_, close) * (1 - spread)
    vol = rng.uniform(50, 150, n)
    return pd.DataFrame({
        "open_time": t, "open": open_, "high": high, "low": low, "close": close, "volume": vol,
        "quote_volume": vol * close, "trades": rng.integers(100, 1000, n).astype(float),
        "taker_buy_base": vol * tbr, "taker_buy_quote": vol * tbr * close,
    })


@pytest.fixture
def candles() -> pd.DataFrame:
    return make_candles()
