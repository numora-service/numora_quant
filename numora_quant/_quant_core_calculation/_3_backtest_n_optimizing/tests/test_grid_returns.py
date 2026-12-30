"""Matriks return grid walk-forward, PBO-nya di catatan, arsipnya, kait CLI, dan pengali skor jendela uji.

Semua data buatan (2024, di luar holdout); tracker, store, dan folder arsip ada di folder sementara tes.
"""

from __future__ import annotations

import dataclasses
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io.kline_store import rows_to_frame, write_klines
from numora_quant._quant_core_calculation._2_strategy.strategies import get_strategy
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import strategy_view as sv
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.archive import (
    GRID_FILE,
    META_FILE,
    ArchiveError,
    check_grid,
    grid_columns,
    load_run,
    save_run,
)
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.cli import main
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.engine import BacktestConfig, BacktestResult
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.pbo import (
    NO_ROWS,
    ONE_CONFIG,
    compute_pbo,
    grid_pbo,
)
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.report import format_report
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.runner import run_walk_forward
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.tracker import TestTracker
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.walkforward import (
    GRID_KEYS,
    grid_column,
    make_folds,
    walk_forward,
    window_daily_returns,
)

from ._helpers import DAY, FILTERS, HOUR, MINUTE, T0, random_bars, raw_klines
from .test_archive import synthetic_equity, synthetic_record, synthetic_trades

CONFIG = BacktestConfig(filters=FILTERS)
NOW = datetime(2026, 12, 30, 11, 0, tzinfo=UTC)
GRID: dict[str, list[Any]] = {"entry_period": [10, 20, 40], "atr_mult": [1.5, 3.0]}
RULES = ["--step", "0.001", "--min-qty", "0.001", "--min-notional", "5"]
WF = [
    "--walk-forward", "--grid", "entry_period=10,20", "--grid", "atr_mult=1.5,3", "--param", "exit_period=5",
    "--train-days", "12", "--test-days", "6", "--min-train-trades", "3",
]  # fmt: skip


@pytest.fixture(scope="module")
def runs() -> dict[str, Any]:
    bars = random_bars(24 * 120, seed=11)
    folds = make_folds(T0, T0 + 120 * DAY, train_days=40, test_days=20)
    spec = get_strategy("donchian_breakout")
    plain = walk_forward(bars, spec, GRID, CONFIG, folds, min_train_trades=5)
    full = walk_forward(bars, spec, GRID, CONFIG, folds, min_train_trades=5, grid_returns=True)
    return {"bars": bars, "folds": folds, "spec": spec, "plain": plain, "full": full}


# --- mesin walk-forward --------------------------------------------------------------------------------------


def test_matriks_grid_tidak_mengubah_hasil_yang_dilaporkan(runs: dict[str, Any]) -> None:
    plain, full = runs["plain"], runs["full"]
    assert plain.grid_returns is None and plain.grid_combos is None and plain.n_grid_runs == 0
    pd.testing.assert_frame_equal(full.combined.trades, plain.combined.trades, check_exact=True)
    pd.testing.assert_frame_equal(full.combined.equity, plain.combined.equity, check_exact=True)
    pd.testing.assert_frame_equal(full.folds, plain.folds, check_exact=True)
    assert full.n_train_runs == plain.n_train_runs and full.combined.final_equity == plain.combined.final_equity


def test_matriks_grid_satu_baris_per_hari_uji_dan_satu_kolom_per_kombinasi(runs: dict[str, Any]) -> None:
    full, folds = runs["full"], runs["folds"]
    grid = full.grid_returns
    assert list(grid.columns) == [*GRID_KEYS, *(grid_column(i) for i in range(6))]
    assert grid_column(0) == "c000" and grid_column(12) == "c012"
    assert len(grid) == 4 * 20 and grid["fold"].tolist() == [f for f in range(4) for _ in range(20)]
    assert grid["time_ms"].tolist() == [folds[0].test_start_ms + k * DAY for k in range(80)]
    assert np.isfinite(grid.drop(columns=list(GRID_KEYS)).to_numpy()).all()
    assert len(full.grid_combos) == 6 and full.grid_combos[0]["entry_period"] == 10
    assert [c["atr_mult"] for c in full.grid_combos] == [1.5, 3.0, 1.5, 3.0, 1.5, 3.0]
    chosen = int(full.folds["params"].notna().sum())
    assert full.n_grid_runs == 6 * 4 - chosen


