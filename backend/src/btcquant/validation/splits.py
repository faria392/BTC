"""Divisões temporais: holdout final + walk-forward com purge/embargo.

Regra de purge (baseada em tempo, robusta a lacunas):
    uma amostra de treino i só pode ser usada para testar a partir da amostra s
    se o seu rótulo já estiver totalmente observado no instante de decisão de s:

        open_time[i] + (1 + h) * step  <=  open_time[s] + step
    ⇔   open_time[i]                   <=  open_time[s] - h * step

``embargo_bars`` adiciona uma folga extra (útil com features de memória longa
ou rótulos sobrepostos de horizonte > 1).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Fold:
    fold: int
    train_idx: np.ndarray
    test_idx: np.ndarray

    def describe(self, times: pd.Index) -> dict:
        return {
            "fold": self.fold,
            "train_start": times[self.train_idx[0]].isoformat(),
            "train_end": times[self.train_idx[-1]].isoformat(),
            "train_n": int(len(self.train_idx)),
            "test_start": times[self.test_idx[0]].isoformat(),
            "test_end": times[self.test_idx[-1]].isoformat(),
            "test_n": int(len(self.test_idx)),
        }


def holdout_split(times: pd.DatetimeIndex, holdout_frac: float) -> tuple[np.ndarray, np.ndarray]:
    """Separa o período final intocado. Retorna (dev_idx, holdout_idx)."""
    if not 0 <= holdout_frac < 0.5:
        raise ValueError("holdout_frac deve estar em [0, 0.5)")
    n = len(times)
    cut = int(round(n * (1 - holdout_frac)))
    return np.arange(0, cut), np.arange(cut, n)


def walk_forward(
    times: pd.DatetimeIndex,
    step: pd.Timedelta,
    horizon: int,
    n_folds: int = 5,
    min_train_frac: float = 0.4,
    max_train_bars: int | None = None,
    embargo_bars: int = 0,
) -> list[Fold]:
    """Walk-forward expansivo (ou janela deslizante se ``max_train_bars``)."""
    times = pd.DatetimeIndex(times)
    if not times.is_monotonic_increasing:
        raise ValueError("times precisa estar em ordem crescente")
    n = len(times)
    first_test = int(n * min_train_frac)
    edges = np.linspace(first_test, n, n_folds + 1, dtype=int)
    folds: list[Fold] = []
    purge = (horizon + embargo_bars) * step
    for k, (a, b) in enumerate(zip(edges[:-1], edges[1:], strict=True)):
        if b <= a:
            continue
        # comparação entre Timestamps (independe da resolução interna ns/us)
        train_end = int(times.searchsorted(times[a] - purge, side="right"))
        train_start = max(0, train_end - max_train_bars) if max_train_bars else 0
        train_idx = np.arange(train_start, train_end)
        if len(train_idx) == 0:
            continue
        folds.append(Fold(k, train_idx, np.arange(a, b)))
    return folds
