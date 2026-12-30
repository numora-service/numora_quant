"""Simpan kejadian funding USD-M publik per simbol; waktu dalam ms UTC, tarif desimal.

Dokumentasi Binance diperiksa 30 Desember 2026:
https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data
https://data.binance.vision/?prefix=data/futures/um/monthly/fundingRate/BTCUSDT/
GET /fapi/v1/fundingRate: symbol, startTime dan endTime inklusif, limit bawaan 100, maks 1000.
Bobot IP untuk limit <=200: 500/5 menit bersama fundingInfo; di atas 200: 100/5 menit.
"""

from __future__ import annotations

import hashlib
import io
import time
import warnings
import zipfile
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ..._3_backtest_n_optimizing.holdout import PROJECT_HOLDOUT, HoldoutPermit, check_range, format_ms
from .base import DataSourceError
from .binance_client import BinanceRestClient
from .binance_vision import VISION_BASE, ChecksumError, _get
from .kline_store import _write_atomic, kline_folder

_HOUR = 3_600_000
_LIMIT = 200
_COLUMNS = ["funding_time", "funding_rate", "mark_price"]


def _parts(
    data_dir: Path | str, symbol: str, start_ms: int, end_ms: int, permit: HoldoutPermit | None
) -> Iterator[tuple[Path, int, int]]:
    """Pisahkan fisik holdout agar pembaruan data latih pun tidak membacanya."""
    if not symbol.isascii() or not symbol.isalnum() or not 0 <= start_ms < end_ms:
        raise ValueError("Simbol atau rentang waktu funding tidak sah.")
    policy = PROJECT_HOLDOUT
    check_range(start_ms, end_ms, policy, permit)
    folder = kline_folder(data_dir, symbol, "futures", "funding")
    for name, lo, hi in (
        ("funding", start_ms, min(end_ms, policy.start_ms)),
        ("holdout", max(start_ms, policy.start_ms), min(end_ms, policy.end_ms)),
        ("forward", max(start_ms, policy.end_ms), end_ms),
    ):
        if lo < hi:
            yield folder / f"{name}.parquet", lo, hi


def _validate(frame: pd.DataFrame) -> None:
    """Tolak data rusak sebelum diurutkan, digabung, atau dihitung."""
    times = frame["funding_time"]
    if not pd.api.types.is_integer_dtype(times) or times.isna().any() or (times < 0).any():
        raise ValueError("Waktu funding harus bilangan bulat ms UTC.")
    if not times.is_monotonic_increasing or not times.is_unique:
        raise ValueError("Waktu funding harus naik tanpa ganda.")
    if not np.isfinite(frame["funding_rate"].to_numpy(dtype=float)).all():
        raise ValueError("Tarif funding harus terhingga.")
    if "mark_price" in frame:
        marks = frame["mark_price"].dropna().to_numpy(dtype=float)
        if not np.isfinite(marks).all() or (marks <= 0).any():
            raise ValueError("Harga mark harus positif dan terhingga bila ada.")


def _report(frame: pd.DataFrame, lo: int, hi: int) -> pd.DataFrame:
    """Laporkan dugaan lubang BTCUSDT termasuk tepi rentang; jangan mengisi atau menggeser waktu."""
    _validate(frame)
    stamps = frame["funding_time"].tolist()
    # Interval lazim dari median jarak aktual, dibulatkan ke jam untuk mengabaikan selisih
    # milidetik. Batas atas 8 jam hanya untuk pemeriksaan kualitas BTCUSDT, bukan mesin.
    interval = 8 * _HOUR
    if len(stamps) > 2:
        interval = min(interval, max(1, round(float(np.median(np.diff(stamps))) / _HOUR)) * _HOUR)
    edges = [lo, *stamps, hi]
    gaps = [(a, b) for a, b in zip(edges, edges[1:], strict=False) if b - a > interval + 60_000]
    if stamps and lo % interval == 0 and 60_000 < stamps[0] - lo <= interval + 60_000:
        gaps.insert(0, (lo, stamps[0]))
    frame.attrs["gaps"] = gaps
    if not stamps:
        warnings.warn("Tidak ada kejadian funding dalam rentang ini.", stacklevel=3)
    elif gaps:
        a, b = gaps[0]
        warnings.warn(
            f"{len(gaps)} dugaan lubang funding; pertama {format_ms(a)} sampai {format_ms(b)} UTC.", stacklevel=3
        )
    return frame


