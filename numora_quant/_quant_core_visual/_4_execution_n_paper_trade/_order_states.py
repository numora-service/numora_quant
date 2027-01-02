"""State tiket order manual di halaman Execution (Long/Short, Market/Limit, stop loss/take profit, tutup posisi).

Semua aturan ada di `manual_orders` (`_quant_core_calculation`); di sini hanya isian layar dan teks hasil. Kunci
API TIDAK PERNAH masuk ke state: kunci dibaca dari environment variable di dalam proses server tiap kali sebuah
tombol ditekan, lalu dibuang. Yang disimpan state hanya teks yang memang boleh tampil di layar.

Satu order = dua klik: "Tinjau" (isian diperiksa terhadap aturan bursa dan mark price, belum mengirim apa pun)
lalu "Kirim". Tinjauan disimpan di sisi server (`_pending`) dan dikosongkan SEBELUM order dikirim, jadi klik
ganda tidak bisa mengirim dua kali.
"""

from __future__ import annotations

import asyncio
from decimal import Decimal
from typing import Any

import reflex as rx

from numora_quant._quant_core_calculation._1_data_n_research.io import coin_store
from numora_quant._quant_core_calculation._1_data_n_research.io.base import DataSourceError
from numora_quant._quant_core_calculation._1_data_n_research.io.binance_signed import (
    CredentialsError,
    LiveTradingBlocked,
)
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import manual_orders as mo

from ._states import Execution_State

ORDER_TABS = ["Order terbuka", "SL / TP", "Riwayat tiket"]
KIND_LABELS = {"Market": "MARKET", "Limit": "LIMIT"}
UNIT_LABELS = {"Koin": mo.UNIT_BASE, "USDT": mo.UNIT_QUOTE}
FIELDS = ("Symbol", "Size", "Price", "Max_Notional", "Stop_Price", "Take_Price", "Pos_Stop", "Pos_Take")
FLAGS = ("Post_Only", "Reduce_Only")
_READ_ERRORS = (mo.TicketError, CredentialsError, LiveTradingBlocked, DataSourceError, OSError)


def open_desk(account: str) -> mo.ManualDesk:
    """Meja order untuk satu akun (diganti tiruan di tes)."""
    return mo.open_desk(account)


def _problem(exc: BaseException) -> str:
    return str(exc) if isinstance(exc, _READ_ERRORS) else f"Gagal karena kesalahan program ({type(exc).__name__})."


def accounts_view() -> dict[str, Any]:
    """Akun yang boleh dipilih di mesin ini beserta keterangan kuncinya (tanpa nilai kunci)."""
    choices = mo.account_choices()
    return {
        "choices": choices,
        "real_enabled": mo.ACCOUNT_REAL in choices,
        "real_hint": "" if mo.ACCOUNT_REAL in choices else mo.real_money_hint(),
        "max_notional": mo.show(mo.default_max_notional()),
    }


def read_account(account: str, symbol: str) -> dict[str, Any]:
    """Baca posisi, saldo, order terbuka, dan riwayat tiket. Tidak pernah melempar: galat jadi teks."""
    out: dict[str, Any] = {"error": "", "summary": {}, "orders": [], "stops": [], "events": [], "read_at": ""}
    out["kill"] = False
    out["events"] = mo.recent_events(None, account)
    out["kill"] = (mo.DEFAULT_DESK_DIR / mo.KILL_NAME).exists()
    try:
        snap = open_desk(account).snapshot(symbol)
    except Exception as exc:
        out["error"] = _problem(exc)
        return out
    out.update(summary=snap.summary, orders=snap.orders, stops=snap.stops, read_at=snap.read_at, kill=snap.kill)
    return out


def review_order(account: str, form: dict[str, Any]) -> dict[str, Any]:
    """Periksa isian. Mengembalikan `error`, atau `pending` (disimpan di server) dan `review` (teks layar)."""
    try:
        ticket = open_desk(account).review(form)
    except Exception as exc:
        return {"error": _problem(exc), "pending": {}, "review": {}, "notes": []}
    pending = {**ticket.to_record(), "notional": str(ticket.notional), "created_s": ticket.created_s}
    review = {
        "summary": ticket.summary(),
        "account": mo.ACCOUNT_LABELS[ticket.account],
        "real": "1" if ticket.account == mo.ACCOUNT_REAL else "",
        "side": ticket.side,
        "client_id": ticket.client_id,
    }
    return {"error": "", "pending": pending, "review": review, "notes": list(ticket.notes)}


