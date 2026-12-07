from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from btcquant.validation.splits import holdout_split, walk_forward

STEP = pd.Timedelta(minutes=15)


def _times(n=1000, drop=()):
    t = pd.date_range("2024-01-01", periods=n, freq=STEP, tz="UTC")
    return t.delete(list(drop)) if drop else t


@pytest.mark.parametrize("h", [1, 4, 16])
def test_purge_respects_label_horizon(h):
    times = _times(2000, drop=range(700, 720))
    folds = walk_forward(times, STEP, horizon=h, n_folds=5, min_train_frac=0.3, embargo_bars=2)
    assert len(folds) == 5
    for f in folds:
        test_start = times[f.test_idx[0]]
        last_train = times[f.train_idx[-1]]
        # rótulo do último treino termina antes da decisão do primeiro teste
        assert last_train + (1 + h) * STEP <= test_start + STEP - 2 * STEP
        assert f.train_idx.max() < f.test_idx.min()
    tests = np.concatenate([f.test_idx for f in folds])
    assert len(tests) == len(np.unique(tests))
    assert np.all(np.diff(tests) == 1)


def test_rolling_window():
    folds = walk_forward(_times(), STEP, 1, n_folds=3, min_train_frac=0.5, max_train_bars=200)
    assert all(len(f.train_idx) <= 200 for f in folds)


def test_holdout_is_last_block():
    dev, ho = holdout_split(_times(), 0.2)
    assert dev[-1] + 1 == ho[0] and len(ho) == 200
    with pytest.raises(ValueError):
        holdout_split(_times(), 0.6)


def test_purge_with_microsecond_resolution_index():
    """Regressão: pandas 3 usa resolução em µs; o purge não pode depender da unidade interna."""
    times = _times(1000).as_unit("us")
    folds = walk_forward(times, STEP, horizon=4, n_folds=3, min_train_frac=0.5)
    for f in folds:
        assert times[f.train_idx[-1]] <= times[f.test_idx[0]] - 4 * STEP
        assert f.train_idx.max() < f.test_idx.min()
