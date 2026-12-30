"""Label kejadian: hitungan tangan, paritas mesin, dan keamanan saat data terpotong."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from numora_quant._quant_core_calculation._2_strategy.methods.triple_barrier import (
    label_spans,
    meta_labels,
    triple_barrier,
)
from numora_quant._quant_core_calculation._2_strategy.risk import RiskConfig
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.engine import BacktestConfig, run_backtest
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.tests._helpers import (
    FILTERS,
    FLAT,
    make_bars,
    make_signals,
    random_bars,
)


@pytest.mark.parametrize("side", [1, -1])
@pytest.mark.parametrize(
    "candle, end, label, fill",
    [
        ((100, 104, 99, 102), 1, 1, 104),
        ((100, 103, 98, 99), 1, -1, 98),
        ((100, 105, 97, 100), 1, -1, 98),
        ((107, 108, 106, 107), 2, 1, 104),
        ((96, 97, 95, 96), 2, -1, 96),
        ((107, 108, 97, 98), 2, -1, 98),
    ],
)
def test_fill_matches_engine(
    side: int, candle: tuple[float, float, float, float], end: int, label: int, fill: float
) -> None:
    """Cerminkan harga terhadap 100 untuk SHORT. Jarak target 4, stop 2."""
    o, h, low, c = candle
    if side == -1:
        candle = (200 - o, 200 - low, 200 - h, 200 - c)
        fill = 200 - fill
    bars = make_bars([(99, 99, 99, 99)] + [FLAT] * (end - 1) + [candle, FLAT])
    signals = make_signals(bars, {0: {"side": side, "stop": 100 - side * 2, "take_profit": 100 + side * 4}})
    config = BacktestConfig(filters=FILTERS, risk=RiskConfig(fee_rate=0, slippage_rate=0))
    result = run_backtest(bars, signals, config)
    assert result.n_trades == 1
    width = pd.Series(10.0, index=bars.index)
    width.iloc[0] = 2
    rows = triple_barrier(bars, signals["side"], width=width, profit_mult=2, stop_mult=1, max_bars=2)
    row = rows.iloc[0]
    assert row.resolved and row.side == side and row.label == label
    assert row.entry_pos == 1 and row.end_pos == end
    assert row.entry_price == result.trades.iloc[0].entry_price == 100
    assert row.exit_price == result.trades.iloc[0].exit_price == fill
    assert row.ret == pytest.approx(side * (fill / 100 - 1))
    assert meta_labels(rows).tolist() == [int(label == 1)]


def test_timeout_and_incomplete() -> None:
    bars = make_bars([FLAT, FLAT, (100, 101, 99, 101)])
    bars.index = pd.Index(["x", "z", "a"])
    events = pd.Series([1, -1, 1], index=bars.index)
    rows = triple_barrier(bars, events, width=events.abs() * 2, profit_mult=1, stop_mult=1, max_bars=2)
    assert rows.index.equals(bars.index)
    assert rows.end_pos.tolist() == [2, -1, -1]
    assert rows.entry_pos.tolist() == [1, 2, 3]
    assert rows.resolved.tolist() == [True, False, False]
    assert rows.loc["x", "label"] == 0 and rows.loc["x", "exit_price"] == 101
    assert rows.loc["x", "ret"] == pytest.approx(0.01)
    assert rows.loc[["z", "a"], ["label", "ret", "exit_price"]].isna().all().all()
    assert rows.loc["z", "entry_price"] == 100 and np.isnan(rows.loc["a", "entry_price"])
    assert meta_labels(rows).to_dict() == {"x": 0}
    np.testing.assert_array_equal(label_spans(rows), ([0], [2]))


def test_bad_width_counts_only_events() -> None:
    bars = make_bars([FLAT] * 6)
    events = pd.Series([1, 0, -1, 1, -1, 1])
    widths = pd.Series([np.nan, np.nan, 0, -1, np.inf, 1])
    rows = triple_barrier(bars, events, width=widths, profit_mult=1, stop_mult=1, max_bars=1)
    assert rows.attrs["dropped_width"] == 4 and rows.index.tolist() == [5]
    assert meta_labels(rows).empty
    empty = triple_barrier(bars, events * 0, width=widths, profit_mult=1, stop_mult=1, max_bars=1)
    assert empty.empty and empty.attrs["dropped_width"] == 0
    assert all(len(x) == 0 for x in label_spans(empty))


@pytest.mark.parametrize("profit,stop,horizon", [(0, 1, 1), (1, -1, 1), (np.nan, 1, 1), (1, 1, 0)])
def test_invalid_parameters(profit: float, stop: float, horizon: int) -> None:
    events = pd.Series([1])
    with pytest.raises(ValueError):
        triple_barrier(make_bars([FLAT]), events, width=events, profit_mult=profit, stop_mult=stop, max_bars=horizon)


def test_alignment_and_direction() -> None:
    for events in (pd.Series([1], index=[5]), pd.Series([2])):
        with pytest.raises(ValueError):
            triple_barrier(make_bars([FLAT]), events, width=pd.Series([1]), profit_mult=1, stop_mult=1, max_bars=1)


@pytest.mark.parametrize("seed", [3, 8, 19])
def test_random_reference_and_prefix(seed: int) -> None:
    """Cari waktu sentuh stop dan target terpisah, lalu bandingkan dengan hasil satu lintasan."""
    rng = np.random.default_rng(seed)
    bars = random_bars(120, seed=seed)
    events = pd.Series(rng.integers(-1, 2, len(bars), dtype=np.int8))
    width = pd.Series(rng.uniform(30, 450, len(bars)))
    horizon = 6

    def calculate(n: int) -> pd.DataFrame:
        return triple_barrier(
            bars.iloc[:n], events.iloc[:n], width=width.iloc[:n], profit_mult=1.5, stop_mult=1, max_bars=horizon
        )

    rows = calculate(len(bars))
    assert rows.index.tolist() == np.flatnonzero(events).tolist()
    for t, row in rows.iterrows():
        future = bars.iloc[t + 1 : t + horizon + 1]
        if future.empty:
            assert not row.resolved
            continue
        entry = future.open.iloc[0]
        side = int(events[t])
        stop, target = entry - side * width[t], entry + side * 1.5 * width[t]
        loss = future.low <= stop if side == 1 else future.high >= stop
        win = future.high >= target if side == 1 else future.low <= target
        if loss.any() and (not win.any() or loss.idxmax() <= win.idxmax()):
            j = loss.idxmax()
            fill = (min if side == 1 else max)(stop, bars.open[j])
            label = -1
        elif win.any():
            j, fill, label = win.idxmax(), target, 1
        elif len(future) == horizon:
            j, fill, label = t + horizon, future.close.iloc[-1], 0
        else:
            assert not row.resolved
            continue
        assert row.resolved and row.end_pos == j and row.label == label
        assert row.exit_price == pytest.approx(fill)
        assert row.ret == pytest.approx(side * (fill / entry - 1))

    for n in (2, 45, 91, len(bars)):
        prefix = calculate(n)
        known = prefix.loc[prefix.resolved]
        pd.testing.assert_frame_equal(known, rows.loc[rows.resolved & (rows.end_pos < n)])
        assert prefix.loc[~prefix.resolved, ["label", "exit_price", "ret"]].isna().all().all()