def _frame(rows: list[tuple[int, float, float | None]]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=_COLUMNS).astype(
        {"funding_time": "int64", "funding_rate": float, "mark_price": float}
    )


def read_funding(
    data_dir: Path | str,
    symbol: str,
    start_ms: int,
    end_ms: int,
    *,
    permit: HoldoutPermit | None = None,
    expected_sha256: str | None = None,
) -> pd.DataFrame:
    """Baca [awal, akhir) UTC. Periksa izin, lalu hash byte yang persis sama dengan yang akan dibaca."""
    snapshots = []
    for path, lo, hi in _parts(data_dir, symbol, start_ms, end_ms, permit):
        if path.exists():
            snapshots.append((path.read_bytes(), lo, hi))
        elif expected_sha256 is not None:
            raise ValueError(f"Berkas funding {path.name} tidak ada untuk reproduksi.")
    hashes = [hashlib.sha256(data).hexdigest() for data, _, _ in snapshots]
    # Bila ada lebih dari satu bagian, urutannya selalu latih, holdout, uji maju.
    digest = hashes[0] if len(hashes) == 1 else hashlib.sha256("".join(hashes).encode()).hexdigest()
    if expected_sha256 is not None and expected_sha256 != digest:
        raise ValueError("SHA-256 berkas funding berbeda dari catatan. Pakai berkas asli untuk reproduksi.")
    pieces = []
    for data, lo, hi in snapshots:
        frame = pd.read_parquet(io.BytesIO(data))
        _validate(frame)
        pieces.append(frame.loc[frame["funding_time"].between(lo, hi - 1)])
    result = _report(pd.concat(pieces, ignore_index=True) if pieces else _frame([]), start_ms, end_ms)
    result.attrs["funding_sha256"] = digest if snapshots else None
    result.attrs["funding_file_hashes"] = hashes
    return result


def _rest(symbol: str, lo: int, hi: int, session: Any, sleep: Callable[[float], None]) -> pd.DataFrame:
    """Ambil halaman dari waktu paling awal, tanpa menganggap interval tetap."""
    client = BinanceRestClient("futures", session=session, sleep=sleep, backoff_base=1.0)
    rows: list[tuple[int, float, float | None]] = []
    cursor = lo
    while cursor < hi:
        if rows:
            sleep(0.8)
        page = client.get("fundingRate", {"symbol": symbol, "startTime": cursor, "endTime": hi - 1, "limit": _LIMIT})
        if not isinstance(page, list) or len(page) > _LIMIT:
            raise DataSourceError("Jawaban fundingRate bukan halaman yang sah.")
        for row in page:
            stamp = row["fundingTime"]
            if row["symbol"] != symbol or type(stamp) is not int or not cursor <= stamp < hi:
                raise DataSourceError("Simbol salah, waktu ganda, mundur, atau di luar rentang funding.")
            mark = row.get("markPrice")
            rows.append((stamp, float(row["fundingRate"]), None if mark in (None, "") else float(mark)))
            cursor = stamp + 1
        if len(page) < _LIMIT:
            break
    return _frame(rows)


