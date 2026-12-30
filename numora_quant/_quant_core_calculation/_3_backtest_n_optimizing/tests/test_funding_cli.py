"""Uji CLI, tampilan biaya, dan reproduksi dari data funding buatan di folder sementara."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd
import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io.kline_store import rows_to_frame, write_klines
from numora_quant._quant_core_calculation._2_strategy.strategies import get_strategy
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.engine import BacktestConfig
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.runner import run_strategy
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.strategy_view import costs_text
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.tracker import TestTracker

from ._helpers import FILTERS, HOUR, MINUTE, T0, random_bars, raw_klines
from .test_archive import RULES, WF, cli, rewrite_record, tracker_lines


@pytest.fixture(scope="module")
def candles(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("candles")
    bars = random_bars(31 * 1440, seed=5, step=MINUTE, vol=0.0007)
    write_klines(root, rows_to_frame(raw_klines(bars)), "BTCUSDT", "1m")
    return root / "BTCUSDT" / "futures" / "1m"


@pytest.fixture
def store(tmp_path: Path, candles: Path) -> Path:
    folder = tmp_path / "BTCUSDT" / "futures" / "funding"
    folder.mkdir(parents=True)
    (folder.parent / "1m").symlink_to(candles, target_is_directory=True)
    return folder / "funding.parquet"


def _save(path: Path, count: int = 93) -> None:
    """Tiga kejadian per hari, terlambat 3 ms agar tidak disamakan dengan jadwal tetap."""
    times = [T0 + 8 * HOUR * i + 3 for i in range(count)]
    pd.DataFrame({"funding_time": times, "funding_rate": 0.0002}).to_parquet(path, index=False)


@pytest.mark.parametrize("options,days", [([], 31), (WF, 30)])
def test_historical_rearchive(tmp_path, store, options, days):
    _save(store)
    code, text = cli(tmp_path, tmp_path, *RULES, *options, "--funding", "historical", "--no-archive")
    assert code == 0, text
    original = tracker_lines(tmp_path)
    record = json.loads(original[0])
    assert record["funding_mode"] == "historical"
    assert record["funding_sha256"] == hashlib.sha256(store.read_bytes()).hexdigest()
    assert record["funding_start_ms"] == T0 + 3
    assert record["funding_end_ms"] == T0 + (days * 3 - 1) * 8 * HOUR + 3
    assert record["funding_count"] == days * 3
    assert record["metrics"]["funding"] != 0
    assert costs_text(record).endswith(f"funding historis Binance, {days * 3} kejadian")
    code, text = cli(tmp_path, tmp_path, "--rearchive", "T000001", base=False)
    assert code == 0, text
    assert tracker_lines(tmp_path) == original
    if options:
        code, text = cli(tmp_path, tmp_path, *RULES, *options, "--no-archive")
        assert code == 0, text
        baseline = json.loads(tracker_lines(tmp_path)[-1])
        assert baseline["funding_mode"] == "none"
        assert baseline["folds"][0]["train_score"] != record["folds"][0]["train_score"]


@pytest.mark.parametrize(
    "change,needle", [("missing", "tidak ada"), ("changed", "SHA-256"), ("count", "funding_count")]
)
def test_rearchive_fails_closed(tmp_path, store, change, needle):
    _save(store)
    code, text = cli(tmp_path, tmp_path, *RULES, "--funding", "historical", "--no-archive")
    assert code == 0, text
    if change == "missing":
        store.unlink()
    elif change == "changed":
        _save(store, 94)  # Hanya tambahan di luar rentang; SHA berkas tetap harus cocok.
    else:
        rewrite_record(tmp_path, lambda r: r.update(funding_count=1234))
    code, text = cli(tmp_path, tmp_path, "--rearchive", "T000001", base=False)
    assert code == 2 and needle in text
    assert not (tmp_path / "runs" / "T000001").exists()
    assert len(tracker_lines(tmp_path)) == 1


@pytest.mark.parametrize("count", [0, 91, 92])
def test_incomplete_data_refused(tmp_path, store, count):
    if count:
        _save(store, count)
    with pytest.warns(UserWarning):
        code, text = cli(tmp_path, tmp_path, *RULES, "--funding", "historical")
    assert code == 2 and "tidak menutup rentang" in text
    assert not (tmp_path / "tracker.jsonl").exists()


@pytest.mark.parametrize(
    "flags",
    [
        ["historical", "--funding-pct", "0"],
        ["none", "--funding-pct", "0.1"],
        ["fixed"],
        ["historical", "--market", "spot"],
    ],
)
def test_conflicting_flags(tmp_path, flags):
    code, text = cli(tmp_path, tmp_path, *RULES, "--funding", *flags)
    assert code == 2 and "funding" in text.lower()
    assert not (tmp_path / "tracker.jsonl").exists()


@pytest.mark.parametrize(
    "flags,mode",
    [
        ([], "none"),
        (["--funding", "none"], "none"),
        (["--funding-pct", "0"], "none"),
        (["--funding-pct", "0.01"], "fixed"),
        (["--funding", "fixed", "--funding-pct", "0.01"], "fixed"),
    ],
)
def test_old_records(tmp_path, store, flags, mode):
    code, text = cli(tmp_path, tmp_path, *RULES, *flags, "--no-archive")
    assert code == 0, text
    record = json.loads(tracker_lines(tmp_path)[0])
    assert record["funding_mode"] == mode
    phrase = "funding tetap 0,0100% per 8 jam" if mode == "fixed" else "funding tidak dihitung"
    assert costs_text(record).endswith(phrase)
    rewrite_record(tmp_path, lambda r: r.pop("funding_mode"))
    code, text = cli(tmp_path, tmp_path, "--rearchive", "T000001", base=False)
    assert code == 0, text


def test_direct_runner_records_manual_history(tmp_path):
    bars = random_bars(200, seed=5)
    events = tuple((T0 + HOUR * i, 0.001) for i in range(205))
    report = run_strategy(
        bars,
        get_strategy("donchian_breakout"),
        None,
        BacktestConfig(FILTERS, funding_events=events),
        TestTracker(tmp_path / "tracker.jsonl"),
        family="buatan",
        hypothesis="cek biaya",
    )
    record = report.record
    assert record["funding_count"] == 200
    assert record["funding_sha256"] is None
    assert len(record["funding_events_sha256"]) == 64
    assert record["metrics"]["funding"] != 0
    assert costs_text(record).endswith("funding historis Binance, 200 kejadian")
