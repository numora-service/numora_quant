"""Pembentuk candle (menit bebas), statistik, dan metrik."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest
from scipy import stats as sps

from numora_quant._quant_core_calculation._1_data_n_research.io.kline_store import rows_to_frame, write_klines
from numora_quant._quant_core_calculation._2_strategy.strategies import get_strategy
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.bars import (
    BarError,
    infer_bar_ms,
    load_bars,
    normalize_bars,
    resample_minutes,
)
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.engine import BacktestConfig, run_backtest
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.holdout import (
    PROJECT_HOLDOUT,
    HoldoutError,
    HoldoutPolicy,
    check_range,
    format_ms,
    utc_ms,
)
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.metrics import (
    daily_returns,
    longest_losing_streak,
    max_drawdown,
    period_breakdown,
    stability,
    summarize,
)
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.stats import (
    benjamini_hochberg,
    bonferroni,
    deflated_sharpe_ratio,
    expected_max_sharpe,
    holm,
    probabilistic_sharpe_ratio,
    sharpe_ratio,
    t_test_mean_positive,
)

from ._helpers import DAY, FILTERS, HOUR, MINUTE, T0, make_bars, random_bars, raw_klines

# ---------------------------------------------------------------- candle


def minute_bars(n: int, start: int = T0) -> pd.DataFrame:
    rows = [(100.0 + i, 100.5 + i, 99.5 + i, 100.2 + i) for i in range(n)]
    return make_bars(rows, step=MINUTE, start=start)


def test_resample_free_minutes_45():
    out, dropped = resample_minutes(minute_bars(90), 45)
    assert dropped == 0
    assert list(out["open_time"]) == [T0, T0 + 45 * MINUTE]
    first = out.iloc[0]
    assert first["open"] == 100.0  # open candle pertama
    assert first["high"] == 100.5 + 44  # high tertinggi
    assert first["low"] == 99.5  # low terendah
    assert first["close"] == 100.2 + 44  # close candle terakhir
    assert first["volume"] == 45.0
    assert out.iloc[1]["open"] == 145.0


def test_resample_takes_extremes_from_the_middle_of_the_bar():
    rows = [(100.0, 100.5, 99.5, 100.0)] * 60
    rows[20] = (100.0, 130.0, 99.5, 100.0)  # high tertinggi di menit ke-20, bukan di menit pertama atau terakhir
    rows[40] = (100.0, 100.5, 70.0, 100.0)  # low terendah di menit ke-40
    out, dropped = resample_minutes(make_bars(rows, step=MINUTE), 60)
    assert dropped == 0 and len(out) == 1
    assert out.iloc[0]["high"] == 130.0
    assert out.iloc[0]["low"] == 70.0


@pytest.mark.parametrize("minutes", [7, 15, 30, 60, 240])
def test_resample_any_minute_count_keeps_only_full_bars(minutes):
    out, dropped = resample_minutes(minute_bars(1440), minutes)
    assert len(out) == 1440 // minutes
    # 7 menit tidak membagi habis sehari: batas candle (dari epoch) tidak jatuh di 00.00, jadi potongan di
    # awal dan di akhir sama-sama tidak lengkap dan dibuang.
    assert dropped == (2 if 1440 % minutes else 0)
    assert (np.diff(out["open_time"]) == minutes * MINUTE).all()
    assert (out["open_time"] % (minutes * MINUTE) == 0).all()


def test_resample_drops_bars_with_missing_minutes():
    source = minute_bars(180).drop(index=70).reset_index(drop=True)  # menit ke-70 hilang, di jam kedua
    out, dropped = resample_minutes(source, 60)
    assert dropped == 1
    assert list(out["open_time"]) == [T0, T0 + 2 * HOUR]
    # Data yang mulai di tengah jam: jam pertama tidak lengkap dan dibuang.
    late, dropped_late = resample_minutes(minute_bars(170, start=T0 + 10 * MINUTE), 60)
    assert dropped_late == 1
    assert list(late["open_time"]) == [T0 + HOUR, T0 + 2 * HOUR]


def test_resample_rejects_bad_timeframe():
    bars = minute_bars(10)
    for bad in (0, -5, 1.5, True, "60"):
        with pytest.raises(BarError):
            resample_minutes(bars, bad)  # type: ignore[arg-type]
    with pytest.raises(BarError, match="kelipatan"):
        resample_minutes(bars, 7, base_minutes=5)
    same, dropped = resample_minutes(bars, 1)
    assert dropped == 0 and len(same) == 10


def test_normalize_bars_rejects_broken_candles():
    good = minute_bars(5)
    assert normalize_bars(good)["open_time"].tolist() == good["open_time"].tolist()
    broken = good.copy()
    broken.loc[2, "high"] = broken.loc[2, "low"] - 1
    with pytest.raises(BarError, match="high"):
        normalize_bars(broken)
    zero = good.copy()
    zero.loc[1, "close"] = 0.0
    with pytest.raises(BarError):
        normalize_bars(zero)
    with pytest.raises(BarError, match="volume"):
        normalize_bars(good.drop(columns="volume"))
    shuffled = pd.concat([good.iloc[3:], good.iloc[:3], good.iloc[:1]])
    assert normalize_bars(shuffled)["open_time"].tolist() == good["open_time"].tolist()
    assert infer_bar_ms(good) == MINUTE
    with pytest.raises(BarError):
        infer_bar_ms(good.iloc[:1])


def test_load_bars_reads_store_and_builds_timeframe(tmp_path):
    write_klines(tmp_path, rows_to_frame(raw_klines(minute_bars(3 * 1440))), "BTCUSDT", "1m")
    bars, info = load_bars("BTCUSDT", 45, "2024-01-01", "2024-01-02", data_dir=tmp_path)
    assert info["source_rows"] == 2 * 1440  # hari akhir dibaca penuh, hari ketiga tidak ikut
    assert info["source_gaps"] == 0
    assert len(bars) == 64
    assert info["start_ms"] == T0 and info["end_ms"] == T0 + 2 * DAY
    assert info["touches_holdout"] is False
    with pytest.raises(BarError, match="Tidak ada candle"):
        load_bars("BTCUSDT", 60, "2023-01-01", "2023-01-02", data_dir=tmp_path)
    with pytest.raises(BarError, match="lebih awal"):
        load_bars("BTCUSDT", 60, "2024-01-02", "2024-01-01", data_dir=tmp_path)


def test_load_bars_refuses_holdout_before_reading_anything(tmp_path):
    missing = tmp_path / "tidak_ada"
    with pytest.raises(HoldoutError):
        load_bars("BTCUSDT", 60, "2026-04-01", "2026-05-01", data_dir=missing)
    with pytest.raises(HoldoutError):
        load_bars("BTCUSDT", 60, "2026-12-25", "2026-12-25", data_dir=missing)
    # Hari terakhir sebelum holdout dan hari pertama sesudahnya boleh (di sini gagal hanya karena datanya tidak ada).
    for day in ("2026-04-30", "2026-12-26"):
        with pytest.raises(BarError):
            load_bars("BTCUSDT", 60, day, day, data_dir=missing)


def test_holdout_policy_boundaries():
    assert PROJECT_HOLDOUT.start_ms == utc_ms(2026, 5, 1)
    assert format_ms(PROJECT_HOLDOUT.end_ms).startswith("2026-12-26")
    assert not PROJECT_HOLDOUT.overlaps(0, PROJECT_HOLDOUT.start_ms)
    assert PROJECT_HOLDOUT.overlaps(0, PROJECT_HOLDOUT.start_ms + 1)
    assert not PROJECT_HOLDOUT.overlaps(PROJECT_HOLDOUT.end_ms, PROJECT_HOLDOUT.end_ms + DAY)
    assert check_range(0, 10, None, None) is False
    with pytest.raises(ValueError):
        HoldoutPolicy(10, 10)


# ---------------------------------------------------------------- statistik


def test_t_test_matches_scipy_and_hand_value():
    t, p = t_test_mean_positive([1, 2, 3, 4, 5])
    assert t == pytest.approx(3 / (math.sqrt(2.5) / math.sqrt(5)))  # 4,2426
    reference = sps.ttest_1samp([1, 2, 3, 4, 5], 0.0, alternative="greater")
    assert p == pytest.approx(reference.pvalue)
    assert p < 0.01
    # Rata-rata negatif: p satu sisi mendekati 1, jadi rugi tidak pernah tampak "signifikan".
    assert t_test_mean_positive([-1, -2, -3, -4, -5])[1] > 0.99
    assert t_test_mean_positive([1.0])[1] == 1.0
    assert t_test_mean_positive([2.0, 2.0, 2.0])[1] == 1.0
    assert t_test_mean_positive([1, 2, float("nan"), 3])[0] == pytest.approx(t_test_mean_positive([1, 2, 3])[0])


def test_multiple_testing_corrections():
    assert bonferroni(0.01, 10) == pytest.approx(0.1)
    assert bonferroni(0.2, 10) == 1.0
    assert bonferroni(float("nan"), 3) == 1.0
    with pytest.raises(ValueError):
        bonferroni(0.01, 0)
    assert holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
    assert benjamini_hochberg([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.04, 0.04])
    assert holm([]) == [] and benjamini_hochberg([]) == []
    # Urutan keketatan: Bonferroni >= Holm >= BH untuk setiap p.
    rng = np.random.default_rng(0)
    p = rng.uniform(0, 0.2, 25).tolist()
    for raw, h, bh in zip(p, holm(p), benjamini_hochberg(p), strict=True):
        assert bonferroni(raw, len(p)) >= h - 1e-12 >= bh - 1e-12 >= raw - 1e-12


def test_sharpe_and_deflated_sharpe_fall_with_more_trials():
    rng = np.random.default_rng(2)
    returns = rng.normal(0.001, 0.01, 500)
    assert sharpe_ratio(returns) == pytest.approx(returns.mean() / returns.std(ddof=1))
    assert math.isnan(sharpe_ratio([0.01]))
    assert math.isnan(sharpe_ratio([0.01, 0.01, 0.01]))
    assert probabilistic_sharpe_ratio(0.1, 500, 0.0, 3.0, benchmark=0.1) == pytest.approx(0.5)
    assert probabilistic_sharpe_ratio(0.2, 500, 0.0, 3.0) > 0.99
    assert expected_max_sharpe(1, 0.05) == 0.0
    assert 0 < expected_max_sharpe(10, 0.05) < expected_max_sharpe(100, 0.05) < expected_max_sharpe(2000, 0.05)
    with pytest.raises(ValueError):
        expected_max_sharpe(0, 0.05)
    values = [deflated_sharpe_ratio(returns, n) for n in (1, 10, 100, 2000)]
    assert values[0] > values[1] > values[2] > values[3]
    assert all(0.0 <= v <= 1.0 for v in values)


# ---------------------------------------------------------------- metrik


def test_drawdown_streak_and_daily_returns():
    assert max_drawdown([100, 120, 90, 130, 117]) == pytest.approx(0.25)
    assert max_drawdown([100, 101, 102]) == 0.0
    assert max_drawdown([]) == 0.0
    assert longest_losing_streak([1, -1, -1, 2, -1, -1, -1, 0, -1]) == 3
    assert longest_losing_streak([]) == 0
    equity = pd.DataFrame(
        {"time_ms": [T0 + HOUR, T0 + 23 * HOUR, T0 + DAY + HOUR, T0 + 2 * DAY + HOUR], "equity": [100, 110, 121, 108.9]}
    )
    assert daily_returns(equity).tolist() == pytest.approx([0.1, -0.1])
    # Session yang mulai jam 02.00 UTC menggeser batas hari.
    assert len(daily_returns(equity, session_start_utc_hour=2)) == 2
    assert daily_returns(equity.iloc[:0]).empty


def test_summary_is_consistent_with_trades():
    bars = random_bars(3000, seed=4)
    result = run_backtest(bars, get_strategy("donchian_breakout").signals(bars), BacktestConfig(filters=FILTERS))
    s = summarize(result)
    trades = result.trades
    assert s["n_trades"] == len(trades) > 20
    assert s["total_cost"] == pytest.approx(s["fees"] + s["slippage_cost"] + s["funding"])
    assert s["net_pnl"] == pytest.approx(s["gross_pnl"] - s["total_cost"])
    assert s["final_equity"] - s["initial_equity"] == pytest.approx(s["net_pnl"])
    assert s["net_return_pct"] == pytest.approx(s["net_pnl"] / 10_000 * 100)
    assert s["win_rate_pct"] == pytest.approx((trades["net_pnl"] > 0).mean() * 100)
    assert s["max_drawdown_pct"] == pytest.approx(max_drawdown(result.equity["equity"]) * 100)
    wins, losses = (
        trades.loc[trades["net_pnl"] > 0, "net_pnl"].sum(),
        -trades.loc[trades["net_pnl"] < 0, "net_pnl"].sum(),
    )
    assert s["profit_factor"] == pytest.approx(wins / losses)
    t, p = t_test_mean_positive(trades["return_pct"])
    assert s["t_stat"] == pytest.approx(t) and s["p_value"] == pytest.approx(p)
    assert 0 < s["exposure_pct"] < 100
    assert s["rejected_signals"] == sum(result.rejections.values())


def test_summary_of_run_without_trades():
    bars = random_bars(50)
    spec = get_strategy("donchian_breakout")
    result = run_backtest(bars, spec.signals(bars, {"entry_period": 200}), BacktestConfig(filters=FILTERS))
    s = summarize(result)
    assert s["n_trades"] == 0 and s["net_pnl"] == 0.0 and s["total_cost"] == 0.0
    assert s["p_value"] == 1.0
    assert math.isnan(s["mean_trade_return_pct"])
    assert period_breakdown(result.trades).empty
    assert stability(period_breakdown(result.trades))["n_periods"] == 0


def test_period_breakdown_and_stability():
    year = 365 * DAY
    trades = pd.DataFrame(
        {
            "entry_time": [T0, T0 + DAY, T0 + year + 5 * DAY, T0 + 2 * year + 5 * DAY, T0 + 2 * year + 9 * DAY],
            "net_pnl": [10.0, -4.0, -5.0, 30.0, 20.0],
            "return_pct": [0.1, -0.04, -0.05, 0.3, 0.2],
            "fees": [1.0] * 5,
            "slippage_cost": [0.5] * 5,
            "funding": [0.0] * 5,
        }
    )
    periods = period_breakdown(trades, by="year")
    assert periods["period"].tolist() == ["2024", "2025", "2026"]
    assert periods["n_trades"].tolist() == [2, 1, 2]
    assert periods["net_pnl"].tolist() == [6.0, -5.0, 50.0]
    assert periods["win_rate_pct"].tolist() == [50.0, 0.0, 100.0]
    assert periods["total_cost"].tolist() == [3.0, 1.5, 3.0]
    stable = stability(periods)
    assert stable["n_periods"] == 3 and stable["n_positive"] == 2
    assert stable["positive_share"] == pytest.approx(2 / 3)
    assert stable["top_share"] == pytest.approx(50 / 56)
    assert period_breakdown(trades, by="month")["period"].iloc[0] == "2024-01"
    assert period_breakdown(trades, by="quarter")["period"].iloc[0] == "2024-Q1"
    with pytest.raises(ValueError):
        period_breakdown(trades, by="week")
