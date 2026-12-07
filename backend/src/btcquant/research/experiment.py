"""Experimento walk-forward ponta a ponta, com relatório JSON reprodutível.

Protocolo:
1. Dataset causal (features até o fechamento de t; rótulo open[t+1] → open[t+1+h]).
2. Os últimos ``holdout_frac`` dos dados ficam **intocados**. Só são avaliados com
   ``evaluate_holdout=True``, e o relatório registra isso. Use uma única vez, no fim.
3. No período de desenvolvimento: walk-forward expansivo com purge de h candles.
   As previsões fora da amostra de todos os folds são concatenadas.
4. Para cada modelo e cada perfil de custo: decisão → backtest → métricas.
5. Significância: p-valor por bootstrap em blocos da expectância líquida > 0, com
   correção de Bonferroni pelo número de configurações testadas.

Nenhum hiperparâmetro, limiar ou peso é escolhido olhando o desempenho no teste.
"""

from __future__ import annotations

import hashlib
import json
import platform
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

import numpy as np
import pandas as pd

from ..backtest.engine import RiskLimits, run_backtest
from ..backtest.metrics import (
    buy_and_hold,
    classification_metrics,
    financial_metrics,
    monthly_returns,
    regression_metrics,
)
from ..data.schema import interval_timedelta, periods_per_year, to_epoch_ms
from ..decision.engine import COST_PROFILES, DecisionParams, decide
from ..features.build import FEATURE_GROUPS, DatasetSpec, build_dataset, regularize
from ..models.registry import ALL_MODELS, make_model
from ..validation.splits import holdout_split, walk_forward


@dataclass
class ExperimentConfig:
    interval: str = "15m"
    horizon: int = 1
    higher_timeframes: tuple[str, ...] = ("1h", "4h")
    models: tuple[str, ...] = tuple(ALL_MODELS)
    n_folds: int = 5
    min_train_frac: float = 0.4
    max_train_bars: int | None = None
    embargo_bars: int = 0
    holdout_frac: float = 0.2
    evaluate_holdout: bool = False
    cost_profiles: tuple[str, ...] = ("zero_cost", "cfd_placeholder", "binance_spot_taker")
    primary_cost_profile: str = "binance_spot_taker"
    decision: DecisionParams = field(default_factory=DecisionParams)
    risk: RiskLimits = field(default_factory=RiskLimits)
    feature_subset: tuple[str, ...] | None = None  # para ablação
    drop_groups: tuple[str, ...] = ()  # ablação: remove grupos (inclusive versões 1h_/4h_)
    notes: str = ""


def data_fingerprint(candles: pd.DataFrame) -> str:
    h = hashlib.sha256()
    h.update(to_epoch_ms(candles["open_time"]).to_numpy("int64").tobytes())
    h.update(candles[["open", "high", "low", "close", "volume"]].to_numpy().tobytes())
    return h.hexdigest()[:16]


def _pvalue_mean_le_zero(x: np.ndarray, n_boot: int = 2000, seed: int = 11) -> float | None:
    """P(média ≤ 0) sob bootstrap em blocos centrado (teste unilateral)."""
    x = np.asarray(x, float)
    if len(x) < 20:
        return None
    centered = x - x.mean()
    block = max(1, int(round(len(x) ** (1 / 3))))
    rng = np.random.default_rng(seed)
    n = len(x)
    n_blocks = int(np.ceil(n / block))
    offs = np.arange(block)
    obs = x.mean()
    cnt = 0
    for _ in range(n_boot):
        s = rng.integers(0, n, n_blocks)
        m = centered[(s[:, None] + offs[None, :]).ravel() % n][:n].mean()
        cnt += m >= obs
    return float((cnt + 1) / (n_boot + 1))


def _downsample(s: pd.Series, max_points: int = 600) -> list[dict]:
    if len(s) > max_points:
        s = s.iloc[:: int(np.ceil(len(s) / max_points))]
    return [{"t": int(t.timestamp()), "v": float(v)} for t, v in s.items()]


