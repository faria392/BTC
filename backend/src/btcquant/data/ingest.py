"""Sincronização incremental do armazenamento local com a Binance."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

import pandas as pd

from .binance import BinanceClient
from .schema import interval_ms, to_epoch_ms
from .store import CandleStore, SeriesKey

log = logging.getLogger(__name__)
SOURCE = "binance_spot"


def sync_series(
    store: CandleStore, client: BinanceClient, symbol: str, interval: str, days: int
) -> pd.DataFrame:
    """Baixa o que falta desde ``days`` atrás (ou desde o último candle salvo)."""
    key = SeriesKey(SOURCE, symbol, interval)
    start = datetime.now(UTC) - timedelta(days=days)
    start_ms = int(start.timestamp() * 1000)
    start_ms -= start_ms % interval_ms(interval)
    if store.exists(key):
        existing = store.load(key)
        if len(existing):
            first_ms = int(to_epoch_ms(existing["open_time"]).iloc[0])
            last_ms = int(to_epoch_ms(existing["open_time"]).iloc[-1])
            if first_ms <= start_ms:
                # rebaixa os 2 últimos candles: corrige eventual revisão/registro parcial
                start_ms = last_ms - 2 * interval_ms(interval)
            # se o usuário pediu mais histórico do que existe, baixa tudo de novo desde start
    log.info("Baixando %s %s desde %s", symbol, interval, pd.Timestamp(start_ms, unit="ms", tz="UTC"))
    new = client.fetch_closed_klines(symbol, interval, start_ms)
    merged = store.upsert(key, new)
    log.info("%s %s: %d novos, %d no total", symbol, interval, len(new), len(merged))
    return merged