def _vision(
    symbol: str, lo: int, hi: int, session: Any, sleep: Callable[[float], None], permit: HoldoutPermit | None
) -> pd.DataFrame:
    """Verifikasi SHA-256 tiap arsip bulanan sebelum membaca CSV. Arsip tidak menyediakan harga mark."""
    month = pd.Timestamp(lo, unit="ms", tz="UTC").normalize().replace(day=1)
    pieces = []
    while month.value // 1_000_000 < hi:
        following = month + pd.offsets.MonthBegin()
        # ZIP berisi satu bulan penuh, termasuk bila permintaan hanya untuk sebagian bulan.
        check_range(month.value // 1_000_000, following.value // 1_000_000, PROJECT_HOLDOUT, permit)
        url = f"{VISION_BASE}/futures/um/monthly/fundingRate/{symbol}/{symbol}-fundingRate-{month:%Y-%m}.zip"
        sleep(0.5)
        response = _get(session, url, 30.0)
        if response.status_code == 404:
            warnings.warn(f"Arsip funding {month:%Y-%m} tidak tersedia.", stacklevel=2)
            month = following
            continue
        if response.status_code != 200:
            raise DataSourceError(f"Binance Vision HTTP {response.status_code}: {url}")
        sleep(0.5)
        check = _get(session, url + ".CHECKSUM", 30.0)
        digest = hashlib.sha256(response.content).hexdigest()
        if check.status_code != 200 or check.text.lower().split()[:1] != [digest]:
            raise ChecksumError(f"Checksum funding hilang atau tidak cocok: {url}")
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            content = archive.read(url.rsplit("/", 1)[-1].replace(".zip", ".csv"))
        raw = pd.read_csv(
            io.BytesIO(content),
            header=None,
            names=["funding_time", "hours", "funding_rate"],
            skiprows=int(content.startswith(b"calc_time,")),
        )
        _validate(raw)
        if not raw["funding_time"].between(month.value // 1_000_000, following.value // 1_000_000 - 1).all():
            raise DataSourceError(f"Waktu funding di luar bulan arsip: {url}")
        raw["mark_price"] = np.nan
        pieces.append(raw.loc[raw["funding_time"].between(lo, hi - 1), _COLUMNS])
        month = following
    return pd.concat(pieces, ignore_index=True) if pieces else _frame([])


def sync_funding(
    data_dir: Path | str,
    symbol: str,
    start_ms: int,
    end_ms: int,
    *,
    source: str = "vision",
    permit: HoldoutPermit | None = None,
    session: Any = None,
    sleep: Callable[[float], None] = time.sleep,
) -> pd.DataFrame:
    """Unduh [awal, akhir) UTC, gabung berdasarkan waktu dan kembalikan hanya hasil unduhan kali ini."""
    parts = list(_parts(data_dir, symbol, start_ms, end_ms, permit))
    symbol = symbol.upper()
    if source == "rest":
        frame = _rest(symbol, start_ms, end_ms, session, sleep)
    elif source == "vision":
        frame = _vision(symbol, start_ms, end_ms, session, sleep, permit)
    else:
        raise ValueError("Sumber funding harus vision atau rest.")
    _validate(frame)
    for path, lo, hi in parts:
        fresh = frame.loc[frame["funding_time"].between(lo, hi - 1)]
        if fresh.empty:
            continue
        if path.exists():
            old = pd.read_parquet(path)
            _validate(old)
            fresh = (
                fresh.set_index("funding_time").combine_first(old.set_index("funding_time")).sort_index().reset_index()
            )
            _validate(fresh)
        path.parent.mkdir(parents=True, exist_ok=True)
        _write_atomic(fresh, path)
    return _report(frame, start_ms, end_ms)


def funding_summary(frame: pd.DataFrame) -> dict[str, Any]:
    """Deskripsi desimal keseluruhan dan tiap tahun UTC; bukan simulasi hasil strategi."""
    if frame.empty:
        return {"count": 0, "by_year": {}}
    _validate(frame)

    def stats(part: pd.DataFrame) -> dict[str, Any]:
        rates = part["funding_rate"].astype(float)
        stamps = part["funding_time"]
        span = int(stamps.iloc[-1]) - int(stamps.iloc[0])
        peak = int(rates.abs().to_numpy().argmax())
        return {
            "count": len(part),
            "mean_rate": float(rates.mean()),
            "annualized_rate": float(rates.mean()) * (len(part) - 1) * 365 * 24 * _HOUR / span if span else None,
            "positive_share": float((rates > 0).mean()),
            "largest_time": int(stamps.iloc[peak]),
            "largest_rate": float(rates.iloc[peak]),
        }

    years = pd.to_datetime(frame["funding_time"], unit="ms", utc=True).dt.year
    return {**stats(frame), "by_year": {int(y): stats(group) for y, group in frame.groupby(years)}}
