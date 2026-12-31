"""Arsip open interest futures dengan ZIP buatan, tanpa akses jaringan. Bukan uji strategi."""

from __future__ import annotations

import io
import zipfile

import numpy as np
import pandas as pd
import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io import metrics_store as ms
from numora_quant._quant_core_calculation._1_data_n_research.io.base import DataSourceError
from numora_quant._quant_core_calculation._1_data_n_research.io.binance_vision import ChecksumError
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.holdout import (
    PROJECT_HOLDOUT,
    HoldoutError,
    utc_ms,
)
from scripts.sync_open_interest import main

from ._binance_fakes import FakeResponse, FakeSession, checksum_text

T = utc_ms(2024, 1, 1)
DAY = ms.DAY_MS
STEP = ms.STEP_MS
SYMBOL = "BTCUSDT"
HEADER = ",".join(ms._CSV)


def line(stamp_ms, amount, symbol=SYMBOL):
    stamp = pd.Timestamp(stamp_ms, unit="ms").strftime("%Y-%m-%d %H:%M:%S")
    return f"{stamp},{symbol},{amount:.8f},{amount * 40000:.8f},1.5,1.2,1.4,0.9"


def csv(lines):
    return ("\n".join([HEADER, *lines]) + "\n").encode()


def day_zip(day_ms, lines):
    name = f"{SYMBOL}-metrics-{pd.Timestamp(day_ms, unit='ms'):%Y-%m-%d}.csv"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(name, csv(lines).decode())
    return buffer.getvalue()


def server(files, bad_checksum=False):
    """Sesi tiruan: `files` memetakan awal hari (ms) ke isi ZIP; hari lain dijawab 404."""
    by_name = {f"{SYMBOL}-metrics-{pd.Timestamp(day, unit='ms'):%Y-%m-%d}.zip": data for day, data in files.items()}

    def handler(url, params):
        name = url.rsplit("/", 1)[-1]
        if name.endswith(".CHECKSUM"):
            content = by_name[name.removesuffix(".CHECKSUM")]
            return FakeResponse(text="salah" if bad_checksum else checksum_text(content))
        if name not in by_name:
            return FakeResponse(status=404)
        return FakeResponse(content=by_name[name])

    return FakeSession(handler=handler)


def full_day(day_ms, base=1000.0):
    return [line(day_ms + i * STEP, base + i) for i in range(ms.ROWS_PER_DAY)]


def test_parse_sorts_drops_duplicates_and_leaves_holes_empty():
    rows = [line(T + 2 * STEP, 30), line(T, 10), line(T, 10), line(T + 4 * STEP, 50)]  # acak, ganda, 2 potret hilang
    frame = ms.parse_metrics(csv(rows), SYMBOL, T)
    assert list(frame.columns) == list(ms.COLUMNS)
    assert frame[ms.TIME].tolist() == [T, T + 2 * STEP, T + 4 * STEP]
    assert frame[ms.OPEN_INTEREST].tolist() == [10.0, 30.0, 50.0]
    assert frame[ms.OPEN_INTEREST_VALUE].iloc[0] == 400_000.0 and str(frame[ms.TIME].dtype) == "int64"
    # Bursa mencatat nol saat gangguan (berkas asli 22 Mei 2021): disimpan kosong, bukan nol.
    zero = "2024-01-01 00:05:00,BTCUSDT,0E-8,0E-8,,,,0.8"
    outage = ms.parse_metrics(csv([line(T, 10), zero, line(T + 2 * STEP, -1)]), SYMBOL, T)
    assert outage[ms.OPEN_INTEREST].isna().tolist() == [False, True, True]
    assert outage[ms.OPEN_INTEREST_VALUE].isna().tolist() == [False, True, True]
    assert outage["sum_taker_long_short_vol_ratio"].iloc[1] == 0.8 and np.isnan(outage[ms.RATIOS[0]].iloc[1])
    assert ms.metrics_summary(outage)["potret_tanpa_open_interest"] == 2
    for bad in (
        [line(T + DAY, 10)],  # waktu di luar hari itu
        [line(T, 10, symbol="ETHUSDT")],  # simbol lain
        ["bukan waktu,BTCUSDT,1,1,1,1,1,1"],
    ):
        with pytest.raises(DataSourceError):
            ms.parse_metrics(csv(bad), SYMBOL, T)
    with pytest.raises(DataSourceError, match="Kolom arsip"):
        ms.parse_metrics(b"create_time,symbol,oi\n2024-01-01 00:00:00,BTCUSDT,1\n", SYMBOL, T)


