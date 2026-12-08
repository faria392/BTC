"""Rotas da simulação manual de entrada (``/api/manual``). Nenhuma ordem real; sem capital nem dados pessoais."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from ..config import Settings
from ..papersim.manual import FEE_BPS, SLIPPAGE_BPS, VERSION, ManualError, ManualStore, groups


class EnterIn(BaseModel):
    prediction_id: int
    profile: str = "nenhum"


def build_router(s: Settings, store: ManualStore, require_client_header, client_factory) -> APIRouter:
    r = APIRouter(prefix="/api/manual")

    @r.post("/entries", dependencies=[Depends(require_client_header)])
    def enter(body: EnterIn) -> dict:
        try:
            with client_factory() as client:
                return store.enter(body.prediction_id, client, s.symbol, profile=body.profile)
        except ManualError as exc:
            raise HTTPException(409, str(exc)) from exc

    @r.get("/entries")
    def entries(interval: str | None = Query(None, pattern="^(5m|15m)$"), model_id: str | None = None,
                profile: str | None = None) -> dict:
        """Lista e resumo. Antes, tenta fechar as simulações cujo candle-alvo já terminou."""
        note = None
        try:
            with client_factory() as client:
                now = client.server_time_ms()
                store.resolve_pending(client, s.symbol, now)
        except Exception as exc:  # sem rede: lista o que já existe, com aviso
            import time
            now, note = int(time.time() * 1000), f"Não foi possível consultar a Binance agora ({type(exc).__name__})."
        return {"interval": interval, "model_id": model_id, "profile": profile,
                "entries": store.entries(now, interval=interval, model_id=model_id, profile=profile),
                "summary": store.summary(now, interval=interval, model_id=model_id, profile=profile),
                "groups": groups(store, now, interval), "note": note,
                "conventions": {"version": VERSION, "fee_bps_per_side": FEE_BPS, "slippage_bps_per_side": SLIPPAGE_BPS}}

    return r
