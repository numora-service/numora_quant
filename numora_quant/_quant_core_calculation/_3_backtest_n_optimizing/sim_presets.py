"""Setting indikator bernama untuk chart Simulasi: susunan indikator disimpan dengan nama lalu dimuat lagi.

Yang disimpan = indikator terpasang beserta angkanya dan keadaan mata (tampil atau disembunyikan), mis. EMA 20,
EMA 50, RSI 14, CVD. Yang TIDAK ikut disimpan:

- Indikator profil (`chart_indicators.PROFILE_KEYS`: Volume Profile harian, TPO harian, profil rentang, profil
  session). Setting profil session diatur dan disimpan lewat panel Setting chart Simulasi, seperti di tab Research.
- Garis strategi, karena ia milik catatan pengujian yang sedang dibuka, bukan pilihan pemilik.

Berkasnya satu JSON kecil di `runtime/settings/` (folder `runtime/` tidak masuk git). Modul ini hanya menyimpan
pilihan tampilan: tidak ada strategi yang dijalankan dan tidak ada angka kinerja yang dihasilkan, jadi menyimpan
atau memuat setting bukan pengujian.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from .._2_strategy import chart_indicators as ci
from . import sim_view as sim

Row = dict[str, Any]

DEFAULT_PATH = Path("runtime/settings/sim_indicator_sets.json")
MAX_SETS = 30
MAX_NAME = 40
MAX_ITEMS = 40
SKIPPED_KEYS = (*ci.PROFILE_KEYS, "strategy")


class PresetError(ValueError):
    """Setting bernama tidak bisa disimpan, dibaca, atau dimuat. Pesannya ditampilkan apa adanya di layar."""


def clean_name(name: Any) -> str:
    """Nama setting yang rapi: spasi di tepi dibuang, spasi berurutan dijadikan satu.

    Raises:
        PresetError: Nama kosong atau lebih dari `MAX_NAME` huruf.
    """
    text = " ".join(str(name if name is not None else "").split())
    if not text:
        raise PresetError("Isi nama setting dulu.")
    if len(text) > MAX_NAME:
        raise PresetError(f"Nama setting paling panjang {MAX_NAME} huruf.")
    return text


def pack(active: Iterable[Mapping[str, Any]]) -> list[Row]:
    """Indikator terpasang yang ikut disimpan: kunci, angka, dan keadaan mata. Profil dan garis strategi dilewati."""
    out: list[Row] = []
    for item in active:
        key = str(item.get("key", ""))
        if key in SKIPPED_KEYS:
            continue
        out.append({"key": key, "params": dict(item.get("params", {})), "visible": bool(item.get("visible", True))})
    return out


def read_sets(path: str | Path | None = None) -> dict[str, list[Row]]:
    """Semua setting bernama, urut seperti saat disimpan. Berkas belum ada = kosong.

    Raises:
        PresetError: Berkas ada tetapi isinya bukan setting bernama yang bisa dibaca.
    """
    file = Path(path) if path is not None else DEFAULT_PATH
    if not file.exists():
        return {}
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PresetError(f"Berkas setting indikator tidak terbaca ({file}): {type(exc).__name__}.") from None
    if not isinstance(data, dict):
        raise PresetError(f"Berkas setting indikator tidak terbaca ({file}): isinya bukan daftar bernama.")
    out: dict[str, list[Row]] = {}
    for name, rows in data.items():
        if not isinstance(rows, list):
            continue
        out[str(name)] = [dict(row) for row in rows if isinstance(row, dict) and "key" in row]
    return out


def _write(sets: Mapping[str, list[Row]], path: str | Path | None) -> None:
    file = Path(path) if path is not None else DEFAULT_PATH
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        temp = file.with_name(file.name + ".tmp")
        temp.write_text(json.dumps(sets, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
        os.replace(temp, file)  # berkas lama baru diganti setelah yang baru selesai ditulis
    except (OSError, ValueError) as exc:
        raise PresetError(f"Setting indikator tidak bisa disimpan ({file}): {type(exc).__name__}.") from None


def names(path: str | Path | None = None) -> list[str]:
    """Nama semua setting tersimpan."""
    return list(read_sets(path))


def save_set(name: Any, active: Iterable[Mapping[str, Any]], path: str | Path | None = None) -> list[str]:
    """Simpan indikator terpasang dengan nama `name` (nama yang sama ditimpa). Mengembalikan semua nama.

    Raises:
        PresetError: Nama salah, tidak ada indikator yang bisa disimpan, atau sudah ada `MAX_SETS` setting.
    """
    label = clean_name(name)
    items = pack(active)
    if not items:
        raise PresetError(
            "Belum ada indikator yang bisa disimpan. Profil dan garis strategi tidak ikut setting bernama; pasang "
            "dulu indikator lain (mis. EMA atau CVD)."
        )
    if len(items) > MAX_ITEMS:
        raise PresetError(f"Paling banyak {MAX_ITEMS} indikator dalam satu setting.")
    sets = read_sets(path)
    if label not in sets and len(sets) >= MAX_SETS:
        raise PresetError(f"Paling banyak {MAX_SETS} setting bernama. Hapus satu dulu.")
    sets[label] = items
    _write(sets, path)
    return list(sets)


def delete_set(name: Any, path: str | Path | None = None) -> list[str]:
    """Hapus setting `name` (tidak ada = dibiarkan). Mengembalikan nama yang tersisa."""
    sets = read_sets(path)
    if str(name) in sets:
        del sets[str(name)]
        _write(sets, path)
    return list(sets)


def apply_set(
    name: Any, active: Iterable[Mapping[str, Any]], path: str | Path | None = None
) -> tuple[list[Row], list[str]]:
    """Daftar terpasang baru setelah setting `name` dimuat, dan catatan untuk pemilik.

    Indikator profil dan garis strategi yang sedang terpasang dipertahankan; indikator lain diganti isi setting.
    Indikator yang sudah tidak ada di katalog (mis. skrip yang dihapus) atau angkanya tidak lagi sah dilewati dan
    disebut di catatan, supaya satu isi yang rusak tidak membatalkan seluruh setting.

    Raises:
        PresetError: Setting `name` tidak ada.
    """
    sets = read_sets(path)
    if str(name) not in sets:
        raise PresetError(f"Setting '{name}' sudah tidak ada.")
    out: list[Row] = [dict(item) for item in active if str(item.get("key", "")) in SKIPPED_KEYS]
    skipped: list[str] = []
    for row in sets[str(name)]:
        key = str(row.get("key", ""))
        if key in SKIPPED_KEYS:
            continue
        values = row.get("params")
        try:
            item = sim.new_item(key, out, values if isinstance(values, Mapping) else None)
        except ci.IndicatorError as exc:
            skipped.append(f"{key}: {exc}")
            continue
        item["visible"] = bool(row.get("visible", True))
        out.append(item)
    notes = [f"Setting '{name}': {len(skipped)} indikator dilewati ({'; '.join(skipped)})."] if skipped else []
    return out, notes


__all__ = [
    "DEFAULT_PATH",
    "MAX_ITEMS",
    "MAX_NAME",
    "MAX_SETS",
    "PresetError",
    "apply_set",
    "clean_name",
    "delete_set",
    "names",
    "pack",
    "read_sets",
    "save_set",
]
