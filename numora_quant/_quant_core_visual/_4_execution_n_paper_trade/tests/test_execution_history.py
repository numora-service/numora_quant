"""Chart live Execution: profil harian bawaan dihapus, profil rentang (seret), dan mode Riwayat (navigator tanggal).

Tanpa server, tanpa jaringan. Candle 1 menit untuk mode Riwayat ditulis ke tmp_path, tidak ke research/ atau runtime/.
"""

import asyncio
import json
from types import SimpleNamespace

import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io.kline_store import rows_to_frame, write_klines
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import sim_view as sim
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.tests._helpers import (
    HOUR,
    MINUTE,
    T0,
    random_bars,
    raw_klines,
)
from numora_quant._quant_core_visual._4_execution_n_paper_trade import _states as states
from numora_quant._quant_core_visual._4_execution_n_paper_trade import index as page
from numora_quant._quant_core_visual._4_execution_n_paper_trade._states import CHART_ID, Execution_State
from numora_quant._quant_core_visual._4_execution_n_paper_trade.tests.test_execution_indicators import (  # noqa: F401
    recorded,
    sent,
    state,
)

DAY5 = "2024-01-05T08:00:00+08:00"


@pytest.fixture
def store(tmp_path, monkeypatch):
    """Sepuluh hari candle 1 menit buatan sebagai data unduhan coin itu."""
    folder = tmp_path / "store"
    bars = random_bars(10 * 1440, seed=4, step=MINUTE, vol=0.0005)
    write_klines(folder, rows_to_frame(raw_klines(bars)), "BTCUSDT", "1m")
    sim.clear_cache()
    monkeypatch.setattr(sim, "DEFAULT_DATA_DIR", folder)
    yield folder
    sim.clear_cache()


@pytest.fixture
def picked(monkeypatch):
    """Pilihan tanggal navigator (milik `Chart_State` Research) yang bisa diatur tes."""
    chosen = SimpleNamespace(Selected_Days=[])

    async def other_state(self, cls):
        assert cls is states.Chart_State
        return chosen

    monkeypatch.setattr(Execution_State, "get_state", other_state)
    return chosen


# ---------------------------------------------------------------------- profil harian bawaan dihapus
def test_built_in_daily_profile_is_gone_and_old_saved_keys_are_ignored(state):  # noqa: F811
    obj, _ = state
    for name in ("Show_VP", "Show_TPO", "Show_Levels", "Profile_Ticks", "VA_Percent", "Profile_Note"):
        assert name not in (*states.FLAGS, *states.VALUES) and name not in Execution_State.get_fields()
    # simpanan lama (browser atau setting bernama) masih memuat kunci itu: dibaca tanpa galat, kuncinya diabaikan
    obj._apply_snapshot({"Show_VP": True, "Show_TPO": True, "Profile_Ticks": "50", "Show_Volume": False})
    assert obj.Show_Volume is False and "Show_VP" not in obj._snapshot()
    call, payload = sent(obj._refresh(full=True))
    assert call == "setData" and payload["profiles"] == []
    assert not any(payload["options"][name] for name in ("vp", "tpo", "levels"))
    call, payload = sent(obj._refresh())  # kiriman tiap detik tidak lagi membawa profil harian
    assert call == "update" and "profiles" not in payload
    assert f"{CHART_ID}-profile" not in str(page._chart_box())


# ---------------------------------------------------------------------- profil rentang
def test_range_tool_places_a_profile_from_the_session_minute_candles(state):  # noqa: F811
    obj, _ = state
    _, payload = sent(obj._refresh(full=True))
    times = [row["time"] for row in payload["candles"]]  # waktu UTC (detik); chart yang menggesernya ke WITA
    script = obj.toggle_range()
    assert obj.Tool == states.TOOL_RANGE and "setTool" in script and '"range"' in script
    assert "setTool" in obj.toggle_range() and obj.Tool == ""  # klik lagi: batal
    assert "setTool" in obj.add("range") and obj.Tool == states.TOOL_RANGE  # dari daftar Indikator: alat menyala
    assert "takeRange" in obj.range_event()

    call, payload = sent(obj.range_taken(json.dumps({"from": times[5], "to": times[40]})))
    assert call == "setData" and payload["keep_view"] is True and obj.Tool == ""
    assert [item["key"] for item in obj._active] == ["range"]
    (body,) = payload["ranges"]
    assert not body.get("fixed") and body["prices"] and body["from"] < body["to"]  # bisa diseret lagi, ada isinya
    assert [row["id"] for row in obj.Legend] == [obj._active[0]["id"]] and not obj.Indicator_Error
    assert json.loads(obj.Saved_Indicators) == []  # rentang terikat tanggal: tidak ikut disimpan

    call, payload = sent(obj._refresh())  # detik berikutnya tanpa candle baru: profil tidak dihitung ulang
    assert call == "update" and "ranges" not in payload

    item_id = obj._active[0]["id"]
    _, payload = sent(obj.range_taken(json.dumps({"id": item_id, "from": times[10], "to": times[60]})))
    assert len(obj._active) == 1 and len(payload["ranges"]) == 1  # digeser, bukan ditambah

    for text in ("", "bukan json", json.dumps({"cancel": True}), json.dumps([1, 2])):
        call, _ = sent(obj.range_taken(text))
        assert call == "setData" and len(obj._active) == 1  # batal: hanya gambar ulang
    sent(obj.range_taken(json.dumps({"from": "abc", "to": times[40]})))
    assert "tidak terbaca" in obj.Indicator_Error and len(obj._active) == 1
    sent(obj.range_taken(json.dumps({"id": "i999", "from": times[5], "to": times[40]})))
    assert obj.Indicator_Error and len(obj._active) == 1


