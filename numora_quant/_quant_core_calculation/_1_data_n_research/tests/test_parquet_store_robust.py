"""Tests untuk parquet_store.py — silent-skip fix, schema reconcile, list_gaps.

Fokus reproduksi bug user: bulan 5 hanya 7 hari terbaca padahal bulan 6/7/8
lengkap. Skenario yang di-test:

1. **Silent skip fix**: file corrupt sekarang lempar warning, tidak hilang diam.
2. **Schema mismatch**: file lama (tz-naive datetime) + file baru (tz-aware UTC)
   di-concat tanpa data-loss.
3. **list_gaps**: mendeteksi hari yang hilang.
"""

from __future__ import annotations

import warnings
from pathlib import Path

import pandas as pd
import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io.parquet_store import (
    ParquetStore,
)


def _make_ohlcv(dates: list[str], tz_aware: bool = True) -> pd.DataFrame:
    dt = pd.to_datetime(dates)
    if tz_aware:
        dt = dt.tz_localize("UTC")
    return pd.DataFrame(
        {
            "datetime": dt,
            "open": [100.0] * len(dates),
            "high": [101.0] * len(dates),
            "low": [99.0] * len(dates),
            "close": [100.5] * len(dates),
            "volume": [10.0] * len(dates),
        }
    )


def test_silent_skip_now_warns(tmp_path: Path) -> None:
    """File corrupt sekarang harus lempar RuntimeWarning, tidak diam."""
    store = ParquetStore(data_dir=tmp_path)
    folder = store.folder("BTCUSDT", "futures", "1m")
    folder.mkdir(parents=True)

    # 1 file valid + 1 file corrupt
    df_ok = _make_ohlcv(["2025-05-01 00:00", "2025-05-01 00:01"])
    df_ok.to_parquet(folder / "2025-05-01.parquet", index=False)
    (folder / "2025-05-02.parquet").write_bytes(b"NOT_A_PARQUET_FILE")

    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        df = store.read_range(
            "BTCUSDT", "1m",
            pd.Timestamp("2025-05-01"), pd.Timestamp("2025-05-03"),
            derivative="futures",
        )
    # Warning harus muncul
    assert any(
        issubclass(item.category, RuntimeWarning) and "gagal dibaca" in str(item.message)
        for item in w
    ), f"Tidak ada RuntimeWarning: {[str(i.message) for i in w]}"
    # File valid tetap kebaca
    assert len(df) == 2


def test_schema_mismatch_no_data_loss(tmp_path: Path) -> None:
    """File tz-naive + tz-aware di-concat tanpa hilang barisnya."""
    store = ParquetStore(data_dir=tmp_path)
    folder = store.folder("BTCUSDT", "futures", "1m")
    folder.mkdir(parents=True)

    # File "lama" — tz-naive
    df_old = _make_ohlcv(
        ["2025-05-01 00:00", "2025-05-01 00:01", "2025-05-01 00:02"],
        tz_aware=False,
    )
    df_old.to_parquet(folder / "2025-05-01.parquet", index=False)

    # File "baru" — tz-aware UTC + kolom extra
    df_new = _make_ohlcv(
        ["2025-05-02 00:00", "2025-05-02 00:01"],
        tz_aware=True,
    )
    df_new["symbol"] = "BTCUSDT"
    df_new.to_parquet(folder / "2025-05-02.parquet", index=False)

    df = store.read_range(
        "BTCUSDT", "1m",
        pd.Timestamp("2025-05-01"), pd.Timestamp("2025-05-03"),
        derivative="futures",
    )
    # Semua 5 baris (3+2) harus ada, tz seragam UTC
    assert len(df) == 5
    assert df["datetime"].dt.tz is not None
    assert str(df["datetime"].dt.tz) == "UTC"


def test_list_gaps_detects_missing_days(tmp_path: Path) -> None:
    """list_gaps deteksi bulan yang hanya sebagian tersedia."""
    store = ParquetStore(data_dir=tmp_path)
    folder = store.folder("BTCUSDT", "futures", "1m")
    folder.mkdir(parents=True)

    # Bulan 5: hanya 7 hari (mirip masalah user)
    for d in range(1, 8):
        df = _make_ohlcv([f"2025-05-{d:02d} 00:00"])
        df.to_parquet(folder / f"2025-05-{d:02d}.parquet", index=False)
    # Bulan 6: penuh
    for d in range(1, 31):
        df = _make_ohlcv([f"2025-06-{d:02d} 00:00"])
        df.to_parquet(folder / f"2025-06-{d:02d}.parquet", index=False)

    gaps_may = store.list_gaps(
        "BTCUSDT", "1m", "2025-05-01", "2025-05-31", derivative="futures"
    )
    assert gaps_may["expected_days"] == 31
    assert gaps_may["found_days"] == 7
    assert len(gaps_may["missing_dates"]) == 24
    assert "2025-05-08" in gaps_may["missing_dates"]
    assert "2025-05-31" in gaps_may["missing_dates"]

    gaps_jun = store.list_gaps(
        "BTCUSDT", "1m", "2025-06-01", "2025-06-30", derivative="futures"
    )
    assert gaps_jun["expected_days"] == 30
    assert gaps_jun["found_days"] == 30
    assert gaps_jun["missing_dates"] == []


def test_read_range_preserves_all_valid_files(tmp_path: Path) -> None:
    """Regression: pastikan read_range TIDAK meng-drop file dengan schema OK."""
    store = ParquetStore(data_dir=tmp_path)
    folder = store.folder("BTCUSDT", "futures", "1m")
    folder.mkdir(parents=True)

    # Buat 31 file harian bulan 5, semua schema sama
    for d in range(1, 32):
        df = _make_ohlcv([f"2025-05-{d:02d} 00:00", f"2025-05-{d:02d} 00:01"])
        df.to_parquet(folder / f"2025-05-{d:02d}.parquet", index=False)

    df = store.read_range(
        "BTCUSDT", "1m",
        pd.Timestamp("2025-05-01"), pd.Timestamp("2025-06-01"),
        derivative="futures",
    )
    # 31 hari × 2 baris = 62
    assert len(df) == 62, f"Expected 62 rows, got {len(df)}"
