"""Cermin order ke testnet: tiap masuk dan keluar akun paper dikirim sebagai order MARKET ke bursa uji.

Kegunaan: menguji PIPA order (tanda tangan, pengiriman, isi, pencocokan posisi) dengan uang mainan sebelum ada
kode order sungguhan. Ini bukan penilaian strategi dan bukan ukuran kualitas eksekusi.

Cara kerja:

- Akun paper tetap pembuat keputusan. Live engine tidak diubah; modul ini hanya membaca kejadiannya.
- Kejadian `entry` -> order MARKET searah posisi. Kejadian `exit` -> order MARKET `reduceOnly` sebesar posisi
  yang benar-benar dipegang cermin ini di bursa.
- Modul ini punya buku sendiri (`held`): jumlah bertanda yang seharusnya ada di bursa akibat ordernya sendiri.
  Sesudah tiap order, dan berkala, posisi bursa dicocokkan dengan buku itu. Bila berbeda, cermin BERHENTI
  membuka posisi baru dan menulis file `KILL` supaya engine paper juga berhenti membuka posisi. Order penutup
  (`reduceOnly`) tetap dikirim karena hanya bisa mengurangi posisi.
- Tiap niat order ditulis ke `orders.jsonl` SEBELUM dikirim. Bila program mati di tengah pengiriman, niat tanpa
  hasil dicari lagi ke bursa lewat nomor order buatan klien saat sesi dilanjutkan.
- Order yang nasibnya tidak diketahui (timeout, HTTP 5xx) TIDAK dikirim ulang; statusnya ditanyakan ke bursa.
- Order yang setelah ditunggu belum berstatus akhir: bagian yang sudah terisi masuk buku, cermin berhenti, dan
  order itu ditanyakan lagi saat sesi dilanjutkan (hanya tambahan isiannya yang dihitung).
- Saat sesi dilanjutkan, posisi bursa yang tidak lagi dipegang akun paper (program mati di antara penyimpanan
  keadaan engine dan pengiriman order keluar) TIDAK ditutup otomatis (keputusan pemilik 30 Des 2026). Cermin
  berhenti (file `KILL`), order stop dan take profit yang ada di bursa dibiarkan terpasang, dan layar memuat
  besar posisi, keadaan order stop-nya, dan langkah yang harus dilakukan pemilik di Binance Demo Trading.
- Order stop di bursa (`use_stop=True`): setelah order masuk terisi, satu order `STOP_MARKET` `closePosition`
  dipasang di harga stop akun paper (dibulatkan ke kelipatan harga bursa, ke arah yang lebih ketat). Order itu
  hidup di bursa, jadi tetap melindungi posisi saat program mati. Sebelum order keluar dikirim, order stop
  dibatalkan dulu. Bila order stop sudah terpicu, buku dikosongkan dan order keluar akun paper tidak dikirim.
  Bila harga stop sudah terlewati saat mau dipasang (bursa menolak dengan kode -2021), posisi langsung
  ditutup. Order stop yang ditolak, hilang, atau tidak bisa dibatalkan menghentikan cermin.
- Take profit di bursa (`use_take_profit=True`, butuh `use_stop=True`): bila trade paper punya `take_profit` yang
  sah, satu order `TAKE_PROFIT_MARKET` `closePosition` dipasang SETELAH order stop dipastikan aktif (stop selalu
  lebih dulu). Harga pemicu = take profit akun paper, dibulatkan ke kelipatan harga bursa menjauhi harga masuk,
  supaya bursa tidak mengambil untung lebih awal daripada akun paper. Bila take profit terpicu dan selesai,
  order stop dibatalkan; bila order stop terpicu, take profit dibatalkan; order keluar akun paper membatalkan
  keduanya. Take profit yang ditolak (termasuk harga sudah terlewati) atau hilang hanya PERINGATAN: posisi tetap
  dilindungi order stop dan tetap ditutup akun paper saat take profit-nya tercapai. Take profit yang nasib
  pemasangannya tidak diketahui menghentikan cermin (buku tidak lagi pasti).
- Penolakan (`on_reject="close"`, bawaan CLI; keputusan pemilik 30 Des 2026): bila order ditolak bursa atau
  perlindungan gagal selama sesi berjalan, cermin berhenti DAN meratakan akun testnet: posisi bursa ditutup
  dengan order MARKET `reduceOnly` (ukuran dan sisi dari posisi bursa yang baru dicek, satu order per
  pengecekan, dicoba sampai nol), order stop baru dibatalkan setelah posisi nol, lalu cermin berhenti dengan
  alasan yang jelas. `on_reject="halt"` = perilaku lama. Posisi yatim saat mulai tetap tidak ditutup.
- Satu sesi hanya boleh dipegang satu proses: file `orders.lock` dibuat saat mulai dan dihapus saat berhenti.

Batasan yang perlu diketahui pembaca angka:

- Engine baru melihat candle setelah candle itu tutup. Jadi order masuk dikirim kira-kira satu candle dasar
  (bawaan 60 detik) setelah harga acuan paper, dan order keluar karena stop bisa terlambat sampai satu candle
  dasar. `slip_bps` di catatan memuat pergerakan harga selama jeda itu.
- Tanpa order stop di bursa (`use_stop=False`), posisi di bursa terbuka tanpa pelindung bila program mati.
- Tanpa take profit di bursa (`use_take_profit=False`), take profit dijalankan akun paper setelah candle tutup.
- Order stop terpicu oleh harga kontrak terakhir di bursa saat itu juga, sedangkan akun paper baru menilai stop
  setelah candle tutup. Jadi harga keluar keduanya bisa berbeda, dan bursa bisa keluar pada sentuhan yang
  tidak terlihat di candle.
- Kejadian masuk yang sudah basi (mis. candle yang dikejar setelah `--resume`) tidak dikirim.
"""

from __future__ import annotations

import contextlib
import json
import os
import secrets
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_EVEN, Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Protocol

from .._1_data_n_research.io.base import DataSourceError
from .._1_data_n_research.io.binance_signed import (
    STOP_FIRED,
    STOP_GONE,
    STOP_WAITING,
    OrderRejected,
    OrderResult,
    OrderUnknown,
    StopResult,
)
from .engine import EVENT_ENTRY, EVENT_EXIT

ORDERS_FILE = "orders.jsonl"
LOCK_FILE = "orders.lock"
STATE_OK = "ok"
STATE_HALTED = "halted"
_FINAL = frozenset({"FILLED", "CANCELED", "REJECTED", "EXPIRED", "EXPIRED_IN_MATCH"})
_ZERO = Decimal(0)
_SNAP = Decimal("0.000001")  # qty yang meleset dari kelipatan sebesar ini (bagian step) dianggap galat pembulatan
_COUNTS = (
    "sent",
    "filled",
    "partial",
    "rejected",
    "unknown",
    "skipped",
    "stops_placed",
    "stops_fired",
    "tps_placed",
    "tps_fired",
    "tps_failed",
)
_CODES_CROSSED = frozenset({-2021, -4142})  # bursa: order stop akan langsung terpicu (harga sudah terlewati)
_TICK_SNAP = Decimal("1e-12")  # bagian dari harga yang dianggap galat float saat membulatkan harga pemicu
_STOP_DONE = "FINISHED"  # order hasil pemicuan sudah berstatus akhir (terisi atau batal)
STOP_MISMATCH = "MISMATCH"  # bursa melaporkan order stop yang isinya berbeda dari yang diminta
STOP_UNKNOWN = "UNKNOWN"  # order stop yang nasib pemasangannya belum diketahui
_STOP_ENDED = frozenset({"stop_cancel", "stop_filled", "stop_rejected", "stop_crossed", "stop_lost"})
_TP_ENDED = frozenset({"tp_cancel", "tp_filled", "tp_rejected", "tp_crossed", "tp_lost"})
_NONE, _CANCELED, _FIRED, _STUCK = "none", "canceled", "fired", "stuck"  # hasil `_clear_stop`
ON_REJECT_CLOSE = "close"  # order ditolak atau perlindungan gagal: tutup posisi bursa, lalu berhenti
ON_REJECT_HALT = "halt"  # order ditolak atau perlindungan gagal: berhenti, posisi bursa untuk pemilik
ON_REJECT_CHOICES = (ON_REJECT_CLOSE, ON_REJECT_HALT)
_CODE_REDUCE_ONLY_REJECT = -2022  # bursa: order reduceOnly bertabrakan dengan order terbuka lain
_FLATTEN = "flatten"  # nama kejadian order penutup dari `_flatten`


class MirrorError(RuntimeError):
    """Cermin testnet tidak bisa dimulai (akun belum siap, posisi tidak cocok, sesi dipegang proses lain)."""


class Exchange(Protocol):
    """Yang dibutuhkan cermin dari bursa. Di tes diisi bursa tiruan."""

    def hedge_mode(self) -> bool: ...

    def position_amount(self, symbol: str) -> Decimal: ...

    def open_order_count(self, symbol: str) -> int: ...

    def available_balance(self, asset: str = "USDT") -> Decimal | None: ...

    def market_order(
        self, *, symbol: str, side: str, quantity: str, reduce_only: bool, client_id: str
    ) -> OrderResult: ...

    def find_order(self, *, symbol: str, client_id: str) -> OrderResult | None: ...

    def open_stop_ids(self, symbol: str) -> list[str]: ...

    def place_stop(self, *, symbol: str, side: str, trigger_price: str, client_id: str) -> StopResult: ...

    def place_take_profit(self, *, symbol: str, side: str, trigger_price: str, client_id: str) -> StopResult: ...

    def find_stop(self, *, client_id: str) -> StopResult | None: ...

    def cancel_stop(self, *, client_id: str) -> None: ...


def _dec(value: Any) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def _text(value: Decimal) -> str:
    """Angka desimal tanpa notasi ilmiah (Binance menolak `1E-3`)."""
    return format(value, "f")


def _alive(pid: int) -> bool:
    """True bila proses `pid` masih hidup. Di Windows tidak bisa dicek dengan aman, jadi dianggap hidup."""
    if pid == os.getpid():
        return False  # sisa objek lama di proses yang sama
    if os.name == "nt":
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def _same_side(amount: Decimal, paper_side: int) -> bool:
    """True bila posisi `amount` searah dengan posisi akun paper (`paper_side` +1 LONG, -1 SHORT, 0 kosong)."""
    return paper_side != 0 and (amount > 0) == (paper_side > 0)


