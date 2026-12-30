"""Monte Carlo risiko jalur: hitungan tangan, seed, kedua metode, kasus tepi, batas memori, kecepatan."""

from __future__ import annotations

import itertools
import math
import time
import tracemalloc

import numpy as np
import pandas as pd
import pytest

from numora_quant._quant_core_calculation._3_backtest_n_optimizing import monte_carlo as mc
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.metrics import (
    longest_losing_streak,
    max_drawdown,
)


def hand_path(seq):
    """Hitungan tangan satu jalur: hasil akhir %, drawdown %, rugi beruntun."""
    equity = [1.0]
    for r in seq:
        equity.append(equity[-1] * (1.0 + r))
    peak, dd = equity[0], 0.0
    for e in equity:
        peak = max(peak, e)
        dd = max(dd, (peak - e) / peak)
    streak = best = 0
    for r in seq:
        streak = streak + 1 if r < 0 else 0
        best = max(best, streak)
    return round((equity[-1] - 1.0) * 100.0, 9), round(dd * 100.0, 9), best


def path_keys(res):
    return {
        (round(f, 9), round(d, 9), int(s))
        for f, d, s in zip(res.final_return_pct, res.max_drawdown_pct, res.longest_losing_streak, strict=True)
    }


# --- trade_returns -----------------------------------------------------------


def test_trade_returns_uses_equity_before_and_exit_order():
    trades = pd.DataFrame(
        {
            "exit_time": [300, 100, 200],
            "net_pnl": [-50.0, 100.0, 220.0],
            "equity_before": [10_320.0, 10_000.0, 10_100.0],
        }
    )
    out = mc.trade_returns(trades, 10_000.0)
    np.testing.assert_allclose(out, [100 / 10_000, 220 / 10_100, -50 / 10_320])


def test_trade_returns_rebuilds_equity_without_column_and_accepts_records():
    records = [{"exit_time": 2, "net_pnl": -100.0}, {"exit_time": 1, "net_pnl": 200.0}]
    out = mc.trade_returns(records, 1_000.0)
    np.testing.assert_allclose(out, [0.2, -100 / 1_200])
    assert mc.trade_returns(pd.DataFrame(columns=["net_pnl"]), 1_000.0).size == 0


def test_trade_returns_compound_matches_final_equity():
    # Ekuitas berpindah hanya lewat trade: produk (1 + r) = ekuitas akhir / awal.
    net = [120.0, -80.0, 45.0, -10.0]
    before = list(np.cumsum([1_000.0, *net[:-1]]))
    trades = pd.DataFrame({"exit_time": [1, 2, 3, 4], "net_pnl": net, "equity_before": before})
    r = mc.trade_returns(trades, 1_000.0)
    assert np.prod(1 + r) == pytest.approx((1_000.0 + sum(net)) / 1_000.0)


@pytest.mark.parametrize(
    "frame",
    [
        pd.DataFrame({"pnl": [1.0]}),
        pd.DataFrame({"net_pnl": [np.nan]}),
        pd.DataFrame({"net_pnl": [1.0], "equity_before": [0.0]}),
    ],
)
def test_trade_returns_rejects_bad_tables(frame):
    with pytest.raises(ValueError):
        mc.trade_returns(frame, 1_000.0)


def test_trade_returns_rejects_bad_initial_equity():
    with pytest.raises(ValueError, match="initial_equity"):
        mc.trade_returns(pd.DataFrame({"net_pnl": [1.0]}), 0.0)


# --- hitungan tangan ---------------------------------------------------------


def test_iid_two_trades_hand_computation():
    r = [0.10, -0.20]
    res = mc.simulate(r, n_paths=4_000, seed=1)
    # Empat urutan mungkin: ++, +-, -+, --.
    expected = {hand_path(seq) for seq in itertools.product(r, repeat=2)}
    assert expected == {(21.0, 0.0, 0), (-12.0, 20.0, 1), (-36.0, 36.0, 2)}
    assert path_keys(res) == expected
    # +- dan -+ sama hasil akhir dan drawdown-nya: 1,1 x 0,8 = 0,88; puncak 1,1 -> 0,88 = 20%; 1 -> 0,8 = 20%.
    finals = np.round(res.final_return_pct, 9)
    assert np.mean(finals == 21.0) == pytest.approx(0.25, abs=0.03)
    assert np.mean(finals == -12.0) == pytest.approx(0.50, abs=0.03)
    assert np.mean(finals == -36.0) == pytest.approx(0.25, abs=0.03)


def test_iid_three_trades_all_sequences():
    r = [0.05, -0.10, 0.02]
    res = mc.simulate(r, n_paths=6_000, seed=2)
    expected = {hand_path(seq) for seq in itertools.product(r, repeat=3)}
    assert path_keys(res) == expected  # 27 urutan; semua muncul dengan 6.000 jalur


