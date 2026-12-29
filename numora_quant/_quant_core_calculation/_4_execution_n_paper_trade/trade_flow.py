"""Aliran transaksi per harga untuk Footprint di chart live (fungsi murni, tanpa jaringan dan tanpa file).

Footprint menjawab pertanyaan yang tidak bisa dijawab candle: di harga berapa pembeli agresif dan penjual agresif
bertransaksi di dalam satu candle. Sumbernya stream `aggTrade` Binance (tiap transaksi punya harga, jumlah, dan
sisi agresornya), bukan kline.

Modul ini punya dua bagian:

1. `FlowBuilder` (sisi proses sesi): menumpuk transaksi menjadi ringkasan per candle dasar (bawaan 1 menit),
   yaitu harga -> volume beli agresif dan volume jual agresif. Ringkasan inilah yang ditulis ke `flow.jsonl`.
2. `footprints` (sisi layar): menggabung ringkasan per menit menjadi footprint per candle chart pada tinggi baris
   pilihan, lalu menandai imbalance.

Rumus yang dipakai ulang, bukan ditulis ulang:

- Baris harga: `ceil(harga / tinggi_baris) * tinggi_baris`, sama dengan `_tpo_compute` (tab Research) dan profil
  harian chart live. Jadi baris footprint sejajar dengan baris Volume Profile.
- Imbalance diagonal: `features.footprint.diagonal_imbalance` (yang juga menggambar bintang di tab Research).
- Delta total, delta terkecil dan terbesar, harga delta terbesar: `features.footprint.extract_footprint_metrics`.

Arti sisi: `buyer_is_maker` True berarti pembeli memasang order lebih dulu dan PENJUAL yang menyerang, jadi
volumenya masuk kolom jual agresif. False masuk kolom beli agresif.

Batasan:

- Ringkasan disimpan pada langkah `STORE_STEP` satuan harga (1). Rumus TPO memakai baris bilangan bulat, jadi baris
  di bawah 1 satuan harga memang tidak didukung di seluruh aplikasi.
- Hanya untuk ditampilkan. Engine tidak pernah membaca hasil modul ini untuk mengambil keputusan.
- Footprint hanya ada untuk waktu ketika proses sesi hidup dan stream transaksinya tersambung. Candle yang
  transaksinya tidak lengkap ditandai `partial`, tidak diisi tebakan.
- Satu candle chart yang menjadi lebih dari `MAX_ROWS_PER_CANDLE` baris dilewati (dilaporkan lewat `skipped`),
  candle lain tetap digambar.
"""

from __future__ import annotations

import math
from collections import OrderedDict
from collections.abc import Iterable, Mapping
from typing import Any

from .._1_data_n_research.features.footprint import (
    _count_stacked,  # hitungan baris berurutan yang sama dengan fitur Footprint
    diagonal_imbalance,
    extract_footprint_metrics,
)
from .._1_data_n_research.io.binance_ws import AggTradeEvent

STORE_STEP = 1  # langkah harga penyimpanan, dalam satuan harga
DEFAULT_GRACE_MS = 2_000  # menit ditutup lewat jam bila sekian lama setelah menit berakhir belum ada transaksi baru
DEFAULT_RATIO = 3.0  # perbandingan imbalance bawaan (3 banding 1), sama dengan bawaan fitur Footprint
DEFAULT_TICKS_PER_ROW = 100
MAX_ROWS_PER_CANDLE = 400  # lebih dari ini gambarnya tidak terbaca dan kirimannya berat
MAX_CANDLES = 300  # paling banyak sekian candle chart terakhir yang diberi footprint
COVERAGE_OK = 0.995  # candle tutup: volume transaksi minimal sekian bagian dari volume kline
COVERAGE_FORMING = 0.9  # candle berjalan: kline dan transaksi tidak tiba bersamaan, jadi batasnya longgar
_CACHE_MAX = 2_000
_MAX_PRICE = 10**12  # harga tersimpan di atas ini pasti file rusak (dan tidak aman untuk hitungan dan JavaScript)

