"""Pintu masuk pengujian: menjalankan backtest atau walk-forward, lalu MENCATATNYA ke test tracker.

Pakai fungsi di sini untuk setiap pengujian pada data sungguhan. `run_backtest` dan `walk_forward` yang
dipanggil langsung tidak mencatat apa pun, sehingga hitungan pengujian tidak bertambah.
"""

from __future__ import annotations

import hashlib
import math
import struct
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import pandas as pd

from .._2_strategy.strategies.base import StrategySpec
from .archive import parse_record_time
from .bars import infer_bar_ms
from .checklist import Checklist, ChecklistRules, evaluate_checklist
from .engine import BacktestConfig, BacktestResult, run_backtest
from .holdout import format_ms
from .lookahead import LookaheadReport, check_no_lookahead
from .metrics import daily_returns, period_breakdown, stability, summarize
from .pbo import grid_pbo
from .stats import bonferroni, deflated_sharpe_ratio
from .tracker import KIND_BACKTEST, KIND_WALK_FORWARD, TestTracker, _clean
from .walkforward import Fold, WalkForwardResult, walk_forward


class LookaheadError(RuntimeError):
    """Strategi terbukti memakai data masa depan; pengujian dibatalkan sebelum dijalankan."""


@dataclass
class RunReport:
    """Hasil satu pengujian yang sudah tercatat.

    Attributes:
        result: Hasil backtest (untuk walk-forward: gabungan semua jendela uji).
        summary: Angka ringkas dari `summarize`, ditambah `p_adjusted`, `family_tests`, `all_tests`, `dsr`.
        periods: Hasil per tahun kalender.
        stability: Kestabilan lintas tahun.
        lookahead: Hasil uji potong data.
        checklist: Checklist kelayakan.
        record: Catatan yang ditulis ke test tracker.
        walk_forward: Rincian walk-forward; kosong untuk backtest tunggal.
    """

    result: BacktestResult
    summary: dict[str, Any]
    periods: pd.DataFrame
    stability: dict[str, Any]
    lookahead: LookaheadReport
    checklist: Checklist
    record: dict[str, Any]
    walk_forward: WalkForwardResult | None = None


def _funding_fields(config: BacktestConfig, start_ms: int, end_ms: int) -> dict[str, Any]:
    """Catat kejadian pada rentang latih dan uji satu kali, bukan satu kali per kombinasi parameter."""
    if config.funding_events is None:
        return {"funding_mode": "fixed" if config.funding_rate_8h else "none"}
    events = [(t, r) for t, r in config.funding_events if start_ms <= t < end_ms]
    digest = hashlib.sha256()
    for stamp, rate in events:
        digest.update(struct.pack(">Qd", stamp, rate))
    return {
        "funding_mode": "historical",
        "funding_start_ms": events[0][0] if events else None,
        "funding_end_ms": events[-1][0] if events else None,
        "funding_count": len(events),
        "funding_sha256": config.funding_sha256,
        "funding_events_sha256": digest.hexdigest(),
    }


