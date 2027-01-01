"""Keadaan halaman Trade Evaluation tanpa server: pilih sumber, saring, impor, hapus. Semua folder sementara."""

import asyncio
import re

import plotly.graph_objects as go
import pytest

from numora_quant._quant_core_calculation._5_evaluation import view as ev
from numora_quant._quant_core_calculation._5_evaluation.tests._helpers import (
    T0,
    WEB_CSV,
    bars,
    make_session,
    trade,
    write_lines,
)
from numora_quant._quant_core_visual._2_strategy._risk_charts import PLOT_CONFIG
from numora_quant._quant_core_visual._5_evaluation import _states as states
from numora_quant._quant_core_visual._5_evaluation._states import ALL, Evaluation_State


class Upload:
    def __init__(self, name: str, data: bytes) -> None:
        self.name, self._data = name, data

    async def read(self) -> bytes:
        return self._data


@pytest.fixture
def state(tmp_path, monkeypatch):
    live = tmp_path / "live"
    make_session(live, "s1", [trade(0, 10.0, r=1.0), trade(30, -5.0, r=-0.5, side="SHORT")])
    monkeypatch.setattr(states, "RUNTIME_DIR", live)
    monkeypatch.setattr(states, "REAL_DIR", tmp_path / "real")
    obj = Evaluation_State(_reflex_internal_init=True)
    obj.on_load()
    return obj


def test_opening_the_page_shows_the_newest_session(state):
    assert state.Source == ev.SOURCE_SESSION and state.Sessions == ["s1"] and state.Session == "s1"
    assert state.Ready and state.Error == "" and len(state.Trades) == 2 and state.Has_R and not state.Is_Real
    assert state.Lines[0].startswith("2 trade selesai") and state.Has_Curve
    assert isinstance(state.Figure, go.Figure) and len(state.Figure.data) == 2
    assert PLOT_CONFIG["scrollZoom"] is False
    assert [row["label"] for row in state.Break_Rows] == ["Senin", "Selasa"] and "08.00 WITA" in state.Break_Guide


def test_filters_and_sub_tabs_change_what_is_shown(state):
    state.set_field("side", "SHORT")
    assert len(state.Trades) == 1 and state.Side_Value == "SHORT"
    state.set_field("side", ALL)
    assert len(state.Trades) == 2 and state.Side_Value == ALL and state.Symbol_Value == ALL
    state.set_field("start", "2026-11-03")
    assert len(state.Trades) == 1
    state.set_field("bukan_isian", "x")
    state.reset_filter()
    assert len(state.Trades) == 2 and state.Form["start"] == "" and state.Rev == 1
    state.set_break_tab("Sisi")
    assert [row["label"] for row in state.Break_Rows] == ["LONG", "SHORT"]
    state.set_break_tab("tidak ada")
    assert state.Break_Tab == "Sisi"


def test_import_switches_to_the_real_account_and_delete_removes_the_file(state):
    asyncio.run(state.import_upload([Upload("Riwayat Trade.csv", WEB_CSV.encode())]))
    assert state.Source == ev.SOURCE_REAL and state.Is_Real and state.Import == "Riwayat_Trade"
    assert "5 isian terbaca" in state.Import_Note and state.Import_Error == ""
    assert state.Ready and len(state.Trades) == 2 and not state.Has_R
    state.set_field("capital", "1000")
    assert any("dari modal awal 1.000,00" in row["value"] for row in state.Summary)
    state.set_source(ev.SOURCE_SESSION)
    assert state.Session == "s1" and len(state.Trades) == 2 and state.Has_R
    state.set_source("sumber lain")
    assert state.Source == ev.SOURCE_SESSION
    state.set_source(ev.SOURCE_REAL)
    state.delete_import()
    assert state.Imports == [] and state.Import == "" and not state.Ready and "Belum ada berkas" in state.Error
    assert "dihapus" in state.Import_Note


def test_a_bad_upload_is_reported_and_nothing_changes(state):
    asyncio.run(state.import_upload([Upload("salah.csv", b"tanggal,harga\n1,2\n")]))
    assert "Kolom wajib tidak ditemukan" in state.Import_Error and state.Import_Note == ""
    assert state.Source == ev.SOURCE_SESSION and state.Imports == [] and len(state.Trades) == 2
    asyncio.run(state.import_upload([]))
    assert state.Import_Error == ""


