"""E6 — direção: C01–C08. Re-treino mensal expansivo, Platt e mapeamento de payoff na calibração, τ na seleção (política do E3)."""

from __future__ import annotations

# isort: off
import sklearn.linear_model  # noqa: F401  (Windows: carregar a DLL do sklearn antes do LightGBM — desvio D6 do E3)
import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
# isort: on
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ..models.registry import LGBM_PARAMS, LOGISTIC_PARAMS
from .e6_data import DATA_START, LAST_TEST_END, TFData, add_months, in_block, test_months

COSTS = {"c10": 0.0010, "c23": 0.0023, "c33": 0.0033}
TAU_GRID = (0.0, 0.0005, 0.0010, 0.0020)
MIN_TRADES_SELECTION = 30


def net_return(r: np.ndarray, c: float, extra_side: float = 0.0) -> np.ndarray:
    """Compra spot: entrada·(1+h), saída·(1−h), h = c/2 + slippage extra por lado (multiplicativo)."""
    h = c / 2 + extra_side
    return (1 + r) * (1 - h) / (1 + h) - 1


def _logit(p):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


def _fit_score(model: str, X: np.ndarray, y: np.ndarray):
    if model == "logistic":
        return make_pipeline(StandardScaler(), LogisticRegression(**LOGISTIC_PARAMS)).fit(X, y)
    if model == "lightgbm":
        return LGBMClassifier(**LGBM_PARAMS).fit(X, y)
    raise ValueError(model)


def payoff_map(s_cal: np.ndarray, r_cal: np.ndarray, n_bins: int = 10):
    """g(s): retorno simples médio por decil do escore na calibração. Escore constante → uma faixa."""
    edges = np.unique(np.quantile(s_cal, np.linspace(0, 1, n_bins + 1)[1:-1]))
    idx = np.searchsorted(edges, s_cal, "right")
    means = np.array([r_cal[idx == k].mean() if np.any(idx == k) else 0.0 for k in range(len(edges) + 1)])
    return lambda s: means[np.searchsorted(edges, s, "right")]


def daily_net(T: pd.Series, net: np.ndarray, trade: np.ndarray, days: pd.DatetimeIndex) -> pd.Series:
    """Retorno diário sobre o capital: produto (1+net) das operações do dia − 1; dias sem operação = 0."""
    d = pd.DatetimeIndex(T).normalize()
    lr = pd.Series(np.where(trade, np.log1p(net), 0.0), index=d).groupby(level=0).sum()
    return np.expm1(lr.reindex(days, fill_value=0.0))


def block_days(a: pd.Timestamp, b: pd.Timestamp) -> pd.DatetimeIndex:
    return pd.date_range(a, b - pd.Timedelta("1D"), freq="D", tz="UTC")


def select_tau(g: np.ndarray, r: np.ndarray, T: pd.Series, c: float, days: pd.DatetimeIndex) -> float | None:
    best, best_mean = None, 0.0
    for tau in TAU_GRID:
        trade = g - c - tau > 0
        if trade.sum() < MIN_TRADES_SELECTION:
            continue
        m = daily_net(T, net_return(r, c), trade, days).mean()
        if m > best_mean or (best is not None and m == best_mean and tau > best):
            best, best_mean = tau, m
    return best  # None → caixa no mês


CONFIGS = {
    "C01": ("5m", "base_rate", "none"), "C02": ("5m", "momentum", "none"),
    "C03": ("5m", "logistic", "base"), "C04": ("5m", "lightgbm", "base"),
    "C05": ("5m", "logistic", "htf"), "C06": ("5m", "lightgbm", "htf"),
    "C07": ("15m", "lightgbm", "htf"), "C08": ("15m", "base_rate", "none"),
}


def run_direction(d: TFData, model: str, feats: str, log=print) -> pd.DataFrame:
    """Saída: uma linha por decisão de teste, com escore, p calibrado, g, decisões e retornos por custo/variante."""
    f = d.frame
    cols = d.base_cols + (d.htf_cols if feats == "htf" else [])
    X = f[cols].to_numpy(float) if cols else None
    y = f["y"].to_numpy(int)
    r = f["r"].to_numpy(float)
    T = f["T"]
    out = []
    for M in test_months():
        end = min(add_months(M, 1), LAST_TEST_END)
        tr = in_block(T, DATA_START, add_months(M, -6), d.step)
        ca = in_block(T, add_months(M, -6), add_months(M, -3), d.step)
        se = in_block(T, add_months(M, -3), M, d.step)
        te = in_block(T, M, end, d.step)
        if model == "base_rate":
            s_all = np.full(len(f), y[tr].mean())
        elif model == "momentum":
            s_all = f["ret_1"].to_numpy(float)
        else:
            mdl = _fit_score(model, X[tr], y[tr])
            idx = ca | se | te
            s_all = np.full(len(f), np.nan)
            s_all[idx] = mdl.predict_proba(X[idx])[:, 1]
        z = _logit(s_all) if model in ("logistic", "lightgbm") else s_all
        if np.nanstd(z[ca]) > 0:
            platt = LogisticRegression(C=1e6, max_iter=1000).fit(z[ca].reshape(-1, 1), y[ca])
            p_all = np.full(len(f), np.nan)
            m = ca | se | te
            p_all[m] = platt.predict_proba(z[m].reshape(-1, 1))[:, 1]
        else:
            p_all = np.full(len(f), y[ca].mean())
        g_fn = payoff_map(s_all[ca], r[ca])
        g_all = np.full(len(f), np.nan)
        g_all[se | te] = g_fn(s_all[se | te])
        rows = pd.DataFrame({"T": T[te].to_numpy(), "month": M, "s": s_all[te], "p": p_all[te], "g": g_all[te]},
                            index=f.index[te])
        for name, c in COSTS.items():
            tau = select_tau(g_all[se], r[se], T[se], c, block_days(add_months(M, -3), M))
            rows[f"tau_{name}"] = np.nan if tau is None else tau
            rows[f"trade_{name}"] = False if tau is None else (g_all[te] - c - tau > 0)
            rows[f"opp_{name}"] = g_all[te] - c > 0  # oportunidade (τ = 0, sem seleção): só para a F3
        out.append(rows)
        log(f"  {d.interval} {model}/{feats} {M:%Y-%m}: treino {tr.sum()} · teste {te.sum()} · "
            f"operações c23 {int(rows['trade_c23'].sum())}")
    res = pd.concat(out)
    keep = ["r", "y", "r_delay", "o1", "ret_1"] + [c for c in f.columns if c.startswith("r_lat") or c == "4h_ema_9_21"]
    return res.join(f[keep])