def test_kolom_kombinasi_terpilih_sama_dengan_hasil_lipatannya(runs: dict[str, Any]) -> None:
    """Return harian kombinasi terpilih, bila digandakan, harus sama dengan return uji lipatan itu."""
    full = runs["full"]
    checked = 0
    for row in full.folds.itertuples(index=False):
        if row.params is None:
            continue
        index = full.grid_combos.index(row.params)
        daily = full.grid_returns.loc[full.grid_returns["fold"] == row.fold, grid_column(index)].to_numpy()
        assert (np.prod(1.0 + daily) - 1.0) * 100.0 == pytest.approx(row.test_net_return_pct, abs=1e-9)
        checked += 1
    assert checked >= 2


def test_lipatan_tanpa_pilihan_tetap_masuk_matriks(runs: dict[str, Any]) -> None:
    """Jendela uji tanpa kombinasi yang layak dipilih tetap diisi: matriks mengukur kombinasi, bukan pilihan."""
    full = walk_forward(
        runs["bars"], runs["spec"], GRID, CONFIG, runs["folds"], min_train_trades=10_000, grid_returns=True
    )
    assert full.combined.n_trades == 0 and full.folds["params"].isna().all()
    assert full.grid_returns is not None
    assert len(full.grid_returns) == 80 and full.n_grid_runs == 24
    assert (full.grid_returns.drop(columns=list(GRID_KEYS)).abs().to_numpy() > 0).any()


def test_matriks_grid_ditolak_saat_holdout_dibuka(runs: dict[str, Any], tmp_path: Path) -> None:
    tracker = TestTracker(tmp_path / "t.jsonl")
    permit = tracker.open_holdout("evaluasi final", "tes", family="x", now=NOW)
    config = dataclasses.replace(CONFIG, permit=permit)
    with pytest.raises(ValueError, match="holdout"):
        walk_forward(runs["bars"], runs["spec"], GRID, config, runs["folds"], grid_returns=True)


def _result(times: list[int], values: list[float], initial: float = 100.0) -> BacktestResult:
    blank = BacktestResult.empty(CONFIG, T0, T0 + 3 * DAY, HOUR)
    return dataclasses.replace(blank, equity=pd.DataFrame({"time_ms": times, "equity": values}), initial_equity=initial)


def test_return_harian_jendela_dihitung_tangan() -> None:
    """Hari 1 tutup 110 (+10%), hari 2 tanpa candle (0%), hari 3 tutup 99 (-10%)."""
    result = _result([T0 + HOUR - 1, T0 + 5 * HOUR - 1, T0 + 2 * DAY + HOUR - 1], [105.0, 110.0, 99.0])
    out = window_daily_returns(result, T0, T0 + 3 * DAY)
    assert out.tolist() == pytest.approx([0.10, 0.0, -0.10])
    empty = window_daily_returns(BacktestResult.empty(CONFIG, T0, T0 + 2 * DAY, HOUR), T0, T0 + 2 * DAY)
    assert empty.tolist() == [0.0, 0.0]


# --- PBO dari matriks ----------------------------------------------------------------------------------------


