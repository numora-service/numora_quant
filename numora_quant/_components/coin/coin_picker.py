"""Pemilih coin di kepala setiap halaman.

Satu pilihan untuk seluruh aplikasi: coin yang dipilih di sini dipakai chart Research, chart Bebas di
Simulasi, isian awal form Backtest, tombol "Pantau pasar live", dan tiket order di Execution. Pilihan
disimpan di `runtime/app/coins.json` (`coin_store`), jadi tetap ada sesudah aplikasi dimatikan.

Saat coin diganti, candle 1 menit futures coin itu diunduh dari arsip publik Binance (tanpa API key) ke
parquet lewat jalur unduhan yang sama dengan tab Data (`/fast_api/download_vision`), lalu halaman dimuat
ulang supaya semua chart membaca coin baru. Transaksi (aggTrades) tidak ikut diunduh otomatis karena satu
hari bisa puluhan MB; unduh dari tab Data bila Footprint atau Delta VP coin itu dibutuhkan.
"""

from __future__ import annotations

import asyncio
import os
import time
from typing import Any

import httpx
import reflex as rx

from numora_quant._quant_core_calculation._1_data_n_research.features.price_level import get_row_size
from numora_quant._quant_core_calculation._1_data_n_research.io import coin_store
from numora_quant._quant_core_calculation._1_data_n_research.io.data_coverage import coverage
from numora_quant._quant_core_calculation._2_strategy.risk.filters import fetch_symbol_filters

DATA_DIR = "numora_quant/_quant_core_calculation/_1_data_n_research/_offline_data"
MARKET = "futures"
POLL_SECONDS = 1.0
MAX_POLL_SECONDS = 3 * 60 * 60
WATCH_STALE_SECONDS = 5.0  # pemantau unduhan dianggap mati bila denyutnya lebih tua dari ini
COARSE_BELOW = 200.0  # harga di bawah ini: satu baris TPO/VP (minimal 1 satuan harga) sudah lebih dari 0,5% harga
RELOAD = "window.location.reload()"

WHAT = (
    "Apa: coin yang dipilih di sini dipakai di Research, chart Bebas Simulasi, form Backtest, tombol Pantau "
    "pasar live, dan tiket order. Cukup pilih sekali."
)
HOW = (
    "Cara pakai: ketik simbol seperti di Binance (misalnya ETHUSDT) lalu Tambah. Tekan Pakai untuk pindah coin: "
    "candle 1 menit futures coin itu diunduh ke parquet sejak bulan di isian Unduh sejak, lalu halaman dimuat "
    "ulang. Hari yang sudah ada ditimpa dengan isi yang sama, jadi aman ditekan lagi."
)
LIMITS = (
    "Batas: transaksi (aggTrades) untuk Footprint dan Delta VP tidak diunduh otomatis, unduh dari tab Data. Tab "
    "Seasonal dan Machine Learning masih menghitung BTCUSDT. TPO dan VP memakai baris minimal 1 satuan harga, "
    "jadi profil coin berharga kecil menjadi kasar. Menguji strategi di coin baru tetap menambah hitungan "
    "pengujian, dan tanggal holdout tetap terkunci untuk semua coin."
)


def _backend_url(path: str) -> str:
    base = os.environ.get("FASTAPI_INTERNAL_BASE_URL", "http://localhost:8000")
    return f"{base.rstrip('/')}/{path.lstrip('/')}"


# Coin yang tick dasarnya sudah tetap di kamus `get_row_size` (kode lama, menang atas aturan tersimpan): untuk
# coin ini tick tidak diperkirakan dari candle dan tidak diberi label "perkiraan".
ROW_SIZE_BUILT_IN = frozenset({"BTCUSDT", "ETHUSDT", "HYPEUSDT", "SOLUSDT"})


