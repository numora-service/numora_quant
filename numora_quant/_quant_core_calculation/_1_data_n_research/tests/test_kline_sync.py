"""Tes sinkronisasi candle ke parquet store. Sumber data ditiru; tidak ada jaringan."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq
import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io.binance_client import BinanceRestClient
from numora_quant._quant_core_calculation._1_data_n_research.io.kline_store import (
    STORE_COLUMNS,
    kline_folder,
    last_open_time_ms,
    open_time_ms,
    read_klines,
    rows_to_frame,
    write_klines,
)
from numora_quant._quant_core_calculation._1_data_n_research.io.kline_sync import quality_report_path, sync_klines
from numora_quant._quant_core_calculation._1_data_n_research.io.parquet_store import ParquetStore
from numora_quant._quant_core_calculation._1_data_n_research.normalize.data_quality import DataQualityError

from ._binance_fakes import MINUTE, T0, FakeResponse, FakeSession, KlineServer, checksum_text, kline_zip, klines

DAY = 1440 * MINUTE
REAL_FILE = Path(__file__).resolve().parents[1] / "_offline_data" / "BTCUSDT" / "futures" / "1m" / "2026-04-30.parquet"


def _client(rows):
    server = KlineServer(rows)
    return BinanceRestClient("futures", session=FakeSession(handler=server), sleep=lambda s: None), server


def _iso(ms):
    return pd.Timestamp(ms, unit="ms", tz="UTC")


def test_sinkronisasi_pertama_wajib_start(tmp_path):
    client, _ = _client([])
    with pytest.raises(ValueError, match="start"):
        sync_klines(tmp_path, "BTCUSDT", "1m", client=client, now=lambda: (T0 + DAY) / 1000)


def test_menulis_file_harian_utc_dengan_format_store(tmp_path):
    rows = klines(T0 - 5 * MINUTE, 10)  # 5 candle di 25 Des, 5 candle di 26 Des (UTC)
    client, _ = _client(rows)
    result = sync_klines(
        tmp_path, "btcusdt", "1m", start=_iso(T0 - 5 * MINUTE), client=client, now=lambda: (T0 + DAY) / 1000
    )
    assert result.written == 10 and result.dropped_open == 0
    assert sorted(p.name for p in result.files) == ["2026-12-25.parquet", "2026-12-26.parquet"]
    folder = kline_folder(tmp_path, "BTCUSDT", "futures", "1m")
    day = pd.read_parquet(folder / "2026-12-26.parquet")
    assert list(day.columns) == STORE_COLUMNS
    assert str(day["datetime"].dt.tz) == "Asia/Makassar"
    assert day["datetime"].iloc[0] == pd.Timestamp("2026-12-26 08:00", tz="Asia/Makassar")
    assert len(day) == 5
    assert not list(folder.glob("*.tmp"))


@pytest.mark.skipif(not REAL_FILE.exists(), reason="file contoh yang terlacak git tidak ada")
def test_skema_file_sama_dengan_file_yang_ditulis_pengunduh_lama(tmp_path):
    client, _ = _client(klines(T0, 3))
    result = sync_klines(tmp_path, "BTCUSDT", "1m", start=_iso(T0), client=client, now=lambda: (T0 + DAY) / 1000)
    ours = pq.read_schema(result.files[0])
    theirs = pq.read_schema(REAL_FILE)
    assert ours.names == theirs.names
    for name in theirs.names:
        if name == "datetime":
            assert ours.field(name).type.tz == theirs.field(name).type.tz == "Asia/Makassar"
        else:
            assert ours.field(name).type == theirs.field(name).type, name


def test_file_terbaca_parquet_store_yang_dipakai_aplikasi(tmp_path):
    client, _ = _client(klines(T0, 30))
    sync_klines(tmp_path, "BTCUSDT", "1m", start=_iso(T0), client=client, now=lambda: (T0 + DAY) / 1000)
    df = ParquetStore(data_dir=tmp_path).read_range(
        "BTCUSDT", "1m", _iso(T0), _iso(T0 + 29 * MINUTE), derivative="futures"
    )
    assert len(df) == 30
    assert df["datetime"].iloc[0] == _iso(T0)
    assert {"open", "high", "low", "close", "volume", "taker_buy_base_asset_volume"} <= set(df.columns)


def test_candle_yang_belum_tutup_tidak_disimpan(tmp_path):
    rows = klines(T0, 10)
    client, _ = _client(rows)
    now = (T0 + 9 * MINUTE + 30_000) / 1000  # candle ke-10 baru berjalan 30 detik
    result = sync_klines(tmp_path, "BTCUSDT", "1m", start=_iso(T0), client=client, now=lambda: now)
    assert (result.downloaded, result.dropped_open, result.written) == (10, 1, 9)
    assert last_open_time_ms(tmp_path, "BTCUSDT", "1m") == T0 + 8 * MINUTE
    assert result.quality is not None and result.quality.ok and result.quality.rows == 9


def test_inkremental_hanya_meminta_candle_setelah_yang_terakhir(tmp_path):
    rows = klines(T0, 20)
    client, server = _client(rows)
    sync_klines(tmp_path, "BTCUSDT", "1m", start=_iso(T0), client=client, now=lambda: (T0 + 10 * MINUTE) / 1000)
    assert last_open_time_ms(tmp_path, "BTCUSDT", "1m") == T0 + 9 * MINUTE

    server.requests.clear()
    result = sync_klines(tmp_path, "BTCUSDT", "1m", client=client, now=lambda: (T0 + 20 * MINUTE) / 1000)
    assert server.requests[0]["startTime"] == T0 + 10 * MINUTE
    assert result.last_before_ms == T0 + 9 * MINUTE and result.written == 10
    stored = read_klines(tmp_path, "BTCUSDT", "1m", _iso(T0), _iso(T0 + DAY))
    assert list(open_time_ms(stored)) == [T0 + i * MINUTE for i in range(20)]


def test_sudah_mutakhir_tidak_mengirim_permintaan(tmp_path):
    client, server = _client(klines(T0, 10))
    sync_klines(tmp_path, "BTCUSDT", "1m", start=_iso(T0), client=client, now=lambda: (T0 + 10 * MINUTE) / 1000)
    server.requests.clear()
    result = sync_klines(tmp_path, "BTCUSDT", "1m", client=client, now=lambda: (T0 + 10 * MINUTE - 1) / 1000)
    assert result.up_to_date and result.written == 0 and server.requests == []
    assert "mutakhir" in result.summary()


def test_dijalankan_dua_kali_hasilnya_sama(tmp_path):
    client, _ = _client(klines(T0, 50))
    kwargs = dict(start=_iso(T0), client=client, now=lambda: (T0 + DAY) / 1000)
    sync_klines(tmp_path, "BTCUSDT", "1m", **kwargs)
    first = read_klines(tmp_path, "BTCUSDT", "1m", _iso(T0), _iso(T0 + DAY))
    result = sync_klines(tmp_path, "BTCUSDT", "1m", **kwargs)
    second = read_klines(tmp_path, "BTCUSDT", "1m", _iso(T0), _iso(T0 + DAY))
    pd.testing.assert_frame_equal(first, second)
    assert len(second) == 50 and result.quality is not None and result.quality.duplicates == 0


def test_candle_dobel_memakai_data_terbaru(tmp_path):
    stale = klines(T0, 3)
    stale[2][4] = "1.0"  # close lama (mis. tersimpan saat candle belum tutup)
    stale[2][3] = "0.5"
    write_klines(tmp_path, rows_to_frame(stale), "BTCUSDT", "1m")
    client, _ = _client(klines(T0, 5))
    sync_klines(tmp_path, "BTCUSDT", "1m", start=_iso(T0 + 2 * MINUTE), client=client, now=lambda: (T0 + DAY) / 1000)
    stored = read_klines(tmp_path, "BTCUSDT", "1m", _iso(T0), _iso(T0 + DAY))
    assert len(stored) == 5
    assert stored["close"].iloc[2] == 102.5


def test_data_rusak_tidak_ditulis(tmp_path):
    rows = klines(T0, 5)
    rows[3][2] = "1.0"  # high di bawah open dan close
    client, _ = _client(rows)
    with pytest.raises(DataQualityError) as err:
        sync_klines(tmp_path, "BTCUSDT", "1m", start=_iso(T0), client=client, now=lambda: (T0 + DAY) / 1000)
    assert err.value.report.bad_ohlc == 1
    assert not kline_folder(tmp_path, "BTCUSDT", "futures", "1m").exists()


def test_gap_dari_sumber_dilaporkan_dan_laporan_tersimpan(tmp_path):
    rows = [r for i, r in enumerate(klines(T0, 10)) if i not in (4, 5)]
    client, _ = _client(rows)
    result = sync_klines(
        tmp_path, "BTCUSDT", "1m", start=_iso(T0), client=client, now=lambda: (T0 + 10 * MINUTE) / 1000
    )
    assert result.written == 8
    assert result.quality is not None and result.quality.missing_candles == 2
    path = quality_report_path(tmp_path, "BTCUSDT", "futures", "1m")
    assert result.report_path == path and path.exists()
    saved = json.loads(path.read_text())
    assert saved["quality"]["missing_candles"] == 2 and saved["quality"]["gaps"][0]["missing"] == 2
    assert saved["source"] == "rest" and saved["written"] == 8


def test_harian_disimpan_satu_file_per_bulan(tmp_path):
    start = pd.Timestamp("2026-01-30", tz="UTC")
    rows = klines(int(start.value // 1_000_000), 4, step=DAY)
    client, _ = _client(rows)
    result = sync_klines(tmp_path, "BTCUSDT", "1d", start=start, client=client, now=lambda: (T0 + DAY) / 1000)
    assert sorted(p.name for p in result.files) == ["2026-01-01.parquet", "2026-02-01.parquet"]
    assert last_open_time_ms(tmp_path, "BTCUSDT", "1d") == int(pd.Timestamp("2026-02-02", tz="UTC").value // 1_000_000)


def test_sumber_vision_per_hari_dan_arsip_yang_belum_terbit(tmp_path):
    day1 = kline_zip(klines(T0 - DAY, 1440))
    responses = {
        "2026-12-25.zip": FakeResponse(200, content=day1),
        "2026-12-25.zip.CHECKSUM": FakeResponse(200, text=checksum_text(day1)),
        "2026-12-26.zip": FakeResponse(404),
    }
    session = FakeSession(handler=lambda url, params: responses[url.rsplit("-1m-", 1)[1]])
    result = sync_klines(
        tmp_path,
        "BTCUSDT",
        "1m",
        start=_iso(T0 - DAY),
        end=_iso(T0 + DAY - MINUTE),
        source="vision",
        session=session,
        now=lambda: (T0 + 2 * DAY) / 1000,
    )
    assert result.written == 1440 and result.missing_archives == ["2026-12-26"]
    assert [p.name for p in result.files] == ["2026-12-25.parquet"]
    assert result.quality is not None and result.quality.missing_candles == 1440


def test_spot_ditulis_ke_folder_spot_dengan_alamat_spot(tmp_path):
    server = KlineServer(klines(T0, 3))
    session = FakeSession(handler=server)
    client = BinanceRestClient("spot", session=session, sleep=lambda s: None)
    result = sync_klines(
        tmp_path, "BTCUSDT", "1m", derivative="spot", start=_iso(T0), client=client, now=lambda: (T0 + DAY) / 1000
    )
    assert result.derivative == "spot" and result.files[0].parent == tmp_path / "BTCUSDT" / "spot" / "1m"
    assert session.calls[0][0] == "https://api.binance.com/api/v3/klines"


def test_masukan_tidak_sah_ditolak(tmp_path):
    with pytest.raises(ValueError, match="source"):
        sync_klines(tmp_path, "BTCUSDT", "1m", start=_iso(T0), source="ftp")
    with pytest.raises(ValueError, match="Timeframe"):
        sync_klines(tmp_path, "BTCUSDT", "1w", start=_iso(T0))
    with pytest.raises(ValueError, match="belum didukung"):
        write_klines(tmp_path, rows_to_frame(klines(T0, 1, step=7 * DAY)), "BTCUSDT", "1w")