def _matrix(n_days: int = 160, n_configs: int = 4, seed: int = 3) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    frame = pd.DataFrame({"fold": np.arange(n_days) // 20, "time_ms": T0 + np.arange(n_days, dtype="int64") * DAY})
    for index in range(n_configs):
        frame[grid_column(index)] = rng.normal(0.0, 0.01, n_days)
    return frame


def test_grid_pbo_sama_dengan_compute_pbo() -> None:
    frame = _matrix()
    out = grid_pbo(frame)
    direct = compute_pbo(frame.drop(columns=list(GRID_KEYS)).to_numpy(), n_blocks=8)
    assert out["value"] == direct.pbo and 0.0 <= out["value"] <= 1.0
    assert out["n_splits"] == 70 and out["n_configs"] == 4 and out["n_blocks"] == 8
    assert out["n_days"] == 160 and out["n_days_used"] == 160 and out["reason"] == ""
    assert out["degradation_slope"] == pytest.approx(direct.degradation_slope)
    json.dumps(out, allow_nan=False)


def test_grid_pbo_kosong_dengan_sebab_bila_tidak_bisa_dihitung() -> None:
    one = grid_pbo(_matrix(n_configs=1))
    assert one["value"] is None and one["reason"] == ONE_CONFIG and one["n_configs"] == 1
    none = grid_pbo(_matrix().iloc[:0])
    assert none["value"] is None and none["reason"] == NO_ROWS
    idle = _matrix()
    idle[grid_column(2)] = 0.0  # kombinasi yang tidak pernah berdagang: Sharpe tidak terdefinisi
    out = grid_pbo(idle)
    assert out["value"] is None and "tidak terdefinisi" in out["reason"] and out["n_splits"] == 0
    json.dumps(out, allow_nan=False)


def test_kombinasi_yang_selalu_unggul_memberi_pbo_nol() -> None:
    frame = _matrix()
    frame[grid_column(0)] = frame[grid_column(0)].abs() + 0.01
    assert grid_pbo(frame)["value"] == 0.0


# --- catatan dan laporan -------------------------------------------------------------------------------------


def test_run_walk_forward_mencatat_pbo_sebagai_satu_pengujian(runs: dict[str, Any], tmp_path: Path) -> None:
    tracker = TestTracker(tmp_path / "t.jsonl")
    report = run_walk_forward(
        runs["bars"], runs["spec"], GRID, CONFIG, runs["folds"], tracker,
        family="breakout", hypothesis="h", min_train_trades=5, minutes=60, now=NOW, grid_returns=True,
    )  # fmt: skip
    record = tracker.records()[0]
    assert record["n_tests"] == 1 and tracker.total_tests() == 1  # matriks grid tidak menambah hitungan
    assert record["n_grid_runs"] == runs["full"].n_grid_runs
    assert record["pbo"] == grid_pbo(runs["full"].grid_returns)
    assert record["pbo"]["n_configs"] == 6 and record["pbo"]["n_days"] == 80
    assert record["verdict"] == report.checklist.verdict
    text = format_report(report)
    assert "PBO             :" in text and "Diagnostik" in text or "tidak bisa dihitung" in text
    plain = run_walk_forward(
        runs["bars"], runs["spec"], GRID, CONFIG, runs["folds"], tracker,
        family="breakout", hypothesis="h", min_train_trades=5, minutes=60, now=NOW,
    )  # fmt: skip
    assert "pbo" not in plain.record and "n_grid_runs" not in plain.record
    assert "PBO" not in format_report(plain)
    assert plain.record["n_trades"] == report.record["n_trades"]
    assert plain.record["metrics"]["final_equity"] == report.record["metrics"]["final_equity"]


# --- arsip ---------------------------------------------------------------------------------------------------


def _grid_frame(n_configs: int = 2) -> pd.DataFrame:
    frame = pd.DataFrame({"fold": [0, 0], "time_ms": [T0, T0 + DAY]})
    for index in range(n_configs):
        frame[grid_column(index)] = [0.01 * (index + 1), -0.02]
    return frame


COMBOS = [{"entry_period": 10}, {"entry_period": 20}]


def _wf_record(**changes: Any) -> dict[str, Any]:
    return synthetic_record(kind="walk_forward", **changes)


def _save(root: Path, grid: pd.DataFrame | None = None, combos: Any = COMBOS, **changes: Any) -> Path:
    return save_run(
        root,
        _wf_record(**changes),
        synthetic_trades(walk_forward=True),
        synthetic_equity(),
        grid_returns=_grid_frame() if grid is None else grid,
        grid_combos=combos,
    )


def test_arsip_matriks_grid_bolak_balik_persis(tmp_path: Path) -> None:
    path = _save(tmp_path)
    assert sorted(p.name for p in path.iterdir()) == ["equity.parquet", GRID_FILE, META_FILE, "trades.parquet"]
    meta = json.loads((path / META_FILE).read_text(encoding="utf-8"))
    assert meta["grid"] == {"n_configs": 2, "n_days": 2, "combos": COMBOS} and GRID_FILE in meta["sha256"]
    loaded = load_run(tmp_path, "T000007")
    pd.testing.assert_frame_equal(loaded.grid_returns, _grid_frame(), check_exact=True)
    assert grid_columns(2) == ["c000", "c001"]


def test_arsip_tanpa_matriks_tetap_terbaca(tmp_path: Path) -> None:
    save_run(tmp_path, _wf_record(), synthetic_trades(walk_forward=True), synthetic_equity())
    loaded = load_run(tmp_path, "T000007")
    assert loaded.grid_returns is None and not (tmp_path / "T000007" / GRID_FILE).exists()


def test_arsip_dengan_matriks_boleh_diganti(tmp_path: Path) -> None:
    _save(tmp_path)
    with pytest.raises(ArchiveError, match="sudah ada"):
        _save(tmp_path)
    save_run(
        tmp_path, _wf_record(), synthetic_trades(walk_forward=True), synthetic_equity(), overwrite=True
    )  # mengganti arsip yang punya matriks dengan arsip tanpa matriks
    assert load_run(tmp_path, "T000007").grid_returns is None


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda g: g.rename(columns={"c001": "x"}), "Kolom matriks grid"),
        (lambda g: g.drop(columns=["c001"]), "Kolom matriks grid"),
        (lambda g: g.assign(c000=[np.nan, 0.0]), "NaN"),
        (lambda g: g.assign(c000=[np.inf, 0.0]), "NaN"),
        (lambda g: g.assign(time_ms=[T0 + HOUR, T0 + DAY]), "awal hari UTC"),
        (lambda g: g.assign(time_ms=[T0 + DAY, T0]), "urut naik"),
        (lambda g: g.assign(time_ms=[T0, T0]), "urut naik"),
        (lambda g: g.assign(time_ms=[T0, T0 + 2 * DAY]), "di luar rentang"),
        (lambda g: g.assign(time_ms=[T0 - DAY, T0]), "di luar rentang"),
    ],
)
def test_matriks_grid_yang_salah_ditolak_dan_tidak_ada_yang_ditulis(tmp_path: Path, change: Any, message: str) -> None:
    with pytest.raises(ArchiveError, match=message):
        _save(tmp_path, change(_grid_frame()))
    assert not (tmp_path / "T000007").exists()


