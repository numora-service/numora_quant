"""M2: indikator inkremental harus sama dengan mode batch, tidak melihat masa depan, dan bisa dipulihkan."""

from __future__ import annotations

import json
import math
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from numora_quant._quant_core_calculation._1_data_n_research.features._examples.bollinger import (
    bollinger as bollinger_legacy,
)
from numora_quant._quant_core_calculation._1_data_n_research.features._examples.vwap import vwap as vwap_batch
from numora_quant._quant_core_calculation._1_data_n_research.features.incremental import (
    INCREMENTAL_REGISTRY,
    Bar,
    BarGapError,
    BarOrderError,
    FeaturePipeline,
    bars_from_frame,
    check_causality,
    check_parity,
    check_resume,
    default_indicators,
    epoch_ms,
    get_incremental,
    incremental_catalog,
    make_indicator,
    open_times_ms,
    register_incremental,
)
from numora_quant._quant_core_calculation._1_data_n_research.features.incremental import batch as new_batch
from numora_quant._quant_core_calculation._1_data_n_research.features.incremental.base import Window, mean_std
from numora_quant._quant_core_calculation._1_data_n_research.features.incremental.parity import (
    batch_frame,
    compare_column,
    incremental_frame,
    to_numeric,
)
from numora_quant._quant_core_calculation._1_data_n_research.features.incremental.parity_cli import (
    main as parity_main,
)
from numora_quant._quant_core_calculation._1_data_n_research.features.incremental.parity_cli import run_parity
from numora_quant._quant_core_calculation._1_data_n_research.features.registry import FEATURE_REGISTRY
from numora_quant._quant_core_calculation._1_data_n_research.features.registry import (
    _apply_aggression_zscore as aggression_legacy,
)

MINUTE_MS = 60_000
START = pd.Timestamp("2025-03-01 05:00", tz="UTC")  # sengaja mulai di tengah session


def make_candles(rows: int = 4000, seed: int = 7, start: pd.Timestamp = START) -> pd.DataFrame:
    """Candle 1 menit buatan dalam format file store, dengan potongan harga datar dan volume nol."""
    rng = np.random.default_rng(seed)
    close = 60_000 * np.exp(np.cumsum(rng.normal(0, 0.0006, rows)))
    close[500:560] = close[499]  # harga datar: simpangan baku jendela menjadi nol
    open_ = np.concatenate([[close[0]], close[:-1]])
    high = np.maximum(open_, close) * (1 + rng.uniform(0, 0.0004, rows))
    low = np.minimum(open_, close) * (1 - rng.uniform(0, 0.0004, rows))
    high[500:560] = low[500:560] = open_[500:560] = close[499]
    volume = rng.gamma(2.0, 20.0, rows)
    volume[500:560] = 0.0  # tidak ada transaksi
    volume[1500:1503] = 0.0
    taker = volume * rng.uniform(0.2, 0.8, rows)
    stamps = pd.date_range(start, periods=rows, freq="1min").as_unit("ms").tz_convert("Asia/Makassar")
    return pd.DataFrame(
        {
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
            "taker_buy_base_asset_volume": taker,
            "datetime": stamps,
        }
    )


@pytest.fixture(scope="module")
def candles() -> pd.DataFrame:
    return make_candles()


# Parameter bawaan dan satu atau dua alternatif untuk tiap indikator terdaftar.
CASES: list[tuple[str, dict]] = [
    ("ema", {}),
    ("ema", {"periods": [5, 200]}),
    ("bollinger", {}),
    ("bollinger", {"period": 50, "num_dev": 1.5}),
    ("bollinger", {"period": 4}),
    ("vwap", {}),
    ("vwap", {"anchor": "session", "num_dev": 2.0}),
    ("vwap", {"anchor": "none"}),
    ("aggression_zscore", {}),
    ("aggression_zscore", {"lookback": 30, "spike_threshold": 2.0}),
    ("aggression_zscore", {"lookback": 60, "spike_threshold": 1.0}),
    ("atr", {}),
    ("atr", {"period": 5}),
    ("rsi", {}),
    ("rsi", {"period": 7}),
    ("realized_vol", {}),
    ("realized_vol", {"window": 15}),
    ("donchian", {}),
    ("donchian", {"period": 55}),
    ("session_stats", {}),
    ("session_stats", {"start_utc_hour": 13}),
]
CASE_IDS = [f"{name}-{json.dumps(params, sort_keys=True)}" for name, params in CASES]


# ------------------------------------------------------------------ paritas
def test_every_registered_indicator_has_a_parity_case():
    assert {name for name, _ in CASES} == set(INCREMENTAL_REGISTRY)


@pytest.mark.parametrize(("name", "params"), CASES, ids=CASE_IDS)
def test_incremental_matches_batch(candles, name, params):
    report = check_parity(name, candles, params)
    assert report.ok, report.summary()
    assert report.rows == len(candles)
    assert {c.column for c in report.columns} == set(make_indicator(name, **params).columns)