def _vol_regimes(ds: pd.DataFrame, train_mask: np.ndarray) -> pd.Series:
    """Tercis de volatilidade (vol_96) com cortes estimados só no início do dev."""
    q = ds.loc[train_mask, "vol_96"].quantile([1 / 3, 2 / 3]).to_numpy()
    return pd.cut(ds["vol_96"], [-np.inf, q[0], q[1], np.inf], labels=["baixa", "media", "alta"])


def run_experiment(candles: pd.DataFrame, cfg: ExperimentConfig, symbol: str = "BTCUSDT") -> tuple[dict, pd.DataFrame]:
    t0 = time.time()
    spec = DatasetSpec(cfg.interval, cfg.horizon, cfg.higher_timeframes)
    ds, feature_cols = build_dataset(candles, spec)
    ds = ds[ds["fwd_logret"].notna()]
    if cfg.feature_subset:
        missing = set(cfg.feature_subset) - set(feature_cols)
        if missing:
            raise ValueError(f"Features inexistentes: {sorted(missing)}")
        feature_cols = list(cfg.feature_subset)
    if cfg.drop_groups:
        unknown = set(cfg.drop_groups) - set(FEATURE_GROUPS)
        if unknown:
            raise ValueError(f"Grupos inexistentes: {sorted(unknown)}; use {sorted(FEATURE_GROUPS)}")
        dropped = {f for g in cfg.drop_groups for f in FEATURE_GROUPS[g]}
        feature_cols = [c for c in feature_cols if c.split("_", 1)[-1] not in dropped and c not in dropped]
    if len(ds) < 2000:
        raise ValueError(f"Amostra pequena demais para walk-forward: {len(ds)} linhas")

    times = pd.DatetimeIndex(ds.index)
    step = interval_timedelta(cfg.interval)
    dev_idx, hold_idx = holdout_split(times, cfg.holdout_frac)
    dev = ds.iloc[dev_idx]
    folds = walk_forward(
        pd.DatetimeIndex(dev.index), step, cfg.horizon, cfg.n_folds, cfg.min_train_frac,
        cfg.max_train_bars, cfg.embargo_bars,
    )
    X_dev = dev[feature_cols].to_numpy(float)
    y_dev = dev["y_up"].to_numpy(int)
    r_dev = dev["fwd_logret"].to_numpy(float)
    test_idx_all = np.concatenate([f.test_idx for f in folds])
    oos_index = dev.index[test_idx_all]

    preds = pd.DataFrame(index=oos_index)
    preds["fwd_logret"] = r_dev[test_idx_all]
    preds["y_up"] = y_dev[test_idx_all]
    preds["fold"] = np.concatenate([[f.fold] * len(f.test_idx) for f in folds])
    for name in cfg.models:
        p_all, mu_all = [], []
        for f in folds:
            m = make_model(name, feature_cols).fit(X_dev[f.train_idx], y_dev[f.train_idx], r_dev[f.train_idx])
            p, mu = m.predict(X_dev[f.test_idx])
            p_all.append(p)
            mu_all.append(mu)
        preds[f"{name}__p"] = np.concatenate(p_all)
        preds[f"{name}__mu"] = np.concatenate(mu_all)

    grid = regularize(candles, cfg.interval)
    test_grid = grid.loc[oos_index[0]: oos_index[-1] + cfg.horizon * step]
    ppy = periods_per_year(cfg.interval)
    regimes = _vol_regimes(dev, np.isin(np.arange(len(dev)), folds[0].train_idx)).loc[oos_index]

    n_configs = len(cfg.models) * len(cfg.cost_profiles)
    results = []
    for name in cfg.models:
        p, mu = preds[f"{name}__p"].to_numpy(), preds[f"{name}__mu"].to_numpy()
        entry = {
            "model": name,
            "classification": classification_metrics(preds["y_up"].to_numpy(), p),
            "regression": regression_metrics(preds["fwd_logret"].to_numpy(), mu),
            "per_fold": [],
            "by_cost": {},
            "by_vol_regime": {},
        }
        for f in folds:
            sel = preds["fold"].to_numpy() == f.fold
            cm = classification_metrics(preds["y_up"].to_numpy()[sel], p[sel], bootstrap=False)
            rm = regression_metrics(preds["fwd_logret"].to_numpy()[sel], mu[sel], bootstrap=False)
            entry["per_fold"].append({**f.describe(dev.index), "roc_auc": cm["roc_auc"], "brier": cm["brier"],
                                      "ic": rm["information_coefficient"]})
        for prof in cfg.cost_profiles:
            costs = COST_PROFILES[prof]
            d = decide(p, mu, costs.round_trip, cfg.decision)
            sig = pd.Series(d, index=oos_index)
            bt = run_backtest(test_grid, sig, cfg.horizon, costs, cfg.risk)
            fm = financial_metrics(bt, ppy)
            net = bt.trades["net_return"].to_numpy()
            pv = _pvalue_mean_le_zero(net)
            fm["pvalue_expectancy_gt0"] = pv
            fm["pvalue_bonferroni"] = min(1.0, pv * n_configs) if pv is not None else None
            fm["signal_rate"] = float(np.mean(d != 0))
            fm["monthly"] = monthly_returns(bt.equity)
            if prof == cfg.primary_cost_profile:
                fm["equity_curve"] = _downsample(bt.equity)
                per_fold_ret = []
                for f in folds:
                    a, b = dev.index[f.test_idx[0]], dev.index[f.test_idx[-1]]
                    e = bt.equity.loc[a:b]
                    per_fold_ret.append({"fold": f.fold, "return_net": float(e.iloc[-1] / e.iloc[0] - 1) if len(e) else None})
                fm["per_fold_return"] = per_fold_ret
                if len(bt.trades):
                    tr = bt.trades.copy()
                    tr["regime"] = regimes.reindex(tr["signal_time"]).to_numpy()
                    for reg, g in tr.groupby("regime", observed=True):
                        entry["by_vol_regime"][str(reg)] = {
                            "n_trades": int(len(g)),
                            "expectancy_net": float(g["net_return"].mean()),
                            "win_rate": float((g["net_return"] > 0).mean()),
                        }
                for reg in ["baixa", "media", "alta"]:
                    sel = (regimes == reg).to_numpy()
                    if sel.sum() > 100:
                        cm = classification_metrics(preds["y_up"].to_numpy()[sel], p[sel], bootstrap=False)
                        entry["by_vol_regime"].setdefault(reg, {})["roc_auc"] = cm["roc_auc"]
            entry["by_cost"][prof] = fm
        results.append(entry)

    bench = {prof: buy_and_hold(test_grid, COST_PROFILES[prof].round_trip, ppy) for prof in cfg.cost_profiles}

    holdout = None
    if cfg.evaluate_holdout and len(hold_idx):
        holdout = _evaluate_holdout(ds, feature_cols, dev_idx, hold_idx, grid, cfg, ppy)

    r_abs = np.abs(preds["fwd_logret"])
    report = {
        "id": datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + f"_{cfg.interval}_h{cfg.horizon}",
        "created_at_utc": datetime.now(UTC).isoformat(),
        "symbol": symbol,
        "instrument_note": "Binance BTC/USDT spot. Não é o CFD da Mitrade: preço, spread e financiamento diferem.",
        "config": _cfg_dict(cfg),
        "data": {
            "fingerprint": data_fingerprint(candles),
            "candles": int(len(candles)),
            "first": candles["open_time"].iloc[0].isoformat(),
            "last": candles["open_time"].iloc[-1].isoformat(),
            "dataset_rows": int(len(ds)),
            "dev_rows": int(len(dev_idx)),
            "holdout_rows": int(len(hold_idx)),
            "holdout_start": times[hold_idx[0]].isoformat() if len(hold_idx) else None,
            "oos_rows": int(len(oos_index)),
            "oos_start": oos_index[0].isoformat(),
            "oos_end": oos_index[-1].isoformat(),
        },
        "features": feature_cols,
        "folds": [f.describe(dev.index) for f in folds],
        "target_stats": {
            "mean_abs_fwd_return": float(r_abs.mean()),
            "median_abs_fwd_return": float(r_abs.median()),
            "share_moves_exceeding_cost": {
                prof: float((r_abs > COST_PROFILES[prof].round_trip).mean()) for prof in cfg.cost_profiles
            },
        },
        "multiple_testing": {
            "configs_tested_in_this_run": n_configs,
            "method": "Bonferroni sobre p-valor unilateral (bootstrap em blocos) da expectância líquida",
        },
        "models": results,
        "benchmark_buy_and_hold": bench,
        "holdout": holdout,
        "holdout_evaluated": bool(cfg.evaluate_holdout),
        "environment": {
            "python": platform.python_version(),
            **{pkg: _safe_version(pkg) for pkg in ("numpy", "pandas", "scikit-learn", "xgboost", "lightgbm")},
        },
        "runtime_seconds": round(time.time() - t0, 1),
    }
    return report, preds


