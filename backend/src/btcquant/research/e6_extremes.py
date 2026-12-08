"""E6 — extremos do candle t+1 (u, d, r): protocolo do E4 transposto para o timeframe-base (pré-registro E6, 10.1).

Re-treino trimestral (jan/abr/jul/out), janela móvel de 12 meses antes do bloco de calibração; conformal mensal nos 3 meses
anteriores ao mês de teste; pós-processamento idêntico para todas as configurações.
"""

from __future__ import annotations

# isort: off
import sklearn.linear_model  # noqa: F401  (ordem de DLLs no Windows)
import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor
# isort: on

from ..models.registry import LGBM_PARAMS
from .e6_data import LAST_TEST_END, TFData, add_months, in_block, test_months
from .e6_stats import linear_quantile, predict_linear

TAUS = (0.05, 0.10, 0.25, 0.50, 0.75, 0.90, 0.95)
TARGETS = ("u", "d", "rc")
LEVELS_BPS = (10, 25, 50)
CONFIGS = {  # id: (timeframe, método)
    "C09": ("5m", "B0"), "C10": ("5m", "B1a"), "C11": ("5m", "B1b"), "C12": ("5m", "B2"), "C13": ("5m", "B3"),
    "C14": ("5m", "M1"), "C15": ("5m", "M2"), "C16": ("5m", "M2n"), "C17": ("15m", "B3"), "C18": ("15m", "M2"),
}


def bars(step: pd.Timedelta, hours: float) -> int:
    return int(round(pd.Timedelta(hours=hours) / step))


def ext_features(d: TFData) -> pd.DataFrame:
    """Features RANGE e SAZONAL (candles ≤ t) e σ̂ para o candle t+1, indexadas como ``d.frame`` (linha t)."""
    g, step = d.grid, d.step
    per_day = bars(step, 24)
    rng_ = ((g["high"] - g["low"]) / g["close"]).where(lambda x: x > 0)
    u_t, d_t = g["high"] / g["open"] - 1, g["low"] / g["open"] - 1
    w = {k: bars(step, h) for k, h in (("1h", 1), ("4h", 4), ("24h", 24), ("7d", 168))}
    f = pd.DataFrame(index=g.index)
    f["lr_t"] = np.log(rng_)
    for k, n in w.items():
        f[f"lr_mean_{k}"] = np.log(rng_.rolling(n, min_periods=int(0.8 * n)).mean())
    hl2 = np.log(g["high"] / g["low"]) ** 2
    for k in ("4h", "24h"):
        n = w[k]
        f[f"park_{k}"] = np.sqrt(hl2.rolling(n, min_periods=int(0.8 * n)).mean() / (4 * np.log(2)))
    f["u_t"], f["d_t"] = u_t, d_t
    for k in ("1h", "24h"):
        n = w[k]
        f[f"u_mean_{k}"] = u_t.rolling(n, min_periods=int(0.8 * n)).mean()
        f[f"d_mean_{k}"] = d_t.rolling(n, min_periods=int(0.8 * n)).mean()
    f["lr_ratio_1h_24h"] = f["lr_mean_1h"] - f["lr_mean_24h"]
    # sazonal: mediana do range no mesmo slot nos 28 dias anteriores, avaliada no slot do candle t+1
    slot = (g.index.hour * 60 + g.index.minute).to_numpy()
    s_slot = rng_.groupby(slot).transform(lambda x: x.shift(1).rolling(28, min_periods=20).median())
    overall = rng_.rolling(28 * per_day, min_periods=20 * per_day).median()
    sfac_next = (s_slot.shift(-1) / overall)  # slot de t+1 (dias anteriores) ÷ mediana geral até t
    f["sfac"] = np.log(sfac_next)
    ewm = rng_.ewm(halflife=w["4h"], min_periods=w["4h"], ignore_na=True).mean()
    f["sigma_hat"] = ewm * sfac_next
    return f.reindex(d.frame.index)


def _rolling_q(series: pd.Series, n: int, tau: float) -> pd.Series:
    return series.rolling(n, min_periods=int(0.8 * n)).quantile(tau)


def baseline_rolling(d: TFData, target: str, method: str) -> np.ndarray:
    """B1a/B1b/B2: quantis do alvo em candles passados (≤ t), por linha t (prevendo t+1). Matriz n × 7."""
    g, step = d.grid, d.step
    src = {"u": g["high"] / g["open"] - 1, "d": g["low"] / g["open"] - 1, "rc": g["close"] / g["open"] - 1}[target]
    out = np.empty((len(d.frame), len(TAUS)))
    for j, tau in enumerate(TAUS):
        if method == "B1a":
            q = _rolling_q(src, bars(step, 24), tau)
        elif method == "B1b":
            q = _rolling_q(src, bars(step, 168), tau)
        else:  # B2: mesmo slot do candle t+1, 28 dias anteriores
            slot = (g.index.hour * 60 + g.index.minute).to_numpy()
            q = src.groupby(slot).transform(lambda x, t=tau: x.shift(1).rolling(28, min_periods=20).quantile(t)).shift(-1)
        out[:, j] = q.reindex(d.frame.index).to_numpy()
    return out


HAR = ["lr_t", "lr_mean_1h", "lr_mean_4h", "lr_mean_24h", "lr_mean_7d", "sfac", "hour_sin", "hour_cos"]