def _ticket(pending: dict[str, Any]) -> mo.Ticket:
    return mo.Ticket(
        account=str(pending["account"]),
        symbol=str(pending["symbol"]),
        side=str(pending["side"]),
        kind=str(pending["kind"]),
        quantity=Decimal(str(pending["quantity"])),
        price=None if pending["price"] is None else Decimal(str(pending["price"])),
        time_in_force=str(pending["time_in_force"]),
        reduce_only=bool(pending["reduce_only"]),
        ref_price=Decimal(str(pending["ref_price"])),
        notional=Decimal(str(pending["notional"])),
        client_id=str(pending["client_id"]),
        created_s=float(pending["created_s"]),
        stop_price=None if pending.get("stop_price") is None else Decimal(str(pending["stop_price"])),
        take_price=None if pending.get("take_price") is None else Decimal(str(pending["take_price"])),
    )


def _outcome(result: mo.Outcome) -> dict[str, str]:
    return {"state": result.state, "text": result.text}


def send_order(pending: dict[str, Any]) -> dict[str, str]:
    """Kirim order yang sudah ditinjau. Satu kali; tidak diulang."""
    try:
        ticket = _ticket(pending)
        return _outcome(open_desk(ticket.account).submit(ticket))
    except Exception as exc:
        return {"state": "blocked", "text": f"Order tidak dikirim. {_problem(exc)}"}


def cancel_order(account: str, symbol: str, order_id: str) -> dict[str, str]:
    try:
        return _outcome(open_desk(account).cancel(symbol, order_id))
    except Exception as exc:
        return {"state": "blocked", "text": f"Pembatalan tidak dikirim. {_problem(exc)}"}


def close_position(account: str, symbol: str) -> dict[str, str]:
    try:
        return _outcome(open_desk(account).close_position(symbol))
    except Exception as exc:
        return {"state": "blocked", "text": f"Order penutup tidak dikirim. {_problem(exc)}"}


def protect_position(account: str, symbol: str, stop: str, take: str) -> dict[str, str]:
    """Pasang atau ganti stop loss dan take profit posisi yang sudah ada."""
    try:
        return _outcome(open_desk(account).protect(symbol, stop, take))
    except Exception as exc:
        return {"state": "blocked", "text": f"Stop loss/take profit tidak dipasang. {_problem(exc)}"}


def cancel_stop(account: str, client_id: str) -> dict[str, str]:
    try:
        return _outcome(open_desk(account).cancel_protection(client_id))
    except Exception as exc:
        return {"state": "blocked", "text": f"Pembatalan tidak dikirim. {_problem(exc)}"}


def cancel_all_stops(account: str, symbol: str) -> dict[str, str]:
    try:
        return _outcome(open_desk(account).cancel_all_protection(symbol))
    except Exception as exc:
        return {"state": "blocked", "text": f"Pembatalan tidak dikirim. {_problem(exc)}"}


