"""Validação de qualidade de séries de candles."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .schema import interval_ms, to_epoch_ms


def quality_report(df: pd.DataFrame, interval: str, max_gap_examples: int = 20) -> dict[str, Any]:
    """Relatório de qualidade: lacunas, duplicatas, consistência OHLC, alinhamento."""
    step = pd.Timedelta(milliseconds=interval_ms(interval))
    n = len(df)
    if n == 0:
        return {"rows": 0, "ok": False, "issues": ["série vazia"]}

    t = df["open_time"]
    dup = int(t.duplicated().sum())
    misaligned = int((to_epoch_ms(t) % interval_ms(interval) != 0).sum())

    expected = pd.date_range(t.iloc[0], t.iloc[-1], freq=step)
    missing = expected.difference(pd.DatetimeIndex(t))
    gaps: list[dict[str, Any]] = []
    if len(missing):
        # agrupa timestamps ausentes consecutivos em intervalos
        miss = pd.Series(missing)
        group = (miss.diff() != step).cumsum()
        for _, g in miss.groupby(group):
            gaps.append({"start": g.iloc[0].isoformat(), "end": g.iloc[-1].isoformat(), "missing_candles": len(g)})

    o, h, low, c, v = (df[k].to_numpy() for k in ("open", "high", "low", "close", "volume"))
    nonpositive = int(((np.minimum.reduce([o, h, low, c])) <= 0).sum())
    bad_high = int((h < np.maximum(o, c) - 1e-9).sum())
    bad_low = int((low > np.minimum(o, c) + 1e-9).sum())
    nan_rows = int(df[["open", "high", "low", "close", "volume"]].isna().any(axis=1).sum())
    zero_volume = int((v == 0).sum())

    logret = np.diff(np.log(c))
    if len(logret) > 10:
        mad = np.median(np.abs(logret - np.median(logret))) or 1e-12
        extreme = int((np.abs(logret - np.median(logret)) > 20 * 1.4826 * mad).sum())
    else:
        extreme = 0

    issues = []
    if dup:
        issues.append(f"{dup} timestamps duplicados")
    if misaligned:
        issues.append(f"{misaligned} candles desalinhados do grid do intervalo")
    if len(missing):
        issues.append(f"{len(missing)} candles ausentes em {len(gaps)} lacunas")
    if nonpositive:
        issues.append(f"{nonpositive} preços não positivos")
    if bad_high or bad_low:
        issues.append(f"{bad_high + bad_low} candles com high/low inconsistentes")
    if nan_rows:
        issues.append(f"{nan_rows} linhas com valores ausentes")

    return {
        "rows": n,
        "first_open_time": t.iloc[0].isoformat(),
        "last_open_time": t.iloc[-1].isoformat(),
        "expected_rows": int(len(expected)),
        "coverage": float(n / len(expected)) if len(expected) else 0.0,
        "duplicates": dup,
        "misaligned": misaligned,
        "missing_candles": int(len(missing)),
        "gaps": gaps[:max_gap_examples],
        "gap_count": len(gaps),
        "nonpositive_prices": nonpositive,
        "inconsistent_high_low": bad_high + bad_low,
        "nan_rows": nan_rows,
        "zero_volume_candles": zero_volume,
        "extreme_returns_20mad": extreme,
        "ok": not issues,
        "issues": issues,
    }
