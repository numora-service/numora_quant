"""Pembaca data transaksi (aggTrades) yang sudah diunduh, untuk profil dan footprint di chart Simulasi.

Kegunaan: memberi `Segmented_TPO` volume per harga dari TIAP TRANSAKSI, dengan sisi pembeli agresif dan penjual
agresif yang sebenarnya, bukan perkiraan dari arah candle 1 menit.

Letak berkas (ditulis tab Download): `<data_dir>/<SYMBOL>/<market>/aggtrades/YYYY-MM-DD.parquet`, satu berkas per
session. Nama berkas = tanggal UTC awal session (00.00 UTC = 08.00 WITA). Kolom yang dibaca: `transact_time`
(milidetik UTC), `price`, `quantity`, `is_buyer_maker` ("true" = penjual yang agresif, "false" = pembeli yang
agresif; ini definisi Binance).

Supaya ringan, satu hari (jutaan baris) DIRINGKAS dulu: transaksi pada menit, harga, dan sisi yang sama dijumlahkan
menjadi satu baris. Ringkasan ini tidak mengubah hasil profil, karena `Segmented_TPO` hanya memakai harga, sisi, dan
blok waktu yang lebarnya kelipatan satu menit. Kolom `datetime` hasilnya = awal menit (UTC, tanpa zona), sama dengan
kolom `datetime` candle 1 menit yang dipakai profil chart Simulasi.

Ringkasan itu DISIMPAN ke parquet di folder tetangga `<data_dir>/<SYMBOL>/<market>/aggtrades_1m/YYYY-MM-DD.parquet`,
supaya berkas mentah hanya diringkas sekali. Ringkasan dipakai lagi selama ukuran dan waktu ubah berkas mentahnya
masih sama dengan yang tercatat di ringkasan; bila berkas mentah diunduh ulang, ringkasannya dibuat lagi. Ringkasan
yang rusak atau tidak bisa ditulis (mis. folder hanya-baca) tidak menghentikan apa pun: berkas mentah dibaca seperti
biasa. Folder `aggtrades_1m` boleh dihapus kapan saja.

Meringkas semua hari sekaligus (sekali jalan, tidak wajib):
`python -m numora_quant._quant_core_calculation._1_data_n_research.io.trade_store`

Batasan: hanya membaca berkas yang sudah ada di komputer (tidak mengunduh); hanya beberapa hari terakhir yang
disimpan di memori (`_CACHE_MAX`), jadi hari lain dibaca ulang dari ringkasannya bila diminta lagi.
"""

from __future__ import annotations

import argparse
import os
from collections import OrderedDict
from pathlib import Path

import pandas as pd

DAY_MS = 86_400_000
MINUTE_MS = 60_000
COLUMNS = ("transact_time", "price", "quantity", "is_buyer_maker")
_TRUE = ("true", "1", "t")
SUMMARY_SUFFIX = "_1m"  # folder ringkasan = nama folder mentah + akhiran ini (`aggtrades` -> `aggtrades_1m`)
SUMMARY_VERSION = 1  # naikkan bila isi ringkasan berubah, supaya ringkasan lama dibuat ulang
SUMMARY_COLUMNS = ("minute", "price", "quantity", "maker")
DEFAULT_DATA_DIR = Path(__file__).resolve().parents[1] / "_offline_data"
_STAMP = "numora_source"
_CACHE_MAX = 3  # hari yang disimpan di memori; satu hari BTCUSDT yang ramai sekitar 30 MB sesudah diringkas
_CACHE: OrderedDict[tuple[str, int, int], pd.DataFrame] = OrderedDict()


def clear_cache() -> None:
    _CACHE.clear()


def trade_folder(data_dir: Path | str, symbol: str, derivative: str) -> Path:
    return Path(data_dir) / symbol.upper() / derivative.lower() / "aggtrades"


