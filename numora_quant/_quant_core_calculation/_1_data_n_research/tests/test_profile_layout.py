"""Tata letak berjarak chart Research: profil tidak menimpa candle."""
import numpy as np
import pandas as pd

from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.research_chart_figures import Deep_Chart
from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.research_chart_opt import (
    indicator_settings,
    upgrade_settings,
)
from numora_quant._quant_core_visual._1_data_n_research.figures import profile_layout as pl

PANELS = ["tpo", "vp", "delta"]


def test_candle_mode_keeps_clear_of_candle_and_footprint():
    for footprint, edge in ((False, pl.BODY), (True, pl.FOOTPRINT)):
        for merge in (False, True):
            boxes = pl.boxes(PANELS, merge, "candle", footprint)
            for name in ("vp", "delta"):
                x, width, _, _ = boxes[name]
                assert x >= -0.5 and x + width <= -edge
            x, width, _, _ = boxes["tpo"]
            assert x >= edge and x + width <= 0.5


def test_merged_delta_touches_vp_axis():
    boxes = pl.boxes(PANELS, True, "outside")
    assert boxes["delta"][0] + boxes["delta"][1] == boxes["vp"][0]
    assert boxes["vp"][0] + boxes["vp"][1] <= 0 and boxes["tpo"][0] >= 1


def test_mode():
    day = [{"Anchor_Time": pd.Timestamp("2026-01-01 08:00")}]
    assert pl.mode_of(day, 60, 60) == "candle"
    assert pl.mode_of(day, 1440, 60) == "outside"
    assert pl.mode_of(day + [{"Anchor_Time": pd.Timestamp("2026-01-02 08:00")}], 1440, 60) == "inside"


def _minutes():
    t = pd.date_range("2026-01-01 08:00", periods=240, freq="1min", tz="Asia/Makassar")
    close = 90000 + np.cumsum(np.random.default_rng(1).normal(0, 20, len(t)))
    open_ = np.r_[90000, close[:-1]]
    return pd.DataFrame({"datetime": t, "open": open_, "high": np.maximum(open_, close) + 10,
                         "low": np.minimum(open_, close) - 10, "close": close, "volume": 5.0,
                         "taker_buy_base_asset_volume": 3.0, "number_of_trades": 1, "quote_asset_volume": 1.0,
                         "taker_buy_quote_asset_volume": 1.0})


OPTS: dict = {}


def _chart(**extra):
    from numora_quant._quant_core_calculation._1_data_n_research.resampler import numora_resampler

    klines = _minutes()
    resampled, ori = numora_resampler(klines, "60min", "8h", True)
    flags = dict.fromkeys(("Line_Custom", "VP_Color_Custom", "FP_Color_Custom", "Delta_Color_Custom"), False)
    opts = dict(flags, TPO_Ticks=1000, VP_Ticks=1000, FP_Ticks=1000, Delta_Ticks=1000, TPO_Sub_Ticks=1000,
                VP_Sub_Ticks=1000, FP_Sub_Ticks=1000, Delta_Sub_Ticks=1000, Show_Delta=True, Delta_Source="candle",
                CVD_Color_Custom=False, Candle_Custom=False, FP_Text_Size=11, Imb_Scope="segment",
                Gap_Candle=True, Merge_VP_Delta=True, TPO_Form="boxes", VP_Line_Custom=False)
    opts.update(extra)
    OPTS.update(opts)
    fig = Deep_Chart(resampled, ori, TPO_Settings=dict(
        indicator_settings(opts), Show=True, Symbol="BTCUSDT", Block_Size="1.25min", VA_Percentage=70,
        Segment_Minutes=60.0, Block_Minutes=60, Show_TPO=True, Show_VP=True, Show_Footprint=False,
        Footprint_On_Candle=True, Show_Subplot=False))
    return fig, resampled


def test_hour_chart_profiles_sit_beside_candles():
    fig, resampled = _chart()
    start = pd.Timestamp(resampled["datetime"].iloc[0])
    half = pd.Timedelta(minutes=60 * pl.BODY)
    seen = set()
    for trace in fig.data:
        if trace.type != "bar":
            continue
        for base, width in zip(trace.base, trace.x):
            left, right = sorted((pd.Timestamp(base), pd.Timestamp(base) + pd.Timedelta(milliseconds=float(width))))
            centre = start + pd.Timedelta(hours=round((left - start) / pd.Timedelta(hours=1)))
            assert right <= centre - half or left >= centre + half, trace.name
            seen.add(trace.name)
    assert {"TPO Pictogram", "VP", "VP Delta"} <= seen
    assert all(t.opacity == 0 for t in fig.data if t.type == "candlestick" and t.name == "Resample")


def test_gap_off_keeps_old_layout():
    fig, resampled = _chart(Gap_Candle=False, Merge_VP_Delta=False, TPO_Form="bars")
    start = pd.Timestamp(resampled["datetime"].iloc[0])
    tpo = next(t for t in fig.data if t.name == "TPO Pictogram")
    assert min(pd.Timestamp(b) for b in tpo.base) == start
    assert all(t.opacity != 0 for t in fig.data if t.type == "candlestick" and t.name == "Resample")


def test_session_tpo_keeps_its_place():
    """TPO satu session berisi banyak candle (chart hari) tidak ikut dipindah."""
    fig, resampled = _chart(Gap_Candle=True, Merge_VP_Delta=False, TPO_Form="bars")
    from numora_quant._quant_core_calculation._1_data_n_research.resampler import numora_resampler

    fine, ori = numora_resampler(_minutes(), "1min", "8h", True)
    day = Deep_Chart(fine, ori, TPO_Settings=dict(
        indicator_settings(OPTS), Show=True, Symbol="BTCUSDT", Block_Size="30min", VA_Percentage=70,
        Segment_Minutes=1440.0, Show_TPO=True, Show_Subplot=False))
    tpo = next(t for t in day.data if t.name == "TPO Pictogram")
    assert min(pd.Timestamp(b) for b in tpo.base) <= pd.Timestamp(fine["datetime"].iloc[0]) + pd.Timedelta(minutes=10)


def test_old_saved_settings_take_new_hour_layout():
    old = {"Hr_Show_TPO": False, "Hr_VP_Style": "lines", "Day_Show_TPO": False}
    out = upgrade_settings(old)
    assert "Hr_Show_TPO" not in out and "Hr_VP_Style" not in out and out["Day_Show_TPO"] is False
    assert upgrade_settings(dict(old, Hr_TPO_Form="bars"))["Hr_Show_TPO"] is False


def test_view_candles_shows_only_latest():
    fig, resampled = _chart(View_Candles=2)
    lo, hi = (pd.Timestamp(v) for v in fig.layout.xaxis.range)
    times = pd.to_datetime(resampled["datetime"])
    assert times.iloc[-3] < lo < times.iloc[-2] and hi > times.iloc[-1]
    assert fig.layout.dragmode == "pan"
    full, resampled = _chart(View_Candles=0)
    lo = pd.Timestamp(full.layout.xaxis.range[0])
    first = pd.Timestamp(resampled["datetime"].iloc[0])
    assert first - pd.Timedelta(minutes=40) < lo < first


def test_delta_bars_all_point_left():
    for merge in (False, True):
        fig, _ = _chart(Merge_VP_Delta=merge)
        widths = [w for t in fig.data if t.name == "VP Delta" for w in t.x]
        assert widths and max(widths) <= 0
