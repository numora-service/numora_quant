"""
io/binance_client.py - Client REST Binance untuk data pasar publik (tanpa API key).

Tugasnya satu: mengirim permintaan GET ke endpoint publik dengan sopan.

    - Membaca header `X-MBX-USED-WEIGHT-1M` dan menunggu sebelum batas per menit tercapai.
    - HTTP 429 (rate limit): menunggu sesuai header `Retry-After` bila ada, selain itu
      mundur bertahap (exponential backoff), lalu mencoba lagi.
    - HTTP 418 (IP diblokir): berhenti total, tidak mencoba lagi.
    - HTTP 451 (lokasi dibatasi) dan 403 (WAF): berhenti dengan pesan yang jelas.
    - HTTP 5xx, 408, dan gangguan jaringan: mencoba lagi dengan mundur bertahap.
      Aman karena semua permintaan di sini hanya membaca data.

Client ini tidak menerima API key dan tidak bisa mengirim order. Eksekusi dikerjakan
di milestone lain.

Adapter lama `BinanceAPI` (dipakai chart) tidak diubah.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterator
from typing import Any

from .base import DataSourceError, RateLimitError, SymbolNotFoundError
from .binance_endpoints import AGG_TRADES_MAX_LIMIT, INTERVAL_MS, BinanceMarket, get_market

try:
    import requests
except ImportError:  # pragma: no cover
    requests = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

_USED_WEIGHT_HEADER = "x-mbx-used-weight-1m"
_BAD_SYMBOL_CODE = -1121
_RETRYABLE_STATUS = frozenset({408, 500, 502, 503, 504})
# Jumlah candle per halaman. 1000 berlaku di Spot (batas maksimum) dan paling hemat
# bobot di Futures (bobot 5 untuk 1000 candle; 1500 candle berbobot 10).
PAGE_LIMIT = 1000


class IPBannedError(RateLimitError):
    """HTTP 418: IP diblokir Binance. Jangan mengirim permintaan sampai blokir selesai."""

    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class RegionBlockedError(DataSourceError):
    """HTTP 451: Binance menolak akses dari lokasi/jaringan ini."""


class BinanceRequestError(DataSourceError):
    """Permintaan ditolak Binance (HTTP 4xx) dengan kode error resmi."""

    def __init__(self, message: str, code: int | None = None, status: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


class BinanceRestClient:
    """Client REST untuk data pasar publik Binance.

    Args:
        market: Nama pasar ("futures", "spot", "spot_data", "futures_testnet", ...)
            atau objek `BinanceMarket`.
        session: Objek dengan metode `get(url, params=..., timeout=...)`, mis.
            `requests.Session()`. Di tes diisi sesi tiruan.
        timeout: Batas waktu per permintaan (detik).
        max_retries: Berapa kali mencoba lagi setelah percobaan pertama gagal.
        backoff_base: Jeda awal mundur bertahap (detik); dilipatgandakan tiap percobaan.
        backoff_max: Jeda terlama (detik).
        weight_safety: Bagian dari batas bobot yang boleh dipakai (0-1).
        sleep, now: Fungsi tidur dan jam (detik epoch); diganti di tes.
    """

    def __init__(
        self,
        market: str | BinanceMarket = "futures",
        *,
        session: Any = None,
        timeout: float = 10.0,
        max_retries: int = 5,
        backoff_base: float = 0.5,
        backoff_max: float = 30.0,
        weight_safety: float = 0.8,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], float] = time.time,
    ) -> None:
        if not 0 < weight_safety <= 1:
            raise ValueError("weight_safety harus di antara 0 dan 1")
        self.market = get_market(market)
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff_base = backoff_base
        self.backoff_max = backoff_max
        self.weight_safety = weight_safety
        self.weight_limit = self.market.weight_limit_1m
        self.used_weight: int | None = None
        self.request_count = 0
        self._session = session
        self._sleep = sleep
        self._now = now

    # ------------------------------------------------------------------ dasar
    def _http(self) -> Any:
        if self._session is not None:
            return self._session
        if requests is None:  # pragma: no cover
            raise DataSourceError("Library `requests` belum terpasang. `pip install requests`.")
        self._session = requests.Session()
        return self._session

    def _wait_for_weight(self, weight: int) -> None:
        """Tunggu sampai menit berikutnya bila bobot terpakai sudah mendekati batas."""
        if self.used_weight is None:
            return
        if self.used_weight + weight <= self.weight_limit * self.weight_safety:
            return
        wait = 60.0 - (self._now() % 60.0) + 0.5
        logger.info("Bobot terpakai %s dari %s; menunggu %.1f detik.", self.used_weight, self.weight_limit, wait)
        self._sleep(wait)
        self.used_weight = 0

    def _backoff(self, attempt: int) -> float:
        return float(min(self.backoff_max, self.backoff_base * (2**attempt)))

    @staticmethod
    def _retry_after(resp: Any) -> float | None:
        raw = _header(resp, "retry-after")
        if raw is None:
            return None
        try:
            return max(0.0, float(raw))
        except ValueError:
            return None

    def get(self, endpoint: str, params: dict[str, Any] | None = None, *, weight: int = 1) -> Any:
        """GET ke satu endpoint publik. Mengembalikan isi JSON."""
        url = self.market.url(endpoint)
        last_error = ""
        for attempt in range(self.max_retries + 1):
            self._wait_for_weight(weight)
            self.request_count += 1
            try:
                resp = self._http().get(url, params=params, timeout=self.timeout)
            except Exception as exc:  # gangguan jaringan atau timeout
                if _is_programming_error(exc):
                    raise
                last_error = f"{type(exc).__name__}: {exc}"
                if attempt < self.max_retries:
                    self._sleep(self._backoff(attempt))
                continue

            used = _header(resp, _USED_WEIGHT_HEADER)
            if used is not None and used.isdigit():
                self.used_weight = int(used)

            status = int(resp.status_code)
            if status == 200:
                return resp.json()

            body = _short_text(resp)
            if status == 418:
                retry_after = self._retry_after(resp)
                raise IPBannedError(
                    f"Binance memblokir IP ini (HTTP 418). Berhenti mengirim permintaan. {body}",
                    retry_after=retry_after,
                )
            if status == 451:
                raise RegionBlockedError(
                    f"Binance menolak akses dari lokasi atau jaringan ini (HTTP 451) untuk {url}. {body}"
                )
            if status == 403:
                raise DataSourceError(f"Binance menolak permintaan (HTTP 403, WAF) untuk {url}. {body}")
            if status == 429:
                last_error = f"HTTP 429 rate limit. {body}"
                if attempt < self.max_retries:
                    wait = self._retry_after(resp)
                    self._sleep(wait if wait is not None else self._backoff(attempt))
                continue
            if status in _RETRYABLE_STATUS:
                last_error = f"HTTP {status}. {body}"
                if attempt < self.max_retries:
                    self._sleep(self._backoff(attempt))
                continue

            code, msg = _error_payload(resp)
            if code == _BAD_SYMBOL_CODE:
                raise SymbolNotFoundError(f"Simbol tidak dikenal Binance ({self.market.key}): {msg}")
            raise BinanceRequestError(
                f"Binance HTTP {status} untuk {endpoint}: {msg or body}", code=code, status=status
            )

        if last_error.startswith("HTTP 429"):
            raise RateLimitError(f"Binance masih membatasi setelah {self.max_retries + 1} percobaan. {last_error}")
        raise DataSourceError(f"Binance tidak bisa dihubungi setelah {self.max_retries + 1} percobaan. {last_error}")

    # --------------------------------------------------------------- endpoint
    def ping(self) -> bool:
        """Tes koneksi ke REST API."""
        self.get("ping")
        return True

    def server_time(self) -> int:
        """Waktu server Binance (milidetik epoch UTC)."""
        return int(self.get("time")["serverTime"])

    def exchange_info(self) -> dict[str, Any]:
        """Aturan bursa. Batas bobot per menit ikut diperbarui dari jawaban ini."""
        weight = 1 if self.market.api_prefix.startswith("/fapi/") else 20
        info: dict[str, Any] = self.get("exchangeInfo", weight=weight)
        for rule in info.get("rateLimits", []):
            if (
                rule.get("rateLimitType") == "REQUEST_WEIGHT"
                and rule.get("interval") == "MINUTE"
                and rule.get("intervalNum") == 1
            ):
                self.weight_limit = int(rule["limit"])
        return info

    def klines(
        self,
        symbol: str,
        interval: str,
        *,
        start_ms: int | None = None,
        end_ms: int | None = None,
        limit: int = PAGE_LIMIT,
    ) -> list[list[Any]]:
        """Satu halaman klines mentah (daftar berisi 12 elemen per candle)."""
        if interval not in INTERVAL_MS:
            raise ValueError(f"Interval '{interval}' tidak didukung. Pilihan: {sorted(INTERVAL_MS)}")
        if not 1 <= limit <= self.market.klines_max_limit:
            raise ValueError(f"limit harus 1 sampai {self.market.klines_max_limit}")
        params: dict[str, Any] = {"symbol": symbol.upper(), "interval": interval, "limit": limit}
        if start_ms is not None:
            params["startTime"] = int(start_ms)
        if end_ms is not None:
            params["endTime"] = int(end_ms)
        rows = self.get("klines", params, weight=self.market.klines_weight(limit))
        if not isinstance(rows, list):
            raise DataSourceError(f"Jawaban klines tidak terduga: {str(rows)[:200]}")
        return rows

    def agg_trades(
        self,
        symbol: str,
        *,
        from_id: int | None = None,
        start_time: int | None = None,
        end_time: int | None = None,
        limit: int = AGG_TRADES_MAX_LIMIT,
    ) -> list[dict[str, Any]]:
        """Satu halaman aggTrades mentah (daftar objek `a, p, q, f, l, T, m`, urut id naik).

        Args:
            symbol: Nama simbol, mis. "BTCUSDT".
            from_id: Id aggTrade pertama yang diminta (ikut terambil). Tidak boleh dicampur dengan waktu.
            start_time, end_time: Rentang waktu transaksi (milidetik epoch UTC, keduanya ikut). Di USD-M
                Futures selisihnya harus kurang dari 1 jam dan hanya 48 jam terakhir yang tersedia; batas itu
                diperiksa server, bukan di sini.
            limit: Jumlah aggTrade, 1 sampai 1000.

        Bobot 20 (futures) atau 4 (spot) dihitung sebelum permintaan dikirim.
        """
        if from_id is not None and (start_time is not None or end_time is not None):
            raise ValueError("from_id tidak boleh dicampur dengan start_time/end_time (anjuran resmi Binance).")
        if not 1 <= limit <= AGG_TRADES_MAX_LIMIT:
            raise ValueError(f"limit harus 1 sampai {AGG_TRADES_MAX_LIMIT}")
        params: dict[str, Any] = {"symbol": symbol.upper(), "limit": limit}
        if from_id is not None:
            params["fromId"] = int(from_id)
        if start_time is not None:
            params["startTime"] = int(start_time)
        if end_time is not None:
            params["endTime"] = int(end_time)
        rows = self.get("aggTrades", params, weight=self.market.agg_trades_weight())
        if not isinstance(rows, list):
            raise DataSourceError(f"Jawaban aggTrades tidak terduga: {str(rows)[:200]}")
        return rows

    def iter_klines(
        self,
        symbol: str,
        interval: str,
        start_ms: int,
        end_ms: int,
        *,
        limit: int = PAGE_LIMIT,
    ) -> Iterator[list[list[Any]]]:
        """Semua klines dengan waktu buka di [start_ms, end_ms], halaman demi halaman."""
        step = INTERVAL_MS[interval] if interval in INTERVAL_MS else 0
        cursor = int(start_ms)
        while cursor <= end_ms:
            rows = self.klines(symbol, interval, start_ms=cursor, end_ms=int(end_ms), limit=limit)
            if not rows:
                return
            yield rows
            if len(rows) < limit:
                return
            next_cursor = int(rows[-1][0]) + step
            if next_cursor <= cursor:
                raise DataSourceError("Paginasi klines tidak maju; dihentikan agar tidak berulang tanpa akhir.")
            cursor = next_cursor


# ------------------------------------------------------------------- pembantu
def _header(resp: Any, name: str) -> str | None:
    headers = getattr(resp, "headers", None) or {}
    for key, value in dict(headers).items():
        if str(key).lower() == name:
            return str(value)
    return None


def _short_text(resp: Any) -> str:
    return str(getattr(resp, "text", "") or "")[:200]


def _error_payload(resp: Any) -> tuple[int | None, str]:
    try:
        data = resp.json()
    except Exception:
        return None, ""
    if isinstance(data, dict):
        code = data.get("code")
        return (int(code) if isinstance(code, int) else None), str(data.get("msg", ""))
    return None, ""


def _is_programming_error(exc: Exception) -> bool:
    return isinstance(exc, (TypeError, AttributeError, NameError, AssertionError))


__all__ = [
    "PAGE_LIMIT",
    "BinanceRequestError",
    "BinanceRestClient",
    "IPBannedError",
    "RegionBlockedError",
]
