"""Snapshots congelados de candles para experimentos (ex.: E6, base 5m).

Um snapshot é ``<data_dir>/snapshots/<nome>/dev/binance_spot/<SÍMBOLO>/<intervalo>.parquet``: baixado com ``endTime``
limitado na origem (corte exclusivo), nunca sobrescrito, validado e com fingerprint em ``.meta.json``. É lido com
``load_snapshot``, que recusa (não filtra) qualquer candle que feche no corte ou depois. Os candles são **nativos**
do intervalo pedido (a Binance agrega a partir dos negócios); nada é reconstruído de um intervalo maior.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from .dev_partition import DEV_START, dev_path, fetch_dev_partition, load_dev_candles


def snapshot_dir(data_dir: Path, name: str) -> Path:
    if not name.replace("_", "").replace("-", "").isalnum():
        raise ValueError("nome de snapshot inválido")
    return Path(data_dir) / "snapshots" / name


def snapshot_path(data_dir: Path, name: str, symbol: str, interval: str) -> Path:
    return dev_path(snapshot_dir(data_dir, name), symbol, interval)


def fetch_snapshot(data_dir: Path, name: str, interval: str, cutoff: pd.Timestamp, symbol: str = "BTCUSDT",
                   start: pd.Timestamp = DEV_START, client=None) -> dict:
    return fetch_dev_partition(snapshot_dir(data_dir, name), symbol, interval, start, cutoff, client)


def load_snapshot(data_dir: Path, name: str, interval: str, cutoff: pd.Timestamp, symbol: str = "BTCUSDT") -> pd.DataFrame:
    return load_dev_candles(snapshot_dir(data_dir, name), symbol, interval, cutoff)
