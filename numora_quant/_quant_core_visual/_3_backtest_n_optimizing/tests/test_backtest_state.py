"""Keadaan halaman Backtesting & Optimization tanpa server: isian, pemeriksaan, gerbang tombol, dan satu pengujian.

Tracker, arsip, dan data candle semuanya sementara dan buatan; tracker proyek tidak disentuh.
"""

import asyncio
from datetime import UTC, datetime
from functools import partial

import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io.kline_store import rows_to_frame, write_klines
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import archive
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import run_form as rf
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import strategy_view as stv
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.tests._helpers import (
    MINUTE,
    random_bars,
    raw_klines,
)
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.tracker import TestTracker
from numora_quant._quant_core_visual._2_strategy._risk_charts import PLOT_CONFIG
from numora_quant._quant_core_visual._3_backtest_n_optimizing import _states as states
from numora_quant._quant_core_visual._3_backtest_n_optimizing._states import Backtest_State

NOW = datetime(2026, 12, 31, 9, 0, tzinfo=UTC)
HYPOTHESIS = "Breakout menutup biaya; lulus bila checklist LAYAK"
VALID = {
    "hypothesis": HYPOTHESIS,
    "start": "2024-01-01",
    "end": "2024-02-29",
    "funding": "none",
    "tick": "0.1",
    "step": "0.001",
    "min_qty": "0.001",
    "min_notional": "5",
}


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    root = tmp_path_factory.mktemp("store")
    bars = random_bars(60 * 1440, seed=21, step=MINUTE, vol=0.0006)
    write_klines(root, rows_to_frame(raw_klines(bars)), "BTCUSDT", "1m")
    return root


@pytest.fixture
def tracker(tmp_path):
    return tmp_path / "tracker.jsonl"


@pytest.fixture
def calls():
    """Mode setiap pengujian yang benar-benar dijalankan."""
    return []


@pytest.fixture
def state(store, tmp_path, tracker, calls, monkeypatch):
    """State yang membaca dan menulis hanya ke map sementara."""
    runs = tmp_path / "runs"
    real_run = rf.run

    def fake_run(form, params, grid, mode):
        calls.append(mode)
        return real_run(form, params, grid, mode, tracker_path=tracker, runs_dir=runs, data_dir=store, now=NOW)

    monkeypatch.setattr(stv, "read_records", partial(stv.read_records, tracker))
    monkeypatch.setattr(archive, "DEFAULT_RUNS_ROOT", runs)
    monkeypatch.setattr(rf, "run", fake_run)
    obj = Backtest_State(_reflex_internal_init=True)
    obj.on_load()
    return obj


def fill(state, **changes):
    for key, value in {**VALID, **changes}.items():
        state.set_field(key, value)


def run(state, mode=rf.MODE_BACKTEST):
    asyncio.run(Backtest_State.run.fn(state, mode))


def test_on_load_starts_empty_and_keeps_typed_input(state):
    assert state.Loaded and not state.Error and not state.History and not state.Has_Result
    assert state.Summary["tests"] == "0" and state.Form["hypothesis"] == ""
    assert [row["name"] for row in state.Params][:2] == ["entry_period", "exit_period"]
    assert PLOT_CONFIG["scrollZoom"] is False and not state.Equity_Figure.data
    state.set_field("hypothesis", HYPOTHESIS)
    state.set_param("entry_period", " 30 ")
    rev = state.Rev
    state.on_load()  # pindah tab Backtest <-> Optimize memuat ulang halaman
    assert state.Form["hypothesis"] == HYPOTHESIS and state._values()["entry_period"] == "30" and state.Rev == rev
    state.reset_form()
    assert state.Form["hypothesis"] == "" and state._values()["entry_period"] == "" and state.Rev == rev + 1
    assert state.Params[0]["default"] == "20"  # kotak kosong = nilai bawaan strategi


