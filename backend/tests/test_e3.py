"""E3: contrato temporal, fronteira, agregação estrita, causalidade e política (dados sintéticos)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from btcquant.data.dev_partition import DEV_CUTOFF
from btcquant.features.build import base_features
from btcquant.research import e3
from btcquant.research.e3_stats import mean_test

from .conftest import make_candles


def _dev(n=4000, end=DEV_CUTOFF, seed=1):
    start = end - pd.Timedelta("15min") * n
    df = make_candles(n, seed=seed, start=str(start.tz_convert(None)))
    df["open_time"] = pd.date_range(start, periods=n, freq="15min", tz="UTC")
    df["close_time"] = df["open_time"] + pd.Timedelta("15min") - pd.Timedelta("1ms")
    df["valid"] = True
    return df


def test_scaled_features_k1_matches_original():
    g = _dev(1500).set_index("open_time")
    a = base_features(g)
    b = e3.scaled_features(g, 1)
    for c in a.columns:
        pd.testing.assert_series_equal(a[c], b[c], check_names=False)


def test_strict_aggregation_requires_all_four_valid():
    dev = _dev(800)
    hour = dev["open_time"].iloc[400].floor("h")
    dev.loc[dev["open_time"] == hour + pd.Timedelta("30min"), "valid"] = False
    g1h = e3.aggregate_strict(e3.grid_15m(dev), "1h")
    assert g1h.loc[hour].isna().all()
    nxt = hour + pd.Timedelta("1h")
    sub = dev[(dev.open_time >= nxt) & (dev.open_time < nxt + pd.Timedelta("1h"))]
    assert g1h.loc[nxt, "open"] == sub["open"].iloc[0] and g1h.loc[nxt, "close"] == sub["close"].iloc[-1]
    assert g1h.loc[nxt, "high"] == sub["high"].max() and g1h.loc[nxt, "volume"] == pytest.approx(sub["volume"].sum())


def test_boundary_and_contract():
    data = e3.build_e3_data(_dev(4000))
    lab = data.labels
    assert lab.index.max() <= e3.LAST_DECISION == DEV_CUTOFF - pd.Timedelta("2h")
    assert (lab["exit_time"] + pd.Timedelta("15min") < DEV_CUTOFF).all()  # inclusive a saída atrasada
    assert (lab.index.minute == 0).all()
    ok = lab["r"].notna()
    np.testing.assert_allclose(lab.loc[ok, "r"], lab.loc[ok, "exit_open"] / lab.loc[ok, "entry_open"] - 1)


def test_block_mask_purge_and_gap():
    b = pd.Timestamp("2024-01-01", tz="UTC")
    t = pd.DatetimeIndex([b - pd.Timedelta(h, "h") for h in (3, 2, 1)] + [b])
    assert e3.block_mask(t, None, b).tolist() == [True, True, False, False]


def test_features_are_causal_for_all_bases():
    dev = _dev(3000)
    cut = dev["open_time"].iloc[2000].floor("h")
    pert = dev.copy()
    late = pert["open_time"] >= cut
    for c in ("open", "high", "low", "close"):
        pert.loc[late, c] *= 1.37
    pert.loc[late, "volume"] *= 3
    a, b = e3.build_e3_data(dev, ()), e3.build_e3_data(pert, ())
    for base in ("cand_nat", "ref_nat", "ref_mem"):
        fa, fb = a.features[base], b.features[base]
        idx = fa.index[(fa.index <= cut) & a.valid[base]]
        assert len(idx) > 0
        pd.testing.assert_frame_equal(fa.loc[idx], fb.loc[idx])


def test_ref_mem_returns_equal_candidate_returns_at_full_hours():
    data = e3.build_e3_data(_dev(3000), ())
    ok = data.valid["cand_nat"] & data.valid["ref_mem"]
    fm, fc = data.features["ref_mem"].loc[ok], data.features["cand_nat"].loc[ok]
    for c in ("ret_1", "ret_2", "ret_4", "ret_12", "ret_48", "vwap_dev_96"):
        np.testing.assert_allclose(fm[c], fc[c], rtol=1e-9)
    # médias/desvios de fechamentos amostrados a cada 15m ≠ a cada 1h: não coincidem (documentado)
    for c in ("zscore_20", "dist_sma_96", "vol_20"):
        assert not np.allclose(fm[c], fc[c])


def test_three_class_and_costs():
    r = np.array([0.003, 0.0001, -0.004, 0.0023, -0.0023])
    assert e3.three_class(r, 0.0023).tolist() == [2, 1, 0, 1, 1]
    net = e3.net_trade_return(np.array([100.0]), np.array([100.0]), e3.COSTS[23])
    assert net[0] == pytest.approx(-0.0023, abs=2e-6)


def test_daily_returns_include_flat_days_and_compound():
    days = pd.date_range("2024-01-01", periods=3, freq="D", tz="UTC")
    t = pd.DatetimeIndex(["2024-01-01 01:00", "2024-01-01 02:00", "2024-01-03 05:00"], tz="UTC")
    d = e3.daily_returns(t, np.array([0.01, -0.02, 0.005]), np.array([True, True, False]), days)
    assert d.tolist() == pytest.approx([1.01 * 0.98 - 1, 0.0, 0.0])


def test_select_tau_goes_flat_when_nothing_positive():
    days = pd.date_range("2024-01-01", periods=40, freq="D", tz="UTC")
    t = pd.date_range("2024-01-01", periods=40 * 24, freq="h", tz="UTC")
    entry = np.full(len(t), 100.0)
    tau, table = e3.select_tau(np.full(len(t), 0.01), (entry, entry * 0.999), t, e3.COSTS[23], 0.0023, days)
    assert tau is None and all(row["trades"] == len(t) for row in table)
    tau, _ = e3.select_tau(np.full(len(t), 0.01), (entry, entry * 1.01), t, e3.COSTS[23], 0.0023, days)
    assert tau == 20  # empate entre taus (todos operam igual) → maior tau


def test_payoff_map_monotone_data():
    s = np.linspace(0, 1, 1000)
    g = e3.payoff_map(s, s * 0.01)
    assert g(np.array([0.05])) < g(np.array([0.95]))


def test_mean_test_never_zero_and_coherent():
    rng = np.random.default_rng(0)
    x = rng.normal(0.01, 0.01, 500)
    res = mean_test(x, 7, 19999, 1, 0.05 / 129)  # B do pré-registro
    assert res["p_one_sided"] >= 1 / 20000
    assert (res["p_one_sided"] < 0.05 / 129) == (res["lb_adj"] > 0)
    # com B pequeno o p mínimo (1/(B+1)) não alcança α/129: por isso B = 19.999 (achado J)
    assert 1 / 2000 > 0.05 / 129 > 1 / 20000


@pytest.mark.parametrize("target", ["binary", "three_class", "regression"])
def test_lightgbm_and_xgboost_fit(target):
    """Regressão: no Windows o LightGBM quebrava conforme a ordem de importação (ver nota em e3.py)."""
    rng = np.random.default_rng(0)
    X, r = rng.normal(size=(3000, 6)), rng.normal(0, 0.007, 3000)
    for model in ("lightgbm", "xgboost"):
        f = e3.fit_model(target, model, X, r, 0.0023)
        assert np.isfinite(f.score(X[:10])).all()