Row = dict[str, Any]
_TOO_MANY: Row = {"too_many": True}  # penanda cache: candle ini melewati MAX_ROWS_PER_CANDLE
_CANDLE_CACHE: OrderedDict[tuple[Any, ...], Row | None] = OrderedDict()


class FlowError(ValueError):
    """Pengaturan footprint tidak bisa dipakai (baris terlalu kecil, perbandingan imbalance tidak sah)."""


def clear_cache() -> None:
    """Kosongkan cache footprint per candle (dipakai tes)."""
    _CANDLE_CACHE.clear()


def store_key(price: float) -> int:
    """Baris penyimpanan untuk satu harga: batas ATAS baris selebar `STORE_STEP` yang memuat harga itu."""
    return math.ceil(price / STORE_STEP) * STORE_STEP


class _Minute:
    """Tumpukan transaksi satu candle dasar yang belum ditulis."""

    __slots__ = ("buy", "first_id", "last_id", "open_time", "partial", "sell", "touched", "trades")

    def __init__(self, open_time: int, partial: bool) -> None:
        self.open_time = open_time
        self.partial = partial
        self.buy: dict[int, float] = {}
        self.sell: dict[int, float] = {}
        self.trades = 0
        self.first_id: int | None = None
        self.last_id: int | None = None
        self.touched = True  # False = hasil `restore` yang belum berubah sejak dibaca dari file

    def row(self, *, still_open: bool = False) -> Row:
        prices = sorted(set(self.buy) | set(self.sell))
        extra = {"open": True} if still_open else {}
        return {
            **extra,
            "open_time": self.open_time,
            "step": STORE_STEP,
            "prices": prices,
            "buy": [round(self.buy.get(price, 0.0), 6) for price in prices],
            "sell": [round(self.sell.get(price, 0.0), 6) for price in prices],
            "trades": self.trades,
            "first_id": self.first_id,
            "last_id": self.last_id,
            "partial": self.partial,
        }


