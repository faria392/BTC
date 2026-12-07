"""Executor do E3 guiado pelo manifesto (docs/E3_manifest.json).

Fase 1 (``run``): para cada configuração do manifesto, retreino mensal → calibração → seleção automática de τ
→ previsões e sinais no mês de teste. Grava ``data/reports/E3/<run_id>/<Cxx>.parquet`` + ``months.json``.
Fase 2 (``e3_analyze``): métricas, comparações pareadas, critérios.

Recusa qualquer configuração fora do manifesto e anexa cada tentativa a ``docs/E3_attempts.jsonl``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import time
import traceback
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from ..config import REPO_ROOT, get_settings
from ..data.dev_partition import DEV_CUTOFF, fingerprint, load_dev_candles
from . import e3

MANIFEST = REPO_ROOT / "docs" / "E3_manifest.json"
ATTEMPTS = REPO_ROOT / "docs" / "E3_attempts.jsonl"


def manifest() -> tuple[dict, str]:
    raw = MANIFEST.read_bytes().replace(b"\r\n", b"\n")
    return json.loads(raw), hashlib.sha256(raw).hexdigest()


def git_sha() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, text=True).strip()
    except Exception:  # pragma: no cover
        return "desconhecido"


def log_attempt(entry: dict) -> None:
    with ATTEMPTS.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")


def common_valid(data: e3.E3Data) -> pd.Series:
    """Critério de exclusão comum às comparações principais (interseção CAND-nat, REF-nat, REF-mem)."""
    return data.valid["cand_nat"] & data.valid["ref_nat"] & data.valid["ref_mem"]


def exclusion_table(data: e3.E3Data) -> dict:
    lab = data.labels
    test = (lab.index >= pd.Timestamp("2023-07-01", tz="UTC"))
    total = int(test.sum())
    out = {"decisoes_hh00_no_teste": total}
    for k in ("cand_nat", "ref_nat", "ref_mem", "cand_ctx"):
        out[f"invalidas_{k}"] = int((~data.valid[k][test]).sum())
    out["rotulo_ausente"] = int(lab.loc[test, ["r", "r_delay"]].isna().any(axis=1).sum())
    cv = common_valid(data)
    out["validas_intersecao"] = int(cv[test].sum())
    out["excluidas_intersecao"] = total - out["validas_intersecao"]
    out["horas_excluidas_exemplos"] = [t.isoformat() for t in lab.index[test & ~cv.to_numpy()][:40]]
    out["periodo_total_decisoes_hh00"] = int(len(lab))
    out["validas_intersecao_periodo_total"] = int(cv.sum())
    return out


class ModelCache:
    def __init__(self):
        self.store: dict = {}

    def get(self, key, fn):
        if key not in self.store:
            self.store[key] = fn()
        return self.store[key]


def run_config(cfg: dict, data: e3.E3Data, cache: ModelCache) -> tuple[pd.DataFrame, list[dict]]:
    base = cfg["base"]
    fbase = "cand_ctx" if cfg["context_timeframes"] else base
    cols = e3.feature_list(data, fbase, cfg["feature_variant"])
    F = data.features[fbase]
    lab = data.labels
    valid = common_valid(data) & data.valid[fbase]
    times = pd.DatetimeIndex(lab.index)
    c_rt = cfg["cost_round_trip_bps"] / 1e4
    costs = e3.COSTS[cfg["cost_round_trip_bps"]]
    target, model, window = cfg["target"], cfg["model"], cfg["train_window"]
    X_all = F[cols].to_numpy(float)
    r_all = lab["r"].to_numpy(float)
    rows, months = [], []

    for m in e3.test_months():
        bl = e3.month_blocks(m, window)
        mk = {name: e3.block_mask(times, *getattr(bl, name)) & valid.to_numpy() for name in ("train", "cal", "sel")}
        # teste|teste não exige separação (pré-registro 3.3); teste|reservado já é garantido por LAST_DECISION
        mk["test"] = np.asarray((times >= bl.test[0]) & (times < bl.test[1]) & (times <= e3.LAST_DECISION)) & valid.to_numpy()
        if cfg["train_rows"] == "all_15m":
            ra = data.ref_all
            tmask = e3.block_mask(pd.DatetimeIndex(ra.index), *bl.train)
            Xtr, rtr = ra.loc[tmask, cols].to_numpy(float), ra.loc[tmask, "r"].to_numpy(float)
        else:
            Xtr, rtr = X_all[mk["train"]], r_all[mk["train"]]
        cost_key = c_rt if target == "three_class" else None
        key = (fbase, tuple(cols), target, model, window, cfg["train_rows"], cost_key, m)
        fitted = cache.get(key, lambda X=Xtr, r=rtr: e3.fit_model(target, model, X, r, c_rt))

        Xc, rc = X_all[mk["cal"]], r_all[mk["cal"]]
        s_cal = fitted.score(Xc)
        g = e3.payoff_map(s_cal, rc)
        calib = None
        if target == "binary":
            calib = e3.platt(fitted.proba(Xc)[:, 1], (rc > 0).astype(int))
        elif target == "three_class":
            calib, temp = e3.temperature(fitted.proba(Xc), e3.three_class(rc, c_rt))

        sel_t = times[mk["sel"]]
        g_sel = g(fitted.score(X_all[mk["sel"]]))
        tau, tau_table = e3.select_tau(
            g_sel, (lab["entry_open"].to_numpy()[mk["sel"]], lab["exit_open"].to_numpy()[mk["sel"]]),
            sel_t, costs, c_rt, e3.block_days(*bl.sel),
        )

        tt = mk["test"]
        Xt = X_all[tt]
        s_t = fitted.score(Xt)
        g_t = g(s_t)
        trade = (g_t - c_rt - tau / 1e4 > 0) if tau is not None else np.zeros(len(s_t), bool)
        out = pd.DataFrame(index=times[tt])
        out["month"] = m.strftime("%Y-%m")
        out["score"], out["g"], out["trade"] = s_t, g_t, trade
        for col in ("r", "entry_open", "exit_open", "entry_open_delay", "exit_open_delay", "r_delay"):
            out[col] = lab[col].to_numpy()[tt]
        if target == "binary":
            p = fitted.proba(Xt)[:, 1]
            out["p_raw"], out["p_cal"] = p, calib(p)
        elif target == "three_class":
            P = fitted.proba(Xt)
            Pc = calib(P)
            for k in range(3):
                out[f"P{k}_raw"], out[f"P{k}_cal"] = P[:, k], Pc[:, k]
        else:
            out["mu"] = s_t
            out["train_mean"] = float(np.mean(rtr))
        rows.append(out)
        months.append({
            "month": m.strftime("%Y-%m"), "train": [str(x) for x in bl.train], "cal": [str(x) for x in bl.cal],
            "sel": [str(x) for x in bl.sel], "test": [str(x) for x in bl.test],
            "n_train": int(len(rtr)), "n_cal": int(mk["cal"].sum()), "n_sel": int(mk["sel"].sum()),
            "n_test": int(tt.sum()), "tau_bps": tau, "tau_table": tau_table, "n_trades_test": int(trade.sum()),
            "last_train_decision": str(times[mk["train"]].max()) if cfg["train_rows"] != "all_15m" else None,
            "temperature": temp if target == "three_class" else None,
        })
    pred = pd.concat(rows)
    pred.index.name = "decision_time"
    assert pred.index.max() <= e3.LAST_DECISION and (pred.index + 2 * e3.H <= DEV_CUTOFF).all()
    return pred, months


def run(ids: list[str] | None = None, run_id: str | None = None) -> Path:
    man, man_sha = manifest()
    cfgs = [c for c in man["configurations"] if not c.get("reserve")]
    known = {c["id"] for c in man["configurations"]}
    if ids:
        unknown = set(ids) - known
        if unknown:
            raise ValueError(f"Configurações fora do manifesto: {sorted(unknown)}")
        cfgs = [c for c in cfgs if c["id"] in ids]
    settings = get_settings()
    dev = load_dev_candles(settings.data_dir)
    fp = fingerprint(dev)
    data = e3.build_e3_data(dev)
    run_id = run_id or datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out = settings.reports_dir / "E3" / run_id
    out.mkdir(parents=True, exist_ok=True)
    (out / "exclusions.json").write_text(json.dumps(exclusion_table(data), indent=1), encoding="utf-8")
    data.labels.to_parquet(out / "labels.parquet")
    # faixas de volatilidade: tercis de vol_20 (1h) com cortes do treino inicial
    v = data.features["cand_nat"]["vol_20"]
    ok = common_valid(data) & (v.index < pd.Timestamp("2023-01-01", tz="UTC"))
    cuts = v[ok].quantile([1 / 3, 2 / 3]).tolist()
    pd.DataFrame({"vol_20_1h": v}).to_parquet(out / "vol.parquet")
    meta = {"run_id": run_id, "git_sha": git_sha(), "manifest_sha256": man_sha, "data_fingerprint": fp,
            "vol_tercile_cuts": cuts, "started_utc": datetime.now(UTC).isoformat()}
    (out / "run_meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    cache = ModelCache()
    all_months = {}
    for cfg in cfgs:
        t0 = time.time()
        entry = {"run_id": run_id, "config": cfg["id"], "git_sha": meta["git_sha"], "manifest_sha256": man_sha,
                 "data_fingerprint": fp, "started_utc": datetime.now(UTC).isoformat()}
        try:
            pred, months = run_config(cfg, data, cache)
            pred.to_parquet(out / f"{cfg['id']}.parquet")
            all_months[cfg["id"]] = months
            entry.update(status="ok", n_test=int(len(pred)), n_trades=int(pred["trade"].sum()))
        except Exception as exc:  # registra falhas também
            entry.update(status="falhou", error=repr(exc), trace=traceback.format_exc()[-2000:])
        entry["seconds"] = round(time.time() - t0, 1)
        log_attempt(entry)
        print(json.dumps({k: entry[k] for k in ("config", "status", "seconds")} | {"n_trades": entry.get("n_trades")}), flush=True)
    (out / "months.json").write_text(json.dumps(all_months, indent=1, default=str), encoding="utf-8")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", nargs="*")
    ap.add_argument("--run-id")
    a = ap.parse_args()
    print(run(a.ids, a.run_id))
