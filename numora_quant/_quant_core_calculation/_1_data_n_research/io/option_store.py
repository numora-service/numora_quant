"""Riwayat gamma exposure (GEX) dari arsip opsi Binance Vision "EOHSummary". Tanpa API key.

Sumber, diperiksa 31 Desember 2026:
https://data.binance.vision/?prefix=data/option/daily/EOHSummary/BTCUSDT/
Satu ZIP per hari UTC berisi satu baris per kontrak opsi per jam (harga mark, IV, delta, gamma, open interest).
Arsip BTCUSDT HANYA mencakup 18 Mei 2023 sampai 23 Oktober 2023 (147 berkas; 8 sampai 18 dan 25 September 2023
tidak ada). Sesudah itu Binance tidak menerbitkan arsip ini lagi, dan REST opsi (`/eapi/v1/mark`,
`/eapi/v1/openInterest`) hanya memberi keadaan saat ini, bukan riwayat.

Yang diukur dari berkas asli (bukan dari dokumentasi, karena arsip ini tidak punya kamus kolom):
- `openinterest_usdt / openinterest_contracts` sama untuk semua kontrak pada jam yang sama, dan nilainya harga
  BTC. Jadi satu kontrak = 1 BTC, dan hasil bagi itu dipakai sebagai harga acuan (`spot`).
- Harga acuan baris `hour = h` paling cocok dengan harga futures pada jam `h + 1` (selisih 4 sampai 8 bps di tiga
  hari contoh), jadi tiap baris adalah potret di AKHIR jam itu. `time` di sini = saat potret diambil.

Rumus (konvensi umum, lihat docs/DATA_GAMMA_EXPOSURE.md):
    GEX kontrak = gamma x open interest x 1 BTC x spot^2 x 0,01
yaitu perubahan delta (dalam USDT) semua kontrak itu bila harga bergerak 1%. Net GEX = GEX call dikurangi GEX put.
Tanda itu KONVENSI (anggapan dealer memegang call dan menjual put), bukan posisi dealer yang teramati.
"""

from __future__ import annotations

import io
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ..._3_backtest_n_optimizing.holdout import HoldoutPermit, utc_ms
from .base import DataSourceError
from .binance_vision import VISION_BASE
from .kline_store import _write_atomic, kline_folder
from .metrics_store import DAY_MS, TIME, _days, _stem, fetch_csv

HOUR_MS = 3_600_000
ARCHIVE_START_MS = utc_ms(2023, 5, 18)  # berkas pertama BTCUSDT
ARCHIVE_END_MS = utc_ms(2023, 10, 24)  # sehari sesudah berkas terakhir (2023-10-23)
CONTRACT_UNIT = 1.0  # BTC per kontrak, diukur dari arsip (lihat docstring modul)
MOVE = 0.01  # GEX dinyatakan untuk gerak harga 1%
EXPIRY_HOUR_MS = 8 * HOUR_MS  # kontrak berakhir 08.00 UTC pada tanggal kedaluwarsanya
CONTRACT_COLUMNS = (
    TIME,
    "contract",
    "expiry",
    "side",
    "strike",
    "mark_price",
    "mark_iv",
    "delta",
    "gamma",
    "open_interest",
    "open_interest_usdt",
)
NET, TOTAL, CALL_WALL, PUT_WALL = "net_gex", "total_gex", "call_wall", "put_wall"
GEX_VALUES = ("spot", "call_gex", "put_gex", NET, TOTAL, CALL_WALL, PUT_WALL, "call_oi", "put_oi", "contracts")
GEX_COLUMNS = (TIME, *GEX_VALUES)
_CSV = (
    "date,hour,symbol,underlying,type,strike,open,high,low,close,volume_contracts,volume_usdt,best_bid_price,"
    "best_ask_price,best_bid_qty,best_ask_qty,best_buy_iv,best_sell_iv,mark_price,mark_iv,delta,gamma,vega,theta,"
    "openinterest_contracts,openinterest_usdt"
).split(",")
_NUMBERS = {
    "mark_price": "mark_price",
    "mark_iv": "mark_iv",
    "delta": "delta",
    "gamma": "gamma",
    "open_interest": "openinterest_contracts",
    "open_interest_usdt": "openinterest_usdt",
}


