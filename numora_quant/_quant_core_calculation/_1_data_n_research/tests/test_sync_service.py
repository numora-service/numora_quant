"""Tes layanan unduh untuk aplikasi. Sumber data ditiru; tidak ada jaringan."""

from __future__ import annotations

import json
import threading

import pandas as pd
import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io.binance_client import BinanceRestClient
from numora_quant._quant_core_calculation._1_data_n_research.io.kline_store import open_time_ms, read_klines
from numora_quant._quant_core_calculation._1_data_n_research.io.kline_sync import quality_report_path, sync_klines
from numora_quant._quant_core_calculation._1_data_n_research.io.sync_service import (
    DONE,
    FAILED,
    FULL,
    RUNNING,
    JobBoard,
    data_spans,
    download_klines_range,
    month_chunks,
    resolve_range,
    run_download_job,
    run_funding_job,
    run_metrics_job,
    run_option_job,
    run_trades_job,
    supports_timeframe,
    validate_data_request,
)

from . import test_metrics_store as oi_fakes
from . import test_option_store as option_fakes
from . import test_trade_sync as trade_fakes
from ._binance_fakes import MINUTE, FakeResponse, FakeSession, KlineServer, checksum_text, kline_zip, klines

DAY = 1440 * MINUTE
HOUR = 60 * MINUTE


