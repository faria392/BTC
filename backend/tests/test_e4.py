"""E4, etapa 1: rótulos, vazamento e carregamento protegido (só dados sintéticos; nenhum dado real é lido)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from btcquant.data.dev_partition import DEV_CUTOFF, ReservedPeriodError, dev_path, rows_to_dev_frame
from btcquant.research import e4
from btcquant.research.e3 import grid_15m

from .test_dev_partition import _rows
from .test_e3 import _dev


def test_contract_constants_match_prereg():
    assert e4.LAST_T == pd.Timestamp("2025-11-30T23:30:00Z")
    assert e4.LAST_T + e4.Q <= DEV_CUTOFF - e4.Q  # separação de um candle antes da fronteira
    assert e4.FIRST_LABEL == pd.Timestamp("2022-01-05T00:00:00Z")
    assert e4.QUANTILES == (0.05, 0.10, 0.25, 0.50, 0.75, 0.90, 0.95)


def test_labels_formulas_and_physical_constraints():
    dev = _dev(500)
    lab = e4.extreme_labels(grid_15m(dev))
    g = dev.set_index("open_time")
    np.testing.assert_allclose(lab["u"], g["high"] / g["open"] - 1)
    np.testing.assert_allclose(lab["d"], g["low"] / g["open"] - 1)
    np.testing.assert_allclose(lab["r"], g["close"] / g["open"] - 1)
    assert (lab["u"] >= 0).all() and (lab["d"] <= 0).all()
    assert (lab["d"] <= lab["r"]).all() and (lab["r"] <= lab["u"]).all()
    assert (lab["label_end"] == lab.index + pd.Timedelta("15min")).all()


def test_high_equal_open_gives_zero_excursion():
    dev = _dev(200)
    i = 50
    dev.loc[i, "high"] = dev.loc[i, "open"] = max(dev.loc[i, "open"], dev.loc[i, "close"])
    lab = e4.extreme_labels(grid_15m(dev))
    assert lab["u"].iloc[i] == 0.0  # massa em zero: a máxima é a própria abertura


def test_invalid_candle_has_no_label():
    dev = _dev(200)
    dev.loc[60, "valid"] = False  # ex.: volume zero ou fechamento antecipado
    lab = e4.extreme_labels(grid_15m(dev))
    assert not lab["valid"].iloc[60]
    assert lab[["u", "d", "r"]].iloc[60].isna().all()


def test_incoherent_ohlc_raises_instead_of_fixing():
    dev = _dev(200)
    dev.loc[70, "high"] = dev.loc[70, "open"] * 0.99  # máxima abaixo da abertura
    with pytest.raises(e4.LabelIntegrityError):
        e4.extreme_labels(grid_15m(dev))


@pytest.mark.parametrize("scope", ["only_t", "t_and_after"])
def test_features_of_T_ignore_candle_t(scope):
    """Alterar o OHLCV do candle previsto t (e, no caso forte, de todos os seguintes) não muda as features de T."""
    dev = _dev(1200)
    t = 900
    T = dev["open_time"].iloc[t]
    pert = dev.copy()
    rows = pert.index == t if scope == "only_t" else pert.index >= t
    for col in ("open", "high", "low", "close"):
        pert.loc[rows, col] *= 1.5
    pert.loc[rows, ["volume", "quote_volume", "taker_buy_base"]] *= 7
    a, b = e4.build_e4_frame(dev), e4.build_e4_frame(pert)
    fa, fb = a.features.loc[T], b.features.loc[T]
    assert fa.notna().all()
    pd.testing.assert_series_equal(fa, fb)
    assert a.labels.loc[T, "O"] != b.labels.loc[T, "O"]  # o rótulo, por outro lado, muda


def test_features_change_when_previous_candle_changes():
    """Controle positivo: a linha T usa o candle t−1."""
    dev = _dev(1200)
    t = 900
    T = dev["open_time"].iloc[t]
    pert = dev.copy()
    pert.loc[t - 1, ["high", "close"]] *= 1.01
    a, b = e4.build_e4_frame(dev), e4.build_e4_frame(pert)
    assert not a.features.loc[T].equals(b.features.loc[T])


def test_eligible_respects_window_and_boundary():
    dev = _dev(4000)  # termina exatamente na fronteira
    fr = e4.build_e4_frame(dev)
    idx = fr.labels.index[fr.eligible]
    assert len(idx) > 0
    assert idx.max() <= e4.LAST_T
    assert (fr.labels.loc[idx, "label_end"] <= DEV_CUTOFF - e4.Q).all()
    assert not fr.eligible.loc[pd.Timestamp("2025-11-30T23:45:00Z")]


def test_loader_refuses_partition_with_blocked_candle(tmp_path):
    rows = _rows("2025-11-30T23:00:00Z", 6)  # inclui 2025-12-01 00:00 e 00:15
    path = dev_path(tmp_path, "BTCUSDT", "15m")
    path.parent.mkdir(parents=True)
    rows_to_dev_frame(rows).to_parquet(path)
    with pytest.raises(ReservedPeriodError):
        e4.load_e4_candles(tmp_path)


def test_loader_accepts_clean_partition(tmp_path):
    rows = _rows("2025-11-30T22:00:00Z", 8)
    path = dev_path(tmp_path, "BTCUSDT", "15m")
    path.parent.mkdir(parents=True)
    rows_to_dev_frame(rows).to_parquet(path)
    df = e4.load_e4_candles(tmp_path)
    assert df["open_time"].max() + pd.Timedelta("15min") <= DEV_CUTOFF