def day_path(data_dir: Path | str, symbol: str, derivative: str, day_ms: int) -> Path:
    """Berkas transaksi untuk hari UTC yang memuat `day_ms`."""
    stem = pd.Timestamp(day_ms // DAY_MS * DAY_MS, unit="ms").strftime("%Y-%m-%d")
    return trade_folder(data_dir, symbol, derivative) / f"{stem}.parquet"


def summary_path(path: Path | str) -> Path:
    """Berkas ringkasan untuk satu berkas transaksi mentah (folder tetangga, nama berkas sama)."""
    file = Path(path)
    return file.parent.with_name(file.parent.name + SUMMARY_SUFFIX) / file.name


def _stamp(size: int, mtime_ns: int) -> str:
    return f"{SUMMARY_VERSION}:{size}:{mtime_ns}"


def _read_summary(file: Path, stamp: str) -> pd.DataFrame | None:
    """Ringkasan tersimpan, hanya bila dibuat dari berkas mentah yang sama. None = harus diringkas lagi."""
    target = summary_path(file)
    if not target.is_file():
        return None
    try:
        held = pd.read_parquet(target)
    except Exception:  # noqa: BLE001 - ringkasan rusak: dibuat ulang dari berkas mentah
        return None
    if held.attrs.get(_STAMP) != stamp or list(held.columns) != list(SUMMARY_COLUMNS):
        return None
    return held


def _write_summary(file: Path, grouped: pd.DataFrame, stamp: str) -> None:
    """Simpan ringkasan lewat berkas sementara lalu ganti nama, supaya tidak pernah ada ringkasan setengah jadi."""
    target = summary_path(file)
    temp = target.with_name(f"{target.name}.{os.getpid()}.tmp")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        saved = grouped[list(SUMMARY_COLUMNS)].copy()
        saved.attrs = {_STAMP: stamp}
        saved.to_parquet(temp, index=False)
        os.replace(temp, target)
    except Exception:  # noqa: BLE001 - gagal menyimpan (mis. folder hanya-baca) tidak boleh menghentikan chart
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass


def _group(file: Path) -> pd.DataFrame | None:
    """Baca berkas mentah dan jumlahkan per (menit, harga, sisi). None bila berkasnya tidak bisa dipakai."""
    try:
        raw = pd.read_parquet(file, columns=list(COLUMNS))
    except Exception:  # noqa: BLE001 - berkas rusak atau kolomnya lain: dianggap tidak ada, profil memakai candle
        return None
    if raw.empty:
        return None
    maker = raw["is_buyer_maker"].astype(str).str.lower().isin(_TRUE).to_numpy()
    return (
        pd.DataFrame(
            {
                "minute": raw["transact_time"].to_numpy(dtype="int64") // MINUTE_MS,
                "price": raw["price"].to_numpy(dtype="float64"),
                "maker": maker,
                "quantity": raw["quantity"].to_numpy(dtype="float64"),
            }
        )
        .groupby(["minute", "price", "maker"], sort=True, as_index=False)["quantity"]
        .sum()
    )


def _empty() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "datetime": pd.Series([], dtype="datetime64[ms]"),
            "price": pd.Series([], dtype="float64"),
            "quantity": pd.Series([], dtype="float64"),
            "is_buyer_maker": pd.Categorical([], categories=["false", "true"]),
        }
    )


def compact_day(path: Path | str) -> pd.DataFrame:
    """Satu berkas transaksi, diringkas per (menit, harga, sisi). Kosong bila berkasnya tidak bisa dipakai.

    Returns:
        Kolom `datetime` (awal menit, UTC tanpa zona, urut naik), `price`, `quantity` (jumlah koin), dan
        `is_buyer_maker` ("true" atau "false"), yaitu kolom yang diminta `Segmented_TPO(df_aggTrades=...)`.
    """
    file = Path(path)
    try:
        stat = file.stat()
    except OSError:
        return _empty()
    key = (str(file), stat.st_mtime_ns, stat.st_size)
    held = _CACHE.get(key)
    if held is not None:
        _CACHE.move_to_end(key)
        return held
    stamp = _stamp(stat.st_size, stat.st_mtime_ns)
    grouped = _read_summary(file, stamp)
    if grouped is None:
        grouped = _group(file)
        if grouped is None:
            return _empty()
        _write_summary(file, grouped, stamp)
    out = pd.DataFrame(
        {
            "datetime": pd.to_datetime(grouped["minute"].to_numpy() * MINUTE_MS, unit="ms"),
            "price": grouped["price"].to_numpy(),
            "quantity": grouped["quantity"].to_numpy(),
            "is_buyer_maker": pd.Categorical.from_codes(
                grouped["maker"].to_numpy(dtype="int8"), categories=["false", "true"]
            ),
        }
    )
    _CACHE[key] = out
    while len(_CACHE) > _CACHE_MAX:
        _CACHE.popitem(last=False)
    return out


