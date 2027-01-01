"""Riwayat unduhan: tanggal mana yang datanya sudah ada di disk dan mana yang belum.

Empat data disimpan satu berkas Parquet per hari UTC, jadi dihitung dari nama berkas saja (tidak ada berkas yang
dibuka, cepat walau berkasnya ribuan):

- `klines`       candle 1 menit      `<data_dir>/<SIMBOL>/<pasar>/1m/YYYY-MM-DD.parquet`
- `aggTrades`    transaksi           `<data_dir>/<SIMBOL>/<pasar>/aggtrades/YYYY-MM-DD.parquet`
- `openInterest` open interest       `<data_dir>/<SIMBOL>/futures/metrics/YYYY-MM-DD.parquet`
- `optionGex`    gamma opsi          `<data_dir>/<SIMBOL>/option/eoh/YYYY-MM-DD.parquet` (arsip berhenti 23 Okt 2023)

Funding lain sendiri: seluruh riwayatnya ada di satu berkas kecil (`futures/funding/funding.parquet`, dan
`forward.parquet` untuk masa sesudah holdout), jadi harinya dibaca dari kolom `funding_time`. Berkas
`holdout.parquet` tidak pernah dibuka di sini.

Data yang ada belum tentu lengkap isinya: kelengkapan isi diperiksa saat mengunduh (laporan kualitas candle,
hitungan potret open interest, dugaan lubang funding).

Modul ini murni: tanpa Reflex dan tanpa FastAPI.
"""

from __future__ import annotations

import calendar
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from ..._3_backtest_n_optimizing.holdout import PROJECT_HOLDOUT
from .kline_store import kline_folder
from .metrics_store import metrics_folder
from .option_store import ARCHIVE_END_MS, option_folder
from .trade_store import trade_folder

DAY_MS = 86_400_000
MONTHS = ("Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des")
MAX_RANGES = 60  # rentang yang dikirim ke tampilan per daftar; sisanya hanya dihitung


@dataclass(frozen=True)
class Dataset:
    """Satu jenis data yang bisa diunduh.

    Attributes:
        key: Nama yang dipakai tombol unduh (`data_type`).
        label: Nama untuk ditampilkan.
        markets: Pasar yang punya data ini.
        locked: True bila unduhannya menolak rentang holdout (aturan `io/metrics_store`).
        last_day: Hari terakhir yang mungkin ada (nomor hari sejak 1970), untuk arsip yang sudah berhenti terbit.
            None berarti masih terbit tiap hari, jadi jendelanya sampai kemarin UTC.
    """

    key: str
    label: str
    markets: tuple[str, ...]
    locked: bool = False
    last_day: int | None = None


FUNDING_FILES = ("funding.parquet", "forward.parquet")  # `holdout.parquet` sengaja tidak ada di sini

DATASETS: dict[str, Dataset] = {
    "klines": Dataset("klines", "Candle 1 menit", ("futures", "spot")),
    "aggTrades": Dataset("aggTrades", "Transaksi (aggTrades)", ("futures", "spot")),
    "openInterest": Dataset("openInterest", "Open interest (5 menit)", ("futures",), locked=True),
    "optionGex": Dataset(
        "optionGex", "Gamma opsi (arsip 2023)", ("futures",), locked=True, last_day=ARCHIVE_END_MS // DAY_MS - 1
    ),
    "funding": Dataset("funding", "Funding", ("futures",), locked=True),
}


def dataset_folder(data_dir: Path | str, symbol: str, derivative: str, key: str) -> Path:
    """Folder berkas satu jenis data (harian, kecuali funding yang satu berkas)."""
    if key == "klines":
        return kline_folder(data_dir, symbol, derivative, "1m")
    if key == "aggTrades":
        return trade_folder(data_dir, symbol, derivative)
    if key == "openInterest":
        return metrics_folder(data_dir, symbol)
    if key == "optionGex":
        return option_folder(data_dir, symbol, "eoh")
    if key == "funding":
        return kline_folder(data_dir, symbol, "futures", "funding")
    raise ValueError(f"Jenis data harus salah satu dari {tuple(DATASETS)}.")