def test_sync_writes_one_file_per_day_skips_what_exists_and_reports_missing_and_short_days(tmp_path):
    files = {T: day_zip(T, full_day(T)), T + 2 * DAY: day_zip(T + 2 * DAY, full_day(T + 2 * DAY)[:100])}
    session = server(files)
    seen = []
    report = ms.sync_metrics(
        tmp_path, SYMBOL, T, T + 3 * DAY, session=session, sleep=lambda _: None, progress=lambda a, b: seen.append(a)
    )
    assert report == {
        "written": 2,
        "skipped": 0,
        "rows": 388,
        "missing": ["2024-01-02"],
        "short": [["2024-01-03", 100]],
    }
    assert seen == [1, 2, 3]
    folder = ms.metrics_folder(tmp_path, SYMBOL)
    assert folder == tmp_path / SYMBOL / "futures" / "metrics"
    assert sorted(path.name for path in folder.iterdir()) == ["2024-01-01.parquet", "2024-01-03.parquet"]
    assert any(
        url.endswith("/futures/um/daily/metrics/BTCUSDT/BTCUSDT-metrics-2024-01-01.zip") for url, _ in session.calls
    )

    again = server(files)
    report = ms.sync_metrics(tmp_path, SYMBOL, T, T + 3 * DAY, session=again, sleep=lambda _: None, workers=1)
    assert (report["written"], report["skipped"], report["missing"]) == (0, 2, ["2024-01-02"])
    assert all("2024-01-02" in url for url, _ in again.calls)  # hanya hari yang belum ada yang diminta lagi
    report = ms.sync_metrics(tmp_path, SYMBOL, T, T + DAY, session=server(files), sleep=lambda _: None, refresh=True)
    assert (report["written"], report["skipped"]) == (1, 0)

    frame = ms.read_metrics(tmp_path, SYMBOL, T, T + 3 * DAY)
    assert len(frame) == 388 and frame[ms.TIME].is_monotonic_increasing
    assert ms.read_metrics(tmp_path, SYMBOL, T + DAY, T + 2 * DAY).empty  # hari tanpa berkas: kosong, bukan galat
    summary = ms.metrics_summary(frame)
    assert (summary["potret"], summary["hari"]) == (388, 2)
    assert summary["potret_hilang_di_hari_yang_ada"] == 188 and summary["hari_tanpa_berkas_di_tengah"] == 1
    assert ms.metrics_summary(ms.read_metrics(tmp_path, SYMBOL, T + DAY, T + 2 * DAY)) == {"potret": 0}


def test_bad_checksum_or_broken_archive_writes_nothing(tmp_path):
    files = {T: day_zip(T, full_day(T))}
    with pytest.raises(ChecksumError):
        ms.sync_metrics(tmp_path, SYMBOL, T, T + DAY, session=server(files, bad_checksum=True), sleep=lambda _: None)
    with pytest.raises(DataSourceError, match="rusak"):
        ms.sync_metrics(tmp_path, SYMBOL, T, T + DAY, session=server({T: b"bukan zip"}), sleep=lambda _: None)
    with pytest.raises(DataSourceError, match="HTTP 500"):
        session = FakeSession(handler=lambda url, params: FakeResponse(status=500))
        ms.sync_metrics(tmp_path, SYMBOL, T, T + DAY, session=session, sleep=lambda _: None)
    assert not list(tmp_path.rglob("*.parquet"))