def _evaluate_holdout(ds, feature_cols, dev_idx, hold_idx, grid, cfg, ppy) -> dict:
    """Treina em todo o dev (com purge) e avalia o holdout uma única vez."""
    step = interval_timedelta(cfg.interval)
    times = pd.DatetimeIndex(ds.index)
    limit = times[hold_idx[0]] - (cfg.horizon + cfg.embargo_bars) * step
    train = ds.iloc[dev_idx]
    train = train[train.index <= limit]
    hold = ds.iloc[hold_idx]
    X_tr, X_ho = train[feature_cols].to_numpy(float), hold[feature_cols].to_numpy(float)
    hold_grid = grid.loc[hold.index[0]: hold.index[-1] + cfg.horizon * step]
    out = {"start": hold.index[0].isoformat(), "end": hold.index[-1].isoformat(), "n": int(len(hold)), "models": []}
    for name in cfg.models:
        m = make_model(name, feature_cols).fit(X_tr, train["y_up"].to_numpy(int), train["fwd_logret"].to_numpy(float))
        p, mu = m.predict(X_ho)
        costs = COST_PROFILES[cfg.primary_cost_profile]
        sig = pd.Series(decide(p, mu, costs.round_trip, cfg.decision), index=hold.index)
        bt = run_backtest(hold_grid, sig, cfg.horizon, costs, cfg.risk)
        fm = financial_metrics(bt, ppy)
        out["models"].append({
            "model": name,
            "classification": classification_metrics(hold["y_up"].to_numpy(int), p),
            "regression": regression_metrics(hold["fwd_logret"].to_numpy(float), mu),
            "financial": fm,
        })
    return out