def _ms(text):
    return int(pd.Timestamp(text, tz="UTC").value // 1_000_000)


def _now(text):
    return lambda: _ms(text) / 1000


def _rest(rows):
    server = KlineServer(rows)
    return BinanceRestClient("futures", session=FakeSession(handler=server), sleep=lambda s: None), server


class VisionSite:
    """Meniru data.binance.vision: arsip bulanan dan harian yang tersedia ditentukan di awal."""

    def __init__(self, step=HOUR):
        self.step = step
        self.files: dict[str, bytes] = {}
        self.requested: list[str] = []

    def add_month(self, month):
        start = pd.Timestamp(month + "-01", tz="UTC")
        count = int((start + pd.offsets.MonthBegin(1) - start) / pd.Timedelta(milliseconds=self.step))
        self.files[f"monthly:{month}"] = kline_zip(klines(_ms(month + "-01"), count, step=self.step))

    def add_day(self, day):
        self.files[f"daily:{day}"] = kline_zip(klines(_ms(day), DAY // self.step, step=self.step))

    def __call__(self, url, params):
        kind = "monthly" if "/monthly/" in url else "daily"
        stamp = url.rsplit("-1h-", 1)[1].replace(".zip", "").replace(".CHECKSUM", "")
        key = f"{kind}:{stamp}"
        if not url.endswith(".CHECKSUM"):
            self.requested.append(key)
        if key not in self.files:
            return FakeResponse(404)
        if url.endswith(".CHECKSUM"):
            return FakeResponse(200, text=checksum_text(self.files[key]))
        return FakeResponse(200, content=self.files[key])


def test_rentang_bulanan_dan_harian():
    first, last = resolve_range("2026-02-15", "2026-03-01", "monthly")
    assert (str(first.date()), str(last.date())) == ("2026-02-01", "2026-03-31")
    first, last = resolve_range("2026-02-15", "2026-03-01", "daily")
    assert (str(first.date()), str(last.date())) == ("2026-02-15", "2026-03-01")
    with pytest.raises(ValueError, match="lebih awal"):
        resolve_range("2026-03-02", "2026-03-01", "daily")
    with pytest.raises(ValueError, match="period"):
        resolve_range("2026-03-01", "2026-03-01", "weekly")


def test_potongan_per_bulan_kalender():
    first, last = resolve_range("2026-01-20", "2026-03-05", "daily")
    chunks = [(str(a.date()), str(b.date())) for a, b in month_chunks(first, last)]
    assert chunks == [("2026-01-20", "2026-01-31"), ("2026-02-01", "2026-02-28"), ("2026-03-01", "2026-03-05")]


def test_timeframe_yang_didukung():
    assert supports_timeframe("1m") and supports_timeframe("1d")
    assert not supports_timeframe("1w") and not supports_timeframe("1mo") and not supports_timeframe("7m")


def test_bulan_penuh_memakai_arsip_bulanan(tmp_path):
    site = VisionSite()
    site.add_month("2026-02")
    result = sync_klines(
        tmp_path,
        "BTCUSDT",
        "1h",
        start="2026-02-01",
        end="2026-02-28 23:59",
        source="vision",
        session=FakeSession(handler=site),
        now=_now("2026-04-01"),
    )
    assert site.requested == ["monthly:2026-02"]
    assert result.written == 28 * 24 and result.quality is not None and result.quality.ok
    assert len(result.files) == 28


def test_arsip_bulanan_belum_terbit_turun_ke_arsip_harian(tmp_path):
    site = VisionSite()
    for day in ("2026-02-01", "2026-02-02"):
        site.add_day(day)
    result = sync_klines(
        tmp_path,
        "BTCUSDT",
        "1h",
        start="2026-02-01",
        end="2026-02-28 23:59",
        source="vision",
        session=FakeSession(handler=site),
        now=_now("2026-04-01"),
    )
    assert site.requested[0] == "monthly:2026-02" and site.requested[1:3] == ["daily:2026-02-01", "daily:2026-02-02"]
    assert result.written == 48 and len(result.missing_archives) == 26
    assert result.quality is not None and result.quality.missing_candles == 26 * 24


def test_sebagian_bulan_langsung_memakai_arsip_harian(tmp_path):
    site = VisionSite()
    site.add_month("2026-02")
    site.add_day("2026-02-10")
    sync_klines(
        tmp_path,
        "BTCUSDT",
        "1h",
        start="2026-02-10",
        end="2026-02-10 23:59",
        source="vision",
        session=FakeSession(handler=site),
        now=_now("2026-04-01"),
    )
    assert site.requested == ["daily:2026-02-10"]


def test_unduh_rentang_lintas_bulan_dikerjakan_per_bulan(tmp_path):
    site = VisionSite()
    site.add_month("2026-01")
    site.add_month("2026-02")
    seen = []
    report = download_klines_range(
        tmp_path,
        "btcusdt",
        "1h",
        "2026-01-10",
        "2026-02-03",
        period="monthly",
        session=FakeSession(handler=site),
        now=_now("2026-04-01"),
        on_progress=lambda done, total, label: seen.append((done, total, label)),
    )
    assert site.requested == ["monthly:2026-01", "monthly:2026-02"]
    assert report.chunks == 2 and report.written == (31 + 28) * 24 and report.files == 59
    assert report.ok and report.expected_rows == report.rows == (31 + 28) * 24
    assert seen == [(0, 2, "2026-01-01 s.d. 2026-01-31"), (1, 2, "2026-02-01 s.d. 2026-02-28"), (2, 2, "selesai")]
    assert report.summary() == (
        "Selesai: BTCUSDT futures 1h, 2026-01-01 s.d. 2026-02-28: 1.416 candle disimpan; data lengkap."
    )
    stored = read_klines(tmp_path, "BTCUSDT", "1h", "2026-01-01", "2026-03-01")
    assert list(open_time_ms(stored)) == [_ms("2026-01-01") + i * HOUR for i in range(59 * 24)]


def test_laporan_kualitas_mencakup_seluruh_rentang(tmp_path):
    site = VisionSite()
    site.add_month("2026-01")
    site.add_day("2026-02-01")
    report = download_klines_range(
        tmp_path, "BTCUSDT", "1h", "2026-01-01", "2026-02-02", session=FakeSession(handler=site), now=_now("2026-04-01")
    )
    assert not report.ok and report.missing_candles == 24 and report.missing_archives == ["2026-02-02"]
    assert "24 candle belum ada (arsip harian belum terbit mulai 2026-02-02)" in report.summary()
    assert report.summary().startswith("Selesai dengan catatan")
    path = quality_report_path(tmp_path, "BTCUSDT", "futures", "1h")
    assert report.report_path == path
    saved = json.loads(path.read_text())
    assert saved["chunks"] == 2 and saved["written"] == 32 * 24
    assert saved["quality"]["expected_rows"] == 33 * 24 and saved["quality"]["missing_candles"] == 24
    assert saved["quality"]["gaps"] == [
        {"start": "2026-02-02T00:00:00+00:00", "end": "2026-02-02T23:00:00+00:00", "missing": 24}
    ]


def test_bulan_yang_gagal_dicatat_dan_bulan_lain_tetap_disimpan(tmp_path):
    site = VisionSite()
    site.add_month("2026-01")
    rusak = klines(_ms("2026-02-01"), 28 * 24, step=HOUR)
    rusak[5][2] = "1.0"  # high di bawah open
    site.files["monthly:2026-02"] = kline_zip(rusak)
    site.add_month("2026-03")
    report = download_klines_range(
        tmp_path, "BTCUSDT", "1h", "2026-01-01", "2026-03-31", session=FakeSession(handler=site), now=_now("2026-05-01")
    )
    assert report.written == (31 + 31) * 24
    assert len(report.errors) == 1 and "2026-02-01 s.d. 2026-02-28: data rusak" in report.errors[0]
    assert not report.ok and "1 bagian gagal" in report.summary()
    assert not (tmp_path / "BTCUSDT" / "futures" / "1h" / "2026-02-01.parquet").exists()


def test_semua_gagal_dilaporkan_sebagai_gagal(tmp_path):
    session = FakeSession(handler=lambda url, params: FakeResponse(500))
    report = download_klines_range(
        tmp_path, "BTCUSDT", "1h", "2026-01-01", "2026-01-31", session=session, now=_now("2026-05-01")
    )
    assert report.written == 0 and report.summary().startswith("Gagal: BTCUSDT futures 1h")
    assert report.report_path is None


def test_rentang_di_masa_depan_tidak_mengunduh_apa_pun(tmp_path):
    site = VisionSite()
    report = download_klines_range(
        tmp_path, "BTCUSDT", "1h", "2027-01-01", "2027-01-31", session=FakeSession(handler=site), now=_now("2026-12-29")
    )
    assert site.requested == [] and report.written == 0 and report.expected_rows == 0
    assert report.summary() == "Selesai: BTCUSDT futures 1h, 2027-01-01 s.d. 2027-01-31: 0 candle disimpan."


def test_sumber_rest_juga_bisa_dipakai(tmp_path):
    client, server = _rest(klines(_ms("2026-12-27"), 2 * 1440))
    report = download_klines_range(
        tmp_path,
        "BTCUSDT",
        "1m",
        "2026-12-27",
        "2026-12-28",
        source="rest",
        client=client,
        now=_now("2026-12-28 12:00"),
    )
    assert report.written == 1440 + 720 and report.ok
    assert server.requests[0]["startTime"] == _ms("2026-12-27")


def test_masukan_tidak_sah_dilempar(tmp_path):
    with pytest.raises(ValueError, match="tidak didukung"):
        download_klines_range(tmp_path, "BTCUSDT", "1mo", "2026-01-01", "2026-01-31")


def test_papan_tugas_menolak_tugas_ganda_dan_mencatat_hasil():
    clock = iter(range(100, 200))
    board = JobBoard(now=lambda: float(next(clock)))
    job = board.key("btcusdt", "Futures", "1m")
    assert job == "BTCUSDT:futures:1m"
    assert board.get(job) is None
    assert board.start(job) is True
    assert board.start(job) is False
    board.progress(job, 1, 3, "bagian 2")
    status = board.get(job)
    assert status is not None and (status["state"], status["done"], status["total"]) == (RUNNING, 1, 3)
    board.finish(job, ok=True, message="beres")
    status = board.get(job)
    assert status is not None and (status["state"], status["ok"], status["message"]) == (DONE, True, "beres")
    assert status["finished_at"] is not None and status["done"] == 3
    board.progress(job, 0, 9, "terlambat")  # tidak mengubah tugas yang sudah selesai
    assert board.get(job)["message"] == "beres"
    assert board.start(job) is True


def test_tugas_latar_mencatat_kemajuan_dan_ringkasan(tmp_path):
    site = VisionSite()
    site.add_month("2026-01")
    board = JobBoard()
    job = board.key("BTCUSDT", "futures", "1h")
    board.start(job)
    seen = []
    original = board.progress
    board.progress = lambda j, d, t, m: (seen.append(m), original(j, d, t, m))  # type: ignore[method-assign]
    report = run_download_job(
        board,
        job,
        tmp_path,
        "BTCUSDT",
        "1h",
        "2026-01-01",
        "2026-01-31",
        period="monthly",
        session=FakeSession(handler=site),
        now=_now("2026-04-01"),
    )
    status = board.get(job)
    assert report is not None and status is not None
    assert (status["state"], status["ok"]) == (DONE, True)
    assert status["message"] == report.summary()
    assert seen[0] == "Mengunduh 2026-01-01 s.d. 2026-01-31 (bagian 1 dari 1)"


def test_tugas_latar_tidak_pernah_melempar(tmp_path):
    board = JobBoard()
    board.start("a")
    assert run_download_job(board, "a", tmp_path, "BTCUSDT", "1h", "2026-03-02", "2026-03-01") is None
    status = board.get("a")
    assert status is not None and status["state"] == FAILED and "lebih awal" in status["message"]

    board.start("b")
    session = FakeSession(handler=lambda url, params: FakeResponse(500))
    run_download_job(board, "b", tmp_path, "BTCUSDT", "1h", "2026-01-01", "2026-01-31", session=session)
    status = board.get("b")
    assert status is not None and status["state"] == FAILED and not status["ok"]


def test_papan_tugas_aman_dari_beberapa_thread():
    board = JobBoard()
    wins = []

    def worker():
        if board.start("x"):
            wins.append(1)

    threads = [threading.Thread(target=worker) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(wins) == 1


# ------------------------------------------------------------ validate_request
def test_validate_request_returns_the_job_key():
    from numora_quant._quant_core_calculation._1_data_n_research.io.sync_service import validate_request

    assert validate_request(" btcusdt ", "1m", "2026-01-01", "2026-01-31", "Futures", "daily") == "BTCUSDT:futures:1m"


@pytest.mark.parametrize(
    ("args", "needle"),
    [
        (("../x", "1m", "2026-01-01", "2026-01-02", "futures", "daily"), "Simbol"),
        (("BTC/USDT", "1m", "2026-01-01", "2026-01-02", "futures", "daily"), "Simbol"),
        (("BTCUSDT", "1m", "2026-01-01", "2026-01-02", "coin", "daily"), "Pasar"),
        (("BTCUSDT", "1mo", "2026-01-01", "2026-01-02", "futures", "daily"), "Timeframe"),
        (("BTCUSDT", "1m", "2026-02-01", "2026-01-01", "futures", "daily"), "lebih awal"),
        (("BTCUSDT", "1m", "2026-01-01", "2026-01-02", "futures", "weekly"), "period"),
    ],
)
def test_validate_request_rejects_bad_input(args, needle):
    from numora_quant._quant_core_calculation._1_data_n_research.io.sync_service import validate_request

    with pytest.raises(ValueError, match=needle):
        validate_request(*args)


# --- Transaksi (aggTrades) dan open interest lewat tombol yang sama ---


def test_validate_data_request_returns_job_key_per_data_type():
    assert validate_data_request(" btcusdt ", "aggTrades", "2024-03-01", "2024-03-02", "Spot", "daily") == (
        "BTCUSDT:spot:aggtrades"
    )
    assert validate_data_request("BTCUSDT", "openInterest", "2024-03-01", "2024-03-01", "futures", "monthly") == (
        "BTCUSDT:futures:metrics"
    )


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (("BTCUSDT", "klines", "2024-03-01", "2024-03-02", "futures", "daily"), "Jenis data"),
        (("../BTC", "aggTrades", "2024-03-01", "2024-03-02", "futures", "daily"), "Simbol"),
        (("BTC_USDT", "aggTrades", "2024-03-01", "2024-03-02", "futures", "daily"), "Simbol"),
        (("BTCUSDT", "aggTrades", "2024-03-01", "2024-03-02", "coinm", "daily"), "Pasar"),
        (("BTCUSDT", "aggTrades", "2024-03-05", "2024-03-02", "futures", "daily"), "lebih awal"),
        (("BTCUSDT", "aggTrades", "bukan tanggal", "2024-03-02", "futures", "daily"), "Tanggal"),
        (("BTCUSDT", "openInterest", "2024-03-01", "2024-03-02", "spot", "daily"), "hanya ada di futures"),
        (("BTCUSDT", "openInterest", "2026-04-30", "2026-05-01", "futures", "daily"), "holdout"),
        (("BTCUSDT", "openInterest", "2026-12-01", "2026-12-01", "futures", "monthly"), "holdout"),
    ],
)
def test_validate_data_request_rejects_with_readable_message(args, message):
    with pytest.raises(ValueError, match=message):
        validate_data_request(*args)


def test_open_interest_just_outside_holdout_is_accepted():
    assert validate_data_request("BTCUSDT", "openInterest", "2026-04-01", "2026-04-30", "futures", "daily")
    assert validate_data_request("BTCUSDT", "openInterest", "2026-12-26", "2026-12-30", "futures", "daily")
    # Transaksi tidak dikunci saat diunduh; pembacaannya yang dibatasi (`TradeDays`).
    assert validate_data_request("BTCUSDT", "aggTrades", "2026-06-01", "2026-06-02", "futures", "daily")


def test_run_trades_job_reports_written_and_unpublished_days(tmp_path):
    day = trade_fakes.T
    session = trade_fakes.server({day: trade_fakes.day_zip(day, trade_fakes.lines(day))})
    board = JobBoard()
    board.start("BTCUSDT:futures:aggtrades")
    report = run_trades_job(
        board, "BTCUSDT:futures:aggtrades", tmp_path, "BTCUSDT", "2024-03-01", "2024-03-02",
        session=session, sleep=lambda s: None,
    )  # fmt: skip
    assert report is not None and report["written"] == 1 and report["missing"] == ["2024-03-02"]
    status = board.get("BTCUSDT:futures:aggtrades")
    assert status["state"] == DONE and status["ok"] is False  # ada hari yang belum terbit: peringatan
    assert "1 hari ditulis (4 transaksi)" in status["message"] and "1 hari belum terbit" in status["message"]

    board.start("BTCUSDT:futures:aggtrades")
    run_trades_job(
        board, "BTCUSDT:futures:aggtrades", tmp_path, "BTCUSDT", "2024-03-01", "2024-03-01",
        session=trade_fakes.server({}), sleep=lambda s: None,
    )  # fmt: skip
    status = board.get("BTCUSDT:futures:aggtrades")
    assert status["state"] == DONE and status["ok"] is True and "1 hari sudah ada" in status["message"]


def test_run_trades_job_marks_failure_instead_of_raising(tmp_path):
    day = trade_fakes.T
    session = trade_fakes.server({day: trade_fakes.day_zip(day, trade_fakes.lines(day))}, bad_checksum=True)
    board = JobBoard()
    board.start("job")
    run_trades_job(board, "job", tmp_path, "BTCUSDT", "2024-03-01", "2024-03-01", session=session, sleep=lambda s: None)
    status = board.get("job")
    assert status["state"] == FAILED and "1 hari gagal" in status["message"]

    board.start("job")
    assert run_trades_job(board, "job", tmp_path, "BTCUSDT", "2024-03-01", "2024-03-01", derivative="coinm") is None
    assert board.get("job")["state"] == FAILED


def test_run_metrics_job_writes_days_and_never_opens_holdout(tmp_path):
    day = oi_fakes.T
    lines = [oi_fakes.line(day + i * oi_fakes.STEP, 1000 + i) for i in range(oi_fakes.ms.ROWS_PER_DAY)]
    session = oi_fakes.server({day: oi_fakes.day_zip(day, lines)})
    board = JobBoard()
    board.start("BTCUSDT:futures:metrics")
    report = run_metrics_job(
        board, "BTCUSDT:futures:metrics", tmp_path, "BTCUSDT", "2024-01-01", "2024-01-02",
        session=session, sleep=lambda s: None, workers=1,
    )  # fmt: skip
    assert report is not None and report["written"] == 1 and report["missing"] == ["2024-01-02"]
    status = board.get("BTCUSDT:futures:metrics")
    assert status["state"] == DONE and status["ok"] is False
    assert "1 hari ditulis" in status["message"] and "1 hari tanpa arsip" in status["message"]

    board.start("BTCUSDT:futures:metrics")
    assert (
        run_metrics_job(
            board,
            "BTCUSDT:futures:metrics",
            tmp_path,
            "BTCUSDT",
            "2026-05-01",
            "2026-05-02",
            session=oi_fakes.server({}),
            sleep=lambda s: None,
        )  # fmt: skip
        is None
    )
    status = board.get("BTCUSDT:futures:metrics")
    assert status["state"] == FAILED and "HoldoutError" in status["message"]
    assert not list((tmp_path / "BTCUSDT" / "futures" / "metrics").glob("2026-*.parquet"))


# --- Gamma opsi, funding, dan tombol "Unduh semua" ---


def test_gamma_and_funding_requests_get_their_own_job_keys():
    assert validate_data_request("btcusdt", "optionGex", "2023-06-01", "2023-06-02", "futures", "daily") == (
        "BTCUSDT:option:gex"
    )
    assert validate_data_request("BTCUSDT", "funding", "2024-01-01", "2024-03-01", "futures", "monthly") == (
        "BTCUSDT:futures:funding"
    )
    # "Unduh semua" tidak memakai isian tanggal, jadi isian kosong pun sah.
    assert validate_data_request("BTCUSDT", "funding", "", "", "futures", FULL) == "BTCUSDT:futures:funding"
    assert validate_data_request("BTCUSDT", "openInterest", "", "", "futures", FULL) == "BTCUSDT:futures:metrics"


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (("BTCUSDT", "optionGex", "2024-01-01", "2024-01-05", "futures", "daily"), "Arsip opsi Binance"),
        (("BTCUSDT", "optionGex", "2023-06-01", "2023-06-02", "spot", "daily"), "hanya ada di futures"),
        (("BTCUSDT", "funding", "2026-04-30", "2026-05-01", "futures", "daily"), "holdout"),
        (("BTCUSDT", "funding", "2026-12-25", "2026-12-27", "futures", "daily"), "holdout"),
        (("BTCUSDT", "funding", "2024-01-01", "2024-01-02", "spot", "daily"), "hanya ada di futures"),
        (("BTCUSDT", "aggTrades", "", "", "futures", FULL), "Unduh semua hanya"),
        (("BTCUSDT", "funding", "", "2024-01-02", "futures", "daily"), "Tanggal"),
    ],
)
def test_gamma_and_funding_requests_are_refused_with_a_readable_message(args, message):
    with pytest.raises(ValueError, match=message):
        validate_data_request(*args)


