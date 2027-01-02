"""
io/binance_signed.py - Client REST bertanda tangan untuk TESTNET (Demo Trading) Binance USD-M Futures.

Client ini HANYA bisa mengirim ke alamat testnet. Pasar produksi ditolak saat objek dibuat
(`LiveTradingBlocked`), dan tidak ada argumen untuk melewatinya. Order sungguhan memakai kelas tersendiri di
`io/binance_real.py` (`RealMoneyClient`), yang baru bisa dibuat setelah pemilik menyalakannya sendiri di mesinnya
dan hanya dipakai tiket order manual halaman Execution. Engine sesi (`run_live.py`) tidak pernah memakainya.

Kunci dibaca dari environment variable di mesin pemilik (`BINANCE_TESTNET_API_KEY`,
`BINANCE_TESTNET_API_SECRET`). Namanya sengaja berbeda dari kunci akun asli supaya kunci asli tidak pernah
terbaca oleh kode ini. Nilai kunci tidak pernah ditulis ke log, pesan error, jurnal, atau `repr`.

Fakta dari dokumentasi resmi (dicek 30 Des 2026, lihat `docs/BINANCE.md`):

- Tanda tangan: HMAC SHA256 atas seluruh parameter, `signature` di ujung, header `X-MBX-APIKEY`.
- `timestamp` wajib; `recvWindow` bawaan 5000 ms. Kode -1021 berarti jam lokal terlalu jauh dari server.
- Sejak 30 Jun 2026 jawaban `POST /fapi/v1/order` tidak lagi memuat `avgPrice`. Harga rata-rata isi dibaca
  dari `GET /fapi/v1/order`.
- HTTP 503 "Unknown error..." dan kode -1007: nasib order TIDAK DIKETAHUI. Jangan kirim ulang; tanyakan dulu
  lewat nomor order buatan klien. Di sini dilaporkan sebagai `OrderUnknown`.
- HTTP 503 "Service Unavailable." dan kode -1008: pasti gagal, boleh dicoba lagi.
- Semua jawaban lain yang tidak pasti untuk order (HTTP 5xx atau 408 apa pun, termasuk halaman gateway yang
  bukan JSON) diperlakukan sebagai TIDAK DIKETAHUI, bukan sebagai gagal.
- Order bersyarat (STOP_MARKET dan sejenisnya) sudah pindah ke Algo Order API (`/fapi/v1/algoOrder`). Client
  ini hanya membuat dua jenis, keduanya dengan `closePosition=true`: `STOP_MARKET` sebagai stop pelindung dan
  `TAKE_PROFIT_MARKET` sebagai take profit (dicek 30 Des 2026). Arah pemicu menurut dokumentasi: `STOP_MARKET`
  SELL terpicu bila harga <= pemicu dan BUY bila harga >= pemicu; `TAKE_PROFIT_MARKET` kebalikannya (SELL bila
  harga >= pemicu, BUY bila harga <= pemicu). Pemicu yang sudah terlewati ditolak (-2021 atau -4142).

Permintaan baca (GET) dicoba ulang saat ada gangguan jaringan. Permintaan order (POST) TIDAK dicoba ulang
kecuali bursa menyatakan pasti gagal.

Pengalihan alamat (HTTP 3xx) tidak pernah diikuti: permintaan bertanda tangan hanya pergi ke alamat testnet yang
tertulis tetap di file ini. Isi jawaban yang bukan JSON tidak disalin ke pesan error, dan pesan JSON dari bursa
disamarkan dulu (kunci dan tanda tangan diganti `***`).
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, ClassVar
from urllib.parse import urlencode

from .base import DataSourceError, RateLimitError
from .binance_client import (
    BinanceRequestError,
    IPBannedError,
    RegionBlockedError,
    _error_payload,
    _header,
    _is_programming_error,
)
from .binance_endpoints import BinanceMarket, get_market

try:
    import requests
except ImportError:  # pragma: no cover
    requests = None  # type: ignore[assignment]

ENV_KEY = "BINANCE_TESTNET_API_KEY"
ENV_SECRET = "BINANCE_TESTNET_API_SECRET"
TESTNET_REST_BASE = "https://demo-fapi.binance.com"  # satu-satunya tujuan permintaan bertanda tangan
TESTNET_HOSTS = frozenset({"demo-fapi.binance.com"})
RECV_WINDOW_MAX = 60_000
TIME_IN_FORCE = ("GTC", "IOC", "FOK", "GTX")  # yang dipakai order LIMIT di sini (GTX = post only)
RETRY_AFTER_MAX = 60.0  # detik; permintaan tunggu yang lebih lama dari ini dilaporkan, bukan ditunggu

_CODE_TIMESTAMP = -1021
_CODE_NO_ORDER = -2013
_CODE_THROTTLED = -1008
_CODES_UNKNOWN = frozenset({-1006, -1007})  # jawaban tak terduga / timeout dari mesin order: nasib tidak jelas
_CODES_KEY = frozenset({-2014, -2015, -1022})
_RETRYABLE_STATUS = frozenset({408, 500, 502, 503, 504})
_SURE_FAILURE = "service unavailable"  # HTTP 503 varian "Service Unavailable.": pasti tidak dijalankan
_SIGNATURE = re.compile(r"signature=[0-9A-Za-z]+")
_KEY_HINT = (
    "Kunci ditolak. Periksa: kunci dibuat di Binance Demo Trading (bukan akun asli), izin Futures aktif, IP "
    "mesin ini diizinkan, dan kedua nilai disalin utuh."
)


class LiveTradingBlocked(RuntimeError):
    """Client bertanda tangan diminta menuju alamat yang bukan testnet."""


class CredentialsError(RuntimeError):
    """Kunci testnet tidak ada di environment variable atau bentuknya tidak wajar."""


class OrderRejected(BinanceRequestError):
    """Bursa menyatakan order TIDAK dijalankan (ditolak aturan, kunci, batas laju, atau pasti gagal)."""


class OrderUnknown(DataSourceError):
    """Tidak diketahui apakah order sampai dan dijalankan (timeout, koneksi putus, HTTP 5xx tanpa kepastian)."""


@dataclass(frozen=True)
class Credentials:
    """Sepasang kunci testnet. `repr` tidak pernah memuat nilainya."""

    api_key: str
    secret: str

    def __repr__(self) -> str:
        return "Credentials(api_key=***, secret=***)"


@dataclass(frozen=True)
class OrderResult:
    """Keadaan satu order menurut bursa.

    Attributes:
        client_id: Nomor order buatan klien.
        order_id: Nomor order buatan bursa.
        status: NEW, PARTIALLY_FILLED, FILLED, CANCELED, REJECTED, EXPIRED, atau EXPIRED_IN_MATCH.
        executed_qty: Jumlah yang sudah terisi.
        avg_price: Harga rata-rata isi; 0 bila belum diketahui (jawaban POST tidak memuatnya).
        time_ms: Waktu pembaruan terakhir menurut bursa.
    """

    client_id: str
    order_id: int | None
    status: str
    executed_qty: Decimal
    avg_price: float
    time_ms: int | None = None


# Status order bersyarat (`algoStatus`) menurut dokumentasi Algo Order.
STOP_WAITING = frozenset({"NEW"})  # terpasang, belum terpicu
STOP_FIRED = frozenset({"TRIGGERING", "TRIGGERED", "FINISHED"})  # sudah terpicu (sedang atau selesai dijalankan)
STOP_GONE = frozenset({"CANCELED", "EXPIRED", "REJECTED"})  # tidak lagi melindungi posisi


@dataclass(frozen=True)
class StopResult:
    """Keadaan satu order stop bersyarat (Algo Order `STOP_MARKET`) menurut bursa.

    Attributes:
        client_id: Nomor buatan klien (`clientAlgoId`).
        algo_id: Nomor buatan bursa (`algoId`).
        status: NEW, TRIGGERING, TRIGGERED, FINISHED, CANCELED, EXPIRED, atau REJECTED.
        trigger_price: Harga pemicu yang dicatat bursa.
        actual_order_id: Nomor order MARKET hasil pemicuan; kosong bila belum terpicu.
        actual_price: Harga rata-rata isi order hasil pemicuan; 0 bila belum ada.
        time_ms: Waktu pembaruan terakhir menurut bursa.
        side: BUY atau SELL menurut bursa; kosong bila jawaban tidak memuatnya.
    """

    client_id: str
    algo_id: int | None
    status: str
    trigger_price: Decimal
    actual_order_id: str = ""
    actual_price: float = 0.0
    time_ms: int | None = None
    side: str = ""


def load_credentials(env: Mapping[str, str] | None = None) -> Credentials:
    """Baca kunci testnet dari environment variable.

    Raises:
        CredentialsError: Salah satu nilai kosong atau memuat spasi. Pesannya tidak pernah memuat nilai kunci.
    """
    source = os.environ if env is None else env
    key = str(source.get(ENV_KEY, "")).strip()
    secret = str(source.get(ENV_SECRET, "")).strip()
    missing = [name for name, value in ((ENV_KEY, key), (ENV_SECRET, secret)) if not value]
    if missing:
        raise CredentialsError(
            f"Environment variable {' dan '.join(missing)} belum diisi. Buat kunci di Binance Demo Trading "
            "(menu API Management), lalu set kedua variabel itu di terminal yang menjalankan sesi. Jangan "
            "menaruhnya di file yang ikut di-commit."
        )
    if any(ch.isspace() for ch in key + secret) or not (key + secret).isascii():
        raise CredentialsError(f"Nilai {ENV_KEY} atau {ENV_SECRET} memuat spasi atau karakter tidak wajar.")
    return Credentials(key, secret)


def sign(payload: str, secret: str) -> str:
    """Tanda tangan HMAC SHA256 (heksadesimal) untuk `payload` (seluruh parameter permintaan)."""
    return hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()


def _decimal(value: Any, name: str) -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise DataSourceError(f"Jawaban Binance: {name} bukan angka") from exc
    if not number.is_finite():
        raise DataSourceError(f"Jawaban Binance: {name} bukan angka terhingga")
    return number


def _order_result(data: Any) -> OrderResult:
    if not isinstance(data, dict) or "clientOrderId" not in data or "status" not in data:
        raise DataSourceError("Jawaban order Binance tidak berbentuk seperti yang didokumentasikan")
    order_id = data.get("orderId")
    price = data.get("avgPrice")
    stamp = data.get("updateTime")
    return OrderResult(
        client_id=str(data["clientOrderId"]),
        order_id=int(order_id) if isinstance(order_id, int) and not isinstance(order_id, bool) else None,
        status=str(data["status"]),
        executed_qty=_decimal(data.get("executedQty", "0"), "executedQty"),
        avg_price=float(_decimal(price, "avgPrice")) if price not in (None, "") else 0.0,
        time_ms=int(stamp) if isinstance(stamp, int) and not isinstance(stamp, bool) else None,
    )


def _stop_result(data: Any) -> StopResult:
    if not isinstance(data, dict) or "clientAlgoId" not in data or "algoStatus" not in data:
        raise DataSourceError("Jawaban order stop Binance tidak berbentuk seperti yang didokumentasikan")
    algo_id = data.get("algoId")
    price = data.get("actualPrice")
    trigger = data.get("triggerPrice")
    stamp = data.get("updateTime")
    actual = data.get("actualOrderId")
    return StopResult(
        client_id=str(data["clientAlgoId"]),
        algo_id=int(algo_id) if isinstance(algo_id, int) and not isinstance(algo_id, bool) else None,
        status=str(data["algoStatus"]),
        trigger_price=_decimal(trigger, "triggerPrice") if trigger not in (None, "") else Decimal(0),
        actual_order_id="" if actual in (None, "") else str(actual),
        actual_price=float(_decimal(price, "actualPrice")) if price not in (None, "") else 0.0,
        time_ms=int(stamp) if isinstance(stamp, int) and not isinstance(stamp, bool) else None,
        side=str(data.get("side") or ""),
    )


class SignedClient:
    """Client REST bertanda tangan untuk testnet futures.

    Args:
        credentials: Kunci testnet (lihat `load_credentials`).
        market: Harus pasar testnet futures. Pasar lain ditolak.
        session: Objek dengan metode `request(method, url, headers=..., timeout=..., allow_redirects=False)`,
            mis. `requests.Session()`. Di tes diisi sesi tiruan.
        timeout: Batas waktu per permintaan (detik).
        recv_window: Masa berlaku permintaan (milidetik), 1 sampai 60000.
        max_retries: Berapa kali permintaan BACA dicoba lagi. Order tidak dicoba lagi kecuali pasti gagal.
        backoff_base, backoff_max: Jeda mundur bertahap (detik).
        sleep, now: Fungsi tidur dan jam (detik epoch); diganti di tes.

    Raises:
        LiveTradingBlocked: `market` bukan testnet futures atau alamatnya bukan alamat testnet resmi.
    """

    # Alamat tujuan ditulis tetap di kelas (bukan dibaca dari objek pasar) supaya tidak bisa dibelokkan.
    REST_BASE: ClassVar[str] = TESTNET_REST_BASE
    KEY_HINT: ClassVar[str] = _KEY_HINT

    def __init__(
        self,
        credentials: Credentials,
        market: str | BinanceMarket = "futures_testnet",
        *,
        session: Any = None,
        timeout: float = 10.0,
        recv_window: int = 5000,
        max_retries: int = 3,
        backoff_base: float = 0.5,
        backoff_max: float = 8.0,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], float] = time.time,
    ) -> None:
        self.market = get_market(market)
        self._check_market()
        if not 1 <= recv_window <= RECV_WINDOW_MAX:
            raise ValueError(f"recv_window harus 1 sampai {RECV_WINDOW_MAX} milidetik")
        if max_retries < 0:
            raise ValueError("max_retries tidak boleh negatif")
        self._credentials = credentials
        self.timeout = timeout
        self.recv_window = int(recv_window)
        self.max_retries = int(max_retries)
        self.backoff_base = backoff_base
        self.backoff_max = backoff_max
        self.time_offset_ms: int | None = None
        self.request_count = 0
        self.order_count_10s: int | None = None
        self.order_count_1m: int | None = None
        self._session = session
        self._sleep = sleep
        self._now = now

    def __repr__(self) -> str:
        return f"{type(self).__name__}(market={self.market.key!r})"

    def _check_market(self) -> None:
        """Pagar pasar: kelas ini hanya menerima testnet futures. Kelas uang asli punya pagarnya sendiri."""
        if (
            type(self).REST_BASE != TESTNET_REST_BASE
            or not self.market.is_testnet
            or self.market.key != "futures_testnet"
            or self.market.rest_base != TESTNET_REST_BASE
        ):
            raise LiveTradingBlocked(
                f"Client bertanda tangan ini hanya untuk testnet futures ({TESTNET_REST_BASE}); "
                f"'{self.market.key}' ditolak. Order sungguhan hanya lewat `RealMoneyClient` (tiket order manual)."
            )

    # ------------------------------------------------------------------ dasar
    def _http(self) -> Any:
        if self._session is not None:
            return self._session
        if requests is None:  # pragma: no cover
            raise DataSourceError("Library `requests` belum terpasang. `pip install requests`.")
        self._session = requests.Session()
        return self._session

    def _backoff(self, attempt: int) -> float:
        return float(min(self.backoff_max, self.backoff_base * (2**attempt)))

    def sync_time(self) -> int:
        """Samakan jam dengan server (`GET /fapi/v1/time`). Mengembalikan selisih dalam milidetik."""
        sent = self._now()
        data = self._call("GET", "/fapi/v1/time", {}, signed=False, order=False)
        received = self._now()
        if not isinstance(data, dict) or isinstance(data.get("serverTime"), bool):
            raise DataSourceError("Jawaban waktu server Binance tidak berbentuk seperti yang didokumentasikan")
        try:
            server = int(data["serverTime"])
        except (KeyError, TypeError, ValueError) as exc:
            raise DataSourceError("Jawaban waktu server Binance tidak memuat serverTime") from exc
        self.time_offset_ms = server - int((sent + received) / 2 * 1000)
        return self.time_offset_ms

    def _safe(self, text: str) -> str:
        """Pesan dari bursa yang aman ditulis ke layar dan catatan: tanpa kunci dan tanpa tanda tangan."""
        shown = str(text)
        for secret in (self._credentials.api_key, self._credentials.secret):
            shown = shown.replace(secret, "***")
        return _SIGNATURE.sub("signature=***", shown)[:200]

    def _url(self, path: str, params: Mapping[str, Any], signed: bool) -> str:
        if not path.startswith("/fapi/"):
            raise LiveTradingBlocked(f"Jalur {path!r} bukan jalur futures")
        query = dict(params)
        if signed:
            if self.time_offset_ms is None:
                self.sync_time()
            query["recvWindow"] = self.recv_window
            query["timestamp"] = int(self._now() * 1000) + int(self.time_offset_ms or 0)
        text = urlencode(query)
        if signed:
            text += "&signature=" + sign(text, self._credentials.secret)
        # Alamat diambil dari kelas (bukan dari objek pasar atau atribut objek) supaya tidak bisa dibelokkan.
        return type(self).REST_BASE + path + ("?" + text if text else "")

    def _call(
        self, method: str, path: str, params: Mapping[str, Any], *, signed: bool = True, order: bool = False
    ) -> Any:
        """Kirim satu permintaan. `order=True` = permintaan yang mengubah keadaan (tidak dicoba ulang membabi buta)."""
        headers = {"X-MBX-APIKEY": self._credentials.api_key} if signed else {}
        last_error = ""
        resynced = False
        attempt = 0
        while attempt <= self.max_retries:
            url = self._url(path, params, signed)
            self.request_count += 1
            try:
                resp = self._http().request(method, url, headers=headers, timeout=self.timeout, allow_redirects=False)
            except Exception as exc:  # gangguan jaringan atau timeout
                if _is_programming_error(exc):
                    raise
                last_error = type(exc).__name__  # tanpa isi pesan: bisa memuat URL bertanda tangan
                if order:
                    raise OrderUnknown(f"Koneksi gagal saat mengirim {method} {path} ({last_error})") from None
                self._sleep(self._backoff(attempt))
                attempt += 1
                continue

            status = int(resp.status_code)
            for name, field in (
                ("x-mbx-order-count-10s", "order_count_10s"),
                ("x-mbx-order-count-1m", "order_count_1m"),
            ):
                raw = _header(resp, name)
                if raw is not None and raw.isdigit():
                    setattr(self, field, int(raw))
            if status == 200:
                try:
                    return resp.json()
                except ValueError:
                    if order:  # permintaan diterima tetapi jawabannya rusak: order mungkin sudah jalan
                        raise OrderUnknown(f"Jawaban Binance untuk {method} {path} tidak terbaca") from None
                    raise DataSourceError(f"Jawaban Binance untuk {path} bukan JSON") from None

            code, message = _error_payload(resp)  # hanya pesan JSON; isi jawaban lain tidak disalin
            body = self._safe(message)
            error = OrderRejected if order else BinanceRequestError
            if status == 418:
                raise IPBannedError(f"Binance memblokir IP ini (HTTP 418). Berhenti mengirim permintaan. {body}")
            if status == 451:
                raise RegionBlockedError(f"Binance menolak akses dari lokasi atau jaringan ini (HTTP 451). {body}")
            if 300 <= status < 400:  # pengalihan tidak diikuti: tujuan permintaan bertanda tangan tidak boleh berubah
                raise error(
                    f"Binance menjawab pengalihan (HTTP {status}) untuk {path}; tidak diikuti.",
                    code=None,
                    status=status,
                )
            if code == _CODE_TIMESTAMP and not resynced:
                resynced = True  # jam bergeser: samakan lagi lalu ulangi sekali (permintaan tadi tidak dijalankan)
                self.sync_time()
                continue
            if code in _CODES_KEY:
                raise error(
                    f"Binance HTTP {status} untuk {path}: {body}. {type(self).KEY_HINT}", code=code, status=status
                )
            if order:
                if code in _CODES_UNKNOWN:
                    raise OrderUnknown(f"Binance kode {code} untuk {path}: nasib permintaan tidak diketahui. {body}")
                sure = code == _CODE_THROTTLED or (
                    status == 503 and message.strip().rstrip(".").lower() == _SURE_FAILURE
                )
                if sure:  # bursa menyatakan pasti tidak dijalankan: aman dicoba lagi
                    last_error = f"HTTP {status}. {body}"
                    self._sleep(self._backoff(attempt))
                    attempt += 1
                    continue
                if status == 429:
                    raise OrderRejected(f"Batas laju Binance (HTTP 429) untuk {path}: {body}", code=code, status=status)
                if status >= 500 or status == 408 or status < 300:
                    raise OrderUnknown(f"Binance HTTP {status} untuk {path}: nasib permintaan tidak diketahui. {body}")
                raise OrderRejected(f"Binance HTTP {status} untuk {path}: {body}", code=code, status=status)
            if status == 429:
                asked = _header(resp, "retry-after")
                wait = float(asked) if asked is not None and asked.isdigit() else 0.0
                if wait > RETRY_AFTER_MAX:
                    raise RateLimitError(f"Binance meminta menunggu {wait:.0f} detik (HTTP 429) untuk {path}. {body}")
                last_error = f"HTTP 429 rate limit. {body}"
                self._sleep(max(wait, self._backoff(attempt)))
                attempt += 1
                continue
            if status in _RETRYABLE_STATUS:
                last_error = f"HTTP {status}. {body}"
                self._sleep(self._backoff(attempt))
                attempt += 1
                continue
            raise BinanceRequestError(f"Binance HTTP {status} untuk {path}: {body}", code=code, status=status)

        if order:  # hanya sampai di sini bila bursa berkali-kali menyatakan pasti gagal
            raise OrderRejected(f"Binance tidak menjalankan {method} {path} setelah {attempt} percobaan. {last_error}")
        if last_error.startswith("HTTP 429"):
            raise RateLimitError(f"Binance masih membatasi setelah {attempt} percobaan. {last_error}")
        raise DataSourceError(f"Binance tidak bisa dihubungi setelah {attempt} percobaan. {last_error}")

    # ------------------------------------------------------------------ baca
    def hedge_mode(self) -> bool:
        """True bila akun memakai mode hedge (dua arah). `GET /fapi/v1/positionSide/dual`, bobot 30."""
        data = self._call("GET", "/fapi/v1/positionSide/dual", {})
        if not isinstance(data, dict) or "dualSidePosition" not in data:
            raise DataSourceError("Jawaban mode posisi Binance tidak memuat dualSidePosition")
        value = data["dualSidePosition"]
        return value if isinstance(value, bool) else str(value).strip().lower() == "true"

    def position_amount(self, symbol: str) -> Decimal:
        """Jumlah posisi bertanda untuk satu simbol (positif LONG, negatif SHORT). `GET /fapi/v3/positionRisk`.

        Endpoint ini hanya mengembalikan simbol yang punya posisi atau order terbuka; daftar kosong = 0.
        """
        data = self._call("GET", "/fapi/v3/positionRisk", {"symbol": symbol})
        if not isinstance(data, list):
            raise DataSourceError("Jawaban posisi Binance bukan daftar")
        total = Decimal(0)
        for row in data:
            if isinstance(row, dict) and row.get("symbol") == symbol:
                total += _decimal(row.get("positionAmt", "0"), "positionAmt")
        return total

    def open_order_count(self, symbol: str) -> int:
        """Jumlah order BIASA yang terbuka untuk satu simbol (`GET /fapi/v1/openOrders`).

        Order bersyarat (stop) dihitung terpisah lewat `open_stop_ids`.
        """
        plain = self._call("GET", "/fapi/v1/openOrders", {"symbol": symbol})
        if not isinstance(plain, list):
            raise DataSourceError("Jawaban order terbuka Binance bukan daftar")
        return len(plain)

    def open_stop_ids(self, symbol: str) -> list[str]:
        """Nomor klien semua order bersyarat yang terbuka untuk satu simbol (`GET /fapi/v1/openAlgoOrders`)."""
        algo = self._call("GET", "/fapi/v1/openAlgoOrders", {"symbol": symbol})
        if not isinstance(algo, list):
            raise DataSourceError("Jawaban order bersyarat terbuka Binance bukan daftar")
        return [str(row.get("clientAlgoId", "")) if isinstance(row, dict) else "" for row in algo]

    def open_stops(self, symbol: str) -> list[dict[str, Any]]:
        """Order bersyarat yang terbuka untuk satu simbol, baris mentah (`GET /fapi/v1/openAlgoOrders`, bobot 1).

        Kolom yang dipakai pemanggil: `clientAlgoId`, `orderType`, `side`, `triggerPrice`, `closePosition`,
        `quantity`, `algoStatus`, `createTime`.
        """
        algo = self._call("GET", "/fapi/v1/openAlgoOrders", {"symbol": symbol})
        if not isinstance(algo, list):
            raise DataSourceError("Jawaban order bersyarat terbuka Binance bukan daftar")
        return [row for row in algo if isinstance(row, dict)]

    def available_balance(self, asset: str = "USDT") -> Decimal | None:
        """Saldo yang bisa dipakai untuk satu aset (`GET /fapi/v3/balance`). None bila aset tidak ada."""
        data = self._call("GET", "/fapi/v3/balance", {})
        if not isinstance(data, list):
            raise DataSourceError("Jawaban saldo Binance bukan daftar")
        for row in data:
            if isinstance(row, dict) and row.get("asset") == asset:
                return _decimal(row.get("availableBalance", "0"), "availableBalance")
        return None

    def find_order(self, *, symbol: str, client_id: str) -> OrderResult | None:
        """Cari order lewat nomor buatan klien (`GET /fapi/v1/order`). None bila bursa tidak mengenalnya."""
        try:
            data = self._call("GET", "/fapi/v1/order", {"symbol": symbol, "origClientOrderId": client_id})
        except BinanceRequestError as exc:
            if exc.code == _CODE_NO_ORDER:
                return None
            raise
        return _order_result(data)

    def find_stop(self, *, client_id: str) -> StopResult | None:
        """Cari order stop lewat nomor buatan klien (`GET /fapi/v1/algoOrder`). None bila bursa tidak mengenalnya.

        Endpoint ini tidak memakai parameter `symbol`. Dokumentasi tidak menyebut kode error untuk nomor yang
        tidak dikenal; kode umum "order tidak ada" (-2013) dianggap tidak dikenal, kode lain diteruskan.
        """
        try:
            data = self._call("GET", "/fapi/v1/algoOrder", {"clientAlgoId": client_id})
        except BinanceRequestError as exc:
            if exc.code == _CODE_NO_ORDER:
                return None
            raise
        return _stop_result(data)

    # ------------------------------------------------------------------ order
    def market_order(self, *, symbol: str, side: str, quantity: str, reduce_only: bool, client_id: str) -> OrderResult:
        """Kirim satu order MARKET mode satu arah (`POST /fapi/v1/order`).

        Raises:
            OrderRejected: Bursa menyatakan order tidak dijalankan.
            OrderUnknown: Tidak diketahui apakah order dijalankan. JANGAN kirim ulang; pakai `find_order`.
        """
        if side not in ("BUY", "SELL"):
            raise ValueError("side harus BUY atau SELL")
        params: dict[str, Any] = {
            "symbol": symbol,
            "side": side,
            "type": "MARKET",
            "quantity": quantity,
            "newClientOrderId": client_id,
            "newOrderRespType": "RESULT",
        }
        if reduce_only:
            params["reduceOnly"] = "true"
        return _order_result(self._call("POST", "/fapi/v1/order", params, order=True))

    def limit_order(
        self,
        *,
        symbol: str,
        side: str,
        quantity: str,
        price: str,
        time_in_force: str,
        reduce_only: bool,
        client_id: str,
    ) -> OrderResult:
        """Kirim satu order LIMIT mode satu arah (`POST /fapi/v1/order`; `timeInForce`, `quantity`, `price` wajib).

        `time_in_force`: GTC (menunggu sampai terisi atau dibatalkan), IOC, FOK, atau GTX (post only: ditolak bila
        akan langsung terisi).

        Raises:
            OrderRejected: Bursa menyatakan order tidak dijalankan.
            OrderUnknown: Tidak diketahui apakah order dijalankan. JANGAN kirim ulang; pakai `find_order`.
        """
        if side not in ("BUY", "SELL"):
            raise ValueError("side harus BUY atau SELL")
        if time_in_force not in TIME_IN_FORCE:
            raise ValueError(f"time_in_force harus salah satu dari {', '.join(TIME_IN_FORCE)}")
        params: dict[str, Any] = {
            "symbol": symbol,
            "side": side,
            "type": "LIMIT",
            "timeInForce": time_in_force,
            "quantity": quantity,
            "price": price,
            "newClientOrderId": client_id,
            "newOrderRespType": "RESULT",
        }
        if reduce_only:
            params["reduceOnly"] = "true"
        return _order_result(self._call("POST", "/fapi/v1/order", params, order=True))

    def cancel_order(self, *, symbol: str, order_id: int) -> OrderResult:
        """Batalkan satu order biasa yang masih terbuka (`DELETE /fapi/v1/order`).

        Raises:
            OrderRejected: Bursa menolak (mis. kode -2011: order sudah terisi atau sudah batal).
            OrderUnknown: Tidak diketahui apakah pembatalan dijalankan; muat ulang daftar order.
        """
        data = self._call("DELETE", "/fapi/v1/order", {"symbol": symbol, "orderId": int(order_id)}, order=True)
        return _order_result(data)

    def open_orders(self, symbol: str) -> list[dict[str, Any]]:
        """Order BIASA yang terbuka untuk satu simbol (`GET /fapi/v1/openOrders`, bobot 1), apa adanya dari bursa."""
        data = self._call("GET", "/fapi/v1/openOrders", {"symbol": symbol})
        if not isinstance(data, list):
            raise DataSourceError("Jawaban order terbuka Binance bukan daftar")
        return [row for row in data if isinstance(row, dict)]

    def positions(self, symbol: str) -> list[dict[str, Any]]:
        """Baris posisi satu simbol (`GET /fapi/v3/positionRisk`, bobot 5), apa adanya dari bursa.

        Daftar kosong = tidak ada posisi maupun order terbuka. Mode satu arah memberi satu baris `positionSide=BOTH`.
        """
        data = self._call("GET", "/fapi/v3/positionRisk", {"symbol": symbol})
        if not isinstance(data, list):
            raise DataSourceError("Jawaban posisi Binance bukan daftar")
        return [row for row in data if isinstance(row, dict) and row.get("symbol") == symbol]

    def mark_price(self, symbol: str) -> Decimal:
        """Mark price satu simbol (`GET /fapi/v1/premiumIndex`, publik, bobot 1)."""
        data = self._call("GET", "/fapi/v1/premiumIndex", {"symbol": symbol}, signed=False)
        if not isinstance(data, dict) or "markPrice" not in data:
            raise DataSourceError("Jawaban mark price Binance tidak memuat markPrice")
        price = _decimal(data["markPrice"], "markPrice")
        if price <= 0:
            raise DataSourceError("Mark price Binance tidak positif")
        return price

    def place_stop(self, *, symbol: str, side: str, trigger_price: str, client_id: str) -> StopResult:
        """Pasang satu order stop pelindung (`POST /fapi/v1/algoOrder`, `STOP_MARKET`, `closePosition=true`).

        Bila terpicu, order ini menutup SELURUH posisi simbol itu (SELL menutup LONG, BUY menutup SHORT) dan tidak
        bisa membuka posisi. Harga pemicu dibandingkan dengan harga kontrak terakhir (`CONTRACT_PRICE`), sama
        dengan harga candle yang dipakai akun paper.

        Raises:
            OrderRejected: Bursa menyatakan order tidak dipasang (mis. -2021: harga pemicu sudah terlewati).
            OrderUnknown: Tidak diketahui apakah order terpasang. JANGAN kirim ulang; pakai `find_stop`.
            DataSourceError: Jawaban bursa tidak bisa dibaca. Perlakukan sama dengan `OrderUnknown`.
        """
        if side not in ("BUY", "SELL"):
            raise ValueError("side harus BUY atau SELL")
        params: dict[str, Any] = {
            "algoType": "CONDITIONAL",
            "symbol": symbol,
            "side": side,
            "type": "STOP_MARKET",
            "triggerPrice": trigger_price,
            "closePosition": "true",
            "workingType": "CONTRACT_PRICE",
            "clientAlgoId": client_id,
        }
        return _stop_result(self._call("POST", "/fapi/v1/algoOrder", params, order=True))

    def place_take_profit(self, *, symbol: str, side: str, trigger_price: str, client_id: str) -> StopResult:
        """Pasang satu order take profit (`POST /fapi/v1/algoOrder`, `TAKE_PROFIT_MARKET`, `closePosition=true`).

        Sama persis dengan `place_stop` kecuali `type`. SELL (menutup LONG) terpicu bila harga kontrak terakhir >=
        pemicu; BUY (menutup SHORT) bila harga <= pemicu. Bila terpicu, order ini menutup SELURUH posisi simbol itu
        dan tidak bisa membuka posisi. Dicari dan dibatalkan lewat `find_stop` dan `cancel_stop` (nomor klien yang
        sama dipakai semua order bersyarat).

        Raises:
            OrderRejected: Bursa menyatakan order tidak dipasang (mis. -2021: harga pemicu sudah terlewati).
            OrderUnknown: Tidak diketahui apakah order terpasang. JANGAN kirim ulang; pakai `find_stop`.
            DataSourceError: Jawaban bursa tidak bisa dibaca. Perlakukan sama dengan `OrderUnknown`.
        """
        if side not in ("BUY", "SELL"):
            raise ValueError("side harus BUY atau SELL")
        params: dict[str, Any] = {
            "algoType": "CONDITIONAL",
            "symbol": symbol,
            "side": side,
            "type": "TAKE_PROFIT_MARKET",
            "triggerPrice": trigger_price,
            "closePosition": "true",
            "workingType": "CONTRACT_PRICE",
            "clientAlgoId": client_id,
        }
        return _stop_result(self._call("POST", "/fapi/v1/algoOrder", params, order=True))

    def cancel_stop(self, *, client_id: str) -> None:
        """Batalkan satu order stop (`DELETE /fapi/v1/algoOrder`).

        Raises:
            OrderRejected: Bursa menyatakan pembatalan tidak dijalankan (mis. order sudah terpicu atau sudah batal).
            OrderUnknown: Tidak diketahui apakah pembatalan dijalankan. Periksa lewat `find_stop`.
        """
        data = self._call("DELETE", "/fapi/v1/algoOrder", {"clientAlgoId": client_id}, order=True)
        code = data.get("code") if isinstance(data, dict) else None
        if str(code) != "200":
            raise OrderUnknown("Jawaban pembatalan order stop Binance tidak berbentuk seperti yang didokumentasikan")


__all__ = [
    "ENV_KEY",
    "ENV_SECRET",
    "TESTNET_HOSTS",
    "TESTNET_REST_BASE",
    "TIME_IN_FORCE",
    "Credentials",
    "CredentialsError",
    "LiveTradingBlocked",
    "OrderRejected",
    "OrderResult",
    "OrderUnknown",
    "STOP_FIRED",
    "STOP_GONE",
    "STOP_WAITING",
    "SignedClient",
    "StopResult",
    "load_credentials",
    "sign",
]