def _finish(
    *,
    kind: str,
    result: BacktestResult,
    lookahead: LookaheadReport,
    spec: StrategySpec,
    params: Mapping[str, Any],
    config: BacktestConfig,
    tracker: TestTracker,
    family: str,
    hypothesis: str,
    n_tests: int,
    minutes: int | None,
    market: str,
    now: datetime | None,
    note: str,
    has_tests: bool | None,
    has_docs: bool | None,
    rules: ChecklistRules | None,
    extra: Mapping[str, Any],
    wf: WalkForwardResult | None = None,
) -> RunReport:
    summary = summarize(result)
    periods = period_breakdown(result.trades, by="year")
    stable = stability(periods)
    family_tests = tracker.total_tests(family) + n_tests
    all_tests = tracker.total_tests() + n_tests
    summary["family_tests"] = family_tests
    summary["all_tests"] = all_tests
    summary["p_adjusted"] = bonferroni(summary["p_value"], family_tests)
    summary["p_adjusted_all"] = bonferroni(summary["p_value"], all_tests)
    daily = daily_returns(result.equity).to_numpy(dtype=float)
    summary["dsr"] = deflated_sharpe_ratio(daily, max(1, family_tests)) if daily.size >= 3 else math.nan
    checklist = evaluate_checklist(
        lookahead_ok=lookahead.ok,
        fee_rate=result.fee_rate,
        slippage_rate=result.slippage_rate,
        n_trades=summary["n_trades"],
        mean_trade_return_pct=summary["mean_trade_return_pct"],
        p_value=summary["p_value"],
        n_tests=family_tests,
        n_periods=stable["n_periods"],
        positive_share=stable["positive_share"],
        top_share=stable["top_share"],
        has_tests=has_tests,
        has_docs=has_docs,
        rules=rules,
    )
    record = tracker.append(
        kind=kind,
        family=family,
        n_tests=n_tests,
        strategy=spec.name,
        hypothesis=hypothesis,
        note=note,
        now=now,
        params=dict(params),
        symbol=config.symbol,
        market=market,
        timeframe_minutes=minutes,
        data_start=format_ms(result.start_ms),
        data_end=format_ms(result.end_ms),
        touches_holdout=result.touches_holdout,
        holdout_permit=config.permit.record_id if config.permit is not None else None,
        initial_equity=config.initial_equity,
        fee_rate=result.fee_rate,
        slippage_rate=result.slippage_rate,
        funding_rate_8h=config.funding_rate_8h if config.funding_events is None else 0.0,
        **_funding_fields(
            config, result.start_ms if wf is None else int(wf.folds["train_start_ms"].min()), result.end_ms
        ),
        risk=config.risk.to_dict(),
        n_trades=summary["n_trades"],
        total_cost=summary["total_cost"],
        p_value=summary["p_value"],
        metrics=summary,
        stability=stable,
        rejections=result.rejections,
        verdict=checklist.verdict,
        checklist=checklist.to_dict(),
        **dict(extra),
    )
    return RunReport(result, summary, periods, stable, lookahead, checklist, record, wf)


def record_result(
    *,
    kind: str,
    result: BacktestResult,
    lookahead: LookaheadReport,
    spec: StrategySpec,
    params: Mapping[str, Any],
    config: BacktestConfig,
    tracker: TestTracker,
    family: str,
    hypothesis: str,
    minutes: int | None = None,
    market: str = "futures",
    now: datetime | None = None,
    note: str = "",
    extra: Mapping[str, Any] | None = None,
) -> RunReport:
    """Ringkas dan CATAT satu hasil yang dibuat mesin lain (mis. replay live engine) sebagai 1 pengujian.

    Angka, checklist, dan koreksi pengujian berganda dihitung dengan cara yang sama dengan `run_strategy`.
    """
    if not hypothesis.strip():
        raise ValueError("hypothesis wajib diisi sebelum pengujian dijalankan")
    return _finish(
        kind=kind,
        result=result,
        lookahead=lookahead,
        spec=spec,
        params=params,
        config=config,
        tracker=tracker,
        family=family,
        hypothesis=hypothesis,
        n_tests=1,
        minutes=minutes,
        market=market,
        now=now,
        note=note,
        has_tests=None,
        has_docs=None,
        rules=None,
        extra=dict(extra or {}),
    )


def guard_lookahead(spec: StrategySpec, bars: pd.DataFrame, params: Mapping[str, Any]) -> LookaheadReport:
    """Uji potong data; strategi yang memakai masa depan dibatalkan dengan `LookaheadError`."""
    return _guard_lookahead(spec, bars, params)


def _guard_lookahead(spec: StrategySpec, bars: pd.DataFrame, params: Mapping[str, Any]) -> LookaheadReport:
    report = check_no_lookahead(spec.function, bars, spec.params(params))
    if not report.ok:
        raise LookaheadError(f"Strategi '{spec.name}' memakai data masa depan. {report.first_mismatch}")
    return report


def run_strategy(
    bars: pd.DataFrame,
    spec: StrategySpec,
    params: Mapping[str, Any] | None,
    config: BacktestConfig,
    tracker: TestTracker,
    *,
    family: str,
    hypothesis: str,
    minutes: int | None = None,
    market: str = "futures",
    now: datetime | None = None,
    note: str = "",
    has_tests: bool | None = None,
    has_docs: bool | None = None,
    rules: ChecklistRules | None = None,
    extra: Mapping[str, Any] | None = None,
) -> RunReport:
    """Satu backtest dengan satu set parameter, dicatat sebagai 1 pengujian.

    Uji potong data dijalankan dulu; strategi yang memakai masa depan dibatalkan dengan `LookaheadError` dan
    tidak dicatat sebagai pengujian. `hypothesis` wajib diisi: apa yang diharapkan, ditulis sebelum melihat hasil.
    """
    if not hypothesis.strip():
        raise ValueError("hypothesis wajib diisi sebelum pengujian dijalankan")
    merged = spec.params(params)
    lookahead = _guard_lookahead(spec, bars, merged)
    result = run_backtest(bars, spec.signals(bars, merged), config)
    return _finish(
        kind=KIND_BACKTEST,
        result=result,
        lookahead=lookahead,
        spec=spec,
        params=merged,
        config=config,
        tracker=tracker,
        family=family,
        hypothesis=hypothesis,
        n_tests=1,
        minutes=minutes,
        market=market,
        now=now,
        note=note,
        has_tests=has_tests,
        has_docs=has_docs,
        rules=rules,
        extra=dict(extra or {}),
    )


