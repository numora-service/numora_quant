"""Perintah `run_backtest.py` dari ujung ke ujung, pada parquet store sementara berisi data buatan."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pandas as pd
import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io.kline_store import rows_to_frame, write_klines
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.cli import main, parse_value
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.tracker import (
    KIND_BACKTEST,
    KIND_HOLDOUT_OPEN,
    KIND_WALK_FORWARD,
    TestTracker,
)

from ._helpers import MINUTE, random_bars, raw_klines

NOW = datetime(2026, 12, 29, 9, 0, tzinfo=UTC)
RULES = ["--step", "0.001", "--min-qty", "0.001", "--min-notional", "5"]


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    """60 hari candle 1 menit buatan (jalan acak) mulai 1 Jan 2024."""
    root = tmp_path_factory.mktemp("store")
    bars = random_bars(60 * 1440, seed=21, step=MINUTE, vol=0.0006)
    write_klines(root, rows_to_frame(raw_klines(bars)), "BTCUSDT", "1m")
    return root


def run(store, tmp_path, *extra, base=True):
    lines: list[str] = []
    tracker_path = tmp_path / "tracker.jsonl"
    argv = ["--data-dir", str(store), "--tracker", str(tracker_path), "--runs-dir", str(tmp_path / "runs")]
    if base:
        argv += ["--strategy", "donchian_breakout", "--tf", "60", "--start", "2024-01-01", "--end", "2024-02-29"]
        argv += ["--hypothesis", "Breakout menutup biaya; lulus bila checklist LAYAK"]
    code = main([*argv, *extra], out=lines.append, now=NOW)
    return code, "\n".join(lines), TestTracker(tracker_path)


def test_single_backtest_end_to_end(store, tmp_path):
    out_dir = tmp_path / "hasil"
    code, text, tracker = run(store, tmp_path, *RULES, "--param", "entry_period=30", "--out", str(out_dir))
    assert code == 0, text
    for needle in ("Jumlah trade", "Biaya total", "Jumlah pengujian        : 1 di keluarga ini", "Kesimpulan:"):
        assert needle in text
    assert "86,400 candle 1m, 0 lubang" in text
    record = tracker.records()[0]
    assert record["kind"] == KIND_BACKTEST and record["family"] == "donchian_breakout"
    assert record["params"]["entry_period"] == 30
    assert record["timeframe_minutes"] == 60 and record["n_trades"] > 10
    trades = pd.read_parquet(out_dir / "trades.parquet")
    assert len(trades) == record["n_trades"]
    assert len(pd.read_parquet(out_dir / "equity.parquet")) == 60 * 24
    assert json.loads((out_dir / "record.json").read_text(encoding="utf-8"))["id"] == record["id"]


def test_free_minute_timeframe_and_risk_overrides(store, tmp_path):
    code, text, tracker = run(
        store, tmp_path, *RULES, "--tf", "45", "--risk-pct", "0.25", "--fee-pct", "0.04", "--equity", "2500",
        "--max-hold-bars", "12", "--family", "breakout 45m",
    )  # fmt: skip
    assert code == 0, text
    record = tracker.records()[0]
    assert record["timeframe_minutes"] == 45
    assert record["risk"]["risk_per_trade"] == pytest.approx(0.0025)
    assert record["fee_rate"] == pytest.approx(0.0004)
    assert record["initial_equity"] == 2500
    assert record["family"] == "breakout 45m"
    assert "45 menit" in text
    # Biaya di bawah 0,05% per sisi ditandai tidak realistis.
    assert "[GAGAL] Biaya realistis" in text


def test_walk_forward_end_to_end(store, tmp_path):
    code, text, tracker = run(
        store, tmp_path, *RULES, "--walk-forward", "--grid", "entry_period=10,20", "--grid", "atr_mult=1.5,3",
        "--param", "exit_period=5", "--train-days", "20", "--test-days", "10", "--min-train-trades", "5",
    )  # fmt: skip
    assert code == 0, text
    record = tracker.records()[0]
    assert record["kind"] == KIND_WALK_FORWARD and record["n_tests"] == 1
    assert record["n_configs"] == 4 and record["n_folds"] == 4 and record["n_train_runs"] == 16
    assert record["params"] == {"exit_period": [5], "entry_period": [10, 20], "atr_mult": [1.5, 3]}
    assert all(fold["params"] is None or fold["params"]["exit_period"] == 5 for fold in record["folds"])
    assert "4 lipatan" in text and "4 kombinasi parameter" in text


def test_filters_file_is_accepted(store, tmp_path):
    payload = {
        "BTCUSDT": {
            "symbol": "BTCUSDT", "tick_size": "0.1", "step_size": "0.001", "min_qty": "0.001",
            "min_notional": "5", "max_qty": None,
        }
    }  # fmt: skip
    from numora_quant._quant_core_calculation._2_strategy.risk import SymbolFilters, save_symbol_filters

    path = tmp_path / "filters.json"
    save_symbol_filters(path, {"BTCUSDT": SymbolFilters(**payload["BTCUSDT"])})
    code, text, tracker = run(store, tmp_path, "--filters-file", str(path))
    assert code == 0, text
    assert len(tracker.records()) == 1
    code, text, _ = run(store, tmp_path, "--filters-file", str(path), "--symbol", "ETHUSDT")
    assert code == 2 and "ETHUSDT tidak ada" in text


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        ([], "Aturan ukuran order bursa wajib diisi"),
        (["--step", "0.001"], "sekaligus"),
        ([*RULES, "--strategy", "tidak_ada"], "tidak terdaftar"),
        ([*RULES, "--param", "salah_ketik=3"], "tidak dikenal"),
        ([*RULES, "--param", "entry_period"], "NAMA=NILAI"),
        ([*RULES, "--grid", "entry_period=10,20"], "hanya dipakai bersama --walk-forward"),
        ([*RULES, "--walk-forward"], "butuh minimal satu --grid"),
        ([*RULES, "--walk-forward", "--grid", "entry_period=10,20", "--train-days", "300"], "terlalu pendek"),
        ([*RULES, "--start", "2023-01-01", "--end", "2023-01-05"], "Tidak ada candle"),
        ([*RULES, "--risk-pct", "150"], "risk_per_trade"),
        ([*RULES, "--tf", "0"], "Timeframe"),
    ],
)
def test_bad_input_exits_2_and_records_nothing(store, tmp_path, extra, message):
    code, text, tracker = run(store, tmp_path, *extra)
    assert code == 2
    assert message in text
    assert tracker.records() == []


def test_holdout_dates_are_refused_without_explicit_opening(store, tmp_path):
    code, text, tracker = run(store, tmp_path, *RULES, "--start", "2026-04-01", "--end", "2026-05-02")
    assert code == 2 and "holdout" in text
    assert tracker.records() == []
    code, text, tracker = run(store, tmp_path, *RULES, "--start", "2026-06-01", "--end", "2026-06-02", "--open-holdout")
    assert code == 2 and "alasan" in text
    assert tracker.records() == []


def test_opening_holdout_is_recorded_even_when_the_run_then_fails(store, tmp_path):
    """Store sementara tidak punya data 2026, jadi pengujiannya gagal; pembukaannya tetap tercatat."""
    code, text, tracker = run(
        store, tmp_path, *RULES, "--start", "2026-06-01", "--end", "2026-06-02",
        "--open-holdout", "--holdout-reason", "evaluasi final",
    )  # fmt: skip
    assert code == 2
    assert "HOLDOUT DIBUKA dan dicatat sebagai T000001" in text
    records = tracker.records()
    assert [r["kind"] for r in records] == [KIND_HOLDOUT_OPEN]
    assert "donchian_breakout BTCUSDT 60m 2026-06-01" in records[0]["note"]


def test_broken_tracker_stops_the_run_before_testing(store, tmp_path):
    (tmp_path / "tracker.jsonl").write_text("{rusak\n", encoding="utf-8")
    lines: list[str] = []
    code = main(
        ["--data-dir", str(store), "--tracker", str(tmp_path / "tracker.jsonl"), "--strategy", "donchian_breakout",
         "--tf", "60", "--start", "2024-01-01", "--end", "2024-01-20", "--hypothesis", "h", *RULES],
        out=lines.append,
    )  # fmt: skip
    assert code == 2 and "bukan JSON yang sah" in lines[0]


def test_hypothesis_is_required_by_the_parser(store, tmp_path, capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--strategy", "donchian_breakout", "--tf", "60", "--start", "2024-01-01", "--end", "2024-01-05", *RULES])
    assert exc.value.code == 2
    assert "--hypothesis" in capsys.readouterr().err


def test_parse_value():
    assert parse_value("20") == 20 and isinstance(parse_value("20"), int)
    assert parse_value("1.5") == 1.5
    assert parse_value("true") is True and parse_value("False") is False
    assert parse_value(" teks ") == "teks"
