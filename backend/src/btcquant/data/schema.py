"""Esquema canônico de candles.

Convenções (válidas em todo o projeto):
- ``open_time`` é o início do candle, em UTC (pandas ``datetime64[ns, UTC]``).
- Um candle só fica *disponível* em ``open_time + intervalo`` (seu fechamento).
  Qualquer feature calculada com um candle só pode ser usada a partir desse instante.
- Somente candles **fechados** são persistidos. O candle em formação é tratado
  apenas na camada de visualização ao vivo.
"""

from __future__ import annotations

import pandas as pd

INTERVAL_MS: dict[str, int] = {
    "1m": 60_000,
    "5m": 5 * 60_000,
    "15m": 15 * 60_000,
    "30m": 30 * 60_000,
    "1h": 60 * 60_000,
    "4h": 4 * 60 * 60_000,
    "1d": 24 * 60 * 60_000,
}

CANDLE_COLUMNS = [
    "open_time",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "quote_volume",
    "trades",
    "taker_buy_base",
    "taker_buy_quote",
]

PRICE_COLUMNS = ["open", "high", "low", "close"]


def interval_ms(interval: str) -> int:
    try:
        return INTERVAL_MS[interval]
    except KeyError as exc:  # pragma: no cover - mensagem amigável
        raise ValueError(f"Intervalo não suportado: {interval!r}. Use um de {sorted(INTERVAL_MS)}") from exc


def interval_timedelta(interval: str) -> pd.Timedelta:
    return pd.Timedelta(milliseconds=interval_ms(interval))


def periods_per_year(interval: str) -> float:
    """BTC negocia 24/7: 365 dias por ano."""
    return 365 * 24 * 60 * 60_000 / interval_ms(interval)


def normalize_candles(df: pd.DataFrame) -> pd.DataFrame:
    """Garante tipos, ordenação e unicidade por ``open_time``.

    Duplicatas são removidas mantendo a **última** ocorrência (a versão mais
    recente baixada de um candle fechado é a definitiva).
    """
    out = df.copy()
    if not pd.api.types.is_datetime64_any_dtype(out["open_time"]):
        out["open_time"] = pd.to_datetime(out["open_time"], unit="ms", utc=True)
    elif out["open_time"].dt.tz is None:
        out["open_time"] = out["open_time"].dt.tz_localize("UTC")
    for col in CANDLE_COLUMNS[1:]:
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce").astype("float64")
    out = out.sort_values("open_time").drop_duplicates("open_time", keep="last").reset_index(drop=True)
    return out


_EPOCH = pd.Timestamp(0, tz="UTC")


def to_epoch_ms(times: pd.Series | pd.DatetimeIndex) -> pd.Series | pd.Index:
    """Converte datetimes UTC em milissegundos desde a época.

    Independe da resolução interna (ns no pandas 2, us por padrão no pandas 3).
    Nunca use ``astype('int64') // 1_000_000``: assume nanossegundos.
    """
    return (times - _EPOCH) // pd.Timedelta(milliseconds=1)