def test_fields_only_accept_known_keys_and_choices(state):
    state.set_field("tidak_ada", "x")
    state.set_field("strategy", "tsmom")
    state.set_field("market", "margin")
    state.set_field("funding", "gratis")
    state.set_field("objective", "profit")
    assert "tidak_ada" not in state.Form and state.Form["strategy"] == "donchian_breakout"
    assert (state.Form["market"], state.Form["funding"]) == ("futures", "historical")
    state.set_field("tf", " 45 ")
    assert state.Form["tf"] == "45"
    state.set_field("market", "spot")
    assert state.Form["funding"] == "none"  # funding hanya ada di futures
    state.set_field("step", "0.01")
    assert state.Form["filters_source"] == "diisi sendiri"
    state.set_flag("anchored", True)
    state.set_flag("hypothesis", True)
    assert state.Form["anchored"] == "1" and state.Form["hypothesis"] == ""
    state.set_setting_tab(["Funding"])
    assert state.Setting_Tab == "Funding"
    state.set_setting_tab("Rahasia")
    state.set_setting_tab([])
    assert state.Setting_Tab == "Funding"
    state.set_setting_tab(states.WALK_TAB)
    assert state.Setting_Tab == states.WALK_TAB


def test_strategy_change_resets_parameters(state):
    state.set_param("entry_period", "30")
    state.set_grid("entry_period", "20,55")
    state.set_strategy("tidak_ada")
    assert state.Form["strategy"] == "donchian_breakout" and state._grid()["entry_period"] == "20,55"
    state.set_strategy("tsmom")
    assert state.Form["strategy"] == "tsmom" and "entry_period" not in state._values()
    assert "lookback" in state._values() and not any(state._grid().values())
    assert state.About == rf.strategy_about("tsmom")


def test_run_needs_a_passed_check_and_explicit_agreement(state, calls, tracker):
    state.check(rf.MODE_BACKTEST)
    assert not state.Check_Ok and "Hipotesis" in state.Check_Error and not state.Command
    state.set_agree(True)
    assert not state.Agree
    run(state)
    assert calls == [] and not state.Busy

    fill(state)
    run(state)  # belum diperiksa
    assert calls == []
    state.check(rf.MODE_BACKTEST)
    assert state.Check_Ok and state.Check_Mode == rf.MODE_BACKTEST and state.Check_Rows
    assert state.Command.startswith("python scripts/run_backtest.py") and not state.Agree
    run(state)  # diperiksa tetapi belum dicentang
    assert calls == []
    state.set_agree(True)
    run(state, rf.MODE_OPTIMIZE)  # diperiksa sebagai backtest, bukan optimasi
    assert calls == []

    # Mengubah isian sesudah diperiksa membatalkan pemeriksaan dan centang.
    state.set_field("tf", "45")
    assert not state.Check_Ok and not state.Agree and not state.Command
    run(state)
    assert calls == [] and not tracker.exists()
    state.check(rf.MODE_BACKTEST)
    state.set_agree(True)
    state.set_param("entry_period", "30")
    assert not state.Check_Ok and not state.Agree
    state.check(rf.MODE_BACKTEST)
    state.set_agree(True)
    state.set_grid("entry_period", "20,55")
    assert not state.Check_Ok
    state.check(rf.MODE_BACKTEST)
    state.set_agree(True)
    state.set_flag("anchored", True)
    assert not state.Check_Ok


