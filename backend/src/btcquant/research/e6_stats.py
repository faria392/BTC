"""E6 — estatística: bootstrap circular em blocos de dias, AUC por componentes de DeLong, perdas, Holm, quantílica linear."""

from __future__ import annotations

import numpy as np
import pandas as pd

SEED = 20261208
K_TOTAL = 155
ALPHA_F1 = 0.05 / K_TOTAL


def daily_index(T: pd.Series) -> np.ndarray:
    """Dia UTC (inteiro) de cada decisão."""
    return pd.DatetimeIndex(T).tz_convert("UTC").normalize().asi8 // 86_400_000_000_000


def _blocks(n_days: int, block: int, rng: np.random.Generator) -> np.ndarray:
    """Índices de dias de uma reamostragem circular em blocos (comprimento n_days)."""
    n_blocks = int(np.ceil(n_days / block))
    starts = rng.integers(0, n_days, n_blocks)
    idx = (starts[:, None] + np.arange(block)[None, :]) % n_days
    return idx.ravel()[:n_days]


def bootstrap_daily(daily: np.ndarray, B: int = 9_999, block: int = 7, seed: int = SEED) -> np.ndarray:
    """Distribuição bootstrap da média de uma série diária (blocos circulares de ``block`` dias)."""
    rng = np.random.default_rng(seed)
    n = len(daily)
    return np.array([daily[_blocks(n, block, rng)].mean() for _ in range(B)])


def ratio_bootstrap(num_daily: np.ndarray, den_daily: np.ndarray, B: int = 9_999, block: int = 7, seed: int = SEED) -> np.ndarray:
    """Bootstrap de Σnum/Σden por dias (ex.: média por operação, AUC por componentes)."""
    rng = np.random.default_rng(seed)
    n = len(num_daily)
    out = np.empty(B)
    for b in range(B):
        i = _blocks(n, block, rng)
        d = den_daily[i].sum()
        out[b] = num_daily[i].sum() / d if d else np.nan
    return out


def p_greater(boot: np.ndarray, null: float = 0.0) -> float:
    """p unilateral (H1: estatística > null) = (k+1)/(B+1), com a distribuição centrada na estimativa."""
    est = np.nanmean(boot)
    centered = boot - est + null
    k = int(np.sum(centered >= est))
    return (k + 1) / (len(boot) + 1)


def lower_bound(boot: np.ndarray, alpha: float) -> float:
    return float(np.nanquantile(boot, alpha))


# ------------------------------------------------------------------------------------------------- AUC
def auc_components(score: np.ndarray, y: np.ndarray) -> tuple[float, np.ndarray]:
    """AUC e contribuição por linha (componentes de DeLong): positivos V10/m, negativos V01/n; AUC = Σc/2."""
    score, y = np.asarray(score, float), np.asarray(y).astype(bool)
    pos, neg = score[y], score[~y]
    m, n = len(pos), len(neg)
    sn, sp = np.sort(neg), np.sort(pos)
    v10 = (np.searchsorted(sn, pos, "left") + np.searchsorted(sn, pos, "right")) / 2 / n
    v01 = 1 - (np.searchsorted(sp, neg, "left") + np.searchsorted(sp, neg, "right")) / 2 / m
    c = np.empty(len(score))
    c[y] = v10 / m
    c[~y] = v01 / n
    return float(v10.mean()), c


def auc_boot(score, y, days, B=9_999, block=7, seed=SEED) -> tuple[float, np.ndarray]:
    """AUC e sua distribuição bootstrap por dias: AUC* = (Σc / nº de linhas) · N/2 na reamostragem."""
    auc, c = auc_components(score, y)
    num = pd.Series(c).groupby(days).sum().to_numpy()
    den = pd.Series(np.ones(len(c))).groupby(days).sum().to_numpy()
    return auc, ratio_bootstrap(num, den, B, block, seed) * len(c) / 2


def auc_diff_boot(s_a, s_b, y, days, B=9_999, block=7, seed=SEED) -> tuple[float, np.ndarray]:
    """ΔAUC pareado (a − b) nas mesmas linhas."""
    a, ca = auc_components(s_a, y)
    b, cb = auc_components(s_b, y)
    num = pd.Series((ca - cb) / 2).groupby(days).sum().to_numpy()
    den = pd.Series(np.ones(len(ca))).groupby(days).sum().to_numpy()
    boot = ratio_bootstrap(num, den, B, block, seed) * len(ca)  # Σ(num)/Σ(den)·N = Σ(ca−cb)/2 no total
    return a - b, boot


# ----------------------------------------------------------------------------------------------- perdas
def log_loss_rows(p: np.ndarray, y: np.ndarray) -> np.ndarray:
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def pinball(y: np.ndarray, q: np.ndarray, tau: float) -> np.ndarray:
    e = y - q
    return np.maximum(tau * e, (tau - 1) * e)


def ece(p: np.ndarray, y: np.ndarray, bins: int = 10) -> float:
    edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.digitize(p, edges) - 1, 0, bins - 1)
    tot = 0.0
    for k in range(bins):
        m = idx == k
        if m.any():
            tot += m.mean() * abs(p[m].mean() - y[m].mean())
    return float(tot)


def holm(pvals: dict[str, float], alpha: float = 0.05) -> dict[str, bool]:
    items = sorted(pvals.items(), key=lambda kv: kv[1])
    out, stop = {}, False
    for i, (k, p) in enumerate(items):
        ok = (not stop) and p <= alpha / (len(items) - i)
        stop = stop or not ok
        out[k] = ok
    return out


# --------------------------------------------------------------------------------- quantílica linear (IRLS)
def linear_quantile(X: np.ndarray, y: np.ndarray, tau: float, iters: int = 60, eps: float = 1e-6) -> np.ndarray:
    """Regressão quantílica linear por MM/IRLS (Hunter & Lange, 2000). Devolve β, com intercepto na coluna 0."""
    Xc = np.column_stack([np.ones(len(X)), X])
    beta = np.linalg.lstsq(Xc, y, rcond=None)[0]
    for _ in range(iters):
        r = y - Xc @ beta
        w = 1.0 / (np.abs(r) + eps)
        target = y + (2 * tau - 1) * (np.abs(r) + eps)  # majorante: mín Σ w·(y' − xβ)², y' = y + (2τ−1)(|r|+ε)
        sw = np.sqrt(w)
        new = np.linalg.lstsq(Xc * sw[:, None], target * sw, rcond=None)[0]
        if np.max(np.abs(new - beta)) < 1e-9:
            beta = new
            break
        beta = new
    return beta


def predict_linear(beta: np.ndarray, X: np.ndarray) -> np.ndarray:
    return beta[0] + X @ beta[1:]
