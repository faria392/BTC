"""Fontes de candles de 15m para a simulação.

- **sintético:** passeio aleatório gerado por semente, com datas fictícias (a partir de 2000-01-01). Não é mercado.
- **replay:** partição autorizada (``data/dev``, fechamento < 2025-12-01), lida por ``load_dev_candles``.
- **prospectivo:** candles fechados da Binance **a partir de 2027-01-01**, só com ativação explícita. Nunca pede
  candles do período bloqueado: o pedido começa em ``BLOCK_END`` na origem.

Todas devolvem ``Candles`` com ``WARMUP`` candles antes do primeiro candle simulado (histórico para a estimativa).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from ..blocked import BLOCK_END, BLOCK_START, BlockedPeriodError, block_active
from ..data.dev_partition import DEV_CUTOFF, dev_path, load_dev_candles

Q = pd.Timedelta("15min")
WARMUP = 672  # 7 dias: janela da estimativa histórica B1b
SYNTH_START = pd.Timestamp("2000-01-01T00:00:00Z")
MAX_CANDLES = 20_000


@dataclass(frozen=True)
class Candles:
    times: pd.DatetimeIndex  # início de cada candle
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    label: str  # origem legível, gravada em cada decisão

    def __len__(self) -> int:
        return len(self.times)

    def valid(self, i: int) -> bool:
        o, h, lo, c = self.open[i], self.high[i], self.low[i], self.close[i]
        return bool(np.isfinite([o, h, lo, c]).all() and o > 0 and h >= max(o, c) and lo <= min(o, c))


# ------------------------------------------------------------------------------------------------ sintético
def synthetic(seed: int, n: int) -> Candles:
    """Passeio aleatório log-normal de 15m (σ ≈ 0,25% por candle), determinístico pela semente."""
    total = WARMUP + n
    rng = np.random.default_rng(seed)
    r = rng.normal(0.0, 0.0025, total)
    close = 50_000.0 * np.exp(np.cumsum(r))
    open_ = np.r_[50_000.0, close[:-1]]
    high = np.maximum(open_, close) * (1 + np.abs(rng.normal(0, 0.0012, total)))
    low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, 0.0012, total)))
    times = pd.date_range(SYNTH_START, periods=total, freq=Q)
    return Candles(times, open_, high, low, close, f"sintético · semente {seed}")


# --------------------------------------------------------------------------------------------------- replay
@lru_cache(maxsize=2)
def _dev_grid(path: str, mtime: float) -> pd.DataFrame:
    dev = load_dev_candles(Path(path).parents[3])  # .../data/dev/binance_spot/BTCUSDT/15m.parquet → data_dir
    df = dev.set_index("open_time").sort_index()
    df = df[["open", "high", "low", "close"]].where(df["valid"], np.nan)
    grid = pd.date_range(df.index[0], df.index[-1], freq=Q)
    return df.reindex(grid)


def replay_bounds(data_dir: Path) -> tuple[pd.Timestamp, pd.Timestamp] | None:
    """Primeiro e último início de simulação possíveis na partição autorizada."""
    p = dev_path(data_dir, "BTCUSDT", "15m")
    if not p.exists():
        return None
    g = _dev_grid(str(p), p.stat().st_mtime)
    return g.index[0] + WARMUP * Q, g.index[-1]


def replay(data_dir: Path, start: pd.Timestamp, n: int) -> Candles:
    p = dev_path(data_dir, "BTCUSDT", "15m")
    if not p.exists():
        raise FileNotFoundError("Partição autorizada ausente em data/dev.")
    g = _dev_grid(str(p), p.stat().st_mtime)
    start = pd.Timestamp(start).tz_convert("UTC") if pd.Timestamp(start).tzinfo else pd.Timestamp(start, tz="UTC")
    start = start.floor("15min")
    if start - WARMUP * Q < g.index[0]:
        raise ValueError(f"Início muito cedo: a estimativa precisa de 7 dias antes ({(g.index[0] + WARMUP * Q).isoformat()}).")
    sl = g.loc[start - WARMUP * Q:].iloc[: WARMUP + n]
    if len(sl) <= WARMUP:
        raise ValueError("Não há candles autorizados depois desse início.")
    if sl.index[-1] + Q > DEV_CUTOFF:  # defesa: o carregador já recusa
        raise BlockedPeriodError("replay tocaria o período bloqueado")
    return Candles(pd.DatetimeIndex(sl.index), *(sl[k].to_numpy(float) for k in ("open", "high", "low", "close")),
                   label=f"replay histórico · partição autorizada (< {BLOCK_START.date()})")


# ---------------------------------------------------------------------------------------------- prospectivo
def prospective_status(enabled: bool, now: datetime | None = None, lifted: bool | None = None) -> tuple[bool, str]:
    """Disponível sem bloqueio vigente (D3 retira o bloqueio) **e** com ativação explícita (BTCQ_PAPER_PROSPECTIVE=1)."""
    if block_active(now, lifted):
        return False, "Bloqueado até 01/01/2027 pelo protocolo de pesquisa (período reservado de 01/12/2025 a 31/12/2026)."
    if not enabled:
        return False, "Preparado, mas desativado: defina BTCQ_PAPER_PROSPECTIVE=1 e reinicie o backend para ativar."
    return True, "Coleta prospectiva ativa: candles fechados da Binance."


def prospective(client, symbol: str, enabled: bool, now: datetime | None = None, lifted: bool | None = None) -> Candles:
    """Candles fechados da Binance. Com o bloqueio vigente, só desde ``BLOCK_END``; sem ele (D3), os mais recentes."""
    ok, why = prospective_status(enabled, now, lifted)
    if not ok:
        raise BlockedPeriodError(why)
    blocked_rule = block_active(pd.Timestamp("2026-06-01T00:00Z"), lifted)  # True = regra original do bloqueio em vigor
    if blocked_rule:
        start_ms = int(BLOCK_END.timestamp() * 1000)  # nunca antes do fim do bloqueio, na origem
    else:
        t = pd.Timestamp(now) if now is not None else pd.Timestamp.now(tz="UTC")
        start_ms = int((t - (WARMUP + MAX_CANDLES) * Q).timestamp() * 1000)
    df = client.fetch_closed_klines(symbol, "15m", start_ms)
    if df.empty:
        raise ValueError("Ainda não há candles fechados disponíveis.")
    if blocked_rule and (df["open_time"] < BLOCK_END).any():
        raise BlockedPeriodError("a fonte devolveu candles do período bloqueado")
    df = df.set_index("open_time").sort_index()
    grid = pd.date_range(df.index[0], df.index[-1], freq=Q)
    df = df[["open", "high", "low", "close"]].reindex(grid)
    return Candles(pd.DatetimeIndex(grid), *(df[k].to_numpy(float) for k in ("open", "high", "low", "close")),
                   label="prospectivo · Binance spot, candles fechados desde 01/01/2027")

