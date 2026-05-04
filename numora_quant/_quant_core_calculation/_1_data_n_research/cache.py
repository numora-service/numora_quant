"""
cache.py — Hybrid cache dua layer untuk Pilar 1.

L1: RAM (OrderedDict LRU)  — sangat cepat, hilang saat proses mati.
L2: Disk (parquet)         — persistent, di folder `data_dir / "_cache"`.

Cache key dibangun dari tuple deterministik:
    (symbol, timeframe, start_iso, end_iso, feature_set_str, params_hash)

`feature_set_str` adalah daftar feature names di-sort lalu di-join "|".
`params_hash` adalah md5 8-char dari JSON kwargs override (stabil antar run).

Cache HANYA dipakai untuk Tier 2/3 (parametric / footprint). Tier 1 (CORE)
disimpan di parquet_store sebagai source of truth.
"""

from __future__ import annotations

import hashlib
import json
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd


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
#  CACHE
# =============================================================================
@dataclass
class FeatureCache:
    """Cache parametric features (Tier 2 + Tier 3).

    Args:
        cache_dir: Folder L2 disk. Default ``./_offline_data/_cache``.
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

    # ---------------------------------------------------------------------- L2
    def _disk_path(self, key: str) -> Path:
        return self.cache_dir / f"{key}.parquet"

    def _disk_get(self, key: str) -> pd.DataFrame | None:
        path = self._disk_path(key)
        if not path.exists():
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
        ram = self._ram_get(key)
        if ram is not None:
            return ram
        disk = self._disk_get(key)
        if disk is not None:
            self._ram_put(key, disk)
            return disk.copy()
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