@pytest.mark.parametrize(("name", "params"), CASES, ids=CASE_IDS)
def test_batch_does_not_look_ahead(candles, name, params):
    for cut in (333, 1777):
        report = check_causality(name, candles, cut, params)
        assert report.ok, report.summary()


@pytest.mark.parametrize(("name", "params"), CASES, ids=CASE_IDS)
def test_state_survives_json_roundtrip(candles, name, params):
    for resume_at in (1, 530, 1501, 2600):
        report = check_resume(name, candles, resume_at, params)
        assert report.ok, report.summary()


def test_parity_holds_on_other_seeds_and_starts():
    for seed, start in ((1, "2025-06-10 00:00"), (2, "2025-06-10 23:59"), (3, "2025-12-31 07:30")):
        data = make_candles(1800, seed, pd.Timestamp(start, tz="UTC"))
        for name in INCREMENTAL_REGISTRY:
            report = check_parity(name, data)
            assert report.ok, report.summary()


def test_parity_checker_catches_differences():
    base = pd.Series([1.0, 2.0, np.nan, 4.0])
    assert compare_column("x", base, base.copy()).ok
    shifted = compare_column("x", base, pd.Series([1.0, 2.0, np.nan, 4.001]))
    assert not shifted.ok and shifted.mismatches == 1 and shifted.first_mismatch == 3
    assert shifted.max_abs_diff == pytest.approx(0.001)
    hole = compare_column("x", base, pd.Series([1.0, np.nan, np.nan, 4.0]))
    assert not hole.ok and hole.nan_mismatch == 1 and hole.first_mismatch == 1
    assert not compare_column("x", base, base.iloc[:3]).ok
    flags = compare_column("f", pd.Series([True, False]), pd.Series([True, True]))
    assert flags.mismatches == 1
    mixed = compare_column("m", pd.Series([1.0, pd.NA, None], dtype=object), pd.Series([1.0, np.nan, np.nan]))
    assert mixed.ok


def test_parity_report_flags_a_broken_indicator(candles):
    @register_incremental("_broken", batch=new_batch.donchian, description="uji", purpose="uji")
    class Broken(get_incremental("donchian").factory):  # type: ignore[misc]
        def update(self, bar):
            out = super().update(bar)
            out["dc_upper"] = out["dc_upper"] + 1.0
            return out

    try:
        report = check_parity("_broken", candles.iloc[:200])
        assert not report.ok
        assert "TIDAK sama" in report.summary() and "dc_upper" in report.summary()
    finally:
        del INCREMENTAL_REGISTRY["_broken"]


# ------------------------------------- hitungan eksak dan fungsi batch lama
def test_tolerance_is_the_same_strict_default_for_every_indicator():
    assert {(spec.rtol, spec.atol) for spec in INCREMENTAL_REGISTRY.values()} == {(1e-9, 1e-9)}


def test_rolling_mean_std_matches_per_window_numpy():
    rng = np.random.default_rng(3)
    values = pd.Series(np.r_[rng.normal(60_000, 30, 300), np.full(40, 60_123.45), rng.normal(60_000, 30, 50)])
    values.iloc[[7, 120]] = np.nan
    for chunk in (64, 65_536):  # hasil tidak boleh bergantung pada potongan memori
        mean, std = new_batch.rolling_mean_std(values, 20, 5, chunk=chunk)
        for at in (3, 4, 8, 19, 20, 125, 250, 389):
            window = values.iloc[max(0, at - 19) : at + 1].dropna().to_numpy()
            if len(window) < 5:
                assert math.isnan(mean[at]) and math.isnan(std[at])
            else:
                assert mean[at] == pytest.approx(window.mean(), rel=1e-14)
                assert std[at] == pytest.approx(window.std(ddof=1), rel=1e-10)
        assert (std.iloc[319:340] == 0.0).all() and (mean.iloc[319:340] == 60_123.45).all()  # jendela datar
        assert std.iloc[318] > 0 and std.iloc[340] > 0
    one = new_batch.rolling_mean_std(pd.Series([1.0, 1.0, 2.0]), 5, 1)
    assert one[0].tolist() == [1.0, 1.0, pytest.approx(4 / 3)]
    assert math.isnan(one[1][0]) and one[1][1] == 0.0  # satu nilai: belum ada sebaran
    empty = new_batch.rolling_mean_std(pd.Series([], dtype="float64"), 5, 1)
    assert len(empty[0]) == 0 and len(empty[1]) == 0


