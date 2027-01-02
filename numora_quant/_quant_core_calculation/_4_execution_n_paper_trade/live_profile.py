"""Volume Profile dan TPO per hari untuk chart live, dihitung dari candle dasar sesi (`base.jsonl`).

Rumusnya TIDAK ditulis ulang: modul ini hanya memotong candle dasar per hari lalu memanggil `Segmented_TPO`
(rumus TPO dan Volume Profile yang sama dengan tab Research). Yang dikerjakan di sini hanya:

- membersihkan baris `base.jsonl` (baris ganda dibuang, diurutkan),
- memotong per hari. Hari mulai 00.00 UTC = 08.00 WITA, sama dengan aturan hari di seluruh aplikasi,
- menandai hari yang candle dasarnya tidak lengkap, supaya layar bisa memberi tahu,
- menyimpan hasil per hari di cache, karena hari yang sudah lewat tidak berubah lagi.

Batasan yang perlu diketahui pembaca chart:

- Volume Profile di sini dihitung dari candle (bawaan 1 menit), bukan dari tiap transaksi. Volume satu candle
  dibagi rata ke semua baris harga yang dilewati candle itu. Ini perkiraan; angka tick asli bisa berbeda.
- Warna bull dan bear mengikuti arah candle dasar (tutup di atas buka = bull), bukan pembeli atau penjual agresif.
- TPO dihitung dengan blok 30 menit mengikuti jam (aturan `segment_block_minutes` untuk segmen sehari).
- Hanya untuk ditampilkan. Engine tidak pernah membaca hasil modul ini untuk mengambil keputusan.

`range_profile` menghitung profil untuk rentang waktu bebas (dipakai profil rentang di chart simulasi, yang
ditarik dengan mouse). Rentang sampai 24 jam dihitung `Segmented_TPO` sebagai satu segmen. Rentang yang lebih
panjang dipotong per 24 jam dari awal rentang, tiap potong dihitung `Segmented_TPO`, lalu volume dan TPO tiap
baris harga DIJUMLAHKAN (profil gabungan). POC gabungan = baris terbesar, dan value area gabungan dihitung
`Generate_Value_Area`, fungsi yang sama dengan yang dipakai rumus harian.

Bila tick per baris yang diminta membuat rentang menjadi lebih dari `MAX_ROWS_PER_DAY` baris harga,
`range_profile(..., fit_rows=True)` memperbesar tick per baris ke kelipatan terkecil yang muat (`fit_ticks`) dan
melaporkannya lewat `ticks_per_row` (yang dipakai) dan `ticks_asked` (yang diminta), supaya layar bisa memberi tahu.

`range_footprints` dan `footprint_rows` menyiapkan footprint untuk profil rentang: volume sisi Bear dan sisi Bull
per baris harga, untuk tiap candle chart di dalam rentang (segment) atau untuk seluruh rentang (session).
Angkanya diambil dari `VP_Values_Bull` dan `VP_Values_Bear` keluaran `Segmented_TPO` (sumber "candle" di tab
Research): volume candle 1 menit dibagi rata ke baris yang dilewatinya, masuk sisi Bull bila candle 1 menit itu
naik dan sisi Bear bila turun. Ini BUKAN volume pembeli dan penjual agresif dari tiap transaksi (aggTrades).

Pengecualian, hanya untuk chart Simulasi: bila `range_profile` atau `range_footprints` diberi `trades` (pembaca
berkas aggTrades, `io/trade_store.TradeDays`) dan berkasnya ada serta cocok dengan candle untuk rentang itu
(`window_trades`), data transaksi diteruskan ke `Segmented_TPO(df_aggTrades=...)`. Saat itu volume per baris harga
berasal dari tiap transaksi, dan sisi Bull dan Bear = pembeli agresif dan penjual agresif (sumber "aggressor" di tab
Research). Hasilnya membawa `source` supaya layar menulis sumber yang benar-benar dipakai. Chart live tidak pernah
memberi `trades`, jadi perilakunya tidak berubah.

`range_zones` menghitung zona imbalance sebuah profil rentang dengan `imbalance_zones` milik tab Research.
"""

from __future__ import annotations

import math
from collections import OrderedDict
from collections.abc import Iterable, Mapping
from typing import Any

import numpy as np
import pandas as pd

from .._1_data_n_research.features._tpo_compute import Generate_Value_Area, Segmented_TPO
from .._1_data_n_research.features.footprint import diagonal_imbalance, imbalance_zones
from .._1_data_n_research.features.price_level import get_row_size

