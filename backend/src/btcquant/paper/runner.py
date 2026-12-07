"""Executor de paper trading: a cada candle fechado, prevê, registra e liquida."""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime, timedelta

import pandas as pd

from ..data.binance import BinanceClient
from ..data.schema import interval_ms
from ..models.artifact import ModelArtifact, predict_latest
from .ledger import Ledger, LedgerError, PredictionIn

log = logging.getLogger(__name__)
HISTORY_BARS = 1500  # cobre o aquecimento das features (inclusive 4h)


def settle_pending(ledger: Ledger, client: BinanceClient, now: datetime | None = None) -> int:
    """Liquida previsões cuja janela terminou: saída = fechamento do candle que termina em exit_time."""
    now = now or datetime.now(UTC)
    done = 0
    for p in ledger.pending(now):
        step = interval_ms(p["interval"])
        exit_ms = int(datetime.fromisoformat(p["exit_time_utc"]).timestamp() * 1000)
        df = client.fetch_closed_klines(p["symbol"], p["interval"], exit_ms - step, exit_ms)
        if df.empty:
            continue
        ledger.record_outcome(int(p["id"]), float(df["close"].iloc[-1]), now)
        done += 1
    return done


def step_once(art: ModelArtifact, ledger: Ledger, client: BinanceClient, symbol: str) -> dict:
    settled = settle_pending(ledger, client)
    step = interval_ms(art.spec.interval)
    server_now = client.server_time_ms()
    start = server_now - HISTORY_BARS * step
    candles = client.fetch_closed_klines(symbol, art.spec.interval, start - start % step)
    pred = predict_latest(art, candles)
    price = client.ticker_price(symbol)
    try:
        pid = ledger.record_prediction(
            PredictionIn(
                model_id=art.model_id, symbol=symbol, interval=art.spec.interval, horizon=art.spec.horizon,
                decision_time=datetime.fromisoformat(pred["decision_time"]),
                exit_time=datetime.fromisoformat(pred["exit_time"]),
                entry_price=price, p_up=pred["p_up"], mu=pred["mu"], decision=pred["decision"],
                cost_round_trip=pred["cost_round_trip"], reason=pred["reason"], features=pred["features"],
            )
        )
        pred["ledger_id"] = pid
    except LedgerError as exc:
        pred["ledger_error"] = str(exc)
    pred["settled_now"] = settled
    pred["entry_price_live"] = price
    return pred


def run_forever(art: ModelArtifact, ledger: Ledger, client: BinanceClient, symbol: str, delay_s: float = 3.0) -> None:
    step = timedelta(milliseconds=interval_ms(art.spec.interval))
    log.info("Paper trading de %s em %s; Ctrl+C para parar", art.model_id, art.spec.interval)
    while True:
        now = datetime.now(UTC)
        epoch = datetime(1970, 1, 1, tzinfo=UTC)
        next_close = epoch + ((now - epoch) // step + 1) * step
        time.sleep(max(0.0, (next_close - now).total_seconds() + delay_s))
        try:
            pred = step_once(art, ledger, client, symbol)
            log.info(
                "%s p_up=%.3f mu=%+.5f decisão=%s %s",
                pd.Timestamp(pred["decision_time"]).tz_convert("America/Sao_Paulo"),
                pred["p_up"], pred["mu"], pred["decision"], pred.get("ledger_error", ""),
            )
        except Exception:  # mantém o loop vivo; o erro fica no log
            log.exception("Falha no passo de paper trading")
