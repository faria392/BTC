"""Treino do modelo de produção (paper) e persistência com proveniência."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from ..decision.engine import COST_PROFILES, DecisionParams, decide, explain
from ..features.build import DatasetSpec, build_dataset
from .registry import make_model


@dataclass
class ModelArtifact:
    model_id: str
    model_name: str
    spec: DatasetSpec
    feature_cols: list[str]
    cost_profile: str
    decision: DecisionParams
    trained_at_utc: str
    train_start: str
    train_end: str
    train_rows: int
    data_fingerprint: str
    validated_by_report: str | None
    predictor: object

    def metadata(self) -> dict:
        d = asdict(self)
        d.pop("predictor")
        return d


def train_artifact(
    candles: pd.DataFrame,
    model_name: str,
    spec: DatasetSpec,
    cost_profile: str,
    decision: DecisionParams,
    data_fingerprint: str,
    validated_by_report: str | None = None,
) -> ModelArtifact:
    ds, feats = build_dataset(candles, spec)
    ds = ds[ds["fwd_logret"].notna()]
    model = make_model(model_name, feats).fit(
        ds[feats].to_numpy(float), ds["y_up"].to_numpy(int), ds["fwd_logret"].to_numpy(float)
    )
    now = datetime.now(UTC)
    return ModelArtifact(
        model_id=f"{model_name}_{spec.interval}_h{spec.horizon}_{now:%Y%m%dT%H%M%SZ}",
        model_name=model_name,
        spec=spec,
        feature_cols=feats,
        cost_profile=cost_profile,
        decision=decision,
        trained_at_utc=now.isoformat(),
        train_start=ds.index[0].isoformat(),
        train_end=ds.index[-1].isoformat(),
        train_rows=int(len(ds)),
        data_fingerprint=data_fingerprint,
        validated_by_report=validated_by_report,
        predictor=model,
    )


def save_artifact(art: ModelArtifact, models_dir: Path) -> Path:
    models_dir = Path(models_dir)
    models_dir.mkdir(parents=True, exist_ok=True)
    path = models_dir / f"{art.model_id}.joblib"
    tmp = path.with_suffix(".joblib.tmp")
    joblib.dump(art, tmp)  # escrita atômica: falha não deixa artefato corrompido
    tmp.replace(path)
    path.with_suffix(".json").write_text(json.dumps(art.metadata(), indent=2, default=str), encoding="utf-8")
    return path


def load_artifact(path: Path) -> ModelArtifact:
    return joblib.load(path)


def list_artifacts(models_dir: Path) -> list[dict]:
    out = []
    for p in sorted(Path(models_dir).glob("*.json")):
        if p.name.endswith(".extremes.json"):  # metadados do modelo de extremos (E6): não é artefato de direção
            continue
        try:
            meta = json.loads(p.read_text(encoding="utf-8"))
            if "model_id" not in meta or "spec" not in meta:
                continue
            meta["path"] = str(p.with_suffix(".joblib"))
            out.append(meta)
        except (OSError, json.JSONDecodeError):
            continue
    return out


def predict_latest(art: ModelArtifact, candles: pd.DataFrame) -> dict:
    """Previsão para o último candle **fechado** em ``candles``."""
    ds, feats = build_dataset(candles, art.spec)
    if feats != art.feature_cols:
        raise ValueError("Features do dataset não batem com as do modelo treinado")
    if ds.empty:
        raise ValueError("Histórico insuficiente para calcular features")
    last = ds.iloc[[-1]]
    last_closed = candles["open_time"].iloc[-1]
    if last.index[0] != last_closed:
        raise ValueError(
            f"Último candle com features ({last.index[0]}) não é o último fechado ({last_closed}); "
            "provável lacuna recente nos dados"
        )
    p, mu = art.predictor.predict(last[feats].to_numpy(float))
    cost = COST_PROFILES[art.cost_profile].round_trip
    d = explain(float(p[0]), float(mu[0]), cost, art.decision)
    step = pd.Timedelta(last["decision_time"].iloc[0] - last.index[0])
    decision_time = last["decision_time"].iloc[0]
    return {
        "model_id": art.model_id,
        "model_name": art.model_name,
        "interval": art.spec.interval,
        "horizon": art.spec.horizon,
        "candle_open_time": last.index[0].isoformat(),
        "decision_time": decision_time.isoformat(),
        "exit_time": (decision_time + art.spec.horizon * step).isoformat(),
        "reference_close": float(last["close"].iloc[0]),
        "p_up": float(p[0]),
        "p_down": float(1 - p[0]),
        "mu": float(mu[0]),
        "signal": int(decide(p, mu, cost, art.decision)[0]),
        **d,
        "features": {k: float(v) for k, v in last[feats].iloc[0].items() if np.isfinite(v)},
        "limitations": [
            "Probabilidade ainda não calibrada em conjunto separado (fase 2).",
            "Sem intervalo de previsão quantílico ainda (fase 2).",
            "Dados de BTC/USDT spot Binance; o CFD da Mitrade tem preço e custos próprios.",
        ],
        "validated_by_report": art.validated_by_report,
    }