def coin_rows(data: dict[str, Any], data_dir: str | None = None) -> list[dict[str, str]]:
    """Baris tabel di dialog: cakupan candle 1 menit lokal, tick dasar, dan peringatan profil kasar per coin."""
    data_dir = data_dir or DATA_DIR
    rows: list[dict[str, str]] = []
    for symbol in data["coins"]:
        found = coverage(data_dir, symbol, MARKET, "klines")
        days = int(found.get("days") or 0)
        close = coin_store.last_close(data_dir, symbol, MARKET)
        source = "kamus" if symbol in ROW_SIZE_BUILT_IN else coin_store.tick_source(symbol)
        tick = f"{get_row_size(symbol, 1):g}" + (" (perkiraan dari candle)" if source == "perkiraan" else "")
        warn = ""
        if close is not None and 0 < close < COARSE_BELOW:
            warn = (
                f"Harga sekitar {close:g}: satu baris TPO/VP minimal 1 satuan harga = {100 / close:.1f}% harga, "
                "profilnya kasar."
            )
        rows.append(
            {
                "symbol": symbol,
                "active": "1" if symbol == data["active"] else "0",
                "range": f"{found['first']} s.d. {found['last']}" if days else "belum ada candle lokal",
                "days": f"{days} hari, {found.get('size_mb', 0)} MB" if days else "",
                "tick": tick if days or source else "",
                "warn": warn,
            }
        )
    return rows