def postprocess(q: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """Restrição física, reordenação e consistência entre alvos (E4, 5.2, passos 1, 2 e 6)."""
    u = np.sort(np.maximum(q["u"], 0.0), axis=1)
    dd = np.sort(np.minimum(q["d"], 0.0), axis=1)
    rc = np.sort(q["rc"], axis=1)
    rc = np.minimum(np.maximum(rc, dd), u)
    return {"u": u, "d": dd, "rc": rc}


def conformal(q: np.ndarray, y: np.ndarray, sig: np.ndarray, cal: np.ndarray) -> np.ndarray:
    """δ_τ = quantil τ de (y − q̂_τ)/σ̂ no bloco de calibração; q̃ = q̂ + σ̂·δ_τ (E4, 5.2, passo 4)."""
    out = q.copy()
    for j, tau in enumerate(TAUS):
        z = (y[cal] - q[cal, j]) / sig[cal]
        z = z[np.isfinite(z)]
        if len(z):
            out[:, j] = q[:, j] + sig * np.quantile(z, tau)
    return out


def touch_prob(qs: np.ndarray, x: float, upper: bool) -> np.ndarray:
    """P̂(high ≥ O(1+x)) [upper] ou P̂(low ≤ O(1+x)) por interpolação linear de τ nos quantis; caudas fixadas em 2,5%/97,5%."""
    taus = np.array(TAUS)
    qs = np.asarray(qs, float)
    k = (qs <= x).sum(axis=1)  # nº de quantis ≤ x (quantis já ordenados)
    lo = np.clip(k - 1, 0, len(TAUS) - 1)
    hi = np.clip(k, 0, len(TAUS) - 1)
    ql, qh = qs[np.arange(len(qs)), lo], qs[np.arange(len(qs)), hi]
    frac = np.where(qh > ql, (x - ql) / np.where(qh > ql, qh - ql, 1.0), 1.0)
    F = taus[lo] + frac * (taus[hi] - taus[lo])
    F = np.where(k == 0, 0.025, np.where(k == len(TAUS), 0.975, F))
    return 1 - F if upper else F


def run_extremes(d: TFData, method: str, ext: pd.DataFrame, log=print) -> pd.DataFrame:
    """Uma linha por decisão de teste, com os 21 quantis finais (u, d, rc × 7), alvos observados e σ̂."""
    f = d.frame
    T = f["T"]
    sig = ext["sigma_hat"].to_numpy(float)
    feat_cols = d.base_cols + [c for c in ext.columns if c != "sigma_hat"]
    X_all = pd.concat([f[d.base_cols], ext.drop(columns=["sigma_hat"])], axis=1).to_numpy(float)
    H_all = pd.concat([f[["hour_sin", "hour_cos"]], ext], axis=1)[HAR].to_numpy(float)
    Y = {t: f[t].to_numpy(float) for t in TARGETS}
    ok_rows = np.isfinite(sig) & (sig > 0) & np.isfinite(X_all).all(axis=1)
    pre = {t: baseline_rolling(d, t, method) for t in TARGETS} if method in ("B1a", "B1b", "B2") else None
    out, fitted, q_raw = [], None, None
    for M in test_months():
        end = min(add_months(M, 1), LAST_TEST_END)
        if M.month in (1, 4, 7, 10) or fitted is None:  # re-treino trimestral
            Q = M
            tr = in_block(T, add_months(Q, -15), add_months(Q, -3), d.step) & ok_rows
            fitted = {}
            for t in TARGETS:
                yt = Y[t][tr]
                if method == "B0":
                    fitted[t] = np.quantile(yt, TAUS)
                elif method == "B3":
                    fitted[t] = np.quantile(yt / sig[tr], TAUS)
                elif method == "M1":
                    fitted[t] = [linear_quantile(H_all[tr], yt, tau) for tau in TAUS]
                elif method in ("M2", "M2n"):
                    yy = yt / sig[tr] if method == "M2n" else yt
                    fitted[t] = [LGBMRegressor(**{**LGBM_PARAMS, "objective": "quantile", "alpha": tau}).fit(X_all[tr], yy)
                                 for tau in TAUS]
            log(f"  {d.interval} {method}: re-treino {Q:%Y-%m} com {int(tr.sum())} linhas")
            # previsões brutas para todas as linhas úteis do trimestre (calibração dos 3 meses seguintes incluída)
            q_raw = {}
            span = in_block(T, add_months(Q, -3), min(add_months(Q, 3), LAST_TEST_END), d.step) & ok_rows
            for t in TARGETS:
                q = np.full((len(f), len(TAUS)), np.nan)
                if method == "B0":
                    q[span] = fitted[t]
                elif method == "B3":
                    q[span] = sig[span, None] * fitted[t][None, :]
                elif method == "M1":
                    q[span] = np.column_stack([predict_linear(b, H_all[span]) for b in fitted[t]])
                elif method in ("M2", "M2n"):
                    q[span] = np.column_stack([m.predict(X_all[span]) for m in fitted[t]])
                    if method == "M2n":
                        q[span] *= sig[span, None]
                else:
                    q[span] = pre[t][span]
                q_raw[t] = q
        ca = in_block(T, add_months(M, -3), M, d.step) & ok_rows
        te = in_block(T, M, end, d.step) & ok_rows
        pp = postprocess({t: q_raw[t] for t in TARGETS})  # passos 1 e 2 (antes do conformal)
        fin = {t: conformal(pp[t], Y[t], sig, ca) for t in TARGETS}
        fin = postprocess(fin)  # passos 5 e 6
        good = te & np.all([np.isfinite(fin[t]).all(axis=1) for t in TARGETS], axis=0)
        block = pd.DataFrame(index=f.index[good])
        block["T"], block["month"], block["sigma_hat"] = T[good].to_numpy(), M, sig[good]
        for t in TARGETS:
            block[t] = Y[t][good]
            for j, tau in enumerate(TAUS):
                block[f"{t}_q{int(tau * 100):02d}"] = fin[t][good, j]
        out.append(block)
    del feat_cols
    return pd.concat(out)
