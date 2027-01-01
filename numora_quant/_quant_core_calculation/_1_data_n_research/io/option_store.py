"""Riwayat gamma exposure (GEX) dari arsip opsi Binance Vision "EOHSummary". Tanpa API key.

Sumber, diperiksa 31 Desember 2026:
https://data.binance.vision/?prefix=data/option/daily/EOHSummary/BTCUSDT/
Satu ZIP per hari UTC berisi satu baris per kontrak opsi per jam (harga mark, IV, delta, gamma, open interest).
Arsip BTCUSDT HANYA mencakup 18 Mei 2023 sampai 23 Oktober 2023 (147 berkas; 8 sampai 18 dan 25 September 2023
tidak ada). Sesudah itu Binance tidak menerbitkan arsip ini lagi, dan REST opsi (`/eapi/v1/mark`,
`/eapi/v1/openInterest`) hanya memberi keadaan saat ini, bukan riwayat. Karena itu riwayat sesudah 2023 hanya
bisa dikumpulkan maju: `collect_snapshot` mengambil satu potret keadaan saat ini dan menambahkannya ke store yang
sama (lihat bagian "Potret maju" di bawah).

Yang diukur dari berkas asli (bukan dari dokumentasi, karena arsip ini tidak punya kamus kolom):
- `openinterest_usdt / openinterest_contracts` sama untuk semua kontrak pada jam yang sama, dan nilainya harga
  BTC. Jadi satu kontrak = 1 BTC, dan hasil bagi itu dipakai sebagai harga acuan (`spot`).
- Harga acuan baris `hour = h` paling cocok dengan harga futures pada jam `h + 1` (selisih 4 sampai 8 bps di tiga
  hari contoh), jadi tiap baris adalah potret di AKHIR jam itu. `time` di sini = saat potret diambil.

Rumus (konvensi umum, lihat docs/DATA_GAMMA_EXPOSURE.md):
    GEX kontrak = gamma x open interest x 1 BTC x spot^2 x 0,01
yaitu perubahan delta (dalam USDT) semua kontrak itu bila harga bergerak 1%. Net GEX = GEX call dikurangi GEX put.
Tanda itu KONVENSI (anggapan dealer memegang call dan menjual put), bukan posisi dealer yang teramati.

Wall = strike dengan open interest terbesar (call dan put terpisah, semua kedaluwarsa dijumlah per strike). Wall
menurut GEX terbesar DIBUANG: di arsip ini call wall dan put wall menurut GEX jatuh di strike yang sama pada 53,8%
potret (strike terdekat dengan harga), jadi garisnya hanya mengikuti harga. Menurut open interest angka itu 15,9%.

Potret maju (REST publik `https://eapi.binance.com`, tanpa API key, diperiksa 31 Desember 2026 terhadap dokumentasi
https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-options/api/rest-api/market-data
dan terhadap jawaban asli dari jaringan pemilik):
- `GET /eapi/v1/exchangeInfo` (bobot 1): `optionSymbols[]` dengan `symbol`, `underlying`, `unit`, `expiryDate`.
- `GET /eapi/v1/mark` (bobot 5): semua kontrak, `markPrice`, `markIV`, `delta`, `gamma` (teks). Tanpa cap waktu.
- `GET /eapi/v1/openInterest?underlyingAsset=BTC&expiration=YYMMDD` (bobot 0): `sumOpenInterest`,
  `sumOpenInterestUsd`, `timestamp` (teks, dibulatkan ke 5 menit). Satu panggilan per tanggal kedaluwarsa.
Batas `REQUEST_WEIGHT` yang dilaporkan `exchangeInfo` 400 per menit; satu potret memakai bobot 6.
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
from .base import DataSourceError, RateLimitError
from .binance_client import RegionBlockedError
from .binance_vision import VISION_BASE, _get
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
NET, TOTAL, CALL_WALL, PUT_WALL = "net_gex", "total_gex", "call_oi_wall", "put_oi_wall"
OPTION_REST = "https://eapi.binance.com"
GEX_VALUES = ("spot", "call_gex", "put_gex", NET, TOTAL, CALL_WALL, PUT_WALL, "call_oi", "put_oi", "contracts")
GEX_COLUMNS = (TIME, *GEX_VALUES)
STRIKE_COLUMNS = (TIME, "strike", "spot", "call_gex", "put_gex", NET)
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


def _live(contracts: pd.DataFrame) -> pd.DataFrame:
    """Kontrak yang dihitung, dengan kolom `spot` dan `gex` (USDT per gerak 1%, positif). Aturan: lihat `gex_table`."""
    live = contracts[(contracts["open_interest"] > 0) & (contracts["gamma"] > 0)].copy()
    live = live[live["open_interest_usdt"] > 0]
    if not live.empty:  # tabel kosong tidak punya kolom teks `expiry` yang bisa diurai
        expiry = pd.to_datetime("20" + live["expiry"], format="%Y%m%d")
        expiry_ms = (expiry - pd.Timestamp(0)) // pd.Timedelta(milliseconds=1) + EXPIRY_HOUR_MS
        live = live[expiry_ms > live[TIME]]
    if live.empty:
        return live.assign(spot=np.nan, gex=np.nan)
    live["implied"] = live["open_interest_usdt"] / live["open_interest"]
    live["spot"] = live.groupby(TIME)["implied"].transform("median")
    live["gex"] = live["gamma"] * live["open_interest"] * CONTRACT_UNIT * live["spot"] ** 2 * MOVE
    return live


def strike_table(contracts: pd.DataFrame) -> pd.DataFrame:
    """GEX per strike per potret (`STRIKE_COLUMNS`): bahan profil "gamma per strike".

    Kontrak yang dihitung dan rumusnya sama dengan `gex_table`; bedanya di sini GEX dijumlah per strike (semua
    kedaluwarsa digabung), bukan per potret. Jadi jumlah `net_gex` semua strike satu potret = `net_gex` potret itu
    di `gex_table`.

    Kolom: `time`, `strike`, `spot`, `call_gex` dan `put_gex` (USDT per gerak 1%, keduanya positif), `net_gex` =
    call dikurangi put. Urut menurut `time` lalu `strike`. Tanda `net_gex` KONVENSI, sama seperti di `gex_table`.
    """
    live = _live(contracts)
    if live.empty:
        return _empty(STRIKE_COLUMNS)
    live["call_gex"] = live["gex"].where(live["side"] == "C", 0.0)
    live["put_gex"] = live["gex"].where(live["side"] == "P", 0.0)
    out = live.groupby([TIME, "strike"], as_index=False).agg(
        spot=("spot", "first"), call_gex=("call_gex", "sum"), put_gex=("put_gex", "sum")
    )
    out[NET] = out["call_gex"] - out["put_gex"]
    out = out.sort_values([TIME, "strike"], kind="stable").reset_index(drop=True)
    return out[list(STRIKE_COLUMNS)].astype({TIME: "int64", **{name: float for name in STRIKE_COLUMNS[1:]}})


def gex_table(contracts: pd.DataFrame) -> pd.DataFrame:
    """Ringkas tabel kontrak menjadi satu baris per potret (`GEX_COLUMNS`).

    Hanya kontrak dengan open interest positif dan gamma positif yang dihitung. `spot` = median
    `open_interest_usdt / open_interest`. Potret tanpa satu pun kontrak seperti itu tidak punya baris.

    Kontrak yang pada saat potret sudah berakhir (potret pada atau sesudah 08.00 UTC tanggal kedaluwarsanya)
    dibuang: arsip kadang masih mencatatnya dengan gamma yang sangat besar, dan di arsip BTCUSDT 42 baris seperti
    itu membuat lonjakan sampai 120 juta USDT di 21 potret, padahal posisinya sudah tidak ada.

    Kolom: `call_gex`, `put_gex` (USDT per gerak 1%, keduanya positif), `net_gex` = call dikurangi put,
    `total_gex` = call ditambah put, `call_oi_wall` dan `put_oi_wall` = strike dengan open interest call dan put
    terbesar (semua kedaluwarsa dijumlah per strike), `call_oi` dan `put_oi` (kontrak), `contracts` (jumlah kontrak
    yang dihitung).
    """
    live = _live(contracts)
    if live.empty:
        return _empty(GEX_COLUMNS)
    calls, puts = live[live["side"] == "C"], live[live["side"] == "P"]
    out = pd.DataFrame({"spot": live.groupby(TIME)["spot"].first()})
    out["call_gex"] = calls.groupby(TIME)["gex"].sum()
    out["put_gex"] = puts.groupby(TIME)["gex"].sum()
    out[["call_gex", "put_gex"]] = out[["call_gex", "put_gex"]].fillna(0.0)
    out[NET] = out["call_gex"] - out["put_gex"]
    out[TOTAL] = out["call_gex"] + out["put_gex"]
    for name, side in ((CALL_WALL, calls), (PUT_WALL, puts)):
        by_strike = side.groupby([TIME, "strike"])["open_interest"].sum()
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

    Hari yang kedua berkasnya sudah ada dilewati kecuali `refresh`. Bila tabel kontrak sudah ada tetapi berkas
    GEX hilang atau dibuat versi lama (kolomnya lain), GEX dihitung ulang dari tabel kontrak tanpa mengunduh.

    Returns:
        `written`, `rebuilt`, dan `skipped` (jumlah hari), `hours` (potret GEX yang ditulis), `missing` (tanggal
        tanpa arsip).

    Raises:
        HoldoutError: Rentang menyentuh holdout tanpa izin tercatat. Diperiksa sebelum unduhan apa pun.
    """
    days = _days(symbol, start_ms, end_ms, permit)
    if not 1 <= workers <= 8:
        raise ValueError("Jumlah unduhan bersamaan harus 1 sampai 8.")
    raw_folder, gex_folder = option_folder(data_dir, symbol, "eoh"), option_folder(data_dir, symbol, "gex_1h")
    raw_folder.mkdir(parents=True, exist_ok=True)
    gex_folder.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = {"written": 0, "rebuilt": 0, "skipped": 0, "hours": 0, "missing": []}
    todo = []
    for day in days:
        raw_path, gex_path = raw_folder / f"{_stem(day)}.parquet", gex_folder / f"{_stem(day)}.parquet"
        if refresh or not raw_path.exists():
            todo.append(day)
        elif _current(gex_path):
            report["skipped"] += 1
        else:
            table = gex_table(pd.read_parquet(raw_path))
            _write_atomic(table, gex_path)
            report["rebuilt"] += 1
            report["hours"] += len(table)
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