class FlowBuilder:
    """Penumpuk transaksi menjadi ringkasan per candle dasar.

    Args:
        base_ms: Lama satu candle dasar dalam milidetik (bawaan 1 menit).
        grace_ms: Jeda setelah menit berakhir sebelum `flush` menutupnya tanpa menunggu transaksi berikutnya.
        first_partial: True bila transaksi pertama tidak dijamin awal menitnya (stream baru tersambung di tengah
            menit). False bila stream melanjutkan tepat dari transaksi terakhir yang tersimpan.

    Atribut `late` menghitung transaksi yang datang untuk menit yang sudah ditutup; transaksi itu dibuang.

    Urutan pakai saat sesi dilanjutkan: `restore(baris terakhir flow.jsonl)` lalu `add` seperti biasa. Saat sesi
    berhenti: `finish` supaya menit yang sedang ditumpuk tidak hilang.
    """

    def __init__(self, base_ms: int = 60_000, *, grace_ms: int = DEFAULT_GRACE_MS, first_partial: bool = True) -> None:
        if base_ms < 1 or grace_ms < 0:
            raise ValueError("base_ms minimal 1 dan grace_ms tidak boleh negatif")
        self.base_ms = int(base_ms)
        self.grace_ms = int(grace_ms)
        self.late = 0
        self.closed = 0
        self.last_trade_id: int | None = None
        self.last_trade_time: int | None = None
        self._current: _Minute | None = None
        self._closed_through: int | None = None  # waktu buka menit terakhir yang sudah ditutup
        self._first = bool(first_partial)
        self._partial_through: int | None = None  # menit sampai waktu ini tidak lengkap (ada lubang)

    def _open(self, minute: int) -> _Minute:
        partial = self._first or (self._partial_through is not None and minute <= self._partial_through)
        self._first = False
        return _Minute(minute, partial)

    def _close(self) -> Row:
        current = self._current
        if current is None:
            raise RuntimeError("tidak ada menit yang sedang ditumpuk")
        self._current = None
        self._closed_through = current.open_time
        self.closed += 1
        return current.row()

    def restore(self, row: Mapping[str, Any]) -> bool:
        """Lanjutkan menit terakhir yang sudah tersimpan (baris terakhir `flow.jsonl`, hasil `clean_minute`).

        Tanpa ini, transaksi lanjutan di menit yang sama menjadi baris baru yang MENIMPA baris lama, sehingga
        volume sebelum sesi berhenti hilang. Menit itu ditulis ulang (lengkap) saat ditutup. Hanya boleh dipanggil
        sebelum transaksi pertama dan hanya bila stream meneruskan tepat dari `last_id` baris itu. Mengembalikan
        False (dan tidak mengubah apa pun) bila barisnya tidak bisa dipakai.
        """
        if self._current is not None or self._closed_through is not None:
            return False
        cleaned = clean_minute(row)
        if cleaned is None or cleaned["last_id"] is None or cleaned["open_time"] % self.base_ms:
            return False
        minute = _Minute(cleaned["open_time"], bool(row.get("partial")))
        for price, bought, sold in zip(cleaned["prices"], cleaned["buy"], cleaned["sell"], strict=True):
            if bought:
                minute.buy[price] = bought
            if sold:
                minute.sell[price] = sold
        trades, first_id = row.get("trades"), row.get("first_id")
        minute.trades = trades if isinstance(trades, int) and not isinstance(trades, bool) else 0
        minute.first_id = first_id if isinstance(first_id, int) and not isinstance(first_id, bool) else None
        minute.last_id = cleaned["last_id"]
        minute.touched = False
        self._current = minute
        self._first = False
        self.last_trade_id = cleaned["last_id"]
        return True

    def add(self, event: AggTradeEvent) -> list[Row]:
        """Masukkan satu transaksi. Mengembalikan ringkasan menit yang TUTUP karena transaksi ini (kosong atau satu).

        Transaksi dengan harga atau jumlah yang tidak sah dan transaksi untuk menit yang sudah ditutup dibuang.
        """
        price, quantity = float(event.price), float(event.quantity)
        if not (math.isfinite(price) and math.isfinite(quantity)) or price <= 0 or quantity <= 0:
            return []
        minute = int(event.trade_time) // self.base_ms * self.base_ms
        done: list[Row] = []
        current = self._current
        if (current is not None and minute < current.open_time) or (
            current is None and self._closed_through is not None and minute <= self._closed_through
        ):
            self.late += 1
            return []
        if current is not None and minute > current.open_time:
            done.append(self._close())
            current = None
        if current is None:
            current = self._current = self._open(minute)
        side = current.sell if event.buyer_is_maker else current.buy
        key = store_key(price)
        side[key] = side.get(key, 0.0) + quantity
        current.trades += 1
        current.touched = True
        if current.first_id is None:
            current.first_id = int(event.agg_trade_id)
        current.last_id = int(event.agg_trade_id)
        self.last_trade_id = int(event.agg_trade_id)
        self.last_trade_time = int(event.trade_time)
        return done

    def mark_gap(self, end_ms: int) -> None:
        """Catat lubang: transaksi sampai `end_ms` (waktu transaksi pertama setelah lubang) tidak lengkap.

        Menit yang sedang ditumpuk dan menit yang memuat `end_ms` ditandai `partial`. Menit di antaranya tidak
        punya ringkasan sama sekali; layar mengenalinya dari volume kline yang tidak tertutup.
        """
        if self._current is not None:
            self._current.partial = True
            self._current.touched = True
        through = int(end_ms) // self.base_ms * self.base_ms
        if self._partial_through is None or through > self._partial_through:
            self._partial_through = through

    def flush(self, now_ms: int) -> list[Row]:
        """Tutup menit yang sedang ditumpuk bila jam sudah melewati akhir menit itu ditambah `grace_ms`."""
        current = self._current
        if current is None or now_ms < current.open_time + self.base_ms + self.grace_ms:
            return []
        return [self._close()]

    def finish(self, now_ms: int, *, complete: bool = True, grace_ms: int | None = None) -> list[Row]:
        """Sesi berhenti: keluarkan menit yang sedang ditumpuk supaya tidak hilang (kosong bila tidak ada).

        Bila jam belum melewati akhir menit itu ditambah jeda (`grace_ms`, bawaan sama dengan `flush`: transaksi
        terakhir menit itu bisa masih di jalan), atau `complete` False (stream sedang putus atau belum selesai
        menambal), barisnya diberi `open: true`: layar memperlakukannya sebagai tidak lengkap, dan `restore`
        melanjutkannya saat sesi dijalankan lagi dengan --resume.
        """
        current = self._current
        if current is None:
            return []
        self._current = None
        self._closed_through = current.open_time
        if not current.touched:
            return []  # hasil `restore` yang tidak berubah: baris di file sudah benar, jangan diturunkan statusnya
        grace = self.grace_ms if grace_ms is None else grace_ms
        still_open = not complete or now_ms < current.open_time + self.base_ms + grace
        self.closed += 1
        return [current.row(still_open=still_open)]

    def forming(self) -> Row | None:
        """Ringkasan menit yang sedang ditumpuk (belum tutup), atau None."""
        return None if self._current is None else self._current.row()


