"""Layanan unduh candle untuk dipanggil dari aplikasi (tombol Data Downloader).

Membungkus `sync_klines` supaya:
- rentang panjang dikerjakan per bulan kalender (hemat memori, hasil tersimpan bertahap);
- kegagalan satu bulan tidak membatalkan bulan lain, tetapi tetap dilaporkan;
- kemajuan dan hasil akhirnya bisa dibaca aplikasi lewat `JobBoard`.

Modul ini murni: tanpa Reflex dan tanpa FastAPI.
"""

from __future__ import annotations

import json
import re
import threading
import time
import warnings
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

from ..._3_backtest_n_optimizing.holdout import PROJECT_HOLDOUT, format_ms
from ..normalize.data_quality import DataQualityError
from .base import DataSourceError
from .binance_endpoints import INTERVAL_MS
from .funding_store import sync_funding
from .kline_sync import SyncResult, quality_report_path, sync_klines
from .metrics_store import sync_metrics
from .option_store import ARCHIVE_END_MS, ARCHIVE_START_MS, sync_gex
from .trade_sync import sync_trades

PERIODS = ("daily", "monthly")
DERIVATIVES = ("futures", "spot")
KLINES, TRADES, OPEN_INTEREST = "klines", "aggTrades", "openInterest"
OPTION_GEX, FUNDING = "optionGex", "funding"
FULL = "full"  # isi `download_type` tombol "Unduh semua": semua yang terbit, di luar holdout
# Tanggal awal tombol "Unduh semua", sama dengan bawaan `scripts/sync_open_interest.py`, `scripts/sync_funding.py`,
# dan `scripts/sync_option_gex.py`.
FULL_START_MS = {
    OPEN_INTEREST: int(pd.Timestamp("2020-09-01").value // 1_000_000),
    FUNDING: int(pd.Timestamp("2020-01-01").value // 1_000_000),
    OPTION_GEX: ARCHIVE_START_MS,
}
_FULL_NAMES = {OPEN_INTEREST: "open interest", OPTION_GEX: "gamma opsi", FUNDING: "funding"}
DATA_TYPES = (KLINES, TRADES, OPEN_INTEREST, OPTION_GEX, FUNDING)
_SYMBOL = re.compile(r"[A-Z0-9_]{2,30}")
_DAY_MS = 86_400_000
_MAX_LISTED = 50

ProgressFn = Callable[[int, int, str], None]


def supports_timeframe(timeframe: str) -> bool:
    """True bila timeframe bisa ditangani `sync_klines` (interval Binance sampai 1d)."""
    return timeframe in INTERVAL_MS and INTERVAL_MS[timeframe] <= _DAY_MS


@dataclass
class DownloadReport:
    """Hasil unduhan satu rentang tanggal."""

    symbol: str
    derivative: str
    timeframe: str
    source: str
    start: pd.Timestamp
    end: pd.Timestamp
    chunks: int = 0
    downloaded: int = 0
    dropped_open: int = 0
    written: int = 0
    files: int = 0
    rows: int = 0
    expected_rows: int = 0
    missing_candles: int = 0
    duplicates: int = 0
    out_of_order: int = 0
    zero_volume: int = 0
    gap_count: int = 0
    gaps: list[dict[str, Any]] = field(default_factory=list)
    missing_archives: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    report_path: Path | None = None

    @property
    def ok(self) -> bool:
        """True bila tidak ada bagian yang gagal dan data pada rentang ini lengkap."""
        return not self.errors and self.missing_candles == 0 and self.duplicates == 0 and self.out_of_order == 0

    def add(self, result: SyncResult) -> None:
        self.downloaded += result.downloaded
        self.dropped_open += result.dropped_open
        self.written += result.written
        self.files += len(result.files)
        self.missing_archives.extend(result.missing_archives)
        quality = result.quality
        if quality is None:
            return
        self.rows += quality.rows
        self.expected_rows += quality.expected_rows
        self.missing_candles += quality.missing_candles
        self.duplicates += quality.duplicates
        self.out_of_order += quality.out_of_order
        self.zero_volume += quality.zero_volume
        self.gap_count += len(quality.gaps)
        for gap in quality.gaps:
            if len(self.gaps) < _MAX_LISTED:
                self.gaps.append({"start": gap.start.isoformat(), "end": gap.end.isoformat(), "missing": gap.missing})

    def summary(self) -> str:
        """Satu kalimat hasil untuk ditampilkan di aplikasi."""
        span = f"{self.start:%Y-%m-%d} s.d. {self.end:%Y-%m-%d}"
        head = f"{self.symbol} {self.derivative} {self.timeframe}, {span}"
        if self.errors and self.written == 0:
            return f"Gagal: {head}. {self.errors[0]}"
        parts = [f"{self.written:,} candle disimpan".replace(",", ".")]
        if self.missing_candles:
            text = f"{self.missing_candles:,} candle belum ada".replace(",", ".")
            if self.missing_archives:
                text += f" (arsip harian belum terbit mulai {self.missing_archives[0]})"
            parts.append(text)
        elif self.expected_rows:
            parts.append("data lengkap")
        if self.duplicates or self.out_of_order:
            parts.append(f"{self.duplicates} dobel, {self.out_of_order} urutan mundur")
        if self.errors:
            parts.append(f"{len(self.errors)} bagian gagal: {self.errors[0]}")
        lead = "Selesai" if self.ok else "Selesai dengan catatan"
        return f"{lead}: {head}: " + "; ".join(parts) + "."

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "derivative": self.derivative,
            "timeframe": self.timeframe,
            "source": self.source,
            "window_start": self.start.isoformat(),
            "window_end": self.end.isoformat(),
            "chunks": self.chunks,
            "downloaded": self.downloaded,
            "dropped_open": self.dropped_open,
            "written": self.written,
            "files": self.files,
            "missing_archives": self.missing_archives[:_MAX_LISTED],
            "missing_archive_count": len(self.missing_archives),
            "errors": self.errors[:_MAX_LISTED],
            "quality": {
                "ok": self.ok,
                "rows": self.rows,
                "expected_rows": self.expected_rows,
                "missing_candles": self.missing_candles,
                "duplicates": self.duplicates,
                "out_of_order": self.out_of_order,
                "zero_volume": self.zero_volume,
                "gaps": self.gaps,
                "gap_count": self.gap_count,
            },
        }


def _utc_day(value: Any) -> pd.Timestamp:
    ts = pd.Timestamp(value)
    ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
    return ts.normalize()


def resolve_range(start_date: Any, end_date: Any, period: str) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Ubah isian tanggal menjadi hari pertama dan hari terakhir (UTC, inklusif).

    period "monthly": dari tanggal 1 bulan `start_date` sampai hari terakhir bulan `end_date`.
    period "daily": dari `start_date` sampai `end_date` apa adanya.
    """
    if period not in PERIODS:
        raise ValueError(f"period harus salah satu dari {PERIODS}")
    first, last = _utc_day(start_date), _utc_day(end_date)
    if period == "monthly":
        first = first.replace(day=1)
        last = last + pd.offsets.MonthEnd(0)
    if last < first:
        raise ValueError(f"Tanggal akhir ({last:%Y-%m-%d}) lebih awal dari tanggal mulai ({first:%Y-%m-%d}).")
    return first, last


def validate_request(symbol: str, timeframe: str, start_date: Any, end_date: Any, derivative: str, period: str) -> str:
    """Periksa permintaan unduh sebelum dijalankan di latar. Mengembalikan kunci tugasnya.

    Simbol dan pasar menjadi nama folder, jadi keduanya dibatasi supaya permintaan tidak bisa menulis
    di luar folder data.

    Raises:
        ValueError: dengan pesan yang layak ditampilkan langsung di aplikasi.
    """
    name = symbol.strip().upper()
    if not _SYMBOL.fullmatch(name):
        raise ValueError(f"Simbol '{symbol}' tidak sah. Contoh yang benar: BTCUSDT.")
    if derivative.lower() not in DERIVATIVES:
        raise ValueError(f"Pasar harus salah satu dari {DERIVATIVES}.")
    if not supports_timeframe(timeframe):
        raise ValueError(f"Timeframe '{timeframe}' tidak didukung. Pakai interval Binance sampai 1d.")
    try:
        resolve_range(start_date, end_date, period)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"Tanggal tidak bisa dibaca: {exc}") from exc
    return JobBoard.key(name, derivative, timeframe)


def month_chunks(first: pd.Timestamp, last: pd.Timestamp) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """Pecah rentang hari menjadi potongan per bulan kalender (keduanya inklusif)."""
    chunks = []
    cursor = first
    while cursor <= last:
        month_end = cursor + pd.offsets.MonthEnd(0)
        stop = min(month_end, last)
        chunks.append((cursor, stop))
        cursor = stop + pd.Timedelta(days=1)
    return chunks


def download_klines_range(
    data_dir: Path | str,
    symbol: str,
    timeframe: str,
    start_date: Any,
    end_date: Any,
    *,
    derivative: str = "futures",
    period: str = "daily",
    source: str = "vision",
    on_progress: ProgressFn | None = None,
    now: Callable[[], float] = time.time,
    save_report: bool = True,
    **sync_kwargs: Any,
) -> DownloadReport:
    """Unduh candle untuk satu rentang tanggal, dikerjakan per bulan kalender.

    Args:
        start_date, end_date: Tanggal UTC, keduanya inklusif.
        period: "daily" atau "monthly" (lihat `resolve_range`).
        on_progress: Dipanggil sebagai `(selesai, total, keterangan)` sebelum tiap potongan dan di akhir.
        sync_kwargs: Diteruskan ke `sync_klines` (dipakai tes: `client`, `session`).

    Raises:
        ValueError: masukan tidak sah. Kegagalan saat mengunduh tidak dilempar, tetapi dicatat di
        `DownloadReport.errors` supaya potongan lain tetap dikerjakan.
    """
    if not supports_timeframe(timeframe):
        raise ValueError(f"Timeframe '{timeframe}' tidak didukung. Pakai interval Binance sampai 1d.")
    first, last = resolve_range(start_date, end_date, period)
    report = DownloadReport(symbol.upper(), derivative.lower(), timeframe, source, first, last)
    chunks = month_chunks(first, last)
    report.chunks = len(chunks)
    one_day = pd.Timedelta(days=1)

    for index, (lo, hi) in enumerate(chunks):
        label = f"{lo:%Y-%m-%d} s.d. {hi:%Y-%m-%d}"
        if on_progress is not None:
            on_progress(index, len(chunks), label)
        try:
            result = sync_klines(
                data_dir,
                symbol,
                timeframe,
                derivative=derivative,
                start=lo,
                end=hi + one_day - pd.Timedelta(milliseconds=1),
                source=source,
                now=now,
                save_report=False,
                **sync_kwargs,
            )
        except DataQualityError as exc:
            report.errors.append(f"{label}: data rusak, tidak disimpan ({exc.report.problems()})")
            continue
        except DataSourceError as exc:
            report.errors.append(f"{label}: {exc}")
            continue
        report.add(result)

    if save_report and report.expected_rows:
        report.report_path = _save_report(data_dir, report, int(now() * 1000))
    if on_progress is not None:
        on_progress(len(chunks), len(chunks), "selesai")
    return report


def _save_report(data_dir: Path | str, report: DownloadReport, now_ms: int) -> Path:
    path = quality_report_path(data_dir, report.symbol, report.derivative, report.timeframe)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"checked_at": pd.Timestamp(now_ms, unit="ms", tz="UTC").isoformat(), **report.to_dict()}
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp.replace(path)
    return path


# ----------------------------------------------------------------- papan tugas
RUNNING, DONE, FAILED = "running", "done", "failed"


@dataclass
class JobStatus:
    """Keadaan satu tugas unduh."""

    job: str
    state: str = RUNNING
    message: str = ""
    done: int = 0
    total: int = 0
    ok: bool = False
    started_at: float = 0.0
    finished_at: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "job": self.job,
            "state": self.state,
            "message": self.message,
            "done": self.done,
            "total": self.total,
            "ok": self.ok,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
        }


class JobBoard:
    """Catatan tugas unduh di memori proses, aman dipakai dari beberapa thread.

    Satu rangkaian candle (simbol, pasar, timeframe) hanya boleh punya satu tugas berjalan, supaya dua
    unduhan tidak menulis file yang sama bersamaan.
    """

    def __init__(self, now: Callable[[], float] = time.time) -> None:
        self._jobs: dict[str, JobStatus] = {}
        self._lock = threading.Lock()
        self._now = now

    @staticmethod
    def key(symbol: str, derivative: str, timeframe: str) -> str:
        return f"{symbol.upper()}:{derivative.lower()}:{timeframe}"

    def start(self, job: str, message: str = "Memulai...") -> bool:
        """Tandai tugas mulai berjalan. False bila tugas dengan kunci yang sama masih berjalan."""
        with self._lock:
            current = self._jobs.get(job)
            if current is not None and current.state == RUNNING:
                return False
            self._jobs[job] = JobStatus(job=job, message=message, started_at=self._now())
            return True

    def progress(self, job: str, done: int, total: int, message: str) -> None:
        with self._lock:
            status = self._jobs.get(job)
            if status is not None and status.state == RUNNING:
                status.done, status.total, status.message = done, total, message

    def finish(self, job: str, *, ok: bool, message: str, failed: bool = False) -> None:
        with self._lock:
            status = self._jobs.setdefault(job, JobStatus(job=job, started_at=self._now()))
            status.state = FAILED if failed else DONE
            status.ok = ok
            status.message = message
            status.done = status.total
            status.finished_at = self._now()

    def get(self, job: str) -> dict[str, Any] | None:
        with self._lock:
            status = self._jobs.get(job)
            return status.to_dict() if status is not None else None


def run_download_job(
    board: JobBoard,
    job: str,
    data_dir: Path | str,
    symbol: str,
    timeframe: str,
    start_date: Any,
    end_date: Any,
    **kwargs: Any,
) -> DownloadReport | None:
    """Jalankan `download_klines_range` dan catat kemajuan serta hasilnya di `board`.

    Tidak pernah melempar: dipanggil sebagai tugas latar, jadi setiap kegagalan harus berakhir di papan
    tugas supaya terlihat di aplikasi. `board.start(job)` dipanggil oleh pemanggil sebelum fungsi ini.
    """

    def on_progress(done: int, total: int, label: str) -> None:
        board.progress(job, done, total, f"Mengunduh {label} (bagian {min(done + 1, total)} dari {total})")

    try:
        report = download_klines_range(
            data_dir, symbol, timeframe, start_date, end_date, on_progress=on_progress, **kwargs
        )
    except Exception as exc:
        board.finish(job, ok=False, failed=True, message=f"Gagal: {type(exc).__name__}: {exc}")
        return None
    failed = bool(report.errors) and report.written == 0
    board.finish(job, ok=report.ok, failed=failed, message=report.summary())
    return report


def _span_ms(start_date: Any, end_date: Any, period: str) -> tuple[int, int, str]:
    """Rentang `[awal, akhir)` dalam milidetik UTC dan tulisannya, dari isian tanggal (akhir termasuk)."""
    first, last = resolve_range(start_date, end_date, period)
    lo = int(first.value // 1_000_000)
    hi = int(last.value // 1_000_000) + _DAY_MS
    return lo, hi, f"{first:%Y-%m-%d} s.d. {last:%Y-%m-%d}"


def _stamp(ms: int) -> str:
    return f"{pd.Timestamp(ms, unit='ms'):%Y-%m-%d}"


def data_spans(
    data_type: str, start_date: Any, end_date: Any, period: str, *, now_ms: int | None = None
) -> list[tuple[int, int]]:
    """Rentang `[awal, akhir)` (ms UTC, batas hari) yang diunduh untuk open interest, gamma opsi, atau funding.

    `period` "daily" atau "monthly": satu rentang dari isian tanggal. Gamma opsi dipotong ke masa arsip Binance
    (18 Mei sampai 23 Okt 2023). `period` "full" (tombol "Unduh semua"): dari `FULL_START_MS` sampai kemarin UTC
    (gamma opsi: sampai akhir arsip), dipecah dua supaya holdout tidak tersentuh.

    Raises:
        ValueError: Rentang menyentuh holdout, atau (gamma opsi) seluruhnya di luar masa arsip.
    """
    if data_type not in FULL_START_MS:
        raise ValueError(f"Jenis data harus salah satu dari {tuple(FULL_START_MS)}.")
    hold_lo, hold_hi = PROJECT_HOLDOUT.start_ms, -(-PROJECT_HOLDOUT.end_ms // _DAY_MS) * _DAY_MS
    if period == FULL:
        stamp = int(time.time() * 1000) if now_ms is None else now_ms
        lo, hi = FULL_START_MS[data_type], stamp // _DAY_MS * _DAY_MS  # arsip harian terbit sehari sesudahnya
        if data_type == OPTION_GEX:
            hi = min(hi, ARCHIVE_END_MS)
        spans = [(lo, min(hi, hold_lo)), (max(lo, hold_hi), hi)]
        return [(first, last) for first, last in spans if first < last]
    lo, hi, _ = _span_ms(start_date, end_date, period)
    if data_type == OPTION_GEX:
        lo, hi = max(lo, ARCHIVE_START_MS), min(hi, ARCHIVE_END_MS)
        if lo >= hi:
            raise ValueError(
                "Arsip opsi Binance hanya mencakup 18 Mei sampai 23 Okt 2023. Pilih tanggal di dalam rentang itu."
            )
    if PROJECT_HOLDOUT.overlaps(lo, hi):
        raise ValueError(
            f"Rentang ini menyentuh holdout ({format_ms(PROJECT_HOLDOUT.start_ms)} sampai "
            f"{format_ms(PROJECT_HOLDOUT.end_ms)} UTC) yang terkunci sampai evaluasi final. "
            "Pilih tanggal di luar rentang itu."
        )
    return [(lo, hi)]


def validate_data_request(
    symbol: str, data_type: str, start_date: Any, end_date: Any, derivative: str, period: str
) -> str:
    """Periksa permintaan unduh transaksi, open interest, gamma opsi, atau funding. Mengembalikan kunci tugasnya.

    Open interest, gamma opsi, dan funding hanya ada di futures dan rentangnya tidak boleh menyentuh holdout (aturan
    yang sama dengan store masing-masing); ditolak di sini supaya pesannya langsung terlihat di aplikasi. `period`
    "full" (tombol "Unduh semua") tidak memakai isian tanggal dan hanya berlaku untuk ketiga data itu.

    Raises:
        ValueError: dengan pesan yang layak ditampilkan langsung di aplikasi.
    """
    if data_type not in (TRADES, *FULL_START_MS):
        raise ValueError(f"Jenis data harus salah satu dari {DATA_TYPES}.")
    name = symbol.strip().upper()
    if not _SYMBOL.fullmatch(name) or not name.isalnum():
        raise ValueError(f"Simbol '{symbol}' tidak sah. Contoh yang benar: BTCUSDT.")
    market = derivative.lower()
    if market not in DERIVATIVES:
        raise ValueError(f"Pasar harus salah satu dari {DERIVATIVES}.")
    if period == FULL and data_type == TRADES:
        raise ValueError("Unduh semua hanya ada untuk open interest, gamma opsi, dan funding.")
    if period != FULL:
        try:
            _utc_day(start_date), _utc_day(end_date)
        except Exception as exc:
            raise ValueError(f"Tanggal tidak bisa dibaca: {exc}") from exc
        _span_ms(start_date, end_date, period)
    if data_type == TRADES:
        return JobBoard.key(name, market, "aggtrades")
    if market != "futures":
        raise ValueError(f"{_FULL_NAMES[data_type].capitalize()} hanya ada di futures. Matikan saklar Spot.")
    if not data_spans(data_type, start_date, end_date, period):
        raise ValueError("Tidak ada tanggal yang bisa diunduh di rentang ini.")
    if data_type == OPTION_GEX:
        return JobBoard.key(name, "option", "gex")
    return JobBoard.key(name, market, "funding" if data_type == FUNDING else "metrics")


def run_trades_job(
    board: JobBoard,
    job: str,
    data_dir: Path | str,
    symbol: str,
    start_date: Any,
    end_date: Any,
    *,
    derivative: str = "futures",
    period: str = "daily",
    refresh: bool = False,
    **kwargs: Any,
) -> dict[str, Any] | None:
    """Jalankan `sync_trades` dan catat kemajuan serta hasilnya di `board`. Tidak pernah melempar."""

    def on_progress(done: int, total: int, label: str) -> None:
        board.progress(job, done, total, f"Mengunduh transaksi {label} (hari {min(done + 1, total)} dari {total})")

    try:
        lo, hi, span = _span_ms(start_date, end_date, period)
        report = sync_trades(data_dir, symbol, derivative, lo, hi, refresh=refresh, progress=on_progress, **kwargs)
    except Exception as exc:
        board.finish(job, ok=False, failed=True, message=f"Gagal: {type(exc).__name__}: {exc}")
        return None
    rows = f"{report['rows']:,}".replace(",", ".")
    text = (
        f"{symbol.upper()} {derivative.lower()} transaksi, {span}: {report['written']} hari ditulis "
        f"({rows} transaksi), {report['skipped']} hari sudah ada"
    )
    if report["missing"]:
        text += f", {len(report['missing'])} hari belum terbit (contoh {report['missing'][0]})"
    if report["errors"]:
        text += f", {len(report['errors'])} hari gagal ({report['errors'][0]})"
    failed = bool(report["errors"]) and report["written"] == 0
    board.finish(job, ok=not report["errors"] and not report["missing"], failed=failed, message=text + ".")
    return report


def run_metrics_job(
    board: JobBoard,
    job: str,
    data_dir: Path | str,
    symbol: str,
    start_date: Any,
    end_date: Any,
    *,
    period: str = "daily",
    refresh: bool = False,
    **kwargs: Any,
) -> dict[str, Any] | None:
    """Jalankan `metrics_store.sync_metrics` (open interest) dan catat hasilnya di `board`. Tidak pernah melempar.

    Rentang holdout tetap ditolak oleh `sync_metrics` sendiri; tidak ada izin holdout yang bisa diberikan dari
    aplikasi.
    """

    def on_progress(done: int, total: int) -> None:
        board.progress(job, done, total, f"Mengunduh open interest ({done} dari {total} hari)")

    report: dict[str, Any] = {"written": 0, "skipped": 0, "missing": [], "short": []}
    try:
        # Rentang isian diperiksa `sync_metrics` sendiri (HoldoutError); "Unduh semua" memang melompati holdout.
        spans = (
            data_spans(OPEN_INTEREST, start_date, end_date, period)
            if period == FULL
            else [_span_ms(start_date, end_date, period)[:2]]
        )
        for lo, hi in spans:
            part = sync_metrics(data_dir, symbol, lo, hi, refresh=refresh, progress=on_progress, **kwargs)
            for name in report:
                report[name] += part[name]
    except Exception as exc:
        board.finish(job, ok=False, failed=True, message=f"Gagal: {type(exc).__name__}: {exc}")
        return None
    span = _spans_text(spans)
    text = (
        f"{symbol.upper()} open interest, {span}: {report['written']} hari ditulis, {report['skipped']} hari sudah ada"
    )
    if report["missing"]:
        text += f", {len(report['missing'])} hari tanpa arsip (contoh {report['missing'][0]})"
    if report["short"]:
        text += f", {len(report['short'])} hari potretnya kurang dari 288"
    board.finish(job, ok=not report["missing"] and not report["short"], message=text + ".")
    return report


def _spans_text(spans: list[tuple[int, int]]) -> str:
    return " dan ".join(f"{_stamp(lo)} s.d. {_stamp(hi - _DAY_MS)}" for lo, hi in spans)


def run_option_job(
    board: JobBoard,
    job: str,
    data_dir: Path | str,
    symbol: str,
    start_date: Any,
    end_date: Any,
    *,
    period: str = "daily",
    refresh: bool = False,
    **kwargs: Any,
) -> dict[str, Any] | None:
    """Jalankan `option_store.sync_gex` (arsip opsi untuk gamma exposure) dan catat hasilnya. Tidak pernah melempar.

    Hari tanpa arsip tidak dianggap gagal: arsip Binance memang tidak punya 8 sampai 18 dan 25 September 2023.
    """

    def on_progress(done: int, total: int) -> None:
        board.progress(job, done, total, f"Mengunduh arsip opsi ({done} dari {total} hari)")

    report: dict[str, Any] = {"written": 0, "rebuilt": 0, "skipped": 0, "hours": 0, "missing": []}
    try:
        spans = data_spans(OPTION_GEX, start_date, end_date, period)
        for lo, hi in spans:
            part = sync_gex(data_dir, symbol, lo, hi, refresh=refresh, progress=on_progress, **kwargs)
            for name in report:
                report[name] += part[name]
    except Exception as exc:
        board.finish(job, ok=False, failed=True, message=f"Gagal: {type(exc).__name__}: {exc}")
        return None
    text = (
        f"{symbol.upper()} gamma opsi, {_spans_text(spans)}: {report['written']} hari ditulis, "
        f"{report['skipped'] + report['rebuilt']} hari sudah ada"
    )
    if report["missing"]:
        text += f", {len(report['missing'])} hari tanpa arsip di Binance (contoh {report['missing'][0]})"
    have = report["written"] + report["skipped"] + report["rebuilt"]
    board.finish(job, ok=have > 0, message=text + ".")
    return report


def _month_chunks(lo: int, hi: int) -> list[tuple[int, int]]:
    """Pecah `[lo, hi)` di tiap tanggal 1 (UTC), supaya kemajuan funding bisa dilaporkan per bulan."""
    chunks: list[tuple[int, int]] = []
    while lo < hi:
        following = (pd.Timestamp(lo, unit="ms").normalize().replace(day=1) + pd.offsets.MonthBegin()).value
        cut = min(hi, int(following // 1_000_000))
        chunks.append((lo, cut))
        lo = cut
    return chunks


def run_funding_job(
    board: JobBoard,
    job: str,
    data_dir: Path | str,
    symbol: str,
    start_date: Any,
    end_date: Any,
    *,
    period: str = "daily",
    **kwargs: Any,
) -> dict[str, Any] | None:
    """Jalankan `funding_store.sync_funding` dan catat hasilnya di `board`. Tidak pernah melempar.

    Sebelum holdout sumbernya arsip bulanan Binance Vision (checksum dicek). Sesudah holdout sumbernya REST publik
    `fundingRate`, karena arsip bulanan Desember 2026 memuat hari holdout dan bulan berjalan belum terbit.
    """
    report: dict[str, Any] = {"events": 0, "gaps": 0, "errors": []}
    try:
        spans = data_spans(FUNDING, start_date, end_date, period)
    except Exception as exc:
        board.finish(job, ok=False, failed=True, message=f"Gagal: {type(exc).__name__}: {exc}")
        return None
    chunks = [chunk for lo, hi in spans for chunk in _month_chunks(lo, hi)]
    for index, (lo, hi) in enumerate(chunks):
        source = "rest" if lo >= PROJECT_HOLDOUT.end_ms else "vision"
        label = f"{pd.Timestamp(lo, unit='ms'):%Y-%m}"
        board.progress(job, index, len(chunks), f"Mengunduh funding {label} (bulan {index + 1} dari {len(chunks)})")
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")  # lubang dilaporkan lewat `attrs["gaps"]`, bukan peringatan
                frame = sync_funding(data_dir, symbol, lo, hi, source=source, **kwargs)
        except Exception as exc:
            report["errors"].append(f"{_stamp(lo)} s.d. {_stamp(hi - _DAY_MS)}: {type(exc).__name__}: {exc}")
            continue
        report["events"] += len(frame)
        report["gaps"] += len(frame.attrs.get("gaps", []))
    events = f"{report['events']:,}".replace(",", ".")
    text = f"{symbol.upper()} funding, {_spans_text(spans)}: {events} kejadian funding ditulis"
    if report["gaps"]:
        text += f", {report['gaps']} dugaan lubang"
    if report["errors"]:
        text += f", {len(report['errors'])} rentang gagal ({report['errors'][0][:170]})"
    failed = bool(report["errors"]) and report["events"] == 0
    ok = not report["errors"] and not report["gaps"] and report["events"] > 0
    board.finish(job, ok=ok, failed=failed, message=text + ".")
    return report


__all__ = [
    "DATA_TYPES",
    "FULL",
    "FULL_START_MS",
    "FUNDING",
    "OPTION_GEX",
    "data_spans",
    "run_funding_job",
    "run_option_job",
    "DERIVATIVES",
    "DONE",
    "FAILED",
    "PERIODS",
    "RUNNING",
    "DownloadReport",
    "JobBoard",
    "JobStatus",
    "download_klines_range",
    "month_chunks",
    "resolve_range",
    "run_download_job",
    "run_metrics_job",
    "run_trades_job",
    "supports_timeframe",
    "validate_data_request",
    "validate_request",
]
