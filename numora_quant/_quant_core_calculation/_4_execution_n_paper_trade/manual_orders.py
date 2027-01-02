"""Tiket order manual: order yang diklik pemilik sendiri di halaman Execution (Long/Short, Market/Limit).

Ini satu-satunya jalur di Numora yang bisa mengirim order ke AKUN ASLI, dan hanya untuk order manual. Pemilik
memberi izin eksplisit pada 2 Jan 2027 (`docs/PROGRESS.md`). Strategi dan engine sesi tidak memakai modul ini.

Dua akun tujuan:

- `demo`: Binance Demo Trading (uang mainan), kunci `BINANCE_TESTNET_API_KEY` / `BINANCE_TESTNET_API_SECRET`.
- `real`: akun asli, kunci `BINANCE_API_KEY` / `BINANCE_API_SECRET`, dan hanya tersedia bila pemilik menyalakan
  `NUMORA_REAL_MONEY=1` di mesinnya.

Urutan kerja satu order: isian diperiksa dan dibulatkan menurut aturan bursa (`build_ticket`), pemilik meninjau
ringkasannya, lalu `ManualDesk.submit` mencatat niat order ke `orders.jsonl` SEBELUM mengirim, mengirim SATU
kali, dan mencatat hasilnya. Order yang nasibnya tidak diketahui tidak pernah dikirim ulang; ia ditanyakan ke
bursa lewat nomor order buatan klien.

Batasan versi ini (asumsi ditulis eksplisit): hanya mode posisi satu arah (One-way; akun Hedge Mode ditolak),
hanya order MARKET dan LIMIT (GTC atau post only), tanpa stop/take profit, tanpa pengaturan leverage dan jenis
margin (keduanya mengikuti setelan akun di Binance). Tidak ada rumus untung rugi di sini: angka posisi disalin
dari jawaban bursa.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Protocol

from .._1_data_n_research.io.base import DataSourceError
from .._1_data_n_research.io.binance_client import BinanceRequestError, IPBannedError, RegionBlockedError
from .._1_data_n_research.io.binance_real import (
    ENV_REAL_ENABLE,
    ENV_REAL_KEY,
    ENV_REAL_SECRET,
    RealMoneyClient,
    load_real_credentials,
    real_money_enabled,
)
from .._1_data_n_research.io.binance_signed import (
    ENV_KEY,
    ENV_SECRET,
    CredentialsError,
    LiveTradingBlocked,
    OrderRejected,
    OrderResult,
    OrderUnknown,
    SignedClient,
    load_credentials,
)
from .._2_strategy.risk.filters import fetch_symbol_filters
from .._2_strategy.risk.models import SymbolFilters
from .._2_strategy.risk.sizing import floor_to_step
from .journal import DEFAULT_RUNTIME_DIR
from .session_view import wita

ACCOUNT_DEMO = "demo"
ACCOUNT_REAL = "real"
ACCOUNT_LABELS = {ACCOUNT_DEMO: "Demo Trading (uang mainan)", ACCOUNT_REAL: "Akun asli (uang sungguhan)"}
DEFAULT_DESK_DIR = DEFAULT_RUNTIME_DIR.parent / "manual"  # runtime/manual/<akun>/orders.jsonl
KILL_NAME = "KILL"
JOURNAL_NAME = "orders.jsonl"
ENV_MAX_NOTIONAL = "NUMORA_MAX_ORDER_USDT"
DEFAULT_MAX_NOTIONAL = Decimal("500")  # batas nilai satu order pembuka (USDT); pagar salah ketik, bukan saran
REVIEW_TTL_S = 60.0  # tinjauan lebih tua dari ini harus diulang: harga acuannya sudah basi
FILTERS_TTL_S = 600.0
SIDES = {"BUY": "Long (beli)", "SELL": "Short (jual)"}
KINDS = ("MARKET", "LIMIT")
UNIT_BASE = "base"
UNIT_QUOTE = "quote"
_SYMBOL = re.compile(r"^[A-Z0-9]{5,20}$")
_NUMBER = re.compile(r"^\d+(\.\d+)?$")
_CODE_REDUCE_ONLY = -2022
_CODE_NO_CANCEL = -2011

USAGE_NOTE = (
    "Kegunaan: mengirim order Long atau Short sendiri dari layar ini, seperti panel order Binance. Cara pakai: "
    "pilih akun, isi ukuran, klik Tinjau, baca ringkasannya, lalu klik Kirim. Batasan: hanya Market dan Limit, "
    "mode posisi satu arah, tanpa stop/take profit; leverage dan jenis margin mengikuti setelan akun di Binance. "
    "Ini alat kirim order, bukan saran masuk pasar: semua strategi di Numora masih berstatus belum layak."
)


class TicketError(ValueError):
    """Isian tiket order tidak bisa dijadikan order. Pesannya ditampilkan apa adanya ke pemilik."""


class DeskClient(Protocol):
    """Bagian `SignedClient` yang dipakai meja order (di tes diganti tiruan)."""

    def hedge_mode(self) -> bool: ...
    def mark_price(self, symbol: str) -> Decimal: ...
    def available_balance(self, asset: str = "USDT") -> Decimal | None: ...
    def positions(self, symbol: str) -> list[dict[str, Any]]: ...
    def open_orders(self, symbol: str) -> list[dict[str, Any]]: ...
    def find_order(self, *, symbol: str, client_id: str) -> OrderResult | None: ...
    def market_order(
        self, *, symbol: str, side: str, quantity: str, reduce_only: bool, client_id: str
    ) -> OrderResult: ...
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
    ) -> OrderResult: ...
    def cancel_order(self, *, symbol: str, order_id: int) -> OrderResult: ...


@dataclass(frozen=True)
class Ticket:
    """Satu order yang sudah diperiksa dan dibulatkan, siap ditinjau lalu dikirim.

    Attributes:
        account: `demo` atau `real`.
        symbol, side, kind: Simbol, BUY/SELL, MARKET/LIMIT.
        quantity: Jumlah aset dasar, sudah kelipatan step bursa.
        price: Harga limit (kelipatan tick); None untuk MARKET.
        time_in_force: GTC atau GTX (post only) untuk LIMIT; kosong untuk MARKET.
        reduce_only: True = hanya boleh mengurangi posisi.
        ref_price: Harga untuk menaksir nilai order: harga limit, atau mark price saat ditinjau untuk MARKET.
        notional: `quantity x ref_price` (taksiran untuk MARKET).
        client_id: Nomor order buatan klien; dipakai menanyakan nasib order.
        created_s: Waktu ditinjau (detik epoch).
        notes: Catatan untuk pemilik (pembulatan, order limit yang akan langsung terisi, dan sejenisnya).
    """

    account: str
    symbol: str
    side: str
    kind: str
    quantity: Decimal
    price: Decimal | None
    time_in_force: str
    reduce_only: bool
    ref_price: Decimal
    notional: Decimal
    client_id: str
    created_s: float
    notes: tuple[str, ...] = ()

    def summary(self) -> str:
        """Ringkasan satu baris untuk layar tinjau dan jurnal."""
        kind = "MARKET" if self.kind == "MARKET" else f"LIMIT @ {show(self.price)}"
        extra = []
        if self.time_in_force == "GTX":
            extra.append("post only")
        if self.reduce_only:
            extra.append("reduce only")
        tail = f" ({', '.join(extra)})" if extra else ""
        approx = "sekitar " if self.kind == "MARKET" else ""
        return (
            f"{SIDES[self.side]} {show(self.quantity)} {self.symbol} {kind}{tail}, nilai {approx}"
            f"{show(self.notional, 2)} USDT"
        )

    def to_record(self) -> dict[str, Any]:
        return {
            "account": self.account,
            "symbol": self.symbol,
            "side": self.side,
            "kind": self.kind,
            "quantity": plain(self.quantity),
            "price": None if self.price is None else plain(self.price),
            "time_in_force": self.time_in_force,
            "reduce_only": self.reduce_only,
            "ref_price": plain(self.ref_price),
            "client_id": self.client_id,
        }


@dataclass(frozen=True)
class Outcome:
    """Hasil satu tindakan meja order.

    Attributes:
        state: `sent` (bursa menerima), `rejected` (bursa menolak, tidak dijalankan), `blocked` (ditahan Numora,
            tidak dikirim), atau `unknown` (nasib tidak diketahui; periksa di Binance sebelum mengulang).
        text: Kalimat untuk pemilik.
        order: Keadaan order menurut bursa, bila ada.
    """

    state: str
    text: str
    order: OrderResult | None = None

    @property
    def ok(self) -> bool:
        return self.state == "sent"


@dataclass(frozen=True)
class DeskSnapshot:
    """Keadaan akun untuk satu simbol, sudah berbentuk teks untuk layar."""

    account: str
    symbol: str
    read_at: str
    hedge: bool
    kill: bool
    summary: dict[str, str] = field(default_factory=dict)
    orders: list[dict[str, str]] = field(default_factory=list)


# ---------------------------------------------------------------------- angka
def show(value: Decimal | None, places: int | None = None) -> str:
    """Angka sebagai teks biasa (tanpa notasi ilmiah); `places` = jumlah desimal tetap."""
    if value is None:
        return "-"
    if places is not None:
        return f"{value.quantize(Decimal(1).scaleb(-places)):,.{places}f}"
    text = f"{value:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def show_price(value: Decimal | None) -> str:
    """Harga untuk layar: pemisah ribuan, minimal dua desimal, desimal asli dipertahankan untuk koin murah."""
    if value is None:
        return "-"
    text = f"{value:,f}"
    whole, _, frac = text.partition(".")
    frac = frac.rstrip("0")
    return f"{whole}.{frac.ljust(2, '0')}"


def plain(value: Decimal) -> str:
    """Angka untuk dikirim ke bursa dan ditulis ke jurnal: desimal biasa, tidak pernah notasi ilmiah (`1E+3`)."""
    return f"{value:f}"


def parse_number(text: Any, name: str) -> Decimal:
    """Baca angka positif dari isian. Hanya digit dan satu titik desimal; koma ditolak supaya tidak salah baca."""
    raw = str(text or "").strip()
    if not raw:
        raise TicketError(f"{name} belum diisi.")
    if "," in raw:
        raise TicketError(f"{name}: pakai titik untuk desimal dan jangan pakai pemisah ribuan (contoh 0.01).")
    if not _NUMBER.match(raw):
        raise TicketError(f"{name} harus angka positif, contoh 0.01.")
    try:
        number = Decimal(raw)
    except InvalidOperation as exc:  # pragma: no cover - sudah disaring pola
        raise TicketError(f"{name} harus angka.") from exc
    if number <= 0:
        raise TicketError(f"{name} harus lebih dari 0.")
    return number


def clean_symbol(text: Any) -> str:
    symbol = str(text or "").strip().upper()
    if not _SYMBOL.match(symbol):
        raise TicketError("Simbol harus huruf besar dan angka saja, contoh BTCUSDT.")
    return symbol


def new_client_id(account: str, now_s: float) -> str:
    """Nomor order buatan klien: `nm-<d|r>-<waktu ms>-<acak>`, memenuhi pola Binance `^[.A-Z:/a-z0-9_-]{1,36}$`."""
    return f"nm-{account[:1]}-{int(now_s * 1000)}-{secrets.token_hex(3)}"


def default_max_notional(env: Mapping[str, str] | None = None) -> Decimal:
    """Batas nilai per order bawaan: `NUMORA_MAX_ORDER_USDT` bila diisi angka positif, selain itu 500."""
    source = os.environ if env is None else env
    try:
        return parse_number(source.get(ENV_MAX_NOTIONAL, ""), ENV_MAX_NOTIONAL)
    except TicketError:
        return DEFAULT_MAX_NOTIONAL


def build_ticket(
    form: Mapping[str, Any],
    *,
    account: str,
    filters: SymbolFilters,
    mark_price: Decimal,
    now_s: float,
    client_id: str | None = None,
) -> Ticket:
    """Periksa isian tiket dan bulatkan menurut aturan bursa. Tidak menyentuh jaringan.

    Args:
        form: `symbol`, `side` (BUY/SELL), `kind` (MARKET/LIMIT), `size`, `unit` (`base` = aset dasar, `quote` =
            USDT), `price` (LIMIT), `post_only`, `reduce_only`, `max_notional` (batas nilai per order, USDT).
        account: `demo` atau `real`.
        filters: Aturan bursa untuk jenis order ini (MARKET memakai `MARKET_LOT_SIZE` bila ada).
        mark_price: Mark price saat ini; penaksir nilai order MARKET dan pembanding harga limit.
        now_s: Waktu tinjau (detik epoch).
        client_id: Nomor order; kosong = dibuat baru.

    Raises:
        TicketError: Isian tidak sah; pesannya menjelaskan apa yang harus diubah.
    """
    if account not in ACCOUNT_LABELS:
        raise TicketError("Akun tujuan tidak dikenal.")
    symbol = clean_symbol(form.get("symbol"))
    if filters.symbol != symbol:
        raise TicketError(f"Aturan bursa yang dimuat untuk {filters.symbol}, bukan {symbol}. Tinjau ulang.")
    side = str(form.get("side", "")).upper()
    kind = str(form.get("kind", "")).upper()
    if side not in SIDES:
        raise TicketError("Pilih Long atau Short.")
    if kind not in KINDS:
        raise TicketError("Jenis order harus Market atau Limit.")
    if mark_price <= 0:
        raise TicketError("Mark price tidak terbaca; coba tinjau lagi.")
    reduce_only = bool(form.get("reduce_only"))
    post_only = bool(form.get("post_only")) and kind == "LIMIT"
    notes: list[str] = []

    price: Decimal | None = None
    if kind == "LIMIT":
        asked = parse_number(form.get("price"), "Harga limit")
        ticks = (asked / filters.tick_size).to_integral_value(rounding=ROUND_FLOOR if side == "BUY" else ROUND_CEILING)
        price = ticks * filters.tick_size
        if price <= 0:
            raise TicketError(f"Harga limit lebih kecil dari kelipatan harga terkecil ({show(filters.tick_size)}).")
        if price != asked:
            notes.append(f"Harga dibulatkan ke kelipatan {show(filters.tick_size)}: {show(price)}.")
        crossing = price >= mark_price if side == "BUY" else price <= mark_price
        if crossing and post_only:
            notes.append("Harga limit melewati harga pasar: order post only seperti ini biasanya ditolak bursa.")
        elif crossing:
            notes.append(
                "Harga limit melewati harga pasar: order ini kemungkinan LANGSUNG terisi seperti order market "
                "(biaya taker)."
            )
    ref_price = price if price is not None else mark_price

    size = parse_number(form.get("size"), "Ukuran")
    unit = str(form.get("unit", UNIT_BASE))
    if unit not in (UNIT_BASE, UNIT_QUOTE):
        raise TicketError("Satuan ukuran tidak dikenal.")
    wanted = size if unit == UNIT_BASE else size / ref_price
    quantity = floor_to_step(wanted, filters.step_size, offset=filters.min_qty)
    if quantity <= 0 or quantity < filters.min_qty:
        raise TicketError(
            f"Ukuran terlalu kecil: paling sedikit {show(filters.min_qty)} {symbol} per order "
            f"(kelipatan {show(filters.step_size)})."
        )
    if filters.max_qty is not None and quantity > filters.max_qty:
        raise TicketError(f"Ukuran melebihi batas bursa per order ({show(filters.max_qty)}).")
    if unit == UNIT_BASE and quantity != size:
        notes.append(f"Ukuran dibulatkan ke bawah ke kelipatan {show(filters.step_size)}: {show(quantity)}.")
    notional = quantity * ref_price

    if not reduce_only:  # order pengurang posisi tidak bisa lebih besar dari posisi, jadi dua batas ini dilewati
        if notional < filters.min_notional:
            raise TicketError(
                f"Nilai order {show(notional, 2)} USDT di bawah minimum bursa {show(filters.min_notional)} USDT."
            )
        cap = parse_number(form.get("max_notional"), "Batas nilai per order")
        if notional > cap:
            raise TicketError(
                f"Nilai order {show(notional, 2)} USDT melebihi batas per order yang kamu pasang "
                f"({show(cap)} USDT). Kecilkan ukuran, atau naikkan batasnya bila memang disengaja."
            )
    if kind == "MARKET":
        notes.append("Order market terisi di harga pasar saat itu; nilai di atas hanya taksiran dari mark price.")
    return Ticket(
        account=account,
        symbol=symbol,
        side=side,
        kind=kind,
        quantity=quantity,
        price=price,
        time_in_force=("GTX" if post_only else "GTC") if kind == "LIMIT" else "",
        reduce_only=reduce_only,
        ref_price=ref_price,
        notional=notional,
        client_id=client_id or new_client_id(account, now_s),
        created_s=now_s,
        notes=tuple(notes),
    )


# ---------------------------------------------------------------------- akun yang tersedia
def account_choices(env: Mapping[str, str] | None = None) -> list[str]:
    """Akun yang boleh dipilih. Akun asli hanya muncul bila `NUMORA_REAL_MONEY=1`."""
    return [ACCOUNT_DEMO, ACCOUNT_REAL] if real_money_enabled(env) else [ACCOUNT_DEMO]


def account_status(account: str, env: Mapping[str, str] | None = None) -> tuple[bool, str]:
    """(siap, keterangan) untuk satu akun. Hanya memeriksa ADA tidaknya kunci; nilainya tidak pernah dibaca layar."""
    try:
        if account == ACCOUNT_REAL:
            load_real_credentials(env)
        elif account == ACCOUNT_DEMO:
            load_credentials(env)
        else:
            return False, "Akun tidak dikenal."
    except (CredentialsError, LiveTradingBlocked) as exc:
        return False, str(exc)
    names = (ENV_REAL_KEY, ENV_REAL_SECRET) if account == ACCOUNT_REAL else (ENV_KEY, ENV_SECRET)
    return True, f"Kunci terbaca dari {names[0]} dan {names[1]}."


def real_money_hint() -> str:
    """Cara menyalakan akun asli, untuk ditampilkan saat belum menyala."""
    return (
        f"Akun asli belum dinyalakan. Untuk menyalakannya, set {ENV_REAL_ENABLE}=1, {ENV_REAL_KEY}, dan "
        f"{ENV_REAL_SECRET} di terminal sebelum `reflex run` (lihat docs/LIVE_UI.md)."
    )


_FILTERS_CACHE: dict[tuple[str, str, str], tuple[float, SymbolFilters]] = {}
_SEND_LOCK = threading.Lock()  # satu order sekali kirim, walau ada dua tab terbuka


def _cached_filters(account: str, now: Callable[[], float]) -> Callable[[str, str], SymbolFilters]:
    market = "futures" if account == ACCOUNT_REAL else "futures_testnet"

    def load(symbol: str, kind: str) -> SymbolFilters:
        key = (account, symbol, kind)
        hit = _FILTERS_CACHE.get(key)
        if hit is not None and now() - hit[0] < FILTERS_TTL_S:
            return hit[1]
        rules = fetch_symbol_filters(symbol, market=market, order_kind="MARKET" if kind == "MARKET" else "LIMIT")
        _FILTERS_CACHE[key] = (now(), rules)
        return rules

    return load


def open_desk(account: str, *, env: Mapping[str, str] | None = None, folder: Path | str | None = None) -> ManualDesk:
    """Buat meja order untuk satu akun dari environment variable mesin ini.

    Raises:
        CredentialsError: Kunci akun itu belum diisi.
        LiveTradingBlocked: Akun asli diminta tetapi `NUMORA_REAL_MONEY=1` belum diset.
    """
    client: SignedClient
    if account == ACCOUNT_REAL:
        client = RealMoneyClient(load_real_credentials(env), env=env)
    elif account == ACCOUNT_DEMO:
        client = SignedClient(load_credentials(env))
    else:
        raise TicketError("Akun tujuan tidak dikenal.")
    return ManualDesk(account, client, folder=folder, filters=_cached_filters(account, time.time))


# ---------------------------------------------------------------------- meja order
class ManualDesk:
    """Meja order manual untuk satu akun: tinjau, kirim, batalkan, tutup posisi, dan baca keadaan.

    Args:
        account: `demo` atau `real`.
        client: Client bertanda tangan akun itu.
        folder: Folder jurnal; bawaan `runtime/manual`. Jurnal ada di `<folder>/<akun>/orders.jsonl`, file `KILL`
            di `<folder>/KILL`.
        filters: Fungsi `(simbol, jenis order) -> SymbolFilters`.
        now: Jam (detik epoch); diganti di tes.
    """

    def __init__(
        self,
        account: str,
        client: DeskClient,
        *,
        filters: Callable[[str, str], SymbolFilters],
        folder: Path | str | None = None,
        now: Callable[[], float] = time.time,
    ) -> None:
        if account not in ACCOUNT_LABELS:
            raise TicketError("Akun tujuan tidak dikenal.")
        self.account = account
        self.client = client
        self.folder = Path(folder) if folder is not None else DEFAULT_DESK_DIR
        self._filters = filters
        self._now = now

    # ------------------------------------------------------------------ berkas
    @property
    def kill_path(self) -> Path:
        return self.folder / KILL_NAME

    @property
    def journal_path(self) -> Path:
        return self.folder / self.account / JOURNAL_NAME

    def killed(self) -> bool:
        return self.kill_path.exists()

    def _journal(self, event: str, **data: Any) -> None:
        """Tambah satu baris ke jurnal dan paksa tulis ke disk. Galat tulis diteruskan ke pemanggil."""
        path = self.journal_path
        path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps({"time_ms": int(self._now() * 1000), "event": event, **data}, ensure_ascii=False)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
            handle.flush()
            os.fsync(handle.fileno())

    def _journal_result(self, event: str, **data: Any) -> str:
        """Catat hasil. Gagal mencatat tidak membatalkan apa yang sudah terjadi di bursa, jadi hanya dilaporkan."""
        try:
            self._journal(event, **data)
        except OSError as exc:
            return f" Catatan jurnal gagal ditulis ({type(exc).__name__})."
        return ""

    # ------------------------------------------------------------------ baca
    def review(self, form: Mapping[str, Any]) -> Ticket:
        """Periksa isian terhadap aturan bursa dan mark price terbaru. Belum mengirim apa pun.

        Raises:
            TicketError: Isian tidak sah.
            DataSourceError, BinanceRequestError: Bursa tidak bisa dibaca.
        """
        symbol = clean_symbol(form.get("symbol"))
        kind = str(form.get("kind", "")).upper()
        if kind not in KINDS:
            raise TicketError("Jenis order harus Market atau Limit.")
        rules = self._filters(symbol, kind)
        mark = self.client.mark_price(symbol)
        return build_ticket(form, account=self.account, filters=rules, mark_price=mark, now_s=self._now())

    def snapshot(self, symbol: str) -> DeskSnapshot:
        """Posisi, saldo, dan order terbuka satu simbol, langsung dari bursa (empat permintaan baca)."""
        symbol = clean_symbol(symbol)
        hedge = self.client.hedge_mode()
        rows = self.client.positions(symbol)
        balance = self.client.available_balance("USDT")
        orders = self.client.open_orders(symbol)
        amount = sum((_dec(row.get("positionAmt")) for row in rows), Decimal(0))
        main = next((row for row in rows if _dec(row.get("positionAmt")) != 0), rows[0] if rows else {})
        if amount > 0:
            position = f"LONG {show(amount)} {symbol}"
        elif amount < 0:
            position = f"SHORT {show(-amount)} {symbol}"
        else:
            position = "Tidak ada posisi"
        has = amount != 0
        liq = _dec(main.get("liquidationPrice"))
        summary = {
            "position": position,
            "has_position": "1" if has else "",
            "entry": show_price(_dec(main.get("entryPrice"))) if has else "-",
            "mark": show_price(_dec(main.get("markPrice"))) if main else "-",
            "notional": f"{show(abs(_dec(main.get('notional'))), 2)} USDT" if has else "-",
            "unrealized": f"{show(_dec(main.get('unRealizedProfit')), 2)} USDT" if has else "-",
            "liquidation": show_price(liq) if has and liq > 0 else "-",
            "balance": "-" if balance is None else f"{show(balance, 2)} USDT",
            "mode": "Hedge (dua arah): tiket ini tidak mendukungnya" if hedge else "One-way (satu arah)",
        }
        return DeskSnapshot(
            account=self.account,
            symbol=symbol,
            read_at=wita(int(self._now() * 1000), seconds=True),
            hedge=hedge,
            kill=self.killed(),
            summary=summary,
            orders=[_order_row(row) for row in orders],
        )

    # ------------------------------------------------------------------ tulis
    def submit(self, ticket: Ticket) -> Outcome:
        """Kirim satu order yang sudah ditinjau. Dikirim paling banyak SATU kali; tidak pernah diulang otomatis."""
        if ticket.account != self.account:
            return Outcome("blocked", "Tinjauan ini untuk akun lain. Tinjau ulang.")
        if self._now() - ticket.created_s > REVIEW_TTL_S:
            return Outcome("blocked", f"Tinjauan sudah lebih dari {REVIEW_TTL_S:.0f} detik. Tinjau ulang dulu.")
        if self.killed() and not ticket.reduce_only:
            return Outcome(
                "blocked", "File KILL aktif: order pembuka posisi ditahan. Order reduce only tetap bisa dikirim."
            )
        if not _SEND_LOCK.acquire(blocking=False):
            return Outcome("blocked", "Masih ada order lain yang sedang dikirim. Tunggu hasilnya dulu.")
        try:
            return self._send(ticket, "order")
        finally:
            _SEND_LOCK.release()

    def _send(self, ticket: Ticket, intent: str) -> Outcome:
        try:
            if self.client.hedge_mode():
                return Outcome("blocked", "Akun memakai Hedge Mode. Tiket ini hanya untuk mode One-way.")
        except (DataSourceError, BinanceRequestError) as exc:
            return Outcome("blocked", f"Mode posisi akun tidak terbaca, order tidak dikirim. {exc}")
        record = ticket.to_record()
        try:
            self._journal(f"{intent}_intent", **record)  # niat dicatat SEBELUM kirim
        except OSError as exc:
            return Outcome("blocked", f"Jurnal tidak bisa ditulis ({type(exc).__name__}); order tidak dikirim.")
        quantity = plain(ticket.quantity)
        try:
            if ticket.kind == "MARKET":
                result = self.client.market_order(
                    symbol=ticket.symbol,
                    side=ticket.side,
                    quantity=quantity,
                    reduce_only=ticket.reduce_only,
                    client_id=ticket.client_id,
                )
            else:
                result = self.client.limit_order(
                    symbol=ticket.symbol,
                    side=ticket.side,
                    quantity=quantity,
                    price=plain(ticket.price) if ticket.price is not None else "",
                    time_in_force=ticket.time_in_force,
                    reduce_only=ticket.reduce_only,
                    client_id=ticket.client_id,
                )
        except OrderRejected as exc:
            hint = ""
            if exc.code == _CODE_REDUCE_ONLY:
                hint = " Order reduce only ditolak: tidak ada posisi yang bisa dikurangi, atau bertabrakan order lain."
            note = self._journal_result(f"{intent}_rejected", client_id=ticket.client_id, error=str(exc)[:300])
            return Outcome("rejected", f"Ditolak bursa, order TIDAK dijalankan. {exc}{hint}{note}")
        except (IPBannedError, RegionBlockedError) as exc:  # permintaan ditolak di pintu: tidak sampai mesin order
            note = self._journal_result(f"{intent}_rejected", client_id=ticket.client_id, error=str(exc)[:300])
            return Outcome("rejected", f"Bursa menolak akses dari mesin ini, order TIDAK dijalankan. {exc}{note}")
        except (OrderUnknown, DataSourceError, BinanceRequestError) as exc:
            return self._resolve_unknown(ticket, intent, str(exc))
        return self._report(ticket, intent, result)

    def _resolve_unknown(self, ticket: Ticket, intent: str, reason: str) -> Outcome:
        """Nasib order tidak jelas: tanyakan SEKALI lewat nomor order. Tidak pernah mengirim ulang."""
        try:
            found = self.client.find_order(symbol=ticket.symbol, client_id=ticket.client_id)
        except (DataSourceError, BinanceRequestError) as exc:
            note = self._journal_result(f"{intent}_unknown", client_id=ticket.client_id, error=reason[:300])
            return Outcome(
                "unknown",
                "NASIB ORDER TIDAK DIKETAHUI dan bursa belum bisa ditanya. JANGAN kirim ulang: buka Binance, periksa "
                f"posisi dan order terbuka dulu. Nomor order {ticket.client_id}. ({reason[:160]}; {exc}){note}",
            )
        if found is None:
            note = self._journal_result(f"{intent}_unknown", client_id=ticket.client_id, error=reason[:300], seen=False)
            return Outcome(
                "unknown",
                "Jawaban bursa tidak jelas dan bursa belum mengenal order ini. Kemungkinan tidak masuk, tetapi "
                f"periksa posisi dan order terbuka (tombol Muat ulang) sebelum mengirim lagi. ({reason[:160]}){note}",
            )
        return self._report(
            ticket, intent, found, prefix="Jawaban pertama tidak jelas, tetapi bursa mengenal order ini. "
        )

    def _report(self, ticket: Ticket, intent: str, result: OrderResult, prefix: str = "") -> Outcome:
        if result.executed_qty > 0 and result.avg_price <= 0:
            try:  # jawaban kirim order tidak memuat harga rata-rata; dibaca terpisah, sekadar untuk ditampilkan
                seen = self.client.find_order(symbol=ticket.symbol, client_id=ticket.client_id)
                result = seen or result
            except (DataSourceError, BinanceRequestError):
                pass
        note = self._journal_result(
            f"{intent}_result",
            client_id=ticket.client_id,
            order_id=result.order_id,
            status=result.status,
            executed_qty=plain(result.executed_qty),
            avg_price=result.avg_price,
        )
        filled = f", terisi {show(result.executed_qty)}" if result.executed_qty > 0 else ""
        price = f" di harga rata-rata {result.avg_price:,.2f}" if result.avg_price > 0 else ""
        text = f"{prefix}{ticket.summary()}: status {result.status}{filled}{price}.{note}"
        if result.status in ("REJECTED", "EXPIRED", "EXPIRED_IN_MATCH", "CANCELED") and result.executed_qty <= 0:
            return Outcome("rejected", f"{text} Order tidak terisi (mis. post only yang akan langsung terisi).", result)
        return Outcome("sent", text, result)

    def cancel(self, symbol: str, order_id: int | str) -> Outcome:
        """Batalkan satu order terbuka. Tetap bisa dipakai saat file KILL aktif."""
        symbol = clean_symbol(symbol)
        try:
            number = int(str(order_id))
        except ValueError:
            return Outcome("blocked", "Nomor order tidak sah.")
        try:
            result = self.client.cancel_order(symbol=symbol, order_id=number)
        except OrderRejected as exc:
            gone = " Order itu sudah terisi atau sudah batal." if exc.code == _CODE_NO_CANCEL else ""
            return Outcome("rejected", f"Pembatalan ditolak bursa.{gone} {exc}")
        except (OrderUnknown, DataSourceError, BinanceRequestError) as exc:
            return Outcome("unknown", f"Pembatalan belum pasti. Muat ulang daftar order untuk memeriksanya. {exc}")
        note = self._journal_result("cancel_result", symbol=symbol, order_id=number, status=result.status)
        return Outcome("sent", f"Order {number} dibatalkan (status {result.status}).{note}", result)

    def close_position(self, symbol: str) -> Outcome:
        """Tutup seluruh posisi satu simbol dengan order MARKET reduce only. Tetap bisa dipakai saat KILL aktif."""
        symbol = clean_symbol(symbol)
        try:
            rows = self.client.positions(symbol)
            mark = self.client.mark_price(symbol)
        except (DataSourceError, BinanceRequestError) as exc:
            return Outcome("blocked", f"Posisi tidak terbaca, order penutup tidak dikirim. {exc}")
        amount = sum((_dec(row.get("positionAmt")) for row in rows), Decimal(0))
        if amount == 0:
            return Outcome("blocked", f"Tidak ada posisi {symbol} untuk ditutup.")
        now = self._now()
        ticket = Ticket(
            account=self.account,
            symbol=symbol,
            side="SELL" if amount > 0 else "BUY",
            kind="MARKET",
            quantity=abs(amount),
            price=None,
            time_in_force="",
            reduce_only=True,
            ref_price=mark,
            notional=abs(amount) * mark,
            client_id=new_client_id(self.account, now),
            created_s=now,
        )
        if not _SEND_LOCK.acquire(blocking=False):
            return Outcome("blocked", "Masih ada order lain yang sedang dikirim. Tunggu hasilnya dulu.")
        try:
            return self._send(ticket, "close")
        finally:
            _SEND_LOCK.release()

    def set_kill(self, active: bool) -> None:
        """Buat atau hapus file KILL meja order (menahan order pembuka posisi dari tiket manual)."""
        if active:
            self.folder.mkdir(parents=True, exist_ok=True)
            self.kill_path.touch()
        elif self.kill_path.exists():
            self.kill_path.unlink()


# ---------------------------------------------------------------------- bantuan tampilan
def _dec(value: Any) -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return Decimal(0)
    return number if number.is_finite() else Decimal(0)


def _order_row(row: Mapping[str, Any]) -> dict[str, str]:
    stamp = row.get("time") or row.get("updateTime")
    side = str(row.get("side", ""))
    kind = str(row.get("type", ""))
    tif = str(row.get("timeInForce", ""))
    flags = [text for text, on in (("post only", tif == "GTX"), ("reduce only", bool(row.get("reduceOnly")))) if on]
    return {
        "id": str(row.get("orderId", "")),
        "time": wita(int(stamp), seconds=True) if isinstance(stamp, int) and not isinstance(stamp, bool) else "-",
        "side": SIDES.get(side, side),
        "kind": kind + (f" ({', '.join(flags)})" if flags else ""),
        "price": show(_dec(row.get("price"))) if _dec(row.get("price")) > 0 else "-",
        "quantity": show(_dec(row.get("origQty"))),
        "filled": show(_dec(row.get("executedQty"))),
        "status": str(row.get("status", "")),
    }


_EVENT_TEXT = {
    "order_intent": "Niat order dicatat",
    "order_result": "Order diterima bursa",
    "order_rejected": "Order ditolak bursa",
    "order_unknown": "Nasib order tidak diketahui",
    "close_intent": "Niat tutup posisi dicatat",
    "close_result": "Order penutup diterima bursa",
    "close_rejected": "Order penutup ditolak bursa",
    "close_unknown": "Nasib order penutup tidak diketahui",
    "cancel_result": "Order dibatalkan",
}


def recent_events(folder: Path | str | None, account: str, limit: int = 15) -> list[dict[str, str]]:
    """Baris jurnal terakhir sebuah akun (terbaru di atas), sebagai teks untuk tabel. Baris rusak dilewati."""
    path = (Path(folder) if folder is not None else DEFAULT_DESK_DIR) / account / JOURNAL_NAME
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out: list[dict[str, str]] = []
    for line in reversed(lines):
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        event = str(row.get("event", ""))
        parts = []
        if row.get("side"):
            price = f" @ {row['price']}" if row.get("price") else ""
            parts.append(f"{row.get('side')} {row.get('quantity')} {row.get('symbol')} {row.get('kind')}{price}")
        if row.get("status"):
            parts.append(f"status {row['status']}")
        if row.get("executed_qty") not in (None, "", "0"):
            parts.append(f"terisi {row['executed_qty']}")
        if row.get("avg_price"):
            parts.append(f"rata-rata {float(row['avg_price']):,.2f}")
        if row.get("error"):
            parts.append(str(row["error"])[:140])
        stamp = row.get("time_ms")
        out.append(
            {
                "time": wita(int(stamp), seconds=True) if isinstance(stamp, int) else "-",
                "event": _EVENT_TEXT.get(event, event),
                "detail": ", ".join(parts) or "-",
                "client_id": str(row.get("client_id") or row.get("order_id") or "-"),
            }
        )
        if len(out) >= limit:
            break
    return out


__all__ = [
    "ACCOUNT_DEMO",
    "ACCOUNT_LABELS",
    "ACCOUNT_REAL",
    "DEFAULT_DESK_DIR",
    "DEFAULT_MAX_NOTIONAL",
    "ENV_MAX_NOTIONAL",
    "KINDS",
    "REVIEW_TTL_S",
    "SIDES",
    "UNIT_BASE",
    "UNIT_QUOTE",
    "USAGE_NOTE",
    "DeskClient",
    "DeskSnapshot",
    "ManualDesk",
    "Outcome",
    "Ticket",
    "TicketError",
    "account_choices",
    "account_status",
    "build_ticket",
    "clean_symbol",
    "default_max_notional",
    "new_client_id",
    "open_desk",
    "parse_number",
    "plain",
    "real_money_hint",
    "recent_events",
    "show",
]