# ---------------------------------------------------------------------- sisi layar
def _volumes(values: Any, count: int) -> list[float] | None:
    if not isinstance(values, list) or len(values) != count:
        return None
    out: list[float] = []
    for value in values:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        try:
            number = float(value)
        except OverflowError:  # bilangan bulat raksasa di file yang rusak
            return None
        if not math.isfinite(number) or number < 0:
            return None
        out.append(number)
    return out


def _mark(open_time: int, prices: list[int], buy: list[float], sell: list[float], partial: bool) -> int:
    """Sidik isi satu ringkasan menit."""
    return hash((open_time, tuple(prices), tuple(buy), tuple(sell), bool(partial)))


def _minute_mark(minute: Mapping[str, Any]) -> int:
    mark = minute.get("mark")
    if isinstance(mark, int):
        return mark
    return _mark(minute["open_time"], minute["prices"], minute["buy"], minute["sell"], minute["partial"])


def clean_minute(row: Mapping[str, Any]) -> Row | None:
    """Satu baris `flow.jsonl` yang sudah disahkan, atau None bila isinya tidak bisa dipakai.

    `partial` True bila baris itu ditandai tidak lengkap ATAU ditulis saat menitnya masih berjalan (`open`).
    `mark` adalah sidik isi baris (harga, volume, tanda), dipakai `footprints` sebagai kunci cache supaya baris
    yang ditulis ulang dengan isi lain tidak memakai hasil lama.
    """
    open_time, prices = row.get("open_time"), row.get("prices")
    if isinstance(open_time, bool) or not isinstance(open_time, int) or not isinstance(prices, list):
        return None
    if row.get("step", STORE_STEP) != STORE_STEP:
        return None  # ditulis dengan langkah harga lain; tidak bisa digabung dengan aman
    if any(isinstance(price, bool) or not isinstance(price, int) or not 0 < price <= _MAX_PRICE for price in prices):
        return None
    buy, sell = _volumes(row.get("buy"), len(prices)), _volumes(row.get("sell"), len(prices))
    if buy is None or sell is None:
        return None
    last_id = row.get("last_id")
    partial = bool(row.get("partial")) or bool(row.get("open"))
    return {
        "open_time": open_time,
        "prices": prices,
        "buy": buy,
        "sell": sell,
        "partial": partial,
        "last_id": last_id if isinstance(last_id, int) and not isinstance(last_id, bool) else None,
        "mark": _mark(open_time, prices, buy, sell, partial),
    }


def clean_minutes(rows: Iterable[Mapping[str, Any]]) -> list[Row]:
    """Baris `flow.jsonl` yang siap dipakai: satu baris per menit (yang TERAKHIR ditulis menang), urut waktu."""
    unique: dict[int, Row] = {}
    for row in rows:
        cleaned = clean_minute(row)
        if cleaned is not None:
            unique[cleaned["open_time"]] = cleaned
    return [unique[key] for key in sorted(unique)]