def test_holdout_and_bad_ranges_are_refused_before_any_io(tmp_path):
    session = FakeSession()
    lo = PROJECT_HOLDOUT.start_ms - DAY
    with pytest.raises(HoldoutError):
        ms.sync_metrics(tmp_path, SYMBOL, lo, lo + 2 * DAY, session=session)
    with pytest.raises(HoldoutError):
        ms.read_metrics(tmp_path, SYMBOL, lo, lo + 2 * DAY)
    for start, end in ((T + 1, T + DAY), (T + DAY, T), (T, T + DAY + 5)):
        with pytest.raises(ValueError, match="00.00 UTC"):
            ms.sync_metrics(tmp_path, SYMBOL, start, end, session=session)
    with pytest.raises(ValueError, match="Simbol"):
        ms.read_metrics(tmp_path, "../x", T, T + DAY)
    with pytest.raises(ValueError, match="bersamaan"):
        ms.sync_metrics(tmp_path, SYMBOL, T, T + DAY, session=session, workers=0)
    assert session.calls == [] and not list(tmp_path.rglob("*.parquet"))


def test_align_gives_each_candle_the_last_snapshot_before_its_close_and_never_a_later_one():
    stamps = [T, T + STEP, T + 2 * STEP, T + 5 * STEP]  # potret ke-3 dan ke-4 hilang
    metrics = pd.DataFrame({ms.TIME: stamps, **{name: [1.0, 2.0, 3.0, 6.0] for name in ms.VALUES}})
    quarter = 3 * STEP
    out = ms.align(metrics, [T - quarter, T, T + quarter, T + 2 * quarter], quarter)
    # Candle sebelum arsip: kosong. 00.00: potret 00.10. 00.15: hanya potret 00.25. 00.30: tidak ada potret.
    assert np.isnan(out[ms.OPEN_INTEREST].iloc[0]) and np.isnan(out[ms.OPEN_INTEREST].iloc[3])
    assert out[ms.OPEN_INTEREST].iloc[1:3].tolist() == [3.0, 6.0]
    assert list(out.columns) == list(ms.VALUES)

    minute = 60_000
    opens = [T + i * minute for i in range(20)]
    small = ms.align(metrics, opens, minute)[ms.OPEN_INTEREST]
    assert small.iloc[:5].tolist() == [1.0] * 5 and small.iloc[5:10].tolist() == [2.0] * 5
    assert small.iloc[10:15].tolist() == [3.0] * 5 and small.iloc[15:].isna().all()  # lubang tidak ditambal

    # Tanpa look-ahead: mengubah potret sesudah candle tutup tidak mengubah nilai candle itu.
    changed = metrics.copy()
    changed.loc[changed[ms.TIME] >= T + 2 * STEP, list(ms.VALUES)] = 99.0
    before = ms.align(metrics, opens[:10], minute)
    pd.testing.assert_frame_equal(before, ms.align(changed, opens[:10], minute))
    assert ms.align(ms._empty(), opens[:3], minute).isna().all().all()
    with pytest.raises(ValueError):
        ms.align(metrics, opens, 0)


def test_script_defaults_stop_before_the_holdout(monkeypatch, tmp_path, capsys):
    calls = []

    def fake_sync(folder, symbol, lo, hi, **kwargs):
        calls.append((lo, hi, kwargs["permit"], kwargs["refresh"]))
        return {"written": 1, "skipped": 0, "rows": 288, "missing": [], "short": []}

    frame = pd.DataFrame({ms.TIME: [T], **{name: [1.0] for name in ms.VALUES}})
    monkeypatch.setattr("scripts.sync_open_interest.sync_metrics", fake_sync)
    monkeypatch.setattr("scripts.sync_open_interest.read_metrics", lambda *a, **k: frame)
    assert main(["--data-dir", str(tmp_path)]) == 0
    assert calls == [(ms.ARCHIVE_START_MS, PROJECT_HOLDOUT.start_ms, None, False)]
    assert '"potret": 1' in capsys.readouterr().out
    monkeypatch.setattr("scripts.sync_open_interest.read_metrics", lambda *a, **k: ms._empty())
    assert main(["--data-dir", str(tmp_path), "--refresh"]) == 1 and calls[-1][3] is True
    with pytest.raises(SystemExit):
        main(["--end", "2026-05-01"])
    with pytest.raises(SystemExit):
        main(["--start", "2024-01-02", "--end", "2024-01-01"])
    assert len(calls) == 2
