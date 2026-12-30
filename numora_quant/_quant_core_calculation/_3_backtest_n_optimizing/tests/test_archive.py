"""Arsip trade dan kurva modal harian per nomor catatan, kaitnya di CLI, dan `--rearchive` (reproduksi).

Semua data buatan (2024, di luar holdout); tracker, store, dan folder arsip ada di folder sementara tes.
"""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io.kline_store import rows_to_frame, write_klines
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import archive as archive_module
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.archive import (
    EQUITY_FILE,
    META_FILE,
    SCHEMA_VERSION,
    TRADES_FILE,
    ArchiveError,
    RunArchive,
    check_against_record,
    daily_equity,
    daily_returns,
    equity_points,
    has_run,
    list_runs,
    load_run,
    parse_record_time,
    save_run,
    validate_id,
)
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.cli import git_state, main
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.engine import TRADE_COLUMNS
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.runner import record_folds
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.tracker import TestTracker

from ._helpers import DAY, HOUR, MINUTE, T0, random_bars, raw_klines

NOW = datetime(2026, 12, 30, 5, 0, tzinfo=UTC)
RULES = ["--step", "0.001", "--min-qty", "0.001", "--min-notional", "5"]
WF = [
    "--walk-forward", "--grid", "entry_period=10,20", "--grid", "atr_mult=1.5,3", "--param", "exit_period=5",
    "--train-days", "12", "--test-days", "6", "--min-train-trades", "3",
]  # fmt: skip
# Kolom yang ditambahkan CLI sejak arsip ada; catatan lama (mis. T000016) tidak punya.
NEW_FIELDS = (
    "filters", "max_hold_bars", "load_start", "load_end", "git_commit", "git_dirty",
    "train_days", "test_days", "step_days", "anchored",
)  # fmt: skip


