"""
cache.py — Hybrid cache dua layer untuk Pilar 1.

L1: RAM (OrderedDict LRU)  — sangat cepat, hilang saat proses mati.
L2: Disk (parquet)         — persistent, di folder `data_dir / "_cache"`.

Cache key format (dibangun di make_cache_key):
    <SYMBOL>__<derivative>__<tf>__<startZ>__<endZ>__<feature_set>__<params_hash>

Invalidation:
    `_disk_get` mem-parse filename cache dan mengecek mtime file parquet di
    folder source (`data_dir/<SYMBOL>/<derivative>/<tf>/`). Kalau ada file
    source dalam window [start, end) yang lebih baru dari cache file itu
    sendiri, cache dianggap **stale** → dihapus & return None (miss).
    Ini menutup bug di mana user re-download data tapi chart terus baca
    versi lama dari cache.

Cache HANYA dipakai untuk Tier 2/3 (parametric / footprint). Tier 1 (CORE)
disimpan di parquet_store sebagai source of truth.
"""

from __future__ import annotations

import hashlib
import json
import re
import warnings
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

from .io.parquet_store import files_in_window


# =============================================================================
#  KEY BUILDER
# =============================================================================
def _hash_params(params: dict[str, Any] | None) -> str:
    if not params:
        return "default"
    blob = json.dumps(params, sort_keys=True, default=str)
    return hashlib.md5(blob.encode("utf-8")).hexdigest()[:8]


def _to_utc_str(ts) -> str:
    t = pd.Timestamp(ts)
    if t.tzinfo is None:
        t = t.tz_localize("UTC")
    else:
        t = t.tz_convert("UTC")
    return t.strftime("%Y%m%dT%H%M%SZ")


def make_cache_key(
    *,
    symbol: str,
    timeframe: str,
    start: pd.Timestamp,
    end: pd.Timestamp,
    features: list[str],
    params: dict[str, Any] | None = None,
    derivative: str = "spot",
) -> str:
    feat = "|".join(sorted(features)) if features else "core"
    s = _to_utc_str(start)
    e = _to_utc_str(end)
    h = _hash_params(params)
    return f"{symbol.upper()}__{derivative.lower()}__{timeframe}__{s}__{e}__{feat}__{h}"


# =============================================================================
#  KEY PARSER (untuk staleness check)
# =============================================================================
# Cache filename: SYMBOL__derivative__tf__STARTZ__ENDZ__feat__hash.parquet
_KEY_PAT = re.compile(
    r"^([A-Z0-9]+)__(spot|futures)__([^_]+)__"
    r"(\d{8}T\d{6}Z)__(\d{8}T\d{6}Z)__"
    r".+\.parquet$"
)


def _parse_key(name: str) -> tuple[str, str, str, pd.Timestamp, pd.Timestamp] | None:
    m = _KEY_PAT.match(name)
    if not m:
        return None
    sym, deriv, tf, s, e = m.groups()
    try:
        s_dt = pd.to_datetime(s, utc=True)
        e_dt = pd.to_datetime(e, utc=True)
    except Exception:
        return None
    return sym, deriv, tf, s_dt, e_dt


# =============================================================================
#  CACHE
# =============================================================================
@dataclass
class FeatureCache:
    """Cache parametric features (Tier 2 + Tier 3).

    Args:
        cache_dir: Folder L2 disk. Default ``./_offline_data/_cache``.
                   Source data source dianggap ada di `cache_dir.parent`,
                   yaitu `data_dir/` — untuk pengecekan staleness.
        max_ram_entries: Kapasitas LRU L1.
    """

    cache_dir: Path
    max_ram_entries: int = 32
    _ram: OrderedDict[str, pd.DataFrame] = field(default_factory=OrderedDict, init=False)

    def __post_init__(self) -> None:
        self.cache_dir = Path(self.cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    # ---------------------------------------------------------------------- L1
    def _ram_get(self, key: str) -> pd.DataFrame | None:
        if key in self._ram:
            self._ram.move_to_end(key)
            return self._ram[key].copy()
        return None

    def _ram_put(self, key: str, df: pd.DataFrame) -> None:
        self._ram[key] = df.copy()
        self._ram.move_to_end(key)
        while len(self._ram) > self.max_ram_entries:
            self._ram.popitem(last=False)

    def _ram_drop(self, key: str) -> None:
        self._ram.pop(key, None)

    # ---------------------------------------------------------------------- L2
    def _disk_path(self, key: str) -> Path:
        return self.cache_dir / f"{key}.parquet"

    def _is_stale(self, cache_path: Path) -> bool:
        """Cache stale kalau ada file source (dalam window [start, end)) yang
        mtime-nya lebih baru dari mtime cache file.

        Parse `symbol/derivative/timeframe/start/end` dari nama cache,
        lalu bandingkan mtime file `YYYY-MM-DD.parquet` di
        `data_dir/<SYMBOL>/<derivative>/<tf>/`.
        """
        parsed = _parse_key(cache_path.name)
        if parsed is None:
            return False  # tidak bisa parse — jangan sembarang invalidate
        sym, deriv, tf, s_dt, e_dt = parsed
        try:
            cache_mtime = cache_path.stat().st_mtime
        except OSError:
            return True

        source_dir = self.cache_dir.parent / sym / deriv / tf
        if not source_dir.exists():
            return False  # tidak ada source folder — biar cache tetap dipakai

        for p in files_in_window(source_dir, s_dt, e_dt):
            # Filter file yang berada dalam window window [start, end).
            try:
                day = pd.to_datetime(p.stem, utc=True, errors="coerce")
            except Exception:
                day = None
            if day is None or pd.isna(day):
                continue
            if not (s_dt <= day < e_dt):
                continue
            try:
                if p.stat().st_mtime > cache_mtime:
                    return True
            except OSError:
                continue
        return False

    def _disk_get(self, key: str) -> pd.DataFrame | None:
        path = self._disk_path(key)
        if not path.exists():
            return None
        if self._is_stale(path):
            warnings.warn(
                f"FeatureCache: invalidate stale cache {path.name} "
                "(source parquet lebih baru).",
                RuntimeWarning,
                stacklevel=2,
            )
            try:
                path.unlink()
            except OSError:
                pass
            self._ram_drop(key)
            return None
        try:
            return pd.read_parquet(path)
        except Exception:
            return None

    def _disk_put(self, key: str, df: pd.DataFrame) -> None:
        try:
            df.to_parquet(self._disk_path(key), index=False)
        except Exception:
            # Cache best-effort; jangan ganggu pipeline kalau gagal tulis.
            pass

    # ------------------------------------------------------------------- public
    def get(self, key: str) -> pd.DataFrame | None:
        # Cek disk dulu (dengan staleness check), lalu RAM.
        # Alasan: kalau disk stale, RAM juga harus di-drop.
        disk = self._disk_get(key)
        if disk is not None:
            self._ram_put(key, disk)
            return disk.copy()
        # Kalau disk miss/stale, RAM juga dianggap tidak reliable karena
        # RAM biasanya di-populate dari disk. Return None supaya
        # loader refetch dari parquet_store.
        self._ram_drop(key)
        return None

    def put(self, key: str, df: pd.DataFrame) -> None:
        self._ram_put(key, df)
        self._disk_put(key, df)

    def clear(self) -> None:
        self._ram.clear()
        for fp in self.cache_dir.glob("*.parquet"):
            try:
                fp.unlink()
            except Exception:
                pass


__all__ = ["FeatureCache", "make_cache_key"]
