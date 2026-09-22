"""
io/parquet_store.py — Thin facade di atas parquete_manager.py existing.

Tujuan:
    Memberi API ringkas untuk Pilar 1 berinteraksi dengan parquet store TANPA
    menarik dependency Reflex / UI / Path konvensi UI lama. Kalau parquete_manager
    eksisting nanti direfactor, hanya file ini yang perlu diubah.

Path konvensi (sesuai parquete_manager existing):
    {data_dir}/{SYMBOL}/{derivative}/{timeframe}/{YYYY-MM-DD or YYYY-MM or YYYY}.parquet

Storage layer ini hanya menyentuh **TIER 1 (CORE)**. Tier 2 (parametric) dan
Tier 3 (footprint) di-cache lewat `cache.py`, bukan disimpan di parquet utama.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from ..normalize.schema import (
    add_deterministic_features,
    validate_ohlcv,
)


# =============================================================================
#  PARQUET STORE
# =============================================================================
@dataclass
class ParquetStore:
    """Lokasi penyimpanan parquet OHLCV per (symbol, derivative, timeframe).

    Args:
        data_dir: Folder root untuk semua data. Default `./_offline_data`.
    """

    data_dir: Path

    def __post_init__(self) -> None:
        self.data_dir = Path(self.data_dir)

    # ------------------------------------------------------------- read paths
    def folder(self, symbol: str, derivative: str, timeframe: str) -> Path:
        return (
            self.data_dir
            / symbol.upper()
            / derivative.lower()
            / timeframe.lower()
        )

    # -------------------------------------------------------------------- read parquete
    def read_range(
        self,
        symbol: str,
        timeframe: str,
        start: pd.Timestamp,
        end: pd.Timestamp,
        *,
        derivative: str = "spot",
    ) -> pd.DataFrame:
        """Baca semua file parquet yang relevan dalam window [start, end].

        Karena file dipecah harian/tahunan, kita scan folder lalu filter.
        Bila tidak ada file, return DataFrame kosong (caller akan fallback ke API).
        """
        folder = self.folder(symbol, derivative, timeframe)
        if not folder.exists():
            return pd.DataFrame()

        frames: list[pd.DataFrame] = []
        for fp in sorted(folder.glob("*.parquet")):
            try:
                frames.append(pd.read_parquet(fp))
            except Exception:
                continue

        if not frames:
            return pd.DataFrame()

        df = pd.concat(frames, ignore_index=True)

        # Pastikan datetime tz-aware UTC sebelum filter.
        if "datetime" in df.columns:
            if not pd.api.types.is_datetime64_any_dtype(df["datetime"]):
                df["datetime"] = pd.to_datetime(df["datetime"], utc=True)
            elif df["datetime"].dt.tz is None:
                df["datetime"] = df["datetime"].dt.tz_localize("UTC")
            else:
                df["datetime"] = df["datetime"].dt.tz_convert("UTC")

        start = pd.Timestamp(start)
        if start.tzinfo is None:
            start = start.tz_localize("UTC")
        else:
            start = start.tz_convert("UTC")
        end = pd.Timestamp(end)
        if end.tzinfo is None:
            end = end.tz_localize("UTC")
        else:
            end = end.tz_convert("UTC")
        df = df[(df["datetime"] >= start) & (df["datetime"] <= end)]
        df = df.drop_duplicates(subset=["datetime"]).sort_values("datetime").reset_index(drop=True)

        # Tambahkan kolom symbol/timeframe kalau hilang (file lama belum punya).
        if "symbol" not in df.columns:
            df["symbol"] = symbol.upper()
        if "timeframe" not in df.columns:
            df["timeframe"] = timeframe
            
        print(f"✅ PARQUETE STORE data yang tersedia: {df.shape} | Jumlah Baris: {len(df)}", flush=True)

        return df

    # ------------------------------------------------------------------- write
    def write_yearly(
        self,
        df: pd.DataFrame,
        symbol: str,
        timeframe: str,
        *,
        derivative: str = "spot",
    ) -> int:
        """Simpan df ke parquet, dipecah per tahun. Return jumlah file ditulis."""
        if df.empty:
            return 0

        folder = self.folder(symbol, derivative, timeframe)
        folder.mkdir(parents=True, exist_ok=True)

        df = df.copy()
        if df["datetime"].dt.tz is None:
            df["datetime"] = df["datetime"].dt.tz_localize("UTC")
        else:
            df["datetime"] = df["datetime"].dt.tz_convert("UTC")

        df["_year"] = df["datetime"].dt.strftime("%Y")
        n = 0
        for year, group in df.groupby("_year"):
            path = folder / f"{year}.parquet"
            payload = group.drop(columns=["_year"])
            if path.exists():
                existing = pd.read_parquet(path)
                payload = (
                    pd.concat([existing, payload])
                    .drop_duplicates(subset=["datetime"])
                    .sort_values("datetime")
                )
            payload.to_parquet(path, index=False)
            n += 1
        return n

    # ------------------------------------------------------------------- merge
    def upsert(
        self,
        df: pd.DataFrame,
        symbol: str,
        timeframe: str,
        *,
        derivative: str = "spot",
    ) -> pd.DataFrame:
        """Validasi df, tambah deterministic features, lalu simpan ke parquet.

        Return df yang siap dipakai pipeline (sudah ada delta/cumulative_delta).
        """
        df = validate_ohlcv(df, strict=True)
        df = add_deterministic_features(df)
        self.write_yearly(df, symbol, timeframe, derivative=derivative)
        return df


__all__ = ["ParquetStore"]
