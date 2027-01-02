"""Isian halaman Backtesting & Optimization: pemeriksaan, perintah yang disusun, dan satu pengujian ujung ke ujung.

Semua pada parquet store dan tracker sementara berisi data buatan; tracker proyek tidak disentuh.
"""

from __future__ import annotations

import shlex
import threading
from datetime import UTC, datetime

import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io import coin_store
from numora_quant._quant_core_calculation._1_data_n_research.io.kline_store import rows_to_frame, write_klines
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import risk_view as rv
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import run_form as rf
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import strategy_view as stv
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.cli import build_parser
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.tracker import (
    KIND_BACKTEST,
    KIND_WALK_FORWARD,
    TestTracker,
)

from ._helpers import MINUTE, random_bars, raw_klines

NOW = datetime(2026, 12, 31, 9, 0, tzinfo=UTC)
HYPOTHESIS = "Breakout menutup biaya; lulus bila checklist LAYAK"
RULES = {"tick": "0.1", "step": "0.001", "min_qty": "0.001", "min_notional": "5"}


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    """60 hari candle 1 menit buatan (jalan acak) mulai 1 Jan 2024."""
    root = tmp_path_factory.mktemp("store")
    bars = random_bars(60 * 1440, seed=21, step=MINUTE, vol=0.0006)
    write_klines(root, rows_to_frame(raw_klines(bars)), "BTCUSDT", "1m")
    return root


def form(**changes: str) -> dict[str, str]:
    """Isian sah untuk data buatan: 60 hari, tanpa funding (store buatan tidak punya riwayat funding)."""
    base = rf.default_form()
    base.update(RULES)
    base.update(hypothesis=HYPOTHESIS, start="2024-01-01", end="2024-02-29", funding="none")
    base.update(changes)
    return base


def run(store, tmp_path, form_, params=None, grid=None, mode=rf.MODE_BACKTEST):
    return rf.run(
        form_,
        params,
        grid,
        mode,
        tracker_path=tmp_path / "tracker.jsonl",
        runs_dir=tmp_path / "runs",
        data_dir=store,
        now=NOW,
    )


# ---------------------------------------------------------------------- isian awal
def test_default_form_follows_the_active_coin_and_its_stored_exchange_rules():
    assert rf.default_form()["symbol"] == "BTCUSDT"
    coin_store.add("ETHUSDT")
    coin_store.set_active("ETHUSDT")
    assert rf.default_form()["symbol"] == "ETHUSDT" and rf.default_form()["tick"] == ""
    rules = {"tick_size": "0.01", "step_size": "0.001", "min_qty": "0.001", "min_notional": "20"}
    coin_store.set_filters("ETHUSDT", rules)
    form = rf.default_form()
    assert (form["tick"], form["step"], form["min_qty"], form["min_notional"]) == ("0.01", "0.001", "0.001", "20")
    assert form["filters_source"] == "aturan bursa dari pemilih coin"
    record = {"id": "T000009", "filters": {"symbol": "ETHUSDT", "tick_size": "0.05", "step_size": "0.01"}}
    assert rf.default_form([record])["tick"] == "0.05"  # catatan pengujian tetap didahulukan
    assert rf.default_form([record])["filters_source"] == "catatan pengujian terakhir"


def test_default_form_takes_exchange_rules_from_last_record_not_from_code():
    assert rf.default_form()["step"] == "" and rf.default_form()["filters_source"] == ""
    records = [
        {"id": "T1", "filters": {"symbol": "BTCUSDT", "tick_size": "0.1", "step_size": "0.01", "min_qty": "0.01"}},
        {"id": "T2", "filters": {"symbol": "ETHUSDT", "tick_size": "9", "step_size": "9", "min_qty": "9"}},
        {"id": "T3"},
    ]
    filled = rf.default_form(records)
    assert (filled["tick"], filled["step"], filled["min_qty"]) == ("0.1", "0.01", "0.01")
    assert filled["min_notional"] == "" and filled["filters_source"]
    # Tanggal akhir bawaan: hari terakhir sebelum holdout, dan aturan risiko = bawaan RiskConfig dalam persen.
    assert filled["end"] == "2026-04-30"
    assert (filled["risk_pct"], filled["fee_pct"], filled["slippage_pct"]) == ("0.5", "0.05", "0.02")