def test_block_full_length_gives_rotations():
    r = [0.05, -0.10, 0.02]
    res = mc.simulate(r, n_paths=600, seed=3, method="block", block=3)
    rotations = [r[i:] + r[:i] for i in range(3)]
    expected = {hand_path(seq) for seq in rotations}
    assert path_keys(res) == expected
    # Tiap jalur memang rotasi deret asli (cek kurva lengkap).
    curves = {tuple(np.round(row, 12)) for row in res.equity}
    hand_curves = {tuple(np.round(np.r_[1.0, np.cumprod(1 + np.array(seq))], 12)) for seq in rotations}
    assert curves == hand_curves
    # Semua permutasi (bukan hanya rotasi) punya hasil akhir sama; hanya drawdown yang berbeda.
    finals = {hand_path(p)[0] for p in itertools.permutations(r)}
    assert len(finals) == 1


def test_block_paths_are_contiguous_circular_runs():
    r = np.arange(1, 11) / 1_000.0  # return unik, jadi indeksnya bisa dibaca ulang
    res = mc.simulate(r, n_paths=50, seed=4, method="block", block=4, horizon=12)
    steps = res.equity[:, 1:] / res.equity[:, :-1] - 1.0
    idx = np.rint(steps * 1_000.0).astype(int) - 1
    for row in idx:
        for b in range(3):
            chunk = row[b * 4 : (b + 1) * 4]
            assert np.all((np.diff(chunk) % 10) == 1)


def test_drawdown_and_streak_match_project_functions():
    rng = np.random.default_rng(5)
    r = rng.normal(0.0, 0.03, 60)
    res = mc.simulate(r, n_paths=30, seed=6)
    steps = res.equity[:, 1:] / res.equity[:, :-1] - 1.0
    for i in range(res.n_paths):
        assert res.max_drawdown_pct[i] == pytest.approx(max_drawdown(res.equity[i]) * 100.0, rel=1e-12, abs=1e-12)
        assert res.longest_losing_streak[i] == longest_losing_streak(steps[i])
    actual = mc.actual_path(r)
    curve = np.r_[1.0, np.cumprod(1 + r)]
    assert actual["max_drawdown_pct"] == pytest.approx(max_drawdown(curve) * 100.0)
    assert actual["longest_losing_streak"] == longest_losing_streak(r)
    assert actual["final_return_pct"] == pytest.approx((curve[-1] - 1) * 100.0)


# --- seed, metode, kasus tepi -----------------------------------------------


@pytest.mark.parametrize("method", ["iid", "block"])
def test_same_seed_same_paths_and_different_seed_differs(method):
    r = np.random.default_rng(7).normal(0.001, 0.02, 80)
    a = mc.simulate(r, n_paths=200, seed=11, method=method)
    b = mc.simulate(r, n_paths=200, seed=11, method=method)
    c = mc.simulate(r, n_paths=200, seed=12, method=method)
    np.testing.assert_array_equal(a.equity, b.equity)
    assert not np.array_equal(a.equity, c.equity)
    assert a.block == (1 if method == "iid" else mc.default_block(80))


@pytest.mark.parametrize("method", ["iid", "block"])
def test_path_prefix_unchanged_when_horizon_extended(method):
    # Trade ke-1..k tiap jalur (diambil acak dari SELURUH daftar trade) dan kurva sampai k tidak berubah bila
    # horizon diperpanjang, jadi pita fan di nomor trade k hanya bergantung pada langkah jalur 1..k.
    r = np.random.default_rng(8).normal(0.0, 0.02, 50)
    short = mc.simulate(r, n_paths=300, seed=9, method=method, block=5, horizon=20)
    long = mc.simulate(r, n_paths=300, seed=9, method=method, block=5, horizon=45)
    np.testing.assert_array_equal(short.equity, long.equity[:, :21])
    np.testing.assert_array_equal(mc.fan(short)["p50"], mc.fan(long, max_points=1_000)["p50"][:21])


@pytest.mark.parametrize("method", ["iid", "block"])
def test_constant_returns_all_paths_equal(method):
    res = mc.simulate([0.01] * 30, n_paths=100, seed=0, method=method)
    assert np.all(res.equity == res.equity[0])
    assert res.final_return_pct[0] == pytest.approx((1.01**30 - 1) * 100.0)
    assert np.all(res.max_drawdown_pct == 0.0)
    s = mc.summary(res, dd_limit_pct=10.0, loss_streak_limit=3)
    assert len(set(s["percentiles"]["final_return_pct"].values())) == 1


def test_all_losses_probability_one():
    res = mc.simulate([-0.01, -0.02, -0.005], n_paths=500, seed=1, method="block", block=2, horizon=10)
    s = mc.summary(res, dd_limit_pct=50.0, loss_streak_limit=10)
    assert s["prob_loss_pct"] == 100.0
    assert s["prob_streak_limit_pct"] == 100.0
    assert s["prob_dd_limit_pct"] == 0.0


