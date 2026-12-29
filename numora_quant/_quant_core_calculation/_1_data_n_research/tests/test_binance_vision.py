"""Tes pembaca arsip bulk data.binance.vision. Arsip dibuat di memori; tidak ada jaringan."""

from __future__ import annotations

import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io.base import DataSourceError
from numora_quant._quant_core_calculation._1_data_n_research.io.binance_vision import (
    ChecksumError,
    fetch_vision_klines,
    parse_kline_zip,
    vision_kline_url,
)
from numora_quant._quant_core_calculation._1_data_n_research.io.kline_store import open_time_ms, rows_to_frame

from ._binance_fakes import MINUTE, T0, FakeResponse, FakeSession, checksum_text, kline_zip, klines


def test_alamat_arsip_harian_dan_bulanan():
    assert vision_kline_url("futures", "btcusdt", "1m", "2026-12-27") == (
        "https://data.binance.vision/data/futures/um/daily/klines/BTCUSDT/1m/BTCUSDT-1m-2026-12-27.zip"
    )
    assert vision_kline_url("spot", "BTCUSDT", "1d", "2026-03-15", monthly=True) == (
        "https://data.binance.vision/data/spot/monthly/klines/BTCUSDT/1d/BTCUSDT-1d-2026-03.zip"
    )
    with pytest.raises(DataSourceError):
        vision_kline_url("futures_testnet", "BTCUSDT", "1m", "2026-12-27")


def test_unduh_dengan_checksum_cocok():
    content = kline_zip(klines(T0, 3), header=True)
    session = FakeSession([FakeResponse(200, content=content), FakeResponse(200, text=checksum_text(content))])
    rows = fetch_vision_klines("BTCUSDT", "1m", "2026-12-26", session=session)
    assert rows is not None and len(rows) == 3
    assert session.calls[1][0].endswith(".zip.CHECKSUM")
    frame = rows_to_frame(rows)
    assert list(open_time_ms(frame)) == [T0, T0 + MINUTE, T0 + 2 * MINUTE]


def test_checksum_tidak_cocok_ditolak():
    content = kline_zip(klines(T0, 3))
    session = FakeSession([FakeResponse(200, content=content), FakeResponse(200, text=checksum_text(b"lain"))])
    with pytest.raises(ChecksumError, match="tidak cocok"):
        fetch_vision_klines("BTCUSDT", "1m", "2026-12-26", session=session)


def test_checksum_tidak_tersedia_ditolak():
    content = kline_zip(klines(T0, 1))
    session = FakeSession([FakeResponse(200, content=content), FakeResponse(404)])
    with pytest.raises(ChecksumError):
        fetch_vision_klines("BTCUSDT", "1m", "2026-12-26", session=session)


def test_arsip_belum_terbit_mengembalikan_none():
    assert fetch_vision_klines("BTCUSDT", "1m", "2026-12-28", session=FakeSession([FakeResponse(404)])) is None


def test_error_http_lain_menjadi_data_source_error():
    with pytest.raises(DataSourceError, match="500"):
        fetch_vision_klines("BTCUSDT", "1m", "2026-12-26", session=FakeSession([FakeResponse(500)]))
    with pytest.raises(DataSourceError, match="Gagal mengunduh"):
        fetch_vision_klines("BTCUSDT", "1m", "2026-12-26", session=FakeSession([ConnectionError("putus")]))


def test_waktu_mikrodetik_spot_diubah_ke_milidetik():
    rows = klines(T0, 2)
    for r in rows:
        r[0] *= 1000
        r[6] = r[6] * 1000 + 999
    frame = rows_to_frame(parse_kline_zip(kline_zip(rows)))
    assert list(open_time_ms(frame)) == [T0, T0 + MINUTE]
    assert list(frame["close_time"]) == [T0 + MINUTE - 1, T0 + 2 * MINUTE - 1]


def test_arsip_tanpa_csv_atau_kolom_kurang_ditolak():
    with pytest.raises(DataSourceError, match="CSV"):
        parse_kline_zip(kline_zip(klines(T0, 1), name="data.txt"))
    with pytest.raises(DataSourceError, match="kolom"):
        parse_kline_zip(kline_zip([[T0, "1", "2"]]))
