"""Métricas de ML e financeiras, com intervalos por bootstrap em blocos."""

from __future__ import annotations

import warnings
from collections.abc import Callable

import numpy as np
import pandas as pd
from scipy.stats import ConstantInputWarning, spearmanr
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    log_loss,
    precision_score,
    recall_score,
    roc_auc_score,
)

from .engine import BacktestResult


def _f(x: float | None) -> float | None:
    if x is None:
        return None
    x = float(x)
    return x if np.isfinite(x) else None


# ----------------------------------------------------------------------------- bootstrap
def circular_block_bootstrap(
    x: np.ndarray,
    stat: Callable[[np.ndarray], float],
    n_boot: int = 1000,
    block: int | None = None,
    alpha: float = 0.05,
    seed: int = 7,
) -> tuple[float | None, float | None]:
    """IC percentil por bootstrap circular em blocos (preserva autocorrelação curta)."""
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    n = len(x)
    if n < 20:
        return None, None
    block = block or max(1, int(round(n ** (1 / 3))))
    rng = np.random.default_rng(seed)
    n_blocks = int(np.ceil(n / block))
    offsets = np.arange(block)
    stats = np.empty(n_boot)
    for b in range(n_boot):
        starts = rng.integers(0, n, n_blocks)
        sample = x[(starts[:, None] + offsets[None, :]).ravel() % n][:n]
        stats[b] = stat(sample)
    lo, hi = np.nanpercentile(stats, [100 * alpha / 2, 100 * (1 - alpha / 2)])
    return _f(lo), _f(hi)


# ----------------------------------------------------------------------------- ML
def expected_calibration_error(y: np.ndarray, p: np.ndarray, bins: int = 10) -> tuple[float, list[dict]]:
    edges = np.linspace(0, 1, bins + 1)
    which = np.clip(np.digitize(p, edges[1:-1]), 0, bins - 1)
    ece, table = 0.0, []
    for b in range(bins):
        m = which == b
        if not m.any():
            continue
        conf, freq = float(p[m].mean()), float(y[m].mean())
        ece += m.mean() * abs(conf - freq)
        table.append({"bin": b, "mean_pred": conf, "observed_freq": freq, "n": int(m.sum())})
    return float(ece), table


def _auc_on(y: np.ndarray, p: np.ndarray, ix: np.ndarray) -> float:
    yy = y[ix]
    return roc_auc_score(yy, p[ix]) if len(np.unique(yy)) == 2 else np.nan


def classification_metrics(y: np.ndarray, p: np.ndarray, bootstrap: bool = True) -> dict:
    y = np.asarray(y, dtype=int)
    p = np.clip(np.asarray(p, dtype=float), 1e-6, 1 - 1e-6)
    pred = (p >= 0.5).astype(int)
    two = len(np.unique(y)) == 2
    ece, table = expected_calibration_error(y, p)
    base = float(y.mean())
    return {
        "n": int(len(y)),
        "base_rate_up": base,
        "accuracy": _f(accuracy_score(y, pred)),
        "balanced_accuracy": _f(balanced_accuracy_score(y, pred)) if two else None,
        "precision_up": _f(precision_score(y, pred, zero_division=0)),
        "recall_up": _f(recall_score(y, pred, zero_division=0)),
        "f1_up": _f(f1_score(y, pred, zero_division=0)),
        "roc_auc": _f(roc_auc_score(y, p)) if two else None,
        # bootstrap sobre índices (pares y/p preservados, blocos mantêm dependência temporal)
        "roc_auc_ci95": list(circular_block_bootstrap(
            np.arange(len(y)),
            lambda ix: _auc_on(y, p, ix.astype(int)),
            n_boot=300,
        )) if two and bootstrap else [None, None],
        "brier": _f(brier_score_loss(y, p)),
        "brier_base_rate": _f(brier_score_loss(y, np.full(len(y), base))),
        "log_loss": _f(log_loss(y, p, labels=[0, 1])),
        "ece": _f(ece),
        "reliability": table,
        "confusion_matrix": confusion_matrix(y, pred, labels=[0, 1]).tolist(),
        "pred_std": _f(p.std()),
    }


def _spearman(a: np.ndarray, b: np.ndarray) -> float:
    # reamostras de bootstrap podem ficar constantes (ex.: baseline base_rate): resultado NaN, ignorado
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", ConstantInputWarning)
        return spearmanr(a, b).statistic


