"""Walk-forward: parameter dipilih di masa lalu, lalu diuji di masa sesudahnya yang belum pernah dilihat.

Data dibagi menjadi lipatan (fold). Di tiap lipatan, semua kombinasi parameter dijalankan di jendela LATIH,
yang terbaik dipilih, lalu hanya yang terpilih itu dijalankan di jendela UJI tepat sesudahnya. Hasil yang
dilaporkan adalah gabungan semua jendela uji. Dengan begitu angka yang dilaporkan tidak pernah berasal dari
data yang dipakai memilih parameter.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from .._2_strategy.strategies.base import StrategySpec
from .bars import DAY_MS, infer_bar_ms
from .engine import BacktestConfig, BacktestResult, run_backtest
from .holdout import check_range
from .metrics import summarize

MONEY_COLUMNS = ("qty", "gross_pnl", "slippage_cost", "fees", "funding", "net_pnl", "equity_before", "risk_amount")

OBJECTIVES: dict[str, Callable[[Mapping[str, Any]], float]] = {
    "net_return_pct": lambda s: float(s["net_return_pct"]),
    "mean_r": lambda s: float(s["mean_r"]),
    "t_stat": lambda s: float(s["t_stat"]),
    "sharpe_daily": lambda s: float(s["sharpe_daily"]),
}


@dataclass(frozen=True)
class Fold:
    """Satu lipatan. Semua batas dalam milidetik UTC; awal termasuk, akhir tidak termasuk."""

    index: int
    train_start_ms: int
    train_end_ms: int
    test_start_ms: int
    test_end_ms: int


def make_folds(
    start_ms: int,
    end_ms: int,
    *,
    train_days: int,
    test_days: int,
    step_days: int | None = None,
    embargo_days: int = 0,
    anchored: bool = False,
) -> list[Fold]:
    """Bagi rentang `[start_ms, end_ms)` menjadi lipatan latih lalu uji.

    Args:
        train_days: Panjang jendela latih (hari).
        test_days: Panjang jendela uji (hari).
        step_days: Geser antar lipatan. Kosong = `test_days`, sehingga jendela uji tidak tumpang tindih.
        embargo_days: Jeda antara akhir latih dan awal uji.
        anchored: True = jendela latih selalu mulai dari `start_ms` dan terus memanjang.

    Jendela uji yang tidak muat penuh di ujung data dibuang.
    """
    if train_days < 1 or test_days < 1:
        raise ValueError("train_days dan test_days minimal 1")
    step = test_days if step_days is None else step_days
    if step < test_days:
        raise ValueError("step_days tidak boleh lebih pendek dari test_days (jendela uji akan tumpang tindih)")
    if embargo_days < 0:
        raise ValueError("embargo_days tidak boleh negatif")
    folds: list[Fold] = []
    k = 0
    while True:
        offset = k * step * DAY_MS
        train_start = start_ms if anchored else start_ms + offset
        train_end = start_ms + offset + train_days * DAY_MS
        test_start = train_end + embargo_days * DAY_MS
        test_end = test_start + test_days * DAY_MS
        if test_end > end_ms:
            break
        folds.append(Fold(k, train_start, train_end, test_start, test_end))
        k += 1
    return folds


def expand_grid(grid: Mapping[str, Sequence[Any]]) -> list[dict[str, Any]]:
    """Semua kombinasi parameter dari `grid`, dalam urutan yang tetap."""
    if not grid:
        return [{}]
    names = list(grid)
    for name in names:
        if len(grid[name]) == 0:
            raise ValueError(f"Daftar nilai untuk '{name}' kosong")
    return [dict(zip(names, values, strict=True)) for values in itertools.product(*(grid[name] for name in names))]


@dataclass
class WalkForwardResult:
    """Hasil walk-forward.

    Attributes:
        combined: Gabungan semua jendela uji sebagai satu `BacktestResult` (ekuitas disambung berantai).
        folds: Satu baris per lipatan: batas waktu, parameter terpilih, nilai latih, dan hasil uji.
        n_configs: Jumlah kombinasi parameter yang dicoba di tiap lipatan.
        n_train_runs: Total backtest yang dijalankan di jendela latih.
    """

    combined: BacktestResult
    folds: pd.DataFrame
    n_configs: int
    n_train_runs: int
    objective: str


def _slice(frame: pd.DataFrame, times: np.ndarray, start_ms: int, end_ms: int) -> tuple[int, int]:
    return int(np.searchsorted(times, start_ms, side="left")), int(np.searchsorted(times, end_ms, side="left"))


def walk_forward(
    bars: pd.DataFrame,
    spec: StrategySpec,
    grid: Mapping[str, Sequence[Any]],
    config: BacktestConfig,
    folds: Sequence[Fold],
    *,
    objective: str = "net_return_pct",
    min_train_trades: int = 30,
) -> WalkForwardResult:
    """Jalankan walk-forward.

    Tabel sinyal dihitung sekali per kombinasi parameter dari seluruh `bars`. Ini sah hanya bila strategi
    tidak memakai masa depan (periksa dengan `check_no_lookahead`); pemilihan parameter tetap hanya melihat
    hasil di jendela latih. Kombinasi dengan trade latih di bawah `min_train_trades` tidak boleh dipilih.
    Bila tidak ada yang memenuhi, lipatan itu tidak berdagang. Tiap jendela mulai dengan risk engine baru dan
    ekuitas awal yang sama; posisi tidak dibawa melewati batas jendela.
    """
    if objective not in OBJECTIVES:
        raise ValueError(f"objective tidak dikenal: {objective!r}. Pilihan: {', '.join(OBJECTIVES)}")
    if not folds:
        raise ValueError("Tidak ada lipatan: rentang data terlalu pendek untuk train_days + test_days.")
    score = OBJECTIVES[objective]
    combos = expand_grid(grid)
    times = bars["open_time"].to_numpy(dtype="int64")
    span_ms = config.bar_ms if config.bar_ms is not None else infer_bar_ms(bars)
    # Sinyal dihitung dari seluruh `bars`, jadi seluruh rentangnya diperiksa terhadap holdout, bukan hanya lipatan.
    check_range(int(times[0]), int(times[-1]) + span_ms, config.holdout, config.permit)
    signal_tables = [spec.signals(bars, combo) for combo in combos]

    rows: list[dict[str, Any]] = []
    parts: list[BacktestResult] = []
    scale = 1.0
    trades_out: list[pd.DataFrame] = []
    equity_out: list[pd.DataFrame] = []
    rejections: dict[str, int] = {}
    train_runs = 0
    for fold in folds:
        a, b = _slice(bars, times, fold.train_start_ms, fold.train_end_ms)
        c, d = _slice(bars, times, fold.test_start_ms, fold.test_end_ms)
        best: tuple[float, int] | None = None
        if b - a >= 2:
            train_bars = bars.iloc[a:b].reset_index(drop=True)
            for index, table in enumerate(signal_tables):
                result = run_backtest(train_bars, table.iloc[a:b].reset_index(drop=True), config)
                train_runs += 1
                summary = summarize(result)
                value = score(summary)
                if summary["n_trades"] < min_train_trades or not math.isfinite(value):
                    continue
                if best is None or value > best[0]:
                    best = (value, index)
        row: dict[str, Any] = {
            "fold": fold.index,
            "train_start_ms": fold.train_start_ms,
            "train_end_ms": fold.train_end_ms,
            "test_start_ms": fold.test_start_ms,
            "test_end_ms": fold.test_end_ms,
            "params": None if best is None else spec.params(combos[best[1]]),
            "train_score": math.nan if best is None else best[0],
            "test_trades": 0,
            "test_net_return_pct": 0.0,
            "test_mean_trade_return_pct": math.nan,
            "test_max_drawdown_pct": 0.0,
            "test_kill_switch": False,
        }
        if best is not None and d - c >= 2:
            test_bars = bars.iloc[c:d].reset_index(drop=True)
            result = run_backtest(test_bars, signal_tables[best[1]].iloc[c:d].reset_index(drop=True), config)
            summary = summarize(result)
            row.update(
                test_trades=summary["n_trades"],
                test_net_return_pct=summary["net_return_pct"],
                test_mean_trade_return_pct=summary["mean_trade_return_pct"],
                test_max_drawdown_pct=summary["max_drawdown_pct"],
                test_kill_switch=summary["kill_switch"],
            )
            trades = result.trades.copy()
            for column in MONEY_COLUMNS:
                trades[column] = trades[column] * scale
            trades.insert(0, "fold", fold.index)
            trades_out.append(trades)
            equity_out.append(result.equity.assign(equity=result.equity["equity"] * scale))
            for reason, count in result.rejections.items():
                rejections[reason] = rejections.get(reason, 0) + count
            parts.append(result)
            scale *= result.final_equity / result.initial_equity
        rows.append(row)

    initial = float(config.initial_equity)
    if parts:
        trades_all = pd.concat(trades_out, ignore_index=True)
        equity_all = pd.concat(equity_out, ignore_index=True)
        combined = BacktestResult(
            trades=trades_all,
            equity=equity_all,
            rejections=rejections,
            entry_signals=sum(p.entry_signals for p in parts),
            ignored_in_position=sum(p.ignored_in_position for p in parts),
            kill_switch_ms=next((p.kill_switch_ms for p in parts if p.kill_switch_ms is not None), None),
            initial_equity=initial,
            final_equity=initial * scale,
            start_ms=folds[0].test_start_ms,
            end_ms=folds[-1].test_end_ms,
            bar_ms=parts[0].bar_ms,
            n_bars=sum(p.n_bars for p in parts),
            fee_rate=parts[0].fee_rate,
            slippage_rate=parts[0].slippage_rate,
            touches_holdout=any(p.touches_holdout for p in parts),
        )
    else:
        bar_ms = config.bar_ms if config.bar_ms is not None else infer_bar_ms(bars)
        combined = BacktestResult.empty(config, folds[0].test_start_ms, folds[-1].test_end_ms, bar_ms)
        combined.trades.insert(0, "fold", pd.Series(dtype="int64"))
    return WalkForwardResult(
        combined=combined,
        folds=pd.DataFrame(rows),
        n_configs=len(combos),
        n_train_runs=train_runs,
        objective=objective,
    )
