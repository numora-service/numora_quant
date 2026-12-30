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
"""

from __future__ import annotations

import math
from collections import OrderedDict
from collections.abc import Iterable, Mapping
from typing import Any

import pandas as pd

from .._1_data_n_research.features._tpo_compute import Generate_Value_Area, Segmented_TPO
from .._1_data_n_research.features.price_level import get_row_size

DAY_MS = 86_400_000
DEFAULT_TICKS_PER_ROW = 200
DEFAULT_VA_PERCENT = 70
MAX_DAYS = 31  # paling banyak sekian hari terakhir yang dihitung dan dikirim ke layar
MAX_ROWS_PER_DAY = 800  # baris harga per hari; lebih dari ini hitungan lambat dan gambarnya tidak terbaca
MAX_RANGE_DAYS = 31  # profil rentang paling panjang; lebih dari ini hitungan lambat
BLOCK_SIZE = "30m"
_CACHE_MAX = 96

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


def _compute_day(rows: list[Row], symbol: str, ticks_per_row: int, va_percent: int, size: int) -> Row | None:
    """Profil satu hari lewat `Segmented_TPO`. None bila datanya belum cukup (kurang dari 2 candle dasar)."""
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
    segments = Segmented_TPO(frame, symbol, BLOCK_SIZE, ticks_per_row, va_percent, hours=24)
    if not segments:
        return None
    segment = segments[0]  # semua candle ada di satu hari, jadi hasilnya satu segmen
    return {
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
) -> Row | None:
    """Volume Profile dan TPO untuk rentang waktu bebas `[start_ms, end_ms)`. None bila candle dasarnya kurang dari 2.

    Isi hasilnya sama dengan satu hari dari `day_profiles` (`prices`, `tpo`, `vp`, `vp_bull`, `vp_bear`, level),
    ditambah `first_ms`, `last_ms`, `bars`, `partial` (ada candle dasar yang hilang di dalam rentang), dan `parts`
    (jumlah potong 24 jam yang digabung; 1 = dihitung sebagai satu segmen seperti profil harian).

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
    parts: list[Row] = []
    for chunk_start in range(start_ms, end_ms, DAY_MS):
        chunk = [row for row in members if chunk_start <= row["open_time"] < chunk_start + DAY_MS]
        body = _compute_day(chunk, symbol, ticks_per_row, va_percent, size)
        if body is not None:
            parts.append(body)
    if not parts:
        return None
    body = parts[0] if len(parts) == 1 else _merge(parts, size, va_percent)
    if (body["high"] - body["low"]) / size > MAX_ROWS_PER_DAY:
        raise ProfileError(
            f"Tick per baris {ticks_per_row} terlalu kecil: rentang ini menjadi lebih dari {MAX_ROWS_PER_DAY} baris "
            "harga. Perbesar angkanya."
        )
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
        **body,
    }


__all__ = [
    "DAY_MS",
    "DEFAULT_TICKS_PER_ROW",
    "DEFAULT_VA_PERCENT",
    "MAX_DAYS",
    "MAX_RANGE_DAYS",
    "MAX_ROWS_PER_DAY",
    "ProfileError",
    "clean_base",
    "clear_cache",
    "day_profiles",
    "range_profile",
    "row_size",
]
