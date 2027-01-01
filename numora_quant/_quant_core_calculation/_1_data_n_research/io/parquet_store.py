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

import logging
import re
import warnings
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import pandas as pd

from ..normalize.schema import (
    add_deterministic_features,
    validate_ohlcv,
)

logger = logging.getLogger(__name__)

_DATE_STEM = re.compile(r"^\d{4}-\d{2}(-\d{2})?$")


def _utc_naive(value) -> pd.Timestamp:
    ts = pd.Timestamp(value)
    return ts.tz_convert("UTC").tz_localize(None) if ts.tzinfo else ts


def daily_files(folder: Path | str) -> list[Path]:
    """File harian ``YYYY-MM-DD.parquet`` di folder itu, urut tanggal.

    Folder 1 menit juga bisa berisi file tahunan (``2026.parquet``) hasil ``write_yearly`` saat chart
    mengunduh hari yang masih berjalan. File itu bukan satu session, jadi pemakai yang menghitung
    per hari (GMM, prediksi volatilitas) memakai fungsi ini, bukan ``glob`` langsung.
    """
    found = []
    for fp in Path(folder).glob("*.parquet"):
        if len(fp.stem) != 10 or not _DATE_STEM.match(fp.stem):
            continue
        try:
            datetime.fromisoformat(fp.stem)
        except ValueError:
            continue
        found.append(fp)
    return sorted(found)


def files_in_window(folder: Path, start, end) -> list[Path]:
    """File parquet yang mungkin berisi data di [start, end], dipilih dari namanya.

    File bertanggal (YYYY-MM-DD / YYYY-MM) dianggap berisi data sampai tanggal file
    berikutnya, jadi aman untuk file harian maupun bulanan. File tahunan (YYYY)
    dipilih per tahun. Nama lain selalu disertakan. Ada kelonggaran 1 hari.
    """
    margin = pd.Timedelta(days=1)
    lo, hi = _utc_naive(start) - margin, _utc_naive(end) + margin
    dated, selected = [], []
    for fp in Path(folder).glob("*.parquet"):
        stem = fp.stem
        if _DATE_STEM.match(stem):
            try:
                dated.append((datetime.fromisoformat(stem if len(stem) == 10 else stem + "-01"), fp))
                continue
            except ValueError:
                pass
        if len(stem) == 4 and stem.isdigit() and not (lo.year <= int(stem) <= hi.year):
            continue
        selected.append(fp)
    dated.sort()
    for i, (day, fp) in enumerate(dated):
        next_day = dated[i + 1][0] if i + 1 < len(dated) else None
        if day <= hi and (next_day is None or next_day > lo):
            selected.append(fp)
    return sorted(selected)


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
        symbol      : str,
        timeframe   : str,
        start       : pd.Timestamp,
        end         : pd.Timestamp,
        *,
        derivative  : str = "spot",
        
    ) -> pd.DataFrame:
        
        """Baca semua file parquet yang relevan dalam window [start, end].

        Karena file dipecah harian/tahunan, kita scan folder lalu filter.
        Bila tidak ada file, return DataFrame kosong (caller akan fallback ke API).
        """
        
        folder = self.folder(symbol, derivative, timeframe)
        if not folder.exists():
            return pd.DataFrame()

        frames: list[pd.DataFrame] = []
        failed: list[tuple[str, str]] = []
        for fp in files_in_window(folder, start, end):   # hanya file di rentang yang diminta
            try:
                frames.append(pd.read_parquet(fp))
            except Exception as e:  
                failed.append((fp.name, f"{type(e).__name__}: {e}"))
                logger.warning(
                    "read_range: gagal baca %s (%s: %s) \u2014 file di-skip",
                    fp.name, type(e).__name__, e,
                )
                continue

        if failed:
            warnings.warn(
                f"ParquetStore.read_range({symbol}/{derivative}/{timeframe}): "
                f"{len(failed)} file gagal dibaca dan di-skip: "
                + ", ".join(f"{n} ({err})" for n, err in failed[:5])
                + ("..." if len(failed) > 5 else ""),
                RuntimeWarning,
                stacklevel=2,
            )

        if not frames:
            return pd.DataFrame()

        # ------------ RECONCILE SCHEMA sebelum concat --------------------
        # File lama vs baru bisa beda kolom (tz-aware vs naive, kolom extra),
        # yang bikin pd.concat lempar warning dan bahkan drop dtype-nya.
        all_cols: list[str] = []
        seen: set[str] = set()
        for f in frames:
            for c in f.columns:
                if c not in seen:
                    seen.add(c)
                    all_cols.append(c)
        for i, f in enumerate(frames):
            missing = [c for c in all_cols if c not in f.columns]
            if missing:
                for c in missing:
                    f[c] = pd.NA
                frames[i] = f[all_cols]
            else:
                frames[i] = f[all_cols]

        # Normalisasi kolom datetime SEBELUM concat supaya tz seragam.
        for i, f in enumerate(frames):
            if "datetime" in f.columns:
                if not pd.api.types.is_datetime64_any_dtype(f["datetime"]):
                    f["datetime"] = pd.to_datetime(
                        f["datetime"], utc=True, errors="coerce"
                    )
                elif f["datetime"].dt.tz is None:
                    f["datetime"] = f["datetime"].dt.tz_localize("UTC")
                else:
                    f["datetime"] = f["datetime"].dt.tz_convert("UTC")
                frames[i] = f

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


    # ------------------------------------------------------------- diagnostic
    def list_gaps(
        self,
        symbol: str,
        timeframe: str,
        start: str | pd.Timestamp,
        end: str | pd.Timestamp,
        *,
        derivative: str = "spot",
    ) -> dict:
        """Cek gap file harian antara ``start`` dan ``end``.

        Return dict:
            {
              "folder": <Path>,
              "expected_days": int,
              "found_days": int,
              "missing_dates": list[str],
              "unreadable": list[(fname, error_str)],
            }

        Berguna buat cek cepat apakah ada bulan yang tidak lengkap tanpa
        harus buka satu-satu.
        """
        folder = self.folder(symbol, derivative, timeframe)
        start_ts = pd.Timestamp(start).normalize()
        end_ts = pd.Timestamp(end).normalize()
        expected_dates = pd.date_range(start_ts, end_ts, freq="D").strftime("%Y-%m-%d").tolist()
        expected_set = set(expected_dates)

        found: set[str] = set()
        unreadable: list[tuple[str, str]] = []
        if folder.exists():
            for fp in folder.glob("*.parquet"):
                # Nama file harian: YYYY-MM-DD.parquet, cuma yang ada di window.
                stem = fp.stem
                if (
                    len(stem) == 10
                    and stem[4] == "-" and stem[7] == "-"
                    and stem in expected_set
                ):
                    try:
                        pd.read_parquet(fp, columns=[])  # cepat, cuma cek buka
                        found.add(stem)
                    except Exception as e:  # noqa: BLE001
                        unreadable.append((fp.name, f"{type(e).__name__}: {e}"))

        missing = [d for d in expected_dates if d not in found]
        return {
            "folder": folder,
            "expected_days": len(expected_dates),
            "found_days": len(found),
            "missing_dates": missing,
            "unreadable": unreadable,
        }


__all__ = ["ParquetStore"]
