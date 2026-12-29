"""
io/binance_ws.py - Alamat dan pembaca pesan WebSocket Binance (fungsi murni).

Modul ini TIDAK membuka koneksi. Isinya hanya:
    - penyusun nama stream dan alamat WebSocket yang benar per pasar,
    - pembaca pesan kline dan aggTrade menjadi objek bertipe.

Koneksi, reconnect, dan replay dikerjakan di milestone live engine (M6) dan akan
memakai fungsi di sini. Dengan begitu logika pesan bisa diuji tanpa jaringan.

Catatan penting USD-M Futures: sejak 23 Apr 2026 stream kline dan aggTrade hanya
dikirim lewat jalur `/market`. Alamat lama tanpa jalur tidak lagi mengirim data itu.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .binance_endpoints import INTERVAL_MS, BinanceMarket, get_market

# Batas resmi jumlah stream per koneksi (Spot dan USD-M Futures).
MAX_STREAMS_PER_CONNECTION = 1024


@dataclass(frozen=True)
class KlineEvent:
    """Satu pesan kline. `is_closed` True berarti candle sudah final."""

    symbol: str
    interval: str
    event_time: int
    open_time: int
    close_time: int
    open: float
    high: float
    low: float
    close: float
    volume: float
    quote_volume: float
    trades: int
    taker_buy_base: float
    taker_buy_quote: float
    is_closed: bool

    def to_row(self) -> list[Any]:
        """Bentuk 12 elemen seperti jawaban klines REST, siap untuk `rows_to_frame()`."""
        return [
            self.open_time,
            self.open,
            self.high,
            self.low,
            self.close,
            self.volume,
            self.close_time,
            self.quote_volume,
            self.trades,
            self.taker_buy_base,
            self.taker_buy_quote,
            0,
        ]


@dataclass(frozen=True)
class AggTradeEvent:
    """Satu pesan aggTrade. `buyer_is_maker` True berarti penjual yang agresif (taker sell)."""

    symbol: str
    event_time: int
    agg_trade_id: int
    price: float
    quantity: float
    first_trade_id: int
    last_trade_id: int
    trade_time: int
    buyer_is_maker: bool


def kline_stream(symbol: str, interval: str) -> str:
    """Nama stream kline. Simbol wajib huruf kecil."""
    if interval not in INTERVAL_MS:
        raise ValueError(f"Interval '{interval}' tidak didukung. Pilihan: {sorted(INTERVAL_MS)}")
    return f"{symbol.lower()}@kline_{interval}"


def agg_trade_stream(symbol: str) -> str:
    """Nama stream aggTrade. Simbol wajib huruf kecil."""
    return f"{symbol.lower()}@aggTrade"


def stream_url(market: str | BinanceMarket, streams: list[str], *, combined: bool | None = None) -> str:
    """Alamat WebSocket untuk stream data pasar reguler (kline, aggTrade).

    Args:
        market: Nama pasar atau `BinanceMarket`.
        streams: Nama stream, mis. `[kline_stream("BTCUSDT", "1m")]`.
        combined: True memakai mode gabungan (`/stream?streams=`), tiap pesan dibungkus
            `{"stream": ..., "data": ...}`. Kosong = gabungan bila stream lebih dari satu.
    """
    if not streams:
        raise ValueError("Minimal satu stream.")
    if len(streams) > MAX_STREAMS_PER_CONNECTION:
        raise ValueError(f"Maksimum {MAX_STREAMS_PER_CONNECTION} stream per koneksi.")
    mk = get_market(market)
    base = f"{mk.ws_base}{mk.ws_market_prefix}"
    use_combined = len(streams) > 1 if combined is None else combined
    if use_combined:
        return f"{base}/stream?streams={'/'.join(streams)}"
    if len(streams) != 1:
        raise ValueError("Mode raw hanya untuk satu stream.")
    return f"{base}/ws/{streams[0]}"


def subscribe_request(streams: list[str], request_id: int, *, unsubscribe: bool = False) -> dict[str, Any]:
    """Pesan SUBSCRIBE/UNSUBSCRIBE. `request_id` harus bilangan bulat tidak negatif."""
    if request_id < 0:
        raise ValueError("request_id harus bilangan bulat tidak negatif.")
    return {"method": "UNSUBSCRIBE" if unsubscribe else "SUBSCRIBE", "params": list(streams), "id": request_id}


def unwrap(message: dict[str, Any]) -> tuple[str | None, dict[str, Any]]:
    """Pisahkan pembungkus mode gabungan. Mengembalikan (nama stream atau None, isi pesan)."""
    if "stream" in message and isinstance(message.get("data"), dict):
        return str(message["stream"]), message["data"]
    return None, message


def parse_kline(message: dict[str, Any]) -> KlineEvent:
    """Baca pesan kline (mode raw atau gabungan)."""
    _, data = unwrap(message)
    if data.get("e") != "kline" or not isinstance(data.get("k"), dict):
        raise ValueError(f"Bukan pesan kline: {str(data)[:120]}")
    k = data["k"]
    return KlineEvent(
        symbol=str(data["s"]),
        interval=str(k["i"]),
        event_time=int(data["E"]),
        open_time=int(k["t"]),
        close_time=int(k["T"]),
        open=float(k["o"]),
        high=float(k["h"]),
        low=float(k["l"]),
        close=float(k["c"]),
        volume=float(k["v"]),
        quote_volume=float(k["q"]),
        trades=int(k["n"]),
        taker_buy_base=float(k["V"]),
        taker_buy_quote=float(k["Q"]),
        is_closed=bool(k["x"]),
    )


def parse_agg_trade(message: dict[str, Any]) -> AggTradeEvent:
    """Baca pesan aggTrade (mode raw atau gabungan)."""
    _, data = unwrap(message)
    if data.get("e") != "aggTrade":
        raise ValueError(f"Bukan pesan aggTrade: {str(data)[:120]}")
    return AggTradeEvent(
        symbol=str(data["s"]),
        event_time=int(data["E"]),
        agg_trade_id=int(data["a"]),
        price=float(data["p"]),
        quantity=float(data["q"]),
        first_trade_id=int(data["f"]),
        last_trade_id=int(data["l"]),
        trade_time=int(data["T"]),
        buyer_is_maker=bool(data["m"]),
    )


__all__ = [
    "MAX_STREAMS_PER_CONNECTION",
    "AggTradeEvent",
    "KlineEvent",
    "agg_trade_stream",
    "kline_stream",
    "parse_agg_trade",
    "parse_kline",
    "stream_url",
    "subscribe_request",
    "unwrap",
]