def test_download_all_spans_stop_before_the_holdout_and_resume_after_it():
    def day(text):
        return int(pd.Timestamp(text).value // 1_000_000)

    now = day("2027-01-01") + 3_600_000  # 1 Jan 2027 01.00 UTC: hari terakhir yang terbit = 31 Des 2026
    assert data_spans("openInterest", "", "", FULL, now_ms=now) == [
        (day("2020-09-01"), day("2026-05-01")),
        (day("2026-12-26"), day("2027-01-01")),
    ]
    assert data_spans("funding", "", "", FULL, now_ms=now)[0] == (day("2020-01-01"), day("2026-05-01"))
    # Arsip opsi berhenti 23 Okt 2023, jadi "semua" tidak pernah sampai ke holdout.
    assert data_spans("optionGex", "", "", FULL, now_ms=now) == [(day("2023-05-18"), day("2023-10-24"))]
    # Sebelum holdout dimulai hanya ada satu rentang; di tengah holdout rentang kedua belum ada.
    assert data_spans("funding", "", "", FULL, now_ms=day("2024-03-11")) == [(day("2020-01-01"), day("2024-03-11"))]
    assert data_spans("funding", "", "", FULL, now_ms=day("2026-08-01")) == [(day("2020-01-01"), day("2026-05-01"))]
    # Rentang isian untuk gamma opsi dipotong ke masa arsip.
    assert data_spans("optionGex", "2023-01-01", "2023-05-19", "daily") == [(day("2023-05-18"), day("2023-05-20"))]
    with pytest.raises(ValueError, match="Jenis data"):
        data_spans("aggTrades", "2024-01-01", "2024-01-02", "daily")


def test_run_option_job_writes_days_and_a_day_without_archive_is_not_a_failure(tmp_path):
    day = option_fakes.T  # 1 Jun 2023
    session = option_fakes.server({day: option_fakes.day_zip(day, option_fakes.chain(day))})
    board = JobBoard()
    board.start("BTCUSDT:option:gex")
    report = run_option_job(
        board, "BTCUSDT:option:gex", tmp_path, "BTCUSDT", "2023-06-01", "2023-06-02",
        session=session, sleep=lambda s: None, workers=1,
    )  # fmt: skip
    assert report is not None and report["written"] == 1 and report["missing"] == ["2023-06-02"]
    status = board.get("BTCUSDT:option:gex")
    assert status["state"] == DONE and status["ok"] is True
    assert "1 hari ditulis" in status["message"] and "1 hari tanpa arsip di Binance" in status["message"]
    assert (tmp_path / "BTCUSDT" / "option" / "eoh" / "2023-06-01.parquet").is_file()

    board.start("BTCUSDT:option:gex")
    assert run_option_job(board, "BTCUSDT:option:gex", tmp_path, "BTCUSDT", "2024-01-01", "2024-01-02") is None
    status = board.get("BTCUSDT:option:gex")
    assert status["state"] == FAILED and "Arsip opsi Binance" in status["message"]


def _funding_month(stamp, count):
    """Arsip bulanan funding tiruan: `count` kejadian tiap 8 jam mulai `stamp`, beserta checksum-nya."""
    rows = [[stamp + i * 8 * 3_600_000, 8, "0.0001"] for i in range(count)]
    content = kline_zip(rows, name=f"BTCUSDT-fundingRate-{pd.Timestamp(stamp, unit='ms'):%Y-%m}.csv")
    return [FakeResponse(content=content), FakeResponse(text=checksum_text(content))]


def test_run_funding_job_downloads_month_by_month_and_never_opens_holdout(tmp_path):
    jan, feb = int(pd.Timestamp("2024-01-01").value // 1_000_000), int(pd.Timestamp("2024-02-01").value // 1_000_000)
    session = FakeSession([*_funding_month(jan, 93), *_funding_month(feb, 3)])
    board = JobBoard()
    board.start("BTCUSDT:futures:funding")
    report = run_funding_job(
        board, "BTCUSDT:futures:funding", tmp_path, "BTCUSDT", "2024-01-31", "2024-02-01",
        session=session, sleep=lambda s: None,
    )  # fmt: skip
    # 31 Jan punya 3 kejadian, 1 Feb punya 3: dua bulan, dua arsip, tidak ada lubang.
    assert report == {"events": 6, "gaps": 0, "errors": []}
    status = board.get("BTCUSDT:futures:funding")
    assert status["state"] == DONE and status["ok"] is True and "6 kejadian funding ditulis" in status["message"]
    assert [url.rsplit("-", 2)[-2:] for url, _ in session.calls if url.endswith(".zip")] == [
        ["2024", "01.zip"],
        ["2024", "02.zip"],
    ]
    folder = tmp_path / "BTCUSDT" / "futures" / "funding"
    assert sorted(path.name for path in folder.iterdir()) == ["funding.parquet"]
    assert len(pd.read_parquet(folder / "funding.parquet")) == 6

    board.start("BTCUSDT:futures:funding")
    empty = FakeSession([])
    assert run_funding_job(
        board, "BTCUSDT:futures:funding", tmp_path, "BTCUSDT", "2026-04-30", "2026-05-01", session=empty
    ) is None  # fmt: skip
    status = board.get("BTCUSDT:futures:funding")
    assert status["state"] == FAILED and "holdout" in status["message"] and not empty.calls
    assert sorted(path.name for path in folder.iterdir()) == ["funding.parquet"]


def test_run_funding_job_reports_a_failed_month_instead_of_raising(tmp_path):
    board = JobBoard()
    board.start("BTCUSDT:futures:funding")
    session = FakeSession([FakeResponse(status=500)])
    report = run_funding_job(
        board, "BTCUSDT:futures:funding", tmp_path, "BTCUSDT", "2024-01-01", "2024-01-02",
        session=session, sleep=lambda s: None,
    )  # fmt: skip
    assert report is not None and report["events"] == 0 and len(report["errors"]) == 1
    status = board.get("BTCUSDT:futures:funding")
    assert status["state"] == FAILED and "1 rentang gagal" in status["message"]