def run_walk_forward(
    bars: pd.DataFrame,
    spec: StrategySpec,
    grid: Mapping[str, Sequence[Any]],
    config: BacktestConfig,
    folds: Sequence[Fold],
    tracker: TestTracker,
    *,
    family: str,
    hypothesis: str,
    objective: str = "net_return_pct",
    min_train_trades: int = 30,
    minutes: int | None = None,
    market: str = "futures",
    now: datetime | None = None,
    note: str = "",
    has_tests: bool | None = None,
    has_docs: bool | None = None,
    rules: ChecklistRules | None = None,
    extra: Mapping[str, Any] | None = None,
    grid_returns: bool = False,
) -> RunReport:
    """Walk-forward, dicatat sebagai 1 pengujian (hasil gabungan jendela uji).

    Pemilihan parameter terjadi di jendela latih, jadi kombinasi yang dicoba di sana tidak menambah hitungan
    pengujian; jumlahnya tetap dicatat di `n_configs` dan `n_train_runs` supaya terlihat. `extra` ditambahkan
    ke catatan (mis. aturan bursa dan rentang muat), tetapi tidak bisa menimpa isian walk-forward di atas.

    `grid_returns=True` menambah matriks return harian semua kombinasi di jendela uji (`walk_forward`) dan
    mencatat PBO-nya di isian `pbo` (`pbo.grid_pbo`). PBO di sini diagnostik: tidak mengubah putusan checklist.
    """
    if not hypothesis.strip():
        raise ValueError("hypothesis wajib diisi sebelum pengujian dijalankan")
    lookahead = _guard_lookahead(spec, bars, {name: values[0] for name, values in grid.items()})
    wf = walk_forward(
        bars,
        spec,
        grid,
        config,
        folds,
        objective=objective,
        min_train_trades=min_train_trades,
        grid_returns=grid_returns,
    )
    overfit: dict[str, Any] = {}
    if wf.grid_returns is not None:
        overfit = {"pbo": grid_pbo(wf.grid_returns), "n_grid_runs": wf.n_grid_runs}
    fold_rows = wf.folds.assign(
        train_start=wf.folds["train_start_ms"].map(format_ms),
        test_start=wf.folds["test_start_ms"].map(format_ms),
        test_end=wf.folds["test_end_ms"].map(format_ms),
    ).drop(columns=["train_start_ms", "train_end_ms", "test_start_ms", "test_end_ms"])
    return _finish(
        kind=KIND_WALK_FORWARD,
        result=wf.combined,
        lookahead=lookahead,
        spec=spec,
        params={name: list(values) for name, values in grid.items()},
        config=config,
        tracker=tracker,
        family=family,
        hypothesis=hypothesis,
        n_tests=1,
        minutes=minutes,
        market=market,
        now=now,
        note=note,
        has_tests=has_tests,
        has_docs=has_docs,
        rules=rules,
        extra={
            **dict(extra or {}),
            "n_configs": wf.n_configs,
            "n_train_runs": wf.n_train_runs,
            "objective": objective,
            "min_train_trades": min_train_trades,
            "n_folds": len(folds),
            "folds": fold_rows.to_dict(orient="records"),
            **overfit,
        },
        wf=wf,
    )


@dataclass
class Reproduction:
    """Hasil menjalankan ulang satu catatan lama. BUKAN pengujian baru dan tidak pernah dicatat.

    Attributes:
        result: Hasil backtest (walk-forward: gabungan jendela uji), siap diarsipkan.
        problems: Perbedaan dengan catatan di luar angka ringkas (penolakan, lipatan); kosong = cocok.
        walk_forward: Rincian walk-forward; kosong untuk backtest tunggal.
    """

    result: BacktestResult
    problems: list[str]
    walk_forward: WalkForwardResult | None = None


