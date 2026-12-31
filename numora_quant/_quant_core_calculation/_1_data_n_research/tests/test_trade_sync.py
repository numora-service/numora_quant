"""Unduhan transaksi (aggTrades) dengan ZIP buatan, tanpa akses jaringan. Bukan uji strategi."""

from __future__ import annotations

import io
import zipfile

import pandas as pd
import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io import trade_sync as ts
from numora_quant._quant_core_calculation._1_data_n_research.io.base import DataSourceError
from numora_quant._quant_core_calculation._1_data_n_research.io.trade_store import (
    TradeDays,
    clear_cache,
    compact_day,
    day_path,
)
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.holdout import utc_ms

from ._binance_fakes import FakeResponse, FakeSession, checksum_text

DAY = ts.DAY_MS
T = utc_ms(2024, 3, 1)
SYMBOL = "BTCUSDT"
HEADER = "agg_trade_id,price,quantity,first_trade_id,last_trade_id,transact_time,is_buyer_maker"


def lines(day_ms, count=4, scale=1):
    """`count` transaksi di hari itu; `scale` 1000 meniru cap waktu mikrodetik arsip spot."""

    def one(i):
        stamp = (day_ms + i * 60_000 + 7) * scale
        return f"{100 + i},{50000 + i}.5,0.{i + 1},{900 + i},{900 + i},{stamp},{'true' if i % 2 else 'false'}"

    return [one(i) for i in range(count)]


def day_zip(day_ms, rows, market="futures"):
    name = f"{SYMBOL}-aggTrades-{pd.Timestamp(day_ms, unit='ms'):%Y-%m-%d}.csv"
    body = "\n".join([HEADER, *rows] if market == "futures" else [row + ",true" for row in rows]) + "\n"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(name, body)
    return buffer.getvalue()


def server(files, bad_checksum=False):
    """Sesi tiruan: `files` memetakan awal hari (ms) ke isi ZIP; hari lain dijawab 404."""
    by_name = {f"{SYMBOL}-aggTrades-{pd.Timestamp(day, unit='ms'):%Y-%m-%d}.zip": data for day, data in files.items()}
    seen = []

    def handler(url, params):
        seen.append(url)
        name = url.rsplit("/", 1)[-1]
        if name.endswith(".CHECKSUM"):
            content = by_name[name.removesuffix(".CHECKSUM")]
            return FakeResponse(text="salah" if bad_checksum else checksum_text(content))
        if name not in by_name:
            return FakeResponse(status=404)
        return FakeResponse(content=by_name[name])

    session = FakeSession(handler=handler)
    session.seen = seen
    return session


def sync(tmp_path, session, start=T, days=1, **kwargs):
    return ts.sync_trades(
        tmp_path, SYMBOL, "futures", start, start + days * DAY, session=session, sleep=lambda s: None, **kwargs
    )


def test_url_follows_binance_vision_layout():
    assert ts.trades_url("btcusdt", "futures", T).endswith(
        "/futures/um/daily/aggTrades/BTCUSDT/BTCUSDT-aggTrades-2024-03-01.zip"
    )
    assert "/spot/daily/aggTrades/BTCUSDT/" in ts.trades_url(SYMBOL, "spot", T)
    with pytest.raises(ValueError, match="Pasar"):
        ts.trades_url(SYMBOL, "coinm", T)


def test_parse_keeps_file_shape_of_old_downloader():
    with zipfile.ZipFile(io.BytesIO(day_zip(T, lines(T)))) as archive:
        frame = ts.parse_trades(archive.read(archive.namelist()[0]), T)
    assert tuple(frame.columns) == ts.FILE_COLUMNS
    assert len(frame) == 4
    assert frame["transact_time"].tolist() == [T + i * 60_000 + 7 for i in range(4)]
    assert frame["is_buyer_maker"].tolist() == ["false", "true", "false", "true"]
    assert frame["price"].dtype == "float64" and frame["quantity"].iloc[0] == pytest.approx(0.1)
    assert str(frame["datetime"].dt.tz) == "Asia/Makassar" and frame["datetime"].dt.unit == "ms"
    assert frame["datetime"].iloc[0] == pd.Timestamp(T + 7, unit="ms", tz="UTC")


