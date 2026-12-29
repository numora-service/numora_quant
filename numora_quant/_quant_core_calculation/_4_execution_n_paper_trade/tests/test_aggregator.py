"""Penggabung candle: hasilnya harus sama dengan `resample_minutes` yang dipakai backtest."""

from __future__ import annotations

import json
import math

import numpy as np
import pytest

from numora_quant._quant_core_calculation._1_data_n_research.features.incremental.bar import Bar
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.bars import resample_minutes
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.aggregator import BarAggregator

from ._helpers import MINUTE, T0, gappy_bars, to_bars


def _aggregate(frame, minutes, base=1):
    agg = BarAggregator(minutes, base)
    out = [done for bar in to_bars(frame) if (done := agg.push(bar)) is not None]
    return agg, out


@pytest.mark.parametrize("minutes", [1, 5, 15, 45, 60, 7])
@pytest.mark.parametrize("offset", [0, 3, 59])
def test_matches_backtest_resample(minutes, offset):
    frame = gappy_bars(400, seed=minutes + offset, step=MINUTE, start=T0 + offset * MINUTE)
    expected, dropped = resample_minutes(frame, minutes)
    agg, got = _aggregate(frame, minutes)
    assert [b.open_time for b in got] == expected["open_time"].tolist()
    for column in ("open", "high", "low", "close"):
        assert [getattr(b, column) for b in got] == expected[column].tolist()
    assert np.allclose([b.volume for b in got], expected["volume"].to_numpy(), rtol=1e-12, atol=0)
    assert agg.dropped + (1 if agg.pending_count else 0) == dropped


def test_missing_minutes_drop_only_the_affected_candle():
    frame = gappy_bars(60, seed=3, step=MINUTE)
    holed = frame.drop(index=[7, 29]).reset_index(drop=True)  # menit ke-7 (tengah) dan menit ke-29 (slot terakhir)
    expected, dropped = resample_minutes(holed, 15)
    agg, got = _aggregate(holed, 15)
    assert [b.open_time for b in got] == expected["open_time"].tolist() == [T0 + 30 * MINUTE, T0 + 45 * MINUTE]
    assert agg.dropped == dropped == 2


def test_base_larger_than_one_minute():
    frame = gappy_bars(48, seed=4, step=5 * MINUTE)
    expected, _ = resample_minutes(frame, 60, base_minutes=5)
    agg, got = _aggregate(frame, 60, base=5)
    assert agg.need == 12
    assert [b.open_time for b in got] == expected["open_time"].tolist()
    assert [b.high for b in got] == expected["high"].tolist()
    assert [b.low for b in got] == expected["low"].tolist()


def test_taker_volume_is_summed_and_nan_propagates():
    agg = BarAggregator(2)
    assert agg.push(Bar(T0, 1, 2, 1, 2, 3.0, 1.0)) is None
    done = agg.push(Bar(T0 + MINUTE, 2, 5, 0.5, 4, 4.0, 2.5))
    assert done == Bar(T0, 1, 5, 0.5, 4, 7.0, 3.5)
    agg.push(Bar(T0 + 2 * MINUTE, 1, 1, 1, 1, 1.0))
    assert math.isnan(agg.push(Bar(T0 + 3 * MINUTE, 1, 1, 1, 1, 1.0, 1.0)).taker_buy_base)


def test_bucket_start_uses_epoch_boundaries():
    agg = BarAggregator(45)
    assert agg.bucket_start(T0 + 50 * MINUTE) == (T0 + 50 * MINUTE) // (45 * MINUTE) * 45 * MINUTE
    assert agg.bar_ms == 45 * MINUTE and agg.base_ms == MINUTE


@pytest.mark.parametrize(("minutes", "base"), [(0, 1), (-5, 1), (1.5, 1), (True, 1), (10, 3), (60, 0), (60, "1")])
def test_invalid_timeframes_rejected(minutes, base):
    with pytest.raises(ValueError):
        BarAggregator(minutes, base)


@pytest.mark.parametrize("cut", [0, 1, 7, 14, 15, 22])
def test_state_roundtrip_continues_identically(cut):
    frame = gappy_bars(45, seed=9, step=MINUTE)
    bars = to_bars(frame)
    _, expected = _aggregate(frame, 15)
    first = BarAggregator(15)
    got = [done for bar in bars[:cut] if (done := first.push(bar)) is not None]
    second = BarAggregator(15)
    second.load_state_dict(json.loads(json.dumps(first.state_dict())))
    got += [done for bar in bars[cut:] if (done := second.push(bar)) is not None]
    assert repr(got) == repr(expected)  # repr: taker_buy_base NaN tidak sama dengan dirinya sendiri
    assert len(got) == 3
    assert second.dropped == 0


def test_state_for_other_timeframe_or_version_rejected():
    state = BarAggregator(15).state_dict()
    with pytest.raises(ValueError, match="timeframe"):
        BarAggregator(30).load_state_dict(state)
    with pytest.raises(ValueError, match="timeframe"):
        BarAggregator(15, 5).load_state_dict(state)
    with pytest.raises(ValueError, match="Versi"):
        BarAggregator(15).load_state_dict({**state, "version": 99})


def test_state_keeps_dropped_count_and_nan_taker():
    agg = BarAggregator(3)
    agg.push(Bar(T0 + MINUTE, 1, 1, 1, 1, 1.0))  # mulai di tengah: candle ini akan dibuang
    agg.push(Bar(T0 + 2 * MINUTE, 1, 1, 1, 1, 1.0))
    agg.push(Bar(T0 + 3 * MINUTE, 1, 1, 1, 1, 1.0))
    state = agg.state_dict()
    assert state["dropped"] == 1 and state["count"] == 1 and state["taker"] is None
    clone = BarAggregator(3)
    clone.load_state_dict(state)
    assert clone.dropped == 1 and clone.pending_count == 1