# ---------------------------------------------------------------------- snapshot
def _script(event) -> str:
    """Isi JavaScript dari kejadian `rx.call_script`."""
    return str(event.args[0][1]) if hasattr(event, "args") else str(event)


@pytest.fixture
def charted(tmp_path, monkeypatch):
    live = tmp_path / "live"
    rows = [trade(2, 10.0, r=1.0), trade(30, -5.0, r=-0.5, side="SHORT"), trade(50, 4.0, r=0.4)]
    folder = make_session(live, "s1", rows)
    write_lines(folder / "bars.jsonl", bars(T0, 4 * 96, 15 * 60_000))
    monkeypatch.setattr(states, "RUNTIME_DIR", live)
    monkeypatch.setattr(states, "REAL_DIR", tmp_path / "real")
    monkeypatch.setattr(states, "DATA_DIR", str(tmp_path / "store"))
    obj = Evaluation_State(_reflex_internal_init=True)
    return obj, obj.on_load()


def test_opening_the_page_draws_the_newest_trade(charted):
    state, event = charted
    assert state.Snap_Ready and state.Snap_Error == "" and state.Snap_No == 3 and state.Snap_Total == 3
    assert state.Snap_Text == "3" and state.Snap_Pick == "3" and state.Snap_TF == "15" and not state.Wheel
    assert [row["label"] for row in state.Snap_Head][:5] == ["Trade", "Masuk", "Keluar", "Stop loss", "Take profit"]
    script = _script(event)
    assert states.CHART_ID in script and "NumoraLive.setData" in script and "79000.0" in script


def test_stepping_picking_and_typing_choose_the_trade(charted):
    state, _ = charted
    assert state.snap_step(-1) is not None and state.Snap_No == 2
    state.snap_step(-5)
    assert state.Snap_No == 1
    state.snap_step(99)
    assert state.Snap_No == 3
    events = state.snap_pick("2")
    assert state.Snap_No == 2 and len(events) == 2 and "scrollIntoView" in _script(events[1])
    assert state.snap_pick("bukan angka") is None and state.Snap_No == 2
    state.set_snap_text("Snap_Text", "1")
    state.set_snap_text("Source", "x")
    assert state.snap_go() is not None and state.Snap_No == 1 and state.Source == ev.SOURCE_SESSION
    state.set_snap_text("Snap_Text", "satu")
    assert state.snap_go() is None and "angka bulat" in state.Snap_Error and state.Snap_No == 1


def test_timeframe_and_wheel_are_free_settings(charted):
    state, _ = charted
    state.set_snap_text("Snap_TF", "60")
    assert state.snap_go() is not None and state.Snap_TF == "60" and "24 candle 60 menit" in str(state.Snap_Head)
    state.snap_step(1)
    assert state.Snap_TF == "60"  # timeframe pilihan ikut ke trade berikutnya
    state.set_snap_text("Snap_TF", "7")  # bukan kelipatan 15 dan sesi tidak menyimpan candle dasar
    assert state.snap_go() is None and not state.Snap_Ready and "base.jsonl" in state.Snap_Error
    state.set_snap_text("Snap_TF", "0")
    assert state.snap_go() is None and "1 sampai 1440" in state.Snap_Error
    assert state.snap_auto() is not None and state.Snap_Ready and state.Snap_TF == "15"
    event = state.set_wheel(True)
    assert state.Wheel and re.search(r"wheel\W+true", _script(event))


def test_filter_goes_back_to_the_newest_trade_and_sources_without_candles_say_so(charted):
    state, _ = charted
    state.snap_pick("1")
    state.set_field("side", "LONG")
    assert state.Snap_Total == 2 and state.Snap_No == 2 and state.Snap_Ready
    state.set_field("start", "2030-01-01")
    assert not state.Snap_Ready and state.Snap_Total == 0 and state.Snap_Error == "" and state.Snap_Pick == ""
    state.reset_filter()
    asyncio.run(state.import_upload([Upload("Riwayat Trade.csv", WEB_CSV.encode())]))
    assert state.Is_Real and not state.Snap_Ready and "holdout" in state.Snap_Error and state.Snap_Total == 2


def test_chart_that_never_answers_is_reported(charted):
    state, _ = charted
    state.chart_ack("ok")
    assert state.Snap_Error == ""
    state.chart_ack("need_full")
    assert "belum siap" in state.Snap_Error
