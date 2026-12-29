"""
io/binance_endpoints.py - Alamat dan batas resmi Binance (satu sumber kebenaran).

Semua angka dan alamat di file ini disalin dari dokumentasi resmi Binance dan
dicek pada 29 Des 2026. Rincian dan tautan sumber ada di `docs/BINANCE.md`.
Jangan menambah alamat dari ingatan: cek dokumentasi dulu, lalu perbarui
`CHECKED_ON` dan `docs/BINANCE.md`.

Yang belum terverifikasi ditandai `ws_routing_verified=False`.
"""

from __future__ import annotations

from dataclasses import dataclass

CHECKED_ON = "2026-12-29"

# Milidetik per candle. Interval bulanan ("1M") sengaja tidak ada karena panjangnya tidak tetap.
INTERVAL_MS: dict[str, int] = {
    "1m": 60_000,
    "3m": 3 * 60_000,
    "5m": 5 * 60_000,
    "15m": 15 * 60_000,
    "30m": 30 * 60_000,
    "1h": 60 * 60_000,
    "2h": 2 * 60 * 60_000,
    "4h": 4 * 60 * 60_000,
    "6h": 6 * 60 * 60_000,
    "8h": 8 * 60 * 60_000,
    "12h": 12 * 60 * 60_000,
    "1d": 24 * 60 * 60_000,
    "3d": 3 * 24 * 60 * 60_000,
    "1w": 7 * 24 * 60 * 60_000,
}

# aggTrades: `limit` maksimum 1000 (bawaan 500) di USD-M Futures dan Spot.
AGG_TRADES_MAX_LIMIT = 1000


@dataclass(frozen=True)
class BinanceMarket:
    """Satu lingkungan Binance (pasar + produksi/testnet).

    Attributes:
        key: Nama pendek, dipakai di `get_market()`.
        folder: Nama folder di parquet store ("futures" atau "spot").
        rest_base: Alamat dasar REST.
        api_prefix: Awalan endpoint REST ("/fapi/v1" atau "/api/v3").
        klines_max_limit: Batas `limit` untuk endpoint klines.
        weight_limit_1m: Batas bobot permintaan per menit per IP. Nilai cadangan;
            nilai yang berlaku dibaca dari `exchangeInfo` saat aplikasi berjalan.
        ws_base: Alamat dasar WebSocket.
        ws_market_prefix: Jalur untuk stream kline dan aggTrade ("/market" di futures).
        ws_public_prefix: Jalur untuk stream order book ("/public" di futures).
        ws_routing_verified: False bila dokumentasi tidak menyebut jalurnya untuk lingkungan ini.
        vision_prefix: Awalan di data.binance.vision, None bila tidak ada data bulk.
        is_testnet: True untuk testnet.
        market_data_only: True bila alamat ini hanya melayani data pasar publik.
    """

    key: str
    folder: str
    rest_base: str
    api_prefix: str
    klines_max_limit: int
    weight_limit_1m: int
    ws_base: str
    ws_market_prefix: str = ""
    ws_public_prefix: str = ""
    ws_routing_verified: bool = True
    vision_prefix: str | None = None
    is_testnet: bool = False
    market_data_only: bool = False

    def url(self, endpoint: str) -> str:
        """Alamat lengkap sebuah endpoint, mis. `url("klines")`."""
        return f"{self.rest_base}{self.api_prefix}/{endpoint.lstrip('/')}"

    def klines_weight(self, limit: int) -> int:
        """Bobot permintaan klines untuk `limit` tertentu."""
        if self.api_prefix.startswith("/api/"):
            return 2  # Spot: bobot tetap.
        # USD-M Futures: bobot mengikuti `limit`.
        if limit < 100:
            return 1
        if limit < 500:
            return 2
        if limit <= 1000:
            return 5
        return 10

    def agg_trades_weight(self) -> int:
        """Bobot permintaan aggTrades: 20 di USD-M Futures, 4 di Spot (tidak bergantung `limit`)."""
        if self.api_prefix.startswith("/api/"):
            return 4
        return 20


FUTURES = BinanceMarket(
    key="futures",
    folder="futures",
    rest_base="https://fapi.binance.com",
    api_prefix="/fapi/v1",
    klines_max_limit=1500,
    weight_limit_1m=2400,
    ws_base="wss://fstream.binance.com",
    ws_market_prefix="/market",
    ws_public_prefix="/public",
    vision_prefix="futures/um",
)

FUTURES_TESTNET = BinanceMarket(
    key="futures_testnet",
    folder="futures",
    rest_base="https://demo-fapi.binance.com",
    api_prefix="/fapi/v1",
    klines_max_limit=1500,
    weight_limit_1m=2400,
    ws_base="wss://demo-fstream.binance.com",
    ws_market_prefix="/market",
    ws_public_prefix="/public",
    ws_routing_verified=False,  # dokumentasi tidak menyebut jalur /market untuk testnet
    is_testnet=True,
)

SPOT = BinanceMarket(
    key="spot",
    folder="spot",
    rest_base="https://api.binance.com",
    api_prefix="/api/v3",
    klines_max_limit=1000,
    weight_limit_1m=6000,
    ws_base="wss://stream.binance.com:9443",
    vision_prefix="spot",
)

SPOT_DATA = BinanceMarket(
    key="spot_data",
    folder="spot",
    rest_base="https://data-api.binance.vision",
    api_prefix="/api/v3",
    klines_max_limit=1000,
    weight_limit_1m=6000,
    ws_base="wss://data-stream.binance.vision",
    vision_prefix="spot",
    market_data_only=True,
)

SPOT_TESTNET = BinanceMarket(
    key="spot_testnet",
    folder="spot",
    rest_base="https://testnet.binance.vision",
    api_prefix="/api/v3",
    klines_max_limit=1000,
    weight_limit_1m=6000,
    ws_base="wss://stream.testnet.binance.vision",
    is_testnet=True,
)

MARKETS: dict[str, BinanceMarket] = {m.key: m for m in (FUTURES, FUTURES_TESTNET, SPOT, SPOT_DATA, SPOT_TESTNET)}

# Nama lain yang sudah dipakai kode lama (`BinanceAPI._base_url`).
_ALIASES = {"usdm": "futures", "fut": "futures"}


def get_market(name: str | BinanceMarket, *, testnet: bool = False) -> BinanceMarket:
    """Ambil `BinanceMarket` dari namanya ("futures", "spot", "usdm", "spot_data", ...)."""
    if isinstance(name, BinanceMarket):
        return name
    key = _ALIASES.get(name.lower(), name.lower())
    if testnet and not key.endswith("_testnet"):
        key = f"{key}_testnet"
    if key not in MARKETS:
        raise ValueError(f"Pasar Binance '{name}' tidak dikenal. Pilihan: {sorted(MARKETS)}")
    return MARKETS[key]


__all__ = [
    "AGG_TRADES_MAX_LIMIT",
    "CHECKED_ON",
    "FUTURES",
    "FUTURES_TESTNET",
    "INTERVAL_MS",
    "MARKETS",
    "SPOT",
    "SPOT_DATA",
    "SPOT_TESTNET",
    "BinanceMarket",
    "get_market",
]
