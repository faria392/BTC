"""E6 (base 5m): calendário, causalidade, latência, política, conformal, toque, coerência e manifesto — só dados sintéticos."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from btcquant.research import e6_direction as dirm
from btcquant.research import e6_extremes as ext
from btcquant.research.e6_data import STEP, build_tf, in_block, test_months
from btcquant.research.e6_stats import auc_components, holm, pinball

from .conftest import make_candles

S5 = STEP["5m"]


def synth5(n=4000, seed=3):
    df = make_candles(n, seed=seed, interval_min=5, start="2024-01-01")
    return df


def m1_from(c5: pd.DataFrame) -> pd.Series:
    """Abertura de 1m sintética: em cada candle de 5m, interpola open → close (só para testar o alinhamento)."""
    rows = {}
    for t, o, cl in zip(c5["open_time"], c5["open"], c5["close"], strict=True):
        for k in range(5):
            rows[t + pd.Timedelta(minutes=k)] = o + (cl - o) * k / 5
    return pd.Series(rows).sort_index()


def test_calendar_and_purge():
    ms = test_months()
    assert ms[0] == pd.Timestamp("2023-07-01T00:00Z") and ms[-1] == pd.Timestamp("2026-11-01T00:00Z") and len(ms) == 41
    b = pd.Timestamp("2024-02-01T00:00Z")
    T = pd.DatetimeIndex([b - 4 * S5, b - 3 * S5, b - 2 * S5])
    assert list(in_block(T, None, b, S5)) == [True, True, False]  # T + 3 passos ≤ b


def test_features_causal_labels_and_latency():
    c = synth5()
    m1 = m1_from(c)
    d = build_tf(c, "5m", m1)
    f = d.frame
    t = f.index[2000]
    i = int(np.where(c["open_time"] == t)[0][0])
    pert = c.copy()
    pert.loc[i + 1:, ["open", "high", "low", "close"]] *= 1.3  # candle t+1 em diante
    d2 = build_tf(pert, "5m", m1_from(pert))
    pd.testing.assert_series_equal(f.loc[t, d.base_cols + d.htf_cols], d2.frame.loc[t, d.base_cols + d.htf_cols])
    row = f.loc[t]
    assert row["T"] == t + S5
    assert row["r"] == pytest.approx(c.loc[i + 2, "open"] / c.loc[i + 1, "open"] - 1)
    assert row["r_delay"] == pytest.approx(c.loc[i + 3, "open"] / c.loc[i + 2, "open"] - 1)
    assert row["u"] == pytest.approx(c.loc[i + 1, "high"] / c.loc[i + 1, "open"] - 1)
    entry1 = m1[row["T"] + pd.Timedelta(minutes=1)]
    assert row["r_lat1"] == pytest.approx(c.loc[i + 2, "open"] / entry1 - 1)  # entra 1 min depois, sai no mesmo ponto


def test_htf_context_uses_only_closed_blocks():
    c = synth5()
    d = build_tf(c, "5m")
    f = d.frame
    t = f.index[2500]
    i = int(np.where(c["open_time"] == t)[0][0])
    pert = c.copy()
    pert.loc[i + 1:i + 12, ["open", "high", "low", "close"]] *= 0.7  # resto da hora em curso
    d2 = build_tf(pert, "5m")
    pd.testing.assert_series_equal(f.loc[t, d.htf_cols], d2.frame.loc[t, d.htf_cols])


def test_extreme_features_are_causal():
    c = synth5(12000)  # > 28 dias (janela sazonal) + 7 dias
    d = build_tf(c, "5m")
    e = ext.ext_features(d)
    t = e.dropna().index[100]
    i = int(np.where(c["open_time"] == t)[0][0])
    pert = c.copy()
    pert.loc[i + 1:, "high"] *= 1.2
    pert.loc[i + 1:, "low"] *= 0.8
    e2 = ext.ext_features(build_tf(pert, "5m"))
    pd.testing.assert_series_equal(e.loc[t], e2.loc[t])


def test_policy_goes_flat_without_enough_positive_trades():
    T = pd.Series(pd.date_range("2024-01-01", periods=500, freq="5min", tz="UTC"))
    g = np.full(500, 0.0010)  # 10 bps < 23 bps de custo
    r = np.full(500, 0.0010)
    days = dirm.block_days(pd.Timestamp("2024-01-01", tz="UTC"), pd.Timestamp("2024-01-03", tz="UTC"))
    assert dirm.select_tau(g, r, T, 0.0023, days) is None
    g2 = np.full(500, 0.0050)
    r2 = np.full(500, 0.0040)
    assert dirm.select_tau(g2, r2, T, 0.0023, days) == 0.0020  # todas as τ positivas e iguais → maior τ


def test_net_return_and_daily_compounding():
    assert dirm.net_return(np.array([0.0]), 0.0023)[0] == pytest.approx((1 - 0.00115) / (1 + 0.00115) - 1)
    T = pd.Series(pd.to_datetime(["2024-01-01 01:00", "2024-01-01 02:00"], utc=True))
    days = dirm.block_days(pd.Timestamp("2024-01-01", tz="UTC"), pd.Timestamp("2024-01-03", tz="UTC"))
    dn = dirm.daily_net(T, np.array([0.01, 0.02]), np.array([True, True]), days)
    assert dn.iloc[0] == pytest.approx(1.01 * 1.02 - 1) and dn.iloc[1] == 0.0


def test_payoff_map_constant_score_single_bin():
    g = dirm.payoff_map(np.full(100, 0.5), np.linspace(-1, 1, 100))
    assert np.allclose(g(np.array([0.1, 0.9])), 0.0)


def test_conformal_restores_coverage_on_iid_data():
    rng = np.random.default_rng(1)
    n = 20000
    y = rng.normal(size=n)
    sig = np.ones(n)
    q = np.tile(np.array([-0.5] * 7), (n, 1))  # quantis brutos ruins
    cal = np.zeros(n, bool)
    cal[:10000] = True
    adj = ext.conformal(q, y, sig, cal)
    cov = [(y[~cal] <= adj[~cal, j]).mean() for j in range(7)]
    assert np.allclose(cov, ext.TAUS, atol=0.015)


def test_postprocess_coherence():
    rng = np.random.default_rng(2)
    q = {k: rng.normal(size=(50, 7)) for k in ("u", "d", "rc")}
    p = ext.postprocess(q)
    assert (p["u"] >= 0).all() and (p["d"] <= 0).all()
    assert (np.diff(p["u"], axis=1) >= 0).all() and (np.diff(p["rc"], axis=1) >= 0).all()
    assert ((p["rc"] >= p["d"]) & (p["rc"] <= p["u"])).all()


def test_touch_probability_interpolation_and_tails():
    qs = np.array([[0.0005, 0.0008, 0.0012, 0.0020, 0.0030, 0.0045, 0.0060]])
    assert ext.touch_prob(qs, 0.0020, True)[0] == pytest.approx(0.5)
    assert ext.touch_prob(qs, 0.0010, True)[0] == pytest.approx(1 - (0.10 + 0.5 * 0.15))
    assert ext.touch_prob(qs, 0.0001, True)[0] == pytest.approx(0.975)
    assert ext.touch_prob(qs, 0.0100, True)[0] == pytest.approx(0.025)
    dq = -qs[:, ::-1]
    assert ext.touch_prob(dq, -0.0020, False)[0] == pytest.approx(0.5)


def test_stats_helpers():
    y = np.array([0, 0, 1, 1])
    a, c = auc_components(np.array([0.1, 0.4, 0.35, 0.8]), y)
    assert a == pytest.approx(0.75) and c.sum() / 2 == pytest.approx(0.75)
    assert pinball(np.array([1.0]), np.array([0.0]), 0.9)[0] == pytest.approx(0.9)
    assert holm({"a": 0.001, "b": 0.03, "c": 0.04}) == {"a": True, "b": False, "c": False}


def test_manifest_hash_and_configs():
    from btcquant.research.e6_run import manifest
    m = manifest()
    assert set(m["configs"]) == set(dirm.CONFIGS) | set(ext.CONFIGS)
    assert m["k_cumulative"] == 155


def test_live_extremes_prediction_is_for_next_candle_and_coherent():
    from btcquant.research.e6_live import live_tf, predict_extremes_live

    c = synth5(12000).drop(columns=[], errors="ignore")
    d = live_tf(c.assign(valid=True).drop(columns=["valid"]), "5m")
    e = ext.ext_features(d)
    feats = d.base_cols + [k for k in e.columns if k != "sigma_hat"]

    class Const:
        def __init__(self, v):
            self.v = v

        def predict(self, X):
            return np.full(len(X), self.v)

    base = {"u": [0.0002, 0.0004, 0.0008, 0.0012, 0.002, 0.003, 0.004], "d": [-0.004, -0.003, -0.002, -0.0012, -0.0008, -0.0004, -0.0002],
            "rc": [-0.003, -0.002, -0.001, 0.0, 0.001, 0.002, 0.003]}
    bundle = {"id": "x", "interval": "5m", "features": feats, "deltas": {t: [0.0] * 7 for t in ext.TARGETS},
              "models": {t: [Const(v) for v in base[t]] for t in ext.TARGETS}}
    out = predict_extremes_live(bundle, c, current_open=50_000.0)
    last = c["open_time"].iloc[-1]
    assert out["decision_time"] == (last + S5).isoformat() and out["exit_time"] == (last + 2 * S5).isoformat()
    q = out["quantiles"]
    assert list(q["u"].values()) == sorted(q["u"].values()) and min(q["u"].values()) >= 0 and max(q["d"].values()) <= 0
    probs = [out["touch"][f"+{b}"]["prob"] for b in ext.LEVELS_BPS]
    assert all(0 <= p <= 1 for p in probs) and probs == sorted(probs, reverse=True)
    assert out["touch"]["+10"]["price"] == pytest.approx(50_000 * 1.001)


def test_list_artifacts_ignores_extremes_metadata(tmp_path):
    from btcquant.models.artifact import list_artifacts
    (tmp_path / "extremes_m2_5m_x.extremes.json").write_text('{"id": "x"}', encoding="utf-8")
    (tmp_path / "other.json").write_text('{"foo": 1}', encoding="utf-8")
    (tmp_path / "lgbm_5m.json").write_text('{"model_id": "lgbm_5m", "spec": {"interval": "5m", "horizon": 1}}', encoding="utf-8")
    assert [m["model_id"] for m in list_artifacts(tmp_path)] == ["lgbm_5m"]