def option_folder(data_dir: Path | str, symbol: str, kind: str) -> Path:
    """Folder Parquet opsi: `<data_dir>/<SIMBOL>/option/<kind>`; `kind` = `eoh` (kontrak) atau `gex_1h`."""
    return kline_folder(data_dir, symbol, "option", kind)


def _empty(columns: tuple[str, ...]) -> pd.DataFrame:
    frame = pd.DataFrame({name: pd.Series(dtype=float) for name in columns})
    return frame.astype({TIME: "int64"})


def parse_eoh(content: bytes, symbol: str, day_ms: int) -> pd.DataFrame:
    """Ubah CSV satu hari menjadi tabel kontrak `CONTRACT_COLUMNS`, urut waktu lalu nama kontrak.

    `time` = akhir jam baris itu (awal hari + (hour + 1) jam), yaitu saat potret diambil. Angka kosong tetap
    kosong (NaN). Baris ganda (jam dan kontrak sama) dibuang, yang terakhir dipakai.

    Raises:
        DataSourceError: Kolom tidak sesuai, underlying atau tanggal lain, jam di luar 0 sampai 23, atau nama
            kontrak yang tidak bisa diurai.
    """
    raw = pd.read_csv(io.BytesIO(content), dtype={"symbol": str, "type": str, "strike": str, "date": str})
    label = _stem(day_ms)
    if list(raw.columns) != _CSV:
        raise DataSourceError(f"Kolom arsip opsi {label} berubah: {list(raw.columns)}")
    if not raw["underlying"].astype(str).eq(symbol.upper()).all() or not raw["date"].eq(label).all():
        raise DataSourceError(f"Arsip opsi {label} memuat underlying atau tanggal lain.")
    hours = pd.to_numeric(raw["hour"], errors="coerce")
    if hours.isna().any() or not hours.between(0, 23).all() or (hours % 1 != 0).any():
        raise DataSourceError(f"Jam di arsip opsi {label} di luar 0 sampai 23.")
    parts = raw["symbol"].str.split("-", expand=True)
    if parts.shape[1] != 4 or not raw["type"].isin(["C", "P"]).all() or not parts[3].eq(raw["type"]).all():
        raise DataSourceError(f"Nama kontrak di arsip opsi {label} tidak bisa diurai.")
    strikes = pd.to_numeric(parts[2], errors="coerce")
    if strikes.isna().any() or (strikes <= 0).any():
        raise DataSourceError(f"Strike di arsip opsi {label} tidak terbaca.")
    frame = pd.DataFrame(
        {
            TIME: (day_ms + (hours.astype("int64") + 1) * HOUR_MS).astype("int64"),
            "contract": raw["symbol"],
            "expiry": parts[1],
            "side": raw["type"],
            "strike": strikes.astype(float),
        }
    )
    for name, source in _NUMBERS.items():
        values = pd.to_numeric(raw[source], errors="coerce").astype(float)
        frame[name] = values.where(np.isfinite(values))
    frame = frame.drop_duplicates([TIME, "contract"], keep="last").sort_values([TIME, "contract"])
    return frame.reset_index(drop=True)


