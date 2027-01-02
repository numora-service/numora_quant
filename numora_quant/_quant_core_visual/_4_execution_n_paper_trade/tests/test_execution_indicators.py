"""Tombol Indikator di chart live Execution: state, kiriman ke chart, dan susunan. Tanpa server dan tanpa jaringan."""

import json
import re
import shutil

import pytest

from numora_quant._quant_core_calculation._4_execution_n_paper_trade import live_profile as lp
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import session_view as sv
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import watch as wt
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.cli import main
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.tests._helpers import MINUTE, T0, FakeClock
from numora_quant._quant_core_visual._4_execution_n_paper_trade import _states as states
from numora_quant._quant_core_visual._4_execution_n_paper_trade import index as page
from numora_quant._quant_core_visual._4_execution_n_paper_trade._states import CHART_ID, Execution_State


@pytest.fixture(scope="module")
def recorded(tmp_path_factory):
    root = tmp_path_factory.mktemp("rekam")
    argv = ["--mode", "demo", "--strategy", "random_entry", "--tf", "5", "--param", "probability=0.6"]
    argv += ["--speed", "1e9", "--demo-bars", "600", "--session", "asal", "--runtime-dir", str(root)]
    lines: list[str] = []
    assert main(argv, out=lines.append, clock=FakeClock(T0 + int(100.5 * MINUTE))) == 0, lines
    return root / "asal"


@pytest.fixture
def state(recorded, tmp_path, monkeypatch):
    sv.clear_cache()
    lp.clear_cache()
    root = tmp_path / "live"
    shutil.copytree(recorded, root / "sesi")
    monkeypatch.setattr(states, "DEFAULT_RUNTIME_DIR", root)
    monkeypatch.setattr(wt, "status", lambda runtime_dir, session: {"running": False, "pid": None, "log": ""})
    monkeypatch.setattr(states.rx, "call_script", lambda script, callback=None: script)  # skripnya yang diperiksa
    obj = Execution_State(_reflex_internal_init=True)
    obj.Sessions, obj.Session = ["sesi"], "sesi"
    yield obj, root / "sesi"
    sv.clear_cache()
    lp.clear_cache()


def sent(script):
    """Nama panggilan (`setData` atau `update`) dan isi kiriman dari skrip yang dikirim ke chart."""
    call = re.search(r"NumoraLive\.(setData|update)\(" + re.escape(json.dumps(CHART_ID)) + ", ", script)
    assert call, script[:200]
    payload, _ = json.JSONDecoder().raw_decode(script[call.end() :])
    return call.group(1), payload


def test_adding_an_indicator_rebuilds_the_chart_once_then_only_tails_follow(state):
    obj, folder = state
    call, payload = sent(obj._refresh(full=True))
    # lapis profil rentang selalu terpasang (alat seret butuh lapis ini); isinya kosong sampai ada profil
    assert call == "setData" and payload["overlays"] == [] and payload["options"]["ranges"] is True
    assert payload["ranges"] == [] and payload["profiles"] == []
    assert obj.Chart_Height == f"{states.CHART_HEIGHT}px"

    call, payload = sent(obj.add("ema"))
    assert call == "setData" and payload["keep_view"] is True
    assert [row["id"] for row in payload["overlays"]] == ["i1-0"]
    assert len(payload["overlays"][0]["data"]) == len(payload["candles"])
    assert [row["title"] for row in obj.Legend] == ["EMA 20"] and obj.Edit_Id == "i1"  # panel setting langsung buka
    assert obj.Edit["use"] and obj.Edit["read"] and obj.Edit["limits"]  # kegunaan, cara baca, batasan ikut tampil
    assert json.loads(obj.Saved_Indicators) == [{"key": "ema", "params": {"period": 20}, "visible": True}]

    call, payload = sent(obj._refresh())  # detik berikutnya: hanya ekor candle dan ekor garis
    assert call == "update" and "overlays" not in payload
    (tail,) = payload["overlay_tail"]
    assert tail["id"] == "i1-0" and len(tail["data"]) == states.TAIL_BARS + 1
    assert tail["data"][-1]["time"] == payload["candles"][-1]["time"]


def test_own_pane_indicator_sits_below_equity_and_delta_and_makes_the_chart_taller(state):
    obj, folder = state
    obj._refresh(full=True)
    call, payload = sent(obj.add("rsi"))
    assert payload["overlays"][0]["pane"] == 3  # panel 1 ekuitas, panel 2 volume delta
    assert obj.Chart_Height == f"{states.CHART_HEIGHT + states.INDICATOR_PANE_HEIGHT}px"
    call, payload = sent(obj.set_flag("Show_Equity", False))
    assert call == "setData" and payload["overlays"][0]["pane"] == 2
    sent(obj.remove("i1"))
    assert obj.Legend == [] and obj.Chart_Height == f"{states.CHART_HEIGHT}px"
    assert json.loads(obj.Saved_Indicators) == []


