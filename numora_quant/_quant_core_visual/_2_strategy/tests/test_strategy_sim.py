"""Periksa state dan susunan sub-tab Simulasi tanpa server, jaringan, atau data pasar asli."""

import asyncio
import json
from datetime import date
from types import SimpleNamespace

import pandas as pd
import pytest
import reflex as rx

from numora_quant._quant_core_calculation._1_data_n_research.io.kline_store import rows_to_frame, write_klines
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import archive
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import sim_presets as presets
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import sim_view as sim
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import strategy_view as stv
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.tests._helpers import (
    HOUR,
    MINUTE,
    T0,
    random_bars,
    raw_klines,
)
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.tests.test_sim_view import DAYS, PLAN, record, save
from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.research_calendar_cmp import (
    CalendarViewState,
)
from numora_quant._quant_core_visual._2_strategy import _sim_states as states
from numora_quant._quant_core_visual._2_strategy._sim_states import Sim_State
from numora_quant._quant_core_visual._2_strategy._sim_tab import sim_tab
from numora_quant._quant_core_visual._2_strategy._states import SUB_TABS


@pytest.fixture(scope="module")
def disk(tmp_path_factory):
    """Candle 1 menit buatan dan dua arsip: Donchian (punya garis) dan masuk acak (tanpa garis)."""
    store = tmp_path_factory.mktemp("store")
    bars = random_bars(DAYS * 1440, seed=4, step=MINUTE, vol=0.0005)
    write_klines(store, rows_to_frame(raw_klines(bars)), "BTCUSDT", "1m")
    runs = tmp_path_factory.mktemp("runs")
    records = [
        save(runs, record()),
        save(runs, record(id="T000002", strategy="random_entry", params={"probability": 0.02})),
        record(id="T000003", touches_holdout=True),
    ]
    return store, runs, records


@pytest.fixture
def state(disk, monkeypatch, tmp_path):
    store, runs, records = disk
    sim.clear_cache()
    monkeypatch.setattr(stv, "read_records", lambda: list(records))
    monkeypatch.setattr(archive, "DEFAULT_RUNS_ROOT", runs)
    monkeypatch.setattr(sim, "DEFAULT_DATA_DIR", store)
    monkeypatch.setattr(presets, "DEFAULT_PATH", tmp_path / "settings" / "sim_indicator_sets.json")
    obj = Sim_State(_reflex_internal_init=True)
    obj._bars = 60
    obj.Bars_Text = "60"
    yield obj
    sim.clear_cache()


def keys(state):
    return [item["key"] for item in state._active]


def test_open_lists_archived_results_and_draws_the_latest(state):
    event = state.open()
    assert event is not None and not state.Error and not state.Busy
    assert len(state.Runs) == 2 and state.Run == state.Runs[0] and "T000002" in state.Run
    assert state.Total == len(PLAN) and state.Trade_No == 1 and state.Trade_Text == "1"
    assert keys(state) == ["volume", "session"]  # masuk acak tidak punya garis strategi
    assert state.Timeframe_Text == "60" and state.Bars_Max == sim.MAX_BARS and state._tf == 0
    assert state.Head["verdict"] == "BELUM LAYAK" and state.Head["trade"] == "#1 LONG"
    assert [row["no"] for row in state.Rows] == ["1"] and state.Rows[0]["selected"] == "1"
    assert [row["visible"] for row in state.Legend] == ["1", "1"]
    assert {row["key"] for row in state.Listing} >= {"ema", "vp", "tpo", "range", "session", "strategy"}
    taken = {row["key"] for row in state.Listing if row["taken"] == "1"}
    assert {"volume", "session"} <= taken and "ema" not in taken and "vp" not in taken
    assert [row["first"] for row in state.Listing].count("1") == len({row["group"] for row in state.Listing})