def test_summary_hand_numbers():
    r = [0.10, -0.20]
    res = mc.simulate(r, n_paths=4_000, seed=1)
    s = mc.summary(res, dd_limit_pct=20.0, loss_streak_limit=2, actual=mc.actual_path(r))
    finals = res.final_return_pct
    assert s["prob_loss_pct"] == pytest.approx(np.mean(finals <= 0) * 100.0)
    # Drawdown >= 20% pada +-, -+, -- (tepat 20% ikut, seperti kill switch).
    assert s["prob_dd_limit_pct"] == pytest.approx(np.mean(finals < 0) * 100.0)
    assert s["prob_streak_limit_pct"] == pytest.approx(np.mean(np.round(finals, 9) == -36.0) * 100.0)
    assert s["percentiles"]["final_return_pct"]["50"] == pytest.approx(-12.0)
    # Urutan asli +-: hasil -12% = jalur tengah; persentil = (n_kurang + n_sama / 2) / n.
    n_less = np.count_nonzero(np.round(finals, 9) < -12.0)
    n_equal = np.count_nonzero(np.round(finals, 9) == -12.0)
    assert s["actual_rank"]["final_return_pct"] == pytest.approx((n_less + 0.5 * n_equal) / finals.size * 100.0)
    assert s["actual"]["max_drawdown_pct"] == pytest.approx(20.0)


def test_summary_and_fan_are_simple_types():
    res = mc.simulate(np.random.default_rng(3).normal(0, 0.01, 40), n_paths=100, seed=0)
    s = mc.summary(res, dd_limit_pct=5.0, loss_streak_limit=3, actual={"max_drawdown_pct": 4.0, "x": 1.0})
    assert set(s["actual_rank"]) == {"max_drawdown_pct"}
    f = mc.fan(res, max_points=10)
    assert len(f["trade"]) == 10 and f["trade"][0] == 0 and f["trade"][-1] == 40
    assert set(f) == {"trade", "p5", "p25", "p50", "p75", "p95"}
    assert all(isinstance(v, float) for v in f["p50"])
    assert all(a <= b for a, b in zip(f["p5"], f["p95"], strict=True))
    assert f["p50"][0] == 0.0
    full = mc.fan(res)
    assert len(full["trade"]) == 41
    np.testing.assert_allclose(full["p50"], (np.percentile(res.equity, 50, axis=0) - 1) * 100)


def test_text_rows_use_indonesian_format():
    r = [0.10, -0.20]
    res = mc.simulate(r, n_paths=400, seed=1)
    s = mc.summary(res, dd_limit_pct=12.5, loss_streak_limit=2, actual=mc.actual_path(r))
    rows = mc.summary_rows(s)
    assert [row["ukuran"] for row in rows] == [mc.METRIC_LABELS[m] for m in mc.METRICS]
    assert rows[0]["p50"] == "-12,00%"
    assert rows[1]["asli"].startswith("20,00% (persentil ")
    assert rows[2]["p95"] == "2"
    prob = mc.probability_rows(s)
    assert "12,5%" in prob[1]["peristiwa"]
    assert prob[0]["peluang"].endswith("%") and "," in prob[0]["peluang"]
    assert mc.settings_text(s).startswith("400 jalur, 2 trade per jalur")
    no_actual = mc.summary_rows(mc.summary(res, dd_limit_pct=10.0, loss_streak_limit=2))
    assert all(row["asli"] == "-" for row in no_actual)


# --- masukan rusak dan batas ------------------------------------------------


@pytest.mark.parametrize("bad", [[], [0.01, math.nan], [0.01, math.inf], [0.01, -1.0], [-1.5]])
def test_bad_returns_rejected(bad):
    with pytest.raises(ValueError):
        mc.simulate(bad, n_paths=10)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"n_paths": 0},
        {"horizon": 0},
        {"method": "shuffle"},
        {"method": "block", "block": 0},
        {"method": "block", "block": 6},
    ],
)
def test_bad_settings_rejected(kwargs):
    with pytest.raises(ValueError):
        mc.simulate([0.01, -0.02, 0.03, 0.0, 0.01], **kwargs)


def test_bad_summary_and_fan_settings_rejected():
    res = mc.simulate([0.01, -0.02], n_paths=10)
    with pytest.raises(ValueError):
        mc.summary(res, dd_limit_pct=0.0, loss_streak_limit=3)
    with pytest.raises(ValueError):
        mc.summary(res, dd_limit_pct=10.0, loss_streak_limit=0)
    with pytest.raises(ValueError):
        mc.fan(res, max_points=1)
    with pytest.raises(ValueError):
        mc.fan(res, quantiles=(150,))