def test_run_records_once_and_shows_the_result(state, calls, tracker):
    fill(state)
    state.set_param("entry_period", "30")
    state.check(rf.MODE_BACKTEST)
    state.set_agree(True)
    run(state)
    assert calls == [rf.MODE_BACKTEST] and not state.Busy and not state.Run_Error, state.Run_Text
    records = TestTracker(tracker).records()
    assert len(records) == 1 and records[0]["params"]["entry_period"] == 30
    assert state.Run_Id == state.Shown_Id == records[0]["id"] and records[0]["id"] in state.Run_Note
    assert state.Has_Result and state.Result["trades"] == stv.whole(records[0]["n_trades"]) and state.Checklist
    assert state.Has_Equity and len(state.Equity_Figure.data) >= 1 and "Jumlah trade" in state.Run_Text
    assert state.Summary["tests"] == "1" and [row["id"] for row in state.History] == [records[0]["id"]]
    # Sesudah selesai, centang dan pemeriksaan hilang: klik kedua tanpa memeriksa lagi tidak menjalankan apa pun.
    assert not state.Check_Ok and not state.Agree
    run(state)
    assert calls == [rf.MODE_BACKTEST] and len(TestTracker(tracker).records()) == 1

    state.toggle_report()
    assert state.Show_Report
    state.on_load()
    assert state.Run_Id and state.Run_Note and state.Has_Result
    state.show_record("T999999")
    assert not state.Has_Result and state.Shown_Id == "" and not state.Has_Equity and not state.Equity_Figure.data
    state.show_record(records[0]["id"])
    assert state.Has_Result and state.Has_Equity
    state.set_field("hypothesis", "catatan lain yang cukup panjang")
    state.use_record(records[0]["id"])
    assert state.Form["hypothesis"] == "" and state._values()["entry_period"] == "30" and state.Form["tf"] == "60"
    state.use_record("T999999")
    assert state.Form["tf"] == "60"


def test_optimize_run_shows_folds(state, calls):
    fill(state, train_days="20", test_days="10", min_train_trades="1")
    state.check(rf.MODE_OPTIMIZE)
    assert not state.Check_Ok and "dua nilai atau lebih" in state.Check_Error
    state.set_grid("entry_period", "10,30")
    state.check(rf.MODE_OPTIMIZE)
    state.set_agree(True)
    run(state, rf.MODE_BACKTEST)  # diperiksa sebagai optimasi, bukan backtest
    assert calls == []
    run(state, rf.MODE_OPTIMIZE)
    assert calls == [rf.MODE_OPTIMIZE] and not state.Run_Error, state.Run_Text
    assert len(state.Folds) == 4 and "2 kombinasi" in state.Result["pbo"] and state.Result["walk"] != stv.EMPTY
    assert state.History[0]["kind"] == state.Result["kind"]


def test_failed_run_reports_error_and_writes_nothing(state, calls, tracker):
    fill(state, start="2025-01-01", end="2025-02-01")
    state.check(rf.MODE_BACKTEST)
    state.set_agree(True)
    run(state)
    assert calls == [rf.MODE_BACKTEST] and "Tidak ada candle" in state.Run_Error
    assert not state.Busy and not state.Run_Id and not state.Has_Result and not tracker.exists()


def test_crash_in_runner_clears_busy(state, monkeypatch):
    def boom(*_args):
        raise RuntimeError("rahasia")

    monkeypatch.setattr(rf, "run", boom)
    fill(state)
    state.check(rf.MODE_BACKTEST)
    state.set_agree(True)
    run(state)
    assert not state.Busy and "RuntimeError" in state.Run_Error and "rahasia" not in state.Run_Error


def test_unreadable_tracker_blocks_runs(state, calls, tracker):
    tracker.write_text("{rusak\n", encoding="utf-8")
    state.on_load()
    assert state.Error and state.Summary["tests"] == "0" and not state.History
    fill(state)
    state.check(rf.MODE_BACKTEST)
    assert not state.Check_Ok and state.Check_Error
    state.set_agree(True)
    run(state)
    assert calls == [] and tracker.read_text(encoding="utf-8") == "{rusak\n"


def test_note_of_a_run_that_left_the_tracker_is_dropped(state, tracker):
    fill(state)
    state.check(rf.MODE_BACKTEST)
    state.set_agree(True)
    run(state)
    assert state.Run_Id and state.Has_Result
    tracker.unlink()
    state.on_load()
    assert not state.Run_Id and not state.Run_Note and not state.Run_Text
    assert not state.Has_Result and state.Shown_Id == "" and state.Summary["tests"] == "0"
