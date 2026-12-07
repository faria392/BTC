"""Inferência do E3: bootstrap circular em blocos (método fixado no pré-registro).

- p unilateral de H0: média <= 0, por bootstrap **centrado**: p = (#{m* − x̄ >= x̄} + 1) / (B + 1)  (nunca 0).
- Limite inferior coerente com o teste (bootstrap "básico"): LB_α = 2x̄ − q_{1−α}(m*).
  p < α  ⇔  LB_α > 0.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
from sklearn.metrics import roc_auc_score


def _block_indices(n: int, block: int, rng: np.random.Generator) -> np.ndarray:
    nb = int(np.ceil(n / block))
    starts = rng.integers(0, n, nb)
    return ((starts[:, None] + np.arange(block)[None, :]).ravel() % n)[:n]


def boot_means(x: np.ndarray, block: int, B: int, seed: int, chunk: int = 2000) -> np.ndarray:
    x = np.asarray(x, float)
    n = len(x)
    nb = int(np.ceil(n / block))
    rng = np.random.default_rng(seed)
    out = np.empty(B)
    for s in range(0, B, chunk):
        b = min(chunk, B - s)
        starts = rng.integers(0, n, (b, nb))
        idx = ((starts[:, :, None] + np.arange(block)[None, None, :]).reshape(b, -1) % n)[:, :n]
        out[s:s + b] = x[idx].mean(axis=1)
    return out


def mean_test(x: np.ndarray, block: int, B: int, seed: int, alpha_adj: float) -> dict:
    x = np.asarray(x, float)
    xbar = float(x.mean())
    if len(x) < 20 or np.allclose(x, x[0]):
        return {"mean": xbar, "n": int(len(x)), "p_one_sided": None, "lb_adj": None, "ci95": [None, None]}
    m = boot_means(x, block, B, seed)
    p = (np.sum(m - xbar >= xbar) + 1) / (B + 1)
    return {
        "mean": xbar,
        "n": int(len(x)),
        "p_one_sided": float(p),
        "lb_adj": float(2 * xbar - np.quantile(m, 1 - alpha_adj)),
        "ci95": [float(2 * xbar - np.quantile(m, 0.975)), float(2 * xbar - np.quantile(m, 0.025))],
        "B": B,
        "block": block,
    }


def paired_stat_test(stat: Callable[[np.ndarray], float], n: int, block: int, B: int, seed: int,
                     alpha_adj: float) -> dict:
    """Teste unilateral (H0: estatística <= 0) para uma estatística pareada genérica (ex.: ΔAUC)."""
    obs = float(stat(np.arange(n)))
    rng = np.random.default_rng(seed)
    m = np.array([stat(_block_indices(n, block, rng)) for _ in range(B)])
    m = m[np.isfinite(m)]
    p = (np.sum(m - obs >= obs) + 1) / (len(m) + 1)
    return {
        "estimate": obs,
        "p_one_sided": float(p),
        "lb_adj": float(2 * obs - np.quantile(m, 1 - alpha_adj)),
        "ub_adj": float(2 * obs - np.quantile(m, alpha_adj)),
        "ci95": [float(2 * obs - np.quantile(m, 0.975)), float(2 * obs - np.quantile(m, 0.025))],
        "B": int(len(m)),
        "block": block,
    }


def delta_auc_stat(y: np.ndarray, p_a: np.ndarray, p_b: np.ndarray) -> Callable[[np.ndarray], float]:
    def f(ix: np.ndarray) -> float:
        yy = y[ix]
        if yy.min() == yy.max():
            return np.nan
        return roc_auc_score(yy, p_a[ix]) - roc_auc_score(yy, p_b[ix])
    return f


def newey_west_t(x: np.ndarray, lags: int) -> float:
    """Só sensibilidade (não decide)."""
    x = np.asarray(x, float)
    mean, n = float(x.mean()), len(x)
    u = x - mean
    s = u @ u / n + 2 * sum((1 - k / (lags + 1)) * (u[k:] @ u[:-k] / n) for k in range(1, lags + 1))
    return float(mean / np.sqrt(s / n)) if s > 0 else float("nan")