DAY_MS = 86_400_000
DEFAULT_TICKS_PER_ROW = 200
DEFAULT_VA_PERCENT = 70
MAX_DAYS = 31  # paling banyak sekian hari terakhir yang dihitung dan dikirim ke layar
MAX_ROWS_PER_DAY = 800  # baris harga per hari; lebih dari ini hitungan lambat dan gambarnya tidak terbaca
MAX_RANGE_DAYS = 92  # profil rentang paling panjang (sekitar 3 bulan); lebih dari ini hitungan lambat
MAX_FOOTPRINT_CANDLES = 300  # footprint per candle paling banyak untuk sekian candle chart dalam satu rentang
MAX_FOOTPRINT_ROWS = 400  # baris harga per candle footprint; lebih dari ini gambarnya tidak terbaca
DEFAULT_IMBALANCE_RATIO = 3.0  # 300%, sama dengan bawaan Footprint tab Research
BLOCK_SIZE = "30m"
SOURCE_TRADES = "trades"  # volume per harga dari tiap transaksi (aggTrades); Bull dan Bear = sisi agresor
SOURCE_CANDLE = "candle"  # volume per harga dari candle 1 menit; Bull dan Bear = arah candle
SOURCE_MIXED = "mixed"  # gabungan beberapa potong 24 jam yang sumbernya berbeda
TRADE_TOLERANCE = 0.01  # jumlah koin transaksi boleh berbeda paling banyak 1% dari volume candle di rentang yang sama
MAX_ZONES = 400  # zona imbalance paling banyak per profil yang dikirim ke layar
_DEV_FIELDS = ("tpo_poc", "tpo_vah", "tpo_val", "tpo_median", "vp_poc", "vp_vah", "vp_val")
# Garis developing sisi Bull dan Bear (`Segmented_TPO(dev_split=True)`); hanya ada bila diminta.
_DEV_SPLIT_FIELDS = ("vpbull_poc", "vpbull_vah", "vpbull_val", "vpbear_poc", "vpbear_vah", "vpbear_val")
_CACHE_MAX = 400

Row = dict[str, Any]
_DAY_CACHE: OrderedDict[tuple[Any, ...], Row] = OrderedDict()
_CLEAN_CACHE: list[tuple[Any, int, list[Row]]] = []  # (daftar asal, panjangnya, hasil bersih); satu isi saja
_PRICE_FIELDS = ("open", "high", "low", "close", "volume")


class ProfileError(ValueError):
    """Pengaturan profil tidak bisa dipakai (tick per baris terlalu kecil, value area di luar batas)."""


def clear_cache() -> None:
    """Kosongkan cache profil harian (dipakai tes)."""
    _DAY_CACHE.clear()
    _CLEAN_CACHE.clear()


def row_size(symbol: str, ticks_per_row: int) -> int:
    """Tinggi satu baris harga, dalam satuan harga. Sama dengan yang dipakai `Ultra_TPO` (dibulatkan ke bawah).

    Raises:
        ProfileError: Hasilnya di bawah 1. Rumus TPO memakai baris bilangan bulat, jadi baris di bawah 1 satuan
            harga tidak didukung (BTCUSDT: tick dasar 0,1, sehingga tick per baris minimal 10).
    """
    if isinstance(ticks_per_row, bool) or not isinstance(ticks_per_row, int) or ticks_per_row < 1:
        raise ProfileError("Tick per baris harus bilangan bulat minimal 1.")
    base = float(get_row_size(symbol, 1))
    size = int(get_row_size(symbol, ticks_per_row))
    if size < 1:
        need = math.ceil(1.0 / base - 1e-9)
        raise ProfileError(
            f"Tick per baris {ticks_per_row} terlalu kecil untuk {symbol}: satu baris harus minimal 1 satuan harga, "
            f"jadi isi minimal {need}."
        )
    return size


def fit_ticks(symbol: str, ticks_per_row: int, high: float, low: float, max_rows: int = MAX_ROWS_PER_DAY) -> int:
    """Tick per baris yang dipakai supaya rentang harga `low` sampai `high` tidak lebih dari `max_rows` baris.

    Mengembalikan `ticks_per_row` apa adanya bila sudah muat. Bila tidak, kelipatan terkecil dari `ticks_per_row`
    yang muat (200 menjadi 400, 600, dan seterusnya), supaya batas baris tetap jatuh di batas baris yang diminta.

    Raises:
        ProfileError: `ticks_per_row` tidak sah (lihat `row_size`).
    """
    size = row_size(symbol, ticks_per_row)
    spread = max(float(high) - float(low), 0.0)
    if spread / size <= max_rows:
        return ticks_per_row
    times = max(math.ceil(spread / size / max_rows), 2)
    while spread / row_size(symbol, ticks_per_row * times) > max_rows:
        times += 1
    return ticks_per_row * times


