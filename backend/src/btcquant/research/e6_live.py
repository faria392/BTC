"""E6 — modelos EXPERIMENTAIS de exibição (base 5m) e previsão ao vivo dos extremos (pré-registro E6, 10.8).

- Direção: C06 (LightGBM, BASE + contexto 1h/4h fechado) treinado com todo o snapshot ``e6`` até o corte, salvo como artefato
  comum (aparece no seletor 5m) e marcado como experimental.
- Extremos: M2 (LightGBM quantílico) com janela de 12 meses terminando 3 meses antes do corte; conformal nos 3 meses finais.
Nada aqui altera o resultado do E6; as métricas exibidas vêm de ``docs/E6_results_summary.json``.
"""

from __future__ import annotations

# isort: off
import sklearn.linear_model  # noqa: F401  (ordem de DLLs no Windows)
import json
from datetime import UTC, datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor
# isort: on

from ..config import REPO_ROOT
from ..data.schema import interval_ms
from ..data.snapshot import load_snapshot
from ..decision.engine import DecisionParams
from ..features.build import DatasetSpec, build_dataset
from ..models.artifact import save_artifact, train_artifact
from ..models.registry import LGBM_PARAMS
from .e6_data import CUTOFF, HTF, STEP, TFData, add_months, in_block, valid_candles
from .e6_extremes import LEVELS_BPS, TARGETS, TAUS, conformal, ext_features, postprocess, touch_prob

SUMMARY = REPO_ROOT / "docs" / "E6_results_summary.json"


def _summary() -> dict:
    return json.loads(SUMMARY.read_text(encoding="utf-8")) if SUMMARY.exists() else {}


def live_tf(candles_valid: pd.DataFrame, interval: str) -> TFData:
    """Como ``build_tf``, mas sem descartar a última linha (sem rótulo) e com a grade estendida em 1 candle futuro."""
    step = STEP[interval]
    ds, cols_all = build_dataset(candles_valid, DatasetSpec(interval, 1, HTF))
    _, cols_base = build_dataset(candles_valid.tail(5000), DatasetSpec(interval, 1, ()))
    g = candles_valid.set_index("open_time")[["open", "high", "low", "close"]]
    idx = pd.date_range(g.index[0], g.index[-1] + step, freq=step, name="open_time")  # + candle em andamento (vazio)
    f = ds.copy()
    f["T"] = f.index + step
    return TFData(interval, step, f, cols_base, [c for c in cols_all if c not in cols_base], g.reindex(idx))