def test_param_rows_follow_strategy_defaults():
    rows = {row["name"]: row for row in rf.param_rows("donchian_breakout")}
    assert rows["entry_period"]["default"] == "20" and rows["entry_period"]["kind"] == "int"
    assert rows["atr_mult"]["default"] == "2" and rows["atr_mult"]["kind"] == "float"
    assert rows["allow_short"]["default"] == "true" and rows["allow_short"]["kind"] == "bool"
    assert rf.param_rows("tidak_ada") == [] and rf.strategy_about("tidak_ada") == {"description": "", "note": ""}
    assert "donchian_breakout" in rf.strategy_names()


# ---------------------------------------------------------------------- pemeriksaan
@pytest.mark.parametrize(
    ("changes", "needle"),
    [
        ({"hypothesis": ""}, "Hipotesis belum diisi"),
        ({"hypothesis": "coba saja"}, "Hipotesis belum diisi"),
        ({"strategy": "tidak_ada"}, "Pilih strategi"),
        ({"tf": "0"}, "Timeframe"),
        ({"tf": "1.5"}, "Timeframe"),
        ({"start": "01/01/2024"}, "Tanggal awal"),
        ({"start": "2024-03-01"}, "lebih awal"),
        ({"end": "2026-05-01"}, "holdout"),
        ({"start": "2026-12-25", "end": "2026-12-25"}, "holdout"),
        ({"start": "2019-01-01", "end": "2027-01-01"}, "holdout"),
        ({"equity": "0"}, "Ekuitas awal"),
        ({"risk_pct": "abc"}, "Risiko per trade"),
        ({"max_hold_bars": "0"}, "Batas lama posisi"),
        ({"step": ""}, "Aturan ukuran order bursa belum lengkap: Kelipatan jumlah"),
        ({"min_notional": "-1"}, "Nilai order paling kecil"),
        ({"funding": "fixed", "funding_pct": ""}, "Tarif funding tetap"),
        ({"market": "spot", "funding": "historical"}, "hanya ada untuk futures"),
        ({"market": "margin"}, "Pasar"),
        ({"symbol": "BTC/USDT"}, "Simbol"),
    ],
)
def test_bad_input_is_refused_with_a_message(changes, needle):
    result = rf.preview(form(**changes))
    assert not result["ok"] and needle in result["error"]
    assert result["rows"] == [] and result["command"] == ""


def test_day_after_holdout_and_last_day_before_it_are_allowed():
    assert rf.preview(form(start="2026-04-01", end="2026-04-30"))["ok"]
    assert rf.preview(form(start="2026-12-26", end="2026-12-30"))["ok"]


def test_plan_arguments_are_accepted_by_the_real_parser():
    plan = rf.build_plan(
        form(family="  setup   1 jam ", tf="45", max_hold_bars="12", funding="fixed", funding_pct="0,01"),
        {"entry_period": "30", "allow_short": "False", "atr_mult": "2,5", "exit_period": ""},
    )
    args = build_parser().parse_args(list(plan.argv))
    assert (args.strategy, args.tf, args.start, args.end) == ("donchian_breakout", 45, "2024-01-01", "2024-02-29")
    assert args.family == "setup 1 jam" and args.hypothesis == HYPOTHESIS
    assert sorted(args.param) == ["allow_short=false", "atr_mult=2.5", "entry_period=30"]
    assert args.max_hold_bars == 12 and args.funding == "fixed" and args.funding_pct == pytest.approx(0.01)
    assert (args.step, args.min_qty, args.min_notional, args.tick) == ("0.001", "0.001", "5", "0.1")
    assert args.risk_pct == pytest.approx(0.5) and args.fee_pct == pytest.approx(0.05)
    assert not args.walk_forward and not args.grid
    # Yang tidak boleh bisa dilakukan dari halaman.
    assert not args.open_holdout and args.rearchive is None and not args.no_archive
    assert shlex.split(plan.command)[:3] == ["python", "scripts/run_backtest.py", "--strategy"]
    assert any("SATU susunan parameter" in text for text in plan.warnings)


@pytest.mark.parametrize(
    ("params", "needle"),
    [
        ({"entry_period": "dua puluh"}, "Parameter entry_period harus bilangan bulat"),
        ({"entry_period": "20.5"}, "Parameter entry_period harus bilangan bulat"),
        ({"allow_short": "ya"}, "true atau false"),
        ({"atr_mult": "x"}, "Parameter atr_mult harus angka"),
        ({"lookback": "84"}, "tidak punya parameter: lookback"),
    ],
)
def test_bad_parameter_values_are_refused(params, needle):
    result = rf.preview(form(), params)
    assert not result["ok"] and needle in result["error"]