def test_rolling_mean_std_does_not_depend_on_history_length():
    """Yang membedakan dari `rolling().std()` pandas: hasil suatu baris hanya ditentukan isi jendelanya."""
    rng = np.random.default_rng(11)
    values = pd.Series(np.r_[rng.normal(70_000, 500, 50_000), np.full(30, 69_566.1), rng.normal(70_000, 5, 20)])
    full = new_batch.rolling_mean_std(values, 20, 5)[1]
    tail = new_batch.rolling_mean_std(values.iloc[-200:], 20, 5)[1]
    np.testing.assert_array_equal(full.iloc[-150:].to_numpy(), tail.iloc[-150:].to_numpy())
    assert (full.iloc[50_019:50_030] == 0.0).all()


def test_exact_batch_agrees_with_legacy_functions(candles):
    """Rumusnya sama dengan fungsi lama; bedanya hanya galat pembulatan `rolling().std()` pandas."""
    legacy = bollinger_legacy(candles)
    exact = new_batch.bollinger(candles)
    for column in ("bb_mid", "bb_upper", "bb_lower"):
        np.testing.assert_allclose(to_numeric(legacy[column]), exact[column], rtol=1e-7, equal_nan=True)
    np.testing.assert_allclose(to_numeric(legacy["bb_width"]), exact["bb_width"], atol=1e-7, equal_nan=True)
    flat = (candles["close"].rolling(20).max() == candles["close"].rolling(20).min()).to_numpy()
    assert 30 < flat.sum() < 60
    assert (exact.loc[flat, "bb_upper"] == exact.loc[flat, "bb_mid"]).all() and (exact.loc[flat, "bb_width"] == 0).all()

    for lookback in (30, 100):
        legacy = aggression_legacy(candles, lookback=lookback)
        exact = new_batch.aggression_zscore(candles, lookback=lookback)
        delta = legacy["delta"]
        flat = (delta.rolling(lookback).max() == delta.rolling(lookback).min()).to_numpy()
        np.testing.assert_allclose(
            to_numeric(legacy["delta_zscore"])[~flat],
            exact["delta_zscore"][~flat],
            rtol=1e-6,
            atol=1e-9,
            equal_nan=True,
        )
        for column in ("is_buy_spike", "is_sell_spike"):
            assert exact[column].dtype == bool
            np.testing.assert_array_equal(exact[column][~flat], legacy[column][~flat].astype(bool))
        assert exact.loc[flat, "delta_zscore"].isna().all()  # delta sama semua: z-score tidak terdefinisi
        assert not exact.loc[flat, ["is_buy_spike", "is_sell_spike"]].any().any()
        assert flat.sum() == (31 if lookback == 30 else 0)


# ---------------------------------------------------------- contoh hitungan
def frame(rows: list[tuple[float, float, float, float]], start: str = "2025-01-01 00:00") -> pd.DataFrame:
    stamps = pd.date_range(pd.Timestamp(start, tz="UTC"), periods=len(rows), freq="1min").as_unit("ms")
    out = pd.DataFrame(rows, columns=["open", "high", "low", "close"])
    out["volume"] = 1.0
    out["datetime"] = stamps
    return out


def test_atr_by_hand():
    data = frame([(10, 12, 9, 11), (11, 15, 10, 14), (14, 14.5, 8, 9), (9, 10, 9, 9.5)])
    out = incremental_frame("atr", data, {"period": 3})
    assert out["tr"].tolist() == [3.0, 5.0, 6.5, 1.0]  # max(H-L, |H-Cprev|, |L-Cprev|)
    assert math.isnan(out["atr"][0]) and math.isnan(out["atr"][1])
    seed = (3.0 + 5.0 + 6.5) / 3  # rata-rata 3 TR pertama
    assert out["atr"][2] == pytest.approx(seed)
    assert out["atr"][3] == pytest.approx((seed * 2 + 1.0) / 3)  # penghalusan Wilder


def test_rsi_extremes():
    def closes(values: list[float]) -> pd.DataFrame:
        return frame([(v, v, v, v) for v in values])

    up = incremental_frame("rsi", closes([1, 2, 3, 4, 5, 6]), {"period": 3})["rsi"]
    down = incremental_frame("rsi", closes([6, 5, 4, 3, 2, 1]), {"period": 3})["rsi"]
    flat = incremental_frame("rsi", closes([5, 5, 5, 5, 5, 5]), {"period": 3})["rsi"]
    assert up.iloc[:3].isna().all() and up.iloc[3:].eq(100.0).all()
    assert down.iloc[3:].eq(0.0).all()
    assert flat.iloc[3:].eq(50.0).all()
    mixed = incremental_frame("rsi", closes([10, 11, 10, 12]), {"period": 3})["rsi"]
    assert mixed.iloc[3] == pytest.approx(100 - 100 / (1 + (3 / 3) / (1 / 3)))  # naik 1+2, turun 1


