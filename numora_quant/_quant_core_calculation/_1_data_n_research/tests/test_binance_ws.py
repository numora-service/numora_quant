"""Tes penyusun alamat dan pembaca pesan WebSocket Binance. Tidak membuka koneksi."""

from __future__ import annotations

import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io.binance_ws import (
    agg_trade_stream,
    kline_stream,
    parse_agg_trade,
    parse_kline,
    stream_url,
    subscribe_request,
    unwrap,
)
from numora_quant._quant_core_calculation._1_data_n_research.io.kline_store import open_time_ms, rows_to_frame
from numora_quant._quant_core_calculation._1_data_n_research.normalize.data_quality import check_klines

# Contoh pesan disalin dari dokumentasi resmi Binance USD-M Futures (dicek 29 Des 2026).
KLINE_DOC = {
    "e": "kline",
    "E": 1638747660000,
    "s": "BTCUSDT",
    "k": {
        "t": 1638747660000,
        "T": 1638747719999,
        "s": "BTCUSDT",
        "i": "1m",
        "f": 100,
        "L": 200,
        "o": "0.0010",
        "c": "0.0020",
        "h": "0.0025",
        "l": "0.0015",
        "v": "1000",
        "n": 100,
        "x": False,
        "q": "1.0000",
        "V": "500",
        "Q": "0.500",
        "B": "123456",
    },
}
AGG_TRADE_DOC = {
    "e": "aggTrade",
    "E": 123456789,
    "s": "BNBUSDT",
    "a": 5933014,
    "p": "0.001",
    "q": "100",
    "nq": "100",
    "f": 100,
    "l": 105,
    "T": 123456785,
    "m": True,
    "st": 1,
}


def test_nama_stream_huruf_kecil():
    assert kline_stream("BTCUSDT", "1m") == "btcusdt@kline_1m"
    assert agg_trade_stream("BTCUSDT") == "btcusdt@aggTrade"
    with pytest.raises(ValueError, match="Interval"):
        kline_stream("BTCUSDT", "7m")


def test_alamat_futures_memakai_jalur_market():
    one = [kline_stream("BTCUSDT", "1m")]
    two = [*one, agg_trade_stream("BTCUSDT")]
    assert stream_url("futures", one) == "wss://fstream.binance.com/market/ws/btcusdt@kline_1m"
    assert (
        stream_url("futures", two)
        == "wss://fstream.binance.com/market/stream?streams=btcusdt@kline_1m/btcusdt@aggTrade"
    )
    assert (
        stream_url("futures", one, combined=True) == "wss://fstream.binance.com/market/stream?streams=btcusdt@kline_1m"
    )
    assert stream_url("futures_testnet", one) == "wss://demo-fstream.binance.com/market/ws/btcusdt@kline_1m"


def test_alamat_spot_tanpa_jalur_tambahan():
    one = [kline_stream("BTCUSDT", "1m")]
    assert stream_url("spot", one) == "wss://stream.binance.com:9443/ws/btcusdt@kline_1m"
    assert stream_url("spot_data", one) == "wss://data-stream.binance.vision/ws/btcusdt@kline_1m"
    assert stream_url("spot_testnet", one) == "wss://stream.testnet.binance.vision/ws/btcusdt@kline_1m"


def test_alamat_menolak_masukan_tidak_sah():
    with pytest.raises(ValueError, match="Minimal"):
        stream_url("futures", [])
    with pytest.raises(ValueError, match="raw"):
        stream_url("futures", ["a@aggTrade", "b@aggTrade"], combined=False)
    with pytest.raises(ValueError, match="Maksimum"):
        stream_url("futures", [f"s{i}@aggTrade" for i in range(1025)])


def test_pesan_subscribe():
    assert subscribe_request(["btcusdt@aggTrade"], 1) == {
        "method": "SUBSCRIBE",
        "params": ["btcusdt@aggTrade"],
        "id": 1,
    }
    assert subscribe_request(["btcusdt@aggTrade"], 2, unsubscribe=True)["method"] == "UNSUBSCRIBE"
    with pytest.raises(ValueError):
        subscribe_request([], -1)


def test_baca_pesan_kline_contoh_dokumentasi():
    event = parse_kline(KLINE_DOC)
    assert (event.symbol, event.interval, event.is_closed) == ("BTCUSDT", "1m", False)
    assert (event.open_time, event.close_time) == (1638747660000, 1638747719999)
    assert (event.open, event.high, event.low, event.close) == (0.0010, 0.0025, 0.0015, 0.0020)
    assert (event.volume, event.taker_buy_base, event.trades) == (1000.0, 500.0, 100)


def test_pesan_mode_gabungan_dibuka_dulu():
    wrapped = {"stream": "btcusdt@kline_1m", "data": KLINE_DOC}
    assert unwrap(wrapped) == ("btcusdt@kline_1m", KLINE_DOC)
    assert unwrap(KLINE_DOC) == (None, KLINE_DOC)
    assert parse_kline(wrapped) == parse_kline(KLINE_DOC)


def test_candle_tertutup_dari_ws_masuk_format_store_yang_sama():
    # Contoh dokumentasi punya low (0.0015) di atas open (0.0010); itu bukan candle yang sah,
    # jadi di sini low diganti agar konsisten. Tes di bawah memastikan contoh aslinya ditolak.
    closed = {**KLINE_DOC, "k": {**KLINE_DOC["k"], "x": True, "l": "0.0005"}}
    event = parse_kline(closed)
    assert event.is_closed
    frame = rows_to_frame([event.to_row()])
    assert list(open_time_ms(frame)) == [1638747660000]
    assert frame["taker_buy_base_asset_volume"].iloc[0] == 500.0
    assert check_klines(frame, "1m").ok


def test_contoh_dokumentasi_yang_tidak_konsisten_ditolak_pemeriksa_kualitas():
    event = parse_kline({**KLINE_DOC, "k": {**KLINE_DOC["k"], "x": True}})
    report = check_klines(rows_to_frame([event.to_row()]), "1m")
    assert report.bad_ohlc == 1 and report.is_corrupt


def test_baca_pesan_agg_trade_contoh_dokumentasi():
    event = parse_agg_trade(AGG_TRADE_DOC)
    assert (event.symbol, event.agg_trade_id, event.price, event.quantity) == ("BNBUSDT", 5933014, 0.001, 100.0)
    assert (event.first_trade_id, event.last_trade_id, event.trade_time) == (100, 105, 123456785)
    assert event.buyer_is_maker is True


def test_pesan_jenis_lain_ditolak():
    with pytest.raises(ValueError, match="Bukan pesan kline"):
        parse_kline(AGG_TRADE_DOC)
    with pytest.raises(ValueError, match="Bukan pesan aggTrade"):
        parse_agg_trade(KLINE_DOC)
    with pytest.raises(ValueError):
        parse_kline({"result": None, "id": 1})
