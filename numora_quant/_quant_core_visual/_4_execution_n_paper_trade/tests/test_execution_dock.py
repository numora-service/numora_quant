"""Dock "Indikator profil" chart live: profil session, candle CVD, garis open session, dan simpan.

Chart digambar JavaScript (tidak ada browser di tes): yang diperiksa adalah kiriman Python ke chart, isi dock, dan
rumus warna garis open session lewat node bila ada. Simpanan bernama ditulis ke tmp_path, tidak pernah ke runtime/.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from numora_quant._quant_core_calculation._3_backtest_n_optimizing import sim_view as sim
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import live_presets as presets
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import session_view
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.tests._helpers import MINUTE
from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp import chart_settings_panel
from numora_quant._quant_core_visual._2_strategy import _sim_settings
from numora_quant._quant_core_visual._4_execution_n_paper_trade import _states as states
from numora_quant._quant_core_visual._4_execution_n_paper_trade import index as page
from numora_quant._quant_core_visual._4_execution_n_paper_trade._states import Execution_State
from numora_quant._quant_core_visual._4_execution_n_paper_trade.tests.test_execution_indicators import (  # noqa: F401
    recorded,
    sent,
    state,
)

CHART_JS = Path(__file__).resolve().parents[4] / "assets" / "numora_live_chart.js"


@pytest.fixture
def sets_file(tmp_path, monkeypatch):
    path = tmp_path / "settings" / "live_chart_sets.json"
    monkeypatch.setattr(presets, "DEFAULT_PATH", path)
    return path


def _session(obj):
    return obj._item(states.SESSION_KEY)


# ---------------------------------------------------------------------- dock: profil session
def test_dock_starts_with_every_profile_part_off_and_one_switch_installs_only_that_part(state):  # noqa: F811
    obj, _ = state
    obj._refresh(full=True)
    obj.toggle_dock()
    assert obj.Dock_Open and _session(obj) is None and obj.Badges == []
    assert all(obj.Profile[name] == "0" for name in (*sim.SESSION_PARTS, "open_line"))
    call, payload = sent(obj.set_profile_switch("open_line", True))
    params = _session(obj)["params"]
    assert call == "setData" and params["open_line"] is True and not sim.session_parts_on(params)
    assert payload["opens"] and payload["ranges"] == [] and obj.Badges == ["Open"]  # garis saja, tanpa profil
    for row in payload["opens"]:
        assert row["from"] < row["to"] and row["price"] > 0
    assert states.li.NO_MINUTE_NOTE not in str(obj.Legend)  # garis open tidak butuh candle 1 menit
    call, payload = sent(obj.set_profile_switch("vp", True))
    assert payload["ranges"] and payload["opens"] and obj.Badges == ["VP", "Open"]
    call, payload = sent(obj.set_profile_switch("open_line", False))
    assert payload["opens"] == [] and obj.Badges == ["VP"]
    obj.toggle_dock()
    assert not obj.Dock_Open


def test_open_lines_follow_the_tail_without_rebuilding_the_chart(state):  # noqa: F811
    obj, folder = state
    obj._refresh(full=True)
    obj.set_profile_switch("open_line", True)
    call, payload = sent(obj._refresh())
    assert call == "update" and "opens" not in payload  # belum ada candle dasar baru: warna dihitung chart sendiri
    lines = (folder / "base.jsonl").read_text().splitlines()
    last = json.loads(lines[-1])
    (folder / "base.jsonl").write_text(
        "\n".join([*lines, json.dumps({**last, "open_time": last["open_time"] + MINUTE})]) + "\n"
    )
    session_view.clear_cache()
    call, payload = sent(obj._refresh())
    assert call == "update" and payload["opens"]  # candle dasar baru (mis. session baru): garis dikirim ulang


def test_a_number_out_of_range_is_refused_with_a_message_and_the_chart_keeps_the_old_value(state):  # noqa: F811
    obj, _ = state
    obj._refresh(full=True)
    obj.set_profile_switch("vp", True)
    before, revision = dict(_session(obj)["params"]), obj.Profile_Rev
    assert obj.set_profile_number("va_percent", "500") is None
    assert obj.Profile_Error and obj.Profile_Rev == revision + 1 and _session(obj)["params"] == before
    assert (
        obj.set_profile_number("va_percent", str(before["va_percent"])) is None
    )  # tidak berubah: tidak digambar ulang
    call, _ = sent(obj.set_profile_number("va_percent", "60"))
    assert call == "setData" and _session(obj)["params"]["va_percent"] == 60 and obj.Profile_Error == ""
    assert obj.Profile["va_percent"] == "60"


# ---------------------------------------------------------------------- dock: CVD candle
def test_cvd_switch_draws_candles_in_their_own_pane_and_hides_without_removing(state):  # noqa: F811
    obj, _ = state
    obj._refresh(full=True)
    assert obj.set_cvd(False) is None and obj._item("cvd") is None  # mematikan yang belum ada: tidak ada apa-apa
    call, payload = sent(obj.set_cvd(True))
    (overlay,) = [row for row in payload["overlays"] if row.get("style") == "candle"]
    assert call == "setData" and overlay["pane"] >= 1 and obj.Cvd_On and obj.Badges == ["CVD"]
    for row in overlay["data"]:
        assert row["low"] <= min(row["open"], row["close"]) <= max(row["open"], row["close"]) <= row["high"]
    call, payload = sent(obj._refresh())  # ekor: candle CVD terakhir ikut bergerak
    tail = [row for row in payload["overlay_tail"] if row["id"] == overlay["id"]]
    assert call == "update" and tail and {"open", "high", "low", "close"} <= set(tail[0]["data"][-1])
    sent(obj.set_cvd_reset(False))
    assert obj._item("cvd")["params"]["reset"] is False and obj.Cvd_Reset is False
    call, payload = sent(obj.set_cvd(False))
    assert not obj.Cvd_On and obj._item("cvd")["visible"] is False and obj.Badges == []
    assert [row for row in payload["overlays"] if row.get("style") == "candle"] == []


# ---------------------------------------------------------------------- simpan di browser
def test_auto_save_remembers_switches_and_indicators_and_they_come_back_on_open(state):  # noqa: F811
    obj, _ = state
    obj._refresh(full=True)
    assert obj.Auto_Save == "True"
    obj.set_flag("Show_Volume", False)
    obj.set_value("Max_Bars", "150")
    obj.set_cvd(True)
    obj.set_profile_switch("open_line", True)
    saved = json.loads(obj.Saved_Chart)
    assert saved["Show_Volume"] is False and saved["Max_Bars"] == "150"
    assert [row["key"] for row in json.loads(obj.Saved_Indicators)] == ["cvd", "session"]

    other = Execution_State(_reflex_internal_init=True)
    other.Sessions, other.Session = ["sesi"], "sesi"
    other.Saved_Chart, other.Saved_Indicators = obj.Saved_Chart, obj.Saved_Indicators
    call, payload = sent(other.on_load())
    assert other.Show_Volume is False and other.Max_Bars == "150" and other.Cvd_On and other.Badges == ["Open", "CVD"]
    assert call == "setData" and payload["opens"]

    broken = Execution_State(_reflex_internal_init=True)
    broken.Sessions, broken.Session = ["sesi"], "sesi"
    broken.Saved_Chart = "{bukan json"
    broken.on_load()
    assert broken.Show_Volume is True  # simpanan rusak diabaikan, bawaan dipakai


def test_manual_save_and_reset_follow_the_research_pattern(state):  # noqa: F811
    obj, _ = state
    obj._refresh(full=True)
    obj.set_auto_save(False)
    assert obj.Auto_Save == "False" and obj.Save_Notice == ""
    obj.set_flag("Show_Volume", False)
    obj.set_cvd(True)
    assert obj.Saved_Chart == "" and obj.Saved_Indicators in ("", "[]")  # simpan otomatis mati: belum tersimpan
    obj.save_chart()
    assert json.loads(obj.Saved_Chart)["Show_Volume"] is False and "cvd" in obj.Saved_Indicators
    assert obj.Save_Notice == "Tersimpan di browser."
    obj.add("ema")
    call, payload = sent(obj.reset_chart())
    assert call == "setData" and obj.Show_Volume is True and obj.Saved_Chart == ""
    assert [item["key"] for item in obj._active] == ["ema"]  # Reset melepas profil session dan CVD saja
    assert [row["key"] for row in json.loads(obj.Saved_Indicators)] == ["ema"] and obj.Badges == []
    assert obj.Save_Notice == "Dikembalikan ke bawaan."
    obj.set_auto_save(True)
    assert obj.Auto_Save == "True" and obj.Saved_Chart and "menyala" in obj.Save_Notice


# ---------------------------------------------------------------------- simpanan bernama
def test_named_sets_save_load_and_delete_the_whole_chart(state, sets_file):  # noqa: F811
    obj, _ = state
    obj._refresh(full=True)
    obj.save_set()
    assert "Isi nama" in obj.Set_Error and not sets_file.exists()
    obj.set_flag("Show_Volume", False)
    obj.set_cvd(True)
    obj.set_profile_switch("open_line", True)
    obj.set_set_name("  pagi  ")
    obj.save_set()
    assert obj.Sets == ["pagi"] and obj.Set_Error == "" and obj.Set_Notice == "Simpanan 'pagi' tersimpan."
    assert sets_file.exists()

    sent(obj.reset_chart())
    assert obj.Show_Volume is True and obj._active == []
    call, payload = sent(obj.load_set("pagi"))
    assert call == "setData" and obj.Show_Volume is False and obj.Badges == ["Open", "CVD"]
    assert payload["opens"] and [row for row in payload["overlays"] if row.get("style") == "candle"]
    assert obj.Set_Notice == "Simpanan 'pagi' dimuat." and obj.Set_Name == "pagi"

    fresh = Execution_State(_reflex_internal_init=True)  # halaman dibuka lagi: daftar nama dibaca dari berkas
    fresh.Sessions, fresh.Session = ["sesi"], "sesi"
    fresh.on_load()
    assert fresh.Sets == ["pagi"]

    obj.delete_set("pagi")
    assert obj.Sets == [] and obj.Set_Notice == "Simpanan 'pagi' dihapus."
    assert obj.load_set("pagi") is None and "sudah tidak ada" in obj.Set_Error
    sets_file.write_text("bukan json", encoding="utf-8")
    obj.set_set_name("lain")
    obj.save_set()
    assert "tidak terbaca" in obj.Set_Error  # berkas rusak tidak ditimpa diam-diam
    assert sets_file.read_text(encoding="utf-8") == "bukan json"


# ---------------------------------------------------------------------- komponen
def test_chart_has_the_button_bar_chart_settings_row_and_ml_panel_above_it():
    obj = Execution_State(_reflex_internal_init=True)
    obj.toggle_ml()
    assert obj.ML_Open
    obj.set_general_tab("Simpan")
    obj.set_general_tab("tidak ada")
    assert obj.General_Tab == "Simpan"
    text = str(page._chart())
    for needle in (
        "data-numora-live-toolbar",
        "data-numora-live-settings",
        "data-numora-live-ml",
        "data-numora-live-chart-settings",
        "numora-live-ml-panel",
        "Indikator profil",
        "Indikator ML",
        "Setting chart",
        "Timeframe (menit)",
        "Zoom roda mouse",
    ):
        assert needle in text, needle
    assert text.index("data-numora-live-toolbar") < text.index("data-numora-live-chart-settings")


def test_dock_has_six_cards_like_research_and_a_save_tab():
    cards = [
        page._footprint_card,
        page._tpo_card,
        page._volume_card,
        page._delta_card,
        page._cvd_card,
        page._general_card,
    ]
    dock = str(page.settings_dock())
    assert "numora-live-settings-dock" in dock and "Indikator profil chart live" in dock
    for card in cards:
        assert str(card()) in dock  # tepat enam kartu, tidak lebih (aturan maks 6 kartu)
    assert states.GENERAL_TABS == ["Level", "Simpan"]  # tab Harian (profil harian bawaan) dihapus 3 Jan 2027
    general = str(page._general_card())
    assert "Profil harian" not in general and "Tick per baris" not in general
    cvd = str(page._cvd_card())
    assert "Tampilkan CVD" in cvd and "candle" in cvd
    assert "Garis open session" in str(page._general_card())
    save = str(page._save_tab())
    for needle in ("Simpan otomatis", "Simpan", "Reset", "data-numora-live-sets"):
        assert needle in save


def test_the_button_is_named_indikator_profil_on_research_and_simulasi_too():
    research = Path(chart_settings_panel.__file__).read_text(encoding="utf-8")
    assert 'f"Indikator profil {label}"' in research and "Indikator profil {_TITLES[prefix]}" in research
    sim_dock = Path(_sim_settings.__file__).read_text(encoding="utf-8")
    assert '"Indikator profil"' in sim_dock and "Indikator profil chart simulasi" in sim_dock
    assert "Garis open session" in sim_dock


# ---------------------------------------------------------------------- JavaScript
def test_chart_script_draws_cvd_candles_and_dashed_open_lines():
    code = CHART_JS.read_text(encoding="utf-8")
    for needle in ("opensPrimitive", 'style === "candle"', "openLineColor", "setLineDash([6, 4])", "toOpens"):
        assert needle in code, needle


@pytest.mark.skipif(shutil.which("node") is None, reason="node tidak terpasang")
def test_open_line_is_green_at_or_above_the_session_open_and_red_below():
    candles = [{"time": 10, "close": 1}, {"time": 20, "close": 2}, {"time": 30, "close": 3}]
    script = (
        "global.window = {}; global.document = {};"
        f"require({json.dumps(str(CHART_JS))});"
        "const N = window.NumoraLive;"
        f"const candles = {json.dumps(candles)};"
        "const last = [5, 10, 11, 25, 30, 99].map(t => { const c = N.lastCandleBefore(candles, t); "
        "return c ? c.close : null; });"
        "console.log(JSON.stringify({above: N.openLineColor(101, 100), same: N.openLineColor(100, 100), "
        "below: N.openLineColor(99.9, 100), last: last}));"
    )
    done = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60, check=True)
    out = json.loads(done.stdout)
    assert out["above"] == out["same"] != out["below"]
    # Penutupan session = candle terakhir SEBELUM akhir session (candle awal session berikutnya tidak ikut).
    assert out["last"] == [None, None, 1, 2, 2, 3]


# ---------------------------------------------------------------------- jarak antar session, gaya footprint, developing
def test_live_dock_has_the_same_profile_controls_as_the_simulasi_dock():
    footprint, volume, general = str(page._footprint_card()), str(page._volume_card()), str(page._general_card())
    sim_footprint, sim_volume, sim_general = (
        str(_sim_settings._footprint()),
        str(_sim_settings._volume()),
        str(_sim_settings._general()),
    )
    for needle in ("Show Session", "Statis", "Dinamis", "Gaya"):
        assert needle in footprint and needle in sim_footprint, needle
    for needle in ("Developing Bull", "Developing Bear"):
        assert needle in volume and needle in sim_volume, needle
    for needle in ("Tata letak profil", "Menyatu", "Berjarak", "Lebar jarak (candle)"):
        assert needle in general and needle in sim_general, needle
    # Posisi tiap bagian di mode Berjarak (permintaan pemilik 3 Jan 2027): pilihan Awal atau Akhir session.
    for needle in ("Volume Profile + Delta", "Footprint session", "Awal", "Akhir", "data-numora-gap-positions"):
        assert needle in general and needle in sim_general, needle
    assert "arah candle 1 menit" in footprint  # batasan footprint session di chart live ditulis


def test_gap_and_footprint_style_reach_the_live_chart_and_default_to_the_old_look(state):  # noqa: F811
    obj, _ = state
    call, payload = sent(obj._refresh(full=True))
    assert payload["options"]["session_gap"] == 0 and payload["options"]["footprint_dynamic"] is False
    call, payload = sent(obj.set_profile_switch("vp", True))
    assert payload["options"]["session_gap"] == 0 and all("gap" not in row["show"] for row in payload["ranges"])
    call, payload = sent(obj.set_profile_choice("gap", "Berjarak"))
    assert call == "setData" and payload["keep_view"] is True  # chart dibangun ulang, layar dipertahankan
    assert payload["options"]["session_gap"] == 12 and payload["ranges"]
    assert all(row["show"]["gap"] == 12 and row["show"]["gap_start"] == ["lanes"] for row in payload["ranges"])
    assert all(row["show"]["gap_end"] == [] for row in payload["ranges"])
    assert (payload["options"]["session_gap_start"], payload["options"]["session_gap_end"]) == (12, 0)
    call, payload = sent(obj.set_profile_number("gap_bars", "20"))
    assert payload["options"]["session_gap"] == 20 and obj.Profile["gap_bars"] == "20"
    call, payload = sent(obj.set_profile_switch("fp_session", True))
    assert all((row["show"]["gap_start"], row["show"]["gap_end"]) == (["lanes"], ["fp"]) for row in payload["ranges"])
    assert (payload["options"]["session_gap_start"], payload["options"]["session_gap_end"]) == (20, 40)
    call, payload = sent(obj.set_profile_choice("gap_lanes_end", "Akhir"))
    assert call == "setData" and obj.Profile["gap_lanes_end"] == "1"
    assert all((row["show"]["gap_start"], row["show"]["gap_end"]) == ([], ["fp", "lanes"]) for row in payload["ranges"])
    assert (payload["options"]["session_gap_start"], payload["options"]["session_gap_end"]) == (0, 60)
    call, payload = sent(obj.set_profile_choice("gap_fp_end", "Awal"))
    assert all((row["show"]["gap_start"], row["show"]["gap_end"]) == (["fp"], ["lanes"]) for row in payload["ranges"])
    sent(obj.set_profile_choice("gap_fp_end", "Akhir"))
    sent(obj.set_profile_choice("gap_lanes_end", "Awal"))
    assert any(row.get("fp_session") for row in payload["ranges"]) and "FP session" in obj.Badges
    call, payload = sent(obj.set_profile_choice("fp_dynamic", "Dinamis"))
    assert payload["options"]["footprint_dynamic"] is True
    assert all(row["show"]["fp_dynamic"] is True for row in payload["ranges"])
    call, payload = sent(obj.set_profile_choice("gap", "Menyatu"))
    assert payload["options"]["session_gap"] == 0 and all("gap" not in row["show"] for row in payload["ranges"])
    assert obj.set_profile_choice("gap", "entah") is None


def test_live_developing_bull_and_bear_lines_are_sent_with_the_session_profile(state):  # noqa: F811
    obj, _ = state
    obj._refresh(full=True)
    sent(obj.set_profile_switch("vp", True))
    call, payload = sent(obj.set_profile_switch("dev_vp_bull", True))
    names = {name for row in payload["ranges"] for name in row.get("dev", {})}
    assert {"vpbull_poc", "vpbull_vah", "vpbull_val"} <= names and not {"vpbear_poc"} & names
    call, payload = sent(obj.set_profile_switch("dev_vp_bear", True))
    names = {name for row in payload["ranges"] for name in row.get("dev", {})}
    assert {"vpbear_poc", "vpbear_vah", "vpbear_val"} <= names


def test_chart_script_knows_gaps_dynamic_footprints_and_side_lines():
    code = CHART_JS.read_text(encoding="utf-8")
    needles = ("withGaps", "gapSlots", "gapArea", "tickMarkFormatter: gapTick", "fp_dynamic", "footprint_dynamic")
    assert 'rightOffset: rightRoom(gapCount(options.session_gap) ? gapZone(options, "end") : 0)' in code
    assert "var GAP_SHARE = { fp: 2 };" in code  # pembagian lebar yang sama dengan ci.GAP_SHARE (bawaan 1)
    for needle in ("gap_start", "gap_end", "gapStart", "gapEnd", 'mode === "front"', "pinned"):
        assert needle in code, needle
    for needle in needles:
        assert needle in code, needle
    for needle in ("vpbull_poc", "vpbull_vah", "vpbull_val", "vpbear_poc", "vpbear_vah", "vpbear_val"):
        assert f'["{needle}"' in code, needle


@pytest.mark.skipif(shutil.which("node") is None, reason="node tidak terpasang")
def test_gaps_are_empty_slots_between_sessions_and_never_after_the_last_candle():
    day, tz = 86400, 8 * 3600  # waktu chart = UTC + 8 jam; session berganti tiap 00.00 UTC = 08.00 WITA
    times = [tz + day - 7200, tz + day - 3600, tz + day, tz + day + 3600, tz + 2 * day]
    candles = [{"time": time, "close": index} for index, time in enumerate(times)]
    script = (
        "global.window = {}; global.document = {};"
        f"require({json.dumps(str(CHART_JS))});"
        "const N = window.NumoraLive;"
        f"const candles = {json.dumps(candles)};"
        f"const spaced = N.withGaps(candles, 3, {tz});"
        f"const again = N.withGaps(spaced, 3, {tz});"
        f"const wider = N.withGaps(spaced, 5, {tz});"
        f"const back = N.withGaps(spaced, 0, {tz});"
        f"const huge = N.withGaps(candles, 1000, {tz});"
        "const before = N.lastCandleBefore(spaced, candles[2].time);"
        "console.log(JSON.stringify({spaced: spaced, same: JSON.stringify(again) === JSON.stringify(spaced), "
        "wider: wider.length, back: back, huge: huge.length, before: before, "
        f"sessions: candles.map(c => N.sessionOf(c.time, {tz})), "
        "slots: N.gapSlots(100, 120, ['lanes', 'tpo', 'fp']), one: N.gapSlots(100, 120, ['fp']), "
        "none: N.gapSlots(100, 120, []), ticks: [N.gapTick(candles[0].time), N.gapTick(candles[1].time + 2)], "
        "room: [N.rightRoom(0), N.rightRoom(undefined), N.rightRoom(3), N.rightRoom(12), N.rightRoom(50)]}));"
    )
    done = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60, check=True)
    out = json.loads(done.stdout)
    assert out["sessions"] == [0, 0, 1, 1, 2]
    shape = [("gap" if row.get("gap") else "bar", row["time"]) for row in out["spaced"]]
    assert shape == [
        ("bar", times[0]),
        ("bar", times[1]),
        *[("gap", times[1] + step) for step in (1, 2, 3)],  # sesudah candle terakhir session pertama
        ("bar", times[2]),
        ("bar", times[3]),
        *[("gap", times[3] + step) for step in (1, 2, 3)],
        ("bar", times[4]),  # candle terakhir: tidak ada slot kosong sesudahnya (seri diperbarui di ujungnya)
    ]
    assert [row["time"] for row in out["spaced"]] == sorted({row["time"] for row in out["spaced"]})  # urut, unik
    assert out["same"] and out["wider"] == 5 + 2 * 5 and out["back"] == candles  # aman diulang, bisa dimatikan
    assert out["huge"] == 5 + 2 * 59  # paling banyak 59 slot: waktunya detik 1-59, di bawah satu menit
    assert out["before"] == candles[1]  # slot kosong bukan candle: penutupan session = candle asli terakhir
    slots = out["slots"]
    assert (slots["left"], slots["right"]) == (100, 220)
    lefts = [slots[name]["left"] for name in ("lanes", "tpo", "fp")]
    assert lefts == sorted(lefts) and all(100 <= slots[name]["left"] for name in ("lanes", "tpo", "fp"))
    for name, after in zip(("lanes", "tpo", "fp"), (130, 160, 220), strict=True):
        assert slots[name]["left"] + slots[name]["width"] <= after  # petak tidak saling menimpa
    assert slots["fp"]["width"] > 1.9 * slots["tpo"]["width"]  # tabel footprint berisi angka: dua bagian
    assert slots["lanes"]["width"] == pytest.approx(slots["tpo"]["width"])
    assert out["one"]["fp"]["width"] > slots["fp"]["width"] and set(out["none"]) == {"left", "right"}
    assert out["ticks"] == [None, ""]  # candle asli: label bawaan; slot kosong: tanpa label
    # Ruang kosong di kanan candle terakhir: bawaan 6 candle, atau cukup untuk profil session terakhir. Dipakai
    # juga oleh tombol "Tampilkan semua" dan "Ke candle terakhir" (rightOffset), jadi profilnya tidak terpotong.
    assert out["room"] == [6, 6, 6, 12.5, 50.5]


@pytest.mark.skipif(shutil.which("node") is None, reason="node tidak terpasang")
def test_gaps_have_a_start_room_and_an_end_room_and_shrink_together_on_one_minute_candles():
    day, tz = 86400, 8 * 3600
    times = [tz + day - 3600, tz + day, tz + day + 3600, tz + 2 * day]
    candles = [{"time": time, "close": index} for index, time in enumerate(times)]
    minute = [{"time": tz + day - 60, "close": 1}, {"time": tz + day, "close": 2}]  # timeframe 1 menit
    script = (
        "global.window = {}; global.document = {};"
        f"require({json.dumps(str(CHART_JS))});"
        "const N = window.NumoraLive;"
        f"const candles = {json.dumps(candles)}; const minute = {json.dumps(minute)};"
        f"const both = N.withGaps(candles, {{start: 2, end: 3}}, {tz});"
        f"const again = N.withGaps(both, {{start: 2, end: 3}}, {tz});"
        f"const startOnly = N.withGaps(candles, {{start: 2, end: 0}}, {tz});"
        f"const tight = N.withGaps(minute, {{start: 60, end: 120}}, {tz});"
        f"const wide = N.withGaps(candles, {{start: 130, end: 0}}, {tz});"
        "console.log(JSON.stringify({both: both, same: JSON.stringify(again) === JSON.stringify(both), "
        f"startOnly: startOnly, tight: tight, back: N.withGaps(both, 0, {tz}), "
        "wideLabels: wide.filter(r => r.gap && N.gapTick(r.time) !== '').length, "
        "wideGaps: wide.filter(r => r.gap).length, "
        "fake: [N.fakeTimes(118, 1, 4), N.fakeTimes(122, -1, 4)]}));"
    )
    done = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60, check=True)
    out = json.loads(done.stdout)
    shape = [(row.get("side", "bar"), row["time"]) for row in out["both"]]
    assert shape == [
        ("start", times[0] - 2),  # candle pertama chart juga diberi ruang awal
        ("start", times[0] - 1),
        ("bar", times[0]),
        *[("end", times[0] + step) for step in (1, 2, 3)],  # ruang akhir session lama ...
        ("start", times[1] - 2),  # ... lalu ruang awal session baru
        ("start", times[1] - 1),
        ("bar", times[1]),
        ("bar", times[2]),
        *[("end", times[2] + step) for step in (1, 2, 3)],
        ("start", times[3] - 2),
        ("start", times[3] - 1),
        ("bar", times[3]),  # candle terakhir: tidak ada ruang akhir (memakai ruang kosong di kanan chart)
    ]
    for rows in (out["both"], out["startOnly"], out["tight"]):
        assert [row["time"] for row in rows] == sorted({row["time"] for row in rows})  # urut dan unik
    assert out["same"] and out["back"] == candles
    assert [row.get("side", "bar") for row in out["startOnly"]].count("end") == 0
    # Timeframe 1 menit: di antara dua candle hanya muat 59 slot, jadi ruang akhir dan awal dikecilkan sebanding.
    sides = [row.get("side", "bar") for row in out["tight"]]
    between = sides[sides.index("bar") + 1 : len(sides) - 1]
    assert len(between) == 59 and between.count("end") == 39 and between.count("start") == 20
    assert between == ["end"] * 39 + ["start"] * 20
    # Waktu palsu melewati kelipatan 60 detik, jadi sumbu waktu tidak memberi label pada slot kosong.
    assert out["fake"] == [[118, 119, 121, 122], [122, 121, 119, 118]]
    assert out["wideGaps"] == 3 * 130 and out["wideLabels"] == 0


@pytest.mark.skipif(shutil.which("node") is None, reason="node tidak terpasang")
def test_old_candles_are_trimmed_by_real_candles_only_so_gap_slots_never_push_candles_out():
    """Slot kosong mode Berjarak bukan candle. Dulu ikut dihitung: 361 candle + slot kosong melewati batas 550,
    45 candle asli terbuang, dan seretan profil rentang di session terakhir terbaca nol lebar (uji browser 3 Jan)."""
    script = (
        "global.window = {}; global.document = {};"
        f"require({json.dumps(str(CHART_JS))});"
        "const N = window.NumoraLive;"
        "const bars = (n, from) => Array.from({length: n}, (_, i) => ({time: from + i * 900}));"
        "const gaps = (n, from) => Array.from({length: n}, (_, i) => ({time: from + i, gap: true, side: 'start'}));"
        "const mixed = [...gaps(24, 1), ...bars(300, 900), ...gaps(168, 400001), ...bars(61, 500400)];"
        "const long = [...gaps(24, 1), ...bars(40, 900), ...gaps(48, 40001), ...bars(520, 90000)];"
        "console.log(JSON.stringify({mixed: N.trimCount(mixed, 500), plain: N.trimCount(bars(550, 900), 500), "
        "over: N.trimCount(bars(551, 900), 500), long: N.trimCount(long, 500), none: N.trimCount(mixed, 0)}));"
    )
    done = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60, check=True)
    out = json.loads(done.stdout)
    assert out["mixed"] == 0  # 361 candle asli + 192 slot kosong: belum lewat 550 candle, tidak ada yang dibuang
    assert out["plain"] == 0 and out["over"] == 51 and out["none"] == 0
    assert out["long"] == 24 + 40 + 48 + 20  # 560 candle asli: 60 tertua dibuang beserta slot kosong di depannya