def check_settings(row_size: int, ratio: float) -> None:
    """Sahkan tinggi baris (satuan harga, bilangan bulat) dan perbandingan imbalance.

    Raises:
        FlowError: Nilainya tidak bisa dipakai.
    """
    if isinstance(row_size, bool) or not isinstance(row_size, int) or row_size < STORE_STEP:
        raise FlowError(f"Tinggi baris footprint harus bilangan bulat minimal {STORE_STEP} satuan harga.")
    if isinstance(ratio, bool) or not isinstance(ratio, (int, float)) or not math.isfinite(ratio) or ratio < 1:
        raise FlowError("Perbandingan imbalance harus angka minimal 1.")


def candle_footprint(minutes: list[Row], *, row_size: int, ratio: float = DEFAULT_RATIO) -> Row | None:
    """Footprint satu candle chart dari ringkasan menit-menit di dalamnya. None bila tidak ada transaksi.

    Hasil: `prices` (batas ATAS tiap baris, urut naik, rapat dari baris terbawah sampai teratas; baris mencakup
    harga di atas `harga - row_size` sampai `harga`), `buy` dan `sell` (volume agresif per baris), `buy_marks`
    dan `sell_marks` (nomor baris yang imbalance diagonal), `poc` (baris bervolume terbesar), `delta`,
    `delta_min`, `delta_max`, `delta_poc`, `buy_total`, `sell_total`, `stacked_buy`, `stacked_sell` (deret baris
    imbalance berurutan terpanjang), `minutes` (jumlah menit yang punya ringkasan), `flagged` (ada menit yang
    ditandai tidak lengkap).

    Raises:
        FlowError: Candle ini menjadi lebih dari `MAX_ROWS_PER_CANDLE` baris.
    """
    buy: dict[int, float] = {}
    sell: dict[int, float] = {}
    for minute in minutes:
        for price, bought, sold in zip(minute["prices"], minute["buy"], minute["sell"], strict=True):
            key = -(-price // row_size) * row_size  # ceil(harga / tinggi_baris) * tinggi_baris
            if bought:
                buy[key] = buy.get(key, 0.0) + bought
            if sold:
                sell[key] = sell.get(key, 0.0) + sold
    keys = set(buy) | set(sell)
    if not keys:
        return None
    low, high = min(keys), max(keys)
    count = (high - low) // row_size + 1
    if count > MAX_ROWS_PER_CANDLE:
        raise FlowError(
            f"Baris footprint terlalu kecil: satu candle menjadi {count} baris harga (batas {MAX_ROWS_PER_CANDLE}). "
            "Perbesar tick per baris footprint."
        )
    prices = [low + index * row_size for index in range(count)]
    bought_rows = [buy.get(price, 0.0) for price in prices]
    sold_rows = [sell.get(price, 0.0) for price in prices]
    sell_flags, buy_flags = diagonal_imbalance(sold_rows, bought_rows, ratio)
    metrics = extract_footprint_metrics(
        {"VP_Values_Bull": buy, "VP_Values_Bear": sell}, imbalance_threshold=ratio, min_volume_per_level=0.0
    )
    totals = [bought + sold for bought, sold in zip(bought_rows, sold_rows, strict=True)]
    levels = [float(price) for price in prices]
    return {
        "row_size": row_size,
        "prices": prices,
        "buy": [round(value, 6) for value in bought_rows],
        "sell": [round(value, 6) for value in sold_rows],
        "buy_marks": [index for index, flag in enumerate(buy_flags) if flag],
        "sell_marks": [index for index, flag in enumerate(sell_flags) if flag],
        "poc": prices[totals.index(max(totals))],
        "delta": round(metrics.fp_total_delta, 6),
        "delta_min": round(metrics.fp_delta_min, 6),
        "delta_max": round(metrics.fp_delta_max, 6),
        "delta_poc": metrics.fp_delta_poc_price,
        "buy_total": round(sum(bought_rows), 6),
        "sell_total": round(sum(sold_rows), 6),
        "stacked_buy": _count_stacked(levels, dict(zip(levels, map(float, buy_flags), strict=True)), 1.0),
        "stacked_sell": _count_stacked(levels, dict(zip(levels, map(float, sell_flags), strict=True)), 1.0),
        "minutes": len(minutes),
        "flagged": any(minute["partial"] for minute in minutes),
    }


def footprints(
    minutes: list[Row],
    candles: Iterable[Mapping[str, Any]],
    *,
    chart_ms: int,
    row_size: int,
    ratio: float = DEFAULT_RATIO,
    forming_time: int | None = None,
    max_candles: int = MAX_CANDLES,
    skipped: list[int] | None = None,
) -> list[Row]:
    """Footprint untuk candle chart, urut waktu. Candle tanpa transaksi tersimpan tidak punya footprint.

    Args:
        minutes: Hasil `clean_minutes` (boleh ditambah menit yang sedang berjalan di ujungnya).
        candles: Candle chart (`open_time`, `volume`), yang tutup lalu yang sedang berjalan.
        chart_ms: Lama satu candle chart dalam milidetik.
        row_size: Tinggi baris dalam satuan harga (`live_profile.row_size`).
        ratio: Perbandingan imbalance diagonal.
        forming_time: Waktu buka candle chart yang sedang berjalan, bila ada.
        max_candles: Paling banyak sekian candle chart terakhir.
        skipped: Bila diisi daftar, waktu buka candle yang dilewati karena menjadi lebih dari
            `MAX_ROWS_PER_CANDLE` baris ditambahkan ke sini.

    Tiap hasil berisi isi `candle_footprint` ditambah `open_time`, `coverage` (volume transaksi dibagi volume
    kline candle itu; None bila volume kline nol), dan `partial` (True bila ada menit yang ditandai tidak lengkap
    atau volume transaksinya tidak menutup volume kline).

    Raises:
        FlowError: Pengaturan tidak sah.
    """
    check_settings(row_size, ratio)
    if chart_ms < 1 or max_candles < 1:
        raise FlowError("chart_ms dan max_candles minimal 1.")
    wanted = list(candles)[-max_candles:]
    if not wanted or not minutes:
        return []
    groups: dict[int, list[Row]] = {}
    first = int(wanted[0]["open_time"])
    for minute in minutes:
        if minute["open_time"] >= first:
            groups.setdefault(minute["open_time"] // chart_ms * chart_ms, []).append(minute)

    out: list[Row] = []
    for candle in wanted:
        open_time = int(candle["open_time"])
        members = groups.get(open_time)
        if not members:
            continue
        running = open_time == forming_time
        # Kunci memuat sidik isi tiap menit, bukan hanya id terakhir: dua sesi (atau baris yang ditulis ulang)
        # bisa berakhir di id yang sama dengan isi berbeda.
        key = (chart_ms, row_size, float(ratio), open_time, tuple(_minute_mark(minute) for minute in members))
        if not running and key in _CANDLE_CACHE:  # candle yang sudah tutup dengan isi yang sama
            _CANDLE_CACHE.move_to_end(key)
            body = _CANDLE_CACHE[key]
        else:
            try:
                body = candle_footprint(members, row_size=row_size, ratio=ratio)
            except FlowError:
                body = _TOO_MANY
            if not running:
                _CANDLE_CACHE[key] = body
                while len(_CANDLE_CACHE) > _CACHE_MAX:
                    _CANDLE_CACHE.popitem(last=False)
        if body is _TOO_MANY:
            if skipped is not None:
                skipped.append(open_time)
            continue
        if body is None:
            continue
        volume = candle.get("volume")
        coverage = None
        short = False
        if isinstance(volume, (int, float)) and not isinstance(volume, bool) and math.isfinite(volume) and volume > 0:
            exact = (body["buy_total"] + body["sell_total"]) / float(volume)
            short = exact < (COVERAGE_FORMING if running else COVERAGE_OK)  # dibandingkan sebelum dibulatkan
            coverage = round(exact, 4)
        out.append({"open_time": open_time, **body, "coverage": coverage, "partial": bool(body["flagged"] or short)})
    return out


__all__ = [
    "COVERAGE_OK",
    "DEFAULT_RATIO",
    "DEFAULT_TICKS_PER_ROW",
    "MAX_CANDLES",
    "MAX_ROWS_PER_CANDLE",
    "STORE_STEP",
    "FlowBuilder",
    "FlowError",
    "candle_footprint",
    "check_settings",
    "clean_minute",
    "clean_minutes",
    "clear_cache",
    "footprints",
    "store_key",
]