def test_donchian_includes_current_candle():
    data = frame([(1, 5, 1, 2), (2, 7, 2, 3), (3, 6, 0, 4), (4, 4, 3, 3)])
    out = incremental_frame("donchian", data, {"period": 3})
    assert out["dc_upper"].isna().tolist() == [True, True, False, False]
    assert out["dc_upper"].iloc[2:].tolist() == [7.0, 7.0]
    assert out["dc_lower"].iloc[2:].tolist() == [0.0, 0.0]
    assert out["dc_mid"].iloc[2] == 3.5


def test_realized_vol_matches_numpy(candles):
    out = incremental_frame("realized_vol", candles.iloc[:200], {"window": 20})
    prices = candles["close"].to_numpy()[:200]
    returns = np.log(prices[1:] / prices[:-1])
    assert math.isnan(out["log_return"][0])
    np.testing.assert_allclose(out["log_return"].to_numpy()[1:], returns, rtol=1e-12)
    assert out["realized_vol"].iloc[:20].isna().all()
    assert out["realized_vol"].iloc[20] == pytest.approx(np.std(returns[:20], ddof=1), rel=1e-12)
    assert out["realized_vol"].iloc[150] == pytest.approx(np.std(returns[130:150], ddof=1), rel=1e-12)


def test_session_median_is_half_range_plus_low():
    # Session pemilik: 08.00 WITA = 00.00 UTC. Dua candle terakhir session 1, lalu tiga candle session 2.
    data = frame(
        [(100, 110, 90, 105), (105, 130, 100, 120), (120, 125, 118, 119), (119, 140, 119, 135), (135, 136, 80, 90)],
        start="2025-01-01 23:58",
    )
    out = incremental_frame("session_stats", data)
    assert out["session_open"].tolist() == [100, 100, 120, 120, 120]
    assert out["session_high"].tolist() == [110, 130, 125, 140, 140]
    assert out["session_low"].tolist() == [90, 90, 118, 118, 80]
    assert out["session_median"].iloc[1] == (130 - 90) / 2 + 90
    assert out["session_median"].iloc[4] == (140 - 80) / 2 + 80
    assert out["prev_session_high"].isna().tolist() == [True, True, False, False, False]
    assert out["prev_session_high"].iloc[2:].tolist() == [130.0] * 3
    assert out["prev_session_low"].iloc[2:].tolist() == [90.0] * 3
    assert out["prev_session_close"].iloc[2:].tolist() == [120.0] * 3  # close candle terakhir session
    assert out["prev_session_median"].iloc[2:].tolist() == [110.0] * 3


def test_session_starts_at_0800_wita(candles):
    out = batch_frame("session_stats", candles)
    local = candles["datetime"].dt.tz_convert("Asia/Makassar")
    first_of_session = out["session_open"].ne(out["session_open"].shift()) & (out.index > 0)
    assert first_of_session.sum() == 2  # 2 Maret dan 3 Maret 00.00 UTC
    assert (local[first_of_session].dt.strftime("%H:%M") == "08:00").all()


def test_previous_session_empty_when_a_session_is_missing():
    day1 = frame([(1, 2, 1, 2)] * 3, start="2025-01-01 10:00")
    day3 = frame([(5, 6, 5, 6)] * 3, start="2025-01-03 10:00")
    data = pd.concat([day1, day3], ignore_index=True)
    for out in (batch_frame("session_stats", data), incremental_frame("session_stats", data)):
        assert out["prev_session_high"].isna().all()  # 2 Jan tidak ada, jadi bukan "session sebelumnya"


def test_ema_first_value_is_first_close():
    data = frame([(1, 1, 1, 10), (1, 1, 1, 20)])
    out = incremental_frame("ema", data, {"periods": [3]})
    assert out["ema_3"].tolist() == [10.0, 15.0]


def test_zero_volume_and_flat_price_give_empty_values(candles):
    vwap = incremental_frame("vwap", frame([(1, 1, 1, 1)] * 3).assign(volume=0.0))
    assert vwap.isna().all().all()
    boll = incremental_frame("bollinger", candles)
    assert boll["bb_upper"].iloc[540] == boll["bb_lower"].iloc[540] == candles["close"].iloc[499]
    zscore = incremental_frame("aggression_zscore", candles.assign(volume=0.0, taker_buy_base_asset_volume=0.0))
    assert zscore["delta_zscore"].isna().all() and not zscore["is_buy_spike"].any()


def test_aggression_without_taker_column_is_empty(candles):
    data = candles.drop(columns=["taker_buy_base_asset_volume"]).iloc[:300]
    out = incremental_frame("aggression_zscore", data)
    assert out["delta_zscore"].isna().all()
    assert not out["is_buy_spike"].any() and not out["is_sell_spike"].any()
    assert check_parity("aggression_zscore", data).ok


