"""Kontrak strategi dan dua strategi acuan."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from numora_quant._quant_core_calculation._2_strategy._common import batch_atr, batch_donchian
from numora_quant._quant_core_calculation._2_strategy.strategies import (
    STRATEGY_REGISTRY,
    SignalError,
    StrategySpec,
    empty_signals,
    get_strategy,
    register_strategy,
    validate_signals,
)

T0 = 1_704_067_200_000
HOUR = 3_600_000


def bars_from_closes(closes: list[float], spread: float = 0.5) -> pd.DataFrame:
    close = np.asarray(closes, dtype=float)
    open_ = np.r_[close[0], close[:-1]]
    return pd.DataFrame(
        {
            "open_time": T0 + np.arange(len(close), dtype="int64") * HOUR,
            "open": open_,
            "high": np.maximum(open_, close) + spread,
            "low": np.minimum(open_, close) - spread,
            "close": close,
            "volume": 1.0,
        }
    )


def random_walk(n: int, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    return bars_from_closes(list(30_000 * np.exp(np.cumsum(rng.normal(0, 0.004, n)))), spread=20.0)


# ---------------------------------------------------------------- kontrak


def test_empty_signals_shape_and_types():
    out = empty_signals(pd.RangeIndex(4))
    assert list(out.columns) == ["side", "stop", "take_profit", "exit_long", "exit_short"]
    assert (out["side"] == 0).all() and out["stop"].isna().all()
    assert out["exit_long"].dtype == bool and not out["exit_long"].any()


def test_validate_signals_fills_optional_columns_and_unifies_types():
    bars = bars_from_closes([100, 101, 102])
    raw = pd.DataFrame({"side": [1.0, 0.0, -1.0], "stop": ["99", None, "103.5"]}, index=bars.index)
    out = validate_signals(raw, bars)
    assert out["side"].tolist() == [1, 0, -1] and out["side"].dtype == "int8"
    assert out["stop"].iloc[2] == 103.5
    assert out["take_profit"].isna().all() and not out["exit_short"].any()


@pytest.mark.parametrize(
    ("frame", "message"),
    [
        ({"side": [1, 0], "stop": [99.0, np.nan]}, "Jumlah baris"),
        ({"side": [2, 0, 0], "stop": [99.0, np.nan, np.nan]}, "-1, 0, atau 1"),
        ({"side": [1, 0, 0], "stop": [np.nan, np.nan, np.nan]}, "wajib punya 'stop'"),
        ({"side": [-1, 0, 0], "stop": [-5.0, np.nan, np.nan]}, "wajib punya 'stop'"),
        ({"side": [0, 0, 0]}, "Kolom wajib 'stop'"),
        ({"stop": [1.0, 1.0, 1.0]}, "Kolom wajib 'side'"),
    ],
)
def test_validate_signals_rejects_contract_violations(frame, message):
    bars = bars_from_closes([100, 101, 102])
    with pytest.raises(SignalError, match=message):
        validate_signals(pd.DataFrame(frame), bars)


def test_validate_signals_rejects_mismatched_index():
    bars = bars_from_closes([100, 101, 102])
    shifted = empty_signals(pd.RangeIndex(1, 4))
    with pytest.raises(SignalError, match="Indeks"):
        validate_signals(shifted, bars)


def test_registry_and_params():
    assert {"donchian_breakout", "random_entry"} <= set(STRATEGY_REGISTRY)
    spec = get_strategy("donchian_breakout")
    assert spec.params() == dict(spec.defaults)
    assert spec.params({"entry_period": 55})["entry_period"] == 55
    assert spec.defaults["entry_period"] == 20  # bawaan tidak ikut berubah
    with pytest.raises(KeyError, match="entry_periode"):
        spec.params({"entry_periode": 55})
    with pytest.raises(KeyError, match="tidak terdaftar"):
        get_strategy("tidak_ada")
    with pytest.raises(ValueError, match="sudah terdaftar"):
        register_strategy(StrategySpec("donchian_breakout", spec.function))
    for item in STRATEGY_REGISTRY.values():
        assert item.description and item.note  # setiap strategi menjelaskan ide dan batasannya


# ---------------------------------------------------------------- indikator


def test_batch_helpers_match_manual_values():
    bars = bars_from_closes([100, 102, 101, 105, 104, 108])
    channel = batch_donchian(bars, 3)
    assert channel["dc_upper"].iloc[2] == max(bars["high"].iloc[0:3])
    assert channel["dc_lower"].iloc[5] == min(bars["low"].iloc[3:6])
    assert channel["dc_upper"].iloc[:2].isna().all()
    atr = batch_atr(bars, 3)
    prev_close = bars["close"].shift(1)
    true_range = np.maximum(
        bars["high"] - bars["low"], np.maximum(abs(bars["high"] - prev_close), abs(bars["low"] - prev_close))
    )
    true_range.iloc[0] = bars["high"].iloc[0] - bars["low"].iloc[0]
    assert atr.iloc[:2].isna().all()
    assert atr.iloc[2] == pytest.approx(true_range.iloc[:3].mean())
    assert atr.iloc[3] == pytest.approx((atr.iloc[2] * 2 + true_range.iloc[3]) / 3)  # perataan Wilder


# ---------------------------------------------------------------- donchian breakout

PARAMS = {"entry_period": 3, "exit_period": 2, "atr_period": 2, "atr_mult": 2.0}


def test_donchian_enters_when_close_breaks_the_previous_channel():
    #        0    1    2    3    4      5      6
    closes = [100, 100, 100, 100, 100.2, 103.0, 103.0]
    bars = bars_from_closes(closes)
    spec = get_strategy("donchian_breakout")
    out = spec.signals(bars, PARAMS)
    # High tertinggi candle 2-4 adalah 100,7. Close candle 4 (100,2) belum menembus; close candle 5 (103) menembus.
    assert out["side"].tolist() == [0, 0, 0, 0, 0, 1, 0]
    atr = batch_atr(bars, 2)
    assert out["stop"].iloc[5] == pytest.approx(103.0 - 2.0 * atr.iloc[5])
    assert out["stop"].drop(index=5).isna().all()


def test_donchian_does_not_count_the_current_bar_in_its_own_channel():
    """Bila channel ikut memuat candle sekarang, close tidak akan pernah bisa di atas high-nya sendiri."""
    bars = random_walk(500, seed=3)
    out = get_strategy("donchian_breakout").signals(bars)
    channel = batch_donchian(bars, 20)
    longs = out["side"] == 1
    assert longs.sum() > 5
    assert (bars.loc[longs, "close"] > channel["dc_upper"].shift(1)[longs]).all()
    assert (out.loc[longs, "stop"] < bars.loc[longs, "close"]).all()
    shorts = out["side"] == -1
    assert shorts.sum() > 5
    assert (out.loc[shorts, "stop"] > bars.loc[shorts, "close"]).all()


def test_donchian_short_exit_and_allow_short():
    closes = [100, 100, 100, 100, 97.0, 97.0, 97.0, 99.5]
    bars = bars_from_closes(closes)
    spec = get_strategy("donchian_breakout")
    out = spec.signals(bars, PARAMS)
    assert out["side"].iloc[4] == -1
    assert out["stop"].iloc[4] > 97.0
    assert bool(out["exit_short"].iloc[7])  # close 99,5 di atas high 2 candle sebelumnya (97,5)
    assert not out["exit_short"].iloc[5]
    long_only = spec.signals(bars, {**PARAMS, "allow_short": False})
    assert (long_only["side"] >= 0).all()


def test_donchian_has_no_signal_before_indicators_are_ready():
    bars = random_walk(300, seed=1)
    out = get_strategy("donchian_breakout").signals(bars, {"entry_period": 50, "atr_period": 30})
    assert (out["side"].iloc[:50] == 0).all()
    assert (out["side"] != 0).any()


# ---------------------------------------------------------------- random entry


def test_random_entry_is_reproducible_and_respects_parameters():
    bars = random_walk(2000, seed=2)
    spec = get_strategy("random_entry")
    first, again = spec.signals(bars), spec.signals(bars)
    assert first.equals(again)
    assert not first.equals(spec.signals(bars, {"seed": 8}))
    rate = (first["side"] != 0).mean()
    assert 0.01 < rate < 0.03  # peluang 2% per candle
    assert {-1, 1} <= set(first["side"].unique())
    assert (spec.signals(bars, {"allow_short": False})["side"] >= 0).all()
    assert (spec.signals(bars, {"probability": 0.0})["side"] == 0).all()


def test_random_entry_does_not_change_when_more_bars_arrive():
    """Ditemukan oleh uji look-ahead M4: dua deret acak terpisah membuat arah bergeser saat data bertambah."""
    bars = random_walk(600, seed=2)
    spec = get_strategy("random_entry")
    full = spec.signals(bars, {"probability": 0.2})
    head = spec.signals(bars.iloc[:300], {"probability": 0.2})
    assert full.iloc[:300].equals(head)