class Coin_State(rx.State):
    """Coin aktif, daftar coin, dan keadaan unduhan otomatisnya."""

    Active: str = coin_store.DEFAULT_SYMBOL
    Coins: list[str] = [coin_store.DEFAULT_SYMBOL]
    Rows: list[dict[str, str]] = []
    Since: str = coin_store.DEFAULT_SINCE
    New: str = ""
    Open: bool = False
    Error: str = ""  # isian dialog yang ditolak
    Note: str = ""  # keadaan unduhan terakhir
    Note_Kind: str = ""  # "run" | "ok" | "warn" | "bad"
    Busy: bool = False

    _job: str = ""  # kunci unduhan yang sedang dipantau (`JobBoard.key`)
    _job_symbol: str = ""
    _beat: float = 0.0

    # ------------------------------------------------------------------ bantuan
    def _sync(self, rows: bool = False) -> None:
        data = coin_store.load()
        self.Active, self.Coins, self.Since = str(data["active"]), list(data["coins"]), str(data["since"])
        if rows or self.Open:
            self.Rows = coin_rows(data)

    def _say(self, kind: str, text: str) -> None:
        self.Note_Kind, self.Note = kind, text

    async def _begin(self, symbol: str) -> bool:
        """Minta backend mengunduh candle 1 menit `symbol`. True = ada unduhan yang perlu dipantau."""
        try:
            start, end = coin_store.download_window(self.Since)
        except ValueError as exc:
            self._say("bad", str(exc))
            return False
        payload = {
            "symbol": symbol,
            "interval": "1m",
            "start_date": start,
            "end_date": end,
            "download_type": "daily",
            "DATA_DIR": DATA_DIR,
            "derivative": MARKET,
            "data_type": "klines",
        }
        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(_backend_url("/fast_api/download_vision"), json=payload, timeout=10.0)
            body = response.json() if response.status_code == 200 else {}
        except Exception as exc:
            self._say("bad", f"Unduhan {symbol} tidak bisa dimulai: backend tidak menjawab ({type(exc).__name__}).")
            return False
        if body.get("status") not in ("success", "busy") or not body.get("job"):
            self._say("bad", f"Unduhan {symbol} ditolak: {body.get('message') or f'HTTP {response.status_code}'}")
            return False
        self._job, self._job_symbol, self.Busy = str(body["job"]), symbol, True
        self._say("run", f"Mengunduh candle 1 menit {symbol} futures {start} s.d. {end} ke parquet...")
        return True

    # ------------------------------------------------------------------ kejadian
    @rx.event
    def load(self):
        """Pemilih terpasang di halaman: baca pilihan tersimpan; unduhan yang masih jalan dipantau lagi."""
        self._sync()
        if self._job and time.time() - self._beat > WATCH_STALE_SECONDS:
            return Coin_State.watch
        if not self._job and self.Note_Kind == "ok":  # halaman baru sudah membaca data baru: catatan selesai dihapus
            self.Note, self.Note_Kind = "", ""
        return None

    @rx.event
    def set_open(self, value: bool):
        self.Open, self.Error = bool(value), ""
        if self.Open:
            self._sync(rows=True)

    @rx.event
    def set_new(self, value: str):
        self.New, self.Error = str(value), ""

    @rx.event
    def set_since(self, value: str):
        """Isian "Unduh sejak" (YYYY-MM). Disimpan bila bentuknya benar."""
        try:
            coin_store.set_since(value)
        except ValueError as exc:
            self.Error = str(exc)
            return
        self.Error = ""
        self._sync()

    @rx.event
    async def add(self):
        """Tambah coin ke daftar. Simbol diperiksa ke `exchangeInfo` publik Binance; aturan bursanya disimpan."""
        try:
            symbol = coin_store.clean_symbol(self.New)
            if symbol in coin_store.load()["coins"]:
                raise ValueError(f"{symbol} sudah ada di daftar.")
        except ValueError as exc:
            self.Error = str(exc)
            return
        rules: dict[str, Any] = {}
        note = ""
        try:
            found = await asyncio.to_thread(fetch_symbol_filters, symbol, market=MARKET)
            rules = found.to_dict()
        except KeyError:
            self.Error = f"{symbol} tidak ada di Binance USD-M Futures. Periksa ejaannya."
            return
        except Exception as exc:  # Binance tidak terjangkau: coin tetap ditambahkan, tick diperkirakan dari candle
            note = (
                f"{symbol} ditambahkan, tetapi belum bisa diperiksa ke Binance ({type(exc).__name__}). Tick dasar "
                "akan diperkirakan dari candle sesudah diunduh."
            )
        try:
            coin_store.add(symbol)
            if rules:
                coin_store.set_filters(symbol, rules)
        except ValueError as exc:
            self.Error = str(exc)
            return
        self.New, self.Error = "", note
        self._sync(rows=True)

    @rx.event
    def remove(self, symbol: str):
        """Keluarkan coin dari daftar. Berkas parquet-nya dibiarkan."""
        try:
            coin_store.remove(symbol)
        except ValueError as exc:
            self.Error = str(exc)
            return
        self.Error = ""
        self._sync(rows=True)

    @rx.event
    async def pick(self, symbol: str | list[str]):
        """Pindah coin: simpan, mulai unduhan candle 1 menit, lalu muat ulang halaman agar semua chart ikut."""
        name = symbol if isinstance(symbol, str) else ""
        if not name or name == coin_store.active():
            self._sync()
            return None
        try:
            coin_store.set_active(name)
        except ValueError as exc:
            self.Error = str(exc)
            return None
        self.Open, self.Error = False, ""
        self._sync()
        await self._begin(name)
        return rx.call_script(RELOAD)

    @rx.event
    async def download(self, symbol: str):
        """Tombol "Unduh": unduh (lagi) candle 1 menit satu coin tanpa mengganti coin aktif."""
        if self.Busy or symbol not in self.Coins:
            return None
        return Coin_State.watch if await self._begin(symbol) else None

    @rx.event
    def reload_page(self):
        self.Note, self.Note_Kind = "", ""
        return rx.call_script(RELOAD)

    @rx.event(background=True)
    async def watch(self):
        """Pantau unduhan sampai selesai, lalu simpan tick perkiraan bila aturan bursa coin itu belum ada."""
        async with self:
            job, symbol = self._job, self._job_symbol
            if not job or time.time() - self._beat <= WATCH_STALE_SECONDS:
                return
            self._beat, self.Busy = time.time(), True
        kind, text = "warn", f"Unduhan {symbol} masih berjalan di backend."
        waited = 0.0
        try:
            async with httpx.AsyncClient() as client:
                while waited < MAX_POLL_SECONDS:
                    response = await client.get(
                        _backend_url("/fast_api/download_status"), params={"job": job}, timeout=10.0
                    )
                    status = response.json() if response.status_code == 200 else {}
                    state, message = status.get("state"), str(status.get("message") or "")
                    if state != "running":
                        if state == "done":
                            kind, text = ("ok" if status.get("ok") else "warn"), message
                        else:
                            kind, text = "bad", message or "Status unduhan tidak bisa dibaca."
                        break
                    async with self:
                        self._beat = time.time()
                        self._say("run", f"{symbol}: {message}")
                    await asyncio.sleep(POLL_SECONDS)
                    waited += POLL_SECONDS
        except Exception as exc:
            kind, text = "bad", f"Unduhan {symbol} tidak bisa dipantau ({type(exc).__name__})."
        if kind != "bad" and symbol not in ROW_SIZE_BUILT_IN and coin_store.tick_source(symbol) == "":
            tick = await asyncio.to_thread(coin_store.infer_tick, DATA_DIR, symbol, MARKET)
            if tick:
                coin_store.set_tick(symbol, tick)
        async with self:
            self._job, self._job_symbol, self._beat, self.Busy = "", "", 0.0, False
            self._say(kind, text)
            self._sync()