@pytest.mark.parametrize("combos", [None, [], [{"a": 1}], ["x", "y"], "rusak"])
def test_daftar_parameter_grid_harus_cocok_dengan_kolom(tmp_path: Path, combos: Any) -> None:
    with pytest.raises(ArchiveError):
        _save(tmp_path, combos=combos)
    assert not (tmp_path / "T000007").exists()


def test_matriks_grid_hanya_untuk_walk_forward(tmp_path: Path) -> None:
    with pytest.raises(ArchiveError, match="walk_forward"):
        save_run(
            tmp_path, synthetic_record(), synthetic_trades(), synthetic_equity(),
            grid_returns=_grid_frame(), grid_combos=COMBOS,
        )  # fmt: skip


def test_matriks_grid_di_holdout_ditolak() -> None:
    start = pd.Timestamp("2026-05-01", tz="UTC").value // 1_000_000
    frame = _grid_frame().assign(time_ms=[start, start + DAY])
    with pytest.raises(ArchiveError, match="holdout"):
        check_grid(frame, COMBOS, data_start="2026-05-01 00:00", data_end="2026-05-03 00:00", touches_holdout=False)
    check_grid(frame, COMBOS, data_start="2026-05-01 00:00", data_end="2026-05-03 00:00", touches_holdout=True)


def test_matriks_grid_yang_diganti_atau_hilang_ketahuan_saat_dibaca(tmp_path: Path) -> None:
    path = _save(tmp_path)
    _grid_frame().assign(c000=[0.5, 0.5]).to_parquet(path / GRID_FILE, index=False)
    with pytest.raises(ArchiveError, match="sha256"):
        load_run(tmp_path, "T000007")
    (path / GRID_FILE).unlink()
    with pytest.raises(ArchiveError, match="hilang"):
        load_run(tmp_path, "T000007")


