"""Controles negativo e positivo do pipeline inteiro."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from btcquant.config import Settings
from btcquant.research.experiment import ExperimentConfig, run_experiment, save_report

from .conftest import make_candles

FAST = ("base_rate", "momentum", "logistic", "lightgbm")


def _cfg(**kw):
    return ExperimentConfig(interval="15m", horizon=1, higher_timeframes=("1h",), models=FAST, n_folds=3,
                            holdout_frac=0.1, **kw)


def test_random_walk_shows_no_significant_edge():
    """Controle negativo: em passeio aleatório nada pode parecer significativo."""
    report, _ = run_experiment(make_candles(6000, seed=3), _cfg())
    for m in report["models"]:
        lo, hi = m["classification"]["roc_auc_ci95"]
        if lo is not None:
            assert lo < 0.5 + 0.02, m["model"]
        pb = m["by_cost"]["binance_spot_taker"]["pvalue_bonferroni"]
        assert pb is None or pb > 0.05, m["model"]


def test_planted_signal_is_detected():
    """Controle positivo: previsibilidade plantada precisa aparecer no AUC fora da amostra."""
    report, _ = run_experiment(make_candles(6000, seed=4, signal=0.02), _cfg())
    auc = {m["model"]: m["classification"]["roc_auc"] for m in report["models"]}
    assert auc["logistic"] > 0.6 and auc["lightgbm"] > 0.6
    assert abs(auc["base_rate"] - 0.5) < 0.05 or auc["base_rate"] is None
    zero = {m["model"]: m["by_cost"]["zero_cost"]["expectancy_net"] for m in report["models"]}
    assert zero["logistic"] > 0


def test_holdout_untouched_unless_requested():
    report, _ = run_experiment(make_candles(4000, seed=5), _cfg())
    assert report["holdout"] is None and report["holdout_evaluated"] is False
    report2, _ = run_experiment(make_candles(4000, seed=5), _cfg(evaluate_holdout=True))
    assert report2["holdout"]["n"] > 0
    assert report2["holdout"]["start"] > report2["data"]["oos_end"]


@pytest.fixture
def api(tmp_path, monkeypatch):
    import btcquant.api.main as api_main
    from btcquant.api.main import create_app

    # Lógica genérica da API com dados sintéticos de 2024: simula o fim do bloqueio.
    # O comportamento durante o bloqueio é testado em test_blocked.py.
    monkeypatch.setattr(api_main, "block_active", lambda now=None: False)
    monkeypatch.setattr(api_main, "assert_live_allowed", lambda now=None: None)
    s = Settings(data_dir=tmp_path)
    report, preds = run_experiment(make_candles(3000, seed=6), _cfg())
    save_report(report, preds, s.reports_dir)
    return TestClient(create_app(s)), report


def test_api_endpoints(api):
    client, report = api
    assert client.get("/api/health").json()["real_orders"] is False
    lst = client.get("/api/experiments").json()
    assert lst[0]["id"] == report["id"]
    assert client.get(f"/api/experiments/{report['id']}").json()["config"]["interval"] == "15m"
    assert client.get("/api/experiments/..%2Fsecret").status_code in (400, 404)
    assert client.get("/api/data/quality?interval=15m").status_code == 404
    assert client.get("/api/data/quality?interval=7m").status_code == 400
    # POST sem o cabeçalho próprio é recusado (proteção contra disparo por outros sites)
    assert client.post("/api/predict/latest?model_id=x").status_code == 403
    assert client.post("/api/predict/latest?model_id=x", headers={"X-BQL-Client": "1"}).status_code == 404
    pre = client.options("/api/predict/latest", headers={
        "Origin": "https://site-malicioso.example", "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "X-BQL-Client"})
    assert "access-control-allow-origin" not in pre.headers
    summ = client.get("/api/paper/summary").json()
    assert summ["chain"]["ok"] is True


def test_artifact_roundtrip_and_latest_prediction(tmp_path):
    from btcquant.decision.engine import DecisionParams
    from btcquant.features.build import DatasetSpec
    from btcquant.models.artifact import load_artifact, predict_latest, save_artifact, train_artifact

    candles = make_candles(3000, seed=8)
    for name in ("logistic", "lightgbm", "xgboost", "momentum"):
        art = train_artifact(candles, name, DatasetSpec("15m", 1, ("1h",)), "binance_spot_taker", DecisionParams(), "fp")
        loaded = load_artifact(save_artifact(art, tmp_path))
        pred = predict_latest(loaded, candles)
        assert pred["candle_open_time"] == candles["open_time"].iloc[-1].isoformat()
        assert 0 <= pred["p_up"] <= 1 and pred["decision"] in ("long", "short", "flat")
