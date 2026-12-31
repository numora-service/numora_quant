"""Arsip open interest futures USD-M (Binance Vision "metrics") ke Parquet per hari UTC. Tanpa API key.

Sumber, diperiksa 31 Desember 2026:
https://data.binance.vision/?prefix=data/futures/um/daily/metrics/BTCUSDT/
Satu ZIP per hari UTC berisi potret tiap 5 menit; berkas pertama BTCUSDT bertanggal 2020-09-01. Tiap ZIP punya
berkas `.CHECKSUM` (SHA-256) yang dicocokkan sebelum isinya dibaca. REST `GET /futures/data/openInterestHist`
hanya menyimpan sekitar satu bulan terakhir, jadi riwayat panjang hanya ada di arsip ini:
https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data

Yang ditemukan di berkas asli dan ditangani di `parse_metrics`: baris ganda (2020), urutan baris acak (2024 ke
atas), dan potret yang hilang. Baris ganda dibuang, baris diurutkan, potret yang hilang TIDAK diisi tebakan.

Asumsi yang tidak ada di dokumentasi Binance (lihat docs/DATA_OPEN_INTEREST.md): arti kolom rasio hanya disimpulkan
dari namanya, dan `create_time` dianggap waktu potret itu sudah diketahui.
"""

from __future__ import annotations

import hashlib
import io
import time
import zipfile
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ..._3_backtest_n_optimizing.holdout import PROJECT_HOLDOUT, HoldoutPermit, check_range, utc_ms
from .base import DataSourceError
from .binance_vision import VISION_BASE, ChecksumError, _get
from .kline_store import _write_atomic, kline_folder

DAY_MS = 86_400_000
STEP_MS = 300_000  # jarak potret di arsip: 5 menit
ROWS_PER_DAY = DAY_MS // STEP_MS
ARCHIVE_START_MS = utc_ms(2020, 9, 1)  # berkas pertama BTCUSDT; simbol lain bisa mulai lebih lambat (404 dicatat)
TIME = "time"
OPEN_INTEREST = "sum_open_interest"  # jumlah kontrak terbuka dalam koin (BTC untuk BTCUSDT)
OPEN_INTEREST_VALUE = "sum_open_interest_value"  # nilai yang sama dalam USDT
RATIOS = (
    "count_toptrader_long_short_ratio",
    "sum_toptrader_long_short_ratio",
    "count_long_short_ratio",
    "sum_taker_long_short_vol_ratio",
)
VALUES = (OPEN_INTEREST, OPEN_INTEREST_VALUE, *RATIOS)
COLUMNS = (TIME, *VALUES)
_CSV = ("create_time", "symbol", *VALUES)


def metrics_folder(data_dir: Path | str, symbol: str) -> Path:
    """Folder Parquet metrics satu simbol: `<data_dir>/<SIMBOL>/futures/metrics`."""
    return kline_folder(data_dir, symbol, "futures", "metrics")


def _empty() -> pd.DataFrame:
    frame = pd.DataFrame({name: pd.Series(dtype=float) for name in COLUMNS})
    return frame.astype({TIME: "int64"})


def _days(symbol: str, start_ms: int, end_ms: int, permit: HoldoutPermit | None) -> list[int]:
    """Hari UTC di `[start_ms, end_ms)` setelah rentang lolos pemeriksaan holdout.

    Raises:
        ValueError: Simbol tidak sah, rentang terbalik, atau batas bukan 00.00 UTC.
        HoldoutError: Rentang menyentuh holdout tanpa izin tercatat.
    """
    if not symbol.isascii() or not symbol.isalnum():
        raise ValueError("Simbol metrics tidak sah.")
    if not 0 <= start_ms < end_ms or start_ms % DAY_MS or end_ms % DAY_MS:
        raise ValueError("Rentang metrics harus dari 00.00 UTC sampai 00.00 UTC, awal sebelum akhir.")
    check_range(start_ms, end_ms, PROJECT_HOLDOUT, permit)
    return list(range(start_ms, end_ms, DAY_MS))


def _stem(day_ms: int) -> str:
    return pd.Timestamp(day_ms, unit="ms", tz="UTC").strftime("%Y-%m-%d")


