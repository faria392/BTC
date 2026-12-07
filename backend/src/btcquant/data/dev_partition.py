"""Partição autorizada de desenvolvimento (E3).

Regras (docs/PREREG_E3_1H.md):
- O período a partir de ``DEV_CUTOFF`` (2025-12-01T00:00Z) é reservado. A partição é baixada com
  ``endTime`` limitado **na origem**, então nenhum candle reservado é transferido.
- O código de pesquisa do E3 só lê arquivos sob ``<data_dir>/dev``. ``load_dev_candles`` **recusa**
  (não filtra) qualquer arquivo que contenha candles com fechamento na fronteira ou depois dela.
- ``close_time`` da Binance é guardado para verificar o fechamento candle a candle.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from .binance import BinanceClient
from .schema import interval_ms, to_epoch_ms

DEV_START = pd.Timestamp("2021-12-08T00:00:00Z")
DEV_CUTOFF = pd.Timestamp("2025-12-01T00:00:00Z")
DEV_SUBDIR = "dev"
SOURCE = "binance_spot"

DEV_COLUMNS = [
    "open_time", "close_time", "open", "high", "low", "close", "volume",
    "quote_volume", "trades", "taker_buy_base", "taker_buy_quote",
]


class ReservedPeriodError(RuntimeError):
    """Tentativa de usar dados do período reservado."""


def _ms(t: pd.Timestamp) -> int:
    return int(t.timestamp() * 1000)


def dev_path(data_dir: Path, symbol: str, interval: str) -> Path:
    return Path(data_dir) / DEV_SUBDIR / SOURCE / symbol / f"{interval}.parquet"


def rows_to_dev_frame(rows: list[list]) -> pd.DataFrame:
    """Converte klines brutos preservando ``close_time`` (sem reordenar nem deduplicar: a validação decide)."""
    df = pd.DataFrame(
        {
            "open_time": pd.to_datetime([int(r[0]) for r in rows], unit="ms", utc=True),
            "close_time": pd.to_datetime([int(r[6]) for r in rows], unit="ms", utc=True),
            "open": [float(r[1]) for r in rows],
            "high": [float(r[2]) for r in rows],
            "low": [float(r[3]) for r in rows],
            "close": [float(r[4]) for r in rows],
            "volume": [float(r[5]) for r in rows],
            "quote_volume": [float(r[7]) for r in rows],
            "trades": [float(r[8]) for r in rows],
            "taker_buy_base": [float(r[9]) for r in rows],
            "taker_buy_quote": [float(r[10]) for r in rows],
        },
        columns=DEV_COLUMNS,
    )
    return df


def assert_before_cutoff(df: pd.DataFrame, interval: str, cutoff: pd.Timestamp = DEV_CUTOFF) -> None:
    """Todo candle precisa **fechar** antes da fronteira."""
    if df.empty:
        return
    step = pd.Timedelta(milliseconds=interval_ms(interval))
    last_close = df["open_time"].max() + step
    if last_close > cutoff:
        raise ReservedPeriodError(f"candle termina em {last_close} > fronteira {cutoff}")
    if "close_time" in df and (df["close_time"] >= cutoff).any():
        raise ReservedPeriodError("close_time na fronteira ou depois dela")


def validate_dev_candles(df: pd.DataFrame, interval: str) -> dict:
    """Checagens de integridade. Retorna um relatório; não altera os dados."""
    step_ms = interval_ms(interval)
    ot = to_epoch_ms(df["open_time"]).to_numpy("int64")
    ct = to_epoch_ms(df["close_time"]).to_numpy("int64")
    sorted_ok = bool(np.all(np.diff(ot) > 0))
    dup = int(pd.Series(ot).duplicated().sum())
    misaligned = int((ot % step_ms != 0).sum())
    bad_close = int((ct != ot + step_ms - 1).sum())
    o, h, low, c = (df[k].to_numpy(float) for k in ("open", "high", "low", "close"))
    bad_ohlc = int(((h < np.maximum(o, c)) | (low > np.minimum(o, c)) | (np.minimum.reduce([o, h, low, c]) <= 0)).sum())
    nan_rows = int(df[["open", "high", "low", "close", "volume"]].isna().any(axis=1).sum())
    zero_vol = df.loc[df["volume"] <= 0, "open_time"]
    expected = pd.date_range(df["open_time"].iloc[0], df["open_time"].iloc[-1], freq=pd.Timedelta(milliseconds=step_ms))
    missing = expected.difference(pd.DatetimeIndex(df["open_time"]))
    gaps = []
    if len(missing):
        s = pd.Series(missing)
        grp = (s.diff() != pd.Timedelta(milliseconds=step_ms)).cumsum()
        gaps = [{"start": g.iloc[0].isoformat(), "missing_candles": int(len(g))} for _, g in s.groupby(grp)]
    report = {
        "rows": int(len(df)),
        "first_open_time": df["open_time"].iloc[0].isoformat(),
        "last_open_time": df["open_time"].iloc[-1].isoformat(),
        "strictly_increasing": sorted_ok,
        "duplicates": dup,
        "misaligned": misaligned,
        "close_time_mismatch": bad_close,
        "close_time_mismatch_times": [t.isoformat() for t in df.loc[ct != ot + step_ms - 1, "open_time"]],
        "inconsistent_ohlc": bad_ohlc,
        "nan_rows": nan_rows,
        "zero_volume_candles": int(len(zero_vol)),
        "zero_volume_times": [t.isoformat() for t in zero_vol],
        "missing_candles": int(len(missing)),
        "gaps": gaps,
    }
    # Fechamento antecipado (incidente da exchange) e volume zero não invalidam o arquivo: o candle é
    # marcado como inválido (coluna ``valid``) e tratado como ausente pelo E3.
    report["structurally_ok"] = sorted_ok and dup == 0 and misaligned == 0 and bad_ohlc == 0 and nan_rows == 0
    return report


def fingerprint(df: pd.DataFrame) -> str:
    h = hashlib.sha256()
    h.update(to_epoch_ms(df["open_time"]).to_numpy("int64").tobytes())
    h.update(df[["open", "high", "low", "close", "volume"]].to_numpy(float).tobytes())
    return h.hexdigest()[:16]


def fetch_dev_partition(
    data_dir: Path, symbol: str = "BTCUSDT", interval: str = "15m",
    start: pd.Timestamp = DEV_START, cutoff: pd.Timestamp = DEV_CUTOFF,
    client: BinanceClient | None = None,
) -> dict:
    """Baixa ``[start, cutoff)`` com ``endTime`` limitado na origem. Nunca sobrescreve."""
    path = dev_path(data_dir, symbol, interval)
    if path.exists():
        raise FileExistsError(f"{path} já existe; a partição não é sobrescrita")
    own = client is None
    client = client or BinanceClient()
    try:
        rows = list(client.iter_klines(symbol, interval, _ms(start), _ms(cutoff)))
    finally:
        if own:
            client.close()
    # Defesa extra: a API não deveria devolver nada >= endTime; se devolver, aborta sem gravar.
    beyond = [r for r in rows if int(r[0]) + interval_ms(interval) > _ms(cutoff) or int(r[6]) >= _ms(cutoff)]
    if beyond:
        raise ReservedPeriodError(f"a origem devolveu {len(beyond)} candles na fronteira ou depois; nada gravado")
    df = rows_to_dev_frame(rows)
    assert_before_cutoff(df, interval, cutoff)
    if (df["open_time"] < start).any():
        raise ValueError("candle anterior ao início pedido")
    report = validate_dev_candles(df, interval)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".parquet.tmp")
    df.to_parquet(tmp, index=False)
    tmp.replace(path)
    meta = {
        "source": SOURCE, "symbol": symbol, "interval": interval,
        "requested_start_utc": start.isoformat(), "cutoff_exclusive_utc": cutoff.isoformat(),
        "downloaded_at_utc": datetime.now(UTC).isoformat(),
        "endpoint_endTime_ms": _ms(cutoff) - 1,
        "fingerprint": fingerprint(df),
        "validation": report,
    }
    path.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def load_dev_candles(
    data_dir: Path, symbol: str = "BTCUSDT", interval: str = "15m", cutoff: pd.Timestamp = DEV_CUTOFF,
) -> pd.DataFrame:
    """Carrega **apenas** a partição autorizada e recusa (não filtra) qualquer violação."""
    path = dev_path(data_dir, symbol, interval)
    if not path.exists():
        raise FileNotFoundError(f"Partição autorizada ausente: {path}")
    df = pd.read_parquet(path)
    missing = set(DEV_COLUMNS) - set(df.columns)
    if missing:
        raise ValueError(f"colunas ausentes na partição: {sorted(missing)}")
    for col in ("open_time", "close_time"):
        if df[col].dt.tz is None:
            df[col] = df[col].dt.tz_localize("UTC")
    assert_before_cutoff(df, interval, cutoff)
    rep = validate_dev_candles(df, interval)
    if not rep["structurally_ok"]:
        brief = {k: v for k, v in rep.items() if not k.endswith("_times") and k != "gaps"}
        raise ValueError(f"partição inválida: {json.dumps(brief)}")
    df = df.reset_index(drop=True)
    step = pd.Timedelta(milliseconds=interval_ms(interval))
    complete = df["close_time"] == df["open_time"] + step - pd.Timedelta(milliseconds=1)
    df["valid"] = complete & (df["volume"] > 0)
    return df