class Order_Ticket_State(rx.State):
    """Isian dan hasil tiket order manual."""

    Open: bool = False
    Account: str = mo.ACCOUNT_DEMO
    Real_Enabled: bool = False
    Real_Hint: str = ""
    Account_Ready: bool = False
    Account_Note: str = ""
    Symbol: str = "BTCUSDT"
    Kind: str = "Market"
    Unit: str = "Koin"
    Size: str = ""
    Price: str = ""
    Post_Only: bool = False
    Reduce_Only: bool = False
    Stop_Price: str = ""
    Take_Price: str = ""
    Pos_Stop: str = ""
    Pos_Take: str = ""
    Max_Notional: str = mo.show(mo.DEFAULT_MAX_NOTIONAL)
    Busy: bool = False
    Busy_Text: str = ""
    Error: str = ""
    Has_Review: bool = False
    Review: dict[str, str] = {}
    Review_Notes: list[str] = []
    Result_State: str = ""
    Result_Text: str = ""
    Summary: dict[str, str] = {}
    Orders: list[dict[str, str]] = []
    Stops: list[dict[str, str]] = []
    Events: list[dict[str, str]] = []
    Read_At: str = ""
    Read_Error: str = ""
    Kill: bool = False
    Confirm_Close: bool = False
    Tab: str = ORDER_TABS[0]
    _pending: dict[str, Any] = {}

    # ------------------------------------------------------------------ bantuan
    def _form(self, side: str) -> dict[str, Any]:
        return {
            "symbol": self.Symbol,
            "side": side,
            "kind": KIND_LABELS.get(self.Kind, ""),
            "size": self.Size,
            "unit": UNIT_LABELS.get(self.Unit, ""),
            "price": self.Price,
            "post_only": self.Post_Only,
            "reduce_only": self.Reduce_Only,
            "max_notional": self.Max_Notional,
            # kolom ini hanya tampil untuk order Market pembuka posisi; di luar itu isinya tidak ikut dikirim
            "stop_price": self.Stop_Price if self._can_guard() else "",
            "take_price": self.Take_Price if self._can_guard() else "",
        }

    def _can_guard(self) -> bool:
        return self.Kind == "Market" and not self.Reduce_Only

    def _drop_review(self) -> None:
        self._pending = {}
        self.Has_Review = False
        self.Review = {}
        self.Review_Notes = []
        self.Confirm_Close = False

    def _set_account(self, account: str) -> None:
        self.Account = account
        self.Account_Ready, self.Account_Note = mo.account_status(account)
        self.Summary, self.Orders, self.Stops, self.Read_At, self.Read_Error = {}, [], [], "", ""
        self.Events = mo.recent_events(None, account)
        self._drop_review()

    def _apply_read(self, data: dict[str, Any]) -> None:
        self.Summary = dict(data["summary"])
        self.Orders = list(data["orders"])
        self.Stops = list(data["stops"])
        self.Events = list(data["events"])
        self.Read_At = str(data["read_at"])
        self.Read_Error = str(data["error"])
        self.Kill = bool(data["kill"])

    def _begin(self, text: str) -> bool:
        """Tandai sibuk. False bila masih ada tindakan lain yang berjalan."""
        if self.Busy:
            return False
        self.Busy, self.Busy_Text = True, text
        self.Error = ""
        return True

    def _end(self) -> None:
        self.Busy, self.Busy_Text = False, ""

    # ------------------------------------------------------------------ isian
    @rx.event
    async def toggle_open(self):
        """Buka atau tutup panel. Saat dibuka: akun yang tersedia dibaca ulang dan simbol sesi dipakai."""
        self.Open = not self.Open
        if not self.Open:
            self._drop_review()
            return
        view = accounts_view()
        self.Real_Enabled = bool(view["real_enabled"])
        self.Real_Hint = str(view["real_hint"])
        self.Max_Notional = str(view["max_notional"])
        page = await self.get_state(Execution_State)
        symbol = str(page.Head.get("symbol", "")).strip().upper()
        if symbol and symbol != "-":
            self.Symbol = symbol
        else:  # tidak ada sesi yang dibuka: pakai coin aktif dari pemilih coin
            self.Symbol = coin_store.active()
        self._set_account(self.Account if self.Account in view["choices"] else mo.ACCOUNT_DEMO)

    @rx.event
    def set_account(self, account: str):
        if self.Busy or account not in mo.account_choices():
            return
        self.Result_State, self.Result_Text = "", ""
        self._set_account(account)

    @rx.event
    def set_field(self, name: str, value: str):
        if name in FIELDS and not self.Busy:
            setattr(self, name, str(value).strip().upper() if name == "Symbol" else str(value).strip())
            self._drop_review()

    @rx.event
    def set_flag(self, name: str, value: bool):
        if name in FLAGS and not self.Busy:
            setattr(self, name, bool(value))
            self._drop_review()

    @rx.event
    def set_kind(self, value: str | list[str]):
        if isinstance(value, str) and value in KIND_LABELS and not self.Busy:
            self.Kind = value
            self._drop_review()

    @rx.event
    def set_unit(self, value: str | list[str]):
        if isinstance(value, str) and value in UNIT_LABELS and not self.Busy:
            self.Unit = value
            self._drop_review()

    @rx.event
    def set_tab(self, value: str | list[str]):
        if isinstance(value, str) and value in ORDER_TABS:
            self.Tab = value

    @rx.event
    def drop_review(self):
        if not self.Busy:
            self._drop_review()

    @rx.event
    def ask_close(self):
        if not self.Busy:
            self.Confirm_Close = not self.Confirm_Close

    @rx.event
    def toggle_kill(self):
        """Buat atau hapus file KILL meja order: selama ada, order pembuka posisi dari tiket ini ditahan."""
        path = mo.DEFAULT_DESK_DIR / mo.KILL_NAME
        try:
            if path.exists():
                path.unlink()
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
        except OSError as exc:
            self.Error = f"File KILL tidak bisa diubah: {exc}"
        self.Kill = path.exists()
        self._drop_review()

    # ------------------------------------------------------------------ tindakan ke bursa
    @rx.event(background=True)
    async def refresh(self):
        """Baca ulang posisi, saldo, dan order terbuka dari bursa."""
        async with self:
            if not self._begin("Membaca akun dari bursa."):
                return
            account, symbol = self.Account, self.Symbol
        data = await asyncio.to_thread(read_account, account, symbol)
        async with self:
            self._end()
            if self.Account == account:
                self._apply_read(data)

    @rx.event(background=True)
    async def review(self, side: str):
        """Periksa isian untuk satu sisi (BUY = Long, SELL = Short). Belum mengirim apa pun."""
        async with self:
            if side not in mo.SIDES or not self._begin("Memeriksa isian terhadap aturan bursa."):
                return
            self._drop_review()
            self.Result_State, self.Result_Text = "", ""
            account, form = self.Account, self._form(side)
        out = await asyncio.to_thread(review_order, account, form)
        async with self:
            self._end()
            if self.Account != account or self._form(side) != form:
                return  # isian berubah selama pemeriksaan: hasilnya tidak berlaku lagi
            self.Error = str(out["error"])
            self._pending = dict(out["pending"])
            self.Review = dict(out["review"])
            self.Has_Review = bool(out["pending"])
            self.Review_Notes = list(out["notes"])

    @rx.event(background=True)
    async def send(self):
        """Kirim order yang sedang ditinjau. Tinjauan dikosongkan dulu, jadi klik kedua tidak mengirim apa pun."""
        async with self:
            pending = dict(self._pending)
            if not pending or pending.get("account") != self.Account or not self._begin("Mengirim order ke bursa."):
                return
            self._drop_review()
            account, symbol = self.Account, self.Symbol
        result = await asyncio.to_thread(send_order, pending)
        data = await asyncio.to_thread(read_account, account, symbol)
        async with self:
            self._end()
            self.Result_State, self.Result_Text = result["state"], result["text"]
            if self.Account == account:
                self._apply_read(data)

    @rx.event(background=True)
    async def cancel(self, order_id: str):
        """Batalkan satu order terbuka."""
        async with self:
            if not self._begin("Membatalkan order."):
                return
            self._drop_review()
            account, symbol = self.Account, self.Symbol
        result = await asyncio.to_thread(cancel_order, account, symbol, str(order_id))
        data = await asyncio.to_thread(read_account, account, symbol)
        async with self:
            self._end()
            self.Result_State, self.Result_Text = result["state"], result["text"]
            if self.Account == account:
                self._apply_read(data)

    @rx.event(background=True)
    async def close_all(self):
        """Tutup seluruh posisi simbol ini dengan order market reduce only (setelah tombol konfirmasi)."""
        async with self:
            if not self.Confirm_Close or not self._begin("Mengirim order penutup posisi."):
                return
            self._drop_review()
            account, symbol = self.Account, self.Symbol
        result = await asyncio.to_thread(close_position, account, symbol)
        data = await asyncio.to_thread(read_account, account, symbol)
        async with self:
            self._end()
            self.Result_State, self.Result_Text = result["state"], result["text"]
            if self.Account == account:
                self._apply_read(data)

    async def _act(self, text: str, call: Any, *args: str) -> None:
        """Pola bersama tindakan ke bursa: tandai sibuk, jalankan di thread, baca ulang akun, tampilkan hasil."""
        async with self:
            if not self._begin(text):
                return
            self._drop_review()
            account, symbol = self.Account, self.Symbol
        result = await asyncio.to_thread(call, account, *args)
        data = await asyncio.to_thread(read_account, account, symbol)
        async with self:
            self._end()
            self.Result_State, self.Result_Text = result["state"], result["text"]
            if self.Account == account:
                self._apply_read(data)

    @rx.event(background=True)
    async def protect(self):
        """Pasang atau ganti stop loss dan take profit untuk posisi yang sudah ada."""
        async with self:
            symbol, stop, take = self.Symbol, self.Pos_Stop, self.Pos_Take
        await self._act("Memasang stop loss / take profit.", protect_position, symbol, stop, take)

    @rx.event(background=True)
    async def cancel_stop(self, client_id: str):
        """Batalkan satu order stop loss atau take profit."""
        await self._act("Membatalkan order bersyarat.", cancel_stop, str(client_id))

    @rx.event(background=True)
    async def cancel_stops(self):
        """Batalkan semua stop loss dan take profit simbol ini."""
        async with self:
            symbol = self.Symbol
        await self._act("Membatalkan semua stop loss / take profit.", cancel_all_stops, symbol)