def parse_metrics(content: bytes, symbol: str, day_ms: int) -> pd.DataFrame:
    """Ubah CSV satu hari menjadi tabel `COLUMNS`: waktu ms UTC naik tanpa ganda.

    Baris ganda dibuang (yang terakhir dipakai) dan baris diurutkan. Open interest yang kosong, nol, atau negatif
    di arsip (mis. 22 Mei 2021 04.25 sampai 05.10 UTC, saat bursa mencatat nol) disimpan sebagai kosong (NaN),
    bukan nol: nol akan terbaca sebagai "semua posisi ditutup". Rasio yang kosong tetap kosong.

    Raises:
        DataSourceError: Kolom tidak sesuai, simbol lain, atau waktu tidak terbaca atau di luar hari itu.
    """
    raw = pd.read_csv(io.BytesIO(content))
    if list(raw.columns) != list(_CSV):
        raise DataSourceError(f"Kolom arsip metrics {_stem(day_ms)} berubah: {list(raw.columns)}")
    if not raw["symbol"].astype(str).eq(symbol.upper()).all():
        raise DataSourceError(f"Arsip metrics {_stem(day_ms)} memuat simbol selain {symbol.upper()}.")
    stamps = pd.to_datetime(raw["create_time"], utc=True, errors="coerce")
    if stamps.isna().any():
        raise DataSourceError(f"Waktu di arsip metrics {_stem(day_ms)} tidak terbaca.")
    frame = pd.DataFrame({TIME: stamps.astype("datetime64[ms, UTC]").astype("int64")})
    for name in VALUES:
        values = pd.to_numeric(raw[name], errors="coerce").astype(float)
        frame[name] = values.where(np.isfinite(values))
    for name in (OPEN_INTEREST, OPEN_INTEREST_VALUE):
        frame[name] = frame[name].where(frame[name] > 0)
    frame = frame.drop_duplicates(TIME, keep="last").sort_values(TIME).reset_index(drop=True)
    if not frame[TIME].between(day_ms, day_ms + DAY_MS - 1).all():
        raise DataSourceError(f"Arsip metrics {_stem(day_ms)} memuat waktu di luar hari itu.")
    return frame


def fetch_csv(url: str, session: Any = None, sleep: Callable[[float], None] = time.sleep) -> bytes | None:
    """Unduh satu ZIP Binance Vision, cocokkan SHA-256, dan kembalikan isi CSV-nya. None bila HTTP 404.

    Dipakai juga oleh `io/option_store.py`. Nama CSV di dalam ZIP = nama ZIP dengan akhiran `.csv`.

    Raises:
        DataSourceError: Jawaban selain 200 dan 404, atau ZIP rusak.
        ChecksumError: Berkas `.CHECKSUM` hilang atau tidak cocok.
    """
    sleep(0.05)
    response = _get(session, url, 30.0)
    if response.status_code == 404:
        return None
    if response.status_code != 200:
        raise DataSourceError(f"Binance Vision HTTP {response.status_code}: {url}")
    check = _get(session, url + ".CHECKSUM", 30.0)
    digest = hashlib.sha256(response.content).hexdigest()
    if check.status_code != 200 or check.text.lower().split()[:1] != [digest]:
        raise ChecksumError(f"Checksum hilang atau tidak cocok: {url}")
    try:
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            return archive.read(url.rsplit("/", 1)[-1].removesuffix(".zip") + ".csv")
    except (zipfile.BadZipFile, KeyError) as exc:
        raise DataSourceError(f"Arsip rusak: {url}") from exc


def fetch_day(symbol: str, day_ms: int, session: Any = None, sleep: Callable[[float], None] = time.sleep) -> Any:
    """Unduh dan periksa satu hari. Mengembalikan tabel, atau None bila arsip hari itu tidak ada (HTTP 404).

    Raises:
        DataSourceError: Jawaban selain 200 dan 404, atau isi arsip rusak.
        ChecksumError: Berkas `.CHECKSUM` hilang atau tidak cocok.
    """
    name = f"{symbol.upper()}-metrics-{_stem(day_ms)}"
    content = fetch_csv(f"{VISION_BASE}/futures/um/daily/metrics/{symbol.upper()}/{name}.zip", session, sleep)
    return None if content is None else parse_metrics(content, symbol, day_ms)


def sync_metrics(
    data_dir: Path | str,
    symbol: str,
    start_ms: int,
    end_ms: int,
    *,
    permit: HoldoutPermit | None = None,
    refresh: bool = False,
    session: Any = None,
    sleep: Callable[[float], None] = time.sleep,
    workers: int = 4,
    progress: Callable[[int, int], None] | None = None,
) -> dict[str, Any]:
    """Unduh hari UTC di `[start_ms, end_ms)` ke `<folder>/YYYY-MM-DD.parquet`. Hari yang sudah ada dilewati.

    Args:
        refresh: True = unduh ulang hari yang sudah ada.
        workers: Jumlah unduhan bersamaan (1 sampai 8).
        progress: Dipanggil `(selesai, total)` tiap satu hari selesai.

    Returns:
        `written` dan `skipped` (jumlah hari), `rows` (potret yang ditulis), `missing` (tanggal tanpa arsip),
        dan `short` (tanggal yang potret berisi open interest-nya kurang dari 288, dengan jumlahnya).

    Raises:
        HoldoutError: Rentang menyentuh holdout tanpa izin tercatat. Diperiksa sebelum unduhan apa pun.
    """
    days = _days(symbol, start_ms, end_ms, permit)
    if not 1 <= workers <= 8:
        raise ValueError("Jumlah unduhan bersamaan harus 1 sampai 8.")
    folder = metrics_folder(data_dir, symbol)
    todo = [day for day in days if refresh or not (folder / f"{_stem(day)}.parquet").exists()]
    report: dict[str, Any] = {"written": 0, "skipped": len(days) - len(todo), "rows": 0, "missing": [], "short": []}
    folder.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        frames = pool.map(lambda day: fetch_day(symbol, day, session, sleep), todo)
        for done, (day, frame) in enumerate(zip(todo, frames, strict=True), start=1):
            if frame is None or frame.empty:
                report["missing"].append(_stem(day))
            else:
                _write_atomic(frame, folder / f"{_stem(day)}.parquet")
                report["written"] += 1
                report["rows"] += len(frame)
                filled = int(frame[OPEN_INTEREST].notna().sum())
                if filled < ROWS_PER_DAY:
                    report["short"].append([_stem(day), filled])
            if progress is not None:
                progress(done, len(todo))
    return report


