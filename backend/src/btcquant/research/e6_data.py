"""E6 — dados, features, rótulos e calendário (docs/PREREG_E6_5M.md, v2).

Linha ``t`` = candle-base ``t`` (5m ou 15m), decisão em ``T = open_time[t] + passo`` (fechamento de ``t``).
- Features: ``build_dataset`` (candles fechados até ``T``; contexto 1h/4h só com blocos completos e fechados).
- Direção: entrada ``open[t+1]``, saída ``open[t+2]`` (imediata); atraso de 1 candle: ``open[t+2] → open[t+3]``.
- Latência L (min) com candles de 1m: entrada ``open_1m(T + L)``, saída ``open[t+2]`` (mesma oportunidade, restante do candle).
- Extremos do candle ``t+1`` relativos à sua abertura: ``u``, ``d``, ``r``.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from ..data.schema import CANDLE_COLUMNS
from ..data.snapshot import load_snapshot
from ..features.build import DatasetSpec, build_dataset

CUTOFF = pd.Timestamp("2026-12-08T00:00:00Z")
DATA_START = pd.Timestamp("2021-12-08T00:00:00Z")
INITIAL_TRAIN_END = pd.Timestamp("2023-01-01T00:00:00Z")
FIRST_TEST = pd.Timestamp("2023-07-01T00:00:00Z")
LAST_TEST_END = pd.Timestamp("2026-12-01T00:00:00Z")
STEP = {"5m": pd.Timedelta("5min"), "15m": pd.Timedelta("15min")}
LATENCIES_MIN = {"5m": (1, 2), "15m": (1, 5)}
HTF = ("1h", "4h")
PERIODS = [("P1", "2023-07-01", "2024-01-01"), ("P2", "2024-01-01", "2024-07-01"), ("P3", "2024-07-01", "2025-01-01"),
           ("P4", "2025-01-01", "2025-07-01"), ("P5", "2025-07-01", "2026-01-01"), ("P6", "2026-01-01", "2026-12-01")]


def add_months(t: pd.Timestamp, m: int) -> pd.Timestamp:
    return (t + pd.DateOffset(months=m)).normalize()


def test_months() -> list[pd.Timestamp]:
    out, m = [], FIRST_TEST
    while m < LAST_TEST_END:
        out.append(m)
        m = add_months(m, 1)
    return out


def in_block(T: pd.Series | pd.DatetimeIndex, a: pd.Timestamp | None, b: pd.Timestamp, step: pd.Timedelta) -> np.ndarray:
    """Decisão T usável em [a, b): T ≥ a e T + 2 passos (fim do rótulo mais longo) ≤ b − 1 passo."""
    T = pd.DatetimeIndex(T)
    ok = T + 3 * step <= b
    if a is not None:
        ok &= T >= a
    return np.asarray(ok)


@dataclass
class TFData:
    interval: str
    step: pd.Timedelta
    frame: pd.DataFrame  # índice = open_time de t; features + rótulos + T
    base_cols: list[str]
    htf_cols: list[str]
    grid: pd.DataFrame  # candles válidos em grade regular (NaN = ausente/inválido)


def valid_candles(df: pd.DataFrame) -> pd.DataFrame:
    """Candles válidos no esquema canônico (inválidos viram ausentes, nunca interpolados)."""
    return df.loc[df["valid"], [c for c in CANDLE_COLUMNS if c in df.columns]].reset_index(drop=True)


def build_tf(candles_valid: pd.DataFrame, interval: str, m1_open: pd.Series | None = None) -> TFData:
    step = STEP[interval]
    ds, cols_all = build_dataset(candles_valid, DatasetSpec(interval, 1, HTF))
    _, cols_base = build_dataset(candles_valid.tail(5000), DatasetSpec(interval, 1, ()))  # só para a lista de colunas
    htf_cols = [c for c in cols_all if c not in cols_base]
    g = candles_valid.set_index("open_time")[["open", "high", "low", "close"]]
    grid = g.reindex(pd.date_range(g.index[0], g.index[-1], freq=step, name="open_time"))
    f = ds.copy()
    f["T"] = f.index + step
    o = grid["open"]
    nxt = grid.shift(-1).reindex(f.index)  # candle t+1
    f["o1"] = nxt["open"]
    f["o2"] = o.shift(-2).reindex(f.index)
    f["o3"] = o.shift(-3).reindex(f.index)
    f["r"] = f["o2"] / f["o1"] - 1  # direção, entrada imediata
    f["r_delay"] = f["o3"] / f["o2"] - 1  # atraso de 1 candle (outra oportunidade)
    f["y"] = (f["r"] > 0).astype(float).where(f["r"].notna())
    f["u"] = nxt["high"] / nxt["open"] - 1
    f["d"] = nxt["low"] / nxt["open"] - 1
    f["rc"] = nxt["close"] / nxt["open"] - 1
    if m1_open is not None:
        for L in LATENCIES_MIN[interval]:
            e = m1_open.reindex(pd.DatetimeIndex(f["T"]) + pd.Timedelta(minutes=L)).to_numpy()
            f[f"r_lat{L}"] = f["o2"].to_numpy() / e - 1
    f = f[f["r"].notna() & f["u"].notna()]
    return TFData(interval, step, f, cols_base, htf_cols, grid)


def load_tf(data_dir: Path, interval: str, with_1m: bool = True) -> TFData:
    c = load_snapshot(data_dir, "e6", interval, CUTOFF)
    m1 = None
    if with_1m:
        try:
            d1 = load_snapshot(data_dir, "e6", "1m", CUTOFF)
            d1 = d1[d1["valid"]]
            m1 = d1.set_index("open_time")["open"]
        except FileNotFoundError:
            m1 = None
    return build_tf(valid_candles(c), interval, m1)


def period_of(T: pd.Series) -> np.ndarray:
    out = np.full(len(T), "", dtype=object)
    for name, a, b in PERIODS:
        m = (T >= pd.Timestamp(a, tz="UTC")) & (T < pd.Timestamp(b, tz="UTC"))
        out[np.asarray(m)] = name
    return out
