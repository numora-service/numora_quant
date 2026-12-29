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
  keadaan engine dan pengiriman order keluar) ditutup dengan order `reduceOnly`.
- Satu sesi hanya boleh dipegang satu proses: file `orders.lock` dibuat saat mulai dan dihapus saat berhenti.

Batasan yang perlu diketahui pembaca angka:

- Engine baru melihat candle setelah candle itu tutup. Jadi order masuk dikirim kira-kira satu candle dasar
  (bawaan 60 detik) setelah harga acuan paper, dan order keluar karena stop bisa terlambat sampai satu candle
  dasar. `slip_bps` di catatan memuat pergerakan harga selama jeda itu.
- Tidak ada order stop di bursa. Bila program mati, posisi di bursa tetap terbuka tanpa pelindung.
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
from decimal import ROUND_FLOOR, ROUND_HALF_EVEN, Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Protocol

from .._1_data_n_research.io.base import DataSourceError
from .._1_data_n_research.io.binance_signed import OrderRejected, OrderResult, OrderUnknown
from .engine import EVENT_ENTRY, EVENT_EXIT

ORDERS_FILE = "orders.jsonl"
LOCK_FILE = "orders.lock"
STATE_OK = "ok"
STATE_HALTED = "halted"
_FINAL = frozenset({"FILLED", "CANCELED", "REJECTED", "EXPIRED", "EXPIRED_IN_MATCH"})
_ZERO = Decimal(0)
_SNAP = Decimal("0.000001")  # qty yang meleset dari kelipatan sebesar ini (bagian step) dianggap galat pembulatan
_COUNTS = ("sent", "filled", "partial", "rejected", "unknown", "skipped")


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
    ) -> None:
        self.step = _dec(step)
        if self.step <= 0:
            raise ValueError("step harus lebih dari 0")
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
        self.exchange_amount: Decimal | None = None
        self.checked_ms: int | None = None
        self.check_error = ""
        self.counts = dict.fromkeys(_COUNTS, 0)
        self.last: dict[str, Any] | None = None
        self._slips: list[float] = []
        self._delays: list[int] = []
        self._seen: set[str] = set()
        self._filled: dict[str, Decimal] = {}  # isian terakhir yang sudah masuk buku, per nomor order
        self._closing = threading.Event()  # sesi sedang berhenti: jangan membuka posisi lagi
        self._closing_reason = ""
        self._owns_lock = False
        self._lock = threading.RLock()  # order dan pencocokan tidak boleh berjalan bersamaan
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
    def halted(self) -> bool:
        return self.state == STATE_HALTED

    def halt(self, reason: str) -> None:
        """Berhenti membuka posisi baru dan minta engine paper ikut berhenti (file `KILL`)."""
        with self._lock:
            if self.halted:
                return
            self.state, self.reason = STATE_HALTED, reason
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
        self, *, resume: bool, adopt: bool = False, paper_side: int = 0, paper_qty: Decimal | float | None = None
    ) -> None:
        """Siapkan cermin sebelum candle pertama diproses.

        Sesi baru: akun harus mode satu arah, tanpa posisi dan tanpa order terbuka untuk simbol ini. Semua
        pemeriksaan ke bursa selesai dulu sebelum catatan order ditulis.
        Sesi lanjutan: buku dibangun ulang dari `orders.jsonl`, niat yang belum punya hasil akhir ditanyakan ke
        bursa, tidak boleh ada order terbuka, lalu posisi bursa harus sama dengan buku. `adopt=True` memakai
        posisi bursa sebagai buku, hanya bila akun paper memegang posisi searah. Posisi yang tidak dipegang akun
        paper (`paper_side`: +1 LONG, -1 SHORT, 0 kosong) ditutup dengan order `reduceOnly`. Posisi searah yang
        ukurannya berbeda dari `paper_qty` dibiarkan, tetapi dicatat dan diberitakan.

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
                self._start(rows, broken, resume=resume, adopt=adopt, paper_side=paper_side, paper_qty=paper_qty)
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
    ) -> None:
        exchange = self.exchange
        if exchange.hedge_mode():
            raise MirrorError(
                "Akun testnet memakai mode hedge (dua arah). Ubah ke mode satu arah (One-way) di pengaturan akun "
                "Demo Trading, lalu jalankan lagi."
            )
        amount = _dec(exchange.position_amount(self.symbol))
        open_orders = exchange.open_order_count(self.symbol)
        balance = exchange.available_balance(self.quote_asset)
        if not resume and (amount != _ZERO or open_orders):
            raise MirrorError(
                f"Akun testnet belum bersih untuk {self.symbol}: posisi {_text(amount)}, order terbuka "
                f"{open_orders}. Tutup posisi dan batalkan order itu dulu; sesi ini butuh simbol yang hanya "
                "dipakainya sendiri."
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
            amount = _dec(exchange.position_amount(self.symbol))  # dibaca lagi: pemulihan bisa mengubah buku
            open_orders = exchange.open_order_count(self.symbol)
        else:
            unfinished = []
        self.exchange_amount, self.checked_ms = amount, self._now()
        self._record(
            "start",
            resume=resume,
            held=_text(self.held),
            exchange=_text(amount),
            open_orders=open_orders,
            balance=None if balance is None else _text(balance),
            paper_side=paper_side,
        )
        shown = "tidak diketahui" if balance is None else f"{_text(balance)} {self.quote_asset}"
        self._out(f"[testnet] akun siap: posisi {_text(amount)}, order terbuka {open_orders}, saldo bebas {shown}.")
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
            self._close_orphan()
        elif resume and self.held != _ZERO and paper_qty is not None and abs(self.held) != self._entry_qty(paper_qty):
            # Searah tetapi beda ukuran: sesi mati di candle yang menutup lalu membuka posisi searah. Posisi bursa
            # dibiarkan (ditutup saat akun paper keluar), tetapi selisihnya harus terlihat.
            self._record("size_note", held=_text(self.held), paper_qty=_text(self._entry_qty(paper_qty)))
            self._out(
                f"[testnet] PERHATIAN: akun testnet memegang {_text(self.held)} sedangkan akun paper memegang "
                f"{_text(self._entry_qty(paper_qty))} searah. Posisi testnet dibiarkan dan ditutup saat akun paper "
                "keluar; hasil trade ini di testnet tidak sebanding dengan akun paper."
            )

    def _close_orphan(self) -> None:
        """Tutup posisi bursa yang tidak lagi dipegang akun paper (order keluarnya tidak sempat terkirim)."""
        before = self.held
        self._out(
            f"[testnet] akun testnet memegang {_text(before)} tetapi akun paper tidak memegang posisi searah (sesi "
            "mati sebelum order keluar terkirim). Posisi itu ditutup sekarang."
        )
        side = "SELL" if before > 0 else "BUY"
        source = {"time_ms": self._now()}
        self._send(event="orphan", tag="o", side=side, qty=abs(before), reduce_only=True, source=source)
        if self.held != _ZERO:
            raise MirrorError(
                f"Posisi {_text(self.held)} di akun testnet tidak dipegang akun paper dan gagal ditutup. Tutup "
                "sendiri di Demo Trading, hapus file KILL di folder sesi, lalu lanjutkan dengan --resume."
            )
        self.reconcile()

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
            if kind == "result" and row.get("held") is not None:
                self.held = _dec(row["held"])
            elif kind == "adopt" and row.get("after") is not None:
                self.held = _dec(row["after"])
        unfinished: list[str] = []
        for client_id, intent in pending.items():
            found = self._find(client_id)
            if found is None:
                self._record("resolved", client_id=client_id, found=False)
                self._out(f"[testnet] order {client_id} dari sesi sebelumnya tidak ditemukan di bursa.")
                continue
            found = self._settle(found, client_id)
            self._apply(found, intent, late=True)
            self._out(
                f"[testnet] order {client_id} dari sesi sebelumnya: {found.status}, terisi "
                f"{_text(self._filled[client_id])}. Catatan cermin sekarang {_text(self.held)}."
            )
            if found.status not in _FINAL:
                unfinished.append(client_id)
        return unfinished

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
            self.halt(f"order {event} ditolak bursa (kode {exc.code})")
            return False
        except (OrderUnknown, DataSourceError) as exc:
            found = self._lookup(client_id)
            if found is None:
                self.counts["unknown"] += 1
                self.last = self._record("unknown", client_id=client_id, detail=type(exc).__name__, event=event)
                self.halt(f"nasib order {event} {client_id} tidak diketahui ({type(exc).__name__})")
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
            self.halt(
                f"order {event} {client_id} belum selesai di bursa (status {result.status}, terisi "
                f"{_text(executed)} dari {_text(qty)}); ditanyakan lagi saat sesi dilanjutkan"
            )
        elif executed <= 0:
            self.halt(f"order {event} {client_id} tidak terisi (status {result.status})")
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
        qty = self._entry_qty(source["qty"])
        if qty <= 0:
            return self._skip("entry", source, "qty nol setelah dibulatkan ke kelipatan bursa")
        side = "BUY" if source["side"] == "LONG" else "SELL"
        if self._send(event="entry", tag="e", side=side, qty=qty, reduce_only=False, source=source):
            self.reconcile()

    def _on_exit(self, source: Mapping[str, Any]) -> None:
        if self.held == _ZERO:
            return self._skip("exit", source, "tidak ada posisi di buku cermin")
        side = "SELL" if self.held > 0 else "BUY"
        if self._send(event="exit", tag="x", side=side, qty=abs(self.held), reduce_only=True, source=source):
            if self.held != _ZERO:
                self.halt(f"order penutup hanya terisi sebagian; sisa {_text(self.held)} masih terbuka di testnet")
            self.reconcile()

    def handle(self, events: Iterable[Mapping[str, Any]]) -> None:
        """Proses kejadian satu candle dari engine, berurutan. Tidak pernah melempar error ke pemanggil.

        Kesalahan yang tidak terduga (mis. catatan order gagal ditulis) menghentikan cermin, bukan sesi.
        """
        with self._lock:
            for event in events:
                kind = event.get("type")
                try:
                    if kind == EVENT_EXIT:
                        self._on_exit(event)
                    elif kind == EVENT_ENTRY:
                        self._on_entry(event)
                except Exception as exc:  # jalur order: lebih baik berhenti daripada lanjut dengan buku yang ragu
                    self.halt(f"kesalahan tak terduga saat memproses {kind} ({type(exc).__name__})")
            self._refresh()

    # ------------------------------------------------------------------ pencocokan
    def reconcile(self) -> bool:
        """Cocokkan posisi bursa dengan buku. False (dan cermin berhenti) bila tetap berbeda.

        Angka dibandingkan persis, tanpa pembulatan. Bursa yang tidak bisa dihubungi bukan ketidakcocokan:
        dicatat di `check_error`, hasilnya True.
        """
        with self._lock:
            try:
                return self._reconcile()
            finally:
                self._refresh()

    def _reconcile(self) -> bool:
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
        changed = amount != self.exchange_amount
        self.exchange_amount, self.checked_ms = amount, self._now()
        ok = amount == self.held
        if changed or (not ok and not self.halted):
            self._record("reconcile", exchange=_text(amount), held=_text(self.held), ok=ok)
        if not ok:
            self.halt(f"posisi bursa {_text(amount)} tidak sama dengan buku cermin {_text(self.held)}")
        return ok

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
            if self._slips:
                lines.append(
                    f"Selisih harga   : rata-rata {sum(self._slips) / len(self._slips):+.1f} bps dari harga acuan "
                    f"paper ({len(self._slips)} order; positif = lebih buruk). Memuat pergerakan harga selama jeda "
                    "kirim."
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
    "ORDERS_FILE",
    "STATE_HALTED",
    "STATE_OK",
    "Exchange",
    "ExchangeMirror",
    "MirrorError",
]