@pytest.fixture(scope="module")
def store(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """31 hari candle 1 menit buatan mulai 1 Jan 2024 (jalan acak, seed tetap)."""
    root = tmp_path_factory.mktemp("store")
    bars = random_bars(31 * 1440, seed=5, step=MINUTE, vol=0.0007)
    write_klines(root, rows_to_frame(raw_klines(bars)), "BTCUSDT", "1m")
    return root


def cli(store: Path, tmp_path: Path, *extra: str, base: bool = True) -> tuple[int, str]:
    lines: list[str] = []
    argv = [
        "--data-dir",
        str(store),
        "--tracker",
        str(tmp_path / "tracker.jsonl"),
        "--runs-dir",
        str(tmp_path / "runs"),
    ]
    if base:
        argv += ["--strategy", "donchian_breakout", "--tf", "60", "--start", "2024-01-01", "--end", "2024-01-31"]
        argv += ["--hypothesis", "Breakout menutup biaya; lulus bila checklist LAYAK", "--param", "entry_period=12"]
    code = main([*argv, *extra], out=lines.append, now=NOW)
    return code, "\n".join(lines)


def tracker_lines(tmp_path: Path) -> list[str]:
    return (tmp_path / "tracker.jsonl").read_text(encoding="utf-8").splitlines()


def rewrite_record(tmp_path: Path, change: Any) -> None:
    """Ubah catatan di tracker SEMENTARA tes (tracker sungguhan tidak pernah diedit)."""
    path = tmp_path / "tracker.jsonl"
    records = [json.loads(line) for line in tracker_lines(tmp_path)]
    for record in records:
        change(record)
    path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")


def make_old_style(record: dict[str, Any]) -> None:
    for name in NEW_FIELDS:
        record.pop(name, None)


# --- bahan sintetis untuk save/load --------------------------------------------------------------------------


def synthetic_trades(n: int = 3, *, walk_forward: bool = False) -> pd.DataFrame:
    """Trade buatan dengan semua kolom mesin; biaya tiap trade = 1 + 0,5 + 0,25 = 1,75."""
    rows = []
    for i in range(n):
        row: dict[str, Any] = {name: float(i) for name in TRADE_COLUMNS}
        row.update(
            signal_time=T0 + i * HOUR,
            entry_time=T0 + (i + 1) * HOUR,
            exit_time=T0 + (i + 2) * HOUR,
            side="LONG" if i % 2 == 0 else "SHORT",
            exit_reason="STOP",
            bound_by="RISK",
            bars_held=1,
            fees=1.0,
            slippage_cost=0.5,
            funding=0.25,
        )
        rows.append(row)
    frame = pd.DataFrame(rows, columns=list(TRADE_COLUMNS))
    if walk_forward:
        frame.insert(0, "fold", [i // 2 for i in range(n)])
    return frame


def synthetic_equity() -> pd.DataFrame:
    """Kurva per candle 1 jam selama 2 hari: ekuitas 1000 + jam ke-k (k = 0..47), lalu 1100 di candle terakhir."""
    times = [T0 + k * HOUR + HOUR - 1 for k in range(48)]
    values = [1000.0 + k for k in range(48)]
    values[-1] = 1100.0
    return pd.DataFrame({"time_ms": times, "equity": values})


def synthetic_record(**changes: Any) -> dict[str, Any]:
    """Catatan yang cocok dengan `synthetic_trades(3)` dan `synthetic_equity()`.

    Hitungan tangan: ekuitas awal 1000, akhir 1100 -> return 10 %. Biaya 3 trade x 1,75 = 5,25.
    """
    record: dict[str, Any] = {
        "id": "T000007",
        "kind": "backtest",
        "strategy": "donchian_breakout",
        "n_tests": 1,
        "data_start": "2024-01-01 00:00",
        "data_end": "2024-01-03 00:00",
        "touches_holdout": False,
        "initial_equity": 1000.0,
        "n_trades": 3,
        "total_cost": 5.25,
        "metrics": {"n_trades": 3, "final_equity": 1100.0, "total_cost": 5.25, "net_return_pct": 10.0},
    }
    record.update(changes)
    return record


def save_synthetic(root: Path, **changes: Any) -> Path:
    return save_run(root, synthetic_record(**changes), synthetic_trades(), synthetic_equity())


# --- nomor catatan -------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad", ["", "../x", "T00001", "T0000123", "t000001", "T000001\n", "T000001/../x", "../T000001", None, 16, "T00001a"]
)
def test_odd_ids_are_refused_so_paths_cannot_escape(tmp_path: Path, bad: Any) -> None:
    with pytest.raises(ArchiveError, match="tidak sah"):
        validate_id(bad)
    with pytest.raises(ArchiveError, match="tidak sah"):
        load_run(tmp_path, bad)
    with pytest.raises(ArchiveError, match="tidak sah"):
        save_run(tmp_path, synthetic_record(id=bad), synthetic_trades(), synthetic_equity())
    assert list(tmp_path.iterdir()) == []


def test_valid_id_passes() -> None:
    assert validate_id("T000016") == "T000016"


# --- kurva harian (hitungan tangan) --------------------------------------------------------------------------


def test_daily_equity_keeps_start_point_and_last_value_of_each_utc_day() -> None:
    """Hari 1: jam 0..23 -> nilai terakhir 1023 (pukul 23:59:59.999). Hari 2: jam 24..47 -> 1100."""
    out = daily_equity(synthetic_equity(), initial_equity=1000.0, start_ms=T0)
    assert out["time_ms"].tolist() == [T0, T0 + DAY - 1, T0 + 2 * DAY - 1]
    assert out["equity"].tolist() == [1000.0, 1023.0, 1100.0]
    assert out.dtypes.to_dict() == {"time_ms": "int64", "equity": "float64"}


def test_daily_equity_uses_utc_day_not_the_point_order() -> None:
    """Titik tidak urut tetap diringkas per hari UTC; titik 00:00 hari kedua masuk hari kedua."""
    frame = pd.DataFrame({"time_ms": [T0 + DAY, T0 + 5, T0 + DAY - 1], "equity": [3.0, 1.0, 2.0]})
    out = daily_equity(frame, initial_equity=10.0, start_ms=T0)
    assert out["time_ms"].tolist() == [T0, T0 + DAY - 1, T0 + DAY]
    assert out["equity"].tolist() == [10.0, 2.0, 3.0]


def test_daily_equity_is_idempotent_and_handles_empty_curve() -> None:
    once = daily_equity(synthetic_equity(), initial_equity=1000.0, start_ms=T0)
    pd.testing.assert_frame_equal(daily_equity(once, initial_equity=1000.0, start_ms=T0), once)
    empty = pd.DataFrame({"time_ms": pd.Series(dtype="int64"), "equity": pd.Series(dtype=float)})
    out = daily_equity(empty, initial_equity=500.0, start_ms=T0)
    assert out["time_ms"].tolist() == [T0] and out["equity"].tolist() == [500.0]


def test_daily_returns_and_chart_points_by_hand(tmp_path: Path) -> None:
    """Return hari 1 = 1023/1000 - 1 = 0,023; hari 2 = 1100/1023 - 1."""
    save_synthetic(tmp_path)
    loaded = load_run(tmp_path, "T000007")
    returns = daily_returns(loaded)
    assert returns.tolist() == pytest.approx([0.023, 1100.0 / 1023.0 - 1.0], rel=1e-12)
    assert [str(day.date()) for day in returns.index] == ["2024-01-01", "2024-01-02"]
    times, values = equity_points(loaded)
    assert times == [T0, T0 + DAY - 1, T0 + 2 * DAY - 1]
    assert values == [1000.0, 1023.0, 1100.0]
    assert all(type(t) is int for t in times) and all(type(v) is float for v in values)


# --- simpan dan baca -----------------------------------------------------------------------------------------


def test_round_trip_is_exact(tmp_path: Path) -> None:
    trades = synthetic_trades(4, walk_forward=True)
    record = synthetic_record(kind="walk_forward", n_trades=4, total_cost=7.0)
    record["metrics"].update(n_trades=4, total_cost=7.0)
    path = save_run(tmp_path, record, trades, synthetic_equity())
    assert path == tmp_path / "T000007"
    assert sorted(p.name for p in path.iterdir()) == sorted([TRADES_FILE, EQUITY_FILE, META_FILE])
    loaded = load_run(tmp_path, "T000007")
    assert isinstance(loaded, RunArchive) and loaded.path == path
    pd.testing.assert_frame_equal(loaded.trades, trades, check_exact=True)
    pd.testing.assert_frame_equal(
        loaded.equity, daily_equity(synthetic_equity(), initial_equity=1000.0, start_ms=T0), check_exact=True
    )
    meta = loaded.meta
    assert meta["n_trades"] == 4 and meta["total_cost"] == 7.0
    assert meta["initial_equity"] == 1000.0 and meta["final_equity"] == 1100.0
    assert meta["net_return_pct"] == pytest.approx(10.0, rel=1e-12)
    assert meta["schema_version"] == SCHEMA_VERSION and meta["touches_holdout"] is False
    assert set(meta["sha256"]) == {TRADES_FILE, EQUITY_FILE}
    assert has_run(tmp_path, "T000007") and not has_run(tmp_path, "T000008")
    assert list_runs(tmp_path) == ["T000007"]


def test_empty_trade_list_round_trips(tmp_path: Path) -> None:
    trades = pd.DataFrame(columns=list(TRADE_COLUMNS))
    flat = pd.DataFrame({"time_ms": [T0 + HOUR - 1], "equity": [1000.0]})
    record = synthetic_record(n_trades=0, total_cost=0.0)
    record["metrics"] = {"n_trades": 0, "final_equity": 1000.0, "total_cost": 0.0, "net_return_pct": 0.0}
    save_run(tmp_path, record, trades, flat)
    loaded = load_run(tmp_path, "T000007")
    assert loaded.trades.empty and list(loaded.trades.columns) == list(TRADE_COLUMNS)
    assert daily_returns(loaded).tolist() == [0.0]


def test_walk_forward_archive_needs_fold_column(tmp_path: Path) -> None:
    with pytest.raises(ArchiveError, match="fold"):
        save_run(tmp_path, synthetic_record(kind="walk_forward"), synthetic_trades(), synthetic_equity())
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("kind", ["legacy", "holdout_open", "model_eval", None])
def test_only_backtest_and_walk_forward_are_archived(tmp_path: Path, kind: Any) -> None:
    with pytest.raises(ArchiveError, match="Hanya catatan"):
        save_synthetic(tmp_path, kind=kind)


def test_existing_archive_is_not_overwritten_unless_asked(tmp_path: Path) -> None:
    save_synthetic(tmp_path)
    first = (tmp_path / "T000007" / META_FILE).read_text(encoding="utf-8")
    with pytest.raises(ArchiveError, match="sudah ada"):
        save_synthetic(tmp_path)
    assert (tmp_path / "T000007" / META_FILE).read_text(encoding="utf-8") == first
    trades = synthetic_trades(2)
    record = synthetic_record(n_trades=2, total_cost=3.5)
    record["metrics"].update(n_trades=2, total_cost=3.5)
    save_run(tmp_path, record, trades, synthetic_equity(), overwrite=True)
    assert load_run(tmp_path, "T000007").meta["n_trades"] == 2
    assert [p.name for p in tmp_path.iterdir()] == ["T000007"]  # tidak ada sisa folder sementara


def test_mismatch_with_record_writes_nothing(tmp_path: Path) -> None:
    record = synthetic_record()
    record["metrics"]["final_equity"] = 1100.5
    with pytest.raises(ArchiveError, match="final_equity"):
        save_run(tmp_path, record, synthetic_trades(), synthetic_equity())
    assert not tmp_path.exists() or list(tmp_path.iterdir()) == []


def test_failure_while_writing_leaves_no_half_archive(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    real = pd.DataFrame.to_parquet

    def fail_on_equity(self: pd.DataFrame, path: Any, *args: Any, **kwargs: Any) -> Any:
        if str(path).endswith(EQUITY_FILE):
            raise OSError("disk penuh")
        return real(self, path, *args, **kwargs)

    monkeypatch.setattr(pd.DataFrame, "to_parquet", fail_on_equity)
    with pytest.raises(OSError, match="disk penuh"):
        save_synthetic(tmp_path)
    assert list(tmp_path.iterdir()) == []
    assert list_runs(tmp_path) == []


def test_failure_while_overwriting_keeps_the_old_archive(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    save_synthetic(tmp_path)
    before = load_run(tmp_path, "T000007").meta

    def broken(*args: Any, **kwargs: Any) -> Any:
        raise OSError("rusak")

    monkeypatch.setattr(pd.DataFrame, "to_parquet", broken)
    with pytest.raises(OSError):
        save_run(tmp_path, synthetic_record(), synthetic_trades(), synthetic_equity(), overwrite=True)
    assert load_run(tmp_path, "T000007").meta == before
    assert [p.name for p in tmp_path.iterdir()] == ["T000007"]


def test_list_runs_ignores_temp_and_foreign_folders(tmp_path: Path) -> None:
    assert list_runs(tmp_path / "tidak_ada") == []
    save_synthetic(tmp_path)
    save_synthetic(tmp_path, id="T000003")
    (tmp_path / ".T000009.abc.tmp").mkdir()
    (tmp_path / "T000010").mkdir()  # tanpa meta.json
    (tmp_path / "catatan").mkdir()
    assert list_runs(tmp_path) == ["T000003", "T000007"]


# --- arsip rusak ---------------------------------------------------------------------------------------------


def edit_meta(root: Path, change: Any) -> None:
    path = root / "T000007" / META_FILE
    meta = json.loads(path.read_text(encoding="utf-8"))
    change(meta)
    path.write_text(json.dumps(meta), encoding="utf-8")


def test_truncated_parquet_is_detected(tmp_path: Path) -> None:
    save_synthetic(tmp_path)
    path = tmp_path / "T000007" / TRADES_FILE
    path.write_bytes(path.read_bytes()[:-40])
    with pytest.raises(ArchiveError, match="sha256"):
        load_run(tmp_path, "T000007")


def test_swapped_but_valid_parquet_is_detected_by_sha(tmp_path: Path) -> None:
    save_synthetic(tmp_path)
    synthetic_trades(2).to_parquet(tmp_path / "T000007" / TRADES_FILE, index=False)
    with pytest.raises(ArchiveError, match=r"rusak atau sudah diganti"):
        load_run(tmp_path, "T000007")


def test_wrong_sha_in_meta_is_detected(tmp_path: Path) -> None:
    save_synthetic(tmp_path)
    edit_meta(tmp_path, lambda m: m["sha256"].update({EQUITY_FILE: "0" * 64}))
    with pytest.raises(ArchiveError, match=EQUITY_FILE):
        load_run(tmp_path, "T000007")


def test_garbage_with_matching_sha_is_not_parquet(tmp_path: Path) -> None:
    save_synthetic(tmp_path)
    path = tmp_path / "T000007" / EQUITY_FILE
    path.write_bytes(b"bukan parquet")
    sha = archive_module._sha256(path)
    edit_meta(tmp_path, lambda m: m["sha256"].update({EQUITY_FILE: sha}))
    with pytest.raises(ArchiveError, match="tidak bisa dibaca sebagai parquet"):
        load_run(tmp_path, "T000007")


def test_missing_parquet_and_missing_archive(tmp_path: Path) -> None:
    with pytest.raises(ArchiveError, match="tidak ditemukan"):
        load_run(tmp_path, "T000007")
    save_synthetic(tmp_path)
    (tmp_path / "T000007" / EQUITY_FILE).unlink()
    with pytest.raises(ArchiveError, match="hilang"):
        load_run(tmp_path, "T000007")


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda m: m.update(schema_version=2), "Versi skema"),
        (lambda m: m.pop("sha256"), "tidak lengkap"),
        (lambda m: m.update(sha256="abc"), "sha256 tidak sah"),
        (lambda m: m.update(id="T000008"), "berisi nomor"),
        (lambda m: m.update(n_trades=5), "meta.json menyebut 5"),
        (lambda m: m.update(final_equity=1200.0), "ekuitas akhir"),
    ],
)
def test_inconsistent_meta_is_refused(tmp_path: Path, change: Any, message: str) -> None:
    save_synthetic(tmp_path)
    edit_meta(tmp_path, change)
    with pytest.raises(ArchiveError, match=message):
        load_run(tmp_path, "T000007")


@pytest.mark.parametrize("payload", ["{rusak", "[1, 2]", "\udcff"])
def test_broken_meta_json_is_refused(tmp_path: Path, payload: str) -> None:
    save_synthetic(tmp_path)
    path = tmp_path / "T000007" / META_FILE
    if payload == "\udcff":
        path.write_bytes(b"\xff\xfe")
    else:
        path.write_text(payload, encoding="utf-8")
    with pytest.raises(ArchiveError, match="rusak"):
        load_run(tmp_path, "T000007")


def test_wrong_columns_in_parquet_are_refused(tmp_path: Path) -> None:
    save_synthetic(tmp_path)
    folder = tmp_path / "T000007"
    pd.DataFrame({"time_ms": [T0], "nilai": [1.0]}).to_parquet(folder / EQUITY_FILE, index=False)
    synthetic_trades().drop(columns=["net_pnl"]).to_parquet(folder / TRADES_FILE, index=False)
    sha = {name: archive_module._sha256(folder / name) for name in (TRADES_FILE, EQUITY_FILE)}
    edit_meta(tmp_path, lambda m: m.update(sha256=sha))
    with pytest.raises(ArchiveError, match="net_pnl"):
        load_run(tmp_path, "T000007")
    synthetic_trades().to_parquet(folder / TRADES_FILE, index=False)
    sha[TRADES_FILE] = archive_module._sha256(folder / TRADES_FILE)
    edit_meta(tmp_path, lambda m: m.update(sha256=sha))
    with pytest.raises(ArchiveError, match="kolom harus time_ms, equity"):
        load_run(tmp_path, "T000007")


def test_holdout_archive_needs_explicit_permission(tmp_path: Path) -> None:
    save_synthetic(tmp_path, touches_holdout=True)
    with pytest.raises(ArchiveError, match="holdout"):
        load_run(tmp_path, "T000007")
    assert load_run(tmp_path, "T000007", allow_holdout=True).meta["touches_holdout"] is True


# --- check_against_record ------------------------------------------------------------------------------------


def good_meta(**changes: Any) -> dict[str, Any]:
    meta: dict[str, Any] = {
        "id": "T000007", "strategy": "donchian_breakout", "kind": "backtest", "n_trades": 3,
        "initial_equity": 1000.0, "final_equity": 1100.0, "total_cost": 5.25, "net_return_pct": 10.0,
        "touches_holdout": False,
    }  # fmt: skip
    meta.update(changes)
    return meta


def test_check_against_record_accepts_rounding_noise_only() -> None:
    assert check_against_record(good_meta(), synthetic_record()) == []
    noise = good_meta(final_equity=1100.0 * (1 + 1e-13), net_return_pct=10.0 + 1e-12)
    assert check_against_record(noise, synthetic_record()) == []
    assert any("final_equity" in p for p in check_against_record(good_meta(final_equity=1100.01), synthetic_record()))
    assert any("total_cost" in p for p in check_against_record(good_meta(total_cost=5.3), synthetic_record()))


@pytest.mark.parametrize(
    "changes",
    [
        {"n_trades": 4},
        {"n_trades": 2.5},
        {"n_trades": True},
        {"n_trades": None},
        {"id": "T000008"},
        {"strategy": "tsmom"},
        {"kind": "walk_forward"},
        {"touches_holdout": True},
        {"initial_equity": 999.0},
        {"net_return_pct": math.nan},
        {"final_equity": None},
        {"total_cost": "5.25"},
    ],
)
def test_check_against_record_reports_every_difference(changes: dict[str, Any]) -> None:
    problems = check_against_record(good_meta(**changes), synthetic_record())
    assert len(problems) == 1 and problems[0].startswith(next(iter(changes)))


def test_check_reads_top_level_numbers_when_metrics_are_absent() -> None:
    record = synthetic_record(final_equity=1100.0, net_return_pct=10.0)
    del record["metrics"]
    assert check_against_record(good_meta(), record) == []


def test_parse_record_time() -> None:
    assert parse_record_time("2024-01-01 00:00") == T0
    assert parse_record_time("2024-01-02 01:30") == T0 + DAY + HOUR + 30 * MINUTE
    for bad in ("2024-01-01", None, "kemarin"):
        with pytest.raises(ArchiveError, match="Waktu"):
            parse_record_time(bad)


# --- kait di CLI ---------------------------------------------------------------------------------------------


def test_backtest_cli_archives_after_recording(store: Path, tmp_path: Path) -> None:
    code, text = cli(store, tmp_path, *RULES)
    assert code == 0, text
    assert "Arsip: " in text and text.rstrip().endswith("T000001")
    record = TestTracker(tmp_path / "tracker.jsonl").records()[0]
    loaded = load_run(tmp_path / "runs", "T000001")
    assert loaded.meta["n_trades"] == record["n_trades"] == len(loaded.trades) > 0
    assert check_against_record(loaded.meta, record) == []
    # 31 hari -> titik awal + 31 titik harian.
    assert len(loaded.equity) == 32 and loaded.equity["time_ms"].iloc[0] == T0
    # Isian baru untuk reproduksi.
    assert record["filters"]["step_size"] == "0.001" and record["filters"]["min_notional"] == "5"
    assert record["max_hold_bars"] is None
    assert (record["load_start"], record["load_end"]) == ("2024-01-01", "2024-01-31")
    assert "git_commit" in record and "git_dirty" in record


def test_no_archive_flag_skips_archive(store: Path, tmp_path: Path) -> None:
    code, text = cli(store, tmp_path, *RULES, "--no-archive")
    assert code == 0, text
    assert "Arsip" not in text and list_runs(tmp_path / "runs") == []
    assert len(tracker_lines(tmp_path)) == 1


def test_archive_failure_keeps_the_record_and_exits_1(store: Path, tmp_path: Path) -> None:
    save_synthetic(tmp_path / "runs", id="T000001")  # nomor yang akan dipakai catatan berikutnya sudah terisi
    code, text = cli(store, tmp_path, *RULES)
    assert code == 1
    assert "Arsip GAGAL" in text and "--rearchive" in text
    assert len(tracker_lines(tmp_path)) == 1


def test_walk_forward_cli_archives_with_fold_column(store: Path, tmp_path: Path) -> None:
    code, text = cli(store, tmp_path, *RULES, *WF)
    assert code == 0, text
    record = TestTracker(tmp_path / "tracker.jsonl").records()[0]
    loaded = load_run(tmp_path / "runs", "T000001")
    assert "fold" in loaded.trades.columns and loaded.meta["kind"] == "walk_forward"
    assert (record["train_days"], record["test_days"], record["step_days"], record["anchored"]) == (12, 6, None, False)
    # Titik awal kurva = awal jendela uji pertama (1 Jan + 12 hari latih).
    assert loaded.equity["time_ms"].iloc[0] == T0 + 12 * DAY


def test_git_state_without_git_is_empty_not_an_error(tmp_path: Path) -> None:
    assert git_state(tmp_path / "bukan_repo") == {"git_commit": "", "git_dirty": None}


# --- --rearchive ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("extra", [(), tuple(WF)])
def test_rearchive_reproduces_old_style_record_without_new_tracker_lines(
    store: Path, tmp_path: Path, extra: tuple[str, ...]
) -> None:
    code, text = cli(store, tmp_path, *RULES, *extra, "--no-archive")
    assert code == 0, text
    rewrite_record(tmp_path, make_old_style)  # seperti T000005/T000016: tanpa filters dan rentang muat
    before = tracker_lines(tmp_path)
    code, text = cli(store, tmp_path, "--rearchive", "T000001", *RULES, base=False)
    assert code == 0, text
    assert "Bukan pengujian baru" in text and "Arsip: " in text
    assert tracker_lines(tmp_path) == before
    record = TestTracker(tmp_path / "tracker.jsonl").records()[0]
    loaded = load_run(tmp_path / "runs", "T000001")
    assert check_against_record(loaded.meta, record) == []
    assert len(loaded.trades) == record["n_trades"] > 0


def test_rearchive_matches_the_archive_written_by_the_original_run(store: Path, tmp_path: Path) -> None:
    code, text = cli(store, tmp_path, *RULES, *WF)
    assert code == 0, text
    original = load_run(tmp_path / "runs", "T000001")
    code, text = cli(store, tmp_path, "--rearchive", "T000001", base=False)  # aturan bursa dari catatan baru
    assert code == 2 and "sudah ada" in text
    code, text = cli(store, tmp_path, "--rearchive", "T000001", "--overwrite-archive", base=False)
    assert code == 0, text
    again = load_run(tmp_path / "runs", "T000001")
    pd.testing.assert_frame_equal(again.trades, original.trades, check_exact=True)
    pd.testing.assert_frame_equal(again.equity, original.equity, check_exact=True)
    assert len(tracker_lines(tmp_path)) == 1


@pytest.mark.parametrize(
    "tamper",
    [
        lambda r: r.update(n_trades=r["n_trades"] + 1) or r["metrics"].update(n_trades=r["n_trades"]),
        lambda r: r["metrics"].update(final_equity=r["metrics"]["final_equity"] + 0.01),
        lambda r: r["metrics"].update(total_cost=r["metrics"]["total_cost"] * 1.001),
        lambda r: r["metrics"].update(net_return_pct=r["metrics"]["net_return_pct"] + 0.001),
        lambda r: r.update(rejections={"KILL_SWITCH": 99}),
    ],
)
def test_rearchive_fails_and_saves_nothing_when_record_numbers_differ(store: Path, tmp_path: Path, tamper: Any) -> None:
    code, text = cli(store, tmp_path, *RULES, "--no-archive")
    assert code == 0, text
    rewrite_record(tmp_path, tamper)
    before = tracker_lines(tmp_path)
    code, text = cli(store, tmp_path, "--rearchive", "T000001", base=False)
    assert code == 2 and "TIDAK cocok" in text, text
    assert list_runs(tmp_path / "runs") == [] and not (tmp_path / "runs").exists()
    assert tracker_lines(tmp_path) == before


def test_rearchive_with_wrong_exchange_rules_fails(store: Path, tmp_path: Path) -> None:
    code, text = cli(store, tmp_path, *RULES, "--no-archive")
    assert code == 0, text
    rewrite_record(tmp_path, make_old_style)
    code, text = cli(
        store, tmp_path, "--rearchive", "T000001", "--step", "0.001", "--min-qty", "0.001", "--min-notional", "5000",
        base=False,
    )  # fmt: skip
    assert code == 2 and "TIDAK cocok" in text
    assert list_runs(tmp_path / "runs") == []


def test_rearchive_walk_forward_checks_folds(store: Path, tmp_path: Path) -> None:
    code, text = cli(store, tmp_path, *RULES, *WF, "--no-archive")
    assert code == 0, text

    def swap_params(record: dict[str, Any]) -> None:
        fold = next(f for f in record["folds"] if f["params"] is not None)
        fold["params"]["entry_period"] = 999

    rewrite_record(tmp_path, swap_params)
    code, text = cli(store, tmp_path, "--rearchive", "T000001", base=False)
    assert code == 2 and "params" in text
    assert list_runs(tmp_path / "runs") == []


def test_rearchive_old_record_without_rules_asks_for_them(store: Path, tmp_path: Path) -> None:
    code, text = cli(store, tmp_path, *RULES, "--no-archive")
    assert code == 0, text
    rewrite_record(tmp_path, make_old_style)
    code, text = cli(store, tmp_path, "--rearchive", "T000001", base=False)
    assert code == 2 and "Aturan ukuran order bursa wajib diisi" in text


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        (["--rearchive", "../x"], "tidak sah"),
        (["--rearchive", "T000009"], "tidak ada"),
        (["--rearchive", "T000001", "--param", "entry_period=5"], "--param"),
        (["--rearchive", "T000001", "--strategy", "tsmom"], "--strategy"),
        (["--rearchive", "T000001", "--fee-pct", "0.1", "--walk-forward"], "--fee-pct, --walk-forward"),
    ],
)
def test_rearchive_bad_input(store: Path, tmp_path: Path, extra: list[str], message: str) -> None:
    code, text = cli(store, tmp_path, *RULES, "--no-archive")
    assert code == 0, text
    code, text = cli(store, tmp_path, *extra, base=False)
    assert code == 2 and message in text, text
    assert len(tracker_lines(tmp_path)) == 1