def test_grid_is_ignored_in_backtest_mode_and_required_in_optimize_mode():
    grid = {"entry_period": "20, 55, 20", "atr_mult": "2,3"}
    plain = rf.build_plan(form(), {}, grid)
    assert "--grid" not in plain.argv and "--walk-forward" not in plain.argv
    empty = rf.preview(form(), {}, {}, rf.MODE_OPTIMIZE)
    assert not empty["ok"] and "dua nilai atau lebih" in empty["error"]
    single = rf.preview(form(), {}, {"entry_period": "20"}, rf.MODE_OPTIMIZE)
    assert not single["ok"] and "dua nilai atau lebih" in single["error"]

    walk = form(train_days="20", test_days="10", min_train_trades="1", anchored="1", objective="mean_r")
    plan = rf.build_plan(walk, {"exit_period": "8", "entry_period": "99"}, grid, rf.MODE_OPTIMIZE)
    args = build_parser().parse_args(list(plan.argv))
    assert args.walk_forward and args.anchored and args.objective == "mean_r"
    assert sorted(args.grid) == ["atr_mult=2,3", "entry_period=20,55"]  # nilai kembar dibuang
    assert args.param == ["exit_period=8"]  # parameter yang punya grid tidak dikirim sebagai nilai tetap
    assert (args.train_days, args.test_days, args.step_days, args.min_train_trades) == (20, 10, None, 1)
    assert not args.no_grid_returns
    rows = {row["label"]: row["value"] for row in plan.rows}
    assert rows["Kombinasi parameter"] == "4" and rows["Lipatan (perkiraan)"].startswith("4 ")
    assert rows["Backtest yang dijalankan"] == "sekitar 32" and rows["PBO"] == "dihitung"

    no_pbo = rf.build_plan({**walk, "grid_returns": "0"}, {}, grid, rf.MODE_OPTIMIZE)
    assert "--no-grid-returns" in no_pbo.argv and any("PBO dimatikan" in text for text in no_pbo.warnings)


@pytest.mark.parametrize(
    ("changes", "grid", "needle"),
    [
        ({"train_days": "0"}, {"entry_period": "20,55"}, "Jendela latih"),
        ({"train_days": "50", "test_days": "20"}, {"entry_period": "20,55"}, "terlalu pendek"),
        ({"train_days": "20", "test_days": "10", "step_days": "5"}, {"entry_period": "20,55"}, "tumpang tindih"),
        ({"objective": "profit"}, {"entry_period": "20,55"}, "Sasaran"),
        ({}, {"entry_period": "20,x"}, "Nilai grid entry_period harus bilangan bulat"),
        ({}, {"entry_period": ",".join(str(n) for n in range(2, 80)), "exit_period": ",".join(map(str, range(2, 80)))},
         "terlalu banyak"),
    ],
)  # fmt: skip
def test_bad_walk_forward_input_is_refused(changes, grid, needle):
    result = rf.preview(form(**changes), {}, grid, rf.MODE_OPTIMIZE)
    assert not result["ok"] and needle in result["error"]


def test_unknown_mode_is_refused():
    assert "Mode" in rf.preview(form(), mode="live")["error"]


# ---------------------------------------------------------------------- jalankan
def test_backtest_runs_records_and_archives(store, tmp_path):
    out = run(store, tmp_path, form(), {"entry_period": "30"})
    assert out["ok"] and out["code"] == 0 and out["error"] == "", out["text"]
    record = out["record"]
    assert record["kind"] == KIND_BACKTEST and record["params"]["entry_period"] == 30
    assert record["hypothesis"] == HYPOTHESIS and record["n_tests"] == 1 and record["touches_holdout"] is False
    assert "Jumlah trade" in out["text"] and "Kesimpulan:" in out["text"]
    records = TestTracker(tmp_path / "tracker.jsonl").records()
    assert [r["id"] for r in records] == [record["id"]]
    assert (tmp_path / "runs" / record["id"]).is_dir()

    view = stv.record_view(record)
    assert view["has_result"] and view["result"]["id"] == record["id"] and view["checklist"]
    assert view["result"]["trades"] == stv.whole(record["n_trades"])
    assert rv.record_equity_chart(record, tmp_path / "runs")["available"]
    rows = stv.run_rows(records)
    assert rows[0]["id"] == record["id"] and rows[0]["shown"] == "1" and rows[0]["verdict"] == record["verdict"]
    summary = rf.tracker_summary(records)
    assert (summary["records"], summary["tests"], summary["runs"]) == ("1", "1", "1")
    assert rf.find_record(records, record["id"]) == records[0]
    assert rf.find_record(records, "T999999") is None

    # Isian disalin dari catatan: susunan sama, hipotesis kosong (harus ditulis baru sebelum menguji lagi).
    copied, values, grid = rf.form_from_record(record, rf.default_form())
    assert copied["hypothesis"] == "" and copied["strategy"] == "donchian_breakout"
    assert (copied["start"], copied["end"], copied["tf"]) == ("2024-01-01", "2024-02-29", "60")
    assert copied["funding"] == "none" and copied["min_notional"] == "5" and record["id"] in copied["filters_source"]
    assert values["entry_period"] == "30" and grid == {}
    assert not rf.preview(copied, values, grid)["ok"]
    copied["hypothesis"] = HYPOTHESIS
    assert copied["family"] == record["family"] == "donchian_breakout"
    assert rf.build_plan(copied, values, grid).argv == rf.build_plan(form(family=record["family"]), values).argv