def _current(path: Path) -> bool:
    """Benar bila berkas GEX ada dan kolomnya sama dengan `GEX_COLUMNS` versi ini."""
    return path.exists() and list(pd.read_parquet(path).columns) == list(GEX_COLUMNS)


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
        if day < 0 or not path.exists():
            continue
        piece = pd.read_parquet(path)
        if kind == "gex_1h" and list(piece.columns) != list(columns):
            # Berkas dari versi lama (wall menurut GEX): hitung ulang dari tabel kontrak hari itu, tanpa menulis.
            raw_path = option_folder(data_dir, symbol, "eoh") / path.name
            if not raw_path.exists():
                continue
            piece = gex_table(pd.read_parquet(raw_path))
        pieces.append(piece[list(columns)])
    if not pieces:
        return _empty(columns)
    frame = pd.concat(pieces, ignore_index=True)
    return frame[frame[TIME].between(start_ms, end_ms - 1)].reset_index(drop=True)


def read_gex(
    data_dir: Path | str, symbol: str, start_ms: int, end_ms: int, *, permit: HoldoutPermit | None = None
) -> pd.DataFrame:
    """Baca GEX per potret dengan `start_ms <= time < end_ms` (batas 00.00 UTC). Hari tanpa berkas dilewati.

    Arsip 2023 berisi satu potret per jam; potret maju berisi satu baris tiap kali `collect_snapshot` dijalankan.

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


def _rest(session: Any, path: str) -> Any:
    """Satu GET ke REST opsi publik. Mengembalikan isi JSON.

    Raises:
        RegionBlockedError: HTTP 451, Binance menolak lokasi jaringan ini.
        RateLimitError: HTTP 418 atau 429. Jangan mengulang sebelum menunggu.
        DataSourceError: Jawaban lain selain 200, atau isi yang bukan JSON.
    """
    response = _get(session, OPTION_REST + path, 30.0)
    status = response.status_code
    if status == 451:
        raise RegionBlockedError("Binance menolak akses REST opsi dari lokasi jaringan ini (HTTP 451).")
    if status in (418, 429):
        raise RateLimitError(f"Binance membatasi permintaan REST opsi (HTTP {status}). Tunggu sebelum mencoba lagi.")
    if status != 200:
        raise DataSourceError(f"REST opsi Binance HTTP {status}: {path}")
    try:
        return response.json()
    except ValueError as exc:
        raise DataSourceError(f"Jawaban REST opsi bukan JSON: {path}") from exc


def fetch_snapshot(symbol: str = "BTCUSDT", session: Any = None) -> pd.DataFrame:
    """Ambil keadaan opsi SAAT INI dari REST publik sebagai tabel kontrak `CONTRACT_COLUMNS`. Tanpa API key.

    `time` = cap waktu open interest (dibulatkan Binance ke 5 menit), sama untuk semua kontrak. Harga mark dan
    greeks adalah nilai saat permintaan dikirim, jadi bisa sampai 5 menit lebih baru dari open interest.

    Raises:
        DataSourceError: Lokasi ditolak, batas permintaan, bentuk jawaban berubah, satuan kontrak bukan 1, tidak
            ada kontrak, atau cap waktu open interest tidak seragam.
    """
    underlying = symbol.upper()
    if not underlying.isascii() or not underlying.isalnum() or not underlying.endswith("USDT"):
        raise ValueError("Simbol opsi tidak sah.")
    asset = underlying.removesuffix("USDT")
    try:
        listed = [
            row for row in _rest(session, "/eapi/v1/exchangeInfo")["optionSymbols"] if row["underlying"] == underlying
        ]
        if not listed:
            raise DataSourceError(f"REST opsi tidak mencatat kontrak untuk {underlying}.")
        if any(float(row["unit"]) != CONTRACT_UNIT for row in listed):
            raise DataSourceError(
                f"Satuan kontrak opsi {underlying} bukan {CONTRACT_UNIT:g}; rumus GEX harus diperiksa."
            )
        names = {str(row["symbol"]) for row in listed}
        marks = {str(row["symbol"]): row for row in _rest(session, "/eapi/v1/mark") if str(row["symbol"]) in names}
        interest: dict[str, Any] = {}
        for expiry in sorted({name.split("-")[1] for name in names}):
            path = f"/eapi/v1/openInterest?underlyingAsset={asset}&expiration={expiry}"
            interest.update({str(row["symbol"]): row for row in _rest(session, path)})
        stamps = {int(row["timestamp"]) for row in interest.values()}
        rows = []
        for name in sorted(names & set(marks)):
            parts = name.split("-")
            if len(parts) != 4 or parts[3] not in ("C", "P"):
                raise DataSourceError(f"Nama kontrak opsi tidak bisa diurai: {name}")
            mark, held = marks[name], interest.get(name, {})
            rows.append(
                {
                    "contract": name,
                    "expiry": parts[1],
                    "side": parts[3],
                    "strike": float(parts[2]),
                    "mark_price": float(mark["markPrice"]),
                    "mark_iv": float(mark["markIV"]),
                    "delta": float(mark["delta"]),
                    "gamma": float(mark["gamma"]),
                    "open_interest": float(held.get("sumOpenInterest", "nan")),
                    "open_interest_usdt": float(held.get("sumOpenInterestUsd", "nan")),
                }
            )
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise DataSourceError(f"Bentuk jawaban REST opsi berubah: {type(exc).__name__}: {exc}") from exc
    if not rows or len(stamps) != 1:
        raise DataSourceError(
            "Potret opsi tidak lengkap: tidak ada kontrak, atau cap waktu open interest tidak seragam."
        )
    frame = pd.DataFrame(rows)
    frame.insert(0, TIME, np.int64(stamps.pop()))
    return frame[list(CONTRACT_COLUMNS)]


def append_snapshot(
    data_dir: Path | str, symbol: str, contracts: pd.DataFrame, *, permit: HoldoutPermit | None = None
) -> pd.DataFrame:
    """Tambahkan satu potret ke store (`option/eoh/` dan `option/gex_1h/`) dan kembalikan baris GEX potret itu.

    Berkas hari dipilih seperti arsip: potret bercap tepat 00.00 UTC masuk berkas hari sebelumnya. Potret dengan
    cap waktu yang sudah ada menggantikan yang lama. Jangan jalankan dua pengumpul bersamaan.

    Raises:
        ValueError: Tabel kosong atau memuat lebih dari satu cap waktu.
        HoldoutError: Potret jatuh di holdout tanpa izin tercatat. Diperiksa sebelum berkas apa pun ditulis.
    """
    stamps = contracts[TIME].unique() if len(contracts) else []
    if len(stamps) != 1:
        raise ValueError("Satu potret harus punya tepat satu cap waktu.")
    stamp = int(stamps[0])
    day = (stamp - 1) // DAY_MS * DAY_MS
    _days(symbol, day, day + DAY_MS, permit)
    raw_path = option_folder(data_dir, symbol, "eoh") / f"{_stem(day)}.parquet"
    gex_path = option_folder(data_dir, symbol, "gex_1h") / f"{_stem(day)}.parquet"
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    gex_path.parent.mkdir(parents=True, exist_ok=True)
    fresh = contracts[list(CONTRACT_COLUMNS)]
    if raw_path.exists():
        old = pd.read_parquet(raw_path)
        fresh = pd.concat([old[old[TIME] != stamp], fresh], ignore_index=True)
    fresh = fresh.sort_values([TIME, "contract"]).reset_index(drop=True)
    table = gex_table(fresh)
    _write_atomic(fresh, raw_path)
    _write_atomic(table, gex_path)
    return table[table[TIME] == stamp].reset_index(drop=True)


def collect_snapshot(
    data_dir: Path | str, symbol: str = "BTCUSDT", *, session: Any = None, permit: HoldoutPermit | None = None
) -> pd.DataFrame:
    """Ambil satu potret dari REST dan simpan. Mengembalikan baris GEX potret itu (kosong bila tak ada OI)."""
    return append_snapshot(data_dir, symbol, fetch_snapshot(symbol, session), permit=permit)


def gex_summary(frame: pd.DataFrame) -> dict[str, Any]:
    """Deskripsi potret GEX yang ada. Hanya deskripsi data, bukan sinyal dan bukan hasil strategi.

    `jam_tanpa_potret_di_tengah` menghitung jam (jam yang berakhir pada cap waktu potret) antara potret pertama
    dan terakhir yang tidak punya satu potret pun; beberapa potret dalam satu jam dihitung sebagai satu jam terisi.
    """
    if frame.empty:
        return {"potret": 0}
    stamps = frame[TIME].to_numpy(dtype="int64")
    net, total = frame[NET].to_numpy(dtype=float), frame[TOTAL].to_numpy(dtype=float)
    hours = np.unique((stamps - 1) // HOUR_MS)
    span = int(hours[-1] - hours[0]) + 1
    return {
        "potret": int(len(frame)),
        "pertama_utc": str(pd.Timestamp(int(stamps[0]), unit="ms")),
        "terakhir_utc": str(pd.Timestamp(int(stamps[-1]), unit="ms")),
        "jam_tanpa_potret_di_tengah": int(span - len(hours)),
        "net_gex_median_usdt": float(np.median(net)),
        "net_gex_terendah_usdt": float(net.min()),
        "net_gex_tertinggi_usdt": float(net.max()),
        "bagian_jam_net_positif": float((net > 0).mean()),
        "total_gex_median_usdt": float(np.median(total)),
        "kontrak_median": float(np.median(frame["contracts"].to_numpy(dtype=float))),
    }
