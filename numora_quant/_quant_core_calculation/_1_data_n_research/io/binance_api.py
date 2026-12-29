"""
io/binance_api.py — Adapter untuk Binance REST API (Spot + USDⓈ-M Futures).

Endpoint:
    Spot   : https://api.binance.com/api/v3/klines
    USDⓈ-M : https://fapi.binance.com/fapi/v1/klines
    COIN-M : https://dapi.binance.com/dapi/v1/klines

Kolom mentah `klines` dari Binance (12 elemen):
    [0]  open_time (ms)
    [1]  open
    [2]  high
    [3]  low
    [4]  close
    [5]  volume
    [6]  close_time (ms)
    [7]  quote_asset_volume
    [8]  number_of_trades
    [9]  taker_buy_base_asset_volume
    [10] taker_buy_quote_asset_volume
    [11] ignore

Kita hanya mengambil yang relevan untuk schema Pilar 1.
Output sudah lewat `validate_ohlcv()` + `add_deterministic_features()` siap dipakai pipeline.

Tidak butuh API key untuk endpoint klines (public market data).
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import pandas as pd

try:
    import requests  # type: ignore
except ImportError:  # pragma: no cover
    requests = None  # type: ignore

from ..normalize.schema import (
    add_deterministic_features,
    validate_ohlcv,
)
from .base import (
    DataSource,
    DataSourceError,
    RateLimitError,
    SymbolNotFoundError,
)


# =============================================================================
#  CONFIG
# =============================================================================
_BASE_URL_SPOT = "https://api.binance.com"
_BASE_URL_USDM = "https://fapi.binance.com"
_BASE_URL_COINM = "https://dapi.binance.com"

# Binance limit: 1000 candle per request untuk semua endpoint klines.
_MAX_LIMIT = 1000

# Mapping timeframe → milidetik per candle (untuk paginasi window).
_TIMEFRAME_MS: dict[str, int] = {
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


# =============================================================================
#  ADAPTER
# =============================================================================
@dataclass
class BinanceAPI(DataSource):
    """Adapter Binance REST.

    Args:
        timeout: Timeout per request (detik).
        sleep_between: Jeda antar paginasi window untuk menghormati rate limit.
        session: Optional `requests.Session` (untuk konek-pool & retry custom).
    """

    timeout: float = 10.0
    sleep_between: float = 0.10
    session: Any = None  # requests.Session | None
    name: str = "binance"

    # ------------------------------------------------------------------ public
    def fetch_klines(
        self,
        symbol: str,
        timeframe: str,
        start: pd.Timestamp,
        end: pd.Timestamp,
        *,
        derivative: str = "spot",
    ) -> pd.DataFrame:
        if requests is None:
            raise DataSourceError(
                "Library `requests` belum terpasang. `pip install requests`."
            )

        if timeframe not in _TIMEFRAME_MS:
            raise DataSourceError(f"Timeframe '{timeframe}' tidak didukung")

        base = self._base_url(derivative)
        path = {
            _BASE_URL_SPOT: "/api/v3/klines",
            _BASE_URL_USDM: "/fapi/v1/klines",
            _BASE_URL_COINM: "/dapi/v1/klines",
        }[base]
        url = f"{base}{path}"

        # Konversi window ke milisecond UTC.
        s_ts = pd.Timestamp(start)
        if s_ts.tzinfo is None:
            s_ts = s_ts.tz_localize("UTC")
        else:
            s_ts = s_ts.tz_convert("UTC")
        e_ts = pd.Timestamp(end)
        if e_ts.tzinfo is None:
            e_ts = e_ts.tz_localize("UTC")
        else:
            e_ts = e_ts.tz_convert("UTC")
        start_ms = int(s_ts.timestamp() * 1_000)
        end_ms = int(e_ts.timestamp() * 1_000)
        step_ms = _TIMEFRAME_MS[timeframe] * _MAX_LIMIT

        all_rows: list[list[Any]] = []
        cursor = start_ms
        sess = self.session

        while cursor < end_ms:
            params = {
                "symbol": symbol.upper(),
                "interval": timeframe,
                "startTime": cursor,
                "endTime": min(cursor + step_ms - 1, end_ms),
                "limit": _MAX_LIMIT,
            }
            resp = (sess or requests).get(url, params=params, timeout=self.timeout)

            if resp.status_code == 429 or resp.status_code == 418:
                raise RateLimitError(f"Binance rate limit (HTTP {resp.status_code})")
            if resp.status_code == 400:
                # Symbol invalid, atau timeframe tidak ada di market.
                raise SymbolNotFoundError(
                    f"Binance 400 untuk {symbol}/{timeframe}: {resp.text[:200]}"
                )
            if resp.status_code != 200:
                raise DataSourceError(
                    f"Binance HTTP {resp.status_code}: {resp.text[:200]}"
                )

            chunk = resp.json()
            if not isinstance(chunk, list):
                raise DataSourceError(f"Binance response unexpected: {chunk}")

            all_rows.extend(chunk)

            if len(chunk) < _MAX_LIMIT:
                # Tidak ada data setelah ini di window berikutnya juga belum tentu, tapi
                # Binance kembalikan urut → kalau kurang dari limit, loncat ke next window.
                cursor += step_ms
            else:
                last_open_time = chunk[-1][0]
                cursor = last_open_time + _TIMEFRAME_MS[timeframe]

            time.sleep(self.sleep_between)

        return self._to_frame(all_rows, symbol=symbol, timeframe=timeframe)

    # ----------------------------------------------------------------- helpers
    @staticmethod
    def _base_url(derivative: str) -> str:
        d = derivative.lower()
        if d == "spot":
            return _BASE_URL_SPOT
        if d in {"usdm", "futures", "fut"}:
            return _BASE_URL_USDM
        if d == "coinm":
            return _BASE_URL_COINM
        raise DataSourceError(f"derivative '{derivative}' tidak dikenal")

    @staticmethod
    def _to_frame(
        rows: list[list[Any]], *, symbol: str, timeframe: str
    ) -> pd.DataFrame:
        if not rows:
            empty = pd.DataFrame(columns=[
                "datetime", "open", "high", "low", "close", "volume",
                "taker_buy_base_asset_volume", "number_of_trades", "trades", "symbol", "timeframe",
            ])
            return validate_ohlcv(empty, strict=False)

        df = pd.DataFrame(rows, columns=[
            "open_time", "open", "high", "low", "close", "volume",
            "close_time", "quote_asset_volume", "number_of_trades",
            "taker_buy_base_asset_volume", "taker_buy_quote_asset_volume",
            "ignore",
        ])

        # Konversi tipe.
        df["datetime"] = pd.to_datetime(df["open_time"], unit="ms", utc=True)
        for col in ("open", "high", "low", "close", "volume",
                    "taker_buy_base_asset_volume"):
            df[col] = df[col].astype("float64")
        df["trades"] = df["number_of_trades"].astype("Int64")
        df["symbol"] = symbol.upper()
        df["timeframe"] = timeframe
        df["symbol"] = df["symbol"].astype("category")
        df["timeframe"] = df["timeframe"].astype("category")

        df["number_of_trades"] = df["number_of_trades"].astype("int64")

        keep = [
            "datetime", "open", "high", "low", "close", "volume",
            "taker_buy_base_asset_volume", "number_of_trades", "trades", "symbol", "timeframe",
        ]
        df = df[keep]

        df = validate_ohlcv(df, strict=True)
        df = add_deterministic_features(df)
        return df


__all__ = ["BinanceAPI"]
