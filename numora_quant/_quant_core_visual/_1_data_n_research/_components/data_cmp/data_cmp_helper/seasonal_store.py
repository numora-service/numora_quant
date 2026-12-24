"""Hasil seasonal disimpan di ``_offline_data/<SYMBOL>/analysis/seasonal``.

Dibangun ulang hanya bila file 1d/1m sumber berubah atau hari (UTC) berganti.
Isi: daily / yearly / monthly / weekday .parquet, plus meta.parquet (penanda sumber).
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pandas as pd

from numora_quant._quant_core_calculation._1_data_n_research.analytics import seasonality as sn
from numora_quant._quant_core_visual._1_data_n_research._components.data_cmp.data_cmp_helper import chart_loader as cl

VERSION = 1          # naikkan bila rumus berubah, supaya hasil lama dibangun ulang
MIN_DAYS = 30        # tahun dengan data lebih sedikit tidak bermakna


def seasonal_dir(data_dir, symbol: str = "BTCUSDT") -> Path:
    return Path(data_dir) / symbol.upper() / "analysis" / "seasonal"


def source_key(data_dir, symbol: str = "BTCUSDT") -> str:
    """Sidik jari sumber: versi rumus, hari ini, serta nama/ukuran/waktu ubah tiap file."""
    parts = [str(VERSION), f"{cl._now():%Y-%m-%d}"]
    for tf in ("1d", "1m"):
        folder = Path(data_dir) / symbol.upper() / "futures" / tf
        for fp in sorted(folder.glob("*.parquet")):
            s = fp.stat()
            parts.append(f"{tf}/{fp.name}:{s.st_size}:{s.st_mtime_ns}")
    return hashlib.sha1("|".join(parts).encode()).hexdigest()


def _weekday_table(days: pd.DataFrame) -> pd.DataFrame:
    rows = []
    groups = [(str(y), g) for y, g in days.groupby("year")] + [("Semua", days)]
    for year, g in groups:
        base = float((g["ret"] > 0).mean())
        for w, name in enumerate(sn.WEEKDAYS):
            rows.append({"year": year, "weekday": w, "name": name,
                         **sn.summarize(g[g["weekday"] == w]["ret"], base)})
    return pd.DataFrame(rows)


def _save(df: pd.DataFrame, path: Path) -> None:
    tmp = path.with_name(f"{path.stem}.tmp.parquet")   # tulis lalu ganti, agar tidak pernah setengah jadi
    df.to_parquet(tmp, index=False)
    os.replace(tmp, path)


def load_seasonal(data_dir, symbol: str = "BTCUSDT") -> pd.DataFrame:
    """Return harian siap pakai; dibaca dari hasil tersimpan bila sumbernya tidak berubah."""
    folder = seasonal_dir(data_dir, symbol)
    key = source_key(data_dir, symbol)
    try:
        if pd.read_parquet(folder / "meta.parquet")["key"].iloc[0] == key:
            return pd.read_parquet(folder / "daily.parquet")
    except Exception:  # belum ada atau rusak: bangun ulang
        pass

    history = cl.load_daily_history(data_dir, symbol)
    if history.empty:
        return pd.DataFrame()
    days = sn.daily_returns(history)
    days = days[days.groupby("year")["ret"].transform("size") >= MIN_DAYS].reset_index(drop=True)
    if days.empty:
        return days

    try:
        folder.mkdir(parents=True, exist_ok=True)
        _save(days, folder / "daily.parquet")
        _save(sn.period_returns(days, "year"), folder / "yearly.parquet")
        _save(sn.period_returns(days, "month"), folder / "monthly.parquet")
        _save(_weekday_table(days), folder / "weekday.parquet")
        _save(pd.DataFrame({"key": [key]}), folder / "meta.parquet")     # terakhir: tanda selesai
    except OSError as e:
        print(f"[seasonal_store] gagal menyimpan: {e}")
    return days