def train_display(data_dir: Path, models_dir: Path) -> dict:
    s = _summary()
    c = valid_candles(load_snapshot(data_dir, "e6", "5m", CUTOFF))
    # direção (C06)
    art = train_artifact(c, "lightgbm", DatasetSpec("5m", 1, HTF), "binance_spot_taker", DecisionParams(),
                         f"e6:{CUTOFF.date()}", validated_by_report=None)
    p = save_artifact(art, models_dir)
    meta_path = p.with_suffix(".json")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta.update(experimental=True, experiment="E6", config="C06",
                e6=s.get("direction", {}).get("C06"), e6_tests=s.get("tests", {}).get("F1"))
    meta_path.write_text(json.dumps(meta, indent=1, ensure_ascii=False, default=float), encoding="utf-8")
    # extremos (M2)
    d = live_tf(c, "5m")
    ext = ext_features(d)
    T = d.frame["T"]
    sig = ext["sigma_hat"].to_numpy(float)
    X = pd.concat([d.frame[d.base_cols], ext.drop(columns=["sigma_hat"])], axis=1)
    cols = list(X.columns)
    Xv = X.to_numpy(float)
    Y = {"u": d.grid["high"] / d.grid["open"] - 1, "d": d.grid["low"] / d.grid["open"] - 1, "rc": d.grid["close"] / d.grid["open"] - 1}
    Y = {t: v.shift(-1).reindex(d.frame.index).to_numpy(float) for t, v in Y.items()}  # candle t+1
    ok = np.isfinite(sig) & (sig > 0) & np.isfinite(Xv).all(axis=1) & np.all([np.isfinite(Y[t]) for t in TARGETS], axis=0)
    tr = in_block(T, add_months(CUTOFF, -15), add_months(CUTOFF, -3), d.step) & ok
    ca = in_block(T, add_months(CUTOFF, -3), CUTOFF, d.step) & ok
    models = {t: [LGBMRegressor(**{**LGBM_PARAMS, "objective": "quantile", "alpha": tau}).fit(Xv[tr], Y[t][tr]) for tau in TAUS]
              for t in TARGETS}
    raw = postprocess({t: np.column_stack([m.predict(Xv[ca]) for m in models[t]]) for t in TARGETS})
    deltas = {}
    for t in TARGETS:
        adj = conformal(raw[t], Y[t][ca], sig[ca], np.ones(ca.sum(), bool))
        deltas[t] = ((adj - raw[t]) / sig[ca][:, None]).mean(axis=0).tolist()  # δ_τ (constante por coluna)
    now = datetime.now(UTC)
    xid = f"extremes_m2_5m_{now:%Y%m%dT%H%M%SZ}"
    bundle = {"id": xid, "interval": "5m", "method": "M2 (LightGBM quantílico) + conformal", "features": cols, "models": models,
              "deltas": deltas, "taus": TAUS, "train": [str(T[tr].min()), str(T[tr].max())], "calibration": [str(T[ca].min()), str(T[ca].max())],
              "trained_at_utc": now.isoformat(), "experimental": True, "e6": s.get("extremes", {}).get("C15"),
              "e6_test": s.get("tests", {}).get("F1", {}).get("H6_M2_vs_B3_5m")}
    joblib.dump(bundle, models_dir / f"{xid}.joblib")
    (models_dir / f"{xid}.extremes.json").write_text(json.dumps({k: v for k, v in bundle.items() if k != "models"},
                                                              indent=1, ensure_ascii=False, default=float), encoding="utf-8")
    return {"direction": art.model_id, "extremes": xid}


def latest_extremes(models_dir: Path, interval: str = "5m") -> Path | None:
    files = sorted(Path(models_dir).glob(f"extremes_m2_{interval}_*.joblib"))
    return files[-1] if files else None


def predict_extremes_live(bundle: dict, candles: pd.DataFrame, current_open: float) -> dict:
    """Previsão para o candle em andamento (t+1), feita só com candles fechados; níveis em preço a partir da abertura observada."""
    cv = candles.copy()
    cv["valid"] = True
    d = live_tf(valid_candles(cv), bundle["interval"])
    ext = ext_features(d)
    row = d.frame.index[-1]
    X = pd.concat([d.frame[d.base_cols], ext.drop(columns=["sigma_hat"])], axis=1).loc[[row], bundle["features"]].to_numpy(float)
    sig = float(ext.loc[row, "sigma_hat"])
    if not (np.isfinite(X).all() and np.isfinite(sig) and sig > 0):
        raise ValueError("Histórico insuficiente para as features de extremos (são necessários ~36 dias de candles de 5m).")
    raw = postprocess({t: np.column_stack([m.predict(X) for m in bundle["models"][t]]) for t in TARGETS})
    fin = postprocess({t: raw[t] + sig * np.asarray(bundle["deltas"][t])[None, :] for t in TARGETS})
    step = pd.Timedelta(milliseconds=interval_ms(bundle["interval"]))
    T = d.frame.loc[row, "T"]
    out = {"model_id": bundle["id"], "interval": bundle["interval"], "decision_time": T.isoformat(),
           "exit_time": (T + step).isoformat(), "open": current_open, "sigma_hat": sig, "quantiles": {}, "touch": {},
           "experimental": True, "e6": bundle.get("e6"), "e6_test": bundle.get("e6_test")}
    for t in TARGETS:
        out["quantiles"][t] = {f"q{int(tau * 100):02d}": float(v) for tau, v in zip(TAUS, fin[t][0], strict=True)}
    for b in LEVELS_BPS:
        x = b / 1e4
        out["touch"][f"+{b}"] = {"price": current_open * (1 + x), "prob": float(touch_prob(fin["u"], x, True)[0])}
        out["touch"][f"-{b}"] = {"price": current_open * (1 - x), "prob": float(touch_prob(fin["d"], -x, False)[0])}
    return out
