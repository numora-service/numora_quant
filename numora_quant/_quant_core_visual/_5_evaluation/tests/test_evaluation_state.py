"""Keadaan halaman Trade Evaluation tanpa server: pilih sumber, saring, impor, hapus. Semua folder sementara."""

import asyncio

import plotly.graph_objects as go
import pytest

from numora_quant._quant_core_calculation._5_evaluation import view as ev
from numora_quant._quant_core_calculation._5_evaluation.tests._helpers import WEB_CSV, make_session, trade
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
