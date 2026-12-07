"""E4 — máxima, mínima e fechamento do candle de 15m (protocolo em docs/PREREG_E4_EXTREMES.md).

Etapa 1 da seção 11 (sem experimento): rótulos, alinhamento causal das features e carregamento protegido.

Contrato temporal (seção 2 do pré-registro):
    candle previsto t, início T = open_time[t], fim T + 15min, O = open[t];
    u = high[t]/O − 1 ≥ 0,  d = low[t]/O − 1 ≤ 0,  r = close[t]/O − 1, com d ≤ r ≤ u;
    features da linha T usam só candles com close_time < T (o último é t−1). Os quantis não usam O.
Só lê a partição autorizada (``data/dev``), via ``load_dev_candles``, que recusa candles do período bloqueado.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from ..data.dev_partition import DEV_CUTOFF, load_dev_candles
from .e3 import _base_frame, grid_15m

Q = pd.Timedelta("15min")
FIRST_LABEL = pd.Timestamp("2022-01-05T00:00:00Z")  # 28 dias de aquecimento (maior janela: SAZONAL)
# Separação: T + 15min (fim do rótulo) <= b − 15min, com b = fronteira  ⇒  último T = fronteira − 30min.
LAST_T = DEV_CUTOFF - 2 * Q  # 2025-11-30T23:30Z
TARGETS = ("u", "d", "r")
QUANTILES = (0.05, 0.10, 0.25, 0.50, 0.75, 0.90, 0.95)


class LabelIntegrityError(ValueError):
    """Candle válido que viola as restrições físicas de OHLC (u ≥ 0, d ≤ 0, d ≤ r ≤ u)."""


def load_e4_candles(data_dir: Path, symbol: str = "BTCUSDT") -> pd.DataFrame:
    """Partição autorizada de 15m. Recusa (não filtra) qualquer candle que feche na fronteira ou depois."""
    return load_dev_candles(data_dir, symbol, "15m", DEV_CUTOFF)


def extreme_labels(g15: pd.DataFrame) -> pd.DataFrame:
    """Rótulos por candle previsto, indexados por T = open_time.

    Candle ausente ou inválido no grid (NaN) não gera rótulo (``valid = False``, alvos NaN).
    Restrições físicas verificadas nos candles válidos; uma violação levanta erro em vez de ser corrigida.
    """
    o, h, low, c = (g15[k] for k in ("open", "high", "low", "close"))
    lab = pd.DataFrame(index=pd.DatetimeIndex(g15.index, name="T"))
    lab["O"] = o
    lab["u"] = h / o - 1
    lab["d"] = low / o - 1
    lab["r"] = c / o - 1
    lab["label_end"] = lab.index + Q
    lab["valid"] = (o > 0) & lab[["u", "d", "r"]].notna().all(axis=1)
    v = lab["valid"].to_numpy()
    u, d, r = (lab[k].to_numpy() for k in TARGETS)
    bad = v & ~((u >= 0) & (d <= 0) & (d <= r) & (r <= u))
    if bad.any():
        raise LabelIntegrityError(f"{int(bad.sum())} candle(s) com OHLC incoerente, ex.: {lab.index[bad][0]}")
    lab.loc[~lab["valid"], list(TARGETS)] = np.nan
    return lab


def causal_features(g15: pd.DataFrame) -> pd.DataFrame:
    """BASE (base_features + calendário + bars_since_gap) do candle t−1, indexada por T = open_time[t].

    ``_base_frame`` indexa cada linha pelo fechamento do candle que a gerou (open_time + 15min), que é
    exatamente o início T do candle seguinte. Logo, a linha T só contém informação com close_time < T.
    """
    f = _base_frame(g15, Q, 1)
    f.index = pd.DatetimeIndex(f.index, name="T")
    return f


def in_window(T: pd.DatetimeIndex) -> np.ndarray:
    """Candles elegíveis do E4: aquecimento cumprido e separação da fronteira respeitada."""
    return np.asarray((T >= FIRST_LABEL) & (T <= LAST_T))


@dataclass
class E4Frame:
    labels: pd.DataFrame  # índice T; O, u, d, r, label_end, valid
    features: pd.DataFrame  # índice T; só informação com close_time < T
    eligible: pd.Series  # rótulo válido, dentro da janela e com features completas


def build_e4_frame(dev: pd.DataFrame) -> E4Frame:
    g15 = grid_15m(dev)
    lab = extreme_labels(g15)
    feat = causal_features(g15).reindex(lab.index)
    if (lab["label_end"] > DEV_CUTOFF).any():
        raise AssertionError("rótulo termina depois da fronteira")  # impossível com a partição validada
    eligible = lab["valid"] & pd.Series(in_window(lab.index), index=lab.index) & feat.notna().all(axis=1)
    return E4Frame(labels=lab, features=feat, eligible=eligible)
