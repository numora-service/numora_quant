"""Walk-forward: parameter dipilih di masa lalu, lalu diuji di masa sesudahnya yang belum pernah dilihat.

Data dibagi menjadi lipatan (fold). Di tiap lipatan, semua kombinasi parameter dijalankan di jendela LATIH,
yang terbaik dipilih, lalu hanya yang terpilih itu dijalankan di jendela UJI tepat sesudahnya. Hasil yang
dilaporkan adalah gabungan semua jendela uji. Dengan begitu angka yang dilaporkan tidak pernah berasal dari
data yang dipakai memilih parameter.

Matriks return grid (`grid_returns=True`): selain kombinasi terpilih, SEMUA kombinasi ikut dijalankan di tiap
jendela uji dan return hariannya disimpan. Ini bahan Probability of Backtest Overfitting (`pbo.py`), yang butuh
return semua kombinasi di rentang waktu yang sama. Matriks itu diagnostik: tidak dipakai memilih parameter dan
tidak mengubah hasil yang dilaporkan. Melaporkan hasil satu kolomnya sebagai hasil strategi berarti memilih
setelah melihat data uji, dan harus dihitung sebagai pengujian sebanyak jumlah kombinasi.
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

GRID_KEYS = ("fold", "time_ms")  # kolom kunci matriks return grid; sisanya satu kolom per kombinasi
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
        grid_returns: Return harian SEMUA kombinasi di tiap jendela uji (`fold`, `time_ms` = awal hari UTC,
            lalu satu kolom per kombinasi, lihat `grid_column`). Kosong bila tidak diminta.
        grid_combos: Parameter lengkap tiap kombinasi, urut sama dengan kolom `grid_returns`.
        n_grid_runs: Backtest tambahan di jendela uji untuk kombinasi yang tidak terpilih.
    """

    combined: BacktestResult
    folds: pd.DataFrame
    n_configs: int
    n_train_runs: int
    objective: str
    grid_returns: pd.DataFrame | None = None
    grid_combos: list[dict[str, Any]] | None = None
    n_grid_runs: int = 0


def grid_column(index: int) -> str:
    """Nama kolom kombinasi ke-`index` di matriks return grid: `c000`, `c001`, dan seterusnya."""
    return f"c{index:03d}"


def window_daily_returns(result: BacktestResult, start_ms: int, end_ms: int) -> np.ndarray:
    """Return harian (pecahan) satu backtest di jendela `[start_ms, end_ms)`, satu angka per hari UTC.

    Hari dihitung dari `time_ms // DAY_MS`. Ekuitas tiap hari = ekuitas candle terakhir hari itu; hari tanpa
    candle memakai ekuitas hari sebelumnya (return 0). Return hari pertama dihitung terhadap ekuitas awal.
    Panjang keluaran hanya bergantung pada batas jendela, jadi semua kombinasi menghasilkan baris yang sejajar.
    """
    first, last = start_ms // DAY_MS, (end_ms - 1) // DAY_MS
    levels = pd.Series(np.nan, index=np.arange(first, last + 1), dtype=float)
    if len(result.equity):
        days = result.equity["time_ms"].to_numpy(dtype="int64") // DAY_MS
        closing = result.equity.groupby(days, sort=True)["equity"].last()
        closing = closing[(closing.index >= first) & (closing.index <= last)]
        levels.loc[closing.index] = closing.to_numpy(dtype=float)
    filled = np.concatenate([[float(result.initial_equity)], levels.to_numpy(dtype=float)])
    filled = pd.Series(filled).ffill().to_numpy(dtype=float)
    return np.asarray(filled[1:] / filled[:-1] - 1.0, dtype=float)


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
    grid_returns: bool = False,
) -> WalkForwardResult:
    """Jalankan walk-forward.

    Tabel sinyal dihitung sekali per kombinasi parameter dari seluruh `bars`. Ini sah hanya bila strategi
    tidak memakai masa depan (periksa dengan `check_no_lookahead`); pemilihan parameter tetap hanya melihat
    hasil di jendela latih. Kombinasi dengan trade latih di bawah `min_train_trades` tidak boleh dipilih.
    Bila tidak ada yang memenuhi, lipatan itu tidak berdagang. Tiap jendela mulai dengan risk engine baru dan
    ekuitas awal yang sama; posisi tidak dibawa melewati batas jendela.

    `grid_returns=True` menjalankan juga kombinasi yang tidak terpilih di tiap jendela uji dan menyimpan return
    hariannya (lihat penjelasan di atas modul). Hasil gabungan, lipatan, dan parameter terpilih tidak berubah.
    """
    if objective not in OBJECTIVES:
        raise ValueError(f"objective tidak dikenal: {objective!r}. Pilihan: {', '.join(OBJECTIVES)}")
    if not folds:
        raise ValueError("Tidak ada lipatan: rentang data terlalu pendek untuk train_days + test_days.")
    if grid_returns and config.permit is not None:
        raise ValueError(
            "grid_returns tidak dipakai saat holdout dibuka: hanya kombinasi terpilih yang boleh menyentuh holdout."
        )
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
    grid_runs = 0
    grid_parts: list[pd.DataFrame] = []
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
        tested: dict[int, BacktestResult] = {}
        if d - c >= 2 and (best is not None or grid_returns):
            test_bars = bars.iloc[c:d].reset_index(drop=True)
            wanted = range(len(combos)) if grid_returns else (best[1],) if best is not None else ()
            for index in wanted:
                tested[index] = run_backtest(test_bars, signal_tables[index].iloc[c:d].reset_index(drop=True), config)
            grid_runs += len(tested) - (1 if best is not None else 0)
        if grid_returns and tested:
            first_day = fold.test_start_ms // DAY_MS
            columns: dict[str, Any] = {
                grid_column(index): window_daily_returns(tested[index], fold.test_start_ms, fold.test_end_ms)
                for index in range(len(combos))
            }
            n_days = len(columns[grid_column(0)])
            keys = {"fold": fold.index, "time_ms": (first_day + np.arange(n_days, dtype="int64")) * DAY_MS}
            grid_parts.append(pd.DataFrame({**keys, **columns}))
        if best is not None and d - c >= 2:
            result = tested[best[1]]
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
    grid_frame: pd.DataFrame | None = None
    if grid_returns:
        names = [*GRID_KEYS, *(grid_column(index) for index in range(len(combos)))]
        grid_frame = pd.concat(grid_parts, ignore_index=True) if grid_parts else pd.DataFrame(columns=names)
        grid_frame = grid_frame.astype({"fold": "int64", "time_ms": "int64"})
    return WalkForwardResult(
        combined=combined,
        folds=pd.DataFrame(rows),
        n_configs=len(combos),
        n_train_runs=train_runs,
        objective=objective,
        grid_returns=grid_frame,
        grid_combos=[spec.params(combo) for combo in combos] if grid_returns else None,
        n_grid_runs=grid_runs,
    )