def test_session_profile_is_sent_in_full_then_again_only_when_a_base_candle_arrives(state):
    obj, folder = state
    obj._refresh(full=True)
    call, payload = sent(obj.add("session"))
    assert call == "setData" and payload["options"]["ranges"] is True and payload["ranges"]
    assert obj.Legend[0]["problem"] == "0"
    call, payload = sent(obj._refresh())
    assert call == "update" and "ranges" not in payload  # belum ada candle dasar baru
    lines = (folder / "base.jsonl").read_text().splitlines()
    last = json.loads(lines[-1])
    (folder / "base.jsonl").write_text(
        "\n".join([*lines, json.dumps({**last, "open_time": last["open_time"] + MINUTE})]) + "\n"
    )
    sv.clear_cache()
    call, payload = sent(obj._refresh())
    assert call == "update" and payload["ranges"]  # profil session dikirim ulang tanpa membangun ulang chart


def test_hide_edit_reset_and_bad_numbers(state):
    obj, folder = state
    obj._refresh(full=True)
    obj.add("ema")
    call, payload = sent(obj.toggle("i1"))
    assert call == "setData" and payload["overlays"] == [] and obj.Legend[0]["visible"] == "0"
    obj.toggle("i1")
    obj.set_field("period", "55")
    call, payload = sent(obj.apply_edit())
    assert call == "setData" and obj.Legend[0]["title"] == "EMA 55"
    assert json.loads(obj.Saved_Indicators)[0]["params"] == {"period": 55}
    obj.set_field("period", "nol")
    assert obj.apply_edit() is None and obj.Edit_Error and obj.Legend[0]["title"] == "EMA 55"
    obj.reset_edit()
    assert obj.Legend[0]["title"] == "EMA 20"
    obj.edit("i1")
    assert obj.Edit_Id == ""  # klik gerigi lagi menutup panel
    obj.toggle_legend()
    assert obj.Legend_Open is False


def test_unavailable_and_single_use_indicators_are_refused_with_a_message(state):
    obj, folder = state
    obj._refresh(full=True)
    assert obj.add("gex") is None and "tidak tersedia" in obj.Indicator_Error
    assert obj.add("strategy") is None and obj._active == []
    obj.add("session")
    assert obj.add("session") is None and "sudah terpasang" in obj.Indicator_Error
    obj.set_picker(True)
    keys = {row["key"]: row for row in obj.Listing}
    assert (
        "gex" not in keys and "volume" not in keys and keys["session"]["taken"] == "1" and keys["ema"]["taken"] == "0"
    )
    obj.set_search("rsi")
    assert obj.Listing and all("rsi" in f"{row['name']} {row['use']} {row['group']}".lower() for row in obj.Listing)


def test_saved_list_comes_back_when_the_page_opens_and_a_broken_one_is_ignored(state):
    obj, folder = state
    obj.Saved_Indicators = json.dumps([{"key": "ema", "params": {"period": 34}}, {"key": "gex"}])
    call, payload = sent(obj.on_load())
    assert call == "setData" and [row["title"] for row in obj.Legend] == ["EMA 34"]
    other = Execution_State(_reflex_internal_init=True)
    other.Sessions, other.Session = ["sesi"], "sesi"
    other.Saved_Indicators = "{bukan json"
    call, payload = sent(other.on_load())
    assert other._active == [] and payload["overlays"] == []


def test_a_failing_indicator_run_leaves_the_candles_alone(state, monkeypatch):
    obj, folder = state
    obj._refresh(full=True)
    obj.add("ema")

    def broken(*args, **kwargs):
        raise RuntimeError("rusak")

    monkeypatch.setattr(states.li, "draw", broken)
    call, payload = sent(obj._refresh(full=True))
    assert call == "setData" and payload["candles"] and payload["overlays"] == []
    assert "Indikator tidak bisa dihitung" in obj.Indicator_Error


def test_page_builds_with_the_indicator_button_legend_and_settings_panel():
    text = str(page._chart())
    for needle in ("Indikator", "data-numora-live-indicators", f"{CHART_ID}-v-", f"{CHART_ID}-settings"):
        assert needle in text
    for needle in ("Kegunaan", "Cara baca", "Batasan", "bukan pengujian"):
        assert needle in text
