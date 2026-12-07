"""Análise do E3 (métricas, comparações pareadas e critérios), exatamente como pré-registrado.

Uso: python -m btcquant.research.e3_analyze <run_dir>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm, spearmanr
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score

from . import e3
from .e3_run import manifest
from .e3_stats import delta_auc_stat, mean_test, newey_west_t, paired_stat_test

TEST_START = pd.Timestamp("2023-07-01", tz="UTC")
TEST_END = pd.Timestamp("2025-12-01", tz="UTC")
PERIODS_RAW = {
    "P1": ("2023-07-01", "2024-01-01"), "P2": ("2024-01-01", "2024-07-01"), "P3": ("2024-07-01", "2025-01-01"),
    "P4": ("2025-01-01", "2025-07-01"), "P5": ("2025-07-01", "2025-12-01"),
}
PERIODS = {k: (pd.Timestamp(a, tz="UTC"), pd.Timestamp(b, tz="UTC")) for k, (a, b) in PERIODS_RAW.items()}
REFERENCE_OF = {
    "C04": "C01", "C05": "C02", "C06": "C03", "C10": "C01", "C11": "C02", "C12": "C03",
    "C13": "C03", "C14": "C03", "C15": "C01", "C16": "C02", "C17": "C03", "C18": "C03", "C19": "C03",
    "C20": "C03", "C21": "C03", "C22": "C03", "C23": "C01", "C24": "C03", "C27": "C26", "C28": "C03",
}
REF_IDS = {"C01", "C02", "C03", "C07", "C08", "C09", "C25", "C26"}

PRED_PAIRS = [  # (A, B, rótulo): estatística = A − B (AUC) e B − A (log loss/Brier: positivo = A melhor)
    ("C06", "C03", "H1 primária: 1h × 15m (LightGBM)"), ("C04", "C01", "H1 logística"), ("C05", "C02", "H1 XGBoost"),
    ("C06", "C09", "H1 estudo 2 LightGBM"), ("C04", "C07", "H1 estudo 2 logística"), ("C05", "C08", "H1 estudo 2 XGBoost"),
    ("C25", "C03", "15m: todas as linhas × só hh:00"),
    ("C06", "C18", "H4: G0 − sem candle"), ("C20", "C18", "H4: + clv"), ("C21", "C18", "H4: + body_frac"),
    ("C22", "C18", "H4: + pavios"), ("C19", "C06", "H4: só candle × completo"),
    ("C23", "C04", "H5 logística: móvel − expansivo"), ("C24", "C06", "H5 LightGBM: móvel − expansivo"),
    ("C28", "C06", "contexto 4h/1d"),
]
ECON_PAIRS = [
    ("C06", "C03", "H1 primária"), ("C04", "C01", "H1 logística"), ("C05", "C02", "H1 XGBoost"),
    ("C06", "C09", "H1 estudo 2 LightGBM"), ("C04", "C07", "H1 estudo 2 logística"), ("C05", "C08", "H1 estudo 2 XGBoost"),
    ("C25", "C03", "15m: todas as linhas × hh:00"),
    ("C10", "C04", "H2 logística"), ("C11", "C05", "H2 XGBoost"), ("C12", "C06", "H2 LightGBM"),
    ("C15", "C04", "H3 Ridge × logística"), ("C16", "C05", "H3 XGBoost"), ("C17", "C06", "H3 LightGBM"),
    ("C23", "C04", "H5 logística"), ("C24", "C06", "H5 LightGBM"), ("C27", "C26", "custo 10 bps: 1h × 15m"),
    ("C28", "C06", "contexto 4h/1d"),
]


def test_days() -> pd.DatetimeIndex:
    return pd.date_range(TEST_START, TEST_END - pd.Timedelta("1D"), freq="D")


def ece(y, p, bins=10):
    edges = np.linspace(0, 1, bins + 1)
    w = np.clip(np.digitize(p, edges[1:-1]), 0, bins - 1)
    return float(sum((w == b).mean() * abs(p[w == b].mean() - y[w == b].mean()) for b in range(bins) if (w == b).any()))


def predictive(pred: pd.DataFrame, target: str, cost: float) -> dict:
    r = pred["r"].to_numpy()
    if target == "binary":
        y = (r > 0).astype(int)
        p, pc = pred["p_raw"].to_numpy(), pred["p_cal"].to_numpy()
        return {"auc": roc_auc_score(y, p), "brier_raw": brier_score_loss(y, p), "brier_cal": brier_score_loss(y, pc),
                "brier_base": brier_score_loss(y, np.full(len(y), y.mean())),
                "logloss_raw": log_loss(y, p), "logloss_cal": log_loss(y, pc), "ece_raw": ece(y, p), "ece_cal": ece(y, pc),
                "base_rate_up": float(y.mean())}
    if target == "three_class":
        y = e3.three_class(r, cost)
        P = pred[[f"P{k}_raw" for k in range(3)]].to_numpy()
        Pc = pred[[f"P{k}_cal" for k in range(3)]].to_numpy()
        onehot = np.eye(3)[y]
        return {"logloss_raw": log_loss(y, P, labels=[0, 1, 2]), "logloss_cal": log_loss(y, Pc, labels=[0, 1, 2]),
                "brier_multi_cal": float(((Pc - onehot) ** 2).sum(axis=1).mean()),
                "auc_up_relevant": roc_auc_score(y == 2, Pc[:, 2]),
                "auc_direction": roc_auc_score(r > 0, Pc[:, 2] - Pc[:, 0]),
                "class_freq_test": np.bincount(y, minlength=3).tolist()}
    mu = pred["mu"].to_numpy()
    mean = pred["train_mean"].to_numpy()
    mse, mse0, msem = np.mean((r - mu) ** 2), np.mean(r ** 2), np.mean((r - mean) ** 2)
    sd = np.std(mu)
    slope = float(np.polyfit(mu, r, 1)[0]) if sd > 0 else None
    dec = None
    if sd > 0:
        q = pd.qcut(mu, 10, labels=False, duplicates="drop")
        dec = [{"decil": int(k), "mu_medio_bps": float(mu[q == k].mean() * 1e4), "r_medio_bps": float(r[q == k].mean() * 1e4),
                "n": int((q == k).sum())} for k in np.unique(q)]
    return {"mse": float(mse), "mae": float(np.mean(np.abs(r - mu))), "skill_vs_zero": float(1 - mse / mse0),
            "skill_vs_mean": float(1 - mse / msem), "ic_spearman": float(spearmanr(mu, r).statistic) if sd > 0 else None,
            "calibration_slope": slope, "mu_abs_mean_bps": float(np.mean(np.abs(mu)) * 1e4),
            "r_abs_mean_bps": float(np.mean(np.abs(r)) * 1e4), "deciles": dec}


def economics(pred: pd.DataFrame, cost_bps: int, B: int, seed: int, alpha: float, rng_seed: int = 7) -> dict:
    costs = e3.COSTS[cost_bps]
    days = test_days()
    t = pd.DatetimeIndex(pred.index)
    trade = pred["trade"].to_numpy(bool)
    entry, exit_ = pred["entry_open"].to_numpy(), pred["exit_open"].to_numpy()
    net = e3.net_trade_return(entry, exit_, costs)
    gross = exit_ / entry - 1
    daily = e3.daily_returns(t, net, trade, days)
    n = int(trade.sum())
    res = {"n_trades": n, "active_days": int((daily != 0).sum()), "n_days": len(days),
           "exposure_hours_frac": float(trade.mean()), "turnover_sides_per_day": 2 * n / len(days)}
    res["daily"] = mean_test(daily.to_numpy(), 7, B, seed, alpha)
    res["daily_sens"] = {
        "block3": mean_test(daily.to_numpy(), 3, 4999, seed, alpha)["p_one_sided"],
        "block14": mean_test(daily.to_numpy(), 14, 4999, seed, alpha)["p_one_sided"],
        "newey_west_t_lag7": newey_west_t(daily.to_numpy(), 7),
    }
    if n == 0:
        res["status"] = "sem operações"
        return res
    nt, gt = net[trade], gross[trade]
    res["trade"] = mean_test(nt, 24, B, seed, alpha) if n >= 20 else {"mean": float(nt.mean()), "n": n}
    sd_t = float(np.std(nt, ddof=1)) if n > 1 else None
    z = norm.isf(alpha) + norm.ppf(0.8)
    res["mde_bps_per_trade"] = z * sd_t / np.sqrt(n) * 1e4 if sd_t else None
    res["n_needed_for_2bps"] = int(np.ceil((z * sd_t / 0.0002) ** 2)) if sd_t else None
    res["expectancy_net_bps"] = float(nt.mean() * 1e4)
    res["expectancy_gross_bps"] = float(gt.mean() * 1e4)
    res["breakeven_round_trip_bps_approx"] = float(gt.mean() * 1e4)
    res["win_rate"] = float((nt > 0).mean())
    eq = np.cumprod(1 + nt)
    res["max_drawdown"] = float((eq / np.maximum.accumulate(np.r_[1.0, eq])[1:] - 1).min())
    res["total_return_net"] = float(eq[-1] - 1)
    res["total_return_gross_sum"] = float(gt.sum())
    res["worst_day"] = float(daily.min())
    wk = np.expm1(np.log1p(daily).resample("W-SUN").sum())
    res["worst_week"] = float(wk.min())
    q = np.quantile(daily[daily != 0], 0.05) if (daily != 0).sum() >= 20 else None
    res["cvar5_active_days"] = float(daily[daily != 0][daily[daily != 0] <= q].mean()) if q is not None else None
    res["by_period"] = {k: {"ret": float(np.expm1(np.log1p(daily[a:b - pd.Timedelta("1D")]).sum())),
                            "trades": int(trade[(t >= a) & (t < b)].sum())} for k, (a, b) in PERIODS.items()}
    res["by_month"] = {m: float(np.expm1(np.log1p(g).sum())) for m, g in daily.groupby(daily.index.strftime("%Y-%m"))}
    # custos alternativos com sinais congelados
    res["frozen_costs"] = {}
    for cb in (10, 23, 33):
        d = e3.daily_returns(t, e3.net_trade_return(entry, exit_, e3.COSTS[cb]), trade, days)
        res["frozen_costs"][cb] = {"mean_daily": float(d.mean()),
                                   "expectancy_bps": float(e3.net_trade_return(entry, exit_, e3.COSTS[cb])[trade].mean() * 1e4)}
    # execução: atraso de 15 min e slippage extra
    ed, xd = pred["entry_open_delay"].to_numpy(), pred["exit_open_delay"].to_numpy()
    ex = {}
    for name, (en, xx, slip) in {"delay15": (ed, xd, 0.0), "slip+2": (entry, exit_, 2e-4), "slip+5": (entry, exit_, 5e-4),
                                  "slip+10": (entry, exit_, 1e-3), "delay15+slip5": (ed, xd, 5e-4)}.items():
        nn = e3.net_trade_return(en, xx, costs, slip)
        ex[name] = {"mean_daily": float(e3.daily_returns(t, nn, trade, days).mean()), "expectancy_bps": float(nn[trade].mean() * 1e4)}
    res["execution"] = ex
    # entrada aleatória com o mesmo nº de trades por mês
    rng = np.random.default_rng(rng_seed)
    months = pred["month"].to_numpy()
    obs = res["daily"]["mean"]
    day_ix = ((t.floor("D") - days[0]) // pd.Timedelta("1D")).to_numpy()
    lnet = np.log1p(net)
    groups = [(np.flatnonzero(months == m), int(trade[months == m].sum())) for m in np.unique(months)]
    sims = np.empty(1000)
    for i in range(1000):
        tr = np.zeros(len(trade), bool)
        for ix, k in groups:
            if k:
                tr[rng.choice(ix, k, replace=False)] = True
        sims[i] = np.expm1(np.bincount(day_ix[tr], weights=lnet[tr], minlength=len(days))).mean()
    check = np.expm1(np.bincount(day_ix[trade], weights=lnet[trade], minlength=len(days))).mean()
    assert np.isclose(check, obs)  # mesma conta que daily_returns
    res["random_entry"] = {"p": float((np.sum(sims >= obs) + 1) / 1001), "sim_mean": float(sims.mean())}
    return res


def bands(pred: pd.DataFrame, target: str, cost_bps: int, vol: pd.Series, cuts: list[float]) -> dict:
    costs = e3.COSTS[cost_bps]
    c = costs.round_trip
    net_if = e3.net_trade_return(pred["entry_open"].to_numpy(), pred["exit_open"].to_numpy(), costs)
    df = pd.DataFrame({"r": pred["r"], "net_if": net_if, "trade": pred["trade"], "gmc": (pred["g"] - c) * 1e4})
    df["vol"] = pd.cut(vol.reindex(pred.index), [-np.inf, *cuts, np.inf], labels=["baixa", "media", "alta"])
    df["gmc_band"] = pd.cut(df["gmc"], [-np.inf, 0, 5, 20, np.inf], right=False, labels=["<0", "0-5", "5-20", ">=20"])
    keys = ["vol", "gmc_band"]
    if target == "binary":
        df["p_band"] = pd.cut(pred["p_cal"], [0, 0.5, 0.55, 0.6, 1], right=False, labels=["<0.50", "0.50-0.55", "0.55-0.60", ">=0.60"])
        keys.append("p_band")
    out = {}
    for k in keys:
        g = df.groupby(k, observed=False)
        out[k] = {str(i): {"n": int(len(x)), "r_bps": float(x["r"].mean() * 1e4) if len(x) else None,
                           "net_if_traded_bps": float(x["net_if"].mean() * 1e4) if len(x) else None,
                           "traded": int(x["trade"].sum()),
                           "net_traded_bps": float(x.loc[x["trade"], "net_if"].mean() * 1e4) if x["trade"].any() else None}
                  for i, x in g}
    return out


def criteria(cid: str, eco: dict, paired: dict | None, alpha: float) -> dict:
    d = eco["daily"]
    out = {}
    out["1_lb_ajustado_retorno_diario>0"] = bool(d.get("lb_adj") is not None and d["lb_adj"] > 0)
    out["2_melhoria_pareada_vs_ref"] = (bool(paired["lb_adj"] is not None and paired["lb_adj"] > 0)
                                        if paired is not None else None)
    bp = eco.get("by_period")
    out["3_positivo_4de5_incl_P5"] = (bool(sum(v["ret"] > 0 for v in bp.values()) >= 4 and bp["P5"]["ret"] > 0)
                                      if bp else False)
    out["4_breakeven>33bps"] = bool(eco.get("breakeven_round_trip_bps_approx", -1e9) > 33)
    ex = eco.get("execution", {})
    out["5_amostra>=300_e_execucao"] = bool(eco["n_trades"] >= 300 and ex.get("delay15+slip5", {}).get("mean_daily", -1) > 0)
    out["6_supera_entrada_aleatoria"] = bool(eco.get("random_entry", {}).get("p", 1) < 0.05)
    n = eco["n_trades"]
    if n == 0:
        status = "sem operações"
    elif n < 100:
        status = "amostra insuficiente (<100 trades)"
    elif all(v for v in out.values() if v is not None) and out["2_melhoria_pareada_vs_ref"] is not None:
        status = "APROVADA"
    elif all(v for v in out.values() if v is not None):
        status = "referência passa 1, 3–6 (critério 2 não se aplica)"
    elif d.get("p_one_sided") is not None and d["p_one_sided"] >= alpha and n < (eco.get("n_needed_for_2bps") or 0):
        status = "inconclusivo (poder insuficiente para 2 bps)"
    else:
        status = "não aprovada"
    out["status"] = status
    return out


def analyze(run_dir: Path) -> dict:
    run_dir = Path(run_dir)
    man, man_sha = manifest()
    K = man["k_cumulative"]
    alpha = man["alpha_family"] / K
    eb, pb = man["inference"]["economic_bootstrap"], man["inference"]["predictive_bootstrap"]
    meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
    vol = pd.read_parquet(run_dir / "vol.parquet")["vol_20_1h"]
    cfgs = {c["id"]: c for c in man["configurations"] if not c.get("reserve")}
    preds = {cid: pd.read_parquet(run_dir / f"{cid}.parquet") for cid in cfgs if (run_dir / f"{cid}.parquet").exists()}
    res = {"run": meta, "manifest_sha256_now": man_sha, "K": K, "alpha_adj_one_sided": alpha, "configs": {},
           "predictive_pairs": [], "economic_pairs": []}
    daily = {}
    for cid, cfg in cfgs.items():
        if cid not in preds:
            res["configs"][cid] = {"status": "sem arquivo de previsões (ver E3_attempts.jsonl)"}
            continue
        p = preds[cid]
        cost = cfg["cost_round_trip_bps"] / 1e4
        eco = economics(p, cfg["cost_round_trip_bps"], eb["B"], eb["seed"], alpha)
        daily[cid] = e3.daily_returns(pd.DatetimeIndex(p.index),
                                      e3.net_trade_return(p["entry_open"].to_numpy(), p["exit_open"].to_numpy(),
                                                          e3.COSTS[cfg["cost_round_trip_bps"]]),
                                      p["trade"].to_numpy(bool), test_days())
        res["configs"][cid] = {"cfg": cfg, "n_test_hours": int(len(p)), "predictive": predictive(p, cfg["target"], cost),
                               "economics": eco, "bands": bands(p, cfg["target"], cfg["cost_round_trip_bps"], vol,
                                                                meta["vol_tercile_cuts"])}
        print(cid, "ok", flush=True)

    for a, b, label in ECON_PAIRS:
        if a in daily and b in daily:
            dd = (daily[a] - daily[b]).to_numpy()
            res["economic_pairs"].append({"a": a, "b": b, "label": label, **mean_test(dd, eb["block_days"], eb["B"], eb["seed"], alpha)})
    for cid in cfgs:
        ref = REFERENCE_OF.get(cid)
        if cid in daily and ref in daily:
            dd = (daily[cid] - daily[ref]).to_numpy()
            res["configs"][cid]["paired_vs_ref"] = {"ref": ref, **mean_test(dd, eb["block_days"], eb["B"], eb["seed"], alpha)}

    for a, b, label in PRED_PAIRS:
        if a not in preds or b not in preds:
            continue
        idx = preds[a].index.intersection(preds[b].index)
        pa, pbb = preds[a].loc[idx], preds[b].loc[idx]
        y = (pa["r"].to_numpy() > 0).astype(int)
        assert np.allclose(pa["r"].to_numpy(), pbb["r"].to_numpy())  # mesmos rótulos nos mesmos instantes
        auc = paired_stat_test(delta_auc_stat(y, pa["p_raw"].to_numpy(), pbb["p_raw"].to_numpy()), len(idx),
                               pb["block_hours"], pb["B"], pb["seed"], alpha)

        def ll(p, y=y):
            q = np.clip(p, 1e-12, 1 - 1e-12)
            return -(y * np.log(q) + (1 - y) * np.log(1 - q))
        dll = ll(pbb["p_cal"].to_numpy()) - ll(pa["p_cal"].to_numpy())  # >0 ⇒ A melhor
        dbr = (pbb["p_cal"].to_numpy() - y) ** 2 - (pa["p_cal"].to_numpy() - y) ** 2
        res["predictive_pairs"].append({
            "a": a, "b": b, "label": label, "n": int(len(idx)), "delta_auc": auc,
            "delta_logloss_cal_b_minus_a": mean_test(dll, pb["block_hours"], eb["B"], eb["seed"], alpha),
            "delta_brier_cal_b_minus_a": mean_test(dbr, pb["block_hours"], eb["B"], eb["seed"], alpha),
        })
        print("pred", a, b, flush=True)

    # H3: erro quadrático pareado (positivo ⇒ modelo melhor que o baseline)
    res["h3_mse_pairs"] = []
    for m in ("C15", "C16", "C17"):
        for base in ("C13", "C14"):
            if m in preds and base in preds:
                idx = preds[m].index.intersection(preds[base].index)
                r = preds[m].loc[idx, "r"].to_numpy()
                d = (r - preds[base].loc[idx, "mu"].to_numpy()) ** 2 - (r - preds[m].loc[idx, "mu"].to_numpy()) ** 2
                res["h3_mse_pairs"].append({"model": m, "baseline": base, **mean_test(d * 1e8, pb["block_hours"], eb["B"], eb["seed"], alpha)})

    for cid, c in res["configs"].items():
        if "economics" in c:
            c["criteria"] = criteria(cid, c["economics"], c.get("paired_vs_ref"), alpha)
            if cid in REF_IDS:
                c["criteria"]["nota"] = "configuração de referência: critério 2 não se aplica"
    (run_dir / "results.json").write_text(json.dumps(res, indent=1, ensure_ascii=False, default=float), encoding="utf-8")
    return res


if __name__ == "__main__":
    analyze(Path(sys.argv[1]))