def test_parse_spot_archive_without_header_and_microseconds():
    with zipfile.ZipFile(io.BytesIO(day_zip(T, lines(T, scale=1000), market="spot"))) as archive:
        frame = ts.parse_trades(archive.read(archive.namelist()[0]), T)
    assert tuple(frame.columns) == ts.FILE_COLUMNS
    assert frame["transact_time"].tolist() == [T + i * 60_000 + 7 for i in range(4)]


def test_parse_rejects_other_day_and_empty_archive():
    with pytest.raises(DataSourceError, match="di luar hari"):
        ts.parse_trades(("\n".join([HEADER, *lines(T + DAY)]) + "\n").encode(), T)
    with pytest.raises(DataSourceError, match="tidak berisi"):
        ts.parse_trades((HEADER + "\n").encode(), T)
    with pytest.raises(DataSourceError, match="kolom"):
        ts.parse_trades(b"1,2,3\n", T)


def test_sync_writes_days_skips_existing_and_reports_missing(tmp_path):
    session = server({T: day_zip(T, lines(T)), T + DAY: day_zip(T + DAY, lines(T + DAY, count=6))})
    calls = []
    report = sync(tmp_path, session, days=3, progress=lambda done, total, label: calls.append((done, total, label)))
    assert report == {"written": 2, "skipped": 0, "rows": 10, "missing": ["2024-03-03"], "errors": []}
    assert calls[0] == (0, 3, "2024-03-01") and calls[-1] == (3, 3, "selesai")
    assert day_path(tmp_path, SYMBOL, "futures", T).exists()
    assert not day_path(tmp_path, SYMBOL, "futures", T + 2 * DAY).exists()

    again = server({T: day_zip(T, lines(T))})
    report = sync(tmp_path, again, days=2)
    assert report["written"] == 0 and report["skipped"] == 2
    assert again.seen == []  # hari yang sudah ada tidak diunduh lagi

    report = sync(tmp_path, server({T: day_zip(T, lines(T, count=2))}), refresh=True)
    assert report["written"] == 1 and report["rows"] == 2
    assert len(pd.read_parquet(day_path(tmp_path, SYMBOL, "futures", T))) == 2


def test_sync_keeps_going_after_bad_checksum_and_writes_nothing_for_it(tmp_path):
    report = sync(tmp_path, server({T: day_zip(T, lines(T))}, bad_checksum=True))
    assert report["written"] == 0 and len(report["errors"]) == 1
    assert report["errors"][0].startswith("2024-03-01: ")
    assert not day_path(tmp_path, SYMBOL, "futures", T).exists()


def test_sync_rejects_bad_requests(tmp_path):
    with pytest.raises(ValueError, match="Simbol"):
        ts.sync_trades(tmp_path, "../x", "futures", T, T + DAY)
    with pytest.raises(ValueError, match="Pasar"):
        ts.sync_trades(tmp_path, SYMBOL, "coinm", T, T + DAY)
    with pytest.raises(ValueError, match="00.00 UTC"):
        ts.sync_trades(tmp_path, SYMBOL, "futures", T + 1, T + DAY)
    with pytest.raises(ValueError, match="00.00 UTC"):
        ts.sync_trades(tmp_path, SYMBOL, "futures", T + DAY, T)


def test_downloaded_file_is_readable_by_trade_store(tmp_path):
    """Berkas hasil unduhan baru harus terbaca lewat jalur yang dipakai Footprint dan Volume Profile."""
    clear_cache()
    sync(tmp_path, server({T: day_zip(T, lines(T))}))
    compact = compact_day(day_path(tmp_path, SYMBOL, "futures", T))
    assert len(compact) == 4
    assert compact["quantity"].sum() == pytest.approx(0.1 + 0.2 + 0.3 + 0.4)
    assert compact["is_buyer_maker"].astype(str).tolist() == ["false", "true", "false", "true"]
    days = TradeDays(tmp_path, SYMBOL, "futures", T, T + DAY)
    assert days.available(T, T + DAY)
    clear_cache()