def test_matriks_grid_tanpa_keterangan_di_meta_ditolak(tmp_path: Path) -> None:
    path = _save(tmp_path)
    meta = json.loads((path / META_FILE).read_text(encoding="utf-8"))
    del meta["grid"]
    (path / META_FILE).write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(ArchiveError, match="grid"):
        load_run(tmp_path, "T000007")


# --- CLI -----------------------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def store(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("store")
    bars = random_bars(31 * 1440, seed=5, step=MINUTE, vol=0.0007)
    write_klines(root, rows_to_frame(raw_klines(bars)), "BTCUSDT", "1m")
    return root


def cli(store: Path, tmp_path: Path, *extra: str, base: bool = True) -> tuple[int, str]:
    lines: list[str] = []
    argv = ["--data-dir", str(store), "--tracker", str(tmp_path / "tracker.jsonl")]
    argv += ["--runs-dir", str(tmp_path / "runs")]
    if base:
        argv += ["--strategy", "donchian_breakout", "--tf", "60", "--start", "2024-01-01", "--end", "2024-01-31"]
        argv += ["--hypothesis", "Breakout menutup biaya; lulus bila checklist LAYAK"]
    code = main([*argv, *extra], out=lines.append, now=NOW)
    return code, "\n".join(lines)


def test_cli_walk_forward_mengarsipkan_matriks_dan_mencatat_pbo(store: Path, tmp_path: Path) -> None:
    code, text = cli(store, tmp_path, *RULES, *WF)
    assert code == 0, text
    assert "PBO             :" in text
    record = TestTracker(tmp_path / "tracker.jsonl").records()[0]
    assert record["n_tests"] == 1 and record["pbo"]["n_configs"] == 4 and record["pbo"]["n_days"] == 18
    loaded = load_run(tmp_path / "runs", "T000001")
    assert loaded.grid_returns is not None and loaded.grid_returns.shape == (18, 2 + 4)
    assert loaded.meta["grid"]["n_configs"] == 4 and loaded.meta["grid"]["combos"][0]["exit_period"] == 5
    assert grid_pbo(loaded.grid_returns) == record["pbo"]


def test_cli_tanpa_matriks_grid(store: Path, tmp_path: Path) -> None:
    code, text = cli(store, tmp_path, *RULES, *WF, "--no-grid-returns")
    assert code == 0, text
    record = TestTracker(tmp_path / "tracker.jsonl").records()[0]
    assert "pbo" not in record and "PBO" not in text
    assert load_run(tmp_path / "runs", "T000001").grid_returns is None


def test_cli_dengan_dan_tanpa_matriks_memberi_hasil_yang_sama(store: Path, tmp_path: Path) -> None:
    for name, extra in (("a", ()), ("b", ("--no-grid-returns",))):
        (tmp_path / name).mkdir()
        code, text = cli(store, tmp_path / name, *RULES, *WF, *extra)
        assert code == 0, text
    with_grid = TestTracker(tmp_path / "a" / "tracker.jsonl").records()[0]
    without = TestTracker(tmp_path / "b" / "tracker.jsonl").records()[0]
    for key in ("n_trades", "total_cost", "p_value", "metrics", "folds", "verdict", "rejections", "n_train_runs"):
        assert with_grid[key] == without[key], key


def test_rearchive_membangun_ulang_matriks_dan_mencocokkan_pbo(store: Path, tmp_path: Path) -> None:
    code, text = cli(store, tmp_path, *RULES, *WF)
    assert code == 0, text
    original = load_run(tmp_path / "runs", "T000001")
    code, text = cli(store, tmp_path, "--rearchive", "T000001", "--overwrite-archive", base=False)
    assert code == 0, text
    again = load_run(tmp_path / "runs", "T000001")
    pd.testing.assert_frame_equal(again.grid_returns, original.grid_returns, check_exact=True)
    assert again.meta["grid"] == original.meta["grid"]

    path = tmp_path / "tracker.jsonl"
    record = json.loads(path.read_text(encoding="utf-8"))
    record["pbo"]["n_days"] += 1
    path.write_text(json.dumps(record) + "\n", encoding="utf-8")
    code, text = cli(store, tmp_path, "--rearchive", "T000001", "--overwrite-archive", base=False)
    assert code == 2 and "pbo" in text


