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
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

from ..._3_backtest_n_optimizing.holdout import PROJECT_HOLDOUT, format_ms
from ..normalize.data_quality import DataQualityError
from .base import DataSourceError
from .binance_endpoints import INTERVAL_MS
from .kline_sync import SyncResult, quality_report_path, sync_klines
from .metrics_store import sync_metrics
from .trade_sync import sync_trades

PERIODS = ("daily", "monthly")
DERIVATIVES = ("futures", "spot")
KLINES, TRADES, OPEN_INTEREST = "klines", "aggTrades", "openInterest"
DATA_TYPES = (KLINES, TRADES, OPEN_INTEREST)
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


def validate_data_request(
    symbol: str, data_type: str, start_date: Any, end_date: Any, derivative: str, period: str
) -> str:
    """Periksa permintaan unduh transaksi atau open interest. Mengembalikan kunci tugasnya.

    Open interest hanya ada di futures dan rentangnya tidak boleh menyentuh holdout (aturan yang sama dengan
    `metrics_store.sync_metrics`); ditolak di sini supaya pesannya langsung terlihat di aplikasi.

    Raises:
        ValueError: dengan pesan yang layak ditampilkan langsung di aplikasi.
    """
    if data_type not in (TRADES, OPEN_INTEREST):
        raise ValueError(f"Jenis data harus salah satu dari {DATA_TYPES}.")
    name = symbol.strip().upper()
    if not _SYMBOL.fullmatch(name) or not name.isalnum():
        raise ValueError(f"Simbol '{symbol}' tidak sah. Contoh yang benar: BTCUSDT.")
    market = derivative.lower()
    if market not in DERIVATIVES:
        raise ValueError(f"Pasar harus salah satu dari {DERIVATIVES}.")
    try:
        _utc_day(start_date), _utc_day(end_date)
    except Exception as exc:
        raise ValueError(f"Tanggal tidak bisa dibaca: {exc}") from exc
    lo, hi, _ = _span_ms(start_date, end_date, period)
    if data_type == TRADES:
        return JobBoard.key(name, market, "aggtrades")
    if market != "futures":
        raise ValueError("Open interest hanya ada di futures. Matikan saklar Spot.")
    if PROJECT_HOLDOUT.overlaps(lo, hi):
        raise ValueError(
            f"Rentang ini menyentuh holdout ({format_ms(PROJECT_HOLDOUT.start_ms)} sampai "
            f"{format_ms(PROJECT_HOLDOUT.end_ms)} UTC) yang terkunci sampai evaluasi final. "
            "Pilih tanggal di luar rentang itu."
        )
    return JobBoard.key(name, market, "metrics")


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

    try:
        lo, hi, span = _span_ms(start_date, end_date, period)
        report = sync_metrics(data_dir, symbol, lo, hi, refresh=refresh, progress=on_progress, **kwargs)
    except Exception as exc:
        board.finish(job, ok=False, failed=True, message=f"Gagal: {type(exc).__name__}: {exc}")
        return None
    text = (
        f"{symbol.upper()} open interest, {span}: {report['written']} hari ditulis, {report['skipped']} hari sudah ada"
    )
    if report["missing"]:
        text += f", {len(report['missing'])} hari tanpa arsip (contoh {report['missing'][0]})"
    if report["short"]:
        text += f", {len(report['short'])} hari potretnya kurang dari 288"
    board.finish(job, ok=not report["missing"] and not report["short"], message=text + ".")
    return report


__all__ = [
    "DATA_TYPES",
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