class ExchangeMirror:
    """Kirim kejadian masuk dan keluar engine ke bursa uji dan jaga buku posisinya.

    Args:
        exchange: Penghubung bursa (lihat `Exchange`).
        symbol: Simbol yang diperdagangkan.
        step: Kelipatan qty simbol itu di bursa.
        directory: Folder sesi; `orders.jsonl` ditulis di sini.
        kill_path: File `KILL` sesi. Dibuat saat cermin berhenti.
        base_ms: Panjang candle dasar engine (milidetik); dipakai menilai kejadian basi.
        clock: Jam (detik epoch).
        sleep: Fungsi tidur; diganti di tes.
        out: Fungsi cetak satu baris ke layar.
        poll_tries, poll_wait: Berapa kali dan berapa lama menunggu saat menanyakan order atau posisi.
        stale_ms: Kejadian masuk lebih tua dari ini tidak dikirim. Kosong = dua candle dasar.
        quote_asset: Aset saldo yang ditampilkan saat mulai.
        tick: Kelipatan harga simbol itu di bursa; wajib bila `use_stop=True`.
        use_stop: True = pasang order stop pelindung di bursa setelah order masuk terisi.
        use_take_profit: True = pasang juga order take profit di bursa (hanya bersama `use_stop=True`).
        on_reject: `"halt"` = berhenti dan biarkan posisi bursa untuk pemilik (perilaku lama). `"close"` = bila
            order ditolak atau perlindungan gagal selama sesi berjalan, posisi bursa ditutup dengan order
            `reduceOnly` (dicoba tiap pengecekan sampai nol), order stop dan take profit dibereskan, baru berhenti.
    """

    def __init__(
        self,
        exchange: Exchange,
        *,
        symbol: str,
        step: Decimal | str,
        directory: str | Path,
        kill_path: str | Path,
        base_ms: int,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
        out: Callable[[str], None] = print,
        poll_tries: int = 5,
        poll_wait: float = 0.5,
        stale_ms: int | None = None,
        quote_asset: str = "USDT",
        tick: Decimal | str | None = None,
        use_stop: bool = False,
        use_take_profit: bool = False,
        on_reject: str = ON_REJECT_HALT,
    ) -> None:
        self.step = _dec(step)
        if self.step <= 0:
            raise ValueError("step harus lebih dari 0")
        self.tick = None if tick is None else _dec(tick)
        self.use_stop = bool(use_stop)
        if self.use_stop and (self.tick is None or self.tick <= 0):
            raise ValueError("tick (kelipatan harga bursa) wajib dan harus lebih dari 0 bila use_stop=True")
        self.use_take_profit = bool(use_take_profit)
        if self.use_take_profit and not self.use_stop:
            raise ValueError("use_take_profit=True hanya bersama use_stop=True: take profit tidak menggantikan stop")
        if on_reject not in ON_REJECT_CHOICES:
            raise ValueError(f"on_reject harus salah satu dari {', '.join(ON_REJECT_CHOICES)}")
        self.on_reject = on_reject
        if base_ms <= 0 or poll_tries < 1 or poll_wait < 0:
            raise ValueError("base_ms dan poll_tries harus positif; poll_wait tidak boleh negatif")
        self.exchange = exchange
        self.symbol = symbol
        self.quote_asset = quote_asset
        self.path = Path(directory) / ORDERS_FILE
        self.lock_path = Path(directory) / LOCK_FILE
        self.kill_path = Path(kill_path)
        self.base_ms = int(base_ms)
        self.stale_ms = 2 * self.base_ms if stale_ms is None else int(stale_ms)
        self.poll_tries = int(poll_tries)
        self.poll_wait = float(poll_wait)
        self._clock = clock
        self._sleep = sleep
        self._out = out
        self.sid = ""
        self.held = _ZERO  # bertanda: positif LONG, negatif SHORT
        self.state = STATE_OK
        self.reason = ""
        self._reasons: list[str] = []  # semua sebab berhenti yang berbeda, urut kejadian
        self._live_id = ""  # nomor order stop yang sudah dihitung sebagai terpasang
        self.exchange_amount: Decimal | None = None
        self.checked_ms: int | None = None
        self.check_error = ""
        self.counts = dict.fromkeys(_COUNTS, 0)
        self.last: dict[str, Any] | None = None
        self.stop: dict[str, str] | None = None  # order stop yang terpasang: client_id, side, trigger, status
        self.tp: dict[str, str] | None = None  # order take profit yang terpasang: client_id, side, trigger, status
        self._tp_live_id = ""  # nomor order take profit yang sudah dihitung sebagai terpasang
        self.tp_check_error = ""  # pengecekan take profit terakhir gagal (bursa tidak bisa ditanya)
        self._stopped_out = False  # posisi terakhir ditutup order bersyarat; order keluar akun paper belum datang
        self._closed_by = "order stop"  # order bersyarat yang terakhir menutup posisi (untuk pesan)
        self._exit_due: Mapping[str, Any] | None = None  # order keluar akun paper yang ditahan order bersyarat
        self._due_tp = False  # order keluar itu ditahan take profit (bukan order stop)
        self._retired: set[str] = set()  # order stop sesi ini yang sudah berakhir (daftar bursa bisa tertinggal)
        self.stop_checked_ms: int | None = None  # kapan order stop terakhir dipastikan ke bursa
        self.stop_check_error = ""  # pengecekan order stop terakhir gagal (bursa tidak bisa ditanya)
        self._slips: list[float] = []
        self._delays: list[int] = []
        self._seen: set[str] = set()
        self._filled: dict[str, Decimal] = {}  # isian terakhir yang sudah masuk buku, per nomor order
        self._closing = threading.Event()  # sesi sedang berhenti: jangan membuka posisi lagi
        self._closing_reason = ""
        self._owns_lock = False
        self._lock = threading.RLock()  # order dan pencocokan tidak boleh berjalan bersamaan
        # Penutupan posisi bursa (`on_reject="close"`), lihat `_flatten`.
        self._flat_reason = ""  # sebab penutupan yang sedang berjalan; kosong = tidak ada
        self._flat_base = 0  # waktu mulai penutupan: dasar nomor order buatan klien yang deterministik
        self._flat_tries = 0  # jumlah order penutup yang sudah dikirim untuk penutupan ini
        self._flat_wait: dict[str, Any] | None = None  # niat order penutup terakhir yang nasibnya belum jelas
        self._flat_drop_tp = False  # bursa menolak -2022: take profit dibatalkan dulu sebelum percobaan berikutnya
        # Bursa menolak -2022 dan take profit sudah tidak ada: order stop dibatalkan TEPAT sebelum order penutup
        # berikutnya (keputusan pemilik 30 Des 2026). Tanpa -2022, order stop tidak pernah disentuh sebelum nol.
        self._flat_drop_stop = False
        self._flat_sent = False  # order penutup sudah dikirim pada pengecekan ini (maksimal satu per pengecekan)
        self._flat_running = False  # `_flatten` sedang berjalan (cegah pemanggilan bersarang)
        self._busy = False  # sedang di dalam `handle`: pencocokan di dalamnya termasuk pengecekan yang sama
        self._snapshot: dict[str, Any] = {}
        self._refresh()

    # ------------------------------------------------------------------ dasar
    def _now(self) -> int:
        return int(self._clock() * 1000)

    def _record(self, kind: str, *, sync: bool = False, **fields: Any) -> dict[str, Any]:
        """Tambah satu baris ke `orders.jsonl`. `sync=True` memaksa baris itu sampai ke disk sebelum lanjut.

        Bila file tidak diakhiri baris baru (baris terakhir terpotong saat program mati), baris baru dimulai di
        baris tersendiri supaya tidak ikut rusak.
        """
        row = {"kind": kind, "time_ms": self._now(), **fields}
        data = (json.dumps(row, default=str, allow_nan=False) + "\n").encode("utf-8")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a+b") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            if size:
                handle.seek(size - 1)
                if handle.read(1) != b"\n":
                    data = b"\n" + data
            handle.write(data)
            if sync:
                handle.flush()
                os.fsync(handle.fileno())
        return row

    def _entry_qty(self, value: Any) -> Decimal:
        """Qty order pembuka: dibulatkan KE BAWAH ke kelipatan bursa (galat pembulatan float diabaikan)."""
        ratio = _dec(value) / self.step
        nearest = ratio.quantize(Decimal(1), rounding=ROUND_HALF_EVEN)
        units = nearest if abs(ratio - nearest) <= _SNAP else ratio.to_integral_value(rounding=ROUND_FLOOR)
        return units * self.step

    @property
    def guarding(self) -> bool:
        """True selama ada order bersyarat yang dipegang atau order keluar yang ditahan: pencocokan wajib jalan."""
        return self.stop is not None or self.tp is not None or self._exit_due is not None or bool(self._flat_reason)

    @property
    def halted(self) -> bool:
        return self.state == STATE_HALTED

    def halt(self, reason: str) -> None:
        """Berhenti membuka posisi baru dan minta engine paper ikut berhenti (file `KILL`)."""
        with self._lock:
            if self.halted:
                if reason in self._reasons:
                    return
                # Sudah berhenti, tetapi ini sebab BARU: operator harus melihat yang terakhir, bukan hanya yang awal.
                self._reasons.append(reason)
                self.reason = f"{reason}; sebelumnya: {self._reasons[0]}"
                try:
                    self._record("halt", reason=reason, held=_text(self.held), again=True)
                except (OSError, ValueError) as exc:
                    self._out(f"[testnet] catatan order gagal ditulis ({type(exc).__name__}).")
                self._out(f"[testnet] masalah tambahan saat cermin sudah berhenti: {reason}.")
                self._refresh()
                return
            self.state, self.reason = STATE_HALTED, reason
            self._reasons = [reason]
            try:
                self._record("halt", reason=reason, held=_text(self.held))
            except (OSError, ValueError) as exc:
                self._out(f"[testnet] catatan order gagal ditulis ({type(exc).__name__}).")
            try:
                if not self.kill_path.exists():
                    self.kill_path.parent.mkdir(parents=True, exist_ok=True)
                    self.kill_path.write_text(f"Dibuat cermin testnet: {reason}\n", encoding="utf-8")
            except OSError as exc:
                self._out(f"[testnet] file KILL gagal ditulis ({type(exc).__name__}); hentikan sesi secara manual.")
            self._out(
                f"[testnet] BERHENTI membuka posisi baru: {reason}. Posisi di buku cermin {_text(self.held)}. "
                "Periksa akun testnet, lalu lanjutkan sesi dengan --resume (hapus file KILL bila sudah beres)."
            )
            self._refresh()

    def stop_opening(self, reason: str) -> None:
        """Sesi sedang berhenti: order pembuka yang belum dikirim dibatalkan. Order penutup tetap jalan.

        Aman dipanggil dari thread mana pun dan tidak menunggu order yang sedang dikirim.
        """
        self._closing_reason = reason
        self._closing.set()

    # ------------------------------------------------------------------ penutupan posisi bursa
    def _fail(self, reason: str, *, clash: bool = False) -> None:
        """Masalah yang meninggalkan posisi bursa tanpa pelindung pasti, atau tanpa pasangan di akun paper.

        Selalu berhenti (`halt`). Dengan `on_reject="close"`, penutupan posisi bursa juga dimulai: `_flatten`
        dijalankan di akhir `handle` dan di tiap pencocokan sampai posisi bursa nol dan order pengaman bersih.

        Masalah yang baru ditemukan saat sesi sedang berhenti (`stop_opening`, mis. pencocokan akhir) tidak
        memulai penutupan: tidak ada pengecekan berikutnya untuk mencoba lagi, dan akun paper masih memegang
        posisinya. Penutupan yang sudah berjalan tetap dicoba sekali lagi di pencocokan akhir.

        `clash=True`: masalahnya adalah order `reduceOnly` yang ditolak bursa dengan -2022. Order pengaman yang
        mungkin menjadi sebabnya dibatalkan sebelum order penutup pertama: take profit dulu bila ada, order stop
        bila take profit tidak ada.
        """
        self.halt(reason)
        if self.on_reject != ON_REJECT_CLOSE or self._flat_reason or self._closing.is_set():
            return
        # Dasar nomor order selalu baru, juga bila penutupan kedua dimulai pada milidetik yang sama.
        self._flat_reason, self._flat_base, self._flat_tries = reason, max(self._now(), self._flat_base + 1), 0
        self._flat_wait = None
        self._flat_drop_tp = clash and self.tp is not None
        self._flat_drop_stop = clash and self.tp is None
        self._record("flatten", sync=True, reason=reason, held=_text(self.held))
        self._out(
            f"[testnet] posisi testnet akan DITUTUP (--on-reject close): {reason}. Dicoba di tiap pengecekan sampai "
            "posisi bursa nol; order pembuka tidak dikirim."
        )

    def _send_failed(self, event: str, reason: str, *, clash: bool = False) -> None:
        """Order MARKET gagal. Order penutup dari `_flatten` sendiri dicoba lagi di pengecekan berikutnya."""
        if event == _FLATTEN:
            self.halt(reason)
        else:
            self._fail(reason, clash=clash)

    def _flat_note(self, outcome: str, **fields: Any) -> None:
        self._record("flatten_try", outcome=outcome, tries=self._flat_tries, **fields)
        self._out(f"[testnet] penutupan posisi testnet: {outcome}.")

    def _flatten(self) -> None:
        """Satu langkah penutupan posisi bursa (`on_reject="close"`). Paling banyak satu order per pengecekan.

        1. Order penutup sebelumnya yang nasibnya belum jelas ditanyakan dulu (`find_order`); bila belum berstatus
           akhir, tidak ada order baru.
        2. Posisi bursa dibaca ulang. Bukan nol: satu order MARKET `reduceOnly` sebesar posisi itu, sisinya
           mengurangi posisi. Order stop dan take profit TIDAK dibatalkan sebelum posisi nol, kecuali setelah
           bursa menolak dengan -2022: take profit dibatalkan dulu (bukan pelindung); bila ditolak -2022 lagi atau
           take profit memang tidak ada, order stop dibatalkan tepat sebelum order penutup berikutnya.
        3. Posisi nol: catatan disamakan, take profit lalu order stop dibatalkan dan dipastikan. Setelah bersih,
           cermin berhenti dengan alasan yang jelas.
        """
        if not self._flat_reason or self._flat_sent or self._flat_running:
            return
        self._flat_running = True
        try:
            self._flatten_step()
        except Exception as exc:  # jalur order: berhenti, penutupan dicoba lagi di pengecekan berikutnya
            self.halt(f"kesalahan tak terduga saat menutup posisi testnet ({type(exc).__name__})")
        finally:
            self._flat_running = False

    def _flatten_step(self) -> None:
        self._exit_due, self._due_tp = None, False  # order keluar yang ditahan digantikan penutupan ini
        if self._flat_wait is not None:
            intent = self._flat_wait
            found = self._lookup(str(intent["client_id"]))
            if found is not None:
                self._apply(found, intent, late=True)
                if found.status not in _FINAL:
                    return self._flat_note("menunggu order penutup sebelumnya", client_id=intent["client_id"])
            self._flat_wait = None  # tidak dikenal bursa setelah ditanya: order itu tidak sampai
        try:
            amount = _dec(self.exchange.position_amount(self.symbol))
        except DataSourceError as exc:
            self.check_error = type(exc).__name__
            return self._flat_note("posisi bursa tidak bisa dicek; dicoba lagi", detail=type(exc).__name__)
        self.exchange_amount, self.checked_ms = amount, self._now()
        if amount != _ZERO:
            if self._flat_drop_tp and self.tp is not None:
                self._clear_tp()
            if self._flat_drop_stop and self.stop is not None:
                dropped = self.stop["client_id"]
                outcome = self._clear_stop()
                self._flat_note(
                    "order stop dibatalkan tepat sebelum order penutup (bursa menolak -2022)",
                    client_id=dropped,
                    canceled=outcome == _CANCELED,
                )
                if outcome == _FIRED:
                    return None  # order stop ternyata terpicu: posisi dibaca ulang di pengecekan berikutnya
            self._flat_tries += 1
            self._flat_sent = True
            tag = f"f{self._flat_tries}"
            side = "SELL" if amount > 0 else "BUY"  # selalu mengurangi posisi bursa yang baru dicek
            self._flat_note("order penutup dikirim", side=side, qty=_text(abs(amount)), exchange=_text(amount))
            filled = self._send(
                event=_FLATTEN,
                tag=tag,
                side=side,
                qty=abs(amount),
                reduce_only=True,
                source={"time_ms": self._flat_base},
            )
            last = self.last or {}
            client_id = self._client_id(self._flat_base, tag)
            if last.get("kind") == "rejected" and last.get("code") == _CODE_REDUCE_ONLY_REJECT:
                if self.tp is not None and not self._flat_drop_tp:
                    self._flat_drop_tp = True
                else:
                    self._flat_drop_stop = True
            if last.get("kind") == "unknown" or (last.get("kind") == "result" and not last.get("final", True)):
                self._flat_wait = {
                    "client_id": client_id,
                    "side": side,
                    "qty": _text(abs(amount)),
                    "event": _FLATTEN,
                    "event_time": self._flat_base,
                }
            if not filled:
                return
            try:
                amount = _dec(self.exchange.position_amount(self.symbol))
            except DataSourceError as exc:
                self.check_error = type(exc).__name__
                return
            self.exchange_amount, self.checked_ms = amount, self._now()
            if amount != _ZERO:
                return self._flat_note("posisi bursa belum nol; dicoba lagi", exchange=_text(amount))
        if self.held != _ZERO:
            self._record("adopt", before=_text(self.held), after="0", reason="penutupan --on-reject close")
            self.held = _ZERO
        if self.tp is not None:
            self._clear_tp()
        if self.stop is not None:
            self._clear_stop()
        if self.stop is not None or self.tp is not None:
            leftover = ", ".join(order["client_id"] for order in (self.stop, self.tp) if order is not None)
            return self._flat_note(f"posisi nol, tetapi order pengaman {leftover} belum dipastikan batal")
        reason, tries = self._flat_reason, self._flat_tries
        self._flat_reason, self._flat_wait, self._exit_due = "", None, None
        self._record("flat", reason=reason, tries=tries)
        done = "sudah DITUTUP" if tries else "tidak memegang posisi (tidak ada yang ditutup)"
        self._out(f"[testnet] akun testnet {done}; order stop dan take profit sesi ini sudah bersih.")
        self.halt(f"akun testnet {done} setelah: {reason}; order pembuka tidak dikirim sampai pemilik memeriksa")

    # ------------------------------------------------------------------ kunci sesi
    def _acquire(self) -> None:
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        for _ in range(2):
            try:
                handle = os.open(self.lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                try:
                    owner = int(self.lock_path.read_text(encoding="utf-8").strip() or 0)
                except (OSError, ValueError):
                    owner = 0
                if owner > 0 and _alive(owner):
                    raise MirrorError(
                        f"Sesi ini sedang dipegang proses lain (pid {owner}, lihat {self.lock_path}). Dua proses pada "
                        "satu sesi testnet bisa mengirim order ganda. Hentikan proses itu; bila proses itu memang "
                        "sudah mati, hapus file tersebut."
                    ) from None
                with contextlib.suppress(OSError):
                    self.lock_path.unlink()  # kunci basi: pemiliknya sudah mati
                continue
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                stream.write(str(os.getpid()))
            self._owns_lock = True
            return
        raise MirrorError(f"Kunci sesi {self.lock_path} tidak bisa diambil.")

    def close(self) -> None:
        """Lepas kunci sesi. Aman dipanggil berkali-kali."""
        if self._owns_lock:
            self._owns_lock = False
            with contextlib.suppress(OSError):
                self.lock_path.unlink()

    # ------------------------------------------------------------------ mulai dan lanjut
    def _read(self) -> tuple[list[dict[str, Any]], int]:
        """Baca `orders.jsonl`. Mengembalikan baris yang terbaca dan jumlah baris rusak yang dilewati."""
        if not self.path.exists():
            return [], 0
        rows: list[dict[str, Any]] = []
        broken = 0
        with self.path.open("r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except (ValueError, RecursionError):
                    broken += 1  # baris yang terpotong saat program mati
                    continue
                if isinstance(row, dict):
                    rows.append(row)
                else:
                    broken += 1
        return rows, broken

    def start(
        self,
        *,
        resume: bool,
        adopt: bool = False,
        paper_side: int = 0,
        paper_qty: Decimal | float | None = None,
        paper_stop: float | None = None,
        paper_take_profit: float | None = None,
    ) -> None:
        """Siapkan cermin sebelum candle pertama diproses.

        Sesi baru: akun harus mode satu arah, tanpa posisi dan tanpa order terbuka untuk simbol ini. Semua
        pemeriksaan ke bursa selesai dulu sebelum catatan order ditulis.
        Sesi lanjutan: buku dibangun ulang dari `orders.jsonl`, niat yang belum punya hasil akhir ditanyakan ke
        bursa, tidak boleh ada order terbuka, lalu posisi bursa harus sama dengan buku. `adopt=True` memakai
        posisi bursa sebagai buku, hanya bila akun paper memegang posisi searah. Posisi yang tidak dipegang akun
        paper (`paper_side`: +1 LONG, -1 SHORT, 0 kosong) TIDAK ditutup: cermin berhenti (file `KILL`), order stop
        dan take profit di bursa dibiarkan, dan `MirrorError` memuat langkah untuk pemilik. Posisi searah yang
        ukurannya berbeda dari `paper_qty` dibiarkan, tetapi dicatat dan diberitakan.

        Order stop: sesi baru menuntut tidak ada order bersyarat terbuka. Sesi lanjutan menanyakan order stop
        miliknya ke bursa (terpicu selama program mati = buku dikosongkan), menolak order bersyarat lain, dan
        bila `use_stop=True` memasang stop di `paper_stop` (harga stop akun paper) untuk posisi searah yang belum
        punya stop atau yang stop-nya berada di harga lain. Take profit diperlakukan sama dengan
        `paper_take_profit` (take profit akun paper) bila `use_take_profit=True`, setelah order stop.

        Raises:
            MirrorError: Akun belum siap, posisi tidak cocok, atau sesi dipegang proses lain.
            DataSourceError: Bursa tidak bisa dihubungi.
        """
        with self._lock:
            if resume and not self.path.exists():
                raise MirrorError(
                    f"{self.path} tidak ada: sesi ini tidak dimulai sebagai sesi testnet. Lanjutkan dengan mode "
                    "asalnya, atau buat sesi testnet baru dengan nama lain."
                )
            rows, broken = self._read()
            if not resume and any(row.get("kind") == "intent" for row in rows):
                raise MirrorError(
                    f"{self.path} sudah memuat order; sesi baru tidak boleh menimpa catatan order lama. Pakai nama "
                    "sesi lain atau hapus folder sesi itu."
                )
            self._acquire()
            try:
                self._start(
                    rows,
                    broken,
                    resume=resume,
                    adopt=adopt,
                    paper_side=paper_side,
                    paper_qty=paper_qty,
                    paper_stop=paper_stop,
                    paper_take_profit=paper_take_profit,
                )
            except BaseException:
                self.close()
                raise
            finally:
                self._refresh()

    def _start(
        self,
        rows: list[dict[str, Any]],
        broken: int,
        *,
        resume: bool,
        adopt: bool,
        paper_side: int,
        paper_qty: Decimal | float | None,
        paper_stop: float | None,
        paper_take_profit: float | None = None,
    ) -> None:
        exchange = self.exchange
        if exchange.hedge_mode():
            raise MirrorError(
                "Akun testnet memakai mode hedge (dua arah). Ubah ke mode satu arah (One-way) di pengaturan akun "
                "Demo Trading, lalu jalankan lagi."
            )
        amount = _dec(exchange.position_amount(self.symbol))
        open_orders = exchange.open_order_count(self.symbol)
        stop_ids = list(exchange.open_stop_ids(self.symbol))
        balance = exchange.available_balance(self.quote_asset)
        if not resume and (amount != _ZERO or open_orders or stop_ids):
            raise MirrorError(
                f"Akun testnet belum bersih untuk {self.symbol}: posisi {_text(amount)}, order terbuka "
                f"{open_orders}, order bersyarat (stop) terbuka {len(stop_ids)}. Tutup posisi dan batalkan order "
                "itu dulu; sesi ini butuh simbol yang hanya dipakainya sendiri."
            )
        # Semua pemeriksaan awal ke bursa sudah lolos; baru dari sini catatan order ditulis.
        for row in rows:
            if row.get("kind") == "session" and isinstance(row.get("sid"), str):
                self.sid = row["sid"]
        if not self.sid:
            self.sid = secrets.token_hex(4)
            self._record("session", sid=self.sid, symbol=self.symbol, step=_text(self.step))
        if broken:
            self._out(
                f"[testnet] {broken} baris {ORDERS_FILE} tidak terbaca (terpotong saat program mati) dan dilewati. "
                "Posisi bursa tetap dicocokkan dengan catatan di bawah ini."
            )
        if resume:
            try:
                unfinished = self._rebuild(rows)
            except (InvalidOperation, KeyError, TypeError, ValueError) as exc:
                raise MirrorError(
                    f"{self.path} tidak bisa dibaca ulang ({type(exc).__name__}). Periksa akun Demo Trading, tutup "
                    "posisinya, lalu mulai sesi testnet baru dengan nama lain."
                ) from exc
            self._resume_stop()
            self._resume_tp()
            amount = _dec(exchange.position_amount(self.symbol))  # dibaca lagi: pemulihan bisa mengubah buku
            open_orders = exchange.open_order_count(self.symbol)
            stop_ids = list(exchange.open_stop_ids(self.symbol))
        else:
            unfinished = []
        own = None if self.stop is None else self.stop["client_id"]
        own_tp = None if self.tp is None else self.tp["client_id"]
        foreign = [client_id for client_id in stop_ids if client_id not in (own, own_tp)]
        self.exchange_amount, self.checked_ms = amount, self._now()
        self._record(
            "start",
            resume=resume,
            held=_text(self.held),
            exchange=_text(amount),
            open_orders=open_orders,
            open_stops=len(stop_ids),
            stop=own,
            take_profit=own_tp,
            use_stop=self.use_stop,
            use_take_profit=self.use_take_profit,
            balance=None if balance is None else _text(balance),
            paper_side=paper_side,
        )
        shown = "tidak diketahui" if balance is None else f"{_text(balance)} {self.quote_asset}"
        self._out(
            f"[testnet] akun siap: posisi {_text(amount)}, order terbuka {open_orders}, order stop terbuka "
            f"{len(stop_ids)}, saldo bebas {shown}."
        )
        if unfinished:
            raise MirrorError(
                f"Order {', '.join(unfinished)} dari sesi sebelumnya belum selesai di akun testnet (order terbuka "
                f"menurut bursa: {open_orders}). Tunggu sampai terisi atau batalkan di Demo Trading, lalu lanjutkan "
                "lagi dengan --resume."
            )
        if open_orders:
            raise MirrorError(
                f"Masih ada {open_orders} order terbuka untuk {self.symbol} di akun testnet. Sesi ini hanya "
                "mengirim order MARKET, jadi seharusnya tidak ada. Batalkan order itu di Demo Trading, lalu "
                "lanjutkan lagi dengan --resume."
            )
        if foreign:
            raise MirrorError(
                f"Ada {len(foreign)} order bersyarat (stop/take profit) untuk {self.symbol} di akun testnet yang "
                "bukan milik sesi ini. Order seperti itu bisa menutup posisi sesi ini tanpa sepengetahuannya. "
                "Batalkan di Demo Trading, lalu lanjutkan lagi dengan --resume."
            )
        if self.stop is not None and self.stop["status"] == "NEW" and own not in stop_ids:
            raise MirrorError(
                f"Order stop {own} berstatus NEW menurut bursa tetapi tidak ada di daftar order bersyarat terbuka "
                f"{self.symbol}. Periksa di Demo Trading, lalu lanjutkan lagi dengan --resume."
            )
        if self.stop is not None and self.stop["status"] not in ("NEW", *STOP_FIRED):
            raise MirrorError(
                f"Order stop {own} berstatus {self.stop['status']} yang tidak dikenal kode ini. Periksa di Demo "
                "Trading, lalu lanjutkan lagi dengan --resume."
            )
        if self.stop is not None and self.stop["status"] in STOP_FIRED:
            raise MirrorError(
                f"Order stop {own} sudah terpicu tetapi posisi testnet masih {_text(amount)}. Tunggu sampai order "
                "itu selesai atau tutup posisinya di Demo Trading, hapus file KILL di folder sesi, lalu lanjutkan "
                "lagi dengan --resume."
            )
        if self.tp is not None and self.tp["status"] == "NEW" and own_tp not in stop_ids:
            raise MirrorError(
                f"Order take profit {own_tp} berstatus NEW menurut bursa tetapi tidak ada di daftar order bersyarat "
                f"terbuka {self.symbol}. Periksa di Demo Trading, lalu lanjutkan lagi dengan --resume."
            )
        if self.tp is not None and self.tp["status"] not in ("NEW", STOP_UNKNOWN):
            raise MirrorError(
                f"Order take profit {own_tp} berstatus {self.tp['status']} (terpicu tetapi belum selesai, atau status "
                "yang tidak dikenal kode ini). Tunggu sebentar atau periksa di Demo Trading, hapus file KILL di folder "
                "sesi bila ada, lalu lanjutkan lagi dengan --resume."
            )
        if resume and amount != _ZERO and not _same_side(amount, paper_side):
            # Yatim ditentukan dari posisi bursa yang sebenarnya, bukan dari catatan: --adopt-position pasti
            # ditolak untuk posisi ini, jadi pesan selisih biasa akan menyesatkan.
            self._halt_orphan(paper_side, amount)
        if amount != self.held:
            if not adopt:
                raise MirrorError(
                    f"Posisi testnet {_text(amount)} tidak sama dengan catatan cermin {_text(self.held)}. Samakan "
                    "posisinya di akun Demo Trading, atau jalankan dengan --adopt-position untuk memakai posisi "
                    "bursa sebagai catatan."
                )
            if amount != _ZERO and not _same_side(amount, paper_side):
                raise MirrorError(
                    f"--adopt-position ditolak: akun testnet memegang {_text(amount)} tetapi akun paper tidak "
                    "memegang posisi searah, jadi tidak akan ada order keluar untuk posisi itu. Tutup posisinya di "
                    "Demo Trading, lalu lanjutkan tanpa --adopt-position."
                )
            self._record("adopt", before=_text(self.held), after=_text(amount))
            self._out(f"[testnet] catatan cermin disamakan dengan bursa: {_text(self.held)} -> {_text(amount)}")
            self.held = amount
        if resume and self.held != _ZERO and not _same_side(self.held, paper_side):
            self._halt_orphan(paper_side, self.held)
        if self.held == _ZERO:
            if self.tp is not None and self._clear_tp() == _STUCK:
                raise MirrorError(
                    f"Order take profit {self.tp['client_id']} masih terbuka padahal tidak ada posisi, dan gagal "
                    "dibatalkan. Batalkan di Demo Trading, lalu lanjutkan lagi dengan --resume."
                )
            if self.stop is not None and self._clear_stop() == _STUCK:
                raise MirrorError(
                    f"Order stop {self.stop['client_id']} masih terbuka padahal tidak ada posisi, dan gagal "
                    "dibatalkan. Batalkan di Demo Trading, lalu lanjutkan lagi dengan --resume."
                )
            return
        self._protect(paper_stop)
        self._protect_tp(paper_take_profit)
        if resume and self.held != _ZERO and paper_qty is not None and abs(self.held) != self._entry_qty(paper_qty):
            # Searah tetapi beda ukuran: sesi mati di candle yang menutup lalu membuka posisi searah. Posisi bursa
            # dibiarkan (ditutup saat akun paper keluar), tetapi selisihnya harus terlihat.
            self._record("size_note", held=_text(self.held), paper_qty=_text(self._entry_qty(paper_qty)))
            self._out(
                f"[testnet] PERHATIAN: akun testnet memegang {_text(self.held)} sedangkan akun paper memegang "
                f"{_text(self._entry_qty(paper_qty))} searah. Posisi testnet dibiarkan dan ditutup saat akun paper "
                "keluar; hasil trade ini di testnet tidak sebanding dengan akun paper."
            )

    def _guard_text(self, order: dict[str, str] | None, name: str) -> str:
        """Keadaan satu order bersyarat sesi ini dalam kalimat untuk pemilik."""
        if order is None:
            return f"tidak ada order {name} dari sesi ini di bursa"
        if order["status"] == "NEW":
            return f"order {name} {order['client_id']} ({order['side']} di {order['trigger']}) masih terpasang di bursa"
        return (
            f"order {name} {order['client_id']} ({order['side']} di {order['trigger']}) berstatus {order['status']} "
            "(belum dipastikan aktif)"
        )

    def _halt_orphan(self, paper_side: int, amount: Decimal) -> None:
        """Posisi bursa yang tidak dipegang akun paper saat sesi dilanjutkan: berhenti, TANPA order apa pun.

        Keputusan pemilik 30 Des 2026: cermin tidak menutupnya sendiri. Tidak ada order penutup yang dikirim dan
        order stop maupun take profit yang ada TIDAK dibatalkan (tetap melindungi posisi). Cermin berhenti (file
        `KILL`) lalu `MirrorError` memuat besar posisi, keadaan order stop, dan langkah untuk pemilik.

        `amount` = posisi di bursa (bisa berbeda dari catatan cermin). Order stop hanya dianggap melindungi bila
        NEW dan sisinya menutup posisi itu (SELL untuk LONG, BUY untuk SHORT); order itu tidak diubah.
        """
        held = _text(amount)
        needed = "SELL" if amount > 0 else "BUY"
        guarded = self.stop is not None and self.stop["status"] == "NEW" and self.stop["side"] == needed
        stop_text = self._guard_text(self.stop, "stop")
        tp_text = "" if self.tp is None else f"; {self._guard_text(self.tp, 'take profit')}"
        paper = {1: "LONG", -1: "SHORT"}.get(paper_side, "tidak memegang posisi")
        self._record(
            "orphan",
            held=held,
            book=_text(self.held),
            paper_side=paper_side,
            stop=None if self.stop is None else dict(self.stop),
            take_profit=None if self.tp is None else dict(self.tp),
        )
        self.halt(f"posisi testnet {held} {self.symbol} tidak dipegang akun paper; tidak ditutup otomatis")
        kept = " (dibiarkan, tidak dibatalkan)" if self.stop is not None or self.tp is not None else ""
        warning = "" if guarded else " PERHATIAN: posisi ini TIDAK punya order stop yang dipastikan aktif di bursa."
        if not guarded and self.stop is not None and self.stop["status"] == "NEW":
            side = self.stop["side"]
            warning += f" Order stop yang ada bersisi {side}, bukan {needed}, jadi tidak menutup posisi ini."
        raise MirrorError(
            f"Akun testnet memegang posisi {held} {self.symbol}, sedangkan akun paper {paper} (sesi mati sebelum "
            f"order keluar terkirim). Posisi itu TIDAK ditutup otomatis dan tidak ada order yang dikirim. Keadaan "
            f"di bursa: {stop_text}{tp_text}{kept}.{warning} Langkah: (1) tutup posisi itu sendiri di "
            f"Binance Demo Trading; (2) hapus file {self.kill_path}; (3) jalankan ulang dengan --resume "
            "--adopt-position (catatan cermin disamakan dengan posisi bursa yang sudah nol; order stop dan take "
            "profit sisa sesi ini dibatalkan saat mulai)."
        )

    def _find(self, client_id: str) -> OrderResult | None:
        """Tanya bursa beberapa kali. Gangguan jaringan diteruskan ke pemanggil (bukan dianggap "tidak ada")."""
        for attempt in range(self.poll_tries):
            found = self.exchange.find_order(symbol=self.symbol, client_id=client_id)
            if found is not None:
                return found
            if attempt + 1 < self.poll_tries:
                self._sleep(self.poll_wait)
        return None

    def _rebuild(self, rows: Iterable[Mapping[str, Any]]) -> list[str]:
        """Bangun ulang buku dari catatan, lalu selesaikan niat yang belum punya hasil akhir.

        Mengembalikan nomor order yang setelah ditanyakan masih belum berstatus akhir.
        """
        pending: dict[str, Mapping[str, Any]] = {}
        superseded: set[str] = set()  # niat yang isiannya sudah tercakup catatan posisi yang dicek ke bursa
        for row in rows:
            kind, client_id = row.get("kind"), row.get("client_id")
            if isinstance(client_id, str):
                if kind == "intent":
                    pending[client_id] = row
                    self._seen.add(client_id)
                    self._filled.setdefault(client_id, _ZERO)
                elif kind == "result":
                    self._filled[client_id] = _dec(row.get("executed_qty", "0"))
                    if row.get("final", True):
                        pending.pop(client_id, None)
                elif kind in ("rejected", "resolved"):
                    pending.pop(client_id, None)
                elif kind == "stop_intent":
                    self._seen.add(client_id)
                    self.stop = {
                        "client_id": client_id,
                        "side": str(row["side"]),
                        "trigger": _text(_dec(row["trigger"])),
                        "status": STOP_UNKNOWN,
                    }
                elif kind == "tp_intent":
                    self._seen.add(client_id)
                    self.tp = {
                        "client_id": client_id,
                        "side": str(row["side"]),
                        "trigger": _text(_dec(row["trigger"])),
                        "status": STOP_UNKNOWN,
                    }
                elif self.tp is not None and self.tp["client_id"] == client_id:
                    if kind in ("tp", "tp_triggered"):
                        self.tp["status"] = str(row.get("status") or "NEW")
                        if kind == "tp":
                            self._tp_live_id = client_id
                    elif kind in _TP_ENDED:
                        self.tp = None
                elif self.stop is not None and self.stop["client_id"] == client_id:
                    if kind in ("stop", "stop_triggered"):
                        self.stop["status"] = str(row.get("status") or "NEW")
                        if kind == "stop":
                            self._live_id = client_id  # sudah pernah dicatat terpasang: jangan dihitung lagi
                    elif kind in _STOP_ENDED:
                        self.stop = None
            if kind == "result" and row.get("held") is not None:
                self.held = _dec(row["held"])
            elif kind in ("stop_filled", "tp_filled") and row.get("held") is not None:
                self.held = _dec(row["held"])
                superseded.update(pending)
            elif kind == "adopt" and row.get("after") is not None:
                self.held = _dec(row["after"])
                superseded.update(pending)
        unfinished: list[str] = []
        for client_id, intent in pending.items():
            found = self._find(client_id)
            if found is None:
                self._record("resolved", client_id=client_id, found=False)
                self._out(f"[testnet] order {client_id} dari sesi sebelumnya tidak ditemukan di bursa.")
                continue
            found = self._settle(found, client_id)
            if client_id in superseded:
                # Posisi sudah disamakan dengan bursa SETELAH order ini dikirim (order stop selesai atau
                # --adopt-position), jadi isiannya tidak boleh ditambahkan lagi ke buku.
                self._filled[client_id] = max(_dec(found.executed_qty), self._filled.get(client_id, _ZERO))
                if found.status not in _FINAL:  # tetap tertunda: ditanyakan lagi di resume berikutnya
                    unfinished.append(client_id)
                    continue
                self._record(
                    "resolved",
                    client_id=client_id,
                    found=True,
                    superseded=True,
                    status=found.status,
                    executed_qty=_text(self._filled[client_id]),
                )
                continue
            self._apply(found, intent, late=True)
            self._out(
                f"[testnet] order {client_id} dari sesi sebelumnya: {found.status}, terisi "
                f"{_text(self._filled[client_id])}. Catatan cermin sekarang {_text(self.held)}."
            )
            if found.status not in _FINAL:
                unfinished.append(client_id)
        return unfinished

    # ------------------------------------------------------------------ order stop
    def _trigger(self, price: Any, *, long: bool) -> Decimal | None:
        """Harga pemicu di kelipatan harga bursa, dibulatkan ke arah yang lebih ketat. None bila tidak sah.

        Posisi LONG: stop di bawah harga, dibulatkan KE ATAS. Posisi SHORT: stop di atas harga, dibulatkan KE
        BAWAH. Dengan begitu stop di bursa tidak pernah lebih longgar daripada stop akun paper.
        """
        try:
            value = _dec(price)
        except (InvalidOperation, TypeError, ValueError):
            return None
        if self.tick is None or not value.is_finite() or value <= 0:
            return None
        ratio = value / self.tick
        nearest = ratio.quantize(Decimal(1), rounding=ROUND_HALF_EVEN)
        if abs(ratio - nearest) <= abs(ratio) * _TICK_SNAP:  # hanya galat pembulatan float, bukan selisih harga
            units = nearest
        else:
            units = ratio.to_integral_value(rounding=ROUND_CEILING if long else ROUND_FLOOR)
        trigger = units * self.tick
        return trigger if trigger > 0 else None

    def _drop_stop(self) -> str:
        """Lepas order stop dari catatan (sudah dipastikan berakhir). Mengembalikan nomornya."""
        assert self.stop is not None
        client_id = self.stop["client_id"]
        self._retired.add(client_id)
        self.stop = None
        return client_id

    def _ask_stop(self, client_id: str) -> tuple[StopResult | None, bool]:
        """Tanya bursa sekali. Mengembalikan (keadaan, terjangkau); keadaan None = bursa tidak mengenalnya."""
        try:
            return self.exchange.find_stop(client_id=client_id), True
        except DataSourceError:
            return None, False

    def _stop_live(self, found: StopResult) -> None:
        """Order stop dipastikan terpasang dan menunggu. Jawaban yang bertentangan dengan niat = tidak pasti."""
        assert self.stop is not None
        clash = ""
        if found.client_id != self.stop["client_id"]:
            clash = "nomor order"
        elif found.side in ("BUY", "SELL") and found.side != self.stop["side"]:
            clash = "sisi"
        elif found.trigger_price > 0 and found.trigger_price != _dec(self.stop["trigger"]):
            clash = "harga pemicu"
        if clash:
            self.stop["status"] = STOP_MISMATCH
            self._fail(
                f"order stop {self.stop['client_id']} menurut bursa berbeda dari yang diminta ({clash}); "
                "perlindungan posisi tidak pasti"
            )
            return
        first = self._live_id != found.client_id  # satu order stop dihitung terpasang paling banyak sekali
        self._live_id = found.client_id
        self.stop["status"] = "NEW"
        self.stop_checked_ms, self.stop_check_error = self._now(), ""
        if first:
            self.counts["stops_placed"] += 1
            self.last = self._record(
                "stop",
                client_id=found.client_id,
                algo_id=found.algo_id,
                status=found.status,
                side=self.stop["side"],
                trigger=self.stop["trigger"],
                event="stop",
            )
            self._out(
                f"[testnet] order stop terpasang di bursa: {self.stop['side']} seluruh posisi bila harga menyentuh "
                f"{self.stop['trigger']}."
            )

    def _place_stop(self, *, event_time: int, price: Any) -> None:
        """Pasang order stop pelindung untuk posisi yang sedang dipegang. Tidak diblokir KILL maupun halt.

        Sesudahnya salah satu harus benar: order stop dipastikan terpasang, posisi sudah tertutup, atau cermin
        berhenti. Posisi tanpa stop tidak pernah dibiarkan diam-diam.
        """
        if not self.use_stop or self.held == _ZERO or self.stop is not None:
            return
        self._try_stop(event_time=event_time, price=price)
        if self.held != _ZERO and (self.stop is None or self.stop["status"] != "NEW"):
            self._fail(f"posisi {_text(self.held)} TANPA order stop yang dipastikan aktif di bursa")

    def _try_stop(self, *, event_time: int, price: Any) -> None:
        long = self.held > 0
        trigger = self._trigger(price, long=long)
        if trigger is None:
            self._record(
                "stop_skipped", event_time=event_time, reason="harga stop akun paper tidak sah", price=repr(price)
            )
            self._fail(f"posisi {_text(self.held)} TANPA order stop di bursa: harga stop akun paper tidak sah")
            return
        client_id = self._client_id(event_time, "s")
        if client_id in self._seen:
            self._record("stop_skipped", event_time=event_time, reason="sudah pernah dikirim")
            return
        side = "SELL" if long else "BUY"
        self._record(
            "stop_intent",
            sync=True,  # niat harus sudah di disk sebelum order berangkat
            client_id=client_id,
            side=side,
            trigger=_text(trigger),
            paper_stop=price,
            event_time=event_time,
        )
        self._seen.add(client_id)
        self.stop = {"client_id": client_id, "side": side, "trigger": _text(trigger), "status": STOP_UNKNOWN}
        found: StopResult | None
        try:
            found = self.exchange.place_stop(
                symbol=self.symbol, side=side, trigger_price=_text(trigger), client_id=client_id
            )
        except OrderRejected as exc:
            self.stop = None
            crossed = exc.code in _CODES_CROSSED
            self.last = self._record(
                "stop_crossed" if crossed else "stop_rejected",
                client_id=client_id,
                code=exc.code,
                status=exc.status,
                message=str(exc)[:300],
                event="stop",
            )
            if not crossed:
                self._fail(f"order stop ditolak bursa (kode {exc.code}); posisi {_text(self.held)} TANPA stop di bursa")
                return
            self._out(
                f"[testnet] harga stop {_text(trigger)} sudah terlewati di bursa (kode {exc.code}); posisi ditutup "
                "sekarang."
            )
            source = {"time_ms": event_time}
            self._send(event="stop_close", tag="c", side=side, qty=abs(self.held), reduce_only=True, source=source)
            if self.held != _ZERO:
                self._fail(f"posisi {_text(self.held)} gagal ditutup setelah harga stop terlewati; TANPA stop di bursa")
            else:
                self._stopped_out = True
                self._tidy_tp()  # posisi sudah nol: take profit lama tidak boleh menempel ke posisi berikutnya
            return
        except (OrderUnknown, DataSourceError) as exc:
            found = None
            for attempt in range(self.poll_tries):
                found, _ = self._ask_stop(client_id)
                if found is not None:
                    break
                if attempt + 1 < self.poll_tries:
                    self._sleep(self.poll_wait)
            if found is None:
                self.last = self._record("stop_unknown", client_id=client_id, detail=type(exc).__name__, event="stop")
                self._fail(
                    f"nasib order stop {client_id} tidak diketahui ({type(exc).__name__}); posisi {_text(self.held)} "
                    "mungkin TANPA stop di bursa"
                )
                return
        self._stop_seen(found)

    def _stop_seen(self, found: StopResult) -> str:
        """Tindak lanjuti keadaan order stop menurut bursa.

        Mengembalikan `_NONE` (terpasang dan menunggu), `_FIRED` (terpicu), `_CANCELED` (dipastikan tidak
        aktif), atau `_STUCK` (status yang tidak dikenal; order stop tetap dianggap ada).
        """
        assert self.stop is not None
        if found.status in STOP_WAITING:
            self._stop_live(found)
            return _NONE
        if found.status in STOP_FIRED:
            self._stop_fired(found)
            return _FIRED
        if found.status in STOP_GONE:
            client_id = self._drop_stop()
            self.last = self._record("stop_cancel", client_id=client_id, status=found.status, found=True, event="stop")
            return _CANCELED
        self.stop["status"] = found.status
        return _STUCK

    def _stop_fired(self, found: StopResult) -> None:
        """Order stop sudah terpicu: tunggu sampai order hasil pemicuan selesai, lalu perbarui buku.

        Buku hanya diubah bila bursa menyatakan order stop SELESAI (`FINISHED`: order hasil pemicuan terisi atau
        batal). Selama masih `TRIGGERING` atau `TRIGGERED`, posisi nol belum membuktikan apa pun, jadi order
        stop tetap dipegang dan cermin berhenti sampai pengecekan berikutnya menuntaskannya.
        """
        assert self.stop is not None
        stop = self.stop
        client_id = stop["client_id"]
        if stop["status"] not in STOP_FIRED:
            self._record("stop_triggered", client_id=client_id, status=found.status, event="stop")
        stop["status"] = found.status
        amount: Decimal | None = None
        for attempt in range(self.poll_tries):
            if found.status != _STOP_DONE:
                latest, _ = self._ask_stop(client_id)
                if latest is not None and latest.status in STOP_GONE:
                    # Terpicu lalu ditolak atau kedaluwarsa: order stop berakhir tanpa menutup posisi.
                    self._drop_stop()
                    self.last = self._record(
                        "stop_cancel", client_id=client_id, status=latest.status, found=True, event="stop"
                    )
                    self._fail(
                        f"order stop {client_id} terpicu lalu berakhir dengan status {latest.status}; posisi "
                        f"{_text(self.held)} TANPA stop di bursa"
                    )
                    return
                if latest is not None and latest.status in STOP_FIRED:
                    found = latest
                    stop["status"] = found.status
            try:
                amount = _dec(self.exchange.position_amount(self.symbol))
                self.check_error = ""
            except DataSourceError as exc:
                self.check_error = type(exc).__name__
                amount = None
            if amount == _ZERO and found.status == _STOP_DONE:
                break
            if attempt + 1 < self.poll_tries:
                self._sleep(self.poll_wait)
        if amount is None:
            self._fail(f"order stop {client_id} terpicu tetapi posisi bursa tidak bisa dicek")
            return
        self.exchange_amount, self.checked_ms = amount, self._now()
        if found.status != _STOP_DONE:
            # Keputusan pemilik 30 Des 2026: "langsung tutup kalau sudah terpicu". `_fail` berhenti; dengan
            # `on_reject="close"` posisi yang tersisa ditutup `_flatten` tanpa menunggu order stop selesai.
            self._fail(
                f"order stop {client_id} terpicu (status {found.status}) tetapi belum selesai; posisi bursa "
                f"{_text(amount)}"
            )
            return
        trigger = float(stop["trigger"])
        slip = None
        if found.actual_price > 0 and trigger > 0:
            signed = (trigger - found.actual_price) if stop["side"] == "SELL" else (found.actual_price - trigger)
            slip = signed / trigger * 10_000.0
        before = self.held
        shrunk = amount == _ZERO or ((amount > 0) == (before > 0) and abs(amount) <= abs(before))
        if shrunk:  # sisa posisi searah yang sudah dicek ke bursa boleh masuk buku
            self.held = amount
        self._drop_stop()
        self.stop_checked_ms, self.stop_check_error = self._now(), ""
        if self.held == _ZERO:
            self._stopped_out = True
            self.counts["stops_fired"] += 1
        self.last = self._record(
            "stop_filled",
            client_id=client_id,
            status=found.status,
            side=stop["side"],
            trigger=stop["trigger"],
            actual_order_id=found.actual_order_id,
            avg_price=found.actual_price,
            slip_bps=slip,
            before=_text(before),
            exchange=_text(amount),
            held=_text(self.held),
            event="stop",
        )
        if amount != _ZERO:
            self._fail(
                f"order stop {client_id} selesai tetapi posisi bursa masih {_text(amount)}; posisi itu TANPA stop "
                "di bursa"
            )
            return
        price = f"{found.actual_price:.2f}" if found.actual_price > 0 else "harga belum dilaporkan bursa"
        self._out(
            f"[testnet] order stop TERPICU di bursa: posisi {_text(before)} ditutup di {price} (pemicu "
            f"{stop['trigger']}). Order keluar akun paper untuk posisi ini tidak akan dikirim."
        )
        self._tidy_tp()  # posisi sudah nol: take profit tidak lagi diperlukan

    def _stop_absent(self, client_id: str) -> bool:
        """True hanya bila daftar order bersyarat terbuka berhasil dibaca dan tidak memuat nomor itu."""
        try:
            return client_id not in self.exchange.open_stop_ids(self.symbol)
        except DataSourceError:
            return False

    def _clear_stop(self) -> str:
        """Batalkan order stop yang terpasang, lalu pastikan hasilnya ke bursa.

        Mengembalikan `_NONE` (tidak ada stop), `_CANCELED` (dipastikan tidak aktif), `_FIRED` (stop ternyata
        terpicu; lihat `_stop_fired`), atau `_STUCK` (stop masih terpasang, statusnya tidak dikenal, atau
        bursa tidak bisa ditanya). Jawaban pembatalan sendiri tidak dipercaya; yang dipakai adalah status dari
        bursa, dan bila bursa tidak mengenal nomornya, daftar order bersyarat terbuka.
        """
        if self.stop is None:
            return _NONE
        client_id = self.stop["client_id"]
        acked = False
        for attempt in range(self.poll_tries):
            if not acked:  # pembatalan yang gagal boleh diulang: membatalkan dua kali tidak berbahaya
                try:
                    self.exchange.cancel_stop(client_id=client_id)
                    acked = True
                except DataSourceError:  # termasuk ditolak: hasil sebenarnya dipastikan lewat pertanyaan di bawah
                    pass
            found, reachable = self._ask_stop(client_id)
            if found is not None and found.status not in STOP_WAITING:
                return self._stop_seen(found)
            if found is None and reachable and self._stop_absent(client_id):
                self._drop_stop()
                self.last = self._record("stop_cancel", client_id=client_id, acked=acked, found=False, event="stop")
                return _CANCELED
            if attempt + 1 < self.poll_tries:
                self._sleep(self.poll_wait)
        return _STUCK

    def _resume_stop(self) -> None:
        """Sesi dilanjutkan: tanyakan order stop dari sesi sebelumnya ke bursa. Gangguan jaringan diteruskan."""
        if self.stop is None:
            return
        client_id = self.stop["client_id"]
        found = None
        for attempt in range(self.poll_tries):
            found = self.exchange.find_stop(client_id=client_id)
            if found is not None:
                break
            if attempt + 1 < self.poll_tries:
                self._sleep(self.poll_wait)
        if found is None:
            if not self._stop_absent(client_id):
                raise MirrorError(
                    f"Order stop {client_id} tidak dikenal bursa saat ditanya tetapi masih ada di daftar order "
                    "bersyarat terbuka (atau daftar itu tidak bisa dibaca). Periksa di Demo Trading, lalu lanjutkan "
                    "lagi dengan --resume."
                )
            self._drop_stop()
            self._record("stop_cancel", client_id=client_id, found=False, event="stop")
            self._out(f"[testnet] order stop {client_id} dari sesi sebelumnya tidak ada di bursa.")
            return
        if found.status in STOP_WAITING and found.client_id == client_id:
            # Yang dipercaya adalah keadaan di bursa, bukan catatan: sisi dan harga pemicu diambil dari jawaban.
            # `_protect` lalu mengganti order stop yang sisi atau harganya tidak sesuai posisi.
            if found.side in ("BUY", "SELL"):
                self.stop["side"] = found.side
            if found.trigger_price > 0:
                self.stop["trigger"] = _text(found.trigger_price)
        outcome = self._stop_seen(found)
        if outcome == _NONE and self.stop is not None and self.stop["status"] == "NEW":
            self._out(
                f"[testnet] order stop {client_id} dari sesi sebelumnya masih terpasang: {self.stop['side']} di "
                f"{self.stop['trigger']}."
            )
        elif outcome == _CANCELED:
            self._out(f"[testnet] order stop {client_id} dari sesi sebelumnya sudah tidak aktif ({found.status}).")

    def _protect(self, paper_stop: float | None) -> None:
        """Saat mulai dengan posisi searah: order stop harus berada di sisi dan harga stop akun paper.

        Order stop lama yang sisinya berlawanan dengan posisi, atau yang harganya berbeda, dibatalkan (dan
        dipastikan batal) lalu dipasang ulang.
        """
        if self.held == _ZERO:
            return
        long = self.held > 0
        wanted = self._trigger(paper_stop, long=long) if self.use_stop else None
        if self.stop is not None:
            wrong_side = self.stop["side"] != ("SELL" if long else "BUY")
            wrong_price = wanted is not None and _dec(self.stop["trigger"]) != wanted
            if not wrong_side and not wrong_price:
                return
            self._out(
                f"[testnet] order stop lama ({self.stop['side']} di {self.stop['trigger']}) tidak sesuai dengan posisi "
                f"{_text(self.held)} dan stop akun paper; diganti."
            )
            self._clear_stop()
            if self.stop is not None:
                raise MirrorError(
                    f"Order stop {self.stop['client_id']} tidak bisa dibatalkan atau dicek. Periksa di Demo "
                    "Trading, hapus file KILL di folder sesi bila ada, lalu lanjutkan lagi dengan --resume."
                )
        self._place_stop(event_time=self._now(), price=paper_stop)

    # ------------------------------------------------------------------ order take profit
    def _tp_warn(self, message: str) -> None:
        """Masalah take profit yang TIDAK menghentikan cermin: posisi tetap dilindungi order stop."""
        self._out(
            f"[testnet] PERINGATAN take profit: {message}. Posisi tetap dilindungi order stop di bursa, dan akun "
            "paper tetap menutup posisi saat take profit-nya tercapai (setelah candle tutup)."
        )

    def _tp_trigger(self, price: Any, *, long: bool) -> Decimal | None:
        """Harga pemicu take profit di kelipatan harga bursa. None bila tidak sah.

        Dibulatkan MENJAUHI harga masuk (LONG ke atas, SHORT ke bawah) supaya bursa tidak mengambil untung lebih
        awal daripada akun paper. Harus berada di sisi untung dari order stop: LONG di atas stop, SHORT di bawah.
        """
        trigger = self._trigger(price, long=long)  # LONG dibulatkan ke atas, SHORT ke bawah: arah yang sama
        if trigger is None or self.stop is None:
            return trigger
        stop = _dec(self.stop["trigger"])
        if (long and trigger <= stop) or (not long and trigger >= stop):
            return None
        return trigger

    def _drop_tp(self) -> str:
        """Lepas order take profit dari catatan (sudah dipastikan berakhir). Mengembalikan nomornya."""
        assert self.tp is not None
        client_id = self.tp["client_id"]
        self._retired.add(client_id)
        self.tp = None
        return client_id

    def _place_tp(self, *, event_time: int, price: Any) -> None:
        """Pasang order take profit untuk posisi yang dipegang, hanya bila order stop sudah dipastikan aktif.

        Kegagalan yang pasti (ditolak, harga tidak sah) hanya peringatan. Harga yang sudah terlewati: dengan
        `on_reject="close"` posisi ditutup sekarang lewat `_tp_crossed_close`; dengan `"halt"` hanya peringatan
        (perilaku lama). Nasib yang tidak diketahui menghentikan cermin. Order stop tidak disentuh selama posisi
        masih ada.
        """
        if not self.use_take_profit or self.held == _ZERO or self.tp is not None:
            return
        if self.stop is None or self.stop["status"] != "NEW":
            return  # stop selalu lebih dulu; tanpa stop aktif cermin sudah berhenti
        long = self.held > 0
        trigger = self._tp_trigger(price, long=long)
        if trigger is None:
            empty = price is None or (isinstance(price, float) and price != price)  # NaN = tanpa take profit
            reason = "akun paper tidak memakai take profit" if empty else "harga take profit akun paper tidak sah"
            self._record("tp_skipped", event_time=event_time, reason=reason, price=repr(price))
            if not empty:
                self.counts["tps_failed"] += 1
                self._tp_warn(f"tidak dipasang ({reason}: {price!r})")
            return
        client_id = self._client_id(event_time, "t")
        if client_id in self._seen:
            self._record("tp_skipped", event_time=event_time, reason="sudah pernah dikirim")
            return
        side = "SELL" if long else "BUY"
        self._record(
            "tp_intent",
            sync=True,  # niat harus sudah di disk sebelum order berangkat
            client_id=client_id,
            side=side,
            trigger=_text(trigger),
            paper_take_profit=float(_dec(price)),
            event_time=event_time,
        )
        self._seen.add(client_id)
        self.tp = {"client_id": client_id, "side": side, "trigger": _text(trigger), "status": STOP_UNKNOWN}
        found: StopResult | None
        try:
            found = self.exchange.place_take_profit(
                symbol=self.symbol, side=side, trigger_price=_text(trigger), client_id=client_id
            )
        except OrderRejected as exc:
            self.tp = None
            crossed = exc.code in _CODES_CROSSED
            self.counts["tps_failed"] += 1
            self.last = self._record(
                "tp_crossed" if crossed else "tp_rejected",
                client_id=client_id,
                code=exc.code,
                status=exc.status,
                message=str(exc)[:300],
                event="take_profit",
            )
            if crossed and self.on_reject == ON_REJECT_CLOSE:
                self._tp_crossed_close(event_time=event_time, side=side, trigger=trigger, code=exc.code)
            elif crossed:
                self._tp_warn(f"harga {_text(trigger)} sudah terlewati di bursa (kode {exc.code}); tidak dipasang")
            else:
                self._tp_warn(f"ditolak bursa (kode {exc.code}); tidak dipasang")
            return
        except (OrderUnknown, DataSourceError) as exc:
            found = None
            for attempt in range(self.poll_tries):
                found, _ = self._ask_stop(client_id)
                if found is not None:
                    break
                if attempt + 1 < self.poll_tries:
                    self._sleep(self.poll_wait)
            if found is None:
                self.last = self._record(
                    "tp_unknown", client_id=client_id, detail=type(exc).__name__, event="take_profit"
                )
                self.halt(
                    f"nasib order take profit {client_id} tidak diketahui ({type(exc).__name__}); order stop tetap "
                    "terpasang"
                )
                return
        outcome = self._tp_seen(found)
        if outcome == _CANCELED:
            self.counts["tps_failed"] += 1
            self._tp_warn(f"order {client_id} langsung berstatus {found.status} di bursa")
        elif outcome == _STUCK:
            self.halt(f"order take profit {client_id} berstatus {found.status} yang tidak dikenal")

    def _tp_crossed_close(self, *, event_time: int, side: str, trigger: Decimal, code: int | None) -> None:
        """Harga take profit sudah terlewati saat order dipasang (`on_reject="close"`): posisi ditutup sekarang.

        Keputusan pemilik 30 Des 2026: penutupan harus lewat order, juga bila harganya sudah terlewati. Satu order
        MARKET `reduceOnly` sebesar posisi yang dipegang. Order stop TIDAK dibatalkan sebelum posisi nol, supaya
        posisi tidak pernah tanpa pelindung. Bila order penutup gagal, `_send` memanggil `_fail` dan penutupan
        diteruskan `_flatten` di pengecekan berikutnya.
        """
        self._out(
            f"[testnet] harga take profit {_text(trigger)} sudah terlewati di bursa (kode {code}); posisi ditutup "
            "sekarang."
        )
        self._send(
            event="tp_close", tag="p", side=side, qty=abs(self.held), reduce_only=True, source={"time_ms": event_time}
        )
        if self.held != _ZERO:
            if not self.halted:  # terisi sebagian tanpa kegagalan yang dilaporkan `_send`
                self._fail(
                    f"posisi {_text(self.held)} belum tertutup setelah harga take profit terlewati; order stop tetap "
                    "terpasang"
                )
            return
        self._stopped_out, self._closed_by = True, "take profit terlewati"
        if self.stop is not None and self._clear_stop() == _STUCK and self.stop is not None:
            self._fail(
                f"order stop {self.stop['client_id']} tidak bisa dibatalkan atau dicek setelah posisi ditutup; "
                "mungkin masih terpasang di bursa"
            )

    def _tp_live(self, found: StopResult) -> None:
        """Order take profit dipastikan terpasang dan menunggu. Jawaban yang bertentangan = tidak pasti."""
        assert self.tp is not None
        clash = ""
        if found.client_id != self.tp["client_id"]:
            clash = "nomor order"
        elif found.side in ("BUY", "SELL") and found.side != self.tp["side"]:
            clash = "sisi"
        elif found.trigger_price > 0 and found.trigger_price != _dec(self.tp["trigger"]):
            clash = "harga pemicu"
        if clash:
            self.tp["status"] = STOP_MISMATCH
            self.halt(f"order take profit {self.tp['client_id']} menurut bursa berbeda dari yang diminta ({clash})")
            return
        first = self._tp_live_id != found.client_id
        self._tp_live_id = found.client_id
        self.tp["status"] = "NEW"
        self.tp_check_error = ""
        if first:
            self.counts["tps_placed"] += 1
            self.last = self._record(
                "tp",
                client_id=found.client_id,
                algo_id=found.algo_id,
                status=found.status,
                side=self.tp["side"],
                trigger=self.tp["trigger"],
                event="take_profit",
            )
            self._out(
                f"[testnet] order take profit terpasang di bursa: {self.tp['side']} seluruh posisi bila harga "
                f"mencapai {self.tp['trigger']}."
            )

    def _tp_seen(self, found: StopResult) -> str:
        """Tindak lanjuti keadaan order take profit menurut bursa. Hasilnya sama seperti `_stop_seen`."""
        assert self.tp is not None
        if found.status in STOP_WAITING:
            self._tp_live(found)
            return _NONE
        if found.status in STOP_FIRED:
            self._tp_fired(found)
            return _FIRED
        if found.status in STOP_GONE:
            client_id = self._drop_tp()
            self.last = self._record(
                "tp_cancel", client_id=client_id, status=found.status, found=True, event="take_profit"
            )
            return _CANCELED
        self.tp["status"] = found.status
        return _STUCK

    def _tp_fired(self, found: StopResult) -> None:
        """Order take profit terpicu: tunggu sampai selesai, perbarui buku, lalu batalkan order stop.

        Order stop baru dibatalkan setelah bursa menyatakan take profit SELESAI dan posisi nol. Selama take profit
        masih berjalan, atau bila ia berakhir tanpa menutup posisi, order stop tetap terpasang.
        """
        assert self.tp is not None
        tp = self.tp
        client_id = tp["client_id"]
        if tp["status"] not in STOP_FIRED:
            self._record("tp_triggered", client_id=client_id, status=found.status, event="take_profit")
        tp["status"] = found.status
        amount: Decimal | None = None
        for attempt in range(self.poll_tries):
            if found.status != _STOP_DONE:
                latest, _ = self._ask_stop(client_id)
                if latest is not None and latest.status in STOP_GONE:
                    self._drop_tp()
                    self.last = self._record(
                        "tp_cancel", client_id=client_id, status=latest.status, found=True, event="take_profit"
                    )
                    self._tp_warn(f"order {client_id} terpicu lalu berakhir dengan status {latest.status}")
                    return
                if latest is not None and latest.status in STOP_FIRED:
                    found = latest
                    tp["status"] = found.status
            try:
                amount = _dec(self.exchange.position_amount(self.symbol))
                self.check_error = ""
            except DataSourceError as exc:
                self.check_error = type(exc).__name__
                amount = None
            if amount == _ZERO and found.status == _STOP_DONE:
                break
            if attempt + 1 < self.poll_tries:
                self._sleep(self.poll_wait)
        if amount is None:
            self._fail(f"order take profit {client_id} terpicu tetapi posisi bursa tidak bisa dicek")
            return
        self.exchange_amount, self.checked_ms = amount, self._now()
        if found.status != _STOP_DONE:
            self._fail(  # sama seperti order stop yang terpicu: mode close langsung menutup sisa posisi
                f"order take profit {client_id} terpicu (status {found.status}) tetapi belum selesai; posisi bursa "
                f"{_text(amount)}; order stop tetap terpasang"
            )
            return
        before = self.held
        if amount == _ZERO or ((amount > 0) == (before > 0) and abs(amount) <= abs(before)):
            self.held = amount
        self._drop_tp()
        if self.held == _ZERO and before != _ZERO:
            self._stopped_out, self._closed_by = True, "take profit"
            self.counts["tps_fired"] += 1
        self.last = self._record(
            "tp_filled",
            client_id=client_id,
            status=found.status,
            side=tp["side"],
            trigger=tp["trigger"],
            actual_order_id=found.actual_order_id,
            avg_price=found.actual_price,
            before=_text(before),
            exchange=_text(amount),
            held=_text(self.held),
            event="take_profit",
        )
        if amount != _ZERO:
            self._fail(
                f"order take profit {client_id} selesai tetapi posisi bursa masih {_text(amount)}; order stop tetap "
                "terpasang"
            )
            return
        if before != _ZERO:
            price = f"{found.actual_price:.2f}" if found.actual_price > 0 else "harga belum dilaporkan bursa"
            self._out(
                f"[testnet] order take profit TERPICU di bursa: posisi {_text(before)} ditutup di {price} (pemicu "
                f"{tp['trigger']}). Order stop dibatalkan; order keluar akun paper untuk posisi ini tidak dikirim."
            )
        if self.stop is not None and self._clear_stop() == _STUCK and self.stop is not None:
            self._fail(
                f"order stop {self.stop['client_id']} tidak bisa dibatalkan atau dicek setelah take profit menutup "
                "posisi; mungkin masih terpasang di bursa"
            )

    def _clear_tp(self) -> str:
        """Batalkan order take profit, lalu pastikan hasilnya ke bursa. Hasilnya sama seperti `_clear_stop`."""
        if self.tp is None:
            return _NONE
        client_id = self.tp["client_id"]
        acked = False
        for attempt in range(self.poll_tries):
            if not acked:
                try:
                    self.exchange.cancel_stop(client_id=client_id)
                    acked = True
                except DataSourceError:
                    pass
            found, reachable = self._ask_stop(client_id)
            if found is not None and found.status not in STOP_WAITING:
                return self._tp_seen(found)
            if found is None and reachable and self._stop_absent(client_id):
                self._drop_tp()
                self.last = self._record(
                    "tp_cancel", client_id=client_id, acked=acked, found=False, event="take_profit"
                )
                return _CANCELED
            if attempt + 1 < self.poll_tries:
                self._sleep(self.poll_wait)
        return _STUCK

    def _tidy_tp(self) -> None:
        """Take profit tidak boleh hidup lebih lama dari posisinya: posisi nol = take profit dibatalkan."""
        if self.tp is None or self.held != _ZERO:
            return
        if self._clear_tp() == _STUCK and self.tp is not None:
            self._fail(
                f"order take profit {self.tp['client_id']} tidak bisa dibatalkan atau dicek padahal posisi sudah nol; "
                "mungkin masih terpasang di bursa"
            )

    def _check_tp(self) -> None:
        """Tanyakan order take profit ke bursa saat pencocokan berkala dan tindak lanjuti perubahannya."""
        assert self.tp is not None
        client_id = self.tp["client_id"]
        unsure = self.tp["status"] in (STOP_UNKNOWN, STOP_MISMATCH)
        found, reachable = self._ask_stop(client_id)
        self.tp_check_error = "" if reachable else "bursa tidak bisa ditanya"
        if not reachable:
            return
        if found is None:
            if unsure:
                return
            if not self._stop_absent(client_id):
                self.tp_check_error = "take profit tidak dikenal bursa tetapi masih ada di daftar order bersyarat"
                return
            self._drop_tp()
            self.last = self._record("tp_lost", client_id=client_id, status=None, event="take_profit")
            self._tp_warn(f"order {client_id} tidak lagi ada di bursa")
        elif found.status in STOP_FIRED:
            self._tp_fired(found)
        elif found.status in STOP_WAITING:
            self._tp_live(found)
        elif found.status in STOP_GONE:
            self._drop_tp()
            self.last = self._record("tp_lost", client_id=client_id, status=found.status, event="take_profit")
            self._tp_warn(f"order {client_id} tidak lagi aktif di bursa (status {found.status})")
        else:
            self.tp["status"] = found.status
            self.halt(f"order take profit {client_id} berstatus {found.status} yang tidak dikenal")

    def _resume_tp(self) -> None:
        """Sesi dilanjutkan: tanyakan order take profit dari sesi sebelumnya ke bursa. Gangguan jaringan diteruskan."""
        if self.tp is None:
            return
        client_id = self.tp["client_id"]
        found = None
        for attempt in range(self.poll_tries):
            found = self.exchange.find_stop(client_id=client_id)
            if found is not None:
                break
            if attempt + 1 < self.poll_tries:
                self._sleep(self.poll_wait)
        if found is None:
            if not self._stop_absent(client_id):
                raise MirrorError(
                    f"Order take profit {client_id} tidak dikenal bursa saat ditanya tetapi masih ada di daftar order "
                    "bersyarat terbuka (atau daftar itu tidak bisa dibaca). Periksa di Demo Trading, lalu lanjutkan "
                    "lagi dengan --resume."
                )
            self._drop_tp()
            self._record("tp_cancel", client_id=client_id, found=False, event="take_profit")
            self._out(f"[testnet] order take profit {client_id} dari sesi sebelumnya tidak ada di bursa.")
            return
        if found.status in STOP_WAITING and found.client_id == client_id:
            if found.side in ("BUY", "SELL"):
                self.tp["side"] = found.side
            if found.trigger_price > 0:
                self.tp["trigger"] = _text(found.trigger_price)
        outcome = self._tp_seen(found)
        if outcome == _NONE and self.tp is not None and self.tp["status"] == "NEW":
            self._out(
                f"[testnet] order take profit {client_id} dari sesi sebelumnya masih terpasang: {self.tp['side']} di "
                f"{self.tp['trigger']}."
            )
        elif outcome == _CANCELED:
            self._out(f"[testnet] take profit {client_id} dari sesi sebelumnya sudah tidak aktif ({found.status}).")

    def _protect_tp(self, paper_take_profit: float | None) -> None:
        """Saat mulai dengan posisi searah: take profit harus di sisi dan harga take profit akun paper.

        Take profit lama yang sisi atau harganya lain, atau yang tidak lagi diminta (akun paper tanpa take profit,
        atau `use_take_profit=False`), dibatalkan dan dipastikan batal. Order stop tidak disentuh.
        """
        if self.held == _ZERO:
            return
        long = self.held > 0
        wanted = self._tp_trigger(paper_take_profit, long=long) if self.use_take_profit else None
        if self.tp is not None:
            right_side = self.tp["side"] == ("SELL" if long else "BUY")
            if right_side and wanted is not None and _dec(self.tp["trigger"]) == wanted:
                return
            self._out(
                f"[testnet] order take profit lama ({self.tp['side']} di {self.tp['trigger']}) tidak sesuai dengan "
                f"posisi {_text(self.held)} dan take profit akun paper; dibatalkan."
            )
            self._clear_tp()
            if self.tp is not None:
                raise MirrorError(
                    f"Order take profit {self.tp['client_id']} tidak bisa dibatalkan atau dicek. Periksa di Demo "
                    "Trading, hapus file KILL di folder sesi bila ada, lalu lanjutkan lagi dengan --resume."
                )
        self._place_tp(event_time=self._now(), price=paper_take_profit)

    # ------------------------------------------------------------------ order
    def _client_id(self, event_time: int, tag: str) -> str:
        return f"nq-{self.sid}-{int(event_time)}-{tag}"

    def _apply(self, result: OrderResult, intent: Mapping[str, Any], *, late: bool = False) -> dict[str, Any]:
        """Catat hasil satu order dan perbarui buku. Hanya TAMBAHAN isian sejak catatan terakhir yang dihitung."""
        client_id = str(intent["client_id"])
        side = str(intent["side"])
        prior = self._filled.get(client_id, _ZERO)
        executed = max(_dec(result.executed_qty), prior)  # isian kumulatif tidak pernah turun
        delta = executed - prior
        self.held += delta if side == "BUY" else -delta
        self._filled[client_id] = executed
        wanted = _dec(intent["qty"])
        final = result.status in _FINAL
        paper = intent.get("paper_price")
        slip = None
        if executed > 0 and result.avg_price > 0 and isinstance(paper, (int, float)) and paper > 0:
            signed = (result.avg_price - paper) if side == "BUY" else (paper - result.avg_price)
            slip = signed / paper * 10_000.0
        delay = None if late else self._now() - int(intent["event_time"])
        row = self._record(
            "result",
            client_id=client_id,
            order_id=result.order_id,
            status=result.status,
            final=final,
            side=side,
            qty=_text(wanted),
            executed_qty=_text(executed),
            avg_price=result.avg_price,
            paper_price=paper,
            slip_bps=slip,
            delay_ms=delay,
            held=_text(self.held),
            event=intent.get("event"),
            late=late,
        )
        if prior == _ZERO:  # hasil pertama order ini; pembaruan isian berikutnya tidak dihitung dua kali
            if executed > 0:
                self.counts["filled"] += 1
                if slip is not None and not late:
                    self._slips.append(slip)
                if delay is not None:
                    self._delays.append(delay)
            if executed < wanted:
                self.counts["partial"] += 1
        self.last = row
        return row

    def _settle(self, result: OrderResult, client_id: str) -> OrderResult:
        """Tunggu status akhir dan harga rata-rata isi.

        Jawaban pengiriman order tidak memuat harga rata-rata (aturan Binance sejak 30 Jun 2026), jadi order
        selalu dibaca ulang minimal sekali. Bila bursa tidak bisa ditanya, hasil terakhir yang ada dipakai.
        Jawaban baca yang tertinggal tidak boleh memundurkan hasil: isian tidak turun dan status akhir tidak
        kembali menjadi belum selesai.
        """
        for attempt in range(self.poll_tries):
            priced = result.avg_price > 0 or _dec(result.executed_qty) <= 0
            if result.status in _FINAL and priced:
                break
            if attempt:
                self._sleep(self.poll_wait)
            try:
                found = self.exchange.find_order(symbol=self.symbol, client_id=client_id)
            except DataSourceError:
                found = None
            if found is None or _dec(found.executed_qty) < _dec(result.executed_qty):
                continue
            if result.status in _FINAL and found.status not in _FINAL:
                if found.avg_price > 0:
                    result = replace(result, avg_price=found.avg_price)
                continue
            result = found
        return result

    def _lookup(self, client_id: str) -> OrderResult | None:
        """Cari order yang nasibnya tidak diketahui. None bila bursa tidak mengenalnya atau tidak bisa ditanya."""
        for attempt in range(self.poll_tries):
            try:
                found = self.exchange.find_order(symbol=self.symbol, client_id=client_id)
            except DataSourceError:
                found = None
            if found is not None:
                return found
            if attempt + 1 < self.poll_tries:
                self._sleep(self.poll_wait)
        return None

    def _send(
        self, *, event: str, tag: str, side: str, qty: Decimal, reduce_only: bool, source: Mapping[str, Any]
    ) -> bool:
        """Kirim satu order MARKET. True bila ada yang terisi."""
        event_time = int(source["time_ms"])
        client_id = self._client_id(event_time, tag)
        if client_id in self._seen:  # kejadian yang sama diproses dua kali: jangan kirim dua kali
            self._record("skipped", event=event, event_time=event_time, reason="sudah pernah dikirim")
            self.counts["skipped"] += 1
            return False
        paper = source.get("ref_price" if event == "entry" else "exit_ref")
        intent = self._record(
            "intent",
            sync=True,  # niat harus sudah di disk sebelum order berangkat
            client_id=client_id,
            event=event,
            side=side,
            qty=_text(qty),
            reduce_only=reduce_only,
            event_time=event_time,
            paper_price=paper,
        )
        self._seen.add(client_id)
        self._filled[client_id] = _ZERO
        self.counts["sent"] += 1
        try:
            result = self.exchange.market_order(
                symbol=self.symbol, side=side, quantity=_text(qty), reduce_only=reduce_only, client_id=client_id
            )
        except OrderRejected as exc:
            self.counts["rejected"] += 1
            self.last = self._record(
                "rejected", client_id=client_id, code=exc.code, status=exc.status, message=str(exc)[:300], event=event
            )
            clash = reduce_only and exc.code == _CODE_REDUCE_ONLY_REJECT
            self._send_failed(event, f"order {event} ditolak bursa (kode {exc.code})", clash=clash)
            return False
        except (OrderUnknown, DataSourceError) as exc:
            found = self._lookup(client_id)
            if found is None:
                self.counts["unknown"] += 1
                self.last = self._record("unknown", client_id=client_id, detail=type(exc).__name__, event=event)
                self._send_failed(event, f"nasib order {event} {client_id} tidak diketahui ({type(exc).__name__})")
                return False
            result = found
        result = self._settle(result, client_id)
        row = self._apply(result, intent)
        executed = self._filled[client_id]
        self._out(
            f"[testnet] {event} {side} {_text(qty)}: {result.status}, terisi {_text(executed)} di "
            f"{result.avg_price:.2f}"
            + ("" if row["slip_bps"] is None else f" (selisih dari acuan paper {row['slip_bps']:+.1f} bps)")
        )
        if result.status not in _FINAL:
            self._send_failed(
                event,
                f"order {event} {client_id} belum selesai di bursa (status {result.status}, terisi "
                f"{_text(executed)} dari {_text(qty)}); ditanyakan lagi saat sesi dilanjutkan",
            )
        elif executed <= 0:
            self._send_failed(event, f"order {event} {client_id} tidak terisi (status {result.status})")
        return executed > 0

    def _skip(self, event: str, source: Mapping[str, Any], reason: str) -> None:
        self.counts["skipped"] += 1
        self._record("skipped", event=event, event_time=int(source["time_ms"]), reason=reason)
        self._out(f"[testnet] {event} tidak dikirim: {reason}")

    def _on_entry(self, source: Mapping[str, Any]) -> None:
        if self.halted:
            return self._skip("entry", source, f"cermin berhenti ({self.reason})")
        if self._closing.is_set():
            return self._skip("entry", source, f"sesi sedang berhenti ({self._closing_reason})")
        if self.kill_path.exists():
            return self._skip("entry", source, "file KILL ada di folder sesi")
        if self._now() - int(source["time_ms"]) > self.stale_ms:
            return self._skip("entry", source, "kejadian sudah basi (candle yang dikejar setelah sesi mati)")
        if self.held != _ZERO:
            self.halt(f"engine membuka posisi padahal buku cermin masih memegang {_text(self.held)}")
            return self._skip("entry", source, "buku cermin belum kosong")
        if self.stop is not None or self.tp is not None:
            # Order pengaman dari posisi sebelumnya masih tercatat: bereskan dulu. Bila belum dipastikan batal,
            # posisi baru tidak dibuka, karena stop atau take profit lama bisa menempel ke posisi baru.
            self._tidy_tp()
            if self.stop is not None and self._clear_stop() == _STUCK and self.stop is not None:
                self._fail(f"order stop lama {self.stop['client_id']} tidak bisa dibatalkan atau dicek")
            if self.stop is not None or self.tp is not None:
                leftover = ", ".join(order["client_id"] for order in (self.stop, self.tp) if order is not None)
                self._fail(f"order pengaman lama ({leftover}) belum dipastikan batal; posisi baru tidak dibuka")
                return self._skip("entry", source, "order pengaman posisi sebelumnya belum dipastikan batal")
        qty = self._entry_qty(source["qty"])
        if qty <= 0:
            return self._skip("entry", source, "qty nol setelah dibulatkan ke kelipatan bursa")
        side = "BUY" if source["side"] == "LONG" else "SELL"
        if self._send(event="entry", tag="e", side=side, qty=qty, reduce_only=False, source=source):
            self._stopped_out, self._closed_by = False, "order stop"
            self.reconcile()
            self._place_stop(event_time=int(source["time_ms"]), price=source.get("stop"))
            self._place_tp(event_time=int(source["time_ms"]), price=source.get("take_profit"))

    def _on_exit(self, source: Mapping[str, Any]) -> None:
        if self._flat_reason:  # penutupan sudah berjalan: jangan kirim order penutup kedua
            return self._skip("exit", source, "posisi testnet sedang ditutup (--on-reject close)")
        if self.tp is not None:  # take profit dibatalkan lebih dulu; order stop tetap melindungi sampai gilirannya
            tp_outcome = self._clear_tp()
            if tp_outcome == _STUCK and self.tp is not None:
                # Order stop TIDAK dibatalkan selama nasib take profit belum pasti: bila order penutup lalu gagal,
                # posisi akan tanpa stop. Order penutup ditahan; pengecekan berikutnya mencoba lagi.
                self._fail(
                    f"order take profit {self.tp['client_id']} tidak bisa dibatalkan atau dicek; order stop tetap "
                    "terpasang dan order penutup ditahan"
                )
                self._exit_due, self._due_tp = dict(source), True
                return self._skip("exit", source, "take profit belum dipastikan batal; order penutup ditahan")
            if tp_outcome == _FIRED and self.tp is not None:  # bursa sedang menutup posisi lewat take profit
                self._exit_due, self._due_tp = dict(source), True
                return self._skip("exit", source, "order take profit sedang dijalankan bursa; order penutup ditahan")
        outcome = self._clear_stop()
        if outcome == _STUCK and self.stop is not None:
            # Order penutup tetap dikirim: menutup posisi mengurangi risiko, dan order stop `closePosition`
            # tidak bisa membuka posisi baru.
            self._fail(
                f"order stop {self.stop['client_id']} tidak bisa dibatalkan atau dicek; mungkin masih terpasang "
                "di bursa"
            )
        if outcome == _FIRED and self.stop is not None:  # bursa sedang menutup posisi lewat order stop
            # Ditahan, bukan dibuang: bila order stop berakhir dengan sisa posisi, order penutup ini dikirim
            # saat pengecekan berikutnya (lihat `_flush_exit`).
            self._exit_due, self._due_tp = dict(source), False
            return self._skip("exit", source, "order stop sedang dijalankan bursa; order penutup ditahan")
        self._exit_due, self._due_tp = None, False
        if self.held == _ZERO:
            reason = "tidak ada posisi di buku cermin"
            if self._stopped_out:
                reason = f"posisi sudah ditutup lebih dulu di bursa ({self._closed_by})"
            self._stopped_out = False
            return self._skip("exit", source, reason)
        side = "SELL" if self.held > 0 else "BUY"
        if self._send(event="exit", tag="x", side=side, qty=abs(self.held), reduce_only=True, source=source):
            if self.held != _ZERO:
                self._fail(f"order penutup hanya terisi sebagian; sisa {_text(self.held)} masih terbuka di testnet")
            self.reconcile()

    def _flush_exit(self) -> None:
        """Kirim order keluar akun paper yang tadi ditahan, setelah order bersyarat yang terpicu dipastikan berakhir.

        Ditahan karena order stop: dikirim setelah order stop berakhir (take profit dibatalkan dulu bila ada).
        Ditahan karena take profit: dikirim setelah take profit berakhir; order stop dibatalkan tepat sebelumnya.
        """
        if self._exit_due is None or self._flat_reason or (self.stop is not None and not self._due_tp):
            return
        if self.tp is not None:
            outcome = self._clear_tp()
            if outcome == _STUCK and self.tp is not None:
                self._fail(f"order take profit {self.tp['client_id']} tidak bisa dibatalkan atau dicek")
                if self._due_tp:
                    return  # nasib take profit belum pasti: order stop dan order penutup tetap ditahan
            elif self.tp is not None:
                return  # take profit masih berjalan di bursa: tetap ditahan
        if self.stop is not None:
            outcome = self._clear_stop()
            if outcome == _STUCK and self.stop is not None:
                self._fail(f"order stop {self.stop['client_id']} tidak bisa dibatalkan atau dicek")
            elif self.stop is not None:
                return  # order stop baru saja terpicu: tetap ditahan
        try:
            amount = _dec(self.exchange.position_amount(self.symbol))
        except DataSourceError as exc:
            self.check_error = type(exc).__name__
            return  # tetap ditahan; dicoba lagi di pengecekan berikutnya
        source, self._exit_due, self._due_tp = self._exit_due, None, False
        if amount != self.held:
            if amount != _ZERO and ((amount > 0) != (self.held > 0) or abs(amount) > abs(self.held)):
                return  # berlawanan arah atau membesar: bukan urusan order penutup; pencocokan yang melaporkan
            # Order stop sempat berjalan, jadi posisi yang menyusut searah dipakai apa adanya.
            self._record("adopt", before=_text(self.held), after=_text(amount), reason="order stop berakhir")
            self.held = amount
        if self.held == _ZERO:
            return
        self._out(f"[testnet] order stop berakhir dengan sisa posisi {_text(self.held)}; order keluar dikirim.")
        side = "SELL" if self.held > 0 else "BUY"
        self._send(event="exit", tag="x", side=side, qty=abs(self.held), reduce_only=True, source=source)
        if self.held != _ZERO:
            self._fail(f"order penutup tidak menutup seluruh posisi; sisa {_text(self.held)} masih terbuka di testnet")

    def handle(self, events: Iterable[Mapping[str, Any]]) -> None:
        """Proses kejadian satu candle dari engine, berurutan. Tidak pernah melempar error ke pemanggil.

        Kesalahan yang tidak terduga (mis. catatan order gagal ditulis) menghentikan cermin, bukan sesi.
        """
        with self._lock:
            self._busy, self._flat_sent = True, False
            try:
                self._handle(events)
            finally:
                self._busy = False
                self._refresh()

    def _handle(self, events: Iterable[Mapping[str, Any]]) -> None:
        if self._exit_due is not None:  # order keluar yang ditahan order stop: tuntaskan sebelum kejadian baru
            try:
                self._reconcile()
            except Exception as exc:
                self.halt(f"kesalahan tak terduga saat menuntaskan order keluar ({type(exc).__name__})")
        for event in events:
            kind = event.get("type")
            try:
                if kind == EVENT_EXIT:
                    self._on_exit(event)
                elif kind == EVENT_ENTRY:
                    self._on_entry(event)
            except Exception as exc:  # jalur order: lebih baik berhenti daripada lanjut dengan buku yang ragu
                self.halt(f"kesalahan tak terduga saat memproses {kind} ({type(exc).__name__})")
        self._flatten()

    # ------------------------------------------------------------------ pencocokan
    def reconcile(self) -> bool:
        """Cocokkan posisi bursa dengan buku. False (dan cermin berhenti) bila tetap berbeda.

        Angka dibandingkan persis, tanpa pembulatan. Bursa yang tidak bisa dihubungi bukan ketidakcocokan:
        dicatat di `check_error`, hasilnya True.
        """
        with self._lock:
            if not self._busy:  # pencocokan berkala = pengecekan baru
                self._flat_sent = False
            try:
                ok = self._reconcile()
                self._flatten()  # masalah yang baru ditemukan pencocokan ini langsung ditangani di pengecekan yang sama
                return ok
            finally:
                self._refresh()

    def _reconcile(self) -> bool:
        self._flatten()
        amount: Decimal | None = None
        for attempt in range(self.poll_tries):
            try:
                amount = _dec(self.exchange.position_amount(self.symbol))
            except DataSourceError as exc:
                self.check_error = type(exc).__name__
                return True
            if amount == self.held:
                break
            if attempt + 1 < self.poll_tries:
                self._sleep(self.poll_wait)
        assert amount is not None
        self.check_error = ""
        book = (self.held, self.stop is None, self.tp is None)
        tp_first = amount == _ZERO and self.held != _ZERO and self.tp is not None
        if tp_first:
            # Posisi bursa sudah nol: bisa jadi take profit yang menutupnya. Ditanya lebih dulu supaya order stop
            # pasangannya yang sudah batal tidak dibaca sebagai "posisi tanpa stop".
            self._check_tp()
        if self.stop is not None:
            self._check_stop()
        if self.tp is not None and not tp_first:
            self._check_tp()
        self._flush_exit()
        self._tidy_tp()
        if (self.held, self.stop is None, self.tp is None) != book:  # order bersyarat berakhir: baca ulang
            try:
                amount = _dec(self.exchange.position_amount(self.symbol))
            except DataSourceError as exc:
                self.check_error = type(exc).__name__
                return True
        self._check_foreign()
        changed = amount != self.exchange_amount
        self.exchange_amount, self.checked_ms = amount, self._now()
        ok = amount == self.held
        if changed or (not ok and not self.halted):
            self._record("reconcile", exchange=_text(amount), held=_text(self.held), ok=ok)
        if not ok:
            self.halt(f"posisi bursa {_text(amount)} tidak sama dengan buku cermin {_text(self.held)}")
        return ok

    def _check_stop(self) -> None:
        """Tanyakan order stop ke bursa dan tindak lanjuti perubahannya."""
        assert self.stop is not None
        client_id = self.stop["client_id"]
        unsure = self.stop["status"] in (STOP_UNKNOWN, STOP_MISMATCH)  # pemasangan yang belum dipastikan
        found, reachable = self._ask_stop(client_id)
        self.stop_check_error = "" if reachable else "bursa tidak bisa ditanya"
        if not reachable:
            return
        self.stop_checked_ms = self._now()
        if found is None:
            if unsure:
                return  # tetap dipegang: bisa saja baru muncul di bursa
            if not self._stop_absent(client_id):
                self.stop_check_error = "order stop tidak dikenal bursa tetapi masih ada di daftar order bersyarat"
                return
            self._drop_stop()
            self.last = self._record("stop_lost", client_id=client_id, status=None, event="stop")
            self._fail(f"order stop {client_id} tidak lagi ada di bursa; posisi {_text(self.held)} TANPA stop di bursa")
        elif found.status in STOP_FIRED:
            self._stop_fired(found)
        elif found.status in STOP_WAITING:
            self._stop_live(found)  # juga membandingkan sisi dan harga pemicu dengan yang diminta
        elif found.status in STOP_GONE:
            self._drop_stop()
            self.last = self._record("stop_lost", client_id=client_id, status=found.status, event="stop")
            self._fail(
                f"order stop {client_id} tidak lagi aktif di bursa (status {found.status}); posisi "
                f"{_text(self.held)} TANPA stop di bursa"
            )
        else:
            self.stop["status"] = found.status
            self._fail(f"order stop {client_id} berstatus {found.status} yang tidak dikenal")

    def _check_foreign(self) -> None:
        """Order bersyarat lain pada simbol ini bisa menutup posisi sesi tanpa sepengetahuannya: berhenti."""
        own = None if self.stop is None else self.stop["client_id"]
        own_tp = None if self.tp is None else self.tp["client_id"]
        ids: list[str] = []
        foreign: list[str] = []
        for attempt in range(self.poll_tries):
            try:
                ids = list(self.exchange.open_stop_ids(self.symbol))
            except DataSourceError:
                if self.stop is not None:
                    self.stop_check_error = "daftar order bersyarat tidak bisa dibaca"
                return
            foreign = [client_id for client_id in ids if client_id not in (own, own_tp)]
            # Order stop sesi ini yang baru saja berakhir boleh tertinggal sebentar di daftar: baca ulang dulu.
            if not foreign or any(client_id not in self._retired for client_id in foreign):
                break
            if attempt + 1 < self.poll_tries:
                self._sleep(self.poll_wait)
        if foreign:
            if not self.halted:
                self._record("stop_foreign", count=len(foreign), ids=foreign[:5])
            self.halt(
                f"ada {len(foreign)} order bersyarat untuk {self.symbol} di akun testnet yang bukan milik sesi ini "
                "atau yang dikira sudah batal"
            )
        elif self.stop is not None and self.stop["status"] == "NEW" and not self.stop_check_error and own not in ids:
            self.stop_check_error = "order stop tidak ada di daftar order bersyarat terbuka"
        if self.tp is not None and self.tp["status"] == "NEW" and not self.tp_check_error and own_tp not in ids:
            self.tp_check_error = "take profit tidak ada di daftar order bersyarat terbuka"

    # ------------------------------------------------------------------ keluaran
    def summary_lines(self) -> list[str]:
        """Ringkasan order testnet untuk layar saat sesi berhenti."""
        with self._lock:
            counts = self.counts
            shown = "belum pernah dicek" if self.exchange_amount is None else _text(self.exchange_amount)
            lines = [
                f"Order testnet   : {counts['sent']} dikirim, {counts['filled']} terisi ({counts['partial']} "
                f"sebagian), {counts['rejected']} ditolak, {counts['unknown']} tidak diketahui nasibnya, "
                f"{counts['skipped']} tidak dikirim",
                f"Posisi testnet  : catatan sesi {_text(self.held)}, menurut bursa {shown}",
            ]
            if self.use_stop or self.stop is not None or counts["stops_placed"]:
                now = "tidak ada"
                if self.stop is not None:
                    now = f"{self.stop['side']} di {self.stop['trigger']} (status {self.stop['status']})"
                    if self.stop_check_error:
                        now += f"; pengecekan terakhir gagal: {self.stop_check_error}"
                lines.append(
                    f"Order stop bursa: {counts['stops_placed']} dipasang, {counts['stops_fired']} terpicu; "
                    f"sekarang {now}"
                )
            else:
                lines.append("Order stop bursa: dimatikan (--no-exchange-stop)")
            if self.use_take_profit or self.tp is not None or counts["tps_placed"] or counts["tps_failed"]:
                now = "tidak ada"
                if self.tp is not None:
                    now = f"{self.tp['side']} di {self.tp['trigger']} (status {self.tp['status']})"
                    if self.tp_check_error:
                        now += f"; pengecekan terakhir gagal: {self.tp_check_error}"
                lines.append(
                    f"Take profit bursa: {counts['tps_placed']} dipasang, {counts['tps_fired']} terpicu, "
                    f"{counts['tps_failed']} gagal dipasang; sekarang {now}"
                )
            else:
                lines.append("Take profit bursa: dimatikan (--no-exchange-take-profit atau --no-exchange-stop)")
            if self._slips:
                lines.append(
                    f"Selisih harga   : rata-rata {sum(self._slips) / len(self._slips):+.1f} bps dari harga acuan "
                    f"paper ({len(self._slips)} order; positif = lebih buruk). Memuat pergerakan harga selama jeda "
                    "kirim."
                )
            if self._flat_reason:
                lines.append(
                    f"Penutupan bursa : BELUM selesai ({self._flat_tries} order penutup dikirim); sebab: "
                    f"{self._flat_reason}"
                )
            if self.halted:
                lines.append(f"Cermin BERHENTI : {self.reason}")
            if self.check_error:
                lines.append(f"Pencocokan akhir: bursa tidak bisa dihubungi ({self.check_error})")
            return lines

    def _refresh(self) -> None:
        """Buat potret keadaan untuk `payload()`. Dipanggil di akhir tiap operasi, saat buku sedang konsisten."""
        last = self.last
        keys = ("kind", "time_ms", "event", "side", "status", "executed_qty", "avg_price", "slip_bps", "code")
        self._snapshot = {
            "venue": "futures_testnet",
            "state": self.state,
            "reason": self.reason,
            "held": _text(self.held),
            "exchange": None if self.exchange_amount is None else _text(self.exchange_amount),
            "checked_ms": self.checked_ms,
            "check_error": self.check_error,
            "use_stop": self.use_stop,
            "stop": None if self.stop is None else dict(self.stop),
            "stop_checked_ms": self.stop_checked_ms,
            "stop_check_error": self.stop_check_error,
            "use_take_profit": self.use_take_profit,
            "take_profit": None if self.tp is None else dict(self.tp),
            "tp_check_error": self.tp_check_error,
            "on_reject": self.on_reject,
            "flatten": (
                None
                if not self._flat_reason
                else {"reason": self._flat_reason, "tries": self._flat_tries, "since_ms": self._flat_base}
            ),
            **self.counts,
            "slip_bps_mean": sum(self._slips) / len(self._slips) if self._slips else None,
            "delay_ms_mean": sum(self._delays) / len(self._delays) if self._delays else None,
            "last": None if last is None else {key: last.get(key) for key in keys},
        }

    def payload(self) -> dict[str, Any]:
        """Keadaan cermin untuk `live.json` (halaman Execution).

        Mengembalikan potret terakhir yang utuh dan tidak menunggu order yang sedang dikirim, jadi aman
        dipanggil dari putaran utama saat thread lain sedang berbicara dengan bursa.
        """
        return dict(self._snapshot)


__all__ = [
    "LOCK_FILE",
    "ON_REJECT_CHOICES",
    "ON_REJECT_CLOSE",
    "ON_REJECT_HALT",
    "ORDERS_FILE",
    "STATE_HALTED",
    "STOP_UNKNOWN",
    "STATE_OK",
    "Exchange",
    "ExchangeMirror",
    "MirrorError",
]