def clean_base(rows: Iterable[Mapping[str, Any]]) -> list[Row]:
    """Baris `base.jsonl` yang siap dihitung: angka sah, satu baris per `open_time` (yang TERAKHIR ditulis menang),
    urut waktu. Baris ganda muncul bila proses mati di tengah candle lalu candle itu diproses ulang."""
    unique: dict[int, Row] = {}
    for row in rows:
        try:
            open_time = int(row["open_time"])
            values = [float(row[name]) for name in _PRICE_FIELDS]
        except (KeyError, TypeError, ValueError):
            continue
        if not all(math.isfinite(value) for value in values) or values[1] < values[2] or values[2] <= 0:
            continue
        taker = row.get("taker_buy_base")
        if isinstance(taker, bool) or not isinstance(taker, (int, float)) or not math.isfinite(taker):
            taker = None  # tidak ada angkanya: delta candle itu tidak diketahui, bukan nol
        unique[open_time] = {
            "open_time": open_time,
            **dict(zip(_PRICE_FIELDS, values, strict=True)),
            "taker_buy_base": None if taker is None else float(taker),
            "equity": row.get("equity"),  # hanya diteruskan ke chart; disahkan pembacanya
        }
    return [unique[key] for key in sorted(unique)]


def clean_base_cached(rows: Iterable[Mapping[str, Any]]) -> list[Row]:
    """`clean_base` dengan ingatan satu isi: layar memanggil tiap detik dengan daftar yang SAMA (objek yang sama
    dari cache pembaca file) selama `base.jsonl` belum berubah, jadi pembersihan tidak perlu diulang. Dipakai
    profil harian dan chart timeframe kecil, supaya keduanya membaca candle dasar yang sama persis."""
    if not isinstance(rows, list):
        return clean_base(rows)
    if _CLEAN_CACHE and _CLEAN_CACHE[0][0] is rows and _CLEAN_CACHE[0][1] == len(rows):
        return _CLEAN_CACHE[0][2]
    cleaned = clean_base(rows)
    _CLEAN_CACHE[:] = [(rows, len(rows), cleaned)]
    return cleaned


def window_trades(trades: Any, rows: list[Row], base_ms: int = 60_000) -> pd.DataFrame | None:
    """Data transaksi untuk rentang yang ditempati `rows` (candle dasar urut waktu), atau None bila tidak dipakai.

    `trades` = benda dengan `available(start_ms, end_ms)` dan `frame(start_ms, end_ms)` (lihat
    `io/trade_store.TradeDays`). Data transaksi hanya dipakai bila berkasnya ada untuk seluruh rentang DAN jumlah
    koinnya cocok dengan volume candle di rentang yang sama (selisih paling banyak `TRADE_TOLERANCE`). Berkas yang
    baru terunduh sebagian tidak lolos pemeriksaan ini, jadi profilnya tetap dihitung dari candle.
    """
    if trades is None or not rows:
        return None
    start, end = rows[0]["open_time"], rows[-1]["open_time"] + base_ms
    if not trades.available(start, end):
        return None
    frame = trades.frame(start, end)
    if frame is None or frame.empty:
        return None
    volume = sum(row["volume"] for row in rows)
    if abs(float(frame["quantity"].sum()) - volume) > TRADE_TOLERANCE * max(volume, 1e-9):
        return None
    return frame


