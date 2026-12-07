"""Armazenamento permanente de candles em Parquet.

Layout: ``<data_dir>/raw/<fonte>/<símbolo>/<intervalo>.parquet`` mais um arquivo
``.meta.json`` ao lado com a proveniência (fonte, horário de coleta, faixa).

Um arquivo por série é suficiente até alguns milhões de linhas; particionar por
mês só será necessário com 1m de vários anos (ver ROADMAP).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from .schema import normalize_candles


@dataclass(frozen=True)
class SeriesKey:
    source: str
    symbol: str
    interval: str

    def path(self, raw_dir: Path) -> Path:
        return raw_dir / self.source / self.symbol / f"{self.interval}.parquet"


class CandleStore:
    def __init__(self, raw_dir: Path):
        self.raw_dir = Path(raw_dir)

    def path(self, key: SeriesKey) -> Path:
        return key.path(self.raw_dir)

    def load(self, key: SeriesKey) -> pd.DataFrame:
        p = self.path(key)
        if not p.exists():
            raise FileNotFoundError(
                f"Sem dados em {p}. Rode: btcquant fetch --interval {key.interval} --days 1095"
            )
        return normalize_candles(pd.read_parquet(p))

    def exists(self, key: SeriesKey) -> bool:
        return self.path(key).exists()

    def upsert(self, key: SeriesKey, new: pd.DataFrame) -> pd.DataFrame:
        """Mescla candles novos aos existentes; duplicatas resolvidas pelo mais recente."""
        p = self.path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        frames = [new]
        if p.exists():
            frames.insert(0, pd.read_parquet(p))
        merged = normalize_candles(pd.concat(frames, ignore_index=True))
        tmp = p.with_suffix(".parquet.tmp")
        merged.to_parquet(tmp, index=False)
        tmp.replace(p)  # escrita atômica
        self._write_meta(key, merged, appended=len(new))
        return merged

    def _write_meta(self, key: SeriesKey, df: pd.DataFrame, appended: int) -> None:
        meta = {
            "source": key.source,
            "symbol": key.symbol,
            "interval": key.interval,
            "rows": int(len(df)),
            "first_open_time": df["open_time"].iloc[0].isoformat() if len(df) else None,
            "last_open_time": df["open_time"].iloc[-1].isoformat() if len(df) else None,
            "last_ingested_at_utc": datetime.now(UTC).isoformat(),
            "rows_in_last_ingest": int(appended),
            "only_closed_candles": True,
        }
        self.path(key).with_suffix(".meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    def meta(self, key: SeriesKey) -> dict | None:
        p = self.path(key).with_suffix(".meta.json")
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