# ------------------------------------------------------ pemanasan (warm-up)
@pytest.mark.parametrize(
    ("name", "column", "limit"), [("ema", "ema_50", 1e-4), ("atr", "atr", 1e-4), ("rsi", "rsi", 1e-2)]
)
def test_late_start_converges_after_warmup(candles, name, column, limit):
    """Indikator rekursif yang mulai di tengah data mendekati nilai jalan penuh setelah `warmup` candle."""
    indicator = make_indicator(name)
    start = 1000
    full = incremental_frame(name, candles)[column]
    late = incremental_frame(name, candles.iloc[start:])[column]
    at = start + indicator.warmup
    assert abs(late.loc[at] - full.loc[at]) / abs(full.loc[at]) < limit
    assert abs(late.loc[start + 20] - full.loc[start + 20]) > abs(late.loc[at] - full.loc[at])


def test_windowed_indicators_are_exact_after_warmup(candles):
    for name in ("bollinger", "donchian", "realized_vol", "aggression_zscore"):
        indicator = make_indicator(name)
        full = incremental_frame(name, candles)
        late = incremental_frame(name, candles.iloc[700:])
        at = 700 + indicator.warmup
        pd.testing.assert_frame_equal(full.loc[at:], late.loc[at:], rtol=1e-12)


def test_warmup_values():
    assert make_indicator("ema").warmup == 250
    assert make_indicator("atr", period=20).warmup == 200
    assert make_indicator("donchian", period=55).warmup == 55
    assert make_indicator("vwap").warmup == 0
    assert FeaturePipeline(default_indicators()).warmup == max(i.warmup for i in default_indicators())


# ----------------------------------------------------------------- pipeline
def bar_at(minute: int, price: float = 100.0) -> Bar:
    return Bar(int(START.timestamp() * 1000) + minute * MINUTE_MS, price, price + 1, price - 1, price, 10.0, 4.0)


def test_pipeline_run_matches_batch(candles):
    pipeline = FeaturePipeline(default_indicators(), timeframe="1m")
    out = pipeline.run(candles)
    assert list(out.columns) == list(pipeline.columns)
    assert out.index.equals(candles.index)
    assert pipeline.bars_seen == len(candles) and pipeline.is_warm and pipeline.gaps == 0
    for name in INCREMENTAL_REGISTRY:
        expected = batch_frame(name, candles)
        for column in expected.columns:
            assert compare_column(column, expected[column], out[column]).ok, column


def test_pipeline_from_names_and_params():
    pipeline = FeaturePipeline.from_names(["ema", "atr"], {"atr": {"period": 5}}, timeframe="1m")
    assert pipeline.columns == ("ema_9", "ema_21", "ema_50", "tr", "atr")
    assert pipeline.indicators[1].params == {"period": 5}
    assert not pipeline.is_warm


def test_pipeline_rejects_duplicate_and_backward_bars():
    pipeline = FeaturePipeline(default_indicators(), timeframe="1m")
    pipeline.update(bar_at(0))
    pipeline.update(bar_at(1))
    before = json.dumps(pipeline.state_dict())
    with pytest.raises(BarOrderError):
        pipeline.update(bar_at(1))
    with pytest.raises(BarOrderError):
        pipeline.update(bar_at(0))
    assert json.dumps(pipeline.state_dict()) == before


def test_pipeline_stops_on_gap_without_changing_state():
    pipeline = FeaturePipeline(default_indicators(), timeframe="1m")
    pipeline.update(bar_at(0))
    before = json.dumps(pipeline.state_dict())
    with pytest.raises(BarGapError) as caught:
        pipeline.update(bar_at(4))
    assert caught.value.missing == 3
    assert "3 candle terlewat" in str(caught.value)
    assert json.dumps(pipeline.state_dict()) == before
    pipeline.update(bar_at(1))  # setelah candle yang hilang diisi, jalan lagi
    assert pipeline.bars_seen == 2


def test_pipeline_allow_mode_counts_gaps():
    pipeline = FeaturePipeline(default_indicators(), timeframe="1m", on_gap="allow")
    for minute in (0, 1, 5, 6, 10):
        pipeline.update(bar_at(minute))
    assert (pipeline.bars_seen, pipeline.gaps, pipeline.missing_bars) == (5, 2, 6)


def test_pipeline_without_timeframe_skips_gap_check():
    pipeline = FeaturePipeline([make_indicator("ema")])
    pipeline.update(bar_at(0))
    pipeline.update(bar_at(30))
    assert pipeline.gaps == 0 and pipeline.bars_seen == 2


def test_pipeline_validates_arguments():
    with pytest.raises(ValueError, match="on_gap"):
        FeaturePipeline([], on_gap="skip")
    with pytest.raises(ValueError, match="Timeframe"):
        FeaturePipeline([], timeframe="7m")
    with pytest.raises(ValueError, match="Kolom 'tr' ditulis oleh 'atr' dan 'atr'"):
        FeaturePipeline([make_indicator("atr"), make_indicator("atr", period=5)])
    assert FeaturePipeline([]).warmup == 0