def record_folds(record: Mapping[str, Any]) -> list[Fold]:
    """Bangun ulang lipatan walk-forward dari tanggal per lipatan di catatan.

    Catatan tidak menyimpan akhir jendela latih. CLI tidak punya jeda (embargo) antara latih dan uji, jadi akhir
    latih = awal uji. Lipatan diambil dari tanggal tersimpan, bukan dihitung ulang dari `train_days`, supaya
    rentang muat data tidak mengubah lipatannya.
    """
    rows = record.get("folds")
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"Catatan {record.get('id')} tidak berisi daftar lipatan")
    folds: list[Fold] = []
    for row in rows:
        test_start = parse_record_time(row["test_start"])
        folds.append(
            Fold(
                index=int(row["fold"]),
                train_start_ms=parse_record_time(row["train_start"]),
                train_end_ms=test_start,
                test_start_ms=test_start,
                test_end_ms=parse_record_time(row["test_end"]),
            )
        )
    return folds


def _same(name: str, new: Any, old: Any, problems: list[str]) -> None:
    if _clean(new) != _clean(old):
        problems.append(f"{name}: hasil ulang {_clean(new)!r}, catatan {_clean(old)!r}")


def reproduce_record(
    bars: pd.DataFrame, spec: StrategySpec, record: Mapping[str, Any], config: BacktestConfig
) -> Reproduction:
    """Jalankan ulang catatan `backtest` atau `walk_forward` dengan parameter dan lipatan yang tercatat.

    Ini REPRODUKSI untuk membuat arsip catatan lama, bukan pengujian baru: tidak ada yang ditulis ke tracker
    dan hitungan pengujian tidak berubah. Uji potong data tidak diulang karena sudah lulus saat catatan dibuat.
    Selain angka ringkas (diperiksa `archive.check_against_record`), penolakan risk engine dan, untuk
    walk-forward, parameter terpilih serta jumlah trade per lipatan ikut dibandingkan; perbedaannya ada di
    `problems`. Pemanggil wajib menolak menyimpan arsip bila `problems` tidak kosong.
    """
    if spec.name != record.get("strategy"):
        raise ValueError(f"Strategi {spec.name!r} bukan strategi catatan ({record.get('strategy')!r})")
    params = record.get("params")
    if not isinstance(params, Mapping):
        raise ValueError(f"Catatan {record.get('id')} tidak berisi params")
    problems: list[str] = []
    wf: WalkForwardResult | None = None
    if record.get("funding_mode") == "historical":
        if not config.funding_sha256 or config.funding_events is None:
            raise ValueError("Reproduksi funding historis memerlukan berkas sumber dan SHA-256.")
        if record.get("kind") == KIND_WALK_FORWARD:
            windows = record_folds(record)
            start_ms, end_ms = windows[0].train_start_ms, windows[-1].test_end_ms
        else:
            start_ms = int(bars["open_time"].iloc[0])
            end_ms = int(bars["open_time"].iloc[-1]) + (config.bar_ms or infer_bar_ms(bars))
        for key, value in _funding_fields(config, start_ms, end_ms).items():
            if key not in record or record[key] != value:
                raise ValueError(f"Riwayat funding tidak cocok dengan catatan ({key}).")
    if record.get("kind") == KIND_BACKTEST:
        result = run_backtest(bars, spec.signals(bars, spec.params(params)), config)
    elif record.get("kind") == KIND_WALK_FORWARD:
        grid = {name: list(values) for name, values in params.items()}
        folds = record_folds(record)
        wf = walk_forward(
            bars,
            spec,
            grid,
            config,
            folds,
            objective=str(record.get("objective", "net_return_pct")),
            min_train_trades=int(record.get("min_train_trades", 30)),
            grid_returns="pbo" in record,
        )
        result = wf.combined
        if wf.grid_returns is not None:
            _same("pbo", grid_pbo(wf.grid_returns), record.get("pbo"), problems)
            _same("n_grid_runs", wf.n_grid_runs, record.get("n_grid_runs"), problems)
        _same("n_configs", wf.n_configs, record.get("n_configs"), problems)
        _same("n_train_runs", wf.n_train_runs, record.get("n_train_runs"), problems)
        rows = wf.folds.to_dict(orient="records")
        for row, old in zip(rows, record["folds"], strict=True):
            _same(f"lipatan {row['fold']} params", row["params"], old.get("params"), problems)
            _same(f"lipatan {row['fold']} test_trades", row["test_trades"], old.get("test_trades"), problems)
    else:
        raise ValueError(f"Catatan {record.get('id')} berjenis {record.get('kind')!r}; tidak bisa direproduksi")
    _same("rejections", result.rejections, record.get("rejections", {}), problems)
    return Reproduction(result=result, problems=problems, walk_forward=wf)