def gex_table(contracts: pd.DataFrame) -> pd.DataFrame:
    """Ringkas tabel kontrak menjadi satu baris per potret (`GEX_COLUMNS`).

    Hanya kontrak dengan open interest positif dan gamma positif yang dihitung. `spot` = median
    `open_interest_usdt / open_interest`. Potret tanpa satu pun kontrak seperti itu tidak punya baris.

    Kontrak yang pada saat potret sudah berakhir (potret pada atau sesudah 08.00 UTC tanggal kedaluwarsanya)
    dibuang: arsip kadang masih mencatatnya dengan gamma yang sangat besar, dan di arsip BTCUSDT 42 baris seperti
    itu membuat lonjakan sampai 120 juta USDT di 21 potret, padahal posisinya sudah tidak ada.

    Kolom: `call_gex`, `put_gex` (USDT per gerak 1%, keduanya positif), `net_gex` = call dikurangi put,
    `total_gex` = call ditambah put, `call_wall` dan `put_wall` = strike dengan GEX call dan GEX put terbesar,
    `call_oi` dan `put_oi` (kontrak), `contracts` (jumlah kontrak yang dihitung).
    """
    live = contracts[(contracts["open_interest"] > 0) & (contracts["gamma"] > 0)].copy()
    live = live[live["open_interest_usdt"] > 0]
    expiry = pd.to_datetime("20" + live["expiry"], format="%Y%m%d")
    expiry_ms = (expiry - pd.Timestamp(0)) // pd.Timedelta(milliseconds=1) + EXPIRY_HOUR_MS
    live = live[expiry_ms > live[TIME]]
    if live.empty:
        return _empty(GEX_COLUMNS)
    live["implied"] = live["open_interest_usdt"] / live["open_interest"]
    live["spot"] = live.groupby(TIME)["implied"].transform("median")
    live["gex"] = live["gamma"] * live["open_interest"] * CONTRACT_UNIT * live["spot"] ** 2 * MOVE
    calls, puts = live[live["side"] == "C"], live[live["side"] == "P"]
    out = pd.DataFrame({"spot": live.groupby(TIME)["spot"].first()})
    out["call_gex"] = calls.groupby(TIME)["gex"].sum()
    out["put_gex"] = puts.groupby(TIME)["gex"].sum()
    out[["call_gex", "put_gex"]] = out[["call_gex", "put_gex"]].fillna(0.0)
    out[NET] = out["call_gex"] - out["put_gex"]
    out[TOTAL] = out["call_gex"] + out["put_gex"]
    for name, side in ((CALL_WALL, calls), (PUT_WALL, puts)):
        by_strike = side.groupby([TIME, "strike"])["gex"].sum()
        out[name] = by_strike.groupby(level=0).idxmax().map(lambda key: key[1]) if len(by_strike) else np.nan
    out["call_oi"] = calls.groupby(TIME)["open_interest"].sum()
    out["put_oi"] = puts.groupby(TIME)["open_interest"].sum()
    out[["call_oi", "put_oi"]] = out[["call_oi", "put_oi"]].fillna(0.0)
    out["contracts"] = live.groupby(TIME).size().astype(float)
    frame = out.reset_index().astype({TIME: "int64"})
    return frame[list(GEX_COLUMNS)].astype({name: float for name in GEX_VALUES})


def fetch_day(symbol: str, day_ms: int, session: Any = None, sleep: Callable[[float], None] = time.sleep) -> Any:
    """Unduh dan periksa satu hari. Mengembalikan tabel kontrak, atau None bila arsip hari itu tidak ada."""
    name = f"{symbol.upper()}-EOHSummary-{_stem(day_ms)}"
    content = fetch_csv(f"{VISION_BASE}/option/daily/EOHSummary/{symbol.upper()}/{name}.zip", session, sleep)
    return None if content is None else parse_eoh(content, symbol, day_ms)


def sync_gex(
    data_dir: Path | str,
    symbol: str,
    start_ms: int,
    end_ms: int,
    *,
    permit: HoldoutPermit | None = None,
    refresh: bool = False,
    session: Any = None,
    sleep: Callable[[float], None] = time.sleep,
    workers: int = 4,
    progress: Callable[[int, int], None] | None = None,
) -> dict[str, Any]:
    """Unduh hari UTC di `[start_ms, end_ms)`: tabel kontrak ke `option/eoh/`, GEX per jam ke `option/gex_1h/`.

    Hari yang kedua berkasnya sudah ada dilewati kecuali `refresh`.

    Returns:
        `written` dan `skipped` (jumlah hari), `hours` (potret GEX yang ditulis), `missing` (tanggal tanpa arsip).

    Raises:
        HoldoutError: Rentang menyentuh holdout tanpa izin tercatat. Diperiksa sebelum unduhan apa pun.
    """
    days = _days(symbol, start_ms, end_ms, permit)
    if not 1 <= workers <= 8:
        raise ValueError("Jumlah unduhan bersamaan harus 1 sampai 8.")
    raw_folder, gex_folder = option_folder(data_dir, symbol, "eoh"), option_folder(data_dir, symbol, "gex_1h")
    todo = [
        day
        for day in days
        if refresh
        or not (raw_folder / f"{_stem(day)}.parquet").exists()
        or not (gex_folder / f"{_stem(day)}.parquet").exists()
    ]
    report: dict[str, Any] = {"written": 0, "skipped": len(days) - len(todo), "hours": 0, "missing": []}
    raw_folder.mkdir(parents=True, exist_ok=True)
    gex_folder.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        frames = pool.map(lambda day: fetch_day(symbol, day, session, sleep), todo)
        for done, (day, frame) in enumerate(zip(todo, frames, strict=True), start=1):
            if frame is None or frame.empty:
                report["missing"].append(_stem(day))
            else:
                table = gex_table(frame)
                _write_atomic(frame, raw_folder / f"{_stem(day)}.parquet")
                _write_atomic(table, gex_folder / f"{_stem(day)}.parquet")
                report["written"] += 1
                report["hours"] += len(table)
            if progress is not None:
                progress(done, len(todo))
    return report