# ---------------------------------------------------------------------- tampilan
def _note() -> rx.Component:
    color = rx.match(
        Coin_State.Note_Kind,
        ("run", rx.color("blue", 11)),
        ("ok", rx.color("green", 11)),
        ("warn", rx.color("amber", 11)),
        ("bad", rx.color("red", 11)),
        rx.color("gray", 11),
    )
    return rx.cond(
        Coin_State.Note != "",
        rx.hstack(
            rx.cond(Coin_State.Busy, rx.spinner(size="1"), rx.fragment()),
            rx.text(Coin_State.Note, size="1", color=color, id="coin-note"),
            rx.cond(
                (Coin_State.Note_Kind == "ok") | (Coin_State.Note_Kind == "warn"),
                rx.button(
                    "Muat ulang halaman",
                    size="1",
                    variant="soft",
                    title="Chart membaca ulang data yang baru selesai diunduh.",
                    on_click=Coin_State.reload_page,
                ),
                rx.fragment(),
            ),
            align="center",
            spacing="2",
            wrap="wrap",
        ),
        rx.fragment(),
    )


def _row(row: rx.Var[dict[str, str]]) -> rx.Component:
    return rx.box(
        rx.hstack(
            rx.text(row["symbol"], size="2", weight="bold", width="110px"),
            rx.vstack(
                rx.text(row["range"], size="1"),
                rx.cond(row["days"] != "", rx.text(row["days"], size="1", color=rx.color("gray", 10)), rx.fragment()),
                rx.cond(
                    row["tick"] != "",
                    rx.text("Tick dasar: ", row["tick"], size="1", color=rx.color("gray", 10)),
                    rx.fragment(),
                ),
                rx.cond(row["warn"] != "", rx.text(row["warn"], size="1", color=rx.color("amber", 11)), rx.fragment()),
                spacing="0",
                flex="1",
                min_width="0",
            ),
            rx.cond(
                row["active"] == "1",
                rx.badge("Aktif", color_scheme="green", size="1"),
                rx.button(
                    "Pakai",
                    size="1",
                    variant="solid",
                    title="Jadikan coin aktif, unduh candle 1 menitnya, lalu muat ulang halaman.",
                    on_click=Coin_State.pick(row["symbol"]),
                ),
            ),
            rx.button(
                "Unduh",
                size="1",
                variant="soft",
                disabled=Coin_State.Busy,
                title="Unduh candle 1 menit futures coin ini sejak bulan di isian Unduh sejak sampai kemarin.",
                on_click=Coin_State.download(row["symbol"]),
            ),
            rx.cond(
                row["active"] == "1",
                rx.fragment(),
                rx.icon_button(
                    rx.icon("x", size=12),
                    size="1",
                    variant="ghost",
                    color_scheme="gray",
                    title="Keluarkan dari daftar. Berkas parquet-nya tidak dihapus.",
                    on_click=Coin_State.remove(row["symbol"]),
                ),
            ),
            align="center",
            spacing="3",
            width="100%",
        ),
        padding="8px 8px 8px 0",  # kanan: tombol ghost Radix bermargin negatif, tanpa ini muncul scrollbar mendatar
        border_bottom=f"1px solid {rx.color('gray', 4)}",
    )


