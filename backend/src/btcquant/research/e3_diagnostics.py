"""Diagnósticos mensais descritivos do H5 (desvio D7: escritos depois da execução; não decidem critérios).

Por mês de teste: AUC e ECE (calibrado) de C04/C06/C23/C24, taxa de alta, frequência das 3 classes (c = 23 bps),
MAE de magnitude (C15/C17), PSI de cada feature da candidata entre o treino (expansivo e móvel 12m) e o mês de teste.
Uso: python -m btcquant.research.e3_diagnostics <run_dir>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from ..config import get_settings
from ..data.dev_partition import load_dev_candles
from . import e3
from .e3_analyze import ece
from .e3_run import common_valid


def psi(train: np.ndarray, test: np.ndarray, bins: int = 10) -> float:
    edges = np.unique(np.quantile(train, np.linspace(0, 1, bins + 1)[1:-1]))
    a = np.bincount(np.digitize(train, edges), minlength=len(edges) + 1) / len(train)
    b = np.bincount(np.digitize(test, edges), minlength=len(edges) + 1) / len(test)
    a, b = np.clip(a, 1e-6, None), np.clip(b, 1e-6, None)
    return float(np.sum((b - a) * np.log(b / a)))


def diagnostics(run_dir: Path) -> dict:
    run_dir = Path(run_dir)
    preds = {c: pd.read_parquet(run_dir / f"{c}.parquet") for c in ("C04", "C06", "C23", "C24", "C15", "C17")}
    data = e3.build_e3_data(load_dev_candles(get_settings().data_dir))
    F = data.features["cand_nat"]
    cols = data.feature_cols["cand_nat"]
    valid = common_valid(data).to_numpy()
    times = pd.DatetimeIndex(data.labels.index)
    rows = []
    for m in e3.test_months():
        key = m.strftime("%Y-%m")
        row = {"month": key}
        for c in ("C04", "C06", "C23", "C24"):
            p = preds[c][preds[c]["month"] == key]
            y = (p["r"] > 0).astype(int).to_numpy()
            row[f"auc_{c}"] = float(roc_auc_score(y, p["p_raw"]))
            row[f"ece_{c}"] = ece(y, p["p_cal"].to_numpy())
        p = preds["C06"][preds["C06"]["month"] == key]
        r = p["r"].to_numpy()
        row["n"] = int(len(r))
        row["up_rate"] = float((r > 0).mean())
        cls = e3.three_class(r, 0.0023)
        for k, name in enumerate(("queda_rel", "irrelevante", "alta_rel")):
            row[f"freq_{name}"] = float((cls == k).mean())
        row["abs_r_bps"] = float(np.abs(r).mean() * 1e4)
        for c in ("C15", "C17"):
            q = preds[c][preds[c]["month"] == key]
            row[f"mae_bps_{c}"] = float(np.abs(q["r"] - q["mu"]).mean() * 1e4)
            row[f"mae_zero_bps_{c}"] = float(np.abs(q["r"]).mean() * 1e4)
        test_mask = np.asarray((times >= m) & (times < e3.month_blocks(m, "expanding").test[1])) & valid
        for window in ("expanding", "rolling_12m"):
            bl = e3.month_blocks(m, window)
            tr = e3.block_mask(times, *bl.train) & valid
            vals = {c: psi(F[c].to_numpy()[tr], F[c].to_numpy()[test_mask]) for c in cols}
            row[f"psi_mean_{window}"] = float(np.mean(list(vals.values())))
            top = sorted(vals.items(), key=lambda kv: -kv[1])[:3]
            row[f"psi_top3_{window}"] = [(k, round(v, 3)) for k, v in top]
        rows.append(row)
    df = pd.DataFrame(rows)
    k = np.arange(len(df))
    summary = {}
    for c in ("C04", "C06", "C23", "C24"):
        summary[f"auc_slope_per_year_{c}"] = float(np.polyfit(k, df[f"auc_{c}"], 1)[0] * 12)
        summary[f"auc_first12_{c}"] = float(df[f"auc_{c}"].iloc[:12].mean())
        summary[f"auc_last12_{c}"] = float(df[f"auc_{c}"].iloc[-12:].mean())
    summary["corr_auc_C06_vs_psi_expanding"] = float(np.corrcoef(df["auc_C06"], df["psi_mean_expanding"])[0, 1])
    summary["corr_auc_C06_vs_abs_r"] = float(np.corrcoef(df["auc_C06"], df["abs_r_bps"])[0, 1])
    summary["corr_auc_C06_vs_up_rate"] = float(np.corrcoef(df["auc_C06"], df["up_rate"])[0, 1])
    out = {"monthly": df.to_dict(orient="records"), "summary": summary,
           "note": "descritivo (D7); 29 meses → correlações têm alta incerteza"}
    (run_dir / "h5_diagnostics.json").write_text(json.dumps(out, indent=1, default=float), encoding="utf-8")
    return out


if __name__ == "__main__":
    res = diagnostics(Path(sys.argv[1]))
    print(json.dumps(res["summary"], indent=1))