def test_page_has_the_range_button_the_hidden_event_button_and_the_date_navigator():
    bar = str(page._chart_toolbar())
    assert "data-numora-live-range" in bar and "Profil rentang" in bar and "Seret di chart" in bar
    assert states.RANGE_EVENT_ID in str(page._chart_box())
    history = str(page._history_bar())
    assert "Kembali ke live" in history and "data-numora-live-history" in history


# ---------------------------------------------------------------------- mode Riwayat
def test_date_navigator_shows_the_picked_day_and_live_ticks_leave_the_chart_alone(state, store, picked):  # noqa: F811
    obj, _ = state
    _, live = sent(obj._refresh(full=True))
    assert asyncio.run(obj.open_days()) is None and obj.History == ""  # belum ada tanggal: chart live dibiarkan

    picked.Selected_Days = [DAY5]
    call, payload = sent(asyncio.run(obj.open_days()))
    assert call == "setData" and not obj.History_Error
    assert obj._history == [T0 + 96 * HOUR, T0 + 120 * HOUR]
    assert "2024-01-05" in obj.History and "BTCUSDT" in obj.History and "5 menit" in obj.History
    assert len(payload["candles"]) == 24 * 12  # satu hari di timeframe sesi (5 menit)
    assert payload["options"]["volume"] is True and payload["options"]["delta"] is True  # saklar halaman ikut
    assert payload["candles"][0]["time"] != live["candles"][0]["time"]
    assert obj.Legend == []  # volume dan delta milik saklar halaman, bukan baris legenda

    assert obj._refresh() is None and obj.Has_View  # denyut tiap detik: kartu diperbarui, chart tidak dikirimi
    call, payload = sent(obj.add("ema"))  # memasang indikator tetap di tanggal itu
    assert len(payload["candles"]) == 24 * 12 and [row["title"] for row in obj.Legend] == ["EMA 20"]
    call, payload = sent(obj.set_value("Chart_Minutes", "60"))  # timeframe bebas dalam menit tetap berlaku
    assert len(payload["candles"]) == 24 and "60 menit" in obj.History
    call, payload = sent(obj.set_flag("Show_Volume", False))
    assert payload["options"]["volume"] is False

    first = payload["candles"][3]["time"]
    call, payload = sent(obj.range_taken(json.dumps({"from": first, "to": first + 6 * 3600})))
    assert len(payload["candles"]) == 24 and len(payload["ranges"]) == 1  # profil rentang di tanggal riwayat
    assert payload["ranges"][0]["prices"] and not obj.Indicator_Error

    picked.Selected_Days = [DAY5, "2024-01-07T08:00:00+08:00"]
    _, payload = sent(asyncio.run(obj.open_days()))
    assert len(payload["candles"]) == 72 and "s.d. 2024-01-07" in obj.History

    picked.Selected_Days = ["2030-01-01T08:00:00+08:00"]  # belum diunduh: ditolak, chart riwayat lama tetap
    assert asyncio.run(obj.open_days()) is None
    assert obj.History_Error and obj._history == [T0 + 96 * HOUR, T0 + 168 * HOUR] and "s.d. 2024-01-07" in obj.History
    assert obj._refresh() is None  # galat tidak memicu percobaan ulang tiap detik
    picked.Selected_Days = ["bukan tanggal"]
    assert asyncio.run(obj.open_days()) is None and "tidak dikenal" in obj.History_Error

    call, payload = sent(obj.back_to_live())
    assert call == "setData" and obj.History == "" and obj._history == [] and obj.History_Error == ""
    assert payload["chart_seconds"] == 3600 and "equity" in payload["options"]  # candle sesi lagi, timeframe tetap
    assert payload["candles"][-1]["time"] + 3600 > live["candles"][-1]["time"] >= payload["candles"][-1]["time"]
    call, _ = sent(obj._refresh())
    assert call == "update"  # kembali mengikuti live


def test_history_refuses_a_day_without_data_while_live_keeps_running(state, store, picked):  # noqa: F811
    obj, _ = state
    obj._refresh(full=True)
    picked.Selected_Days = ["2030-01-01T08:00:00+08:00"]
    assert asyncio.run(obj.open_days()) is None
    assert obj.History_Error and obj.History == "" and obj._history == []
    call, _ = sent(obj._refresh())
    assert call == "update"  # chart live tetap berjalan


def test_history_refuses_holdout_dates(state, store, picked, monkeypatch):  # noqa: F811
    obj, _ = state
    obj._refresh(full=True)

    def locked(*args, **kwargs):
        raise sim.SimError("Tanggal itu di rentang holdout yang terkunci.")

    monkeypatch.setattr(sim, "build", locked)
    picked.Selected_Days = [DAY5]
    assert asyncio.run(obj.open_days()) is None
    assert "holdout" in obj.History_Error and obj._history == []


def test_opening_the_page_or_switching_session_returns_to_live(state, store, picked):  # noqa: F811
    obj, _ = state
    obj._refresh(full=True)
    picked.Selected_Days = [DAY5]
    asyncio.run(obj.open_days())
    assert obj._history
    call, _ = sent(obj.set_session("sesi"))
    assert call == "setData" and obj._history == [] and obj.History == ""