class TradeDays:
    """Data transaksi satu simbol untuk rentang waktu bebas, dibaca per hari dari berkas yang sudah diunduh.

    Args:
        data_dir: Folder data offline (yang berisi `<SYMBOL>/<market>/aggtrades`).
        symbol, derivative: Mis. "BTCUSDT" dan "futures".
        start_ms, end_ms: Batas `[start_ms, end_ms)` yang BOLEH dibaca. Di luar itu selalu dianggap tidak ada.
            Dipakai chart Simulasi supaya tanggal holdout tidak pernah dibaca.
    """

    def __init__(
        self,
        data_dir: Path | str,
        symbol: str,
        derivative: str,
        start_ms: int | None = None,
        end_ms: int | None = None,
    ) -> None:
        self.data_dir = Path(data_dir)
        self.symbol = symbol
        self.derivative = derivative
        self.start_ms = start_ms
        self.end_ms = end_ms

    def _days(self, start_ms: int, end_ms: int) -> list[int]:
        return list(range(start_ms // DAY_MS * DAY_MS, end_ms, DAY_MS))

    def available(self, start_ms: int, end_ms: int) -> bool:
        """True bila SEMUA hari yang disentuh `[start_ms, end_ms)` punya berkas transaksi. Tidak membuka berkas."""
        if end_ms <= start_ms:
            return False
        if self.start_ms is not None and start_ms < self.start_ms:
            return False
        if self.end_ms is not None and end_ms > self.end_ms:
            return False
        return all(
            day_path(self.data_dir, self.symbol, self.derivative, day).is_file() for day in self._days(start_ms, end_ms)
        )

    def frame(self, start_ms: int, end_ms: int) -> pd.DataFrame | None:
        """Transaksi ringkas untuk `[start_ms, end_ms)` (batasnya kelipatan satu menit). None bila tidak tersedia."""
        if not self.available(start_ms, end_ms):
            return None
        parts: list[pd.DataFrame] = []
        low, high = pd.Timestamp(start_ms, unit="ms"), pd.Timestamp(end_ms, unit="ms")
        for day in self._days(start_ms, end_ms):
            whole = compact_day(day_path(self.data_dir, self.symbol, self.derivative, day))
            if whole.empty:
                return None
            first = int(whole["datetime"].searchsorted(low, side="left"))
            last = int(whole["datetime"].searchsorted(high, side="left"))
            parts.append(whole.iloc[first:last])
        if not parts:
            return None
        out = parts[0] if len(parts) == 1 else pd.concat(parts, ignore_index=True)
        return None if out.empty else out


def summarize_all(data_dir: Path | str, symbol: str, derivative: str) -> dict[str, int]:
    """Buat ringkasan untuk semua berkas transaksi yang belum punya ringkasan yang masih berlaku.

    Returns:
        `{"files": jumlah berkas mentah, "made": ringkasan yang baru dibuat, "kept": yang sudah ada dan masih
        berlaku, "failed": berkas yang tidak bisa dipakai}`.
    """
    folder = trade_folder(data_dir, symbol, derivative)
    files = sorted(folder.glob("*.parquet")) if folder.is_dir() else []
    made = kept = failed = 0
    for file in files:
        stat = file.stat()
        stamp = _stamp(stat.st_size, stat.st_mtime_ns)
        if _read_summary(file, stamp) is not None:
            kept += 1
            continue
        grouped = _group(file)
        if grouped is None:
            failed += 1
            continue
        _write_summary(file, grouped, stamp)
        if _read_summary(file, stamp) is None:
            failed += 1
        else:
            made += 1
    return {"files": len(files), "made": made, "kept": kept, "failed": failed}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ringkas berkas transaksi (aggTrades) per menit ke parquet.")
    parser.add_argument("--symbol", default="BTCUSDT")
    parser.add_argument("--market", default="futures")
    parser.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR))
    args = parser.parse_args(argv)
    done = summarize_all(args.data_dir, args.symbol, args.market)
    print(
        f"{args.symbol} {args.market}: {done['files']} berkas transaksi, {done['made']} ringkasan baru dibuat, "
        f"{done['kept']} sudah ada, {done['failed']} tidak bisa dipakai."
    )
    print(
        f"Folder ringkasan: {summary_path(trade_folder(args.data_dir, args.symbol, args.market) / 'x.parquet').parent}"
    )
    return 0


__all__ = [
    "COLUMNS",
    "TradeDays",
    "clear_cache",
    "compact_day",
    "day_path",
    "summarize_all",
    "summary_path",
    "trade_folder",
]


if __name__ == "__main__":
    raise SystemExit(main())