def test_pipeline_ignores_open_kline_and_takes_closed_one():
    def event(minute: int, closed: bool, close: float) -> SimpleNamespace:
        bar = bar_at(minute, close)
        return SimpleNamespace(
            open_time=bar.open_time, open=bar.open, high=bar.high, low=bar.low, close=bar.close,
            volume=bar.volume, taker_buy_base=bar.taker_buy_base, is_closed=closed,
        )  # fmt: skip

    pipeline = FeaturePipeline([make_indicator("ema", periods=[3])], timeframe="1m")
    assert pipeline.update_from_kline(event(0, False, 90.0)) is None
    assert pipeline.update_from_kline(event(0, False, 95.0)) is None
    assert pipeline.bars_seen == 0
    assert pipeline.update_from_kline(event(0, True, 100.0)) == {"ema_3": 100.0}
    assert pipeline.update_from_kline(event(1, True, 110.0)) == {"ema_3": 105.0}


def test_pipeline_accepts_real_kline_event():
    from numora_quant._quant_core_calculation._1_data_n_research.io.binance_ws import parse_kline

    def message(minute: int, closed: bool, close: str) -> dict:
        opened = int(START.timestamp() * 1000) + minute * MINUTE_MS
        kline = {"t": opened, "T": opened + MINUTE_MS - 1, "s": "BTCUSDT", "i": "1m", "o": "100", "c": close}
        kline |= {"h": "120", "l": "90", "v": "10", "n": 5, "x": closed, "q": "1000", "V": "4", "Q": "400"}
        return {"e": "kline", "E": opened + 1, "s": "BTCUSDT", "k": kline}

    pipeline = FeaturePipeline([make_indicator("atr", period=2), make_indicator("aggression_zscore")], timeframe="1m")
    assert pipeline.update_from_kline(parse_kline(message(0, False, "101"))) is None
    first = pipeline.update_from_kline(parse_kline(message(0, True, "105")))
    assert first is not None and first["tr"] == 30.0
    assert pipeline.last_open_time == int(START.timestamp() * 1000)


def test_peek_does_not_change_state():
    pipeline = FeaturePipeline(default_indicators(), timeframe="1m")
    for minute in range(40):
        pipeline.update(bar_at(minute, 100.0 + minute))
    before = json.dumps(pipeline.state_dict())
    preview = pipeline.peek(bar_at(40, 500.0))
    assert json.dumps(pipeline.state_dict()) == before
    assert pipeline.update(bar_at(40, 500.0)) == pytest.approx(preview, nan_ok=True)
    with pytest.raises(BarOrderError):
        pipeline.peek(bar_at(40))


def test_pipeline_state_roundtrip(candles):
    straight = FeaturePipeline(default_indicators(), timeframe="1m").run(candles)
    first = FeaturePipeline(default_indicators(), timeframe="1m")
    head = first.run(candles.iloc[:1234])
    saved = json.dumps(first.state_dict())
    second = FeaturePipeline(default_indicators(), timeframe="1m")
    second.load_state_dict(json.loads(saved))
    tail = second.run(candles.iloc[1234:])
    pd.testing.assert_frame_equal(pd.concat([head, tail]), straight, check_exact=True)
    assert second.bars_seen == len(candles)
    with pytest.raises(BarOrderError):
        second.update(bars := next(iter(bars_from_frame(candles.iloc[-1:]))))  # noqa: F841


def test_pipeline_state_rejects_mismatch():
    saved = FeaturePipeline([make_indicator("atr")], timeframe="1m").state_dict()
    with pytest.raises(ValueError, match="Timeframe"):
        FeaturePipeline([make_indicator("atr")], timeframe="5m").load_state_dict(saved)
    with pytest.raises(ValueError, match="Jumlah indikator"):
        FeaturePipeline([make_indicator("atr"), make_indicator("rsi")], timeframe="1m").load_state_dict(saved)
    with pytest.raises(ValueError, match="Parameter 'atr'"):
        FeaturePipeline([make_indicator("atr", period=5)], timeframe="1m").load_state_dict(saved)
    with pytest.raises(ValueError, match="milik 'atr'"):
        FeaturePipeline([make_indicator("rsi")], timeframe="1m").load_state_dict(saved)
    with pytest.raises(ValueError, match="Versi"):
        FeaturePipeline([make_indicator("atr")], timeframe="1m").load_state_dict({**saved, "version": 99})


def test_failed_restore_leaves_pipeline_untouched():
    pipeline = FeaturePipeline([make_indicator("atr"), make_indicator("rsi")], timeframe="1m")
    for minute in range(20):
        pipeline.update(bar_at(minute, 100.0 + minute % 3))
    before = json.dumps(pipeline.state_dict())
    bad = json.loads(before)
    bad["indicators"][1]["params"]["period"] = 99  # indikator pertama cocok, yang kedua tidak
    bad["indicators"][0]["state"]["prev_close"] = -1.0
    with pytest.raises(ValueError):
        pipeline.load_state_dict(bad)
    assert json.dumps(pipeline.state_dict()) == before


