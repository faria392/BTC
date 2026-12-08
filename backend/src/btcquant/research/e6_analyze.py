"""E6 — análise pré-registrada dos resultados gravados (docs/PREREG_E6_5M.md, v2). Escreve docs/E6_results_summary.json.

Uso: ``python -m btcquant.research.e6_analyze --run E6_<commit>``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from ..config import REPO_ROOT, get_settings
from .e6_data import INITIAL_TRAIN_END, PERIODS, load_tf
from .e6_direction import COSTS, net_return
from .e6_extremes import LEVELS_BPS, TARGETS, TAUS, ext_features, touch_prob
from .e6_stats import ALPHA_F1, K_TOTAL, auc_components, ece, holm, log_loss_rows, pinball

B_PRED, B_ECON, BLOCK, SEED = 9_999, 19_999, 7, 20261208
_IDX: dict[tuple[int, int], np.ndarray] = {}


def boot_idx(n: int, B: int) -> np.ndarray:
    """Matriz B × n de dias reamostrados (blocos circulares de 7 dias), reaproveitada em todas as estatísticas."""
    if (n, B) not in _IDX:
        rng = np.random.default_rng(SEED)
        nb = int(np.ceil(n / BLOCK))
        starts = rng.integers(0, n, (B, nb))
        _IDX[(n, B)] = ((starts[:, :, None] + np.arange(BLOCK)) % n).reshape(B, -1)[:, :n].astype(np.int32)
    return _IDX[(n, B)]


def by_day(T, values, days_index=None) -> pd.Series:
    d = pd.DatetimeIndex(T).normalize()
    s = pd.Series(values, index=d).groupby(level=0).sum()
    return s if days_index is None else s.reindex(days_index, fill_value=0.0)


def ratio_ci(num: pd.Series, den: pd.Series, B: int, alpha: float):
    """Estimativa, limite inferior (α) e superior (1−α) de Σnum/Σden por bootstrap de dias."""
    num, den = num.align(den, fill_value=0.0)
    idx = boot_idx(len(num), B)
    nb, db = num.to_numpy()[idx].sum(1), den.to_numpy()[idx].sum(1)
    boot = nb / np.where(db == 0, np.nan, db)
    est = num.sum() / den.sum() if den.sum() else np.nan
    return float(est), float(np.nanquantile(boot, alpha)), float(np.nanquantile(boot, 1 - alpha)), boot


def p_one_sided(boot: np.ndarray, est: float, null: float = 0.0) -> float:
    """p unilateral (H1: θ > null) pelo bootstrap recentrado: (k+1)/(B+1)."""
    k = int(np.sum((boot - est + null) >= est))
    return (k + 1) / (len(boot) + 1)


def mean_daily_test(daily: pd.Series, B: int):
    idx = boot_idx(len(daily), B)
    boot = daily.to_numpy()[idx].mean(1)
    est = float(daily.mean())
    return {"mean": est, "lower_adj": float(np.quantile(boot, ALPHA_F1)), "upper_adj": float(np.quantile(boot, 1 - ALPHA_F1)),
            "p": p_one_sided(boot, est), "days": int(len(daily))}


def all_days(T) -> pd.DatetimeIndex:
    d = pd.DatetimeIndex(T).normalize()
    return pd.date_range(d.min(), d.max(), freq="D")


# ----------------------------------------------------------------------------------------------- direção
def direction_metrics(df: pd.DataFrame, c_key: str = "c23") -> dict:
    y, s, p = df["y"].to_numpy(int), df["s"].to_numpy(float), df["p"].to_numpy(float)
    auc, comp = auc_components(s, y)
    _, lo, hi, _ = ratio_ci(by_day(df["T"], comp), by_day(df["T"], np.ones(len(df))), B_PRED, ALPHA_F1)
    lo, hi = lo * len(df) / 2, hi * len(df) / 2
    ll = log_loss_rows(p, y)
    lz = np.log(np.clip(p, 1e-6, 1 - 1e-6) / (1 - np.clip(p, 1e-6, 1 - 1e-6)))
    slope = None
    if np.std(lz) > 0:  # inclinação de calibração: logística de y sobre logit(p); 1 = bem calibrado
        from sklearn.linear_model import LogisticRegression
        slope = float(LogisticRegression(C=1e6, max_iter=1000).fit(lz.reshape(-1, 1), y).coef_[0, 0])
    out = {"n": int(len(df)), "base_rate": float(y.mean()), "auc": auc, "auc_lower_adj": lo, "auc_upper_adj": hi,
           "log_loss": float(ll.mean()), "brier": float(np.mean((p - y) ** 2)), "ece": ece(p, y),
           "calibration_slope_approx": slope, "auc_by_period": {}, "economic": {}}
    for name, a, b in PERIODS:
        m = (df["T"] >= pd.Timestamp(a, tz="UTC")) & (df["T"] < pd.Timestamp(b, tz="UTC"))
        if m.sum() and len(set(y[m])) > 1:
            out["auc_by_period"][name] = auc_components(s[m], y[m])[0]
            out.setdefault("ece_by_period", {})[name] = ece(p[m], y[m])
    days = all_days(df["T"])
    for name, c in COSTS.items():
        tr = df[f"trade_{name}"].to_numpy(bool)
        r = df["r"].to_numpy(float)
        net = net_return(r, c)
        daily = np.expm1(by_day(df["T"], np.where(tr, np.log1p(net), 0.0), days))
        eq = (1 + daily).cumprod()
        e = {"trades": int(tr.sum()), "months_flat": int(df.groupby("month")[f"tau_{name}"].first().isna().sum()),
             "months": int(df["month"].nunique()), "daily_mean": float(daily.mean()),
             "total_return": float(eq.iloc[-1] - 1), "max_drawdown": float((eq / eq.cummax() - 1).min())}
        if tr.any():
            e.update(mean_net_per_trade=float(net[tr].mean()), mean_gross_per_trade=float(r[tr].mean()),
                     hit_rate_direction=float((r[tr] > 0).mean()), net_positive_rate=float((net[tr] > 0).mean()),
                     # custo de ida e volta que zera a média com os mesmos sinais: (1+r̄)(1−h)/(1+h) = 1 → c* = 2r̄/(2+r̄)
                     breakeven_cost_round_trip=float(2 * r[tr].mean() / (2 + r[tr].mean())))
            if name == "c23":
                e["sensitivity"] = {
                    "slippage_+2bps_side": float(net_return(r[tr], c, 0.0002).mean()),
                    "slippage_+5bps_side": float(net_return(r[tr], c, 0.0005).mean()),
                    **{f"latency_{col[5:]}min": float(np.nanmean(net_return(df.loc[tr, col].to_numpy(float), c)))
                       for col in df.columns if col.startswith("r_lat")},
                    "delay_1_candle_other_opportunity": float(np.nanmean(net_return(df.loc[tr, "r_delay"].to_numpy(float), c))),
                }
                e["by_period_daily_mean"] = {n_: float(daily[(daily.index >= pd.Timestamp(a)) & (daily.index < pd.Timestamp(b))].mean())
                                             for n_, a, b in PERIODS}
        out["economic"][name] = e
    # PÓS-HOC, DESCRITIVO (acrescentado após 0 operações; não estava no pré-registro, sem teste):
    # comprar sempre que o escore cai na faixa mais alta do mapeamento de payoff da calibração (causal).
    top = np.zeros(len(df), bool)
    for _, grp in df.groupby("month"):
        top[df.index.get_indexer(grp.index)] = np.isclose(grp["g"].to_numpy(float), np.nanmax(grp["g"].to_numpy(float)))
    if top.any():
        rt = df["r"].to_numpy(float)[top]
        out["post_hoc_top_bin"] = {
            "n": int(top.sum()), "share": float(top.mean()), "mean_gross_bps": float(rt.mean() * 1e4),
            "hit_rate": float((rt > 0).mean()), "mean_net_c23_bps": float(net_return(rt, 0.0023).mean() * 1e4),
            "mean_net_c10_bps": float(net_return(rt, 0.0010).mean() * 1e4),
            "breakeven_round_trip_bps": float(2 * rt.mean() / (2 + rt.mean()) * 1e4),
            "mean_g_bps": float(np.nanmean(df["g"].to_numpy(float)[top]) * 1e4),
            **{f"gross_{c[2:]}_bps": float(np.nanmean(df[c].to_numpy(float)[top]) * 1e4) for c in df.columns if c.startswith("r_lat")},
            "gross_delay_1_candle_bps": float(np.nanmean(df["r_delay"].to_numpy(float)[top]) * 1e4),
        }
    # oportunidades sem seleção (τ = 0): resultado bruto/líquido se operasse toda vez que g − c > 0
    opp = df["opp_c23"].to_numpy(bool)
    out["opportunities_tau0_c23"] = {"n": int(opp.sum()), "mean_net": float(net_return(df["r"].to_numpy(float)[opp], 0.0023).mean())
                                     if opp.any() else None}
    return out


# ---------------------------------------------------------------------------------------------- extremos
QCOLS = {t: [f"{t}_q{int(tau * 100):02d}" for tau in TAUS] for t in TARGETS}


def row_pinball(df: pd.DataFrame) -> np.ndarray:
    tot = np.zeros(len(df))
    for t in TARGETS:
        y = df[t].to_numpy(float)
        for col, tau in zip(QCOLS[t], TAUS, strict=True):
            tot += pinball(y, df[col].to_numpy(float), tau)
    return tot / (len(TARGETS) * len(TAUS)) * 1e4  # bps


def coverage_class(df: pd.DataFrame, ind: np.ndarray, nominal: float) -> dict:
    """IC de 90% (bootstrap de dias) do erro de cobertura; calibrado se dentro de ±2 p.p. (TOST)."""
    est, lo, hi, _ = ratio_ci(by_day(df["T"], ind.astype(float)), by_day(df["T"], np.ones(len(ind))), B_PRED, 0.05)
    e, elo, ehi = est - nominal, lo - nominal, hi - nominal
    cls = "calibrado" if (elo >= -0.02 and ehi <= 0.02) else "descalibrado" if (elo > 0.02 or ehi < -0.02) else "inconclusivo"
    return {"coverage": est, "error": e, "ci90": [elo, ehi], "class": cls}


def extremes_metrics(df: pd.DataFrame) -> dict:
    out = {"n": int(len(df)), "pinball_bps": float(row_pinball(df).mean()), "by_target": {}, "coverage": {}, "touch": {}}
    for t in TARGETS:
        y = df[t].to_numpy(float)
        out["by_target"][t] = {
            "pinball_bps": float(np.mean([pinball(y, df[c].to_numpy(float), tau).mean() for c, tau in zip(QCOLS[t], TAUS, strict=True)]) * 1e4),
            "median_abs_err_bps": float(np.median(np.abs(y - df[f"{t}_q50"])) * 1e4),
            "width80_bps": float((df[f"{t}_q90"] - df[f"{t}_q10"]).mean() * 1e4),
            "q50_mean_bps": float(df[f"{t}_q50"].mean() * 1e4)}
        for c, tau in zip(QCOLS[t], TAUS, strict=True):
            out["coverage"][f"{t}_q{int(tau*100):02d}"] = coverage_class(df, y <= df[c].to_numpy(float), tau)
        inside = (y >= df[f"{t}_q10"].to_numpy()) & (y <= df[f"{t}_q90"].to_numpy())
        out["coverage"][f"{t}_int80"] = coverage_class(df, inside, 0.80)
    cls = [v["class"] for v in out["coverage"].values()]
    out["calibrated_all"] = all(c == "calibrado" for c in cls)
    out["coverage_counts"] = {k: cls.count(k) for k in ("calibrado", "inconclusivo", "descalibrado")}
    both = ((df["u"] >= df["u_q10"]) & (df["u"] <= df["u_q90"]) & (df["d"] >= df["d_q10"]) & (df["d"] <= df["d_q90"])).mean()
    out["joint_u_d_int80"] = float(both)
    qu, qd = df[QCOLS["u"]].to_numpy(float), df[QCOLS["d"]].to_numpy(float)
    for b in LEVELS_BPS:
        x = b / 1e4
        pu, pdn = touch_prob(qu, x, True), touch_prob(qd, -x, False)
        hu, hd = (df["u"].to_numpy() >= x), (df["d"].to_numpy() <= -x)
        out["touch"][f"+{b}"] = {"freq": float(hu.mean()), "pred_mean": float(pu.mean()), "brier": float(np.mean((pu - hu) ** 2)),
                                 "reliability": _reliability(pu, hu)}
        out["touch"][f"-{b}"] = {"freq": float(hd.mean()), "pred_mean": float(pdn.mean()), "brier": float(np.mean((pdn - hd) ** 2)),
                                 "reliability": _reliability(pdn, hd)}
        out["touch"][f"both_{b}"] = float((hu & hd).mean())  # alvo e stop no mesmo candle: conta como stop (regra conservadora)
    return out


def _reliability(p: np.ndarray, hit: np.ndarray) -> list:
    rows = []
    for lo in np.arange(0, 1, 0.1):
        m = (p >= lo) & (p < lo + 0.1 + (1e-9 if lo >= 0.9 else 0))
        if m.sum() >= 200:
            rows.append([round(float(lo), 1), int(m.sum()), round(float(p[m].mean()), 4), round(float(hit[m].mean()), 4)])
    return rows


def paired_daily_diff(a: pd.DataFrame, b: pd.DataFrame, loss_fn) -> dict:
    """Diferença pareada (perda de b − perda de a; > 0 favorece a) nas linhas comuns, média por dia, bootstrap."""
    idx = a.index.intersection(b.index)
    la, lb = loss_fn(a.loc[idx]), loss_fn(b.loc[idx])
    daily = by_day(a.loc[idx, "T"], lb - la) / by_day(a.loc[idx, "T"], np.ones(len(idx)))
    r = mean_daily_test(daily.dropna(), B_PRED)
    r["skill_vs_b"] = float(1 - la.mean() / lb.mean())
    r["rows"] = int(len(idx))
    return r


# ---------------------------------------------------------------------------------------------- execução
def main(argv=None) -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    a = ap.parse_args(argv)
    s = get_settings()
    rd = s.reports_dir / "E6" / a.run
    R = {cid: pd.read_parquet(rd / f"{cid}.parquet") for cid in [f"C{i:02d}" for i in range(1, 19)] if (rd / f"{cid}.parquet").exists()}
    res = {"run": a.run, "k_total": K_TOTAL, "alpha_f1": ALPHA_F1, "direction": {}, "extremes": {}, "tests": {}}
    for cid in [c for c in R if int(c[1:]) <= 8]:
        print("direção", cid, flush=True)
        res["direction"][cid] = direction_metrics(R[cid])
    for cid in [c for c in R if int(c[1:]) >= 9]:
        print("extremos", cid, flush=True)
        res["extremes"][cid] = extremes_metrics(R[cid])
    F1, F2 = {}, {}
    if {"C13", "C15"} <= R.keys():
        F1["H6_M2_vs_B3_5m"] = paired_daily_diff(R["C15"], R["C13"], row_pinball)
        for t in TARGETS:
            F2[f"pinball_{t}_C15xC13"] = paired_daily_diff(R["C15"], R["C13"], lambda df, t=t: sum(
                pinball(df[t].to_numpy(float), df[c].to_numpy(float), tau) for c, tau in zip(QCOLS[t], TAUS, strict=True)))
        for cid in ("C16", "C14"):
            if cid in R:
                F2[f"{cid}xC13"] = paired_daily_diff(R[cid], R["C13"], row_pinball)
    if {"C17", "C18"} <= R.keys():
        F1["H6b_M2_vs_B3_15m"] = paired_daily_diff(R["C18"], R["C17"], row_pinball)
    if {"C06", "C01"} <= R.keys():
        d6 = res["direction"]["C06"]
        F1["H1_auc_C06"] = {"auc": d6["auc"], "lower_adj": d6["auc_lower_adj"], "pass_auc": d6["auc_lower_adj"] > 0.5}
        F1["H1_logloss_C06_vs_C01"] = paired_daily_diff(
            R["C06"], R["C01"], lambda df: log_loss_rows(df["p"].to_numpy(float), df["y"].to_numpy(int)))
        tr = R["C06"]["trade_c23"].to_numpy(bool)
        days = all_days(R["C06"]["T"])
        net = net_return(R["C06"]["r"].to_numpy(float), 0.0023)
        daily6 = np.expm1(by_day(R["C06"]["T"], np.where(tr, np.log1p(net), 0.0), days))
        F1["H2_daily_net_C06"] = {**mean_daily_test(daily6, B_ECON), "trades": int(tr.sum())}
        if "C07" in R:
            tr7 = R["C07"]["trade_c23"].to_numpy(bool)
            net7 = net_return(R["C07"]["r"].to_numpy(float), 0.0023)
            daily7 = np.expm1(by_day(R["C07"]["T"], np.where(tr7, np.log1p(net7), 0.0), days))
            F1["H3_daily_C06_minus_C07"] = {**mean_daily_test(daily6 - daily7, B_ECON), "trades_c07": int(tr7.sum())}
    if {"C06", "C04"} <= R.keys():
        a6, b4 = R["C06"], R["C04"].reindex(R["C06"].index)
        ok = b4["s"].notna().to_numpy()
        _, c6 = auc_components(a6["s"].to_numpy()[ok], a6["y"].to_numpy(int)[ok])
        _, c4 = auc_components(b4["s"].to_numpy()[ok], a6["y"].to_numpy(int)[ok])
        daily = by_day(a6["T"][ok], (c6 - c4) / 2) / by_day(a6["T"][ok], np.ones(ok.sum())) * ok.sum()
        F2["H4_dAUC_C06_minus_C04"] = mean_daily_test(daily.dropna(), B_PRED)
    # F3: estratos de oportunidade (C06, τ = 0, 23 bps)
    F3 = {}
    if "C06" in R:
        d5 = load_tf(Path(s.data_dir), "5m", with_1m=False)
        sig = ext_features(d5)["sigma_hat"]
        init = sig[d5.frame["T"] < INITIAL_TRAIN_END].dropna()
        cuts = np.quantile(init, [1 / 3, 2 / 3])
        df = R["C06"].join(sig.rename("sigma_hat"))
        opp = df[df["opp_c23"]]
        net = net_return(opp["r"].to_numpy(float), 0.0023)
        hour = pd.DatetimeIndex(opp["T"]).hour
        margin = (opp["g"] - 0.0023).to_numpy()
        strata = {
            "vol_baixa": opp["sigma_hat"] <= cuts[0], "vol_media": (opp["sigma_hat"] > cuts[0]) & (opp["sigma_hat"] <= cuts[1]),
            "vol_alta": opp["sigma_hat"] > cuts[1], "sessao_00_08": hour < 8, "sessao_08_16": (hour >= 8) & (hour < 16),
            "sessao_16_24": hour >= 16, "margem_0_5": margin <= 0.0005, "margem_5_20": (margin > 0.0005) & (margin <= 0.0020),
            "margem_20p": margin > 0.0020, "ctx4h_alta": opp["4h_ema_9_21"] > 0, "ctx4h_baixa": opp["4h_ema_9_21"] <= 0,
        }
        pvals = {}
        for k, m in strata.items():
            m = np.asarray(m, bool)
            if m.sum() < 30:
                F3[k] = {"n": int(m.sum()), "status": "amostra insuficiente (< 30 operações)"}
                continue
            est, lo, _, boot = ratio_ci(by_day(opp["T"][m], net[m]), by_day(opp["T"][m], np.ones(m.sum())), B_ECON, 0.05)
            pvals[k] = p_one_sided(boot, est)
            F3[k] = {"n": int(m.sum()), "mean_net": est, "lower95": lo, "hit_rate": float((opp["r"].to_numpy()[m] > 0).mean()), "p": pvals[k]}
        for k, ok in holm(pvals).items():
            F3[k]["holm_5pct"] = ok
            F3[k]["passes_K155"] = F3[k]["p"] <= ALPHA_F1
    for v in F1.values():
        if "p" in v:
            v["pass_bonferroni_K155"] = v["p"] <= ALPHA_F1 and v.get("lower_adj", 0) > 0
    for k, ok in holm({k: v["p"] for k, v in F2.items()}).items():
        F2[k]["holm_5pct"] = ok
    # Estabilidade e subgrupos dos extremos (E4, 7.1: cobertura do intervalo de 80% por período, decil de σ̂ e sessão)
    sig_cuts = {}
    for tf in ("5m", "15m"):
        dtf = d5 if (tf == "5m" and "C06" in R) else load_tf(Path(s.data_dir), tf, with_1m=False)
        sg = ext_features(dtf)["sigma_hat"]
        sig_cuts[tf] = np.quantile(sg[dtf.frame["T"] < INITIAL_TRAIN_END].dropna(), np.linspace(0.1, 0.9, 9))
    for cid in [c for c in R if int(c[1:]) >= 9]:
        df = R[cid]
        tf = "15m" if cid in ("C17", "C18") else "5m"
        ref = R.get("C17" if tf == "15m" else "C13")
        groups = {**{p: (df["T"] >= pd.Timestamp(a, tz="UTC")) & (df["T"] < pd.Timestamp(b, tz="UTC")) for p, a, b in PERIODS},
                  **{f"sigma_d{k + 1}": pd.Series(np.digitize(df["sigma_hat"], sig_cuts[tf]) == k, index=df.index) for k in range(10)},
                  **{f"sessao_{h:02d}": pd.Series((pd.DatetimeIndex(df["T"]).hour // 8 * 8) == h, index=df.index) for h in (0, 8, 16)}}
        sub = {}
        for g, m in groups.items():
            m = np.asarray(m, bool)
            part = df[m]
            if len(part) < 2000:
                sub[g] = {"n": int(len(part)), "status": "amostra insuficiente"}
                continue
            row = {"n": int(len(part)), "pinball_bps": float(row_pinball(part).mean())}
            if ref is not None and cid not in ("C13", "C17"):
                rp = ref.reindex(part.index).dropna(subset=["u_q50"])
                if len(rp):
                    row["skill_vs_B3"] = float(1 - row_pinball(part.loc[rp.index]).mean() / row_pinball(rp).mean())
            for t in TARGETS:
                y = part[t].to_numpy(float)
                inside = (y >= part[f"{t}_q10"].to_numpy()) & (y <= part[f"{t}_q90"].to_numpy())
                row[f"{t}_int80"] = coverage_class(part, inside, 0.80)
            sub[g] = row
        res["extremes"][cid]["subgroups"] = sub
        bad = [g for g, v in sub.items() if any(isinstance(v.get(f"{t}_int80"), dict) and v[f"{t}_int80"]["class"] == "descalibrado" for t in TARGETS)]
        res["extremes"][cid]["subgroups_descalibrados"] = bad
    res["tests"] = {"F1": F1, "F2": F2, "F3": F3}
    out = REPO_ROOT / "docs" / "E6_results_summary.json"
    out.write_text(json.dumps(res, indent=1, ensure_ascii=False, default=float), encoding="utf-8")
    print(f"resumo: {out}", flush=True)


if __name__ == "__main__":
    main()
