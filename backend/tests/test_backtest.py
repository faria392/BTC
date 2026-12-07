from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from btcquant.backtest.engine import RiskLimits, run_backtest
from btcquant.backtest.metrics import financial_metrics
from btcquant.decision.engine import CostModel, DecisionParams, decide

ZERO = CostModel(0, 0, 0)


def grid(opens, highs=None, lows=None, closes=None):
    n = len(opens)
    idx = pd.date_range("2024-01-01", periods=n, freq="15min", tz="UTC")
    opens = np.asarray(opens, float)
    closes = np.asarray(closes if closes is not None else np.r_[opens[1:], opens[-1]], float)
    highs = np.asarray(highs if highs is not None else np.maximum(opens, closes), float)
    lows = np.asarray(lows if lows is not None else np.minimum(opens, closes), float)
    return pd.DataFrame({"open": opens, "high": highs, "low": lows, "close": closes}, index=idx)


def sig(g, values):
    return pd.Series(values, index=g.index)


def test_entry_is_next_open_not_signal_close():
    g = grid([100, 110, 121, 121, 121])
    res = run_backtest(g, sig(g, [1, 0, 0, 0, 0]), horizon=1, costs=ZERO)
    t = res.trades.iloc[0]
    assert t.entry_price == 110 and t.exit_price == 121  # nunca entra a 100
    assert np.isclose(t.net_return, 0.1)
    assert np.isclose(res.equity.iloc[-1], 1.1)


def test_costs_applied_both_sides():
    g = grid([100, 100, 100, 100])
    c = CostModel(fee_per_side=0.001, half_spread=0.0005, slippage_per_side=0.0)
    res = run_backtest(g, sig(g, [1, 0, 0, 0]), 1, c)
    net = res.trades.iloc[0].net_return
    # entrada a 100.05, saída a 99.95, taxa 0,1% em cada lado
    expected = (99.95 * (1 - 0.001)) / 100.05 * 1 - 0.001 * 1 - 1
    assert np.isclose(net, expected, atol=1e-6)
    assert net < -c.round_trip * 0.9


def test_short_profits_on_drop():
    g = grid([100, 100, 90, 90])
    res = run_backtest(g, sig(g, [-1, 0, 0, 0]), 1, ZERO)
    assert np.isclose(res.trades.iloc[0].net_return, 0.1)


def test_same_side_signal_extends_without_new_cost():
    g = grid([100, 100, 101, 102, 103, 103])
    c = CostModel(0.001, 0, 0)
    res = run_backtest(g, sig(g, [1, 1, 1, 0, 0, 0]), 1, c)
    assert len(res.trades) == 1
    assert res.trades.iloc[0].bars_held == 3


def test_stop_loss_and_ambiguity_is_conservative():
    # candle 1: mínima atinge stop (-2%) e máxima atinge alvo (+2%) → stop assumido
    g = grid([100, 100, 100, 100], highs=[100, 103, 100, 100], lows=[100, 97, 100, 100])
    res = run_backtest(g, sig(g, [1, 0, 0, 0]), 2, ZERO, RiskLimits(stop_loss=0.02, take_profit=0.02))
    t = res.trades.iloc[0]
    assert t.exit_reason == "stop" and np.isclose(t.exit_price, 98)
    assert res.ambiguous_bars == 1


def test_gap_through_stop_fills_at_open():
    g = grid([100, 100, 90, 90, 90], highs=[100, 100, 90, 90, 90], lows=[100, 99.5, 89, 90, 90])
    res = run_backtest(g, sig(g, [1, 0, 0, 0, 0]), 3, ZERO, RiskLimits(stop_loss=0.02))
    t = res.trades.iloc[0]
    assert t.exit_reason == "stop" and t.exit_price == 90  # pior que o stop a 98


def test_no_leverage_allowed():
    with pytest.raises(ValueError):
        RiskLimits(position_fraction=2.0)


def test_drawdown_kill_switch_blocks_new_entries():
    g = grid([100, 100, 50, 50, 50, 60, 70])
    res = run_backtest(g, sig(g, [1, 0, 0, 1, 0, 0, 0]), 1, ZERO, RiskLimits(max_drawdown_halt=0.2))
    assert res.halted_at is not None
    assert len(res.trades) == 1


def test_decision_requires_edge_over_cost():
    p = np.array([0.7, 0.7, 0.3, 0.55, 0.3])
    mu = np.array([0.003, 0.001, -0.003, -0.003, 0.003])
    d = decide(p, mu, cost_round_trip=0.002, params=DecisionParams())
    assert d.tolist() == [1, 0, -1, 0, 0]
    assert decide(p, mu, 0.002, DecisionParams(allow_short=False)).tolist() == [1, 0, 0, 0, 0]


def test_flat_strategy_has_zero_return_and_metrics_work():
    g = grid(np.linspace(100, 120, 50))
    res = run_backtest(g, sig(g, np.zeros(50)), 1, ZERO)
    m = financial_metrics(res, 35040)
    assert m["n_trades"] == 0 and m["total_return_net"] == 0 and m["exposure"] == 0
