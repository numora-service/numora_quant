"""
io/binance_vision.py - Pembaca data bulk klines dari data.binance.vision.

Binance menerbitkan arsip klines harian dan bulanan (file zip berisi CSV) beserta
file `.CHECKSUM` (SHA-256). Arsip harian terbit sehari setelah harinya selesai (UTC).

Kegunaan: mengisi riwayat panjang tanpa memakai jatah rate limit REST, dan setiap
file diverifikasi dengan checksum sehingga unduhan yang rusak tidak ikut tersimpan.

Baris yang dikembalikan berbentuk sama dengan jawaban klines REST (12 elemen per
candle), jadi bisa langsung masuk `kline_store.rows_to_frame()`.

Pengunduh di halaman Data (`parquete_manager.py`) tidak diubah.
"""

from __future__ import annotations

import csv
import hashlib
import io
import zipfile
from typing import Any

import pandas as pd

from .base import DataSourceError
from .binance_endpoints import BinanceMarket, get_market
from .kline_store import RAW_COLUMNS

try:
    import requests
except ImportError:  # pragma: no cover
    requests = None  # type: ignore[assignment]

VISION_BASE = "https://data.binance.vision/data"


class ChecksumError(DataSourceError):
    """Isi arsip tidak cocok dengan checksum resminya."""


def vision_kline_url(
    market: str | BinanceMarket,
    symbol: str,
    interval: str,
    period: str | pd.Timestamp,
    *,
    monthly: bool = False,
) -> str:
    """Alamat arsip klines untuk satu hari (YYYY-MM-DD) atau satu bulan (YYYY-MM)."""
    mk = get_market(market)
    if mk.vision_prefix is None:
        raise DataSourceError(f"Pasar '{mk.key}' tidak punya data bulk di data.binance.vision.")
    stamp = pd.Timestamp(period).strftime("%Y-%m" if monthly else "%Y-%m-%d")
    kind = "monthly" if monthly else "daily"
    sym = symbol.upper()
    return f"{VISION_BASE}/{mk.vision_prefix}/{kind}/klines/{sym}/{interval}/{sym}-{interval}-{stamp}.zip"


def parse_kline_zip(content: bytes) -> list[list[Any]]:
    """Baca CSV di dalam arsip zip menjadi baris klines mentah. Baris judul dilewati."""
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        names = [n for n in archive.namelist() if n.lower().endswith(".csv")]
        if not names:
            raise DataSourceError("Arsip Binance Vision tidak berisi file CSV.")
        text = archive.read(names[0]).decode("utf-8")
    rows: list[list[Any]] = []
    for record in csv.reader(io.StringIO(text)):
        if not record or not record[0].strip().lstrip("-").isdigit():
            continue  # baris kosong atau baris judul
        if len(record) < len(RAW_COLUMNS):
            raise DataSourceError(f"Baris CSV klines hanya punya {len(record)} kolom, seharusnya {len(RAW_COLUMNS)}.")
        rows.append(record[: len(RAW_COLUMNS)])
    return rows


def _get(session: Any, url: str, timeout: float) -> Any:
    http = session
    if http is None:
        if requests is None:  # pragma: no cover
            raise DataSourceError("Library `requests` belum terpasang. `pip install requests`.")
        http = requests
    try:
        return http.get(url, timeout=timeout)
    except Exception as exc:
        raise DataSourceError(f"Gagal mengunduh {url}: {type(exc).__name__}: {exc}") from exc


def fetch_vision_klines(
    symbol: str,
    interval: str,
    period: str | pd.Timestamp,
    *,
    market: str | BinanceMarket = "futures",
    monthly: bool = False,
    session: Any = None,
    timeout: float = 30.0,
    verify_checksum: bool = True,
) -> list[list[Any]] | None:
    """Unduh satu arsip klines dan kembalikan baris mentahnya.

    Returns:
        Daftar baris klines, atau None bila arsip belum terbit (HTTP 404).

    Raises:
        ChecksumError: isi arsip tidak cocok dengan file `.CHECKSUM`.
        DataSourceError: gangguan lain.
    """
    url = vision_kline_url(market, symbol, interval, period, monthly=monthly)
    resp = _get(session, url, timeout)
    if resp.status_code == 404:
        return None
    if resp.status_code != 200:
        raise DataSourceError(f"Binance Vision HTTP {resp.status_code} untuk {url}")
    content: bytes = resp.content

    if verify_checksum:
        check = _get(session, url + ".CHECKSUM", timeout)
        if check.status_code != 200:
            raise ChecksumError(f"File checksum tidak tersedia (HTTP {check.status_code}) untuk {url}")
        expected = str(check.text).split()[0].strip().lower() if str(check.text).split() else ""
        actual = hashlib.sha256(content).hexdigest()
        if expected != actual:
            raise ChecksumError(f"Checksum tidak cocok untuk {url}: seharusnya {expected}, hasil unduhan {actual}")

    return parse_kline_zip(content)


__all__ = ["VISION_BASE", "ChecksumError", "fetch_vision_klines", "parse_kline_zip", "vision_kline_url"]