def test_rearchive_refuses_holdout_and_other_kinds(store: Path, tmp_path: Path) -> None:
    code, text = cli(store, tmp_path, *RULES, "--no-archive")
    assert code == 0, text
    rewrite_record(tmp_path, lambda r: r.update(touches_holdout=True))
    code, text = cli(store, tmp_path, "--rearchive", "T000001", base=False)
    assert code == 2 and "holdout" in text
    rewrite_record(tmp_path, lambda r: r.update(touches_holdout=False, kind="legacy"))
    code, text = cli(store, tmp_path, "--rearchive", "T000001", base=False)
    assert code == 2 and "legacy" in text


def test_rearchive_refuses_range_not_on_midnight(store: Path, tmp_path: Path) -> None:
    code, text = cli(store, tmp_path, *RULES, "--no-archive")
    assert code == 0, text

    def odd_range(record: dict[str, Any]) -> None:
        make_old_style(record)
        record["data_start"] = "2024-01-01 01:00"

    rewrite_record(tmp_path, odd_range)
    code, text = cli(store, tmp_path, "--rearchive", "T000001", *RULES, base=False)
    assert code == 2 and "00:00 UTC" in text
    # Dengan --start/--end eksplisit, awal data tetap harus sama dengan catatan.
    code, text = cli(
        store, tmp_path, "--rearchive", "T000001", *RULES, "--start", "2024-01-01", "--end", "2024-01-31", base=False
    )
    assert code == 2 and "awal data" in text


