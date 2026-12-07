"""Indicadores técnicos **causais** (cada valor em t usa apenas dados até t).

Todas as funções recebem Series alinhadas a um grid regular de tempo.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def log_return(close: pd.Series, n: int = 1) -> pd.Series:
    return np.log(close / close.shift(n))


def ema(s: pd.Series, span: int) -> pd.Series:
    return s.ewm(span=span, adjust=False, min_periods=span).mean()


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).mean()


def realized_vol(close: pd.Series, n: int) -> pd.Series:
    return log_return(close).rolling(n, min_periods=n).std()


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    """RSI de Wilder em [0, 1]."""
    d = close.diff()
    gain = d.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    loss = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    total = gain + loss
    return (gain / total).where(total > 0, 0.5)


def atr(high: pd.Series, low: pd.Series, close: pd.Series, n: int = 14) -> pd.Series:
    prev = close.shift(1)
    tr = pd.concat([high - low, (high - prev).abs(), (low - prev).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def macd_hist(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.Series:
    line = ema(close, fast) - ema(close, slow)
    return line - line.ewm(span=signal, adjust=False, min_periods=signal).mean()


def zscore(s: pd.Series, n: int) -> pd.Series:
    m = s.rolling(n, min_periods=n).mean()
    sd = s.rolling(n, min_periods=n).std()
    return (s - m) / sd.replace(0, np.nan)


def rolling_autocorr(r: pd.Series, n: int, lag: int = 1) -> pd.Series:
    return r.rolling(n, min_periods=n).corr(r.shift(lag))


def rolling_vwap(quote_volume: pd.Series, volume: pd.Series, n: int) -> pd.Series:
    return quote_volume.rolling(n, min_periods=n).sum() / volume.rolling(n, min_periods=n).sum()