# --------------------------------------------------- candle, waktu, jendela
def test_epoch_ms_ignores_unit_and_timezone():
    expected = [1_735_689_600_000, 1_735_689_660_000]  # 2025-01-01 00:00 dan 00:01 UTC
    utc = pd.Series(pd.to_datetime(expected, unit="ms", utc=True))
    for unit in ("s", "ms", "us", "ns"):
        assert epoch_ms(utc.dt.as_unit(unit)).tolist() == expected
        assert epoch_ms(utc.dt.as_unit(unit).dt.tz_convert("Asia/Makassar")).tolist() == expected
        assert epoch_ms(utc.dt.tz_localize(None).dt.as_unit(unit)).tolist() == expected  # tanpa zona = UTC


def test_open_times_from_either_column():
    data = frame([(1, 1, 1, 1)] * 2)
    assert open_times_ms(data).tolist() == [1_735_689_600_000, 1_735_689_660_000]
    raw = data.drop(columns=["datetime"]).assign(open_time=[5, 6])
    assert open_times_ms(raw).tolist() == [5, 6]
    with pytest.raises(KeyError):
        open_times_ms(data.drop(columns=["datetime"]))


def test_bars_from_frame(candles):
    bars = list(bars_from_frame(candles.iloc[:3]))
    assert [b.open_time for b in bars] == [int(START.timestamp() * 1000) + i * MINUTE_MS for i in range(3)]
    assert bars[1].close == candles["close"].iloc[1]
    assert bars[1].taker_buy_base == candles["taker_buy_base_asset_volume"].iloc[1]
    assert list(bars_from_frame(candles.iloc[:0])) == []
    no_taker = next(iter(bars_from_frame(candles.drop(columns=["taker_buy_base_asset_volume"]).iloc[:1])))
    assert math.isnan(no_taker.taker_buy_base)
    with pytest.raises(AttributeError):
        bars[0].close = 1.0  # type: ignore[misc]


def test_window_and_mean_std():
    window = Window(3)
    for value in (1.0, math.nan, 2.0, 4.0):
        window.push(value)
    assert window.valid().tolist() == [2.0, 4.0]  # NaN dilewati, nilai tertua terbuang
    restored = Window(3)
    restored.load(json.loads(json.dumps(window.dump())))
    assert restored.valid().tolist() == [2.0, 4.0] and len(restored.dump()) == 3
    mean, std = mean_std(np.array([2.0, 4.0]), 2)
    assert (mean, std) == (3.0, pytest.approx(math.sqrt(2.0)))
    assert all(math.isnan(v) for v in mean_std(np.array([2.0]), 2))
    assert mean_std(np.array([0.1, 0.1, 0.1]), 2)[1] == 0.0  # nilai sama: tepat nol, bukan sisa pembulatan


# ----------------------------------------------------------------- registry
def test_catalog_describes_every_indicator():
    catalog = incremental_catalog()
    assert [row["name"] for row in catalog] == sorted(INCREMENTAL_REGISTRY)
    assert len(catalog) == 9
    for row in catalog:
        assert len(row["description"]) > 20 and len(row["purpose"]) > 20, row["name"]
        assert row["columns"] and row["warmup"] >= 0
        json.dumps(row)


def test_registry_errors():
    with pytest.raises(KeyError, match="tidak dikenal"):
        make_indicator("tidak_ada")
    with pytest.raises(ValueError, match="sudah terdaftar"):
        register_incremental("ema", batch=new_batch.atr, description="x", purpose="y")(get_incremental("atr").factory)
    assert get_incremental("atr").factory.name == "atr"


@pytest.mark.parametrize(
    ("name", "params"),
    [
        ("ema", {"periods": []}),
        ("ema", {"periods": [0]}),
        ("vwap", {"anchor": "week"}),
        ("session_stats", {"start_utc_hour": 24}),
        ("atr", {"period": 0}),
        ("rsi", {"period": 0}),
        ("donchian", {"period": 0}),
        ("realized_vol", {"window": 1}),
        ("bollinger", {"period": 1}),
    ],
)
def test_invalid_parameters_are_rejected(name, params):
    with pytest.raises(ValueError):
        make_indicator(name, **params)


def test_new_indicators_stay_out_of_ui_catalog():
    """Indikator baru M2 belum dimunculkan di daftar centang UI; katalog lama tidak berubah."""
    for name in ("atr", "rsi", "realized_vol", "donchian", "session_stats"):
        assert name not in FEATURE_REGISTRY