def _read(
    data_dir: Path | str,
    symbol: str,
    kind: str,
    columns: tuple[str, ...],
    start_ms: int,
    end_ms: int,
    permit: HoldoutPermit | None,
) -> pd.DataFrame:
    folder = option_folder(data_dir, symbol, kind)
    pieces = []
    # Potret jam terakhir sebuah hari bercap 00.00 hari berikutnya, jadi berkas sehari sebelum `start_ms` ikut
    # dibuka; barisnya tetap disaring ke `[start_ms, end_ms)`.
    for day in [start_ms - DAY_MS, *_days(symbol, start_ms, end_ms, permit)]:
        path = folder / f"{_stem(day)}.parquet"
        if day >= 0 and path.exists():
            pieces.append(pd.read_parquet(path, columns=list(columns)))
    if not pieces:
        return _empty(columns)
    frame = pd.concat(pieces, ignore_index=True)
    return frame[frame[TIME].between(start_ms, end_ms - 1)].reset_index(drop=True)


def read_gex(
    data_dir: Path | str, symbol: str, start_ms: int, end_ms: int, *, permit: HoldoutPermit | None = None
) -> pd.DataFrame:
    """Baca GEX per jam dengan `start_ms <= time < end_ms` (batas 00.00 UTC). Hari tanpa berkas dilewati.

    Raises:
        HoldoutError: Rentang menyentuh holdout tanpa izin tercatat. Diperiksa sebelum berkas apa pun dibuka.
    """
    frame = _read(data_dir, symbol, "gex_1h", GEX_COLUMNS, start_ms, end_ms, permit)
    if not frame[TIME].is_monotonic_increasing or not frame[TIME].is_unique:
        raise ValueError("Waktu GEX di store tidak naik atau ganda. Unduh ulang dengan --refresh.")
    return frame


def read_contracts(
    data_dir: Path | str, symbol: str, start_ms: int, end_ms: int, *, permit: HoldoutPermit | None = None
) -> pd.DataFrame:
    """Baca tabel kontrak (satu baris per kontrak per jam) dengan `start_ms <= time < end_ms`, untuk dipelajari."""
    return _read(data_dir, symbol, "eoh", CONTRACT_COLUMNS, start_ms, end_ms, permit)


def gex_summary(frame: pd.DataFrame) -> dict[str, Any]:
    """Deskripsi GEX per jam yang ada. Hanya deskripsi data, bukan sinyal dan bukan hasil strategi."""
    if frame.empty:
        return {"potret": 0}
    stamps = frame[TIME].to_numpy(dtype="int64")
    net, total = frame[NET].to_numpy(dtype=float), frame[TOTAL].to_numpy(dtype=float)
    span = int((stamps[-1] - stamps[0]) // HOUR_MS) + 1
    return {
        "potret": int(len(frame)),
        "pertama_utc": str(pd.Timestamp(int(stamps[0]), unit="ms")),
        "terakhir_utc": str(pd.Timestamp(int(stamps[-1]), unit="ms")),
        "jam_tanpa_potret_di_tengah": int(span - len(frame)),
        "net_gex_median_usdt": float(np.median(net)),
        "net_gex_terendah_usdt": float(net.min()),
        "net_gex_tertinggi_usdt": float(net.max()),
        "bagian_jam_net_positif": float((net > 0).mean()),
        "total_gex_median_usdt": float(np.median(total)),
        "kontrak_median": float(np.median(frame["contracts"].to_numpy(dtype=float))),
    }