def test_walk_forward_runs_and_reports_folds(store, tmp_path):
    walk = form(train_days="20", test_days="10", min_train_trades="1")
    out = run(store, tmp_path, walk, {}, {"entry_period": "10,30", "atr_mult": "2,3"}, rf.MODE_OPTIMIZE)
    assert out["ok"] and out["code"] == 0, out["text"]
    record = out["record"]
    assert record["kind"] == KIND_WALK_FORWARD and record["n_configs"] == 4 and record["n_folds"] == 4
    view = stv.record_view(record)
    assert len(view["folds"]) == 4 and view["result"]["pbo"] != stv.EMPTY
    copied, values, grid = rf.form_from_record(record, rf.default_form())
    assert grid == {"entry_period": "10,30", "atr_mult": "2,3"} and "entry_period" not in values
    assert (copied["train_days"], copied["test_days"], copied["min_train_trades"]) == ("20", "10", "1")


def test_failed_run_writes_nothing(store, tmp_path):
    out = run(store, tmp_path, form(start="2025-01-01", end="2025-02-01"))
    assert not out["ok"] and out["code"] == 2 and out["record"] is None
    assert out["error"].startswith("Tidak bisa dijalankan") and "Tidak ada candle" in out["error"]
    assert not (tmp_path / "tracker.jsonl").exists() and not (tmp_path / "runs").exists()

    refused = run(store, tmp_path, form(hypothesis=""))
    assert not refused["ok"] and "Hipotesis" in refused["error"] and refused["text"] == ""
    assert not (tmp_path / "tracker.jsonl").exists()


def test_missing_funding_history_is_an_error_not_zero_funding(store, tmp_path):
    out = run(store, tmp_path, form(funding="historical"))
    assert not out["ok"] and "funding" in out["error"].lower()
    assert not (tmp_path / "tracker.jsonl").exists()


def test_only_one_run_at_a_time(store, tmp_path):
    assert rf._RUN_LOCK.acquire(blocking=False)
    try:
        result: dict = {}
        worker = threading.Thread(target=lambda: result.update(run(store, tmp_path, form())))
        worker.start()
        worker.join(timeout=30)
        assert result["error"] == rf.BUSY and not result["ok"]
        assert not (tmp_path / "tracker.jsonl").exists()
    finally:
        rf._RUN_LOCK.release()
    assert run(store, tmp_path, form())["ok"]


def test_holdout_records_are_listed_without_their_numbers():
    hidden = {
        "id": "T000009",
        "kind": KIND_BACKTEST,
        "strategy": "donchian_breakout",
        "n_tests": 1,
        "n_trades": 77,
        "net_return_pct": 55.0,
        "total_cost": 12.0,
        "verdict": "LAYAK",
        "touches_holdout": True,
    }
    other = {"id": "T000010", "kind": "paper", "strategy": "donchian_breakout", "n_tests": 1}
    rows = stv.run_rows([hidden, other])
    assert len(rows) == 1 and rows[0]["shown"] == "0"
    assert (rows[0]["trades"], rows[0]["net"], rows[0]["total_cost"]) == (stv.EMPTY, stv.EMPTY, stv.EMPTY)
    assert "LAYAK" not in rows[0]["verdict"]
    view = stv.record_view(hidden)
    assert not view["has_result"] and view["result"]["verdict"] == stv.NO_RESULT and view["checklist"] == []
    assert not rv.record_equity_chart(hidden)["available"] and not rv.record_equity_chart(None)["available"]
    assert stv.run_rows([hidden], limit=0) == []
