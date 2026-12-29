"""Mengambil, menyimpan, dan memuat aturan ukuran order bursa (`SymbolFilters`).

Aturan dibaca dari endpoint publik `exchangeInfo` Binance lewat `BinanceRestClient` (tanpa API key), lalu
bisa disimpan ke file JSON supaya backtest dan tes tidak perlu jaringan. Angkanya tidak ditulis tetap di kode
karena Binance bisa mengubahnya kapan saja.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ..._1_data_n_research.io.binance_client import BinanceRestClient
from .models import OrderKind, SymbolFilters

FILTERS_FILE_VERSION = 1


def fetch_symbol_filters(
    symbol: str,
    *,
    market: str = "futures",
    order_kind: OrderKind = "MARKET",
    client: BinanceRestClient | None = None,
) -> SymbolFilters:
    """Ambil aturan satu simbol dari `exchangeInfo`. Satu permintaan publik, tanpa API key."""
    rest = client or BinanceRestClient(market)
    return SymbolFilters.from_exchange_info(rest.exchange_info(), symbol, order_kind=order_kind)


def save_symbol_filters(
    path: str | Path, filters: Mapping[str, SymbolFilters], *, source: str = "", fetched_at: str = ""
) -> None:
    """Simpan aturan ke file JSON secara atomik. `source` dan `fetched_at` dicatat sebagai jejak asal angka."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "version": FILTERS_FILE_VERSION,
        "source": source,
        "fetched_at": fetched_at,
        "symbols": {name: rules.to_dict() for name, rules in sorted(filters.items())},
    }
    temp = target.with_name(target.name + ".tmp")
    temp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.replace(temp, target)


def load_symbol_filters(path: str | Path) -> dict[str, SymbolFilters]:
    """Muat aturan dari file JSON hasil `save_symbol_filters`."""
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if payload.get("version") != FILTERS_FILE_VERSION:
        raise ValueError(f"Versi file aturan {payload.get('version')} tidak didukung.")
    return {name: SymbolFilters.from_dict(item) for name, item in payload["symbols"].items()}


__all__ = ["FILTERS_FILE_VERSION", "fetch_symbol_filters", "load_symbol_filters", "save_symbol_filters"]
