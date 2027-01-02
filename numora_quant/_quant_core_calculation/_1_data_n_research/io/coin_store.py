"""Daftar coin pilihan pemilik dan coin yang sedang aktif.

Satu berkas JSON kecil (`runtime/app/coins.json`, tidak ikut git) menyimpan: coin aktif, daftar coin,
bulan awal unduhan, dan aturan bursa per coin (tick, step, minimum) hasil `exchangeInfo` publik Binance.
Research, Simulasi, Backtest, dan Execution membaca coin aktif dari sini, sehingga pilihan cukup dibuat
sekali. Modul ini tidak menyentuh jaringan: aturan bursa diambil pemanggil lalu dititipkan lewat
`set_filters`.

Tick dasar dipakai TPO dan Volume Profile untuk tinggi satu baris harga (`known_tick`). Bila aturan bursa
belum tersimpan, tick diperkirakan dari jumlah angka desimal harga di candle lokal (`infer_tick`); itu
perkiraan, bukan angka resmi bursa.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path
from typing import Any

import pandas as pd

DEFAULT_SYMBOL = "BTCUSDT"
DEFAULT_SINCE = "2020-01"  # sama dengan tanggal mulai bawaan form Backtest
MAX_COINS = 20
PATH_ENV = "NUMORA_COINS_FILE"
_DEFAULT_PATH = Path("runtime/app/coins.json")
_SYMBOL = re.compile(r"[A-Z0-9]{2,30}")
_MONTH = re.compile(r"(\d{4})-(\d{2})")
_FILTER_KEYS = ("tick_size", "step_size", "min_qty", "min_notional")


def store_path() -> Path:
    """Letak berkas daftar coin. `NUMORA_COINS_FILE` menggantinya (dipakai tes)."""
    return Path(os.environ.get(PATH_ENV) or _DEFAULT_PATH)


def clean_symbol(text: Any) -> str:
    """Rapikan simbol ketikan pemilik (`eth/usdt` -> `ETHUSDT`).

    Raises:
        ValueError: simbol kosong atau berisi huruf selain A-Z dan angka. Pesannya untuk pemilik.
    """
    name = re.sub(r"[\s/_-]", "", str(text or "")).upper()
    if not _SYMBOL.fullmatch(name):
        raise ValueError(f"Simbol '{text}' tidak sah. Tulis seperti di Binance, misalnya ETHUSDT.")
    return name


def clean_since(text: Any) -> str:
    """Bulan awal unduhan sebagai `YYYY-MM`.

    Raises:
        ValueError: bentuk salah, sebelum 2017, atau bulan yang belum datang.
    """
    match = _MONTH.fullmatch(str(text or "").strip())
    if not match or not 1 <= int(match.group(2)) <= 12:
        raise ValueError("Unduh sejak: tulis tahun-bulan, misalnya 2024-01.")
    value = f"{match.group(1)}-{match.group(2)}"
    if value < "2017-01" or value > datetime.now(tz=UTC).strftime("%Y-%m"):
        raise ValueError("Unduh sejak: isi bulan antara 2017-01 dan bulan ini.")
    return value


def _blank() -> dict[str, Any]:
    return {"active": DEFAULT_SYMBOL, "coins": [DEFAULT_SYMBOL], "since": DEFAULT_SINCE, "filters": {}}


@lru_cache(maxsize=8)
def _read(path: str, stamp: tuple[int, int]) -> dict[str, Any]:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _blank()
    out = _blank()
    if not isinstance(raw, Mapping):
        return out
    coins: list[str] = []
    for item in raw.get("coins") or []:
        try:
            name = clean_symbol(item)
        except ValueError:
            continue
        if name not in coins:
            coins.append(name)
    out["coins"] = coins[:MAX_COINS] or [DEFAULT_SYMBOL]
    active = str(raw.get("active") or "")
    out["active"] = active if active in out["coins"] else out["coins"][0]
    try:
        out["since"] = clean_since(raw.get("since"))
    except ValueError:
        pass
    filters = raw.get("filters")
    if isinstance(filters, Mapping):
        out["filters"] = {
            str(name): {key: str(value) for key, value in rules.items() if value is not None}
            for name, rules in filters.items()
            if isinstance(rules, Mapping)
        }
    return out


def load(path: str | Path | None = None) -> dict[str, Any]:
    """Isi berkas: `active`, `coins`, `since`, `filters`. Berkas hilang atau rusak = bawaan (hanya BTCUSDT)."""
    target = Path(path) if path is not None else store_path()
    try:
        stat = target.stat()
    except OSError:
        return _blank()
    data = _read(str(target), (stat.st_mtime_ns, stat.st_size))
    return {**data, "coins": list(data["coins"]), "filters": {k: dict(v) for k, v in data["filters"].items()}}


def _save(data: Mapping[str, Any], path: str | Path | None) -> dict[str, Any]:
    target = Path(path) if path is not None else store_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".tmp")
    temp.write_text(json.dumps(dict(data), indent=2, sort_keys=True), encoding="utf-8")
    os.replace(temp, target)
    _read.cache_clear()  # dua simpanan beruntun bisa punya cap waktu yang sama
    return load(target)


def active(path: str | Path | None = None) -> str:
    """Coin yang sedang dipakai seluruh halaman."""
    return str(load(path)["active"])


def add(symbol: Any, path: str | Path | None = None) -> dict[str, Any]:
    """Tambahkan satu coin ke daftar (tidak menjadikannya aktif).

    Raises:
        ValueError: simbol tidak sah, sudah ada, atau daftar penuh.
    """
    name = clean_symbol(symbol)
    data = load(path)
    if name in data["coins"]:
        raise ValueError(f"{name} sudah ada di daftar.")
    if len(data["coins"]) >= MAX_COINS:
        raise ValueError(f"Daftar penuh ({MAX_COINS} coin). Hapus satu dulu.")
    data["coins"].append(name)
    return _save(data, path)


def remove(symbol: Any, path: str | Path | None = None) -> dict[str, Any]:
    """Keluarkan satu coin dari daftar. Berkas parquet-nya tidak dihapus.

    Raises:
        ValueError: coin tidak ada di daftar, sedang aktif, atau tinggal satu.
    """
    name = clean_symbol(symbol)
    data = load(path)
    if name not in data["coins"]:
        raise ValueError(f"{name} tidak ada di daftar.")
    if name == data["active"]:
        raise ValueError(f"{name} sedang aktif. Pindah ke coin lain dulu, baru hapus.")
    data["coins"].remove(name)
    data["filters"].pop(name, None)
    return _save(data, path)


def set_active(symbol: Any, path: str | Path | None = None) -> dict[str, Any]:
    """Jadikan satu coin dari daftar sebagai coin aktif.

    Raises:
        ValueError: coin belum ada di daftar.
    """
    name = clean_symbol(symbol)
    data = load(path)
    if name not in data["coins"]:
        raise ValueError(f"{name} belum ada di daftar. Tambahkan dulu.")
    data["active"] = name
    return _save(data, path)


def set_since(text: Any, path: str | Path | None = None) -> dict[str, Any]:
    """Simpan bulan awal unduhan (`YYYY-MM`)."""
    data = load(path)
    data["since"] = clean_since(text)
    return _save(data, path)


def set_filters(symbol: Any, rules: Mapping[str, Any], path: str | Path | None = None) -> dict[str, Any]:
    """Simpan aturan bursa satu coin (hasil `SymbolFilters.to_dict()` dari `exchangeInfo`).

    Raises:
        ValueError: ada angka yang bukan bilangan positif.
    """
    name = clean_symbol(symbol)
    kept: dict[str, str] = {}
    for key in _FILTER_KEYS:
        try:
            number = Decimal(str(rules.get(key)))
        except InvalidOperation as exc:
            raise ValueError(f"Aturan bursa {name}: {key} bukan angka.") from exc
        if not number.is_finite() or number <= 0:
            raise ValueError(f"Aturan bursa {name}: {key} harus lebih dari 0.")
        kept[key] = str(rules.get(key))
    data = load(path)
    data["filters"][name] = kept
    return _save(data, path)


def set_tick(symbol: Any, tick: float, path: str | Path | None = None) -> dict[str, Any]:
    """Simpan tick perkiraan (`infer_tick`) untuk coin yang aturan bursanya belum ada. Aturan resmi tidak ditimpa."""
    name = clean_symbol(symbol)
    if not tick > 0:
        raise ValueError(f"Tick {name} harus lebih dari 0.")
    data = load(path)
    if all(key in data["filters"].get(name, {}) for key in _FILTER_KEYS):
        return data
    data["filters"][name] = {"tick_size": format(Decimal(str(tick)), "f"), "estimated": "1"}
    return _save(data, path)


def filters(symbol: Any, path: str | Path | None = None) -> dict[str, str]:
    """Aturan bursa resmi yang tersimpan untuk satu coin (empat angka lengkap), atau dict kosong."""
    rules = load(path)["filters"].get(str(symbol).upper(), {})
    return dict(rules) if all(key in rules for key in _FILTER_KEYS) else {}


def tick_source(symbol: Any, path: str | Path | None = None) -> str:
    """Asal tick yang tersimpan: "bursa", "perkiraan", atau "" bila belum ada."""
    rules = load(path)["filters"].get(str(symbol).upper(), {})
    if "tick_size" not in rules:
        return ""
    return "perkiraan" if rules.get("estimated") else "bursa"


def known_tick(symbol: Any, path: str | Path | None = None) -> float | None:
    """Tick dasar yang tersimpan (aturan bursa, atau perkiraan dari candle), atau None bila belum ada."""
    try:
        value = float(load(path)["filters"].get(str(symbol).upper(), {}).get("tick_size", ""))
    except ValueError:
        return None
    return value if value > 0 else None


def _decimals(value: float) -> int:
    text = f"{value:.10f}".rstrip("0")
    return len(text.split(".")[1]) if "." in text else 0


def infer_tick(data_dir: str | Path, symbol: Any, market: str = "futures") -> float | None:
    """Perkiraan tick dari candle 1 menit lokal terbaru: 10 pangkat minus jumlah desimal harga terbanyak.

    Bukan angka resmi: coin yang tick-nya 0,5 akan terbaca 0,1. Dipakai hanya bila aturan bursa belum ada.
    """
    folder = Path(data_dir) / str(symbol).upper() / market / "1m"
    files = sorted(folder.glob("*.parquet"))
    if not files:
        return None
    try:
        frame = pd.read_parquet(files[-1], columns=["open", "high", "low", "close"])
    except Exception:
        return None
    values = pd.unique(frame.to_numpy(dtype=float).ravel())[:2000]
    if len(values) == 0:
        return None
    places = max(_decimals(float(value)) for value in values)
    return float(Decimal(1).scaleb(-min(places, 10)))


def last_close(data_dir: str | Path, symbol: Any, market: str = "futures") -> float | None:
    """Harga penutupan terakhir di candle 1 menit lokal, atau None bila belum ada data."""
    files = sorted((Path(data_dir) / str(symbol).upper() / market / "1m").glob("*.parquet"))
    if not files:
        return None
    try:
        closes = pd.read_parquet(files[-1], columns=["close"])["close"]
    except Exception:
        return None
    return float(closes.iloc[-1]) if len(closes) else None


def base_tick(symbol: Any, fallback: float = 0.1, path: str | Path | None = None) -> float:
    """Tick dasar untuk `get_row_size`: aturan bursa tersimpan, selain itu `fallback`."""
    return known_tick(symbol, path) or fallback


def download_window(since: str, today: datetime | None = None) -> tuple[str, str]:
    """Rentang unduhan otomatis: tanggal 1 bulan `since` sampai kemarin (UTC), sebagai `YYYY-MM-DD`.

    Raises:
        ValueError: `since` salah bentuk atau rentangnya kosong.
    """
    start = f"{clean_since(since)}-01"
    now = today or datetime.now(tz=UTC)
    end = (now - timedelta(days=1)).strftime("%Y-%m-%d")
    if end < start:
        raise ValueError("Unduh sejak: bulan ini baru mulai, belum ada hari yang selesai.")
    return start, end


__all__ = [
    "DEFAULT_SINCE",
    "DEFAULT_SYMBOL",
    "MAX_COINS",
    "PATH_ENV",
    "active",
    "add",
    "base_tick",
    "clean_since",
    "clean_symbol",
    "download_window",
    "filters",
    "infer_tick",
    "known_tick",
    "last_close",
    "load",
    "remove",
    "set_active",
    "set_filters",
    "set_since",
    "set_tick",
    "store_path",
    "tick_source",
]