def test_memory_limit_message():
    with pytest.raises(ValueError, match="melebihi batas"):
        mc.simulate([0.01, -0.01], n_paths=100_000, horizon=mc.MAX_CELLS // 100_000 + 1)


def test_default_block_rule():
    assert mc.default_block(1) == 1
    assert mc.default_block(8) == 2
    assert mc.default_block(700) == 9


def test_speed_10k_paths_700_trades():
    r = np.random.default_rng(0).normal(0.001, 0.01, 700)
    for method in ("iid", "block"):
        start = time.perf_counter()
        res = mc.simulate(r, n_paths=10_000, seed=0, method=method)
        mc.summary(res, dd_limit_pct=10.0, loss_streak_limit=5, actual=mc.actual_path(r))
        mc.fan(res)
        elapsed = time.perf_counter() - start
        assert elapsed < 5.0, f"{method}: {elapsed:.2f} detik"


# --- peringkat nilai kembar, potongan memori, regresi seed -----------------


def test_actual_rank_full_rotation_ties_with_rounding():
    # block = n: semua jalur rotasi deret asli, jadi hasil akhirnya sama secara matematis. Urutan perkalian
    # membuat digit terakhir berbeda; peringkat tetap harus tepat di tengah (50).
    r = np.random.default_rng(681).normal(0.0005, 0.01, 681)
    res = mc.simulate(r, n_paths=400, seed=0, method="block", block=681)
    assert np.unique(res.final_return_pct).size > 1  # memang ada beda pembulatan
    s = mc.summary(res, dd_limit_pct=10.0, loss_streak_limit=5, actual=mc.actual_path(r))
    assert s["actual_rank"]["final_return_pct"] == pytest.approx(50.0)


def test_percentile_rank_tolerance_and_strict_less():
    values = np.array([1.0, 2.0, 2.0 * (1 + 1e-12), 2.0 * (1 - 1e-12), 3.0, 0.0])
    # Tiga kembar untuk x = 2 (2 dan dua tetangga pembulatan); yang lebih kecil hanya 1.0 dan 0.0.
    assert mc._percentile_rank(values, 2.0) == pytest.approx((2 + 0.5 * 3) / 6 * 100)
    assert mc._percentile_rank(values, 0.0) == pytest.approx(0.5 / 6 * 100)
    assert mc._percentile_rank(values, 2.1) == pytest.approx(5 / 6 * 100)


def reference_simulate(r, n_paths, seed, block, horizon):
    """Cara lama (satu tarikan penuh, tanpa potongan) sebagai pembanding regresi."""
    r = np.asarray(r, dtype=float)
    n = r.size
    rng = np.random.default_rng(seed)
    n_blocks = -(-horizon // block)
    starts = rng.integers(0, n, size=(n_blocks, n_paths)).T
    index = ((starts[:, :, None] + np.arange(block)) % n).reshape(n_paths, n_blocks * block)[:, :horizon]
    steps = r[index]
    equity = np.empty((n_paths, horizon + 1))
    equity[:, 0] = 1.0
    np.cumprod(1.0 + steps, axis=1, out=equity[:, 1:])
    peak = np.maximum.accumulate(equity, axis=1)
    max_dd = np.max((peak - equity) / peak, axis=1) * 100.0
    streak = np.array([longest_losing_streak(row) for row in steps])
    return equity, (equity[:, -1] - 1.0) * 100.0, max_dd, streak


@pytest.mark.parametrize("chunk", [1, 7, 64, 1_000, 10_000_000])
@pytest.mark.parametrize(
    "method,block,horizon", [("iid", None, 37), ("block", 5, 37), ("block", 4, 83), ("block", 57, 57)]
)
def test_chunking_does_not_change_results(monkeypatch, chunk, method, block, horizon):
    r = np.random.default_rng(42).normal(0.0, 0.02, 57)
    monkeypatch.setattr(mc, "CHUNK_CELLS", chunk)
    res = mc.simulate(r, n_paths=23, seed=5, method=method, block=block, horizon=horizon)
    ref = reference_simulate(r, 23, 5, res.block, horizon)
    np.testing.assert_array_equal(res.equity, ref[0])
    np.testing.assert_array_equal(res.final_return_pct, ref[1])
    np.testing.assert_array_equal(res.max_drawdown_pct, ref[2])
    np.testing.assert_array_equal(res.longest_losing_streak, ref[3])


@pytest.mark.parametrize(
    "kwargs,final,dd,streak,eq17",
    [
        (
            {"method": "iid"},
            [27.202771247480605, 3.879715952244678, -1.7261116780568186],
            [4.986144777936621, 6.772658621217416, 16.876639304840246],
            [3, 3, 5],
            1.0387971595224468,
        ),
        (
            {"method": "block"},
            [37.42504536595605, -0.8326552602674342, 0.8966584531252098],
            [4.6135163902211875, 7.1065286696688625, 13.791932765070092],
            [3, 5, 7],
            0.9916734473973257,
        ),
        (
            {"method": "block", "block": 5, "horizon": 83},
            [34.37710180182953, 1.4501453233350725, -2.0015354152714493],
            [8.068200090104373, 9.08635086932286, 17.626706562463607],
            [4, 6, 5],
            1.0145014532333507,
        ),
    ],
)
def test_seed_regression_fixed_values(kwargs, final, dd, streak, eq17):
    # Angka dicatat dari versi sebelum pemotongan per sel; seed yang sama harus memberi angka yang sama.
    r = np.random.default_rng(42).normal(0.001, 0.02, 57)
    res = mc.simulate(r, n_paths=40, seed=123, **kwargs)
    rows = [0, 17, 39]
    np.testing.assert_allclose(res.final_return_pct[rows], final, rtol=1e-13)
    np.testing.assert_allclose(res.max_drawdown_pct[rows], dd, rtol=1e-13)
    assert res.longest_losing_streak[rows].tolist() == streak
    assert res.equity[17, -1] == pytest.approx(eq17, rel=1e-14)


@pytest.mark.parametrize("shape", [(5_000, 200), (100, 10_000)])
def test_temporary_memory_bounded_by_chunk(shape):
    # Memori sementara (di luar kurva hasil) dibatasi ukuran potongan, bukan oleh bentuk n_paths x horizon.
    n_paths, horizon = shape
    r = np.random.default_rng(0).normal(0.0, 0.01, 500)
    tracemalloc.start()
    try:
        res = mc.simulate(r, n_paths=n_paths, seed=0, method="iid", horizon=horizon)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    extra = peak - res.equity.nbytes
    assert extra < 12 * 8 * mc.CHUNK_CELLS + 64 * n_paths  # sekitar 100 MB batas atas longgar


# ---------------------------------------------------------------------- kesimpulan
def _summary_for(final, *, prob_loss, n_trades=100, method="block", dd_limit=20.0, streak_limit=5, rank=50.0):
    """Ringkasan buatan: hanya angka yang dibaca `conclusion`. `final` = (P5, P50, P95) hasil akhir."""
    spread = {"5": 3.0, "25": 5.0, "50": 8.0, "75": 12.0, "95": 21.5}
    return {
        "n_paths": 1000,
        "n_trades": n_trades,
        "horizon": n_trades,
        "method": method,
        "block": 4,
        "seed": 0,
        "dd_limit_pct": dd_limit,
        "loss_streak_limit": streak_limit,
        "percentiles": {
            "final_return_pct": {"5": final[0], "25": final[0], "50": final[1], "75": final[2], "95": final[2]},
            "max_drawdown_pct": spread,
            "longest_losing_streak": {"5": 2.0, "25": 3.0, "50": 4.0, "75": 5.0, "95": 7.0},
        },
        "prob_loss_pct": prob_loss,
        "prob_dd_limit_pct": None if dd_limit is None else 6.5,
        "prob_streak_limit_pct": None if streak_limit is None else 61.0,
        "actual": {"max_drawdown_pct": 9.25},
        "actual_rank": {"max_drawdown_pct": rank},
    }


@pytest.mark.parametrize(
    ("final", "prob_loss", "start"),
    [
        ((-40.0, -25.0, -1.5), 99.0, "Hampir semua jalur berakhir rugi"),
        ((-40.0, -25.0, 0.0), 95.0, "Hampir semua jalur berakhir rugi"),  # P95 tepat nol masih bukan untung
        ((-30.0, -2.0, 12.0), 50.0, "Lebih banyak jalur yang rugi"),
        ((-30.0, 4.0, 40.0), 49.9, "Kebanyakan jalur berakhir positif, tetapi 49,9% jalur"),
        ((0.0, 4.0, 40.0), 5.0, "Kebanyakan jalur berakhir positif"),
        ((0.5, 14.0, 40.0), 3.0, "Di simulasi ini jalur yang buruk sekalipun (P5) masih berakhir positif (+0,50%)"),
    ],
)
def test_conclusion_headline_rules(final, prob_loss, start):
    out = mc.conclusion(_summary_for(final, prob_loss=prob_loss), feasible=False)
    assert out["headline"].startswith(start)
    assert out["headline"].endswith("jadi tidak ada angka di sini yang menjadi bukti untung.")
    feasible = mc.conclusion(_summary_for(final, prob_loss=prob_loss), feasible=True)["headline"]
    assert feasible.endswith("tidak menjamin hasil ke depan.") and "belum dinyatakan layak" not in feasible


def test_conclusion_rows_read_numbers_from_summary():
    out = mc.conclusion(_summary_for((-30.5, 4.25, 40.0), prob_loss=37.24), feasible=False)
    rows = {row["topik"]: row["isi"] for row in out["rows"]}
    assert list(rows) == ["Hasil akhir", "Drawdown terdalam", "Rugi beruntun", "Urutan asli", "Catatan"]
    assert "Nilai tengah +4,25%" in rows["Hasil akhir"] and "di antara -30,50% dan +40,00%" in rows["Hasil akhir"]
    assert "37,2% jalur berakhir rugi atau impas" in rows["Hasil akhir"]
    assert "Nilai tengah 8,00%; satu dari dua puluh jalur turun 21,50% atau lebih" in rows["Drawdown terdalam"]
    assert "Batas kill switch 20,0% tercapai di 6,5% jalur." in rows["Drawdown terdalam"]
    assert "Nilai tengah 4 trade" in rows["Rugi beruntun"] and "mencapai 7 trade atau lebih" in rows["Rugi beruntun"]
    assert "Batas rugi beruntun 5 trade tercapai di 61,0% jalur: lebih sering tercapai" in rows["Rugi beruntun"]
    assert "di tengah sebaran (persentil 50)" in rows["Urutan asli"] and "9,25%" in rows["Urutan asli"]
    assert "Metode blok menjaga rentetan sepanjang 4 trade" in rows["Catatan"]
    assert all(isinstance(text, str) and text for text in rows.values())


@pytest.mark.parametrize(
    ("rank", "text"),
    [
        (25.0, "lebih dangkal daripada 75% jalur"),
        (10.0, "lebih dangkal daripada 90% jalur"),
        (75.0, "lebih dalam daripada 75% jalur"),
        (99.0, "lebih dalam daripada 99% jalur"),
        (25.1, "di tengah sebaran"),
        (74.9, "di tengah sebaran"),
    ],
)
def test_conclusion_actual_order_thresholds(rank, text):
    out = mc.conclusion(_summary_for((-5.0, 4.0, 20.0), prob_loss=30.0, rank=rank), feasible=True)
    assert text in {row["topik"]: row["isi"] for row in out["rows"]}["Urutan asli"]


def test_conclusion_missing_limits_few_trades_and_no_actual():
    s = _summary_for((-5.0, 4.0, 20.0), prob_loss=30.0, n_trades=29, method="iid", dd_limit=None, streak_limit=None)
    s["actual"] = s["actual_rank"] = None
    rows = {row["topik"]: row["isi"] for row in mc.conclusion(s, feasible=False)["rows"]}
    assert "Urutan asli" not in rows
    assert "Batas kill switch tidak tercatat di catatan ini" in rows["Drawdown terdalam"]
    assert "Batas rugi beruntun tidak tercatat di catatan ini" in rows["Rugi beruntun"]
    assert rows["Catatan"].startswith("Hanya 29 trade: angka di atas belum bisa dipegang.")
    assert "Metode per trade memutus kaitan antartrade" in rows["Catatan"]
    enough = mc.conclusion(_summary_for((-5.0, 4.0, 20.0), prob_loss=30.0, n_trades=30), feasible=False)
    assert "Hanya" not in enough["rows"][-1]["isi"]


def test_conclusion_rare_limit_wording_and_real_summary():
    s = _summary_for((-5.0, 4.0, 20.0), prob_loss=30.0)
    s["prob_dd_limit_pct"] = 4.9
    assert "tercapai di 4,9% jalur: jarang." in mc.conclusion(s, feasible=True)["rows"][1]["isi"]
    r = np.array([0.02, -0.01, 0.03, -0.02, 0.01, -0.015, 0.005] * 8)
    res = mc.simulate(r, n_paths=300, method="block", block=3, seed=7)
    real = mc.summary(res, dd_limit_pct=10.0, loss_streak_limit=4, actual=mc.actual_path(r))
    out = mc.conclusion(real, feasible=False)
    assert out == mc.conclusion(real, feasible=False)  # tanpa acakan: ringkasan sama, kalimat sama
    assert len(out["rows"]) == 5 and mc.percent(real["prob_loss_pct"], 1) in out["rows"][0]["isi"]


# ---------------------------------------------------------------------------
# Sebaran hasil akhir (batang hijau dan merah) dan jalur contoh
# ---------------------------------------------------------------------------


def _finals(values) -> mc.MonteCarloResult:
    """Hasil buatan dengan hasil akhir yang ditentukan (persen); kurva hanya titik awal dan akhir."""
    final = np.asarray(values, dtype=float)
    equity = np.column_stack([np.ones(final.size), 1.0 + final / 100.0])
    zeros = np.zeros(final.size)
    return mc.MonteCarloResult(
        equity=equity,
        final_return_pct=final,
        max_drawdown_pct=zeros,
        longest_losing_streak=zeros.astype(np.int64),
        method="iid",
        block=1,
        seed=0,
        n_trades=1,
        horizon=1,
    )


def test_distribution_hand_numbers():
    # Rentang gambar -14,65 sampai 24,65 dibagi 4 -> lebar 9,825 -> dibulatkan ke 10. Batas: -20, -10, 0, 10, 20, 30.
    d = mc.distribution(_finals([-15, -5, -5, 0, 5, 5, 15, 25]), bins=4)
    assert d["step"] == 10.0
    assert d["edges"] == [-20.0, -10.0, 0.0, 10.0, 20.0, 30.0]
    assert d["count"] == [1, 3, 2, 1, 1]  # hasil akhir tepat 0 masuk batang merah (-10, 0]
    assert d["share_pct"] == pytest.approx([12.5, 37.5, 25.0, 12.5, 12.5])
    assert d["positive"] == [False, False, True, True, True]
    assert (d["n_paths"], d["gain_paths"], d["loss_paths"]) == (8, 4, 4)
    assert d["gain_pct"] == d["loss_pct"] == 50.0
    assert d["gain"] == {"median": 10.0, "mean": 12.5, "p25": 5.0, "p75": 17.5}
    assert d["loss"] == {"median": -5.0, "mean": -6.25, "p25": -7.5, "p75": -3.75}
    assert d["mean"] == pytest.approx(3.125) and d["median"] == pytest.approx(2.5)
    assert d["peak"] == {"low": -10.0, "high": 0.0, "share_pct": 37.5, "positive": False}
    assert d["clipped_low_pct"] == d["clipped_high_pct"] == 0.0


@pytest.mark.parametrize("seed", range(8))
@pytest.mark.parametrize("bins", [1, 7, 24, 60])
def test_distribution_zero_is_always_an_edge_and_nothing_is_dropped(seed, bins):
    rng = np.random.default_rng(seed)
    centre = rng.uniform(-30, 30)
    values = centre + rng.standard_t(3, size=500) * rng.uniform(0.01, 40)
    values = np.maximum(values, -99.0)
    d = mc.distribution(_finals(values), bins=bins)
    edges = np.asarray(d["edges"])
    assert np.allclose(np.diff(edges), d["step"])
    assert sum(d["count"]) == 500 and sum(d["share_pct"]) == pytest.approx(100.0)
    green = sum(share for share, flag in zip(d["share_pct"], d["positive"], strict=True) if flag)
    assert green == pytest.approx(d["gain_pct"])  # luas hijau = bagian jalur yang berakhir untung
    assert d["gain_pct"] + d["loss_pct"] == pytest.approx(100.0)
    assert d["gain_pct"] == pytest.approx(np.mean(values > 0) * 100)
    if d["gain_paths"] and d["loss_paths"]:
        assert 0.0 in d["edges"]
        assert d["positive"] == [bool(edge >= 0) for edge in d["edges"][:-1]]
    # Paling banyak 0,5% jalur di tiap ujung berada di luar rentang gambar (ditambah satu jalur karena pembulatan).
    limit = mc.DIST_CLIP_PCT + 100 / 500 + 1e-9
    assert d["clipped_low_pct"] <= limit and d["clipped_high_pct"] <= limit


def test_distribution_matches_summary_of_a_real_simulation():
    result = mc.simulate([0.03, -0.02, 0.01, -0.015, 0.02, -0.01], n_paths=2000, seed=5, method="block", block=2)
    d = mc.distribution(result)
    s = mc.summary(result, dd_limit_pct=None, loss_streak_limit=None)
    assert d["loss_pct"] == pytest.approx(s["prob_loss_pct"])
    assert d["mean"] == pytest.approx(s["mean_final_return_pct"])
    assert d["median"] == pytest.approx(s["percentiles"]["final_return_pct"]["50"])
    assert d == mc.distribution(result)
    assert all(type(v) in (int, float, bool, list, dict, type(None)) for v in d.values())


def test_distribution_extreme_paths_stay_in_the_end_bar_of_their_area():
    values = np.concatenate([np.linspace(1, 10, 996), [1000.0, 2000.0], [-90.0, -0.001]])
    d = mc.distribution(_finals(values))
    assert sum(d["count"]) == 1000
    assert d["edges"][-1] < 1000 and d["clipped_high_pct"] == pytest.approx(0.2)
    assert d["edges"][0] > -90 and d["clipped_low_pct"] == pytest.approx(0.1)
    assert d["positive"][0] is False and d["count"][0] == 2  # kedua jalur rugi, termasuk yang -90%
    assert d["loss_paths"] == 2 and d["gain_paths"] == 998
    assert sum(c for c, flag in zip(d["count"], d["positive"], strict=True) if flag) == 998


@pytest.mark.parametrize(
    ("values", "gain", "loss"),
    [([5.0, 7.0, 9.0], 3, 0), ([-5.0, -7.0], 0, 2), ([0.0, 0.0], 0, 2), ([4.0, 4.0, 4.0], 3, 0), ([-3.0], 0, 1)],
)
def test_distribution_one_sided_and_constant(values, gain, loss):
    d = mc.distribution(_finals(values))
    assert (d["gain_paths"], d["loss_paths"]) == (gain, loss)
    assert sum(d["count"]) == len(values) and len(d["edges"]) >= 2
    assert all(d["positive"]) if gain else not any(d["positive"])
    assert (d["gain"] is None) == (gain == 0) and (d["loss"] is None) == (loss == 0)
    rows = {row["topik"]: row for row in mc.distribution_rows(d)}
    assert "Perbandingan" not in rows
    empty = rows["Area merah" if gain else "Area hijau"]["isi"]
    assert empty.startswith("Tidak ada jalur yang berakhir")


def test_distribution_rejects_bad_bins():
    for bad in (0, -1, 2.5, True):
        with pytest.raises(ValueError, match="bins"):
            mc.distribution(_finals([1.0, -1.0]), bins=bad)


def test_edge_text_uses_just_enough_decimals():
    assert mc.edge_text(5.0, 5.0) == "+5%"
    assert mc.edge_text(-10.0, 5.0) == "-10%"
    assert mc.edge_text(0.0, 5.0) == mc.edge_text(-0.0, 0.25) == "0%"
    assert mc.edge_text(2.5, 2.5) == "+2,5%"
    assert mc.edge_text(-0.75, 0.25) == "-0,75%"
    assert mc.edge_text(1500.0, 500.0) == "+1.500%"


def test_distribution_rows_read_numbers_from_distribution():
    d = mc.distribution(_finals([-15, -5, -5, 0, 5, 5, 15, 25]), bins=4)
    rows = mc.distribution_rows(d)
    assert [row["topik"] for row in rows] == [
        "Area hijau",
        "Area merah",
        "Perbandingan",
        "Puncak sebaran",
        "Bentuk sebaran",
    ]
    assert [row["area"] for row in rows] == ["hijau", "merah", "", "merah", ""]
    by = {row["topik"]: row["isi"] for row in rows}
    assert by["Area hijau"].startswith("50,0% jalur (4 dari 8) berakhir untung. Nilai tengahnya +10,00%")
    assert "rata-ratanya +12,50%" in by["Area hijau"] and "di antara +5,00% dan +17,50%" in by["Area hijau"]
    assert by["Area merah"].startswith("50,0% jalur (4 dari 8) berakhir rugi atau impas. Nilai tengahnya -5,00%")
    # Sumbangan: 50% x 12,5 = +6,25 dan 50% x -6,25 = -3,125 (ditulis -3,12 atau -3,13); jumlahnya = rata-rata 3,125.
    assert "Untuk tiap 1 jalur merah ada 1,0 jalur hijau." in by["Perbandingan"]
    assert "+6,25 poin persen" in by["Perbandingan"] and "semua jalur +3,12%" in by["Perbandingan"]
    assert "-10% sampai 0%, memuat 37,5% jalur" in by["Puncak sebaran"] and "area merah" in by["Puncak sebaran"]
    assert "Rata-rata +3,12%, nilai tengah +2,50%." in by["Bentuk sebaran"]


def test_distribution_rows_contributions_add_up_to_the_mean():
    result = mc.simulate([0.05, -0.03, 0.02, -0.04, 0.01], n_paths=3000, seed=2)
    d = mc.distribution(result)
    total = d["gain_pct"] / 100 * d["gain"]["mean"] + d["loss_pct"] / 100 * d["loss"]["mean"]
    assert total == pytest.approx(d["mean"])


@pytest.mark.parametrize(
    ("values", "phrase"),
    [
        ([-2, -1, 0, 1, 2, 3, 60], "ekor atas lebih panjang"),
        ([-60, -3, -2, -1, 0, 1, 2], "ekor bawah lebih panjang"),
        ([-3, -2, -1, 0, 1, 2, 3.2], "kira-kira setangkup"),
        ([4, 4, 4], "kira-kira setangkup"),
    ],
)
def test_distribution_rows_shape_rule(values, phrase):
    by = {row["topik"]: row["isi"] for row in mc.distribution_rows(mc.distribution(_finals(values)))}
    assert phrase in by["Bentuk sebaran"]


def test_distribution_rows_ratio_wording_and_clip_note():
    more_red = mc.distribution(_finals([-1.0] * 6 + [1.0] * 2))
    by = {row["topik"]: row["isi"] for row in mc.distribution_rows(more_red)}
    assert "Untuk tiap 1 jalur hijau ada 3,0 jalur merah." in by["Perbandingan"]
    assert "Di luar gambar" not in by
    clipped = mc.distribution(_finals(np.concatenate([np.linspace(-5, 5, 998), [900.0, -80.0]])))
    by = {row["topik"]: row["isi"] for row in mc.distribution_rows(clipped)}
    assert by["Di luar gambar"].startswith("0,10% jalur berakhir di atas rentang gambar dan 0,10% di bawahnya.")


def test_sample_paths_are_spread_over_the_whole_distribution():
    result = mc.simulate([0.03, -0.02, 0.01, -0.015, 0.02, -0.01] * 10, n_paths=1000, seed=3)
    sample = mc.sample_paths(result, n=101, max_points=20)
    assert sample["trade"] == mc.fan(result, max_points=20)["trade"]
    assert len(sample["paths"]) == len(sample["positive"]) == 101
    assert all(len(path) == len(sample["trade"]) for path in sample["paths"])
    ends = [path[-1] for path in sample["paths"]]
    assert ends == sorted(ends)
    assert ends[0] == pytest.approx(result.final_return_pct.min(), abs=0.005)
    assert ends[-1] == pytest.approx(result.final_return_pct.max(), abs=0.005)
    assert all(path[0] == 0.0 for path in sample["paths"])
    assert sample["positive"] == [end > 0 for end in ends]
    # Perbandingan jalur contoh yang untung mengikuti semua jalur (selisih paling banyak satu jalur contoh).
    share = np.mean(result.final_return_pct > 0)
    assert abs(sum(sample["positive"]) / 101 - share) <= 1 / 101 + 1e-9
    # Jalur contoh adalah jalur simulasi yang sebenarnya, bukan garis persentil.
    order = np.argsort(result.final_return_pct, kind="stable")
    picks = np.asarray(sample["trade"], dtype=int)
    assert sample["paths"][50] == pytest.approx((result.equity[order[500], picks] - 1) * 100, abs=0.005)


def test_sample_paths_limits_and_bad_settings():
    result = mc.simulate([0.01, -0.01], n_paths=5, seed=0)
    assert len(mc.sample_paths(result, n=50)["paths"]) == 5
    assert len(mc.sample_paths(result, n=1)["paths"]) == 1
    for kwargs in ({"n": 0}, {"n": True}, {"n": 2.0}, {"max_points": 1}, {"max_points": False}):
        with pytest.raises(ValueError):
            mc.sample_paths(result, **kwargs)