def test_rearchive_menolak_no_grid_returns(store: Path, tmp_path: Path) -> None:
    code, text = cli(store, tmp_path, *RULES, *WF, "--no-archive")
    assert code == 0, text
    code, text = cli(store, tmp_path, "--rearchive", "T000001", "--no-grid-returns", base=False)
    assert code == 2 and "--no-grid-returns" in text


# --- skor komposit: pengali jendela uji dan teks PBO ---------------------------------------------------------


def _scored(counts: list[int] | None) -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": "T000001",
        "kind": "walk_forward",
        "strategy": "alpha",
        "n_tests": 1,
        "touches_holdout": False,
        "n_trades": 40,
        "metrics": {
            "sharpe_annual": 1.0, "net_return_pct": 10.0, "max_drawdown_pct": 10.0, "n_days": 365.0,
            "profit_factor": 1.5, "p_adjusted": 0.2,
        },
        "stability": {"n_periods": 4, "n_positive": 3},
    }  # fmt: skip
    if counts is not None:
        item["folds"] = [{"test_trades": count} for count in counts]
    return item


BASE = 15.0 + 25.0 / 3.0 + 15.0 + 7.5 + 8.0  # hitungan tangan: Sharpe 1/2, Calmar 1/3, 3/4, PF 0,5, 1 - 0,2


def test_skor_dasar_dihitung_tangan() -> None:
    assert sv.composite_score(_scored(None)) == pytest.approx(BASE)
    assert sv.fold_coverage(_scored(None)) is None
    assert "jendela uji" not in sv.score_text(_scored(None))


@pytest.mark.parametrize(
    ("counts", "share"),
    [([5, 3, 2, 1], 1.0), ([5, 0, 0, 0], 0.25), ([5, 3, 0, 0], 0.5), ([0, 0], 0.0), ([4] * 4 + [0] * 17, 4 / 21)],
)
def test_skor_dikali_bagian_jendela_uji_yang_berdagang(counts: list[int], share: float) -> None:
    item = _scored(counts)
    assert sv.fold_coverage(item) == pytest.approx(share)
    assert sv.composite_score(item) == pytest.approx(BASE * share)
    traded = sum(1 for count in counts if count > 0)
    expected = sv.COVERAGE_SCORE.format(traded=traded, total=len(counts))
    assert (expected in sv.score_text(item)) == (share < 1.0)


@pytest.mark.parametrize("folds", ["rusak", [], [{"test_trades": None}], [{"test_trades": True}], ["x"]])
def test_lipatan_tidak_terbaca_tidak_mengubah_skor(folds: Any) -> None:
    item = {**_scored(None), "folds": folds}
    assert sv.fold_coverage(item) is None and sv.composite_score(item) == pytest.approx(BASE)


def test_strategi_rugi_tetap_nol_berapa_pun_jendelanya() -> None:
    item = _scored([5, 5, 5, 5])
    item["metrics"]["net_return_pct"] = -1.0
    assert sv.composite_score(item) == 0.0 and sv.score_text(item) == sv.LOSS_SCORE


@pytest.mark.parametrize(
    ("stored", "text"),
    [
        (None, "-"),
        ("rusak", "-"),
        ({"value": 0.4286, "n_splits": 70, "n_configs": 6, "n_days_used": 1888}, "0,43 dari 70 pembagian"),
        ({"value": None, "reason": "grid hanya berisi satu kombinasi"}, "Tidak bisa dihitung: grid hanya"),
        ({"value": None, "reason": ""}, "-"),
        ({"value": 1.5, "n_splits": 70}, "-"),
        ({"value": True}, "-"),
    ],
)
def test_teks_pbo_di_detail(stored: Any, text: str) -> None:
    item = _scored(None) if stored is None else {**_scored(None), "pbo": stored}
    out = sv.pbo_text(item)
    assert out == text if text == "-" else out.startswith(text)
    assert sv.pbo_text(None) == "-"