def read_metrics(
    data_dir: Path | str, symbol: str, start_ms: int, end_ms: int, *, permit: HoldoutPermit | None = None
) -> pd.DataFrame:
    """Baca potret di `[start_ms, end_ms)` (batas 00.00 UTC). Hari yang belum diunduh dilewati tanpa galat.

    Raises:
        HoldoutError: Rentang menyentuh holdout tanpa izin tercatat. Diperiksa sebelum berkas apa pun dibuka.
    """
    folder = metrics_folder(data_dir, symbol)
    pieces = []
    for day in _days(symbol, start_ms, end_ms, permit):
        path = folder / f"{_stem(day)}.parquet"
        if path.exists():
            pieces.append(pd.read_parquet(path, columns=list(COLUMNS)))
    if not pieces:
        return _empty()
    frame = pd.concat(pieces, ignore_index=True)
    if not frame[TIME].is_monotonic_increasing or not frame[TIME].is_unique:
        raise ValueError("Waktu metrics di store tidak naik atau ganda. Unduh ulang dengan --refresh.")
    return frame


def align(
    metrics: pd.DataFrame,
    open_ms: Any,
    step_ms: int,
    *,
    columns: Sequence[str] = VALUES,
    spacing_ms: int = STEP_MS,
) -> pd.DataFrame:
    """Pasangkan potret ke candle: tiap candle mendapat potret TERAKHIR yang waktunya sebelum candle itu tutup.

    Potret hanya dipakai bila umurnya saat candle tutup tidak lebih dari satu candle (atau satu jarak potret,
    `spacing_ms`, untuk candle yang lebih pendek dari itu). Bila tidak ada, nilainya kosong (NaN): lubang arsip
    tidak ditambal. Potret yang waktunya sama dengan atau sesudah candle tutup tidak pernah dipakai (tanpa
    look-ahead).

    Args:
        metrics: Tabel dengan kolom `time` (ms UTC, naik) dan `columns`.
        columns: Kolom yang dipasangkan. Bawaan: kolom arsip open interest.
        spacing_ms: Jarak lazim antarpotret. Bawaan 5 menit (arsip open interest); arsip opsi memakai 1 jam.

    Returns:
        Tabel `columns` sepanjang `open_ms`, urutannya sama.
    """
    opens = np.asarray(open_ms, dtype="int64")
    if step_ms <= 0 or spacing_ms <= 0:
        raise ValueError("Panjang candle dan jarak potret harus positif.")
    stamps = metrics[TIME].to_numpy(dtype="int64")
    close = opens + step_ms
    index = np.searchsorted(stamps, close, side="left") - 1
    safe = np.clip(index, 0, max(len(stamps) - 1, 0))
    valid = index >= 0
    if len(stamps):
        valid &= stamps[safe] >= close - max(step_ms, spacing_ms)
    out = {}
    for name in columns:
        values = metrics[name].to_numpy(dtype=float)
        out[name] = np.where(valid, values[safe], np.nan) if len(values) else np.full(len(opens), np.nan)
    return pd.DataFrame(out)


def metrics_summary(frame: pd.DataFrame) -> dict[str, Any]:
    """Deskripsi potret yang ada: jumlah, rentang, potret yang hilang, dan open interest terendah dan tertinggi.

    Hanya deskripsi data, bukan sinyal dan bukan hasil strategi.
    """
    if frame.empty:
        return {"potret": 0}
    stamps = frame[TIME].to_numpy(dtype="int64")
    days = np.unique(stamps // DAY_MS)
    amounts = frame[OPEN_INTEREST].dropna().to_numpy(dtype=float)
    return {
        "potret": int(len(frame)),
        "potret_tanpa_open_interest": int(len(frame) - len(amounts)),
        "hari": int(len(days)),
        "pertama_utc": str(pd.Timestamp(int(stamps[0]), unit="ms")),
        "terakhir_utc": str(pd.Timestamp(int(stamps[-1]), unit="ms")),
        "potret_hilang_di_hari_yang_ada": int(len(days) * ROWS_PER_DAY - len(frame)),
        "hari_tanpa_berkas_di_tengah": int((days[-1] - days[0] + 1) - len(days)),
        "open_interest_terendah": float(amounts.min()) if len(amounts) else None,
        "open_interest_tertinggi": float(amounts.max()) if len(amounts) else None,
    }
