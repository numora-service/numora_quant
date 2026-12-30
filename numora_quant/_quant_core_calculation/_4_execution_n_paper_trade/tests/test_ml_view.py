"""Tes fungsi murni `ml_view` dan pembangunan pohon komponen halaman Execution."""

from __future__ import annotations

import json
import math
import os
from datetime import UTC, datetime

import numpy as np
import pandas as pd
import pytest

from numora_quant._quant_core_calculation._4_execution_n_paper_trade import ml_view as mv
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import session_view as sv


def _utc_ms(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> int:
    return int(datetime(year, month, day, hour, minute, tzinfo=UTC).timestamp() * 1000)


def _write_m5_parquet(
    path,
    rows: list[dict],
    *,
    mtime_sec: float | None = None,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_parquet(path, index=False)
    if mtime_sec is not None:
        os.utime(path, (mtime_sec, mtime_sec))


def _write_tab_parquet(path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_parquet(path, index=False)


@pytest.fixture(autouse=True)
def _clean_cache():
    mv.clear_cache()
    sv.clear_cache()
    yield
    mv.clear_cache()
    sv.clear_cache()


def test_hand_calculation_m5_forecast_and_progress(tmp_path):
    """Hitungan tangan: range 4%, buka 100.000, high 101.500, low 99.020 -> terjadi 2,48% = 62% dari tebakan."""
    vol_dir = tmp_path / "BTCUSDT" / "analysis" / "vol"
    file_path = vol_dir / mv.FORECASTS_FILE
    created_sec = _utc_ms(2026, 12, 30, 0, 5) / 1000.0
    now_ms = _utc_ms(2026, 12, 30, 2, 5)

    _write_m5_parquet(
        file_path,
        [
            {
                "target_date": pd.Timestamp("2026-12-29"),
                "Gabungan HAR-X + LightGBM": math.log(0.03),
                "HAR-X": math.log(0.031),
                "outer": math.log(0.05),
                "outer_conformal": math.log(0.055),
                "outer_calibrated": True,
                "p_high_next": 0.25,
            },
            {
                "target_date": pd.Timestamp("2026-12-30"),
                "Gabungan HAR-X + LightGBM": math.log(0.04),
                "HAR-X": math.log(0.038),
                "outer": math.log(0.06),
                "outer_conformal": math.log(0.065),
                "outer_calibrated": True,
                "p_high_next": 0.72,
            },
        ],
        mtime_sec=created_sec,
    )

    snap = mv.load_session_ml_forecast(
        "BTCUSDT",
        session_date="2026-12-30",
        session_open=100_000.0,
        session_high=101_500.0,
        session_low=99_020.0,
        data_dir=tmp_path,
        now_ms=now_ms,
    )

    assert snap["status"] == mv.STATUS_OK
    assert snap["source_file"] == mv.FORECASTS_FILE
    assert snap["range_pct"] == pytest.approx(4.0, rel=1e-9)
    assert snap["range_price"] == pytest.approx(4_000.0, rel=1e-9)
    assert snap["bound_pct"] == pytest.approx(6.0, rel=1e-9)
    assert snap["conformal_bound_pct"] == pytest.approx(6.5, rel=1e-9)
    assert snap["upper_bound_price"] == pytest.approx(106_000.0, rel=1e-9)
    assert snap["lower_bound_price"] == pytest.approx(94_000.0, rel=1e-9)
    assert snap["realized_range_price"] == pytest.approx(2_480.0, rel=1e-9)
    assert snap["realized_range_pct"] == pytest.approx(2.48, rel=1e-9)
    assert snap["used_of_forecast_pct"] == pytest.approx(62.0, rel=1e-9)
    assert snap["regime"] == "Ramai"
    assert snap["regime_prob_high_pct"] == pytest.approx(72.0, rel=1e-9)
    assert snap["age_seconds"] == pytest.approx(7_200.0, rel=1e-6)

    # Garis memakai batas awal (outer 6%), bukan conformal (6,5%), dan berlabel bukan target.
    assert len(snap["lines"]) == 2
    assert snap["lines"][0]["price"] == pytest.approx(106_000.0, rel=1e-9)
    assert snap["lines"][1]["price"] == pytest.approx(94_000.0, rel=1e-9)
    assert all("bukan target" in line["title"].lower() for line in snap["lines"])

    # Tidak ada metrik evaluasi atau deret historis yang keluar.
    for forbidden in ("actual", "r2", "mse", "rows", "history"):
        assert forbidden not in snap

    fields = mv.display_ml_fields(snap)
    assert fields["status"] == mv.STATUS_OK
    assert "Sudah 62% dari tebakan" in fields["progress_text"]
    assert "umur 2 jam" in fields["created"]
    assert "Ramai" in fields["regime_text"]
    assert "tidak dipakai" in fields["conformal_text"]


def test_m5_without_hmm_columns_shows_dash(tmp_path):
    """Berkas M5 asli tidak menyimpan kolom HMM: rezim harus None dan tampil '-'."""
    file_path = tmp_path / "forecasts.parquet"
    _write_m5_parquet(
        file_path,
        [
            {
                "target_date": pd.Timestamp("2026-12-30"),
                "Gabungan HAR-X + LightGBM": math.log(0.035),
                "outer": math.log(0.05),
            }
        ],
    )
    snap = mv.load_session_ml_forecast("BTCUSDT", session_date="2026-12-30", session_open=90_000.0, path=file_path)
    assert snap["status"] == mv.STATUS_OK
    assert snap["regime"] is None
    assert mv.display_ml_fields(snap)["regime_text"] == "-"


def test_fallback_to_result_parquet_and_m5_precedence(tmp_path):
    """Jika `forecasts.parquet` belum ada, jatuh ke `result.parquet`; jika keduanya ada, M5 didahulukan."""
    vol_dir = tmp_path / "BTCUSDT" / "analysis" / "vol"
    tab_path = vol_dir / mv.RESULT_FILE
    # Di result.parquet, baris date=2026-12-29 adalah tebakan untuk sesi 2026-12-30.
    _write_tab_parquet(
        tab_path,
        [
            {
                "date": pd.Timestamp("2026-12-29"),
                "pred|Perkiraan": math.log(0.05),
                "pred|HAR-X": math.log(0.048),
                "pred|outer": math.log(0.07),
            }
        ],
    )

    snap_tab = mv.load_session_ml_forecast(
        "BTCUSDT", session_date="2026-12-30", session_open=50_000.0, data_dir=tmp_path
    )
    assert snap_tab["status"] == mv.STATUS_OK
    assert snap_tab["source_file"] == mv.RESULT_FILE
    assert snap_tab["range_pct"] == pytest.approx(5.0, rel=1e-9)
    assert snap_tab["bound_pct"] == pytest.approx(7.0, rel=1e-9)
    assert snap_tab["regime"] is None

    # Sekarang tambahkan forecasts.parquet: harus didahulukan.
    _write_m5_parquet(
        vol_dir / mv.FORECASTS_FILE,
        [
            {
                "target_date": pd.Timestamp("2026-12-30"),
                "Gabungan HAR-X + LightGBM": math.log(0.03),
                "outer": math.log(0.045),
            }
        ],
    )
    snap_m5 = mv.load_session_ml_forecast(
        "BTCUSDT", session_date="2026-12-30", session_open=50_000.0, data_dir=tmp_path
    )
    assert snap_m5["status"] == mv.STATUS_OK
    assert snap_m5["source_file"] == mv.FORECASTS_FILE
    assert snap_m5["range_pct"] == pytest.approx(3.0, rel=1e-9)


def test_missing_stale_corrupt_and_holdout(tmp_path):
    """Berkas tidak ada, usang, rusak, dan tanggal holdout: semua mengembalikan isian kosong dan tanpa garis."""
    # 1. Tidak ada
    missing = mv.load_session_ml_forecast("BTCUSDT", session_date="2026-12-30", data_dir=tmp_path)
    assert missing["status"] == mv.STATUS_MISSING
    assert missing["range_pct"] is None
    assert missing["lines"] == []
    assert "belum ditemukan" in missing["message"].lower()

    # 2. Usang (berkas hanya punya 2026-12-28, sesi berjalan 2026-12-30)
    stale_path = tmp_path / "stale.parquet"
    _write_m5_parquet(
        stale_path,
        [
            {
                "target_date": pd.Timestamp("2026-12-28"),
                "Gabungan HAR-X + LightGBM": math.log(0.04),
                "outer": math.log(0.06),
            }
        ],
    )
    stale = mv.load_session_ml_forecast("BTCUSDT", session_date="2026-12-30", session_open=100_000.0, path=stale_path)
    assert stale["status"] == mv.STATUS_STALE
    assert stale["range_pct"] is None
    assert stale["lines"] == []
    assert "perkiraan usang" in stale["message"].lower()
    assert mv.display_ml_fields(stale)["status_label"] == "Perkiraan usang"

    # 3. Rusak (bukan parquet valid)
    bad_path = tmp_path / "corrupt.parquet"
    bad_path.write_bytes(b"ini bukan berkas parquet")
    corrupt = mv.load_session_ml_forecast("BTCUSDT", session_date="2026-12-30", path=bad_path)
    assert corrupt["status"] == mv.STATUS_CORRUPT
    assert corrupt["range_pct"] is None
    assert corrupt["lines"] == []

    # 4. Kolom salah / nilai NaN
    nan_path = tmp_path / "nan.parquet"
    _write_m5_parquet(
        nan_path,
        [{"target_date": pd.Timestamp("2026-12-30"), "Gabungan HAR-X + LightGBM": np.nan, "outer": math.log(0.05)}],
    )
    corrupt_nan = mv.load_session_ml_forecast("BTCUSDT", session_date="2026-12-30", path=nan_path)
    assert corrupt_nan["status"] == mv.STATUS_CORRUPT
    assert corrupt_nan["lines"] == []

    # 5. Rentang holdout (1 Mei - 25 Des 2026): tidak boleh pernah keluar angka meskipun ada di berkas.
    holdout_path = tmp_path / "holdout.parquet"
    _write_m5_parquet(
        holdout_path,
        [
            {
                "target_date": pd.Timestamp("2026-07-15"),
                "Gabungan HAR-X + LightGBM": math.log(0.04),
                "outer": math.log(0.06),
            }
        ],
    )
    blocked = mv.load_session_ml_forecast(
        "BTCUSDT", session_date="2026-07-15", session_open=100_000.0, path=holdout_path
    )
    assert blocked["status"] == mv.STATUS_HOLDOUT
    assert blocked["range_pct"] is None
    assert blocked["lines"] == []


def test_session_rollover_at_00_00_utc_08_00_wita(tmp_path):
    """Sesi berganti tepat 00.00 UTC (08.00 WITA): range reset ke sesi baru dan tebakan lama langsung usang."""
    before_rollover = _utc_ms(2026, 12, 29, 23, 59)  # 30 Des 2026 07.59 WITA -> masih sesi 2026-12-29
    at_rollover = _utc_ms(2026, 12, 30, 0, 0)  # 30 Des 2026 08.00 WITA -> sesi baru 2026-12-30

    assert mv.session_date_utc(before_rollover) == "2026-12-29"
    assert mv.session_date_utc(at_rollover) == "2026-12-30"

    candles = [
        {"open_time": _utc_ms(2026, 12, 29, 0, 0), "open": 80_000.0, "high": 85_000.0, "low": 78_000.0},
        {"open_time": before_rollover, "open": 82_000.0, "high": 83_000.0, "low": 81_000.0},
        {"open_time": at_rollover, "open": 82_500.0, "high": 83_000.0, "low": 82_000.0},
    ]

    # Tepat sebelum 00.00 UTC: masih sesi 2026-12-29.
    stats_before = mv.session_stats_from_candles(candles, as_of_ms=before_rollover)
    assert stats_before["session_date"] == "2026-12-29"
    assert stats_before["open_price"] == pytest.approx(80_000.0)
    assert stats_before["realized_range_price"] == pytest.approx(7_000.0)

    # Tepat pada 00.00 UTC: sesi 2026-12-30, candle kemarin tidak ikut.
    stats_after = mv.session_stats_from_candles(candles, as_of_ms=at_rollover)
    assert stats_after["session_date"] == "2026-12-30"
    assert stats_after["open_price"] == pytest.approx(82_500.0)
    assert stats_after["realized_range_price"] == pytest.approx(1_000.0)

    # Berkas hanya berisi tebakan 2026-12-29: cocok sebelum 00.00 UTC, usang tepat 00.00 UTC.
    f_path = tmp_path / "forecasts.parquet"
    _write_m5_parquet(
        f_path,
        [
            {
                "target_date": pd.Timestamp("2026-12-29"),
                "Gabungan HAR-X + LightGBM": math.log(0.05),
                "outer": math.log(0.08),
            }
        ],
    )
    ok_before = mv.load_session_ml_forecast(
        "BTCUSDT",
        session_date=stats_before["session_date"],
        session_open=stats_before["open_price"],
        session_high=stats_before["high_price"],
        session_low=stats_before["low_price"],
        path=f_path,
    )
    assert ok_before["status"] == mv.STATUS_OK
    assert len(ok_before["lines"]) == 2

    stale_after = mv.load_session_ml_forecast(
        "BTCUSDT",
        session_date=stats_after["session_date"],
        session_open=stats_after["open_price"],
        session_high=stats_after["high_price"],
        session_low=stats_after["low_price"],
        path=f_path,
    )
    assert stale_after["status"] == mv.STATUS_STALE
    assert stale_after["lines"] == []


def test_no_look_ahead_candles(tmp_path):
    """Nilai pada waktu t tidak berubah saat candle masa depan (> t) ditambah atau diubah ekstrem."""
    t0 = _utc_ms(2026, 12, 30, 0, 0)
    t1 = _utc_ms(2026, 12, 30, 2, 0)
    t_future = _utc_ms(2026, 12, 30, 5, 0)

    past = [
        {"open_time": t0, "open": 100_000.0, "high": 101_000.0, "low": 99_500.0},
        {"open_time": t1, "open": 100_500.0, "high": 101_200.0, "low": 99_800.0},
    ]
    with_future = past + [
        {"open_time": t_future, "open": 100_000.0, "high": 150_000.0, "low": 50_000.0},
    ]

    s1 = mv.session_stats_from_candles(past, as_of_ms=t1)
    s2 = mv.session_stats_from_candles(with_future, as_of_ms=t1)
    assert s1["has_session_open"] is True
    assert s1["open_price"] == pytest.approx(100_000.0)
    assert s1 == s2


def test_load_ml_for_view(tmp_path):
    """Integrasi `load_ml_for_view` membaca simbol dan candle sesi berjalan dari dict view."""
    vol_dir = tmp_path / "BTCUSDT" / "analysis" / "vol"
    _write_m5_parquet(
        vol_dir / mv.FORECASTS_FILE,
        [
            {
                "target_date": pd.Timestamp("2026-12-30"),
                "Gabungan HAR-X + LightGBM": math.log(0.04),
                "outer": math.log(0.06),
            }
        ],
    )
    view = {
        "identity": {"symbol": "BTCUSDT"},
        "candles": [
            {"open_time": _utc_ms(2026, 12, 30, 0, 0), "open": 100_000.0, "high": 101_000.0, "low": 99_020.0},
        ],
        "forming": {"open_time": _utc_ms(2026, 12, 30, 1, 0), "open": 100_500.0, "high": 101_500.0, "low": 99_500.0},
    }
    snap = mv.load_ml_for_view(view, data_dir=tmp_path, now_ms=_utc_ms(2026, 12, 30, 1, 30))
    assert snap["status"] == mv.STATUS_OK
    assert snap["used_of_forecast_pct"] == pytest.approx(62.0, rel=1e-9)


def _write_session_folder(folder, base_rows: list[dict], *, tf_minutes: int = 5) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    state = {
        "engine": {
            "identity": {
                "strategy": "donchian_breakout",
                "symbol": "BTCUSDT",
                "timeframe_minutes": tf_minutes,
                "base_minutes": 1,
                "params": {},
                "initial_equity": 10_000.0,
                "fee_rate": 0.0005,
                "slippage_rate": 0.0,
            },
            "broker": {"cash": 10_000.0, "position": None},
            "counters": {"live_bars": len(base_rows), "warmup_bars": 0, "entry_signals": 0},
            "last_equity": 10_000.0,
            "risk": {},
        }
    }
    (folder / "state.json").write_text(json.dumps(state), encoding="utf-8")
    (folder / "base.jsonl").write_text(
        "\n".join(json.dumps(row) for row in base_rows) + ("\n" if base_rows else ""),
        encoding="utf-8",
    )
    (folder / "bars.jsonl").write_text("", encoding="utf-8")
    (folder / "trades.jsonl").write_text("", encoding="utf-8")
    (folder / "journal.jsonl").write_text("", encoding="utf-8")


def test_regression_load_view_max_bars_truncation_keeps_true_session_open(tmp_path):
    """Regresi: setelah >500 candle 1m (lewat ~16.20 WITA), buka 00.00 UTC dan range penuh tetap akurat."""
    day_start = _utc_ms(2026, 12, 30, 0, 0)
    base_rows = []
    for i in range(600):
        ts = day_start + i * 60_000
        if i == 0:
            # Awal sesi 00.00 UTC: open 100.000, lonjakan ke 106.000 -> range sesi sesungguhnya 6,00%.
            o, h, lo, c = 100_000.0, 106_000.0, 100_000.0, 102_000.0
        else:
            # 500 candle terakhir sempit di sekitar 102.000 (range jendela chart hanya ~0,98%).
            o, h, lo, c = 102_000.0, 102_500.0, 101_500.0, 102_000.0
        base_rows.append(
            {
                "open_time": ts,
                "open": o,
                "high": h,
                "low": lo,
                "close": c,
                "volume": 10.0,
                "taker_buy_volume": 5.0,
                "equity": 10_000.0,
            }
        )

    session_folder = tmp_path / "runtime" / "live" / "s1"
    _write_session_folder(session_folder, base_rows)
    vol_dir = tmp_path / "data" / "BTCUSDT" / "analysis" / "vol"
    _write_m5_parquet(
        vol_dir / mv.FORECASTS_FILE,
        [
            {
                "target_date": pd.Timestamp("2026-12-30"),
                "Gabungan HAR-X + LightGBM": math.log(0.04),
                "outer": math.log(0.06),
            }
        ],
    )

    view = sv.load_view(session_folder, chart_minutes=1, max_bars=500)
    # Bukti candle chart benar-benar dipotong ke 500 (candle 00.00 UTC sudah terbuang dari view["candles"]).
    assert len(view["candles"]) == 500
    assert view["candles"][0]["open_time"] > day_start
    assert view["session_ohlc"]["has_session_open"] is True
    assert view["session_ohlc"]["open_price"] == pytest.approx(100_000.0)
    assert view["session_ohlc"]["high_price"] == pytest.approx(106_000.0)
    assert view["session_ohlc"]["low_price"] == pytest.approx(100_000.0)

    snap = mv.load_ml_for_view(view, data_dir=tmp_path / "data", now_ms=day_start + 600 * 60_000)
    assert snap["status"] == mv.STATUS_OK
    assert snap["session_open"] == pytest.approx(100_000.0)
    assert snap["realized_range_pct"] == pytest.approx(6.0, rel=1e-9)
    assert snap["used_of_forecast_pct"] == pytest.approx(150.0, rel=1e-9)
    assert snap["upper_bound_price"] == pytest.approx(106_000.0, rel=1e-9)
    assert snap["lower_bound_price"] == pytest.approx(94_000.0, rel=1e-9)
    assert len(snap["lines"]) == 2


def test_regression_missing_session_open_returns_no_open_and_no_lines(tmp_path):
    """Regresi: sesi dimulai tengah hari (tidak ada candle 00.00 UTC) -> tidak menebak, angka '-', tanpa garis."""
    start_midday = _utc_ms(2026, 12, 30, 6, 0)
    base_rows = [
        {
            "open_time": start_midday + i * 60_000,
            "open": 102_000.0,
            "high": 102_500.0,
            "low": 101_500.0,
            "close": 102_100.0,
            "volume": 10.0,
            "taker_buy_volume": 5.0,
            "equity": 10_000.0,
        }
        for i in range(20)
    ]

    session_folder = tmp_path / "runtime" / "live" / "midday"
    _write_session_folder(session_folder, base_rows)
    vol_dir = tmp_path / "data" / "BTCUSDT" / "analysis" / "vol"
    _write_m5_parquet(
        vol_dir / mv.FORECASTS_FILE,
        [
            {
                "target_date": pd.Timestamp("2026-12-30"),
                "Gabungan HAR-X + LightGBM": math.log(0.04),
                "outer": math.log(0.06),
            }
        ],
    )

    view = sv.load_view(session_folder, chart_minutes=1, max_bars=500)
    assert view["session_ohlc"]["has_session_open"] is False
    assert view["session_ohlc"]["open_price"] is None

    snap = mv.load_ml_for_view(view, data_dir=tmp_path / "data", now_ms=start_midday + 30 * 60_000)
    assert snap["status"] == mv.STATUS_NO_OPEN
    assert snap["range_pct"] is None
    assert snap["lines"] == []
    assert "Awal session tidak ada di data, garis batas tidak digambar" in snap["message"]

    fields = mv.display_ml_fields(snap)
    assert fields["status"] == mv.STATUS_NO_OPEN
    assert fields["range_text"] == "-"
    assert fields["bound_text"] == "-"
    assert fields["progress_text"] == "-"
    assert fields["regime_text"] == "-"