# ------------------------------------------------- perbaikan VWAP "session"
def test_vwap_session_anchor_resets_every_8_hours_for_any_time_unit(candles):
    """Dulu pembaginya mengandaikan nanodetik; pada data store (milidetik) VWAP tidak pernah reset."""
    results = []
    for unit in ("ms", "us", "ns"):
        data = candles.assign(datetime=candles["datetime"].dt.as_unit(unit))
        results.append(vwap_batch(data, anchor="session")["vwap"].to_numpy())
    np.testing.assert_array_equal(results[0], results[1])
    np.testing.assert_array_equal(results[0], results[2])

    out = vwap_batch(candles, anchor="session")
    utc = candles["datetime"].dt.tz_convert("UTC")
    starts = candles.index[(utc.dt.hour % 8 == 0) & (utc.dt.minute == 0)]
    assert len(starts) >= 8
    typical = (candles["high"] + candles["low"] + candles["close"]) / 3
    np.testing.assert_allclose(out.loc[starts, "vwap"], typical.loc[starts], rtol=1e-12)  # candle pertama bucket
    cumulative = vwap_batch(candles, anchor="none")["vwap"]
    assert not np.allclose(out["vwap"].iloc[-1], cumulative.iloc[-1])


# ------------------------------------------------------ perintah uji paritas
def _store(tmp_path, data: pd.DataFrame) -> None:
    from numora_quant._quant_core_calculation._1_data_n_research.io.kline_store import write_klines

    full = data.assign(
        close_time=epoch_ms(data["datetime"]) + MINUTE_MS - 1,
        quote_asset_volume=data["volume"] * data["close"],
        number_of_trades=1,
        taker_buy_quote_asset_volume=data["taker_buy_base_asset_volume"] * data["close"],
        ignore=0,
    )
    write_klines(tmp_path, full, "BTCUSDT", "1m")


def _cli(tmp_path, *argv: str) -> tuple[int, str]:
    lines: list[str] = []
    code = parity_main(["--data-dir", str(tmp_path), *argv], out=lines.append)
    return code, "\n".join(lines)


def test_parity_command_passes_on_stored_candles(tmp_path, candles):
    _store(tmp_path, candles)
    code, text = _cli(tmp_path, "--start", "2025-03-01", "--end", "2025-03-03")
    assert code == 0, text
    assert "4,000 candle" in text and "0 lubang" in text
    assert "LULUS: 9 indikator" in text and "BEDA" not in text
    assert text.count("sama") >= 29  # satu baris per kolom


def test_parity_command_selects_range_and_indicators(tmp_path, candles):
    _store(tmp_path, candles)
    code, text = _cli(tmp_path, "--start", "2025-03-02", "--end", "2025-03-02", "--indicators", "atr", "rsi")
    assert code == 0, text
    assert "1,440 candle" in text and "2025-03-02 00:00 s.d. 2025-03-02 23:59 UTC" in text
    assert "LULUS: 2 indikator" in text and "bollinger" not in text


def test_parity_command_counts_gaps(tmp_path, candles):
    _store(tmp_path, candles.drop(index=range(1000, 1010)).reset_index(drop=True))
    code, text = _cli(tmp_path, "--start", "2025-03-01", "--end", "2025-03-03")
    assert code == 0, text
    assert "1 lubang (10 candle hilang)" in text


def test_parity_command_reports_bad_input(tmp_path, candles):
    assert _cli(tmp_path, "--start", "2025-03-01", "--end", "2025-03-03")[0] == 1  # store kosong
    _store(tmp_path, candles)
    code, text = _cli(tmp_path, "--start", "2025-03-01", "--end", "2025-03-03", "--indicators", "macd")
    assert code == 1 and "tidak dikenal" in text
    code, text = _cli(tmp_path, "--start", "2025-03-01", "--end", "2025-03-03", "--tf", "7m")
    assert code == 1 and "timeframe" in text


def test_parity_command_fails_when_an_indicator_differs(tmp_path, candles, monkeypatch):
    _store(tmp_path, candles)
    spec = get_incremental("donchian")
    shifted = lambda df, **params: new_batch.donchian(df, **params).assign(dc_upper=lambda d: d["dc_upper"].shift(-1))  # noqa: E731
    monkeypatch.setitem(INCREMENTAL_REGISTRY, "donchian", type(spec)("donchian", spec.factory, shifted, "x", "y"))
    code, text = _cli(tmp_path, "--start", "2025-03-01", "--end", "2025-03-03", "--indicators", "donchian", "atr")
    assert code == 2
    assert "TIDAK LULUS: donchian" in text and "BEDA" in text


def test_run_parity_stats(candles):
    reports, stats = run_parity(candles.iloc[:500], ["ema", "vwap"], "1m")
    assert [r.name for r in reports] == ["ema", "vwap"] and all(r.ok for r in reports)
    assert stats["rows"] == 500 and stats["gaps"] == 0 and stats["bars_per_second"] > 0
