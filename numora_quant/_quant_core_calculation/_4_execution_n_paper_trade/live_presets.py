"""Setting chart live BERNAMA: seluruh isi dock Setting halaman Execution disimpan di satu berkas.

Satu setting berisi dua hal: pilihan tampilan chart (saklar dan angka, mis. Volume nyala, Jumlah candle 500) dan
indikator yang terpasang beserta angkanya (termasuk profil session dan CVD). Berkasnya
`runtime/settings/live_chart_sets.json`, di folder yang tidak ikut git, jadi tiap komputer punya simpanannya sendiri.

Ini hanya tampilan: tidak ada order, bukan pengujian, dan tidak membuka holdout.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from numora_quant._quant_core_calculation._3_backtest_n_optimizing.sim_presets import (
    MAX_ITEMS,
    MAX_NAME,
    MAX_SETS,
    PresetError,
    clean_name,
)

DEFAULT_PATH = Path("runtime/settings/live_chart_sets.json")
MAX_SETTINGS = 60  # jumlah pilihan tampilan dalam satu setting
MAX_TEXT = 24  # panjang isian angka yang disimpan sebagai teks

Row = dict[str, Any]


def clean_settings(raw: Any) -> dict[str, bool | str]:
    """Pilihan tampilan yang boleh disimpan: saklar (benar/salah) dan isian angka sebagai teks pendek.

    Selain dua bentuk itu dibuang, supaya berkas yang disunting tangan tidak memasukkan isi aneh ke halaman.
    """
    out: dict[str, bool | str] = {}
    if not isinstance(raw, Mapping):
        return out
    for key, value in raw.items():
        if len(out) >= MAX_SETTINGS:
            break
        if isinstance(value, bool):
            out[str(key)] = value
        elif isinstance(value, str) and len(value) <= MAX_TEXT:
            out[str(key)] = value
    return out


def pack_items(active: Iterable[Mapping[str, Any]]) -> list[Row]:
    """Indikator terpasang yang disimpan: kunci, angka, dan keadaan mata (id chart tidak ikut)."""
    return [
        {
            "key": str(item.get("key", "")),
            "params": dict(item.get("params", {})),
            "visible": bool(item.get("visible", True)),
        }
        for item in active
    ]


def read_sets(path: str | Path | None = None) -> dict[str, Row]:
    """Semua setting bernama, urut seperti saat disimpan. Berkas belum ada = kosong.

    Raises:
        PresetError: Berkas ada tetapi isinya tidak terbaca.
    """
    file = Path(path) if path is not None else DEFAULT_PATH
    if not file.exists():
        return {}
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PresetError(f"Berkas setting chart live tidak terbaca ({file}): {type(exc).__name__}.") from None
    if not isinstance(data, dict):
        raise PresetError(f"Berkas setting chart live tidak terbaca ({file}): isinya bukan daftar bernama.")
    out: dict[str, Row] = {}
    for name, row in data.items():
        if not isinstance(row, dict):
            continue
        items = row.get("items")
        out[str(name)] = {
            "settings": clean_settings(row.get("settings")),
            "items": [dict(item) for item in items if isinstance(item, dict) and "key" in item]
            if isinstance(items, list)
            else [],
        }
    return out


def _write(sets: Mapping[str, Row], path: str | Path | None) -> None:
    file = Path(path) if path is not None else DEFAULT_PATH
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        temp = file.with_name(file.name + ".tmp")
        temp.write_text(json.dumps(sets, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
        os.replace(temp, file)  # berkas lama baru diganti setelah yang baru selesai ditulis
    except (OSError, ValueError) as exc:
        raise PresetError(f"Setting chart live tidak bisa disimpan ({file}): {type(exc).__name__}.") from None


def names(path: str | Path | None = None) -> list[str]:
    """Nama semua setting tersimpan."""
    return list(read_sets(path))


def save_set(
    name: Any,
    settings: Mapping[str, Any],
    active: Iterable[Mapping[str, Any]],
    path: str | Path | None = None,
) -> list[str]:
    """Simpan pilihan tampilan dan indikator terpasang dengan nama `name` (nama sama ditimpa). Mengembalikan semua nama.

    Raises:
        PresetError: Nama salah, indikator terlalu banyak, atau sudah ada `MAX_SETS` setting.
    """
    label = clean_name(name)
    items = pack_items(active)
    if len(items) > MAX_ITEMS:
        raise PresetError(f"Paling banyak {MAX_ITEMS} indikator dalam satu setting.")
    sets = read_sets(path)
    if label not in sets and len(sets) >= MAX_SETS:
        raise PresetError(f"Paling banyak {MAX_SETS} setting bernama. Hapus satu dulu.")
    sets[label] = {"settings": clean_settings(settings), "items": items}
    _write(sets, path)
    return list(sets)


def delete_set(name: Any, path: str | Path | None = None) -> list[str]:
    """Hapus setting `name` (tidak ada = dibiarkan). Mengembalikan nama yang tersisa."""
    sets = read_sets(path)
    if str(name) in sets:
        del sets[str(name)]
        _write(sets, path)
    return list(sets)


def load_set(name: Any, path: str | Path | None = None) -> Row:
    """Isi setting `name`: `{"settings": {...}, "items": [...]}`.

    Raises:
        PresetError: Setting `name` tidak ada.
    """
    sets = read_sets(path)
    if str(name) not in sets:
        raise PresetError(f"Setting '{name}' sudah tidak ada.")
    return sets[str(name)]


__all__ = [
    "DEFAULT_PATH",
    "MAX_ITEMS",
    "MAX_NAME",
    "MAX_SETS",
    "MAX_SETTINGS",
    "PresetError",
    "clean_name",
    "clean_settings",
    "delete_set",
    "load_set",
    "names",
    "pack_items",
    "read_sets",
    "save_set",
]