def _cfg_dict(cfg: ExperimentConfig) -> dict:
    d = asdict(cfg)
    d["cost_profiles_detail"] = {p: COST_PROFILES[p].to_dict() for p in cfg.cost_profiles}
    return d


def _safe_version(pkg: str) -> str | None:
    try:
        return version(pkg)
    except Exception:  # pragma: no cover
        return None


def save_report(report: dict, preds: pd.DataFrame, reports_dir: Path) -> Path:
    out = Path(reports_dir) / report["id"]
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    preds.to_parquet(out / "oos_predictions.parquet")
    return out


def summarize(report: dict, cost_profile: str | None = None) -> pd.DataFrame:
    prof = cost_profile or report["config"]["primary_cost_profile"]
    rows = []
    for m in report["models"]:
        c, r, f = m["classification"], m["regression"], m["by_cost"][prof]
        rows.append({
            "model": m["model"],
            "auc": c["roc_auc"], "auc_ci": c["roc_auc_ci95"], "brier": c["brier"],
            "brier_base": c["brier_base_rate"], "ic": r["information_coefficient"],
            "trades": f["n_trades"], "win": f["win_rate"], "exp_net": f["expectancy_net"],
            "ret_net": f["total_return_net"], "sharpe": f["sharpe"], "mdd": f["max_drawdown"],
            "p_bonf": f["pvalue_bonferroni"],
        })
    return pd.DataFrame(rows)