def regression_metrics(y: np.ndarray, mu: np.ndarray, bootstrap: bool = True) -> dict:
    y = np.asarray(y, dtype=float)
    mu = np.asarray(mu, dtype=float)
    err = y - mu
    ic = _spearman(mu, y) if np.std(mu) > 0 else np.nan
    sse = float(np.sum(err**2))
    sst0 = float(np.sum(y**2))  # benchmark: previsão zero (passeio aleatório)
    return {
        "n": int(len(y)),
        "mae": _f(np.mean(np.abs(err))),
        "rmse": _f(np.sqrt(np.mean(err**2))),
        "mae_zero_forecast": _f(np.mean(np.abs(y))),
        "r2_oos_vs_zero": _f(1 - sse / sst0) if sst0 > 0 else None,
        "information_coefficient": _f(ic),
        "ic_ci95": list(circular_block_bootstrap(
            np.arange(len(y)),
            lambda ix: _spearman(mu[ix.astype(int)], y[ix.astype(int)]),
            n_boot=300,
        )) if np.std(mu) > 0 and bootstrap else [None, None],
        "sign_accuracy": _f(np.mean(np.sign(mu) == np.sign(y))),
        "pred_abs_mean": _f(np.mean(np.abs(mu))),
        "realized_abs_mean": _f(np.mean(np.abs(y))),
    }


# ----------------------------------------------------------------------------- finance
def financial_metrics(res: BacktestResult, periods_per_year: float) -> dict:
    eq = res.equity
    r = eq.pct_change().fillna(0.0).to_numpy()
    tr = res.trades
    n_tr = len(tr)
    mean_r, sd_r = float(np.mean(r)), float(np.std(r, ddof=1)) if len(r) > 1 else 0.0
    downside = r[r < 0]
    dsd = float(np.sqrt(np.mean(downside**2))) if len(downside) else 0.0
    ann = np.sqrt(periods_per_year)
    peak = eq.cummax()
    dd = eq / peak - 1

    def sharpe(x: np.ndarray) -> float:
        s = np.std(x, ddof=1)
        return float(np.mean(x) / s * ann) if s > 0 else np.nan

    net = tr["net_return"].to_numpy() if n_tr else np.array([])
    gross = tr["gross_return"].to_numpy() if n_tr else np.array([])
    wins, losses = net[net > 0], net[net < 0]
    gross_profit, gross_loss = wins.sum(), -losses.sum()
    sharpe_ci = circular_block_bootstrap(r, sharpe, n_boot=500) if sd_r > 0 else (None, None)
    exp_ci = circular_block_bootstrap(net, np.mean, n_boot=1000) if n_tr >= 20 else (None, None)
    by_reason = tr["exit_reason"].value_counts().to_dict() if n_tr else {}
    return {
        "total_return_net": _f(eq.iloc[-1] - 1),
        "total_return_gross_sum": _f(gross.sum()) if n_tr else 0.0,
        "sharpe": _f(mean_r / sd_r * ann) if sd_r > 0 else None,
        "sharpe_ci95": list(sharpe_ci),
        "sortino": _f(mean_r / dsd * ann) if dsd > 0 else None,
        "max_drawdown": _f(dd.min()),
        "n_trades": n_tr,
        "n_long": int((tr["side"] == 1).sum()) if n_tr else 0,
        "n_short": int((tr["side"] == -1).sum()) if n_tr else 0,
        "win_rate": _f(np.mean(net > 0)) if n_tr else None,
        "expectancy_net": _f(np.mean(net)) if n_tr else None,
        "expectancy_net_ci95": list(exp_ci),
        "expectancy_gross": _f(np.mean(gross)) if n_tr else None,
        "avg_win": _f(wins.mean()) if len(wins) else None,
        "avg_loss": _f(losses.mean()) if len(losses) else None,
        "payoff_ratio": _f(wins.mean() / -losses.mean()) if len(wins) and len(losses) else None,
        "profit_factor": _f(gross_profit / gross_loss) if gross_loss > 0 else None,
        "exposure": _f(res.exposure),
        "avg_bars_held": _f(tr["bars_held"].mean()) if n_tr else None,
        "exit_reasons": {str(k): int(v) for k, v in by_reason.items()},
        "ambiguous_stop_tp_bars": res.ambiguous_bars,
        "halted_at": res.halted_at,
    }


def buy_and_hold(candles: pd.DataFrame, costs_round_trip: float, periods_per_year: float) -> dict:
    c = candles["close"].dropna()
    o = candles["open"].dropna()
    eq = c / o.iloc[0] * (1 - costs_round_trip)
    r = eq.pct_change().fillna(0.0).to_numpy()
    sd = np.std(r, ddof=1)
    return {
        "total_return_net": _f(eq.iloc[-1] - 1),
        "sharpe": _f(np.mean(r) / sd * np.sqrt(periods_per_year)) if sd > 0 else None,
        "max_drawdown": _f((eq / eq.cummax() - 1).min()),
    }


def monthly_returns(equity: pd.Series) -> list[dict]:
    m = equity.resample("ME").last()
    prev = m.shift(1).fillna(equity.iloc[0])
    out = (m / prev - 1).dropna()
    return [{"month": k.strftime("%Y-%m"), "return": _f(v)} for k, v in out.items()]