def _dialog() -> rx.Component:
    return rx.dialog.root(
        rx.dialog.trigger(
            rx.button(
                rx.icon("settings_2", size=13),
                "Kelola coin",
                size="1",
                variant="soft",
                title="Tambah atau hapus coin, lihat data yang sudah diunduh, dan atur bulan awal unduhan.",
            )
        ),
        rx.dialog.content(
            rx.dialog.title("Pilih coin"),
            rx.vstack(
                rx.text(WHAT, size="1", color=rx.color("gray", 11)),
                rx.text(HOW, size="1", color=rx.color("gray", 11)),
                rx.text(LIMITS, size="1", color=rx.color("gray", 11)),
                rx.hstack(
                    rx.input(
                        value=Coin_State.New,
                        placeholder="ETHUSDT",
                        size="1",
                        width="140px",
                        id="coin-new",
                        on_change=Coin_State.set_new,
                    ),
                    rx.button("Tambah", size="1", on_click=Coin_State.add, id="coin-add"),
                    rx.spacer(),
                    rx.text("Unduh sejak", size="1", color=rx.color("gray", 11)),
                    rx.input(
                        default_value=Coin_State.Since,
                        key=Coin_State.Since,
                        placeholder="2020-01",
                        size="1",
                        width="90px",
                        title="Tahun-bulan awal unduhan candle, misalnya 2020-01. Makin lama makin besar: sekitar "
                        "40 MB per tahun per coin.",
                        on_blur=Coin_State.set_since,
                    ),
                    align="center",
                    spacing="2",
                    width="100%",
                ),
                rx.cond(
                    Coin_State.Error != "",
                    rx.text(Coin_State.Error, size="1", color=rx.color("red", 11), id="coin-error"),
                    rx.fragment(),
                ),
                rx.box(
                    rx.foreach(Coin_State.Rows, _row),
                    width="100%",
                    max_height="320px",
                    overflow_y="auto",
                    overflow_x="hidden",
                ),
                _note(),
                rx.hstack(
                    rx.spacer(),
                    rx.dialog.close(rx.button("Tutup", size="1", variant="soft", color_scheme="gray")),
                    width="100%",
                ),
                spacing="3",
                align="stretch",
            ),
            max_width="620px",
        ),
        open=Coin_State.Open,
        on_open_change=Coin_State.set_open,
    )


def coin_picker() -> rx.Component:
    """Pemilih coin ringkas untuk kepala halaman: daftar pilih, tombol Kelola coin, dan keadaan unduhan."""
    return rx.vstack(
        rx.hstack(
            rx.text("Coin", size="1", color=rx.color("gray", 11)),
            rx.select(
                Coin_State.Coins,
                value=Coin_State.Active,
                size="1",
                on_change=Coin_State.pick,
            ),
            _dialog(),
            align="center",
            spacing="2",
        ),
        rx.cond(Coin_State.Open, rx.fragment(), _note()),
        align="end",
        spacing="1",
        on_mount=Coin_State.load,
        id="coin-picker",
    )