def _stamp_ms(value: Any, memo: dict[Any, int]) -> int:
    held = memo.get(value)
    if held is None:
        held = memo[value] = int(pd.Timestamp(value).value // 1_000_000)
    return held


def _detail(segment: Mapping[str, Any]) -> Row:
    """Isi tambahan satu segmen untuk chart Simulasi: garis developing dan aliran volume per blok TPO.

    `dev` = garis developing (`TPO_Developing` milik `Segmented_TPO`, satu baris per candle 1 menit) sebagai larik
    numpy: `time_ms`, `_DEV_FIELDS`, dan `_DEV_SPLIT_FIELDS` bila segmen dihitung dengan `dev_split`. `flow` = volume
    Bear dan Bull tiap baris harga per blok TPO (larik sejajar `row`, `time_ms`, `bear`, `bull`), bahan zona imbalance.
    Larik numpy dipakai supaya cache profil tetap kecil.
    """
    dev: Row | None = None
    frame = segment.get("TPO_Developing")
    if isinstance(frame, pd.DataFrame) and not frame.empty and "datetime" in frame.columns:
        stamps = pd.to_datetime(frame["datetime"]).to_numpy(dtype="datetime64[ms]").astype("int64")
        dev = {"time_ms": stamps}
        for name in (*_DEV_FIELDS, *_DEV_SPLIT_FIELDS):
            if name in frame.columns:
                dev[name] = pd.to_numeric(frame[name], errors="coerce").to_numpy(dtype="float64")
    memo: dict[Any, int] = {}
    index: list[int] = []
    times: list[int] = []
    bears: list[float] = []
    bulls: list[float] = []
    positions = zip(
        segment.get("TPO_Positions", []),
        segment.get("TPO_Positions_Bear_Vol", []),
        segment.get("TPO_Positions_Bull_Vol", []),
        strict=False,
    )
    for row, (stamps_row, bear_row, bull_row) in enumerate(positions):
        for stamp, bear, bull in zip(stamps_row, bear_row, bull_row, strict=False):
            index.append(row)
            times.append(_stamp_ms(stamp, memo))
            bears.append(float(bear))
            bulls.append(float(bull))
    flow = {
        "row": np.asarray(index, dtype="int32"),
        "time_ms": np.asarray(times, dtype="int64"),
        "bear": np.asarray(bears, dtype="float64"),
        "bull": np.asarray(bulls, dtype="float64"),
    }
    return {"dev": dev, "flow": flow}


def _compute_day(
    rows: list[Row],
    symbol: str,
    ticks_per_row: int,
    va_percent: int,
    size: int,
    trades: Any = None,
    detail: bool = False,
    dev_split: bool = False,
) -> Row | None:
    """Profil satu hari lewat `Segmented_TPO`. None bila datanya belum cukup (kurang dari 2 candle dasar).

    Args:
        trades: Sumber data transaksi (lihat `window_trades`). None = selalu dari candle (dipakai chart live).
        detail: True = hasil ditambah `source` (`SOURCE_TRADES` atau `SOURCE_CANDLE`), `dev`, dan `flow` (lihat
            `_detail`). Hanya untuk profil rentang chart Simulasi; isi itu tidak dikirim mentah ke layar.
        dev_split: True = `dev` juga memuat garis developing sisi Bull dan Bear (`_DEV_SPLIT_FIELDS`).
    """
    if len(rows) < 2:
        return None
    high = max(row["high"] for row in rows)
    low = min(row["low"] for row in rows)
    if (high - low) / size > MAX_ROWS_PER_DAY:
        raise ProfileError(
            f"Tick per baris {ticks_per_row} terlalu kecil: satu hari menjadi lebih dari {MAX_ROWS_PER_DAY} baris "
            "harga. Perbesar angkanya."
        )
    frame = pd.DataFrame(rows, columns=["open_time", *_PRICE_FIELDS])  # kolom lain tidak dipakai rumus profil
    frame["datetime"] = pd.to_datetime(frame.pop("open_time"), unit="ms")
    agg = window_trades(trades, rows)
    segments = Segmented_TPO(
        frame, symbol, BLOCK_SIZE, ticks_per_row, va_percent, hours=24, df_aggTrades=agg, dev_split=dev_split
    )
    if not segments:
        return None
    segment = segments[0]  # semua candle ada di satu hari, jadi hasilnya satu segmen
    extra: Row = {}
    if detail:
        extra = {"source": SOURCE_TRADES if agg is not None else SOURCE_CANDLE, **_detail(segment)}
    return {
        **extra,
        "prices": [float(price) for price in segment["Price_Index"]],
        "tpo": [int(count) for count in segment["TPO_Values"]],
        "vp": [round(float(volume), 6) for volume in segment["VP_Values"]],
        "vp_bull": [round(float(volume), 6) for volume in segment["VP_Values_Bull"]],
        "vp_bear": [round(float(volume), 6) for volume in segment["VP_Values_Bear"]],
        "tpo_poc": float(segment["TPO_Poc"]),
        "tpo_vah": float(segment["TPO_Vah"]),
        "tpo_val": float(segment["TPO_Val"]),
        "vp_poc": float(segment["VP_Poc"]),
        "vp_vah": float(segment["VP_Vah"]),
        "vp_val": float(segment["VP_Val"]),
        "high": float(segment["High"]),
        "low": float(segment["Low"]),
    }


def day_profiles(
    rows: Iterable[Mapping[str, Any]],
    *,
    symbol: str,
    ticks_per_row: int = DEFAULT_TICKS_PER_ROW,
    va_percent: int = DEFAULT_VA_PERCENT,
    base_ms: int = 60_000,
    since_ms: int | None = None,
    max_days: int = MAX_DAYS,
) -> list[Row]:
    """Volume Profile dan TPO per hari dari candle dasar, urut dari hari paling lama.

    Args:
        rows: Baris `base.jsonl` (boleh berisi baris ganda dan tidak urut).
        symbol: Simbol, untuk mencari tick dasar (`price_level.get_row_size`).
        ticks_per_row: Tinggi baris harga dalam tick. Makin besar, baris makin tebal dan profil makin kasar.
        va_percent: Persen value area (bawaan 70).
        base_ms: Lama satu candle dasar dalam milidetik, untuk menilai lengkap tidaknya satu hari.
        since_ms: Hari yang berakhir sebelum waktu ini dilewati (mis. waktu candle pertama di chart).
        max_days: Paling banyak sekian hari terakhir.

    Tiap hari berisi: `day_ms` dan `end_ms` (batas hari, UTC), `first_ms` dan `last_ms` (candle dasar pertama dan
    terakhir yang dipakai), `bars`, `partial` (True bila ada candle dasar yang tidak tersedia sampai `last_ms`),
    `developing` (True untuk hari terakhir yang belum selesai), `row_size`, lalu hasil `Segmented_TPO`:
    `prices` (batas ATAS tiap baris; baris mencakup harga di atas `harga - row_size` sampai `harga`), `tpo`, `vp`,
    `vp_bull`, `vp_bear`, dan level `tpo_poc/vah/val`, `vp_poc/vah/val`, `high`, `low`.

    Raises:
        ProfileError: Pengaturan tidak bisa dipakai.
    """
    if isinstance(va_percent, bool) or not isinstance(va_percent, int) or not 1 <= va_percent <= 100:
        raise ProfileError("Value area harus bilangan bulat 1 sampai 100 persen.")
    if base_ms < 1 or max_days < 1:
        raise ProfileError("base_ms dan max_days minimal 1.")
    size = row_size(symbol, ticks_per_row)

    days: dict[int, list[Row]] = {}
    for row in clean_base_cached(rows):
        day_ms = row["open_time"] // DAY_MS * DAY_MS
        if since_ms is not None and day_ms + DAY_MS <= since_ms:
            continue
        days.setdefault(day_ms, []).append(row)
    order = sorted(days)[-max_days:]

    out: list[Row] = []
    for position, day_ms in enumerate(order):
        members = days[day_ms]
        first_ms, last_ms = members[0]["open_time"], members[-1]["open_time"]
        latest = position == len(order) - 1
        end_ms = day_ms + DAY_MS
        finished = last_ms + base_ms >= end_ms
        # Hari terakhir boleh belum selesai; hari sebelumnya mestinya terisi sampai tutup hari.
        until = last_ms if latest else end_ms - base_ms
        expected = (until - day_ms) // base_ms + 1
        key = (
            symbol,
            ticks_per_row,
            va_percent,
            day_ms,
            len(members),
            first_ms,
            last_ms,
            round(sum(row["volume"] for row in members), 6),
            members[-1]["close"],
        )
        body = _DAY_CACHE.get(key)
        if body is None:
            computed = _compute_day(members, symbol, ticks_per_row, va_percent, size)
            if computed is None:
                continue
            body = computed
            _DAY_CACHE[key] = body
            while len(_DAY_CACHE) > _CACHE_MAX:
                _DAY_CACHE.popitem(last=False)
        else:
            _DAY_CACHE.move_to_end(key)
        out.append(
            {
                "day_ms": day_ms,
                "end_ms": end_ms,
                "first_ms": first_ms,
                "last_ms": last_ms,
                "bars": len(members),
                "partial": len(members) < expected,
                "developing": latest and not finished,
                "row_size": size,
                **body,
            }
        )
    return out


def _merge(parts: list[Row], size: int, va_percent: int) -> Row:
    """Gabungkan profil beberapa potong 24 jam: volume dan TPO tiap baris harga dijumlahkan."""
    tpo: dict[int, int] = {}
    vp: dict[int, float] = {}
    bull: dict[int, float] = {}
    bear: dict[int, float] = {}
    for part in parts:
        for index, price in enumerate(part["prices"]):
            key = int(round(price))
            tpo[key] = tpo.get(key, 0) + part["tpo"][index]
            vp[key] = vp.get(key, 0.0) + part["vp"][index]
            bull[key] = bull.get(key, 0.0) + part["vp_bull"][index]
            bear[key] = bear.get(key, 0.0) + part["vp_bear"][index]
    prices = sorted(tpo)
    high = max(part["high"] for part in parts)
    low = min(part["low"] for part in parts)
    middle = (high + low) / 2.0

    def area(values: Mapping[Any, Any]) -> tuple[float, float, float]:
        # Seri: baris yang paling dekat ke tengah rentang, lalu yang lebih rendah (aturan POC `Ultra_TPO`).
        top = max(values.values())
        poc = min((price for price in prices if values[price] == top), key=lambda price: (abs(price - middle), price))
        vah, val = Generate_Value_Area(dict(values), size, va_percent, poc)
        return float(poc), float(vah), float(val)

    tpo_poc, tpo_vah, tpo_val = area(tpo)
    vp_poc, vp_vah, vp_val = area(vp)
    return {
        "prices": [float(price) for price in prices],
        "tpo": [tpo[price] for price in prices],
        "vp": [round(vp[price], 6) for price in prices],
        "vp_bull": [round(bull[price], 6) for price in prices],
        "vp_bear": [round(bear[price], 6) for price in prices],
        "tpo_poc": tpo_poc,
        "tpo_vah": tpo_vah,
        "tpo_val": tpo_val,
        "vp_poc": vp_poc,
        "vp_vah": vp_vah,
        "vp_val": vp_val,
        "high": float(high),
        "low": float(low),
    }


def range_profile(
    rows: Iterable[Mapping[str, Any]],
    *,
    symbol: str,
    start_ms: int,
    end_ms: int,
    ticks_per_row: int = DEFAULT_TICKS_PER_ROW,
    va_percent: int = DEFAULT_VA_PERCENT,
    base_ms: int = 60_000,
    fit_rows: bool = False,
    trades: Any = None,
    dev_split: bool = False,
) -> Row | None:
    """Volume Profile dan TPO untuk rentang waktu bebas `[start_ms, end_ms)`. None bila candle dasarnya kurang dari 2.

    Isi hasilnya sama dengan satu hari dari `day_profiles` (`prices`, `tpo`, `vp`, `vp_bull`, `vp_bear`, level),
    ditambah `first_ms`, `last_ms`, `bars`, `partial` (ada candle dasar yang hilang di dalam rentang), `parts`
    (jumlah potong 24 jam yang digabung; 1 = dihitung sebagai satu segmen seperti profil harian),
    `ticks_per_row` (tick per baris yang DIPAKAI) dan `ticks_asked` (yang diminta).

    Hasilnya juga memuat `source`: `SOURCE_TRADES` (volume dari tiap transaksi), `SOURCE_CANDLE` (dari candle
    dasar), atau `SOURCE_MIXED` (gabungan potong yang sumbernya berbeda). Bila hanya satu potong (`parts` = 1),
    ada juga `dev` dan `flow` (lihat `_detail`); pada gabungan beberapa potong keduanya None.

    Args:
        fit_rows: True = bila rentang ini menjadi lebih dari `MAX_ROWS_PER_DAY` baris harga, tick per baris
            diperbesar otomatis (`fit_ticks`) dan profil tetap dihitung. False (bawaan) = ditolak dengan pesan.
        trades: Sumber data transaksi (lihat `window_trades`); hanya untuk candle dasar 1 menit. None = dari candle.
        dev_split: True = `dev` juga memuat garis developing sisi Bull dan Bear (hitungan tab Research).

    Raises:
        ProfileError: Pengaturan tidak bisa dipakai, rentang terbalik, atau lebih panjang dari `MAX_RANGE_DAYS`.
    """
    if isinstance(va_percent, bool) or not isinstance(va_percent, int) or not 1 <= va_percent <= 100:
        raise ProfileError("Value area harus bilangan bulat 1 sampai 100 persen.")
    if end_ms <= start_ms:
        raise ProfileError("Akhir rentang harus sesudah awalnya.")
    if end_ms - start_ms > MAX_RANGE_DAYS * DAY_MS:
        raise ProfileError(f"Rentang profil paling panjang {MAX_RANGE_DAYS} hari.")
    size = row_size(symbol, ticks_per_row)
    members = [row for row in clean_base_cached(rows) if start_ms <= row["open_time"] < end_ms]
    if len(members) < 2:
        return None
    asked = ticks_per_row
    high = max(row["high"] for row in members)
    low = min(row["low"] for row in members)
    if (high - low) / size > MAX_ROWS_PER_DAY:
        if not fit_rows:
            raise ProfileError(
                f"Tick per baris {ticks_per_row} terlalu kecil: rentang ini menjadi lebih dari {MAX_ROWS_PER_DAY} "
                "baris harga. Perbesar angkanya."
            )
        ticks_per_row = fit_ticks(symbol, ticks_per_row, high, low)
        size = row_size(symbol, ticks_per_row)
    parts: list[Row] = []
    position = 0
    for chunk_start in range(start_ms, end_ms, DAY_MS):
        begin = position  # `members` urut waktu, jadi tiap potong 24 jam adalah irisan yang bersambung
        while position < len(members) and members[position]["open_time"] < chunk_start + DAY_MS:
            position += 1
        chunk = members[begin:position]
        if len(chunk) < 2:
            continue
        # Potongan yang sama (rentang tidak digeser, angka tidak diubah) tidak dihitung ulang.
        # Ada tidaknya berkas transaksi ikut menjadi kunci, supaya hasil dari candle tidak dipakai sesudah berkasnya
        # diunduh (dan sebaliknya). Memeriksa ini tidak membuka berkasnya.
        with_trades = trades is not None and bool(
            trades.available(chunk[0]["open_time"], chunk[-1]["open_time"] + base_ms)
        )
        key = (
            "range",
            dev_split,
            with_trades,
            symbol,
            ticks_per_row,
            va_percent,
            chunk_start,
            len(chunk),
            chunk[0]["open_time"],
            chunk[-1]["open_time"],
            round(sum(row["volume"] for row in chunk), 6),
            chunk[-1]["close"],
        )
        body = _DAY_CACHE.get(key)
        if body is None:
            body = _compute_day(
                chunk, symbol, ticks_per_row, va_percent, size, trades if with_trades else None, detail=True,
                dev_split=dev_split,
            )  # fmt: skip
            if body is None:
                continue
            _DAY_CACHE[key] = body
            while len(_DAY_CACHE) > _CACHE_MAX:
                _DAY_CACHE.popitem(last=False)
        else:
            _DAY_CACHE.move_to_end(key)
        parts.append(body)
    if not parts:
        return None
    if len(parts) == 1:
        body = parts[0]
    else:
        origins = {part["source"] for part in parts}
        body = {
            **_merge(parts, size, va_percent),
            "source": origins.pop() if len(origins) == 1 else SOURCE_MIXED,
            "dev": None,
            "flow": None,
        }
    first_ms, last_ms = members[0]["open_time"], members[-1]["open_time"]
    expected = (last_ms - first_ms) // base_ms + 1
    return {
        "first_ms": first_ms,
        "last_ms": last_ms,
        "bars": len(members),
        "partial": len(members) < expected,
        "developing": False,
        "row_size": size,
        "parts": len(parts),
        "ticks_per_row": ticks_per_row,
        "ticks_asked": asked,
        **body,
    }


def range_zones(body: Mapping[str, Any], ratio: float, end_ms: int) -> list[Row]:
    """Zona imbalance satu profil rentang (hasil `range_profile` yang hanya satu potong).

    Hitungannya milik tab Research (`features/footprint.imbalance_zones`): volume Bear dan Bull tiap baris harga
    dijumlahkan blok demi blok (blok TPO 30 menit), lalu dicek diagonal. Zona dimulai di blok tempat imbalance
    terbentuk dan berakhir di blok tempat imbalance itu hilang, atau di `end_ms` bila tidak pernah hilang.

    Returns:
        Daftar `{"side": "bear" | "bull", "price": batas atas baris, "from_ms", "to_ms"}` urut waktu mulai, paling
        banyak `MAX_ZONES` (yang paling awal). Kosong bila profilnya gabungan beberapa potong.

    Raises:
        ProfileError: Ambang imbalance tidak sah.
    """
    if isinstance(ratio, bool) or not isinstance(ratio, (int, float)) or not math.isfinite(ratio) or ratio < 1:
        raise ProfileError("Ambang imbalance minimal 100 persen.")
    flow = body.get("flow")
    prices = list(body.get("prices") or [])
    if not flow or not prices or not len(flow["row"]):
        return []
    count = len(prices)
    times: list[list[int]] = [[] for _ in range(count)]
    bears: list[list[float]] = [[] for _ in range(count)]
    bulls: list[list[float]] = [[] for _ in range(count)]
    rows = zip(
        flow["row"].tolist(), flow["time_ms"].tolist(), flow["bear"].tolist(), flow["bull"].tolist(), strict=True
    )
    for row, stamp, bear, bull in rows:
        if 0 <= row < count:
            times[row].append(stamp)
            bears[row].append(bear)
            bulls[row].append(bull)
    item = {
        "Price_Index": prices,
        "TPO_Positions": times,
        "TPO_Positions_Bear_Vol": bears,
        "TPO_Positions_Bull_Vol": bulls,
    }
    zones = [
        {"side": side, "price": float(price), "from_ms": int(start), "to_ms": int(stop)}
        for side, price, start, stop in imbalance_zones(item, float(ratio), int(end_ms), convert=int)
        if stop > start
    ]
    zones.sort(key=lambda zone: (zone["from_ms"], zone["price"], zone["side"]))
    return zones[:MAX_ZONES]


def footprint_rows(
    prices: list[float], bull: list[float], bear: list[float], size: int, ratio: float = DEFAULT_IMBALANCE_RATIO
) -> Row:
    """Satu footprint (sisi Bear dan sisi Bull per baris harga) dalam bentuk yang digambar chart live.

    Args:
        prices: Batas ATAS tiap baris, urut naik (`Price_Index` dari `Segmented_TPO`).
        bull, bear: Volume sisi Bull dan sisi Bear tiap baris (`VP_Values_Bull`, `VP_Values_Bear`).
        size: Tinggi baris dalam satuan harga.
        ratio: Ambang imbalance diagonal (3.0 = 300%), dihitung `diagonal_imbalance` (rumus tab Research).

    Hasil: `prices`, `buy` (Bull), `sell` (Bear), `buy_marks` dan `sell_marks` (nomor baris yang imbalance),
    `poc` (baris dengan volume total terbesar), `delta` (jumlah Bull dikurangi jumlah Bear), `row_size`.
    """
    sell_flags, buy_flags = diagonal_imbalance(list(bear), list(bull), ratio)
    totals = [up + down for up, down in zip(bull, bear, strict=True)]
    return {
        "row_size": size,
        "prices": [float(price) for price in prices],
        "buy": [round(float(value), 6) for value in bull],
        "sell": [round(float(value), 6) for value in bear],
        "buy_marks": [index for index, flag in enumerate(buy_flags) if flag],
        "sell_marks": [index for index, flag in enumerate(sell_flags) if flag],
        "poc": float(prices[totals.index(max(totals))]) if totals else None,
        "delta": round(float(sum(bull) - sum(bear)), 6),
    }


def range_footprints(
    rows: Iterable[Mapping[str, Any]],
    *,
    symbol: str,
    times_ms: Iterable[int],
    chart_ms: int,
    ticks_per_row: int = DEFAULT_TICKS_PER_ROW,
    ratio: float = DEFAULT_IMBALANCE_RATIO,
    va_percent: int = DEFAULT_VA_PERCENT,
    trades: Any = None,
) -> tuple[list[Row], int]:
    """Footprint per candle chart (footprint segment) untuk candle yang waktu bukanya ada di `times_ms`.

    Tiap candle chart dihitung `Segmented_TPO` sebagai satu segmen selebar `chart_ms`, cara yang sama dengan
    "Show Segment" Footprint di tab Research. Lihat docstring modul untuk arti sisi Bull dan Bear.

    Args:
        rows: Candle dasar 1 menit.
        times_ms: Waktu buka candle chart yang dihitung (urut atau tidak; harus berjarak kelipatan `chart_ms`).
        chart_ms: Lama satu candle chart dalam milidetik.
        ticks_per_row: Tinggi baris footprint dalam tick.
        ratio: Ambang imbalance diagonal (3.0 = 300%).
        trades: Sumber data transaksi (lihat `window_trades`). Bila tersedia untuk seluruh rentang, Bull dan Bear
            tiap sel = pembeli agresif dan penjual agresif; bila tidak, arah candle 1 menit.

    Returns:
        `(daftar footprint, jumlah candle yang dilewati)`. Tiap footprint = hasil `footprint_rows` ditambah
        `time_ms` dan `source` (`SOURCE_TRADES` atau `SOURCE_CANDLE`). Candle dilewati bila menjadi lebih dari
        `MAX_FOOTPRINT_ROWS` baris harga.

    Raises:
        ProfileError: Pengaturan tidak sah, atau candle yang diminta lebih dari `MAX_FOOTPRINT_CANDLES`.
    """
    if isinstance(ratio, bool) or not isinstance(ratio, (int, float)) or not math.isfinite(ratio) or ratio < 1:
        raise ProfileError("Ambang imbalance minimal 100 persen.")
    if chart_ms < 60_000:
        raise ProfileError("chart_ms minimal satu menit.")
    size = row_size(symbol, ticks_per_row)
    wanted = sorted({int(time) for time in times_ms})
    if not wanted:
        return [], 0
    if len(wanted) > MAX_FOOTPRINT_CANDLES:
        raise ProfileError(
            f"Footprint per candle hanya untuk rentang sampai {MAX_FOOTPRINT_CANDLES} candle "
            f"(rentang ini {len(wanted)} candle). Perkecil rentang atau perbesar timeframe."
        )
    members = [row for row in clean_base_cached(rows) if wanted[0] <= row["open_time"] < wanted[-1] + chart_ms]
    known = set(wanted)
    # `Segmented_TPO` memotong segmen mulai dari baris pertama, jadi baris pertama harus tepat di awal sebuah candle.
    while members and members[0]["open_time"] not in known:
        members.pop(0)
    if len(members) < 2:
        return [], 0
    frame = pd.DataFrame(members, columns=["open_time", *_PRICE_FIELDS])
    frame["datetime"] = pd.to_datetime(frame.pop("open_time"), unit="ms")
    agg = window_trades(trades, members)
    source = SOURCE_TRADES if agg is not None else SOURCE_CANDLE
    segments = Segmented_TPO(
        frame, symbol, BLOCK_SIZE, ticks_per_row, va_percent, minutes=chart_ms / 60_000, df_aggTrades=agg
    )
    out: list[Row] = []
    skipped = 0
    for segment in segments:
        time_ms = int(pd.Timestamp(segment["Anchor_Time"]).value // 1_000_000)
        prices = segment["Price_Index"]
        if time_ms not in known or not len(prices):
            continue
        if len(prices) > MAX_FOOTPRINT_ROWS:
            skipped += 1
            continue
        body = footprint_rows(prices, segment["VP_Values_Bull"], segment["VP_Values_Bear"], size, float(ratio))
        out.append({"time_ms": time_ms, "source": source, **body})
    return out, skipped


__all__ = [
    "DAY_MS",
    "DEFAULT_IMBALANCE_RATIO",
    "DEFAULT_TICKS_PER_ROW",
    "DEFAULT_VA_PERCENT",
    "MAX_DAYS",
    "MAX_FOOTPRINT_CANDLES",
    "MAX_FOOTPRINT_ROWS",
    "MAX_RANGE_DAYS",
    "MAX_ROWS_PER_DAY",
    "MAX_ZONES",
    "SOURCE_CANDLE",
    "SOURCE_MIXED",
    "SOURCE_TRADES",
    "TRADE_TOLERANCE",
    "ProfileError",
    "clean_base",
    "clear_cache",
    "day_profiles",
    "fit_ticks",
    "footprint_rows",
    "range_footprints",
    "range_profile",
    "range_zones",
    "row_size",
    "window_trades",
]