def _date(day: int) -> str:
    return pd.Timestamp(day * DAY_MS, unit="ms").strftime("%Y-%m-%d")


def present_days(folder: Path | str) -> tuple[list[int], int]:
    """Hari yang berkasnya ada (nomor hari sejak 1970, urut naik) dan jumlah ukurannya dalam byte."""
    days: set[int] = set()
    size = 0
    root = Path(folder)
    if not root.is_dir():
        return [], 0
    for path in root.glob("*.parquet"):
        stem = path.stem
        if len(stem) != 10:
            continue
        try:
            stamp = pd.Timestamp(stem)
        except ValueError:
            continue
        days.add(int(stamp.value // 1_000_000 // DAY_MS))
        size += path.stat().st_size
    return sorted(days), size


def funding_days(folder: Path | str) -> tuple[list[int], int]:
    """Hari UTC yang punya kejadian funding (dari `FUNDING_FILES`) dan jumlah ukuran berkasnya dalam byte.

    Berkas yang tidak bisa dibaca atau tanpa kolom `funding_time` dilewati, supaya kartu riwayat tetap tampil.
    """
    days: set[int] = set()
    size = 0
    for name in FUNDING_FILES:
        path = Path(folder) / name
        if not path.is_file():
            continue
        try:
            stamps = pd.read_parquet(path, columns=["funding_time"])["funding_time"]
        except Exception:
            continue
        days.update(int(day) for day in (stamps.astype("int64") // DAY_MS).unique())
        size += path.stat().st_size
    return sorted(days), size


def _ranges(days: list[int]) -> list[tuple[int, int]]:
    """Gabungkan hari berurutan menjadi rentang `(awal, akhir)`, keduanya termasuk."""
    out: list[tuple[int, int]] = []
    for day in days:
        if out and day == out[-1][1] + 1:
            out[-1] = (out[-1][0], day)
        else:
            out.append((day, day))
    return out


def _split_locked(first: int, last: int, locked: bool) -> list[tuple[int, int, bool]]:
    """Pecah satu rentang kosong di batas holdout, supaya bagian yang boleh diunduh punya tombol sendiri."""
    if not locked:
        return [(first, last, False)]
    lock_first = PROJECT_HOLDOUT.start_ms // DAY_MS
    lock_last = (PROJECT_HOLDOUT.end_ms - 1) // DAY_MS
    if last < lock_first or first > lock_last:
        return [(first, last, False)]
    parts: list[tuple[int, int, bool]] = []
    if first < lock_first:
        parts.append((first, lock_first - 1, False))
    parts.append((max(first, lock_first), min(last, lock_last), True))
    if last > lock_last:
        parts.append((lock_last + 1, last, False))
    return parts


def _row(first: int, last: int, locked: bool = False) -> dict[str, Any]:
    return {"start": _date(first), "end": _date(last), "days": last - first + 1, "locked": locked}


def _month_grid(days: list[int], last_day: int) -> list[dict[str, Any]]:
    """Satu baris per tahun, 12 sel per baris: berapa hari di bulan itu yang berkasnya ada."""
    if not days:
        return []
    stamps = pd.to_datetime(pd.Series(days, dtype="int64") * DAY_MS, unit="ms")
    counts = stamps.groupby([stamps.dt.year, stamps.dt.month]).size().to_dict()
    end = pd.Timestamp(last_day * DAY_MS, unit="ms")
    start = pd.Timestamp(days[0] * DAY_MS, unit="ms")
    rows: list[dict[str, Any]] = []
    for year in range(start.year, end.year + 1):
        cells: list[dict[str, Any]] = []
        for month in range(1, 13):
            total = calendar.monthrange(year, month)[1]
            if (year, month) == (end.year, end.month):
                total = end.day
            elif (year, month) > (end.year, end.month) or (year, month) < (start.year, start.month):
                total = 0  # di luar jendela: sel dikosongkan
            have = int(counts.get((year, month), 0))
            cells.append(
                {
                    "label": f"{MONTHS[month - 1]} {year}",
                    "have": have,
                    "total": total,
                    "share": round(have / total, 3) if total else 0.0,
                }
            )
        rows.append({"year": str(year), "cells": cells})
    return rows


def coverage(
    data_dir: Path | str,
    symbol: str,
    derivative: str,
    key: str,
    *,
    now_ms: int | None = None,
) -> dict[str, Any]:
    """Ringkasan ketersediaan satu jenis data, dari berkas pertama sampai kemarin (UTC).

    Jendela berakhir kemarin karena arsip harian Binance Vision baru terbit sehari sesudahnya. Arsip yang sudah
    berhenti terbit (`Dataset.last_day`, yaitu gamma opsi) jendelanya berakhir di hari terakhir arsip itu.

    Returns:
        `available` (False bila pasar ini tidak punya data tersebut), `first`, `last`, `until` (tanggal), `days`
        (hari yang ada), `gaps` (hari kosong di jendela), `share` (persen hari yang ada), `size_mb`, `have` dan
        `missing` (daftar rentang `start`, `end`, `days`, `locked`; paling banyak `MAX_RANGES` yang terbaru),
        `have_total` dan `missing_total` (jumlah rentang sebenarnya), serta `months` (kisi tahun kali bulan).
    """
    dataset = DATASETS.get(key)
    if dataset is None:
        raise ValueError(f"Jenis data harus salah satu dari {tuple(DATASETS)}.")
    out: dict[str, Any] = {
        "key": key,
        "label": dataset.label,
        "available": derivative.lower() in dataset.markets,
        "first": "",
        "last": "",
        "until": "",
        "days": 0,
        "gaps": 0,
        "share": 0.0,
        "size_mb": 0.0,
        "have": [],
        "missing": [],
        "have_total": 0,
        "missing_total": 0,
        "months": [],
    }
    if not out["available"]:
        return out
    folder = dataset_folder(data_dir, symbol, derivative, key)
    days, size = funding_days(folder) if key == "funding" else present_days(folder)
    stamp = int(time.time() * 1000) if now_ms is None else now_ms
    until = stamp // DAY_MS - 1  # kemarin UTC
    if dataset.last_day is not None:
        until = min(until, dataset.last_day)
        days = [day for day in days if day <= until]
    out["until"] = _date(until)
    if not days:
        return out
    last_day = max(until, days[-1])
    have = _ranges(days)
    missing: list[tuple[int, int, bool]] = []
    for (_, left), (right, _) in zip(have, have[1:], strict=False):
        missing.extend(_split_locked(left + 1, right - 1, dataset.locked))
    if days[-1] < until:
        missing.extend(_split_locked(days[-1] + 1, until, dataset.locked))
    window = last_day - days[0] + 1
    out.update(
        first=_date(days[0]),
        last=_date(days[-1]),
        days=len(days),
        gaps=window - len(days),
        share=round(100.0 * len(days) / window, 1),
        size_mb=round(size / 1_048_576, 1),
        have=[_row(first, last) for first, last in reversed(have[-MAX_RANGES:])],
        missing=[_row(first, last, locked) for first, last, locked in reversed(missing[-MAX_RANGES:])],
        have_total=len(have),
        missing_total=len(missing),
        months=_month_grid(days, last_day),
    )
    return out


def coverage_all(
    data_dir: Path | str,
    symbol: str,
    derivative: str,
    *,
    now_ms: int | None = None,
) -> list[dict[str, Any]]:
    """`coverage` untuk semua jenis data, urut seperti `DATASETS`."""
    return [coverage(data_dir, symbol, derivative, key, now_ms=now_ms) for key in DATASETS]


__all__ = [
    "DATASETS",
    "FUNDING_FILES",
    "MAX_RANGES",
    "Dataset",
    "coverage",
    "coverage_all",
    "dataset_folder",
    "funding_days",
    "present_days",
]