def test_record_folds_rebuilds_boundaries() -> None:
    record = {
        "id": "T000016",
        "folds": [
            {
                "fold": 0,
                "train_start": "2024-01-01 00:00",
                "test_start": "2024-01-13 00:00",
                "test_end": "2024-01-19 00:00",
            }
        ],
    }
    (fold,) = record_folds(record)
    assert (fold.index, fold.train_start_ms, fold.train_end_ms) == (0, T0, T0 + 12 * DAY)
    assert (fold.test_start_ms, fold.test_end_ms) == (T0 + 12 * DAY, T0 + 18 * DAY)
    with pytest.raises(ValueError, match="lipatan"):
        record_folds({"id": "T000001", "folds": []})


def test_parser_still_requires_hypothesis_outside_rearchive(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--strategy", "donchian_breakout", "--tf", "60", "--start", "2024-01-01", "--end", "2024-01-05"])
    assert exc.value.code == 2
    assert "--hypothesis" in capsys.readouterr().err


def test_daily_point_never_uses_later_data() -> None:
    """Tanpa look-ahead: mengubah titik sesudah akhir hari D tidak mengubah nilai harian sampai hari D."""
    base = synthetic_equity()
    later = base.copy()
    later.loc[later["time_ms"] > T0 + DAY - 1, "equity"] = 1.0
    first = daily_equity(base, initial_equity=1000.0, start_ms=T0)
    second = daily_equity(later, initial_equity=1000.0, start_ms=T0)
    pd.testing.assert_frame_equal(first.iloc[:2], second.iloc[:2])
    assert second["equity"].iloc[2] == 1.0
