"""Biaya funding historis dihitung tangan dan dibandingkan dengan tarif tetap lama."""

from __future__ import annotations

import pandas as pd
import pytest

from numora_quant._quant_core_calculation._3_backtest_n_optimizing.engine import BacktestConfig, run_backtest

from ._helpers import FILTERS, FLAT, HOUR, T0, make_bars, make_signals


@pytest.mark.parametrize("side", [1, -1])
@pytest.mark.parametrize("rate", [0.001, -0.001])
def test_entry_excluded_exit_included(side, rate):
    bars = make_bars([FLAT, FLAT, (102.0, 102.0, 102.0, 102.0), FLAT])
    signals = make_signals(
        bars, {0: {"side": side, "stop": 100.0 - 10 * side}, 1: {"exit_long": True, "exit_short": True}}
    )
    events = ((T0 + HOUR, 0.3), (T0 + 2 * HOUR, rate), (T0 + 2 * HOUR + 1, -0.4))
    result = run_backtest(bars, signals, BacktestConfig(FILTERS, funding_events=events))
    trade = result.trades.iloc[0]
    # Hanya biaya tepat di keluar: qty x 102 x 0,001, tanda tergantung arah.
    assert trade.funding == pytest.approx(trade.qty * 102 * rate * side)
    old = run_backtest(bars, signals, BacktestConfig(FILTERS))
    assert result.final_equity == pytest.approx(old.final_equity - trade.funding)


def test_no_future_prices_or_rates_and_multiple_events():
    bars = make_bars([FLAT, FLAT, (105.0, 106.0, 104.0, 106.0)])
    signals = make_signals(bars, {0: {"side": 1, "stop": 90.0}})
    early = ((T0 + HOUR + 5, 0.001), (T0 + HOUR + 159, 0.002))
    first = run_backtest(
        bars.iloc[:2], signals.iloc[:2], BacktestConfig(FILTERS, funding_events=early, close_at_end=False)
    )
    events = (*early, (T0 + 3 * HOUR - 1, -0.001))
    result = run_backtest(bars, signals, BacktestConfig(FILTERS, funding_events=events))
    assert result.equity.equity.iloc[:2].tolist() == first.equity.equity.tolist()
    assert result.trades.funding.iloc[0] == pytest.approx(4.934 * (100 * 0.003 - 105 * 0.001))


def test_missing_candle_uses_previous_close_and_gap_stop():
    bars = make_bars([FLAT, (100.0, 102.0, 100.0, 102.0), (85.0, 86.0, 84.0, 85.0)])
    bars.loc[2, "open_time"] = T0 + 3 * HOUR
    signals = make_signals(bars, {0: {"side": 1, "stop": 90.0}})
    events = ((T0 + 2 * HOUR + 1, 0.001), (T0 + 3 * HOUR + 1, 0.3))
    result = run_backtest(bars, signals, BacktestConfig(FILTERS, funding_events=events))
    assert result.trades.funding.iloc[0] == pytest.approx(4.934 * 102 * 0.001)


@pytest.mark.parametrize("side,price", [(1, 115.0), (-1, 85.0)])
def test_gap_target_excludes_event_after_open(side, price):
    bars = make_bars([FLAT, FLAT, (price, price, price, price), FLAT])
    signals = make_signals(bars, {0: {"side": side, "stop": 100.0 - 10 * side, "take_profit": 100.0 + 10 * side}})
    events = ((T0 + 2 * HOUR, 0.001), (T0 + 2 * HOUR + 1, 0.2))
    trade = run_backtest(bars, signals, BacktestConfig(FILTERS, funding_events=events)).trades.iloc[0]
    assert trade.exit_reason == "TAKE_PROFIT"
    assert trade.funding == pytest.approx(side * trade.qty * price * 0.001)
    default = run_backtest(bars, signals, BacktestConfig(FILTERS))
    after = run_backtest(bars, signals, BacktestConfig(FILTERS, funding_events=events[1:]))
    pd.testing.assert_frame_equal(default.trades, after.trades, check_exact=True)
    pd.testing.assert_frame_equal(default.equity, after.equity, check_exact=True)


@pytest.mark.parametrize("events", [((T0, 0.0), (T0, 1.0)), ((T0, float("inf")),), ((T0 + 1, 0.0), (T0, 1.0))])
def test_invalid_events(events):
    with pytest.raises(ValueError, match="funding"):
        BacktestConfig(FILTERS, funding_events=events)


@pytest.mark.parametrize(
    "rate,penultimate,final,net",
    [
        (0.0, 9999.65457066, 9999.30924, -0.6907599999999607),
        (0.0001, 9999.605230660001, 9999.259900000001, -0.7400999999999608),
    ],
)
def test_legacy_exact(rate, penultimate, final, net):
    """Angka acuan mesin sebelum perubahan (7b7c910), tanpa toleransi pembulatan."""
    bars = make_bars([FLAT] * 10)
    signals = make_signals(bars, {0: {"side": 1, "stop": 90.0}})
    result = run_backtest(bars, signals, BacktestConfig(FILTERS, funding_rate_8h=rate))
    assert result.equity.equity.tolist() == [10000.0] + [9999.65457066] * 7 + [penultimate, final]
    assert result.trades.net_pnl.iloc[0] == net
