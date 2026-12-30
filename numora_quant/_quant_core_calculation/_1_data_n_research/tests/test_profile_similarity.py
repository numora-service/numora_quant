"""Tes untuk pembangun, pembaca Parquet, dan logika tampilan murni `profile_similarity.py`."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from numora_quant._quant_core_calculation._1_data_n_research.analytics.ml import (
    profile_similarity as ps,
)
from numora_quant._quant_core_calculation._2_strategy.methods.wasserstein_profile import (
    SessionProfile,
    nearest_sessions,
    novelty,
)
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.holdout import HoldoutError


def _make_sessions(n_days: int, *, bins: int = 10, seed: int = 42) -> list[SessionProfile]:
    rng = np.random.default_rng(seed)
    start = pd.Timestamp("2024-01-01", tz="UTC")  # Senin
    out: list[SessionProfile] = []
    for i in range(n_days):
        d = (start + pd.Timedelta(days=i)).strftime("%Y-%m-%d")
        prof = rng.dirichlet(np.ones(bins))
        out.append(SessionProfile(date=d, profile=prof, low=100.0 + i, high=110.0 + i, total_volume=1000.0 + i))
    return out


def _write_fake_store(data_dir: Path, dates: list[str], *, bars_per_day: int = 12) -> None:
    kline_dir = data_dir / "BTCUSDT" / "futures" / "1m"
    kline_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(123)
    for d in dates:
        # Simpan memakai kolom datetime berzona Asia/Makassar (sama dengan format store asli).
        start_utc = pd.Timestamp(f"{d}T00:00:00Z")
        times = pd.date_range(start_utc, periods=bars_per_day, freq="1min").tz_convert("Asia/Makassar")
        base = 50_000.0 + rng.uniform(-500.0, 500.0)
        lows = base + np.linspace(0.0, 100.0, bars_per_day)
        highs = lows + 25.0
        vols = rng.uniform(5.0, 50.0, size=bars_per_day)
        df = pd.DataFrame(
            {
                "datetime": times,
                "open": lows + 5.0,
                "high": highs,
                "low": lows,
                "close": highs - 5.0,
                "volume": vols,
            }
        )
        df.to_parquet(kline_dir / f"{d}.parquet", index=False)


def test_compute_similarity_tables_strictly_causal_no_lookahead():
    # Mengubah atau menambahkan sesi masa depan TIDAK BOLEH mengubah baris sesi lebih awal sedikit pun.
    base_sessions = _make_sessions(35, bins=10, seed=7)
    s_short, p_short = ps.compute_similarity_tables(base_sessions[:25], window=5, same_day_window=2, k=3)
    s_long, p_long = ps.compute_similarity_tables(base_sessions, window=5, same_day_window=2, k=3)

    pd.testing.assert_frame_equal(s_short, s_long.iloc[:25].reset_index(drop=True), check_exact=False, atol=1e-12)
    pd.testing.assert_frame_equal(p_short, p_long.iloc[:25].reset_index(drop=True), check_exact=False, atol=1e-12)


def test_compute_similarity_tables_matches_wasserstein_profile_functions():
    sessions = _make_sessions(18, bins=8, seed=19)
    sdf, _ = ps.compute_similarity_tables(sessions, window=4, same_day_window=2, k=3)

    # Baris 0: tidak punya riwayat.
    assert ps.parse_nearest(str(sdf.loc[0, "nearest_json"])) == []
    assert math.isnan(float(sdf.loc[0, "novelty_dist"]))

    # Cek paritas eksak terhadap `nearest_sessions` dan `novelty` pada beberapa indeks.
    for idx in (4, 8, 12, 17):
        ref_near = nearest_sessions(sessions[:idx], sessions[idx], k=3)
        got_near = ps.parse_nearest(str(sdf.loc[idx, "nearest_json"]))
        assert [m.date for m in ref_near] == [item["date"] for item in got_near]
        assert [m.distance for m in ref_near] == pytest.approx([item["distance"] for item in got_near], abs=1e-6)

        ref_nov = novelty(sessions[:idx], sessions[idx], window=4)
        assert float(sdf.loc[idx, "novelty_dist"]) == pytest.approx(ref_nov.distance, abs=1e-12)
        if math.isnan(ref_nov.percentile):
            assert math.isnan(float(sdf.loc[idx, "novelty_pct"]))
        else:
            assert float(sdf.loc[idx, "novelty_pct"]) == pytest.approx(ref_nov.percentile, abs=1e-12)


def test_same_day_normalization_prevents_weekend_false_alarm():
    # Hari kerja (Sen-Jum) selalu terkonsentrasi di bawah; akhir pekan (Sab-Min) selalu di atas.
    # Tanpa normalisasi nama hari, Sabtu-Minggu tampak sangat "tidak biasa" (novelty_dist jauh lebih besar
    # daripada hari kerja). Dengan normalisasi nama hari, same_day_novelty_dist pada Sabtu-Minggu kecil (0)!
    p_weekday = np.array([0.8, 0.2, 0.0, 0.0, 0.0])
    p_weekend = np.array([0.0, 0.0, 0.0, 0.2, 0.8])
    start = pd.Timestamp("2024-01-01", tz="UTC")  # Senin
    sessions = []
    for i in range(70):  # 10 minggu penuh
        ts = start + pd.Timedelta(days=i)
        prof = p_weekend if ts.day_of_week >= 5 else p_weekday
        sessions.append(SessionProfile(ts.strftime("%Y-%m-%d"), prof, 100.0, 200.0, 1000.0))

    sdf, _ = ps.compute_similarity_tables(sessions, window=10, same_day_window=3, k=3)
    summary = ps.weekday_novelty_summary(sdf)
    sat = summary[summary["day_name"] == "Sabtu"].iloc[0]
    wed = summary[summary["day_name"] == "Rabu"].iloc[0]

    # Tanpa normalisasi nama hari, rata-rata novelty_dist Sabtu jauh lebih besar dari Rabu.
    assert sat["mean_novelty_dist"] > wed["mean_novelty_dist"] * 2.0
    # Dengan perbandingan sesama nama hari, same_day_novelty_dist Sabtu nol (identik dengan Sabtu sebelumnya).
    assert sat["mean_same_day_novelty_dist"] == pytest.approx(0.0, abs=1e-12)


def test_build_from_store_enforces_holdout_guard(tmp_path: Path):
    _write_fake_store(tmp_path, ["2026-04-29", "2026-04-30", "2026-05-01"], bars_per_day=10)

    # Rentang yang menyentuh holdout (1 Mei 2026) WAJIB ditolak dengan HoldoutError.
    with pytest.raises(HoldoutError):
        ps.build_from_store(
            tmp_path,
            start_date="2026-04-29",
            end_date="2026-05-01",
            bins=5,
            window=1,
            same_day_window=1,
            k=2,
            min_bars=5,
        )

    # Rentang sampai 30 Apr 2026 sah dan menghasilkan Parquet lengkap.
    store, paths = ps.build_from_store(
        tmp_path,
        start_date="2026-04-29",
        end_date="2026-04-30",
        bins=5,
        window=1,
        same_day_window=1,
        k=2,
        min_bars=5,
    )
    assert list(store.sessions["date"]) == ["2026-04-29", "2026-04-30"]
    assert all(p.exists() for p in paths.values())


def test_save_load_roundtrip_and_missing_store(tmp_path: Path):
    assert ps.load_similarity_store(tmp_path) is None

    sessions = _make_sessions(12, bins=6, seed=31)
    sdf, pdf = ps.compute_similarity_tables(sessions, window=3, same_day_window=1, k=3)
    meta = {"symbol": "BTCUSDT", "bins": 6, "window": 3, "k": 3, "n_sessions": 12}
    out = ps.output_dir(tmp_path, "BTCUSDT")
    ps.save_similarity_store(out, sdf, pdf, meta)

    loaded = ps.load_similarity_store(tmp_path, "BTCUSDT")
    assert loaded is not None
    assert loaded.meta["n_sessions"] == 12
    pd.testing.assert_frame_equal(loaded.sessions, sdf)
    pd.testing.assert_frame_equal(loaded.profiles, pdf)


def test_select_session_view_pure_logic():
    sessions = _make_sessions(15, bins=5, seed=55)
    sdf, pdf = ps.compute_similarity_tables(sessions, window=3, same_day_window=1, k=4)
    store = ps.SimilarityStore(
        sessions=sdf,
        profiles=pdf,
        meta={"start_date": sdf["date"].iloc[0], "end_date": sdf["date"].iloc[-1], "n_sessions": 15, "bins": 5},
    )

    # Tanggal kosong -> jatuh ke sesi terbaru.
    latest = ps.select_session_view(store, "", top_k=2, history_bars=10)
    assert latest["date"] == sdf["date"].iloc[-1]
    assert "08.00 WITA" in latest["wita_label"]
    assert len(latest["nearest"]) == 2
    assert len(latest["bin_centers_pct"]) == 5
    assert len(latest["target_profile"]) == 5
    assert 0.08 <= latest["novelty_opacity"] <= 0.80
    assert 0.08 <= latest["same_day_opacity"] <= 0.80
    assert all(item["date"] < latest["date"] for item in latest["nearest"])

    # Tanggal tertentu yang ada di arsip.
    picked = ps.select_session_view(store, str(sdf["date"].iloc[6]), top_k=3, history_bars=10)
    assert picked["date"] == str(sdf["date"].iloc[6])
    assert len(picked["nearest"]) == 3
    assert all(item["date"] < picked["date"] for item in picked["nearest"])
