"""Período bloqueado 2025-12-01 → 2026-12-31: API e CLI não consultam dados do período (só dados sintéticos)."""

from __future__ import annotations

import json

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import btcquant.api.main as api_main
import btcquant.cli as cli
from btcquant.blocked import (
    BLOCK_END,
    BLOCK_START,
    BlockedPeriodError,
    assert_live_allowed,
    block_active,
    touches_block,
)
from btcquant.config import Settings
from btcquant.data.dev_partition import fetch_dev_partition

from .test_dev_partition import FakeClient, _rows


def test_block_window():
    assert BLOCK_START == pd.Timestamp("2025-12-01T00:00:00Z")
    # regra original (sem o desvio D3)
    assert block_active(pd.Timestamp("2026-12-07T12:00Z"), lifted=False)
    assert block_active(pd.Timestamp("2026-12-31T23:59:59Z"), lifted=False)
    assert not block_active(BLOCK_END, lifted=False)
    with pytest.raises(BlockedPeriodError):
        assert_live_allowed(pd.Timestamp("2025-12-01T00:00Z"), lifted=False)
    assert_live_allowed(pd.Timestamp("2027-01-02T00:00Z"), lifted=False)


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        ("2021-12-08", "2025-11-30T23:45Z", False),
        ("2021-12-08", "2025-12-08T13:30Z", True),  # E1/E2: teste até 2025-12-08
        ("2021-12-11", "2026-12-07T02:45Z", True),  # artefato treinado até 2026-12-07
        ("2027-01-01", "2027-02-01", False),
        (None, "2024-01-01", True),  # data ausente: prudência
    ],
)
def test_touches_block(start, end, expected):
    assert touches_block(start, end) is expected


def test_deviation_d1_releases_only_live_display():
    import btcquant.blocked as b
    assert b.LIVE_DISPLAY_RELEASED is True  # desvio D1, decisão do usuário em 2026-12-07
    assert b.live_allowed(pd.Timestamp("2026-12-07T12:00Z"))
    assert b.block_active(pd.Timestamp("2026-12-07T12:00Z"), lifted=False)


def test_deviation_d3_lifts_app_block_but_not_research_partition():
    import btcquant.blocked as b
    from btcquant.data.dev_partition import DEV_CUTOFF
    assert b.BLOCK_LIFTED is True  # desvio D3, decisão do usuário em 2026-12-08
    assert not b.block_active(pd.Timestamp("2026-12-08T12:00Z"))
    b.assert_live_allowed(pd.Timestamp("2026-12-08T12:00Z"))
    assert DEV_CUTOFF == pd.Timestamp("2025-12-01T00:00Z")  # a partição da pesquisa (E4) não muda


@pytest.fixture
def client(tmp_path, monkeypatch):
    fetch_dev_partition(tmp_path, client=FakeClient(_rows("2025-11-30T20:00:00Z", 16)),
                        start=pd.Timestamp("2025-11-30T20:00:00Z"))
    raw = tmp_path / "raw" / "binance_spot" / "BTCUSDT"
    raw.mkdir(parents=True)
    (raw / "15m.parquet").write_bytes(b"nao e parquet: se a API abrir data/raw, quebra")
    rep = tmp_path / "reports" / "R1"
    rep.mkdir(parents=True)
    (rep / "report.json").write_text(json.dumps({
        "id": "R1", "created_at_utc": "2026-12-07", "config": {"interval": "15m", "horizon": 1},
        "data": {"first": "2021-12-08T00:00:00Z", "last": "2026-12-07T00:00:00Z"}, "models": [],
    }), encoding="utf-8")
    (tmp_path / "models").mkdir()
    (tmp_path / "models" / "m1.json").write_text(json.dumps(
        {"model_id": "m1", "spec": {"interval": "15m", "horizon": 1}, "train_start": "2021-12-11T00:00Z", "train_end": "2026-12-07T00:00Z"}), encoding="utf-8")
    (tmp_path / "models" / "m1.joblib").write_bytes(b"")

    class NoNetwork:
        def __init__(self, *a, **k):
            raise AssertionError("a API tentou consultar a Binance durante o bloqueio")

    monkeypatch.setattr(api_main, "BinanceClient", NoNetwork)
    monkeypatch.setattr(api_main, "block_active", lambda now=None: True)
    monkeypatch.setattr(api_main, "live_allowed", lambda now=None: False)  # sem o desvio D1
    return TestClient(api_main.create_app(Settings(data_dir=tmp_path)))


def test_candles_come_only_from_dev_partition(client):
    r = client.get("/api/candles?interval=15m&limit=5000")
    assert r.status_code == 200
    bars = r.json()
    assert len(bars) == 16
    assert max(b["time"] for b in bars) + 900 <= BLOCK_START.timestamp()
    end = int(pd.Timestamp("2025-11-30T21:00Z").timestamp())
    assert all(b["time"] < end for b in client.get(f"/api/candles?end={end}").json())
    assert client.get("/api/candles?interval=1h").status_code == 404  # só 15m na partição
    assert client.get("/api/data/quality?interval=15m").json()["partition"] == "dev"


def test_live_and_reserved_endpoints_refused(client):
    assert client.post("/api/predict/latest?model_id=m1", headers={"X-BQL-Client": "1"}).status_code == 423
    assert client.get("/api/paper/predictions").status_code == 423
    assert client.get("/api/paper/summary").status_code == 423
    assert client.get("/api/experiments/R1").status_code == 423
    listed = client.get("/api/experiments").json()
    assert listed[0]["blocked"] is True and listed[0]["models"] == []
    assert client.get("/api/models").json()[0]["blocked"] is True
    assert client.get("/api/health").json()["blocked_period"]["active"] is True


@pytest.mark.parametrize("cmd", ["fetch", "quality", "experiment", "train"])
def test_cli_refuses_during_block(cmd, monkeypatch, capsys):
    monkeypatch.setattr(cli, "block_active", lambda now=None: True)
    with pytest.raises(SystemExit) as exc:
        cli.main([cmd])
    assert exc.value.code == 2
    assert "bloqueado" in capsys.readouterr().err
