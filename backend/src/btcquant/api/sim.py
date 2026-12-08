"""Rotas do paper trading com dinheiro fictício (``/api/sim``). Nenhuma ordem real; nenhuma credencial."""

from __future__ import annotations

import json
from typing import Literal

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from ..blocked import BlockedPeriodError
from ..config import Settings
from ..data.binance import BinanceClient
from ..papersim import sources
from ..papersim.engine import ENGINE_VERSION, FORECAST_VERSION, POLICIES, Params, SimError, SimStore
from ..papersim.sources import MAX_CANDLES, WARMUP, Candles

Mode = Literal["synthetic", "replay", "prospective"]


class CreateIn(BaseModel):
    mode: Mode
    policy_id: str = "evidence_gate_v1"
    initial_cash: float = Field(10_000.0, gt=0)
    stake: float = Field(1_000.0, gt=0)
    fee_bps: float = Field(10.0, ge=0, le=100)
    slippage_bps: float = Field(1.5, ge=0, le=100)
    hold_candles: int = Field(4, ge=1, le=96)
    n_candles: int = Field(2_000, ge=10, le=MAX_CANDLES)
    seed: int = Field(42, ge=0, le=2**31 - 1)
    replay_start: str | None = None  # ISO; só no modo replay


class AdvanceIn(BaseModel):
    expected_cursor: int = Field(ge=0)
    steps: int = Field(1, ge=1, le=500)


class StatusIn(BaseModel):
    action: Literal["start", "pause", "close"]


def build_router(s: Settings, require_client_header, now=lambda: None) -> APIRouter:
    r = APIRouter(prefix="/api/sim")
    store = SimStore(s.sim_db_path)

    def candles_for(row) -> Candles:
        src = json.loads(row["source_json"])
        try:
            if row["mode"] == "synthetic":
                return sources.synthetic(int(src["seed"]), int(row["n_candles"]))
            if row["mode"] == "replay":
                return sources.replay(s.data_dir, pd.Timestamp(src["start"]), int(row["n_candles"]))
            with BinanceClient(s.binance_rest_url) as client:
                return sources.prospective(client, s.symbol, s.paper_prospective_enabled, now())
        except BlockedPeriodError as exc:
            raise HTTPException(423, str(exc)) from exc
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc

    @r.get("/config")
    def config() -> dict:
        bounds = sources.replay_bounds(s.data_dir)
        p_ok, p_why = sources.prospective_status(s.paper_prospective_enabled, now())
        return {
            "engine_version": ENGINE_VERSION, "forecast_version": FORECAST_VERSION, "warmup_candles": WARMUP,
            "modes": {
                "synthetic": {"available": True, "label": "Sintético", "note": "Preços gerados por semente; datas fictícias."},
                "replay": {"available": bounds is not None, "label": "Replay histórico",
                           "note": "Partição autorizada, candles fechados antes de 01/12/2025." if bounds else "Partição autorizada ausente.",
                           "first_start": bounds[0].isoformat() if bounds else None,
                           "last_start": bounds[1].isoformat() if bounds else None},
                "prospective": {"available": p_ok, "label": "Prospectivo", "note": p_why},
            },
            "policies": [{"id": p.id, "version": p.version, "label": p.label, "modes": list(p.modes)} for p in POLICIES.values()],
            "defaults": Params().__dict__,
        }

    @r.get("/sessions")
    def sessions() -> list[dict]:
        return store.sessions()

    @r.post("/sessions", dependencies=[Depends(require_client_header)])
    def create(body: CreateIn) -> dict:
        params = Params(body.initial_cash, body.stake, body.fee_bps, body.slippage_bps, body.hold_candles)
        if body.mode == "synthetic":
            source, n = {"seed": body.seed}, body.n_candles
        elif body.mode == "replay":
            if not body.replay_start:
                raise HTTPException(422, "Informe a data inicial do replay.")
            start = pd.Timestamp(body.replay_start)
            start = start.tz_localize("UTC") if start.tzinfo is None else start.tz_convert("UTC")
            c = candles_for({"mode": "replay", "source_json": json.dumps({"start": start.isoformat()}),
                             "n_candles": body.n_candles})
            source, n = {"start": start.isoformat()}, len(c) - WARMUP
        else:
            ok, why = sources.prospective_status(s.paper_prospective_enabled, now())
            if not ok:
                raise HTTPException(423, why)
            source, n = {"since": "2027-01-01T00:00:00+00:00"}, MAX_CANDLES
        try:
            sid = store.create(body.mode, body.policy_id, params, source, n)
        except SimError as exc:
            raise HTTPException(422, str(exc)) from exc
        return store.summary(sid)

    @r.get("/sessions/{sid}")
    def summary(sid: str) -> dict:
        try:
            return store.summary(sid)
        except SimError as exc:
            raise HTTPException(404, str(exc)) from exc

    @r.post("/sessions/{sid}/advance", dependencies=[Depends(require_client_header)])
    def advance(sid: str, body: AdvanceIn) -> dict:
        try:
            row = store.session(sid)
            res = store.advance(sid, body.expected_cursor, body.steps, candles_for(row))
        except SimError as exc:
            raise HTTPException(404, str(exc)) from exc
        return {**res, "summary": store.summary(sid)}

    @r.post("/sessions/{sid}/status", dependencies=[Depends(require_client_header)])
    def status(sid: str, body: StatusIn) -> dict:
        try:
            if body.action == "close":
                store.close_session(sid, candles_for(store.session(sid)))
            else:
                store.set_status(sid, "running" if body.action == "start" else "paused")
        except SimError as exc:
            raise HTTPException(409, str(exc)) from exc
        return store.summary(sid)

    @r.get("/sessions/{sid}/decisions")
    def decisions(sid: str, limit: int = Query(200, ge=1, le=2000), offset: int = Query(0, ge=0),
                  only_rejected: bool = False) -> list[dict]:
        return store.decisions(sid, limit, offset, only_rejected)

    r.store = store  # type: ignore[attr-defined]  # acesso nos testes
    return r

