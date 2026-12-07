"""Motor de backtest orientado a eventos (barra a barra), sem alavancagem.

Linha do tempo (o mesmo contrato do dataset):
- ``signal[j-1]`` é decidido no fechamento do candle j-1;
- a entrada acontece em ``open[j]`` (nunca no preço que gerou o sinal);
- saída por tempo em ``open[j_entrada + h]``; se o sinal vigente no fechamento
  anterior mantiver o mesmo lado, a posição é **estendida** sem novo custo;
- stop/alvo verificados com high/low de cada candle a partir da entrada. Se o
  preço abrir além do stop (gap), executa-se na abertura (pior preço).
- Se stop e alvo couberem no mesmo candle, assume-se **stop primeiro**
  (conservador) e o caso é contado em ``ambiguous_bars``. Resolver com dados de
  1m está no ROADMAP.

Equity marcada a mercado no fechamento de cada candle.
Uma posição por vez. Tamanho = ``position_fraction`` do equity (≤ 1).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np
import pandas as pd

from ..decision.engine import CostModel


@dataclass(frozen=True)
class RiskLimits:
    position_fraction: float = 1.0
    stop_loss: float | None = None  # fração do preço de entrada, ex.: 0.01
    take_profit: float | None = None
    daily_loss_limit: float | None = None  # ex.: 0.03 → sem novas entradas no dia UTC
    max_drawdown_halt: float | None = None  # ex.: 0.20 → kill switch definitivo

    def __post_init__(self) -> None:
        if not 0 < self.position_fraction <= 1:
            raise ValueError("position_fraction deve estar em (0, 1]: sem alavancagem")


@dataclass
class BacktestResult:
    equity: pd.Series
    trades: pd.DataFrame
    exposure: float
    ambiguous_bars: int
    halted_at: str | None
    params: dict = field(default_factory=dict)


TRADE_COLUMNS = [
    "side", "signal_time", "entry_time", "exit_time", "entry_price", "exit_price",
    "bars_held", "exit_reason", "gross_return", "net_return", "cost_paid",
]


def run_backtest(
    candles: pd.DataFrame,
    signal: pd.Series,
    horizon: int,
    costs: CostModel,
    risk: RiskLimits | None = None,
) -> BacktestResult:
    """``candles``: grid regular indexado por open_time (open/high/low/close, NaN = ausente).
    ``signal``: {-1,0,1} indexado por open_time (decisão no fechamento daquele candle).
    """
    risk = risk or RiskLimits()
    idx = candles.index
    sig = signal.reindex(idx).fillna(0).astype(int).to_numpy()
    o = candles["open"].to_numpy(float)
    hi = candles["high"].to_numpy(float)
    lo = candles["low"].to_numpy(float)
    c = candles["close"].to_numpy(float)
    n = len(idx)
    exec_adj = costs.half_spread + costs.slippage_per_side
    fee = costs.fee_per_side
    f = risk.position_fraction

    equity_curve = np.full(n, np.nan)
    in_pos = np.zeros(n, dtype=bool)
    trades: list[dict] = []
    E = 1.0  # equity realizado
    peak = 1.0
    halted_at: str | None = None
    ambiguous = 0
    day_start_E = 1.0
    current_day = None

    side = 0
    entry_px = units = E_after_entry = cost_entry = 0.0
    entry_j = exit_due = signal_j = -1
    stop_px = tp_px = None
    last_mark = E

    def close_trade(j: int, raw_px: float, reason: str) -> None:
        nonlocal side, E, last_mark
        exit_px = raw_px * (1 - side * exec_adj)
        pnl = side * units * (exit_px - entry_px)
        fee_exit = fee * units * exit_px
        E_before = E
        E = E_after_entry + pnl - fee_exit
        gross = side * (raw_px / o[entry_j] - 1) * f
        trades.append({
            "side": side,
            "signal_time": idx[signal_j],
            "entry_time": idx[entry_j],
            "exit_time": idx[j],
            "entry_price": o[entry_j],
            "exit_price": raw_px,
            "bars_held": j - entry_j + (1 if reason != "time" else 0),
            "exit_reason": reason,
            "gross_return": gross,
            "net_return": E / E_before - 1,
            "cost_paid": gross - (E / E_before - 1),
        })
        side = 0
        last_mark = E

    for j in range(n):
        day = idx[j].date()
        if day != current_day:
            current_day = day
            day_start_E = last_mark

        # 1) saída por tempo na abertura de j (com possível extensão)
        if side != 0 and j == exit_due:
            if j >= 1 and sig[j - 1] == side and halted_at is None:
                exit_due = j + horizon
            elif np.isfinite(o[j]):
                close_trade(j, o[j], "time")
            else:
                exit_due = j + 1  # sem preço (lacuna): sai na próxima abertura disponível

        # 2) entrada na abertura de j a partir do sinal do fechamento de j-1
        can_enter = (
            side == 0 and j >= 1 and sig[j - 1] != 0 and np.isfinite(o[j]) and halted_at is None
            and j + horizon < n
        )
        if can_enter and risk.daily_loss_limit is not None and last_mark / day_start_E - 1 <= -risk.daily_loss_limit:
            can_enter = False
        if can_enter:
            side = int(sig[j - 1])
            signal_j, entry_j, exit_due = j - 1, j, j + horizon
            entry_px = o[j] * (1 + side * exec_adj)
            notional = f * E
            units = notional / entry_px
            cost_entry = fee * notional
            E_after_entry = E - cost_entry
            stop_px = entry_px * (1 - side * risk.stop_loss) if risk.stop_loss else None
            tp_px = entry_px * (1 + side * risk.take_profit) if risk.take_profit else None

        # 3) stop / alvo dentro do candle j
        if side != 0 and np.isfinite(hi[j]):
            hit_stop = stop_px is not None and (lo[j] <= stop_px if side == 1 else hi[j] >= stop_px)
            hit_tp = tp_px is not None and (hi[j] >= tp_px if side == 1 else lo[j] <= tp_px)
            if hit_stop and hit_tp:
                ambiguous += 1
            if hit_stop:
                gap_through = (o[j] <= stop_px) if side == 1 else (o[j] >= stop_px)
                close_trade(j, o[j] if (gap_through and j != entry_j) else stop_px, "stop")
            elif hit_tp:
                close_trade(j, tp_px, "take_profit")

        # 4) marcação a mercado no fechamento de j
        if side != 0:
            in_pos[j] = True
            if np.isfinite(c[j]):
                last_mark = E_after_entry + side * units * (c[j] * (1 - side * exec_adj) - entry_px)
        else:
            last_mark = E
        equity_curve[j] = last_mark
        peak = max(peak, last_mark)
        if risk.max_drawdown_halt is not None and halted_at is None and last_mark / peak - 1 <= -risk.max_drawdown_halt:
            halted_at = idx[j].isoformat()

    # posição aberta no fim: fecha no último fechamento disponível
    if side != 0:
        last_valid = int(np.where(np.isfinite(c))[0][-1])
        close_trade(last_valid, c[last_valid], "end_of_data")
        equity_curve[last_valid:] = E

    equity = pd.Series(equity_curve, index=idx, name="equity").ffill().fillna(1.0)
    trades_df = pd.DataFrame(trades, columns=TRADE_COLUMNS)
    return BacktestResult(
        equity=equity,
        trades=trades_df,
        exposure=float(in_pos.mean()) if n else 0.0,
        ambiguous_bars=ambiguous,
        halted_at=halted_at,
        params={"horizon": horizon, "costs": costs.to_dict(), "risk": asdict(risk)},
    )
