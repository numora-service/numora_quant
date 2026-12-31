"""Tes kit indikator (`features/kit`): ta, barstate, timeframe, color, inputs, skrip dan gambarnya, dan manual."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from numora_quant._quant_core_calculation._1_data_n_research.features.incremental import batch
from numora_quant._quant_core_calculation._1_data_n_research.features.kit import (
    SCRIPTS,
    ScriptError,
    barstate,
    color,
    examples,
    indicator,
    inputs,
    library,
    manual,
    run,
    ta,
    timeframe,
)
from numora_quant._quant_core_calculation._1_data_n_research.features.kit import script as kit_script
from numora_quant._quant_core_calculation._1_data_n_research.features.kit.render import to_chart

HOUR = 3_600_000
DAY = 24 * HOUR
T0 = 1_704_067_200_000  # Senin 2024-01-01 00:00 UTC = awal hari aplikasi (08.00 WITA)
EXAMPLES = tuple(examples.__all__)
LIBRARY = tuple(library.__all__)


def bars(n: int = 600, seed: int = 3, start: int = T0, step: int = HOUR) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    close = 30_000.0 + np.cumsum(rng.normal(0, 40, n))
    open_ = np.r_[close[0], close[:-1]]
    volume = rng.uniform(1, 9, n)
    return pd.DataFrame(
        {
            "open_time": start + np.arange(n, dtype="int64") * step,
            "open": open_,
            "high": np.maximum(open_, close) + rng.uniform(0, 20, n),
            "low": np.minimum(open_, close) - rng.uniform(0, 20, n),
            "close": close,
            "volume": volume,
            "taker_buy_base": volume * rng.uniform(0.2, 0.8, n),
        }
    )


@pytest.fixture
def scratch():
    """Skrip yang didaftarkan di dalam tes dibuang lagi sesudahnya."""
    before = dict(SCRIPTS)
    yield
    SCRIPTS.clear()
    SCRIPTS.update(before)


def make(function, **options):
    options = {"use": "kegunaan", "read": "cara baca", "limits": "batasan", **options}
    return indicator(options.pop("name", "Uji"), **options)(function)


# ---------------------------------------------------------------------- ta
def test_ta_matches_the_batch_formulas_exactly():
    df = bars()
    close = df["close"]
    pd.testing.assert_series_equal(ta.atr(df, 14), batch.atr(df, period=14)["atr"], check_names=False)
    pd.testing.assert_series_equal(ta.tr(df), batch.atr(df, period=14)["tr"], check_names=False)
    pd.testing.assert_series_equal(ta.rsi(close, 14), batch.rsi(df, period=14)["rsi"], check_names=False)
    mean, std = batch.rolling_mean_std(close, 20, 20)
    pd.testing.assert_series_equal(ta.sma(close, 20), mean, check_names=False)
    pd.testing.assert_series_equal(ta.stdev(close, 20, biased=False), std, check_names=False)  # batch: n - 1
    donchian = batch.donchian(df, period=20)
    assert np.allclose(ta.highest(df["high"], 20)[19:], df["high"].rolling(20).max()[19:])
    assert set(donchian.columns) >= {"dc_upper", "dc_lower"}


def test_ta_values_against_hand_calculation():
    x = pd.Series([1.0, 2.0, 4.0, 3.0, 5.0, 2.0])
    assert ta.sma(x, 3).tolist()[2:] == [7 / 3, 3.0, 4.0, 10 / 3]
    assert ta.sma(x, 3)[:2].isna().all()
    assert ta.wma(x, 3).iloc[2] == pytest.approx((1 * 1 + 2 * 2 + 4 * 3) / 6)
    assert ta.highest(x, 3).tolist()[2:] == [4.0, 4.0, 5.0, 5.0]
    assert ta.lowest(x, 3).tolist()[2:] == [1.0, 2.0, 3.0, 2.0]
    assert ta.change(x).tolist()[1:] == [1.0, 2.0, -1.0, 2.0, -3.0]
    assert ta.roc(x, 1).iloc[2] == pytest.approx(100.0)
    assert ta.cum(x).tolist() == [1.0, 3.0, 7.0, 10.0, 15.0, 17.0]
    ema = ta.ema(x, 3)
    alpha = 2 / 4
    expected = [1.0]
    for value in x.tolist()[1:]:
        expected.append(alpha * value + (1 - alpha) * expected[-1])
    assert np.allclose(ema.dropna().to_numpy(), expected[len(expected) - ema.notna().sum() :])
    assert ta.stdev(x, 3).iloc[2] == pytest.approx(np.std([1, 2, 4]))  # biased, sama dengan Pine
    assert ta.stdev(x, 3, biased=False).iloc[2] == pytest.approx(np.std([1, 2, 4], ddof=1))
    assert ta.nz(pd.Series([np.nan, 2.0])).tolist() == [0.0, 2.0]
    assert ta.na(pd.Series([np.nan, 2.0])).tolist() == [True, False]


def test_ta_crosses_barssince_valuewhen_and_pivots():
    a = pd.Series([1.0, 3.0, 3.0, 1.0, 1.0, 4.0])
    b = pd.Series([2.0, 2.0, 2.0, 2.0, 2.0, 2.0])
    assert ta.crossover(a, b).tolist() == [False, True, False, False, False, True]
    assert ta.crossunder(a, b).tolist() == [False, False, False, True, False, False]
    assert ta.cross(a, b).tolist() == [False, True, False, True, False, True]
    assert ta.crossover(a, 2).tolist() == ta.crossover(a, b).tolist()  # satu angka dibentangkan
    flag = pd.Series([False, True, False, False, True, False])
    since = ta.barssince(flag)
    assert np.isnan(since.iloc[0]) and since.tolist()[1:] == [0.0, 1.0, 2.0, 0.0, 1.0]
    when = ta.valuewhen(flag, a)
    assert np.isnan(when.iloc[0]) and when.tolist()[1:] == [3.0, 3.0, 3.0, 1.0, 1.0]
    assert ta.valuewhen(flag, a, 1).tolist()[4:] == [3.0, 3.0]
    high = pd.Series([1.0, 2.0, 5.0, 2.0, 1.0, 3.0, 1.0])
    pivot = ta.pivothigh(high, 2, 2)
    assert pivot.notna().tolist() == [False, False, False, False, True, False, False]  # di candle KONFIRMASI
    assert pivot.iloc[4] == 5.0
    low = ta.pivotlow(-high, 2, 2)
    assert low.iloc[4] == -5.0


TA_SERIES = {
    "sma": lambda d: ta.sma(d["close"], 10),
    "ema": lambda d: ta.ema(d["close"], 10),
    "rma": lambda d: ta.rma(d["close"], 10),
    "wma": lambda d: ta.wma(d["close"], 10),
    "stdev": lambda d: ta.stdev(d["close"], 10),
    "highest": lambda d: ta.highest(d["high"], 10),
    "lowest": lambda d: ta.lowest(d["low"], 10),
    "linreg": lambda d: ta.linreg(d["close"], 10, 2),
    "change": lambda d: ta.change(d["close"], 3),
    "roc": lambda d: ta.roc(d["close"], 3),
    "tr": lambda d: ta.tr(d),
    "atr": lambda d: ta.atr(d, 10),
    "rsi": lambda d: ta.rsi(d["close"], 10),
    "crossover": lambda d: ta.crossover(d["close"], ta.sma(d["close"], 10)),
    "crossunder": lambda d: ta.crossunder(d["close"], ta.sma(d["close"], 10)),
    "cross": lambda d: ta.cross(d["close"], ta.sma(d["close"], 10)),
    "cum": lambda d: ta.cum(d["volume"]),
    "barssince": lambda d: ta.barssince(d["close"] > d["open"]),
    "valuewhen": lambda d: ta.valuewhen(d["close"] > d["open"], d["close"]),
    "pivothigh": lambda d: ta.pivothigh(d["high"], 3, 3),
    "pivotlow": lambda d: ta.pivotlow(d["low"], 3, 3),
    "nz": lambda d: ta.nz(ta.sma(d["close"], 10)),
    "na": lambda d: ta.na(ta.sma(d["close"], 10)),
}


def test_every_public_ta_function_is_covered_by_the_look_ahead_test():
    functions = {name for name in ta.__all__ if callable(getattr(ta, name)) and name != "TaError"}
    assert functions == set(TA_SERIES)


@pytest.mark.parametrize("name", sorted(TA_SERIES))
def test_ta_never_uses_later_candles(name):
    df = bars(300)
    full = TA_SERIES[name](df)
    assert len(full) == len(df)
    for cut in (37, 150, 299):
        part = TA_SERIES[name](df.iloc[:cut])
        assert np.array_equal(part.to_numpy(dtype=float), full.iloc[:cut].to_numpy(dtype=float), equal_nan=True), cut


def test_ta_refuses_bad_input_with_a_message():
    df = bars(30)
    with pytest.raises(ta.TaError, match="bilangan bulat"):
        ta.sma(df["close"], 0)
    with pytest.raises(ta.TaError, match="bilangan bulat"):
        ta.ema(df["close"], 2.5)
    with pytest.raises(ta.TaError, match="satu deret"):
        ta.sma(df, 5)


# ---------------------------------------------------------------------- barstate
def test_barstate_on_closed_candles():
    df = bars(5)
    assert barstate.isfirst(df).tolist() == [True, False, False, False, False]
    assert barstate.islast(df).tolist() == [False, False, False, False, True]
    assert barstate.isconfirmed(df).all() and barstate.ishistory(df).all() and barstate.isnew(df).all()
    assert not barstate.isrealtime(df).any()
    assert barstate.islastconfirmedhistory(df).tolist() == barstate.islast(df).tolist()
    empty = df.iloc[:0]
    for function in (barstate.isfirst, barstate.islast, barstate.isconfirmed, barstate.islastconfirmedhistory):
        assert len(function(empty)) == 0


def test_barstate_with_a_running_candle():
    df = bars(5)
    now = T0 + 4 * HOUR + 10 * 60_000  # candle kelima baru berjalan 10 menit
    assert barstate.isconfirmed(df, now_ms=now).tolist() == [True, True, True, True, False]
    assert barstate.isrealtime(df, now_ms=now).tolist() == [False, False, False, False, True]
    assert barstate.islastconfirmedhistory(df, now_ms=now).tolist() == [False, False, False, True, False]
    assert barstate.isconfirmed(df, now_ms=T0 + 5 * HOUR, tf=60).all()  # tepat saat tutup = sudah tutup
    assert not barstate.islastconfirmedhistory(df, now_ms=T0).any()
    with pytest.raises(timeframe.TimeframeError, match="now_ms"):
        barstate.isconfirmed(df, now_ms=1.5)


# ---------------------------------------------------------------------- timeframe
def test_timeframe_change_marks_the_first_candle_of_each_period():
    df = bars(24 * 9, start=T0 - 3 * HOUR)  # mulai 3 jam sebelum awal hari
    day = timeframe.change(df, "D")
    assert not day.iloc[0]  # tabel mulai di tengah hari: candle pertama bukan awal hari
    assert np.flatnonzero(day).tolist() == list(range(3, len(df), 24))
    assert np.flatnonzero(timeframe.change(df, 240)).tolist() == list(range(3, len(df), 4))
    assert timeframe.change(df, "4h").tolist() == timeframe.change(df, 240).tolist()
    week = np.flatnonzero(timeframe.change(df, "W"))
    assert week.tolist() == [3, 3 + 7 * 24]  # T0 hari Senin; minggu berikutnya tepat 7 hari kemudian
    aligned = bars(48)  # mulai tepat di awal hari
    assert timeframe.change(aligned, "D").iloc[0] and timeframe.change(aligned, "W").iloc[0]
    assert timeframe.change(aligned, "M").iloc[0]  # 1 Januari
    assert timeframe.change(bars(48, start=T0 + DAY), "M").sum() == 0  # 2 dan 3 Januari: tidak ada bulan baru


def test_timeframe_days_equal_the_app_sessions_and_months_follow_the_calendar():
    df = bars(24 * 40, start=T0 - 5 * HOUR)
    assert timeframe.period_id(df, "D").tolist() == batch.session_ids(df).tolist()
    month = timeframe.change(df, "M")
    stamps = pd.to_datetime(df.loc[month, "open_time"], unit="ms")
    assert [(stamp.day, stamp.hour) for stamp in stamps] == [(1, 0), (1, 0)]  # 1 Jan dan 1 Feb 2024
    shifted = timeframe.change(df, "D", start_utc_hour=17)
    assert {pd.Timestamp(value, unit="ms").hour for value in df.loc[shifted, "open_time"]} == {17}
    with_datetime = df.assign(datetime=pd.to_datetime(df["open_time"], unit="ms")).drop(columns="open_time")
    assert timeframe.change(with_datetime, "D").tolist() == timeframe.change(df, "D").tolist()


def test_timeframe_odd_minutes_are_anchored_to_the_epoch_like_the_candle_merger():
    df = bars(600, step=60_000)
    ids = timeframe.period_id(df, 45)
    assert ids.tolist() == (df["open_time"] // (45 * 60_000)).tolist()
    assert timeframe.change(df, "45").sum() == ids.nunique() - (0 if T0 % (45 * 60_000) == 0 else 1)


def test_timeframe_parsing_and_errors():
    assert [timeframe.in_minutes(tf) for tf in (60, "15", "15m", "4h", "D", "3D", "W")] == [
        60,
        15,
        15,
        240,
        1440,
        4320,
        10080,
    ]
    assert timeframe.of(bars(10)) == 60 and timeframe.of(bars(10, step=15 * 60_000)) == 15
    for bad in ("", "x", 0, -5, True, 1.5, "0", "m", "2W", "3M"):
        with pytest.raises(timeframe.TimeframeError):
            timeframe.change(bars(5), bad)
    with pytest.raises(timeframe.TimeframeError, match="bulan"):
        timeframe.in_minutes("M")
    with pytest.raises(timeframe.TimeframeError, match="0 sampai 23"):
        timeframe.change(bars(5), "D", start_utc_hour=24)
    with pytest.raises(timeframe.TimeframeError, match="dua candle"):
        timeframe.of(bars(1))
    with pytest.raises(timeframe.TimeframeError, match="datetime"):
        timeframe.change(pd.DataFrame({"close": [1.0]}), "D")


def test_timeframe_htf_is_running_for_now_and_final_for_previous():
    df = bars(24 * 6, start=T0 - 4 * HOUR)
    out = timeframe.htf(df, "D")
    day = timeframe.period_id(df, "D")
    for column, how in (("high", "cummax"), ("low", "cummin")):
        assert out[column].tolist() == getattr(df[column].groupby(day), how)().tolist()
    assert out["close"].tolist() == df["close"].tolist()
    days = sorted(day.unique())
    second = df[day == days[1]]
    third = out[day == days[2]]
    assert (third["prev_high"] == second["high"].max()).all() and (third["prev_low"] == second["low"].min()).all()
    assert (third["prev_close"] == second["close"].iloc[-1]).all()
    assert (third["prev_open"] == second["open"].iloc[0]).all()
    assert third["prev_volume"].iloc[0] == pytest.approx(second["volume"].sum())
    assert out.loc[day == days[0], "prev_high"].isna().all()
    for cut in (30, 77, 143):  # tanpa melihat ke depan
        part = timeframe.htf(df.iloc[:cut], "D")
        pd.testing.assert_frame_equal(part, out.iloc[:cut])
    holes = df[day != days[2]]  # hari ketiga hilang: hari keempat tidak boleh memakai hari kedua sebagai "kemarin"
    gap = timeframe.htf(holes, "D")
    assert gap.loc[timeframe.period_id(holes, "D") == days[3], "prev_high"].isna().all()


def test_timeframe_clock_helpers():
    df = bars(30, start=T0 - 2 * HOUR)
    assert timeframe.time(df).tolist() == df["open_time"].tolist()
    assert timeframe.time_close(df).tolist() == (df["open_time"] + HOUR).tolist()
    assert timeframe.time_close(df, "4h").iloc[0] == df["open_time"].iloc[0] + 4 * HOUR
    assert timeframe.hour(df).tolist()[:4] == [6, 7, 8, 9]  # 22.00 UTC = 06.00 WITA
    assert timeframe.hour(df, "UTC").tolist()[:3] == [22, 23, 0]
    assert timeframe.minute(bars(3, step=15 * 60_000)).tolist() == [0, 15, 30]
    assert timeframe.dayofweek(df).tolist()[:3] == [7, 7, 1]  # Minggu, Minggu, lalu Senin 08.00 WITA


# ---------------------------------------------------------------------- color dan inputs
def test_color_helpers():
    assert color.new(color.blue, 0) == "rgba(41,98,255,1)"
    assert color.new("#FF0000", 80) == "rgba(255,0,0,0.2)"
    assert color.new("rgba(1,2,3,0.4)", 50) == "rgba(1,2,3,0.5)"
    assert color.rgb(255, 152, 0) == "rgba(255,152,0,1)" and color.rgb(0, 0, 0, 100) == "rgba(0,0,0,0)"
    picked = color.where(pd.Series([True, False, True]), color.teal, color.red)
    assert picked.tolist() == [color.teal, color.red, color.teal]
    assert color.where([True, False], color.teal).tolist() == [color.teal, None]
    assert color.where(pd.Series([np.nan, 1.0]), color.teal).tolist() == [None, color.teal]
    for name in color.NAMES:
        assert color.check(getattr(color, name)) == getattr(color, name)
    for bad in ("biru", "#12", "rgb(300,0,0)", 5, None):
        with pytest.raises(color.ColorError):
            color.new(bad, 10)
    for transp in (-1, 101, "50", True):
        with pytest.raises(color.ColorError, match="transp"):
            color.new(color.blue, transp)


def test_inputs_check_their_bounds():
    period = inputs.int("period", 20, "Periode", minval=2, maxval=100, tooltip="jumlah candle")
    assert (period.key, period.default, period.title, period.kind) == ("period", 20, "Periode", inputs.INT)
    assert period.parse("50") == 50 and period.parse(7.0) == 7
    for bad in ("1", "101", "2.5", "abc", True, None, float("nan")):
        with pytest.raises(inputs.InputError, match="Periode"):
            period.parse(bad)
    mult = inputs.float("mult", 2.0, "Pengali", minval=0.1, maxval=10)
    assert mult.parse("2,5") == 2.5 and isinstance(mult.default, float)
    switch = inputs.bool("show", True, "Tampil")
    assert switch.parse("0") is False and switch.parse(True) is True
    assert inputs.int("n", 5).title == "n"
    for make_bad in (
        lambda: inputs.int("period", 1, minval=2),
        lambda: inputs.int("period", 2.5),
        lambda: inputs.int("dua kata", 5),
        lambda: inputs.float("x", 5, minval=6),
        lambda: inputs.bool("x", 1),
    ):
        with pytest.raises(inputs.InputError):
            make_bad()


# ---------------------------------------------------------------------- skrip
def test_indicator_registers_and_refuses_incomplete_declarations(scratch):
    def uji_daftar(s):
        s.plot(s.close, "Close")

    make(uji_daftar, name="Uji daftar", inputs=(inputs.int("period", 20),), warmup=lambda p: p["period"] * 2)
    spec = SCRIPTS["uji_daftar"]
    assert (spec.name, spec.overlay, spec.group, spec.repaints) == ("Uji daftar", True, "Skrip", False)
    assert spec.clean({"period": "30", "lain": 1}) == {"period": 30} and spec.warmup_bars({"period": 30}) == 60
    make(uji_daftar, name="Uji daftar")  # fungsi yang sama boleh mendaftar lagi (modul dimuat ulang)
    with pytest.raises(ScriptError, match="sudah terdaftar"):
        make(lambda s: None, key="uji_daftar")
    for missing in ("use", "read", "limits"):
        with pytest.raises(ScriptError, match=missing):
            make(uji_daftar, key="lain", **{missing: " "})
    with pytest.raises(ScriptError, match="ganda"):
        make(uji_daftar, key="lain", inputs=(inputs.int("a", 1), inputs.int("a", 2)))
    with pytest.raises(ScriptError, match="inputs"):
        make(uji_daftar, key="lain", inputs=(5,))
    with pytest.raises(ScriptError, match="tidak terdaftar"):
        run("tidak_ada", bars(10))


def test_script_exposes_the_candles_and_per_candle_outputs(scratch):
    seen = {}

    def uji_data(s):
        seen.update(n=s.n, last=s.last, tf=s.timeframe_minutes, period=s.inputs["period"])
        assert s.bar_index.tolist() == list(range(s.n)) and s.time.iloc[0] == T0
        assert s.barstate.islast.iloc[-1] and s.barstate.isfirst.iloc[0] and s.barstate.isconfirmed.all()
        assert not s.barstate.isrealtime.any() and s.barstate.ishistory.all() and s.barstate.isnew.all()
        assert s.barstate.islastconfirmedhistory.iloc[-1]
        first = s.plot(ta.sma(s.close, s.inputs["period"]), "SMA", color.orange, linewidth=3, linestyle="dashed")
        second = s.plot(s.close, "Close", color.where(s.close >= s.open, color.teal, color.red), style="stepline")
        s.plot(5.0, "Datar", style="columns", histbase=1.0)
        s.fill(first, second, color.new(color.blue, 90))
        top, bottom = s.hline(70, "atas", color.red), s.hline(30, linestyle="dotted", linewidth=2)
        s.fill(top, bottom)
        s.bgcolor(color.where(s.close > s.open, color.new(color.teal, 90)))
        s.plotshape(s.close > s.open, "naik", style="circle", location="absolute", price=s.high, text="n")

    make(uji_data, inputs=(inputs.int("period", 5),))
    df = bars(50)
    result = run("uji_data", df.set_index(df["open_time"] + 7), {"period": 4})  # indeks apa pun diterima
    assert seen == {"n": 50, "last": 49, "tf": 60, "period": 4}
    assert [plot["title"] for plot in result.plots] == ["SMA", "Close", "Datar"]
    assert result.plots[0]["linewidth"] == 3 and result.plots[0]["linestyle"] == "dashed"
    assert np.allclose(result.plots[0]["values"][3:], df["close"].rolling(4).mean()[3:])
    assert result.plots[1]["color"][:2] == [
        color.teal if df["close"][i] >= df["open"][i] else color.red for i in (0, 1)
    ]
    assert (result.plots[2]["values"] == 5.0).all() and result.plots[2]["histbase"] == 1.0
    assert result.frame().columns.tolist() == ["SMA", "Close", "Datar"] and len(result.frame()) == 50
    assert [fill["kind"] for fill in result.fills] == ["plot", "hline"]
    assert [line["price"] for line in result.hlines] == [70.0, 30.0]
    up = (df["close"] > df["open"]).to_numpy()
    assert [item is not None for item in result.bgcolors[0]["colors"]] == up.tolist()
    points = result.shapes[0]["points"]
    assert [point["time"] for point in points] == df.loc[up, "open_time"].tolist()
    assert points[0]["price"] == df.loc[up, "high"].iloc[0]


def test_drawing_objects_use_bar_numbers_or_times(scratch):
    def uji_gambar(s):
        s.box(30, 5.0, 10, 9.0, text="k", extend="right")  # kiri-kanan dan atas-bawah boleh terbalik
        s.line(s.last - 5, 1.0, s.last + 3, 2.0, color=color.orange, width=2, style="dashed", extend="both")
        s.line(-2, 1.0, 0, 1.0)
        s.label(s.last, 3.0, "akhir\nbaris dua", style="label_left", size="large")
        s.label(int(s.time.iloc[4]), 0.0, "atas", yloc="abovebar", xloc="bar_time")
        s.polyline([(0, 1.0), (5, 2.0), (9, 1.5)], fill_color=color.new(color.blue, 80), closed=True, curved=True)

    make(uji_gambar)
    df = bars(40)
    result = run("uji_gambar", df)
    box = result.boxes[0]
    assert (box["left"], box["right"], box["top"], box["bottom"]) == (T0 + 10 * HOUR, T0 + 30 * HOUR, 9.0, 5.0)
    assert box["extend"] == "right" and box["text"] == "k"
    assert (result.lines[0]["x1"], result.lines[0]["x2"]) == (T0 + 34 * HOUR, T0 + 42 * HOUR)  # melewati candle akhir
    assert result.lines[1]["x1"] == T0 - 2 * HOUR  # sebelum candle pertama
    assert result.labels[0]["x"] == T0 + 39 * HOUR and result.labels[0]["style"] == "label_left"
    assert result.labels[1]["x"] == T0 + 4 * HOUR and result.labels[1]["y"] is None
    assert [point[0] for point in result.polylines[0]["points"]] == [T0, T0 + 5 * HOUR, T0 + 9 * HOUR]
    assert result.polylines[0]["closed"] and result.polylines[0]["curved"]
    holes = df.drop(index=[5, 6]).reset_index(drop=True)  # nomor candle mengikuti candle yang ADA
    assert run("uji_gambar", holes, timeframe_minutes=60).boxes[0]["left"] == T0 + 12 * HOUR


BAD_CALLS = {
    "style": lambda s: s.plot(s.close, style="garis"),
    "linestyle": lambda s: s.plot(s.close, linestyle="putus"),
    "linewidth": lambda s: s.plot(s.close, linewidth=0),
    "sepanjang": lambda s: s.plot(s.close.iloc[:5]),
    "satu deret": lambda s: s.plot(s.bars),
    "Sudah ada plot": lambda s: (s.plot(s.close, "A"), s.plot(s.open, "A")),
    "color": lambda s: s.plot(s.close, color="biru"),
    "dua plot": lambda s: s.fill(s.plot(s.close), s.hline(1.0)),
    "satu warna": lambda s: s.fill(s.hline(1), s.hline(2), color.where(s.close > 0, color.red)),
    "panel yang sama": lambda s: s.fill(s.plot(s.close, "a"), s.plot(s.open, "b", force_overlay=True)),
    "location": lambda s: s.plotshape(s.close > 0, location="tengah"),
    "price=": lambda s: s.plotshape(s.close > 0, location="absolute", force_overlay=True),
    "butuh candle": lambda s: s.plotshape(s.close > 0, location="abovebar"),
    "extend": lambda s: s.box(0, 1.0, 5, 2.0, extend="kanan"),
    "xloc": lambda s: s.line(0, 1.0, 5, 2.0, xloc="waktu"),
    "bilangan bulat": lambda s: s.line(0.5, 1.0, 5, 2.0),
    "y1": lambda s: s.line(0, float("nan"), 5, 2.0),
    "teks": lambda s: s.label(0, 1.0, 5),
    "yloc": lambda s: s.label(0, 1.0, "a", yloc="abovebar"),
    "minimal dua titik": lambda s: s.polyline([(0, 1.0)]),
    "pasangan": lambda s: s.polyline([(0, 1.0, 2.0), (1, 2.0)]),
    "text_size": lambda s: s.box(0, 1.0, 5, 2.0, text_size="besar"),
}


@pytest.mark.parametrize("message", sorted(BAD_CALLS))
def test_wrong_calls_are_refused_with_a_message_that_names_the_problem(scratch, message):
    make(BAD_CALLS[message], key="uji_salah", overlay=False)
    with pytest.raises(ScriptError, match=message):
        run("uji_salah", bars(20))


def test_messages_list_the_valid_choices(scratch):
    make(lambda s: s.plot(s.close, style="garis"), key="uji_pilihan")
    with pytest.raises(ScriptError) as caught:
        run("uji_pilihan", bars(20))
    for choice in kit_script.PLOT_STYLES:
        assert choice in str(caught.value)


def test_object_limit_keeps_the_newest_and_says_so(scratch):
    def uji_batas(s):
        for index in range(kit_script.MAX_OBJECTS + 25):
            s.label(index, 1.0, str(index))
            s.line(index, 1.0, index + 1, 2.0)

    make(uji_batas)
    result = run("uji_batas", bars(kit_script.MAX_OBJECTS + 30))
    assert len(result.labels) == len(result.lines) == kit_script.MAX_OBJECTS
    assert result.labels[0]["text"] == "25" and result.labels[-1]["text"] == str(kit_script.MAX_OBJECTS + 24)
    assert len(result.notes) == 2 and all(str(kit_script.MAX_OBJECTS) in note for note in result.notes)


def test_own_pane_scripts_need_a_plot_and_inputs_are_checked(scratch):
    make(lambda s: s.hline(1.0), key="uji_panel", overlay=False)
    with pytest.raises(ScriptError, match="s.plot"):
        run("uji_panel", bars(20))
    make(lambda s: s.plot(s.close), key="uji_isian", inputs=(inputs.int("period", 5, "Periode", maxval=9),))
    with pytest.raises(ScriptError, match="Periode"):
        run("uji_isian", bars(20), {"period": 10})
    with pytest.raises(ScriptError, match="kolom"):
        run("uji_isian", bars(20).drop(columns="volume"))
    assert len(run("uji_isian", bars(1)).plots[0]["values"]) == 1  # satu candle tetap jalan


# ---------------------------------------------------------------------- skrip contoh
def test_examples_are_registered_with_explanations():
    assert len(EXAMPLES) == 5
    for key in EXAMPLES:
        spec = SCRIPTS[key]
        assert spec.name.startswith("Contoh:") and spec.use and spec.read and spec.limits, key
        assert not spec.repaints, key
        assert spec.clean() == spec.defaults()
    assert {SCRIPTS[key].overlay for key in EXAMPLES} == {True, False}


def _per_candle(result):
    """Keluaran per candle sebuah skrip sebagai daftar deret, untuk dibandingkan antar-panjang tabel."""
    out = []
    for plot in result.plots:
        out.append(np.asarray(plot["values"], dtype=float))
        if not isinstance(plot["color"], str):
            out.append(np.asarray(plot["color"], dtype=object))
    for layer in result.bgcolors:
        out.append(np.asarray(layer["colors"], dtype=object))
    for fill in result.fills:
        if not isinstance(fill["color"], str):
            out.append(np.asarray(fill["color"], dtype=object))
    for shape in result.shapes:
        flags = np.zeros(len(result.times), dtype=bool)
        flags[np.isin(result.times, [point["time"] for point in shape["points"]])] = True
        out.append(flags)
    return out


def _same(left, right):
    if left.dtype == object:
        return list(left) == list(right)
    return np.array_equal(left, right, equal_nan=True)


@pytest.mark.parametrize("key", [*EXAMPLES, *LIBRARY])
def test_example_scripts_never_use_later_candles(key):
    """Keluaran per candle di candle t tidak berubah saat candle sesudah t ditambahkan."""
    df = bars(24 * 20, start=T0 - 5 * HOUR)
    full = _per_candle(run(key, df))
    assert full or key == "contoh_zigzag", key  # zigzag hanya berisi objek gambar
    for cut in (61, 200, 333):
        part = _per_candle(run(key, df.iloc[:cut]))
        assert len(part) == len(full)
        for index, (short, long) in enumerate(zip(part, full, strict=True)):
            assert _same(short, long[:cut]), (key, index, cut)


def test_the_look_ahead_test_catches_a_script_that_peeks(scratch):
    make(lambda s: s.plot(s.close.shift(-1), "besok"), key="uji_intip")
    df = bars(100)
    full, part = _per_candle(run("uji_intip", df)), _per_candle(run("uji_intip", df.iloc[:50]))
    assert not _same(part[0], full[0][:50])


def test_example_drawings():
    df = bars(24 * 10, start=T0 - 5 * HOUR)
    day = run("contoh_kotak_hari", df)
    framed = 10  # hari pertama terpotong (tidak dibingkai); 9 hari utuh + hari terakhir yang masih berjalan
    assert len(day.boxes) == len(day.lines) == framed and len(day.labels) == framed + 1
    first = day.boxes[0]
    inside = df[(df["open_time"] >= T0) & (df["open_time"] < T0 + DAY)]
    assert (first["left"], first["right"]) == (T0, T0 + 23 * HOUR)
    assert (first["top"], first["bottom"]) == (inside["high"].max(), inside["low"].min())
    assert day.labels[-1]["text"] == "terakhir" and day.labels[-1]["x"] == df["open_time"].iloc[-1] + 2 * HOUR
    assert len(run("contoh_kotak_hari", df, {"labels": False, "weekend": False}).bgcolors) == 0
    channel = run("contoh_kanal", df, {"period": 10, "average": 5})
    assert [plot["title"] for plot in channel.plots] == ["Atas", "Bawah", "Rata-rata"]
    assert len(channel.fills) == 1 and [shape["style"] for shape in channel.shapes] == ["triangleup", "triangledown"]
    zigzag = run("contoh_zigzag", df, {"bars": 3})
    kinds = [label["text"] for label in zigzag.labels]
    assert len(zigzag.polylines) == 1 and set(kinds) == {"H", "L"}
    assert all(a != b for a, b in zip(kinds, kinds[1:], strict=False))  # puncak dan lembah bergantian
    macd = run("contoh_macd", df)
    assert [plot["style"] for plot in macd.plots] == ["columns", "line", "line"] and not macd.plots[0]["overlay"]
    rsi = run("contoh_rsi", df)
    assert np.allclose(rsi.plots[0]["values"], batch.rsi(df, period=14)["rsi"], equal_nan=True)
    assert [line["price"] for line in rsi.hlines] == [70.0, 30.0, 50.0] and rsi.fills[0]["kind"] == "hline"


# ---------------------------------------------------------------------- skrip siap pakai
def test_linreg_equals_an_ordinary_least_squares_line():
    close = bars(120)["close"]
    line, earlier = ta.linreg(close, 20), ta.linreg(close, 20, 3)
    assert line.iloc[:19].isna().all() and line.iloc[19:].notna().all()
    for end in (19, 60, 119):
        slope, intercept = np.polyfit(np.arange(20), close.iloc[end - 19 : end + 1].to_numpy(), 1)
        assert line.iloc[end] == pytest.approx(intercept + slope * 19, rel=1e-12)
        assert earlier.iloc[end] == pytest.approx(intercept + slope * 16, rel=1e-12)
    assert ta.linreg(pd.Series(np.arange(50.0) * 3 + 7), 10).iloc[-1] == pytest.approx(49 * 3 + 7)  # garis lurus
    for bad in (lambda: ta.linreg(close, 1), lambda: ta.linreg(close, 20, -1), lambda: ta.linreg(close, 20, True)):
        with pytest.raises(ta.TaError):
            bad()


def _squeeze_reference(df, bb_length=20, bb_mult=1.5, kc_length=20, kc_mult=1.5, true_range=True):
    """Squeeze Momentum LazyBear ditulis ulang dengan pandas biasa, baris demi baris dari skrip Pine-nya."""
    close, high, low = df["close"], df["high"], df["low"]
    basis = close.rolling(bb_length).mean()
    dev = bb_mult * close.rolling(bb_length).std(ddof=0)
    upper_bb, lower_bb = basis + dev, basis - dev
    ma = close.rolling(kc_length).mean()
    before = close.shift(1)
    tr = pd.concat([high - low, (high - before).abs(), (low - before).abs()], axis=1).max(axis=1)
    rangema = (tr if true_range else high - low).rolling(kc_length).mean()
    upper_kc, lower_kc = ma + rangema * kc_mult, ma - rangema * kc_mult
    on = (lower_bb > lower_kc) & (upper_bb < upper_kc)
    off = (lower_bb < lower_kc) & (upper_bb > upper_kc)
    middle = ((high.rolling(kc_length).max() + low.rolling(kc_length).min()) / 2 + ma) / 2
    steps = np.arange(kc_length)

    def last_fit(window):
        slope, intercept = np.polyfit(steps, window, 1)
        return intercept + slope * (kc_length - 1)

    return (close - middle).rolling(kc_length).apply(last_fit, raw=True), on, off


def test_library_scripts_are_registered_with_explanations():
    assert LIBRARY == ("squeeze_momentum",)
    for key in LIBRARY:
        spec = SCRIPTS[key]
        assert spec.use and spec.read and spec.limits and not spec.repaints, key
        assert not spec.name.startswith("Contoh:") and spec.clean() == spec.defaults()
    squeeze = SCRIPTS["squeeze_momentum"]
    assert squeeze.group == "Momentum" and not squeeze.overlay
    assert squeeze.defaults() == {
        "bb_length": 20,
        "bb_mult": 1.5,
        "kc_length": 20,
        "kc_mult": 1.5,
        "true_range": True,
    }
    assert squeeze.warmup_bars(squeeze.defaults()) == 41


@pytest.mark.parametrize(
    "params",
    [{}, {"bb_mult": 2.0}, {"bb_length": 14, "kc_length": 30, "kc_mult": 1.2}, {"true_range": False}],
)
def test_squeeze_momentum_matches_the_lazybear_formula(params):
    df = bars(500, seed=11)
    quiet = (np.arange(len(df)) % 160) < 80  # separuh waktu candle dibuat sempit supaya squeeze benar-benar terjadi
    centre = df["close"].rolling(5, min_periods=1).mean()
    for column in ("open", "high", "low", "close"):
        df[column] = np.where(quiet, centre + (df[column] - centre) * 0.15, df[column])
    momentum, on, off = _squeeze_reference(df, **params)
    result = run("squeeze_momentum", df, params)
    bars_plot, dots = result.plots
    assert (bars_plot["title"], bars_plot["style"], bars_plot["overlay"]) == ("Momentum", "columns", False)
    assert (dots["title"], dots["style"]) == ("Squeeze", "circles")
    values = np.asarray(bars_plot["values"], dtype=float)
    assert np.allclose(values, momentum.to_numpy(), rtol=1e-9, atol=1e-6, equal_nan=True)

    ready = int(np.flatnonzero(~np.isnan(values))[0])
    zero = np.asarray(dots["values"], dtype=float)
    assert np.isnan(zero[:ready]).all() and (zero[ready:] == 0.0).all()
    state = np.where(on, library.SQUEEZE_ON, np.where(off, library.SQUEEZE_OFF, library.SQUEEZE_NONE))
    assert list(dots["color"][ready:]) == list(state[ready:])
    assert on.iloc[ready:].any() and off.iloc[ready:].any()  # dua keadaan sama-sama teruji

    before = np.r_[0.0, np.nan_to_num(values[:-1])]
    rising, falling = values > before, values < before
    expected = np.where(
        values > 0,
        np.where(rising, color.lime, color.green),
        np.where(falling, color.red, color.maroon),
    )
    assert list(bars_plot["color"][ready:]) == list(expected[ready:])
    assert {color.lime, color.green, color.red, color.maroon} <= set(bars_plot["color"][ready:])


# ---------------------------------------------------------------------- kiriman chart
def test_to_chart_sends_seconds_and_only_the_window(scratch):
    def uji_kirim(s):
        a = s.plot(ta.sma(s.close, 5), "SMA", color.orange)
        b = s.plot(s.close, "Close", color.where(s.close >= s.open, color.teal, None))
        s.fill(a, b, color.new(color.blue, 90))
        s.bgcolor(color.where(s.bar_index % 2 == 0, color.new(color.gray, 90)))
        s.plotshape(s.bar_index % 10 == 0, style="diamond", location="top")
        s.box(0, 2.0, 5, 1.0)  # seluruhnya di kiri layar: dibuang
        s.box(0, 2.0, 5, 1.0, extend="right")  # diteruskan ke kanan: tetap dikirim
        s.box(25, 2.0, 35, 1.0)
        s.line(0, 1.0, 5, 1.0)
        s.line(0, 1.0, 5, 1.0, extend="right")
        s.label(3, 1.0, "kiri")
        s.label(s.last + 2, 1.0, "kanan")
        s.polyline([(0, 1.0), (4, 2.0)])
        s.polyline([(0, 1.0), (30, 2.0)])
        s.hline(1.5, "garis")

    make(uji_kirim)
    df = bars(40)
    keep = np.arange(40) >= 20
    out = to_chart(run("uji_kirim", df), keep)
    json.dumps(out)  # bisa dikirim ke browser
    assert [len(plot["data"]) for plot in out["plots"]] == [20, 20]
    assert out["plots"][0]["data"][0]["time"] == (T0 + 20 * HOUR) // 1000
    closes = out["plots"][1]["data"]
    assert all(("value" in point) == (df["close"][20 + i] >= df["open"][20 + i]) for i, point in enumerate(closes))
    assert out["plots"][1]["color"] == color.teal  # warna keterangan = warna pertama yang ada
    price = out["price"]
    assert len(price["bgcolors"]) == 10 and len(price["shapes"][0]["points"]) == 2
    assert [box["extend"] for box in price["boxes"]] == ["right", "none"]
    assert [line["extend"] for line in price["lines"]] == ["right"]
    assert [label["text"] for label in price["labels"]] == ["kanan"]
    assert len(price["polylines"]) == 1 and price["polylines"][0]["points"][1] == [(T0 + 30 * HOUR) // 1000, 2.0]
    assert price["hlines"] == [{"price": 1.5, "title": "garis", "color": color.gray, "style": "dashed", "width": 1}]
    fill = price["fills"][0]["points"]
    assert len(fill) == 20 and all(point is not None for point in fill)  # plot tak berwarna tetap punya nilai
    assert price["fills"][0]["points"][0]["time"] == (T0 + 20 * HOUR) // 1000
    assert out["counts"]["boxes"] == 2 and out["counts"]["plots"] == 2
    assert not any(out["own"].values())
    empty = to_chart(run("uji_kirim", df), np.zeros(40, dtype=bool))
    assert empty["plots"] == [] and empty["counts"] == {}


def test_to_chart_splits_own_pane_from_forced_overlay(scratch):
    def uji_panel(s):
        s.plot(ta.rsi(s.close, 5), "RSI")
        s.plot(s.close, "Close", force_overlay=True)
        s.hline(50)
        s.hline(float(s.close.iloc[-1]), force_overlay=True)
        s.label(s.last, 50.0, "rsi")
        s.label(s.last, 1.0, "harga", yloc="abovebar", force_overlay=True)

    make(uji_panel, overlay=False)
    out = to_chart(run("uji_panel", bars(30)), np.ones(30, dtype=bool))
    assert [plot["overlay"] for plot in out["plots"]] == [False, True]
    assert len(out["own"]["hlines"]) == len(out["price"]["hlines"]) == 1
    assert [label["text"] for label in out["own"]["labels"]] == ["rsi"]
    assert [label["text"] for label in out["price"]["labels"]] == ["harga"]


# ---------------------------------------------------------------------- manual
def test_manual_file_is_in_sync_with_the_docstrings():
    assert manual.MANUAL_PATH.read_text(encoding="utf-8") == manual.render(), (
        "docs/INDICATOR_MANUAL.md ketinggalan. Jalankan: python -m "
        "numora_quant._quant_core_calculation._1_data_n_research.features.kit.manual"
    )
    assert manual.main(["--check"]) == 0


def test_every_public_function_has_a_complete_manual_entry():
    groups = manual.entries()
    names = {entry.name for items in groups.values() for entry in items}
    for module, prefix in ((ta, "ta"), (barstate, "barstate"), (timeframe, "timeframe")):
        for name in module.__all__:
            if callable(getattr(module, name)) and not isinstance(getattr(module, name), type):
                assert f"{prefix}.{name}" in names, name
    for name in ("plot", "hline", "fill", "bgcolor", "plotshape", "box", "line", "label", "polyline"):
        assert f"s.{name}" in names
    drawing = {name for name in vars(kit_script.Script) if not name.startswith("_")}
    assert drawing == set(manual.DRAW)  # metode gambar baru wajib masuk manual
    for items in groups.values():
        for entry in items:
            assert entry.summary, entry.name
            for part in manual.REQUIRED:
                assert entry.parts.get(part, "").strip(), (entry.name, part)
            documented = {line.split("`")[1] for line in manual._arguments(entry.parts["Args"])}
            import inspect

            actual = {name for name in inspect.signature(entry.function).parameters if name != "self"}
            assert documented == actual, (entry.name, documented ^ actual)


def test_every_manual_example_runs(scratch, capsys):
    """Tiap blok `Contoh:` dijalankan apa adanya, jadi contoh di manual tidak bisa basi."""
    df = bars(300)
    holder = {}
    make(lambda s: holder.update(s=s), key="uji_manual")
    kit_script.Script(SCRIPTS["uji_manual"], df, {})  # memastikan konstruktor jalan
    count = 0
    for items in manual.entries().values():
        for entry in items:
            s = kit_script.Script(SCRIPTS["uji_manual"], df, {"period": 20})
            names = {
                "df": df,
                "s": s,
                "np": np,
                "pd": pd,
                "ta": ta,
                "barstate": barstate,
                "timeframe": timeframe,
                "color": color,
                "inputs": inputs,
                "indicator": indicator,
                "run": run,
            }
            try:
                exec(compile(entry.example, f"<contoh {entry.name}>", "exec"), names)  # noqa: S102
            except Exception as exc:  # pragma: no cover - hanya saat contoh rusak
                raise AssertionError(f"Contoh {entry.name} gagal: {type(exc).__name__}: {exc}") from exc
            count += 1
    assert count >= 55


def test_manual_names_what_is_missing_and_maps_pine_names():
    text = manual.render()
    for phrase in (
        "## Mulai cepat",
        "## Aturan tanpa melihat ke depan",
        "## Yang belum ada",
        "## Tabel Pine ke Numora",
    ):
        assert phrase in text
    assert "| `timeframe.change(timeframe)` | `timeframe.change` |" in text
    assert "| `barstate.islast` | `barstate.islast` |" in text
    for style in kit_script.PLOT_STYLES + kit_script.SHAPES + kit_script.LABEL_STYLES:
        assert f'`"{style}"`' in text


def test_a_file_dropped_in_features_custom_registers_its_script(tmp_path, monkeypatch):
    """Berkas baru di `features/custom/` dimuat otomatis, dan skripnya muncul di katalog chart Simulasi."""
    import sys

    from numora_quant._quant_core_calculation._1_data_n_research.features import custom, registry
    from numora_quant._quant_core_calculation._2_strategy import chart_indicators as ci

    (tmp_path / "uji_skrip_ku.py").write_text(
        "from numora_quant._quant_core_calculation._1_data_n_research.features import kit\n"
        "from numora_quant._quant_core_calculation._1_data_n_research.features.kit import indicator, inputs\n"
        "\n"
        "@indicator('SMA ku', use='a', read='b', limits='c', inputs=(inputs.int('period', 5, 'Periode', minval=2),))\n"
        "def sma_ku(s):\n"
        "    s.plot(kit.ta.sma(s.close, s.inputs['period']), 'SMA', kit.color.orange)\n"
    )
    (tmp_path / "uji_rusak.py").write_text("raise RuntimeError('berkas rusak tidak boleh mematikan aplikasi')\n")
    monkeypatch.setattr(custom, "__path__", [*custom.__path__, str(tmp_path)])
    before = dict(SCRIPTS)
    try:
        registry.load_plugin_features(force=True)
        assert "sma_ku" in SCRIPTS and ci.get("skrip_sma_ku").group == "Skrip"
        out = run("sma_ku", bars(40), {"period": 3})
        assert out.frame()["SMA"].iloc[-1] == pytest.approx(bars(40)["close"].tail(3).mean())
    finally:
        SCRIPTS.clear()
        SCRIPTS.update(before)
        ci.CATALOG.pop("skrip_sma_ku", None)
        for name in [name for name in sys.modules if name.endswith((".custom.uji_skrip_ku", ".custom.uji_rusak"))]:
            del sys.modules[name]
