"""Ringkasan hasil backtest: jumlah trade, biaya, hasil bersih, drawdown, dan kestabilan lintas periode."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from .bars import DAY_MS
from .engine import BacktestResult
from .stats import sharpe_ratio, t_test_mean_positive

DAYS_PER_YEAR = 365  # kripto berdagang setiap hari


def max_drawdown(equity: pd.Series | np.ndarray) -> float:
    """Penurunan terdalam dari puncak ke lembah, sebagai pecahan positif (0.1 = turun 10%)."""
    values = np.asarray(equity, dtype=float)
    if values.size == 0:
        return 0.0
    peak = np.maximum.accumulate(values)
    return float(np.max((peak - values) / peak))


def daily_returns(equity: pd.DataFrame, session_start_utc_hour: int = 0) -> pd.Series:
    """Return per session (hari mulai `session_start_utc_hour` UTC) dari kurva ekuitas per candle.

    Indeksnya nomor session (hari sejak epoch). Session pertama dihitung dari ekuitas candle pertama.
    """
    if equity.empty:
        return pd.Series(dtype=float)
    session = (equity["time_ms"].to_numpy(dtype="int64") - session_start_utc_hour * 3_600_000) // DAY_MS
    last = equity.groupby(session, sort=True)["equity"].last()
    return last.pct_change().dropna()


def longest_losing_streak(net_pnl: pd.Series | np.ndarray) -> int:
    """Rugi beruntun terpanjang (jumlah trade)."""
    longest = current = 0
    for value in np.asarray(net_pnl, dtype=float):
        current = current + 1 if value < 0 else 0
        longest = max(longest, current)
    return longest


def summarize(result: BacktestResult) -> dict[str, Any]:
    """Ringkas satu hasil backtest menjadi angka-angka yang wajib dilaporkan.

    Satuan: `*_pct` dalam persen, `*_pnl`, `fees`, `slippage_cost`, `funding` dalam mata uang kuotasi.
    `p_value` adalah uji t satu sisi pada return bersih per trade (apakah rata-ratanya di atas nol).
    """
    trades = result.trades
    n = len(trades)
    net = trades["net_pnl"].to_numpy(dtype=float) if n else np.array([])
    returns = trades["return_pct"].to_numpy(dtype=float) if n else np.array([])
    gross = float(trades["gross_pnl"].sum()) if n else 0.0
    fees = float(trades["fees"].sum()) if n else 0.0
    slippage = float(trades["slippage_cost"].sum()) if n else 0.0
    funding = float(trades["funding"].sum()) if n else 0.0
    wins = net[net > 0]
    losses = net[net < 0]
    t_stat, p_value = t_test_mean_positive(returns)
    daily = daily_returns(result.equity)
    sharpe_daily = sharpe_ratio(daily.to_numpy())
    bars_in_market = int(trades["bars_held"].clip(lower=1).sum()) if n else 0
    return {
        "n_trades": n,
        "n_bars": result.n_bars,
        "initial_equity": result.initial_equity,
        "final_equity": result.final_equity,
        "net_return_pct": (result.final_equity / result.initial_equity - 1.0) * 100.0,
        "gross_pnl": gross,
        "fees": fees,
        "slippage_cost": slippage,
        "funding": funding,
        "total_cost": fees + slippage + funding,
        "net_pnl": float(net.sum()) if n else 0.0,
        "win_rate_pct": float((net > 0).mean() * 100.0) if n else math.nan,
        "mean_trade_return_pct": float(returns.mean()) if n else math.nan,
        "median_trade_return_pct": float(np.median(returns)) if n else math.nan,
        "mean_r": float(np.nanmean(trades["r_multiple"].to_numpy(dtype=float))) if n else math.nan,
        "profit_factor": float(wins.sum() / -losses.sum()) if losses.size and wins.size else math.nan,
        "max_drawdown_pct": max_drawdown(result.equity["equity"]) * 100.0,
        "longest_losing_streak": longest_losing_streak(net),
        "t_stat": t_stat,
        "p_value": p_value,
        "sharpe_daily": sharpe_daily,
        "sharpe_annual": sharpe_daily * math.sqrt(DAYS_PER_YEAR) if math.isfinite(sharpe_daily) else math.nan,
        "n_days": int(len(daily)),
        "exposure_pct": min(100.0, bars_in_market / result.n_bars * 100.0) if result.n_bars else 0.0,
        "mean_bars_held": float(trades["bars_held"].mean()) if n else math.nan,
        "entry_signals": result.entry_signals,
        "rejected_signals": int(sum(result.rejections.values())),
        "kill_switch": result.kill_switch_ms is not None,
    }


def period_breakdown(trades: pd.DataFrame, by: str = "year") -> pd.DataFrame:
    """Hasil per periode kalender UTC (`year`, `quarter`, atau `month`), dari waktu masuk trade.

    Kolom: `period`, `n_trades`, `net_pnl`, `mean_trade_return_pct`, `win_rate_pct`, `total_cost`.
    """
    columns = ["period", "n_trades", "net_pnl", "mean_trade_return_pct", "win_rate_pct", "total_cost"]
    if trades.empty:
        return pd.DataFrame(columns=columns)
    when = pd.to_datetime(trades["entry_time"].to_numpy(dtype="int64"), unit="ms", utc=True)
    if by == "year":
        label = when.strftime("%Y")
    elif by == "quarter":
        label = when.strftime("%Y") + "-Q" + when.quarter.astype(str)
    elif by == "month":
        label = when.strftime("%Y-%m")
    else:
        raise ValueError("by harus 'year', 'quarter', atau 'month'")
    frame = trades.assign(period=np.asarray(label), cost=trades["fees"] + trades["slippage_cost"] + trades["funding"])
    grouped = frame.groupby("period", sort=True)
    out = grouped.agg(
        n_trades=("net_pnl", "size"),
        net_pnl=("net_pnl", "sum"),
        mean_trade_return_pct=("return_pct", "mean"),
        win_rate_pct=("net_pnl", lambda s: float((s > 0).mean() * 100.0)),
        total_cost=("cost", "sum"),
    ).reset_index()
    return out[columns]


def stability(periods: pd.DataFrame, value: str = "net_pnl") -> dict[str, Any]:
    """Kestabilan lintas periode: berapa periode yang hasil bersihnya positif, dan seberapa besar porsi
    periode terbaik terhadap total untung.

    `top_share` mendekati 1 berarti hampir semua untung datang dari satu periode saja.
    """
    if periods.empty:
        return {"n_periods": 0, "n_positive": 0, "positive_share": math.nan, "top_share": math.nan}
    values = periods[value].to_numpy(dtype=float)
    positive = values[values > 0]
    return {
        "n_periods": int(values.size),
        "n_positive": int(positive.size),
        "positive_share": float(positive.size / values.size),
        "top_share": float(positive.max() / positive.sum()) if positive.size else math.nan,
    }
