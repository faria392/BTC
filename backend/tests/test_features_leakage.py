"""Testes de causalidade: nenhuma feature pode depender de dados posteriores à decisão."""

from __future__ import annotations

import numpy as np
import pandas as pd

from btcquant.features.build import (
    DatasetSpec,
    build_dataset,
    htf_features,
    resample_closed,
)


def _perturb_after(candles: pd.DataFrame, k: int, seed: int = 99) -> pd.DataFrame:
    """Altera aleatoriamente todos os candles a partir do índice k."""
    rng = np.random.default_rng(seed)
    out = candles.copy()
    m = len(out) - k
    factor = np.exp(rng.normal(0, 0.05, m))
    for col in ("open", "high", "low", "close"):
        out.loc[k:, col] = out.loc[k:, col].to_numpy() * factor
    out.loc[k:, "volume"] = out.loc[k:, "volume"].to_numpy() * rng.uniform(0.1, 10, m)
    out.loc[k:, "taker_buy_base"] = out.loc[k:, "volume"].to_numpy() * rng.uniform(0, 1, m)
    out.loc[k:, "quote_volume"] = out.loc[k:, "volume"] * out.loc[k:, "close"]
    return out


def test_features_do_not_change_when_future_changes(candles):
    spec = DatasetSpec("15m", 1, ("1h", "4h"))
    base, cols = build_dataset(candles, spec)
    for k in (1500, 2000, 2501, 2777):  # cortes alinhados e desalinhados com 1h/4h
        cut_time = candles["open_time"].iloc[k]
        pert, _ = build_dataset(_perturb_after(candles, k), spec)
        # linhas cuja decisão (fechamento) ocorre até o início do candle k
        known = base.index[base["decision_time"] <= cut_time]
        assert len(known) > 100
        pd.testing.assert_frame_equal(base.loc[known, cols], pert.loc[known, cols], check_exact=False, rtol=1e-12)


def test_label_uses_next_opens(candles):
    spec = DatasetSpec("15m", 3, ())
    ds, _ = build_dataset(candles, spec)
    c = candles.set_index("open_time")
    t = ds.index[500]
    pos = c.index.get_loc(t)
    expected = np.log(c["open"].iloc[pos + 4] / c["open"].iloc[pos + 1])
    assert np.isclose(ds.loc[t, "fwd_logret"], expected)
    assert ds.loc[t, "decision_time"] == t + pd.Timedelta(minutes=15)


def test_resample_drops_incomplete_buckets(candles):
    df = candles.drop(index=[10]).reset_index(drop=True)  # remove um candle de 15m
    h1 = resample_closed(df, "15m", "1h")
    missing_bucket = candles["open_time"].iloc[10].floor("1h")
    assert missing_bucket not in h1.index
    full = resample_closed(candles, "15m", "1h")
    assert len(full) == len(candles) // 4


def test_htf_available_only_after_close(candles):
    hf = htf_features(candles, "15m", "1h")
    # disponível exatamente no fechamento do candle de 1h
    assert ((hf["available_at"].dt.minute == 0) & (hf["available_at"].dt.second == 0)).all()
    spec = DatasetSpec("15m", 1, ("1h",))
    ds, _ = build_dataset(candles, spec)
    # decisão às 10:15 deve usar o candle de 1h 09:00–10:00, não o 10:00–11:00 (ainda aberto)
    row = ds[ds["decision_time"].dt.minute == 15].iloc[50]
    expected_src = row["decision_time"].floor("1h") - pd.Timedelta(hours=1)
    h1 = resample_closed(candles, "15m", "1h")
    ret1 = np.log(h1["close"] / h1["close"].shift(1))
    assert np.isclose(row["1h_ret_1"], ret1.loc[expected_src])


def test_gap_rows_are_excluded(candles):
    df = candles.drop(index=range(1000, 1003)).reset_index(drop=True)
    ds, _ = build_dataset(df, DatasetSpec("15m", 1, ()))
    gap_end = candles["open_time"].iloc[1003]
    after = ds.index[(ds.index >= gap_end) & (ds.index < gap_end + pd.Timedelta(minutes=15 * 99))]
    assert len(after) == 0  # aquecimento reiniciado após a lacuna