def test_switching_record_swaps_strategy_lines_and_keeps_other_indicators(state):
    state.open()
    state.add("ema")
    state.range_taken(json.dumps({"from": (T0 + 2 * HOUR) // 1000, "to": (T0 + 9 * HOUR) // 1000}))
    assert keys(state) == ["volume", "session", "ema", "range"]
    assert state.set_run("tidak ada") is None and state.set_run(state.Run) is None
    state.step(1)
    assert state.Trade_No == 2
    assert state.set_run(state.Runs[1]) is not None
    assert "T000001" in state.Run and state.Trade_No == 1 and not state.Edit_Id
    assert keys(state) == ["strategy", "volume", "session", "ema"]  # rentang milik catatan lama dibuang
    assert (
        state.Legend[0]["title"].startswith("Garis strategi donchian_breakout") and state.Legend[0]["settings"] == "0"
    )
    assert state.Legend[0]["problem"] == "0" and state.Legend_Open is True
    state.toggle_legend()
    assert state.Legend_Open is False and len(state.Legend) == 4  # melipat legenda tidak membuang indikator
    state.toggle_legend()
    assert state.Legend_Open is True


def test_navigation_by_step_number_date_and_table_row(state):
    state.open()
    assert state.step(-1) is None and state.Trade_No == 1
    assert state.step(1) is not None and state.Trade_No == 2 and state.Head["trade"] == "#2 SHORT"
    state.set_text("Trade_Text", "4")
    state.set_text("Bars_Text", "80")
    state.set_text("Run", "diabaikan")
    assert "T000002" in state.Run
    assert state.go() is not None and state.Trade_No == 4 and state._bars == 80 and state.Head["candles"] == "80"
    assert state.step(1) is None and state.Trade_No == 4
    for trade, bars, message in (
        ("9", "80", "Nomor trade"),
        ("2", "5", "Jumlah candle"),
        ("dua", "80", "bulat"),
        ("2,5", "80", "bulat"),
    ):
        state.set_text("Trade_Text", trade)
        state.set_text("Bars_Text", bars)
        state.go()
        assert message in state.Error and state.Trade_No == 4 and state._bars == 80
    state.set_text("Date_Text", "2024-01-05 12:00")
    assert state.go_date() is not None and state.Trade_No == 2 and not state.Error
    state.set_text("Date_Text", "besok")
    assert state.go_date() is None and "YYYY-MM-DD" in state.Error and state.Trade_No == 2
    assert state.pick("3") is not None and state.Trade_No == 3
    assert state.pick("0") is None and state.pick("x") is None and state.pick("99") is None
    assert state.set_wheel(False) is not None and state.Wheel is False


def test_date_navigator_opens_the_picked_days_and_trade_navigation_leaves_it(state, monkeypatch):
    picked = SimpleNamespace(Selected_Days=[])

    async def other_state(self, cls):
        assert cls is states.Chart_State
        return picked

    monkeypatch.setattr(Sim_State, "get_state", other_state)
    state.open()
    assert asyncio.run(state.open_days()) is None and state._window == []  # belum ada tanggal: chart dibiarkan

    picked.Selected_Days = ["2024-01-05T08:00:00+08:00"]
    assert asyncio.run(state.open_days()) is not None and not state.Error
    assert state._window == [T0 + 96 * HOUR, T0 + 120 * HOUR]
    assert state.Head["candles"] == "24" and state.Head["window"].startswith("2024-01-05 08:00")
    assert state.Trade_No == 2 and state.Trade_Text == "2"  # trade pertama di tanggal itu
    assert any("navigator tanggal" in note for note in state.Notes)

    state.add("ema")  # memasang indikator tidak keluar dari tanggal yang dipilih
    assert state.Head["candles"] == "24" and state._window

    picked.Selected_Days = ["2030-01-01T08:00:00+08:00"]  # di luar data catatan: ditolak, chart lama tetap
    assert asyncio.run(state.open_days()) is None
    assert "di luar data catatan" in state.Error and state._window == [T0 + 96 * HOUR, T0 + 120 * HOUR]
    picked.Selected_Days = ["bukan tanggal"]
    asyncio.run(state.open_days())
    assert "tidak dikenal" in state.Error and state._window == [T0 + 96 * HOUR, T0 + 120 * HOUR]

    assert state.step(1) is not None and state._window == [] and state.Head["candles"] == "60"  # kembali ke trade
    picked.Selected_Days = ["2024-01-05T08:00:00+08:00", "2024-01-07T08:00:00+08:00"]
    asyncio.run(state.open_days())
    assert state.Head["candles"] == "72"
    assert state.set_run(state.Runs[1]) is not None and state._window == []


def test_free_timeframe_in_minutes_is_typed_and_applied_by_the_show_button(state, monkeypatch):
    state.open()
    state.set_run(state.Runs[1])  # Donchian: punya garis strategi
    assert state.Head["timeframe"] == stv.timeframe_text(record()) and state.Timeframe_Text == "60"

    state.set_text("Timeframe_Text", "15")
    assert state.go() is not None and not state.Error
    assert state._tf == 15 and state.Timeframe_Text == "15" and state.Head["timeframe"] == "15 menit (catatan 60 menit)"
    assert state.Head["candles"] == "60" and any("timeframe 15 menit" in note for note in state.Notes)
    assert "dihitung di timeframe catatan (60 menit)" in state.Legend[0]["detail"]

    state.set_text("Timeframe_Text", "45")  # bebas, tetapi tidak membagi habis 60: garis strategi tidak digambar
    assert state.go() is not None and state._tf == 45 and "tidak membagi habis" in state.Legend[0]["detail"]

    for text, message in (("0", "1 sampai 1440"), ("1441", "1 sampai 1440"), ("7,5", "bulat"), ("x", "bulat")):
        state.set_text("Timeframe_Text", text)
        assert state.go() is None and message in state.Error and state._tf == 45
    assert state.Head["timeframe"].startswith("45 menit")  # chart lama tetap

    state.set_text("Timeframe_Text", "")  # dikosongkan = kembali ke timeframe catatan
    assert state.go() is not None and state._tf == 0 and state.Timeframe_Text == "60"
    state.set_text("Timeframe_Text", "60")  # sama dengan timeframe catatan = tetap ikut catatan
    state.go()
    assert state._tf == 0 and not state.Error

    monkeypatch.setattr(sim, "MAX_SPAN_MINUTES", 50 * 240)  # batas jumlah candle mengikuti timeframe
    state.set_text("Timeframe_Text", "240")
    assert state.go() is not None and state.Bars_Max == 50
    assert (
        state._bars == 50 and state.Bars_Text == "50" and any("dikecilkan dari 60 menjadi 50" in n for n in state.Notes)
    )
    assert state.set_run(state.Runs[0]) is not None and state._tf == 240  # timeframe pilihan ikut ke catatan lain


def test_changing_only_the_timeframe_keeps_the_picked_date(state, monkeypatch):
    picked = SimpleNamespace(Selected_Days=["2024-01-05T08:00:00+08:00"])

    async def other_state(self, cls):
        return picked

    monkeypatch.setattr(Sim_State, "get_state", other_state)
    state.open()
    asyncio.run(state.open_days())
    window = [T0 + 96 * HOUR, T0 + 120 * HOUR]
    assert state._window == window and state.Head["candles"] == "24" and state.Bars_Text == "60"

    state.set_text("Timeframe_Text", "30")
    assert state.go() is not None and state._window == window  # tetap di tanggal itu
    assert state.Head["candles"] == "48" and state._tf == 30 and state._bars == 60 and state.Bars_Text == "60"
    state.set_text("Timeframe_Text", "2000")  # ditolak: tanggal dan timeframe yang tampil tetap
    assert state.go() is None and state._window == window and state._tf == 30

    assert state.go() is None  # isian masih salah
    state.set_text("Timeframe_Text", "30")
    assert state.go() is not None and state._window == []  # Tampilkan tanpa mengganti timeframe: kembali ke trade
    assert state.Head["candles"] == "60" and state._tf == 30


def test_navigator_outside_research_skips_the_heavy_research_charts(monkeypatch):
    chart = states.Chart_State(_reflex_internal_init=True)
    days = pd.DataFrame({"datetime": pd.date_range("2021-01-01 08:00", periods=3, freq="D", tz="Asia/Makassar")})

    def touched(*_args, **_kwargs):
        raise AssertionError("chart Research tidak boleh dihitung selama dijeda")

    monkeypatch.setattr(states.Chart_State, "_selected_starts", touched)
    monkeypatch.setattr(states.Chart_State, "_load_drill_window", touched)
    assert chart.Figures_Paused is False
    chart.pause_figures()
    chart.Monthly_Dataframe = days
    chart.Selected_Days = [days["datetime"][1].isoformat()]
    chart.Drill_Hours = [3]
    for figure in (chart.Session_Figures, chart.Hour_Figures, chart.Minute_Figures):
        assert not figure.data  # hanya gambar tunggu, tanpa membaca data

    chart.Selected_Days = []
    chart.resume_figures()  # kembali ke Research tanpa tanggal terpilih: hari pertama bulan itu, seperti semula
    assert chart.Figures_Paused is False
    assert chart.Selected_Days == [days["datetime"][0].isoformat()] and chart.Session_PointIndex == [0]
    chart.Selected_Days = [days["datetime"][2].isoformat()]
    chart.resume_figures()  # tanggal yang dipilih di Simulasi dipertahankan
    assert chart.Selected_Days == [days["datetime"][2].isoformat()]


def test_research_reopens_on_the_month_last_shown_in_the_navigator():
    view = CalendarViewState(_reflex_internal_init=True)
    untouched = view.restore_view()
    assert "set_date" in str(untouched.handler.fn.__qualname__) and "2021" not in str(untouched.args)
    view.view_date = date(2021, 2, 1)
    moved = view.restore_view()
    assert "2021-02-01" in str(moved.args)


def test_add_edit_hide_and_remove_an_indicator(state):
    state.open()
    state.set_picker(True)
    state.set_search("rsi")
    assert state.Picker_Open and [row["key"] for row in state.Listing] == [
        "rsi",
        "skrip_contoh_rsi",
    ]  # bawaan dulu, lalu kelompok Skrip
    state.set_picker(True)
    assert state.Search == "" and len(state.Listing) > 5
    assert state.add("rsi") is not None and not state.Picker_Open
    item = state._active[-1]
    assert item["key"] == "rsi" and state.Edit_Id == item["id"] and state.Edit["title"] == "RSI 14"
    assert state.Edit["use"] and state.Edit["read"] and state.Edit["limits"]
    (field,) = [row for row in state.Edit_Fields if row["key"] == "period"]
    assert field["value"] == "14"

    state.set_field("period", "0")
    assert state.apply_edit() is None and "antara" in state.Edit_Error and state._active[-1]["params"]["period"] == 14
    state.set_field("period", "5")
    assert state.apply_edit() is not None and not state.Edit_Error
    assert state._active[-1]["params"]["period"] == 5 and state.Edit["title"] == "RSI 5"
    assert state.Legend[-1]["title"] == "RSI 5"
    assert state.reset_edit() is not None and state._active[-1]["params"]["period"] == 14

    state.toggle(item["id"])
    assert state._active[-1]["visible"] is False and state.Legend[-1]["visible"] == "0"
    state.toggle(item["id"])
    assert state.Legend[-1]["visible"] == "1"
    state.edit(item["id"])
    assert state.Edit_Id == "" and not state.Edit_Fields
    state.edit(item["id"])
    assert state.Edit_Id == item["id"]
    state.close_edit()
    assert state.Edit_Id == ""
    state.edit(item["id"])
    state.remove(item["id"])
    assert "rsi" not in keys(state) and state.Edit_Id == "" and len(state.Legend) == 2

    state.add("session")
    assert "sudah terpasang" in state.Error and keys(state).count("session") == 1
    state.add("tidak_ada")
    assert "tidak ada di katalog" in state.Error
    assert state.add("volume") is None  # sekali pasang
    state.add("delta")  # tanpa angka: panel setting tidak dibuka
    assert state.Edit_Id == "" and keys(state)[-1] == "delta"


def test_switches_in_the_settings_panel(state):
    state.open()
    first, last = (T0 + 2 * HOUR) // 1000, (T0 + 9 * HOUR) // 1000
    state.range_taken(json.dumps({"from": first, "to": last}))
    item = state._active[-1]
    state.edit(item["id"])
    state.set_switch("tpo", True)
    state.set_switch("levels", False)
    state.apply_edit()
    params = state._active[-1]["params"]
    assert params["tpo"] is True and params["levels"] is False
    assert params["from_ms"] == first * 1000 and params["to_ms"] == last * 1000  # rentang tidak hilang saat diedit


def test_range_tool_and_untrusted_range_text(state):
    state.open()
    assert state.add("range") is not None and state.Tool == states.TOOL_RANGE and "range" not in keys(state)
    state.toggle_range()
    assert state.Tool == ""
    state.toggle_range()
    assert state.Tool == states.TOOL_RANGE
    assert state.range_event() is not None

    first, last = (T0 + 2 * HOUR) // 1000, (T0 + 9 * HOUR) // 1000
    state.range_taken(json.dumps({"from": first, "to": last}))
    assert state.Tool == "" and keys(state)[-1] == "range" and not state.Error
    item = state._active[-1]
    assert item["params"]["from_ms"] == first * 1000 and "WITA" in state.Legend[-1]["detail"]
    state.range_taken(json.dumps({"id": item["id"], "from": first, "to": last + 3600}))
    assert keys(state).count("range") == 1 and state._active[-1]["params"]["to_ms"] == (last + 3600) * 1000

    before = [dict(row) for row in state._active]
    for text in ("", "bukan json", "[1, 2]", json.dumps({"cancel": True}), json.dumps({"from": first})):
        state.Tool = states.TOOL_RANGE
        assert state.range_taken(text) is not None
        assert state._active == before and state.Tool == "" and not state.Error
    state.range_taken(json.dumps({"from": "abc", "to": last}))
    assert state._active == before and state.Error == "Rentang dari chart tidak terbaca."
    state.range_taken(json.dumps({"from": last, "to": first}))
    assert state._active == before and "dua candle" in state.Error
    state.range_taken(json.dumps({"id": "i999", "from": first, "to": last}))
    assert state._active == before and "tidak terpasang" in state.Error


def test_errors_keep_the_page_alive(state, monkeypatch, tmp_path):
    state.open()
    head = dict(state.Head)
    state.chart_ack("ok")
    assert not state.Error
    state.chart_ack("need_full")
    assert "Muat ulang" in state.Error
    monkeypatch.setattr(sim, "DEFAULT_DATA_DIR", tmp_path)  # candle store kosong
    sim.clear_cache()
    assert state.step(1) is None and "tidak ada di store" in state.Error and state.Head == head
    assert state.Trade_No == 1 and state.Trade_Text == "1"  # nomor tidak maju bila chart gagal digambar
    assert state.pick("2") is None and state.Trade_No == 1

    def boom(*args, **kwargs):
        raise RuntimeError("rahasia")

    monkeypatch.setattr(sim, "build", boom)
    assert state.step(1) is None and state.Error == "Chart simulasi tidak bisa disusun (RuntimeError)."
    assert "rahasia" not in state.Error and state.Trade_No == 1

    def broken():
        raise stv.StrategyViewError("Tracker rusak di baris 3.")

    monkeypatch.setattr(stv, "read_records", broken)
    assert state.open() is None
    assert state.Error == "Tracker rusak di baris 3." and not state.Runs and not state.Head and state.Total == 0
    monkeypatch.setattr(stv, "read_records", list)
    assert state.open() is None and "Belum ada catatan" in state.Error and state.go_date() is None


def test_chart_script_waits_for_the_library_and_refuses_nan():
    script = states.chart_script({"key": "k", "candles": [{"time": 1}]}, states.TOOL_RANGE)
    assert f'setData("{states.CHART_ID}", ' in script and '"candles": [{"time": 1}]' in script
    assert f'setTool("{states.CHART_ID}", "range")' in script and "need_full" in script
    assert f"i < {states.WAIT_TRIES}" in script
    with pytest.raises(ValueError):
        states.chart_script({"value": float("nan")})
    assert states._whole(" 12 ", "x") == 12 and states._whole("12,0", "x") == 12


def test_tab_builds_with_at_most_six_cards_and_the_hidden_range_button():
    assert SUB_TABS[2] == "Simulasi"
    page = sim_tab()
    assert isinstance(page, rx.Component)
    text = str(page)
    for needle in (
        states.CHART_ID,
        states.RANGE_EVENT_ID,
        "numora-sim-chart-settings",
        "Indikator",
        "Profil rentang",
        "Zoom roda mouse",
        "Kegunaan, cara baca, batasan",
        "Trade di layar",
        "numora-sim-settings-dock",
        "Setting",
        states.HOUR_CHART_ID,
        states.MINUTE_CHART_ID,
        "Session trade ini",
        "data-numora-sim-block",
        "Timeframe panel Per jam (menit)",
        "Timeframe panel Per menit (menit)",
    ):
        assert needle in text, needle
    for title in ("Chart simulasi", "Per jam dan per menit (satu session)", "Trade terpilih dan layar"):
        assert title in text, title
    assert sim.NO_FOOTPRINT[:30] in text


def session(state):
    return next(item for item in state._active if item["key"] == "session")


def test_settings_dock_switches_and_numbers_change_the_session_profile(state):
    state.open()
    assert not state.Dock_Open and state.Badges == ["VP", "Delta"] and state.Profile["tpo_ticks"] == "200"
    state.edit(state._active[0]["id"])  # panel mengambang terbuka
    state.toggle_dock()
    assert state.Dock_Open and state.Edit_Id == ""  # dock dan panel mengambang tidak bertumpuk
    assert state.Profile["vp"] == "1" and state.Profile["tpo"] == "0" and state.Profile["ticks_per_row"] == "200"

    assert state.set_profile_switch("tpo", True) is not None
    assert session(state)["params"]["tpo"] is True and state.Profile["tpo"] == "1" and "TPO" in state.Badges
    assert state.set_profile_number("tpo_ticks", "50") is not None
    assert session(state)["params"]["tpo_ticks"] == 50 and state.Profile["tpo_ticks"] == "50"
    assert state.set_profile_number("tpo_ticks", "50") is None  # tidak berubah: chart tidak disusun ulang

    rev = state.Profile_Rev
    assert state.set_profile_number("ticks_per_row", "0") is None
    assert "antara" in state.Profile_Error and state.Profile_Rev == rev + 1  # kotak isian kembali ke nilai berlaku
    assert session(state)["params"]["ticks_per_row"] == 200 and state.Profile["ticks_per_row"] == "200"
    assert state.set_profile_number("va_percent", "68") is not None and not state.Profile_Error
    assert session(state)["params"]["va_percent"] == 68

    state.set_profile_switch("fp_session", True)
    assert "Footprint" in state.Badges
    state.set_profile_switch("vp", False)
    state.set_profile_switch("delta", False)
    assert state.Badges == ["Footprint", "TPO"]
    state.toggle_dock()
    assert not state.Dock_Open


def test_settings_dock_switches_for_trades_developing_lines_and_zones(state):
    state.open()
    names = ("imb_zone", "dev_vp", "dev_tpo", "median", "dev_median")
    assert all(state.Profile[name] == "0" for name in names) and state.Profile["trades"] == "1"  # bawaan
    for name in names:
        assert state.set_profile_switch(name, True) is not None
        assert session(state)["params"][name] is True and state.Profile[name] == "1"
    assert state.set_profile_switch("trades", False) is not None
    assert session(state)["params"]["trades"] is False and not state.Error and not state.Profile_Error


def test_dock_puts_back_a_hidden_or_removed_session_profile(state):
    state.open()
    item = session(state)
    state.toggle(item["id"])
    assert state.Badges == []  # profil disembunyikan: tidak ada lencana
    state.set_profile_switch("levels", False)
    assert session(state)["visible"] is True and session(state)["params"]["levels"] is False
    state.remove(item["id"])
    assert "session" not in keys(state) and state.Badges == []
    state.set_profile_switch("tpo", True)
    assert keys(state).count("session") == 1 and session(state)["params"]["tpo"] is True
    assert session(state)["params"]["levels"] is True  # profil yang dipasang lagi mulai dari bawaan


def test_gear_of_the_session_profile_opens_the_dock(state):
    state.open()
    state.edit(session(state)["id"])
    assert state.Dock_Open and state.Edit_Id == "" and not state.Edit_Fields
    state.edit(state._active[0]["id"])  # indikator lain tetap memakai panel mengambang
    assert state.Edit_Id == state._active[0]["id"]


def test_profile_is_saved_in_the_browser_and_used_when_the_tab_opens(state):
    state.open()
    state.set_profile_number("ticks_per_row", "100")
    assert state.Saved_Profile == ""  # belum disimpan
    state.save_profile()
    assert json.loads(state.Saved_Profile)["ticks_per_row"] == 100 and "tersimpan" in state.Profile_Notice

    again = Sim_State(_reflex_internal_init=True)
    again.Saved_Profile = state.Saved_Profile
    again.open()
    assert session(again)["params"]["ticks_per_row"] == 100 and again.Profile["ticks_per_row"] == "100"

    broken = Sim_State(_reflex_internal_init=True)
    broken.Saved_Profile = json.dumps({"ticks_per_row": 0})  # simpanan yang tidak lagi sah diabaikan
    broken.open()
    assert session(broken)["params"]["ticks_per_row"] == 200
    garbage = Sim_State(_reflex_internal_init=True)
    garbage.Saved_Profile = "{bukan json"
    garbage.open()
    assert session(garbage)["params"]["ticks_per_row"] == 200 and not garbage.Error

    rev = state.Profile_Rev
    assert state.reset_profile() is not None
    assert state.Saved_Profile == "" and state.Profile_Rev == rev + 1 and "bawaan" in state.Profile_Notice
    assert session(state)["params"] == sim.new_item("session", [])["params"]


def test_auto_save_writes_every_profile_change(state):
    state.open()
    state.set_profile_number("ticks_per_row", "100")
    state.set_auto_save(True)
    assert state.Auto_Save == "True" and json.loads(state.Saved_Profile)["ticks_per_row"] == 100
    state.set_profile_switch("tpo", True)
    assert json.loads(state.Saved_Profile)["tpo"] is True
    state.set_auto_save(False)
    state.set_profile_switch("tpo", False)
    assert state.Auto_Save == "False" and json.loads(state.Saved_Profile)["tpo"] is True  # tidak lagi diikuti


def test_cvd_switches_add_hide_and_change_the_reset(state):
    state.open()
    assert not state.Cvd_On and state.Cvd_Reset and state.set_cvd(False) is None and "cvd" not in keys(state)
    assert state.set_cvd(True) is not None
    assert keys(state)[-1] == "cvd" and state.Cvd_On and state.Badges[-1] == "CVD"
    assert state._active[-1]["params"]["reset"] is True and state.Legend[-1]["title"].startswith("CVD")
    assert state.set_cvd_reset(False) is not None
    assert state._active[-1]["params"]["reset"] is False and not state.Cvd_Reset and keys(state).count("cvd") == 1
    state.set_cvd(False)
    assert state._active[-1]["visible"] is False and not state.Cvd_On and "CVD" not in state.Badges
    assert state._active[-1]["params"]["reset"] is False  # angka tidak hilang saat disembunyikan
    state.set_cvd(True)
    assert state.Cvd_On and keys(state).count("cvd") == 1
    state.remove(state._active[-1]["id"])
    state.set_cvd_reset(False)  # belum terpasang: dipasang sekalian
    assert keys(state)[-1] == "cvd" and state._active[-1]["params"]["reset"] is False and state.Cvd_On


def test_named_indicator_sets_are_saved_loaded_and_deleted(state):
    state.open()
    assert state.Sets == []
    state.save_set()
    assert "Isi nama" in state.Set_Error and state.Sets == []
    state.add("ema")
    state.set_cvd(True)
    state.set_set_name("  EMA dan CVD ")
    state.save_set()
    assert state.Sets == ["EMA dan CVD"] and not state.Set_Error and state.Set_Name == ""
    assert "tersimpan" in state.Set_Notice and presets.DEFAULT_PATH.exists()

    for item in list(state._active):
        if item["key"] in {"ema", "cvd"}:
            state.remove(item["id"])
    state.add("rsi")
    state.set_profile_switch("tpo", True)
    assert state.load_set("EMA dan CVD") is not None
    assert keys(state) == ["session", "volume", "ema", "cvd"]  # RSI diganti; profil session tetap
    assert session(state)["params"]["tpo"] is True and state.Edit_Id == "" and state.Cvd_On
    assert "dimuat" in state.Set_Notice and not state.Set_Error
    assert [row["id"] for row in state.Legend] == [item["id"] for item in state._active]

    other = Sim_State(_reflex_internal_init=True)
    other.open()
    assert other.Sets == ["EMA dan CVD"]  # berkasnya dibaca lagi saat sub-tab dibuka

    state.delete_set("EMA dan CVD")
    assert state.Sets == [] and "dihapus" in state.Set_Notice
    assert state.load_set("EMA dan CVD") is None and "sudah tidak ada" in state.Set_Error


def test_a_broken_set_file_is_reported_and_the_chart_still_opens(state):
    presets.DEFAULT_PATH.parent.mkdir(parents=True)
    presets.DEFAULT_PATH.write_text("{bukan json", encoding="utf-8")
    assert state.open() is not None and not state.Error
    assert state.Sets == [] and "tidak terbaca" in state.Set_Error
    state.add("ema")
    state.set_set_name("x")
    state.save_set()
    assert "tidak terbaca" in state.Set_Error and state.Sets == []
    state.delete_set("x")
    assert "tidak terbaca" in state.Set_Error


# ---------------------------------------------------------------------- panel per jam dan per menit
def scripts(events):
    """Teks JavaScript tiap kejadian `rx.call_script` yang dikembalikan sebuah kejadian state."""
    return [str(event) for event in (events or [])]


def test_drill_panels_open_from_the_trade_session_and_follow_blocks_and_timeframes(state):
    state.open()
    assert state.Drill_Day == "" and state._drill_day == 0  # belum ada session: panel tidak dihitung
    state._goto(2)  # trade jam ke-100: session 2024-01-05
    sent = scripts(state.drill_trade())
    assert len(sent) == 1 and states.HOUR_CHART_ID in sent[0]  # belum ada blok: hanya panel per jam
    assert state.Drill_Day == "2024-01-05 (mulai 08.00 WITA)" and not state.Hour_Error
    assert (
        state.Hour_Notes[0].startswith("2024-01-05 08:00 sampai 2024-01-06 08:00 WITA")
        and "24 candle 60" in (state.Hour_Notes[0])
    )
    assert state.Block_Label == "Jam:" and len(state.Block_Buttons) == 24
    assert state.Block_Buttons[1] == {"i": "1", "title": "09:00 - 10:00", "on": "0"}
    assert state.Minute_Notes == []

    sent = scripts(state.toggle_block("1"))  # panel per jam tidak dihitung ulang
    assert len(sent) == 1 and states.MINUTE_CHART_ID in sent[0] and state.Blocks == [1]
    assert "60 candle 1 menit" in state.Minute_Notes[0] and state.Block_Buttons[1]["on"] == "1"
    state.toggle_block("5")
    assert state.Blocks == [1, 5] and "120 candle 1 menit" in state.Minute_Notes[0]
    assert any("2 rentang blok" in note for note in state.Minute_Notes)  # blok tidak berurutan: dua profil
    assert state.toggle_block("99") is None and state.toggle_block("x") is None and state.Blocks == [1, 5]
    assert state.step(1) is not None and state._drill_day and state.Blocks == [1, 5]  # pindah trade: panel tetap

    # Timeframe panel bebas dalam menit; pilihan blok pindah ke ukuran baru tanpa mengubah rentang waktunya.
    sent = scripts(state.set_drill_tf("hour", "30"))
    assert len(sent) == 2 and state.Hour_TF_Text == "30" and "48 candle 30" in state.Hour_Notes[0]
    assert state.Blocks == [2, 3, 10, 11] and state.Block_Label == "Blok 30 menit:" and len(state.Block_Buttons) == 48
    state.set_drill_tf("minute", "5")
    assert state.Minute_TF_Text == "5" and "24 candle 5 menit" in state.Minute_Notes[0]
    rev = state.Profile_Rev
    assert state.set_drill_tf("minute", "abc") is None and "bilangan bulat" in state.Profile_Error
    assert state.set_drill_tf("hour", "0") is None and "1 sampai 1440" in state.Profile_Error
    assert state.Profile_Rev == rev + 2 and (state.Hour_TF_Text, state.Minute_TF_Text) == ("30", "5")

    state.all_blocks()
    assert state.Blocks == list(range(48)) and "288 candle 5 menit" in state.Minute_Notes[0]
    assert state.clear_blocks() is None and state.Blocks == [] and state.Minute_Notes == []
    state.close_drill()
    assert state.Drill_Day == "" and state._drill_day == 0 and state.Hour_Notes == []


def test_drill_panels_follow_the_navigator_and_skip_strategy_lines_and_dragged_ranges(state, monkeypatch):
    picked = SimpleNamespace(Selected_Days=["2024-01-07T08:00:00+08:00", "2024-01-05T08:00:00+08:00"])

    async def other_state(self, cls):
        return picked

    monkeypatch.setattr(Sim_State, "get_state", other_state)
    state.open()
    state.set_run(state.Runs[1])  # catatan Donchian: punya garis strategi
    state._active = sim.place_range(state._active, "", T0 + 150 * HOUR, T0 + 155 * HOUR)
    assert "strategy" in keys(state) and "range" in keys(state)
    seen = []
    build = sim.build

    def spy(*args, **kwargs):
        seen.append(kwargs)
        return build(*args, **kwargs)

    monkeypatch.setattr(sim, "build", spy)
    sent = scripts(asyncio.run(state.open_days()))
    assert len(sent) == 2 and states.CHART_ID in sent[0] and states.HOUR_CHART_ID in sent[1]
    assert state.Drill_Day.startswith("2024-01-07")  # tanggal PERTAMA yang diklik, seperti chart drill Research
    panel = seen[-1]
    assert panel["spans"] == [(T0 + 144 * HOUR, T0 + 168 * HOUR)] and panel["timeframe"] == 60
    assert all(item["key"] not in ("strategy", "range") for item in panel["active"])
    assert [item["key"] for item in panel["active"]] == [k for k in keys(state) if k not in ("strategy", "range")]

    state.toggle_block("3")
    picked.Selected_Days = ["2024-01-05T08:00:00+08:00"]  # session lain: pilihan blok dikosongkan
    asyncio.run(state.open_days())
    assert state.Drill_Day.startswith("2024-01-05") and state.Blocks == []
    picked.Selected_Days = ["2030-01-01T08:00:00+08:00"]  # ditolak: panel tetap di session yang sedang tampil
    assert asyncio.run(state.open_days()) is None and state.Drill_Day.startswith("2024-01-05")

    # Setting profil di dock berlaku juga di panel; pilihan yang sama tidak dihitung ulang.
    count = len(seen)
    assert state.step(1) is not None and len(seen) == count + 1  # hanya chart utama
    state.set_profile_switch("fp_segment", True)
    assert len(seen) == count + 3 and any("footprint segment" in note for note in state.Hour_Notes)
    state.open()  # sub-tab dibuka lagi: kotak chart baru, panel dikirim ulang
    assert len(seen) == count + 5


# ---------------------------------------------------------------------- chart bebas
def test_free_mode_shows_candles_without_trades_and_keeps_indicators(state):
    state.open()
    state.set_run(state.Runs[1])  # Donchian: punya garis strategi
    state.add("ema")
    assert keys(state) == ["strategy", "volume", "session", "ema"] and state.Mode == states.MODE_TEST
    assert state.set_mode("tidak ada") is None and state.set_mode(states.MODE_TEST) is None
    assert state.set_mode(["Bebas"]) is None  # nilai dari browser yang bukan teks diabaikan
    assert state.set_mode(states.MODE_FREE) is not None
    assert state.Free and state.Mode == states.MODE_FREE and state.Ready and not state.Error
    assert keys(state) == ["volume", "session", "ema"]  # indikator dibawa; garis strategi tidak
    assert state.Total == 0 and state.Rows == [] and state.Head["kind"] == "Chart bebas"
    assert state.Head["record"] == sim.FREE_ID and state.Notes[0] == sim.FREE_NOTE
    assert state.Timeframe_Text == "60" and state._window == []
    end = T0 + DAYS * 24 * HOUR
    assert state._view[1] == end  # tanpa tanggal: tepi kanan layar adalah candle terbaru di store
    assert state.pick("1") is None  # tidak ada tabel trade di chart bebas

    assert state.set_mode(states.MODE_TEST) is not None
    assert not state.Free and state.Total == len(PLAN) and state.Head["trade"] == "#1 LONG"
    assert keys(state) == ["strategy", "volume", "session", "ema"]  # garis strategi catatan dipasang lagi
    assert state.Legend[0]["problem"] == "0"


def test_free_mode_moves_by_screen_date_and_timeframe(state):
    state.open()
    state.set_mode(states.MODE_FREE)
    state.set_text("Bars_Text", "60")
    state.go()
    end = T0 + DAYS * 24 * HOUR
    assert state._view == [end - 60 * HOUR, end] and state._window == []
    assert state.step(-1) is not None and state._view == [end - 120 * HOUR, end - 60 * HOUR]
    assert state.step(-1) is not None and state._view == [end - 180 * HOUR, end - 120 * HOUR]
    assert state.step(1) is not None and state._view == [end - 120 * HOUR, end - 60 * HOUR]

    state.set_text("Timeframe_Text", "30")  # timeframe bebas; tepi kanan layar dijaga
    assert state.go() is not None and not state.Error
    assert state._tf == 30 and state.Timeframe_Text == "30" and state.Head["timeframe"] == "30 menit"
    assert state._view == [end - 60 * HOUR - 60 * 30 * MINUTE, end - 60 * HOUR]
    state.set_text("Timeframe_Text", "")  # dikosongkan = timeframe bawaan chart bebas
    state.go()
    assert state._tf == 0 and state.Timeframe_Text == str(sim.FREE_TIMEFRAME)

    state.set_text("Date_Text", "2024-01-05 08:00")
    assert state.go_date() is not None and not state.Error
    assert state._view == [T0 + 4 * 24 * HOUR, T0 + 4 * 24 * HOUR + 60 * HOUR]
    shown = list(state._view)
    state.set_text("Date_Text", "2026-06-01")  # di dalam holdout: ditolak, layar tetap
    state.go_date()
    assert "holdout" in state.Error and state._view == shown and state._window == shown
    state.set_text("Date_Text", "besok")
    state.go_date()
    assert "YYYY-MM-DD" in state.Error and state._view == shown
    state.set_text("Date_Text", "2025-03-01")  # tidak ada datanya
    state.go_date()
    assert "tidak ada di store" in state.Error and state._window == shown

    state.set_mode(states.MODE_TEST)  # tiap mode mengingat layarnya sendiri
    assert state._window == [] and state._tf == 0 and state.Trade_No == 1
    state.set_mode(states.MODE_FREE)
    assert state._window == shown and state._view == shown


def test_free_mode_opens_days_and_drill_panels_outside_the_record(disk, state, monkeypatch, tmp_path):
    store, runs, _records = disk
    short = record(
        id="T000009",
        data_end="2024-01-03 00:00",
        n_trades=1,
        total_cost=2,
        metrics={"final_equity": 10_012, "net_return_pct": 0.12},
    )
    trades = pd.read_parquet(next((runs / "T000001").glob("trades*.parquet"))).iloc[:1]
    save(tmp_path, short, trades)
    monkeypatch.setattr(stv, "read_records", lambda: [short])
    monkeypatch.setattr(archive, "DEFAULT_RUNS_ROOT", tmp_path)
    picked = SimpleNamespace(Selected_Days=["2024-01-08T08:00:00+08:00"])

    async def other_state(self, cls):
        return picked

    monkeypatch.setattr(Sim_State, "get_state", other_state)
    state.open()
    asyncio.run(state.open_days())
    assert "pindah ke chart Bebas" in state.Error  # chart pengujian terikat rentang catatan
    state.set_mode(states.MODE_FREE)
    events = asyncio.run(state.open_days())
    assert events and not state.Error
    assert state._view == [T0 + 7 * 24 * HOUR, T0 + 8 * 24 * HOUR]
    assert state.Drill_Day and not state.Hour_Error and state.Hour_Notes  # panel per jam ikut terbuka
    state.toggle_block("3")
    assert not state.Minute_Error and state.Minute_Notes


def test_free_mode_works_without_any_record_or_tracker(state, monkeypatch):
    def broken():
        raise stv.StrategyViewError("Tracker rusak di baris 3.")

    monkeypatch.setattr(stv, "read_records", broken)
    assert state.open() is None and state.Error == "Tracker rusak di baris 3." and not state.Ready
    assert state.set_mode(states.MODE_FREE) is not None
    assert not state.Error and state.Ready and keys(state) == ["volume", "session"]
    assert state.open() is not None and not state.Error  # Muat ulang di chart bebas tidak membutuhkan tracker
    monkeypatch.setattr(stv, "read_records", lambda: [])
    state.set_mode(states.MODE_TEST)
    assert "Chart Bebas tetap bisa dipakai" in state.Error and not state.Ready


def test_tab_carries_the_mode_switch_and_the_free_screen_card():
    text = str(sim_tab())
    for needle in ("Bebas", "Pengujian", "Layar chart bebas", "Geser layar", "Session terakhir di layar", "Dua chart"):
        assert needle in text


def test_dock_choices_for_footprint_style_profile_gap_and_developing_sides(state):
    state.open()
    names = ("dev_vp_bull", "dev_vp_bear", "fp_dynamic", "gap")
    assert all(state.Profile[name] == "0" for name in names) and state.Profile["gap_bars"] == "12"  # bawaan mati
    assert state.set_profile_choice("fp_dynamic", "Dinamis") is not None
    assert session(state)["params"]["fp_dynamic"] is True and state.Profile["fp_dynamic"] == "1"
    assert state.set_profile_choice("fp_dynamic", "Statis") is not None
    assert session(state)["params"]["fp_dynamic"] is False
    assert state.set_profile_choice("gap", "Berjarak") is not None and session(state)["params"]["gap"] is True
    assert state.set_profile_choice("gap", "entah") is None and session(state)["params"]["gap"] is True
    assert state.set_profile_choice("vp", "Berjarak") is None  # bukan pilihan dua keadaan
    assert state.set_profile_number("gap_bars", "20") is not None and session(state)["params"]["gap_bars"] == 20
    assert state.set_profile_number("gap_bars", "1") is None and "antara" in state.Profile_Error
    assert session(state)["params"]["gap_bars"] == 20
    for name in ("dev_vp_bull", "dev_vp_bear"):
        assert state.set_profile_switch(name, True) is not None and session(state)["params"][name] is True
    assert not state.Error


def test_dock_cards_explain_the_new_profile_controls():
    from numora_quant._quant_core_visual._2_strategy import _sim_settings as dock

    footprint, volume, general = str(dock._footprint()), str(dock._volume()), str(dock._general())
    assert "Statis" in footprint and "Dinamis" in footprint and "lebar sel mengikuti volumenya" in footprint
    assert "Developing Bull" in volume and "Developing Bear" in volume and "bukan sinyal yang teruji" in volume
    assert "Menyatu" in general and "Berjarak" in general and "Lebar jarak (candle)" in general
    assert "tidak ada yang bertumpuk dengan candle" in general and "tepi kiri layar" in general
    for needle in ("Volume Profile + Delta", "Footprint session", "Awal", "Akhir"):  # posisi tiap bagian
        assert needle in general, needle
    assert "Bull dan Bear" not in dock.NOT_YET  # developing sisi Bull dan Bear sudah tersedia
