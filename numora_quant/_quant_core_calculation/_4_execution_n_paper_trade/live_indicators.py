"""Indikator di chart live halaman Execution: katalog dan mesin yang sama dengan chart Simulasi.

Chart live menggambar candle sesi yang sedang berjalan. Modul ini menyusun candle itu menjadi tabel yang dipahami
`sim_view.draw_items`, sehingga tiap indikator (EMA, VWAP, Aggression, CVD, profil session tata letak Research,
skrip milik pemilik, dan lainnya) dihitung oleh kode yang sama persis dengan chart Simulasi. Tidak ada rumus baru
di sini dan tidak ada pengujian: ini hanya tampilan.

Batasan yang perlu diketahui pemakai:

- Indikator dihitung dari candle yang dimuat chart ("Jumlah candle"), termasuk candle yang sedang berjalan. Periode
  yang lebih panjang dari jumlah candle itu belum terisi; nilai di candle berjalan berubah sampai candle tutup.
- Profil session dan profil rentang dihitung dari candle dasar 1 menit sesi (`base.jsonl`), diperbarui tiap candle
  dasar tutup (bukan tiap detik).
  Footprint di dalam profil session butuh arsip transaksi, yang tidak ada di sesi live: pakai saklar Footprint
  halaman ini (dari stream aggTrade).
- Indikator yang butuh arsip unduhan (open interest, rasio long/short, gamma exposure) dan garis strategi tidak
  tersedia di chart live. Volume dan volume delta sudah ada sebagai saklar halaman ini, jadi tidak diulang di
  daftar. Volume Profile harian dan TPO harian tidak ditawarkan: profil di chart live hanya dari profil session
  (Indikator profil) dan profil rentang, sesuai permintaan pemilik 3 Jan 2027.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

import numpy as np
import pandas as pd

from numora_quant._quant_core_calculation._2_strategy import chart_indicators as ci
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import sim_view as sim
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import session_view as sv

Row = dict[str, Any]

MINUTE_MS = 60_000
MAX_ITEMS = 20  # indikator terpasang paling banyak (tiap detik semuanya dihitung ulang)
# Sudah ada sebagai saklar halaman Execution (volume, delta) atau digantikan profil session (vp, tpo harian).
BUILT_IN = ("volume", "delta", "vp", "tpo")
# Butuh arsip unduhan atau catatan pengujian yang tidak ada di chart live.
NO_LIVE_DATA = ("strategy", *ci.METRICS_KEYS, *ci.GEX_KEYS, ci.GEX_STRIKES)
EXCLUDED = frozenset((*BUILT_IN, *NO_LIVE_DATA))
# Dihitung ulang hanya saat candle bertambah (bukan tiap detik): profil dari candle dasar dan skrip pemilik.
HEAVY_KINDS = (ci.KIND_SESSION, ci.KIND_RANGE, ci.KIND_SCRIPT)
LIGHT_BARS = 8  # candle chart terakhir yang candle 1 menitnya ikut dipakai kiriman tiap detik
NO_MINUTE_NOTE = "tidak digambar: sesi ini tidak menyimpan candle dasar 1 menit"


def available(key: str) -> bool:
    """True bila indikator `key` bisa dipasang di chart live."""
    return key not in EXCLUDED


def listing(search: str = "") -> list[dict[str, str]]:
    """Daftar indikator untuk kotak pilih chart live (katalog Simulasi tanpa yang tidak tersedia di sini)."""
    return [row for row in ci.listing(search) if available(row["key"])]


def clean_items(raw: Any) -> list[Row]:
    """Daftar indikator terpasang dari simpanan browser. Yang tidak dikenal atau tidak tersedia dibuang diam-diam
    (mis. skrip yang filenya sudah dihapus), supaya simpanan lama tidak mematikan chart."""
    out: list[Row] = []
    if not isinstance(raw, list):
        return out
    for row in raw[:MAX_ITEMS]:
        if not isinstance(row, Mapping) or not isinstance(row.get("key"), str) or not available(row["key"]):
            continue
        if row["key"] == "range":  # profil rentang terikat tanggal yang sedang tampil: tidak dipulihkan dari simpanan
            continue
        try:
            item = sim.new_item(row["key"], out, row.get("params") if isinstance(row.get("params"), Mapping) else None)
        except (ci.IndicatorError, KeyError, ValueError, TypeError):
            continue
        item["visible"] = bool(row.get("visible", True))
        out.append(item)
    return out


def frame(view: Mapping[str, Any]) -> pd.DataFrame:
    """Candle chart live (yang tutup lalu yang berjalan) sebagai tabel untuk indikator.

    Kolom `taker_buy_base` hanya ada bila SEMUA candle punya angkanya: indikator aliran order (Aggression, CVD)
    menolak dihitung dari kolom yang sebagian kosong, dan itu lebih jujur daripada menganggapnya nol.
    """
    candles = list(view["candles"])
    if view.get("forming") is not None:
        candles.append(view["forming"])
    out = pd.DataFrame(
        {
            "open_time": np.asarray([int(candle["open_time"]) for candle in candles], dtype="int64"),
            **{
                name: np.asarray([float(candle[name]) for candle in candles], dtype=float)
                for name in ("open", "high", "low", "close", "volume")
            },
        }
    )
    takers = [candle.get("taker_buy_base") for candle in candles]
    if candles and all(isinstance(value, (int, float)) and not isinstance(value, bool) for value in takers):
        out["taker_buy_base"] = np.asarray(takers, dtype=float)
    return out


def stamp(view: Mapping[str, Any]) -> str:
    """Sidik candle yang sudah tutup. Berubah = indikator berat (profil session, skrip) perlu dihitung ulang."""
    candles = view["candles"]
    first = candles[0]["open_time"] if candles else 0
    last = candles[-1]["open_time"] if candles else 0
    running = view["forming"]["open_time"] if view.get("forming") is not None else 0
    rows = sv.minute_rows(view)
    return f"{first}|{last}|{running}|{len(rows)}|{rows[-1]['open_time'] if rows else 0}"


def draw(
    view: Mapping[str, Any], items: Iterable[Mapping[str, Any]], *, first_pane: int = 0, light_only: bool = False
) -> Row:
    """Hitung indikator terpasang untuk candle chart live.

    Args:
        view: Hasil `session_view.load_view`.
        items: Indikator terpasang (`sim_view.new_item`).
        first_pane: Panel di bawah harga yang sudah dipakai halaman (ekuitas, volume delta).
        light_only: Hanya garis ringan (untuk kiriman tiap detik); profil session dan skrip dilewati.

    Mengembalikan dict `legend`, `overlays`, `drawings`, `ranges`, `opens`, `notes`, dan `session_gap` (bentuk
    `sim_view.draw_items`).
    Kosong bila belum ada candle.
    """
    active = [dict(item) for item in items if available(str(item.get("key")))]
    if light_only:
        active = [{**item, "visible": False} if ci.get(item["key"]).kind in HEAVY_KINDS else item for item in active]
    bars = frame(view)
    empty: Row = {
        "legend": [], "overlays": [], "drawings": [], "ranges": [], "opens": [], "notes": [], "session_gap": 0,
        "session_gap_start": 0, "session_gap_end": 0,
    }  # fmt: skip
    if not active:
        return empty
    if bars.empty:  # indikator tetap terdaftar di legenda supaya masih bisa dihapus atau diatur
        for item in active:
            indicator = ci.get(item["key"])
            empty["legend"].append(
                {
                    "id": item["id"],
                    "key": item["key"],
                    "title": indicator.label(item["params"]),
                    "detail": "belum ada candle",
                    "color": "#b2b5be",
                    "visible": bool(item.get("visible", True)),
                    "settings": bool(indicator.params),
                    "problem": False,
                }
            )
        return empty
    tf_ms = int(view["chart_minutes"]) * MINUTE_MS
    times_ms = [int(value) for value in bars["open_time"]]
    minute = sv.minute_rows(view)
    if light_only:
        # Kiriman tiap detik hanya memakai beberapa candle terakhir: cukup candle 1 menit di ujungnya (untuk sumbu
        # candle CVD). Profil session tidak dihitung di sini.
        minute = minute[-(LIGHT_BARS * int(view["chart_minutes"])) :]
    drawn = sim.draw_items(
        active,
        bars,
        np.ones(len(bars), dtype=bool),
        times_ms,
        tf_ms,
        times_ms[-1] + tf_ms,
        symbol=str(view["identity"]["symbol"]),
        minute_rows=minute,
        first_pane=first_pane,
    )
    if not light_only and not minute:
        for entry in drawn["legend"]:
            if ci.get(entry["key"]).kind == ci.KIND_SESSION and entry["visible"] and not _profiles_on(active):
                continue  # hanya garis open session yang menyala: tidak butuh candle 1 menit
            if ci.get(entry["key"]).kind == ci.KIND_SESSION and entry["visible"]:
                entry["detail"], entry["problem"] = NO_MINUTE_NOTE, True
    return {name: drawn[name] for name in empty}


def _profiles_on(active: Iterable[Mapping[str, Any]]) -> bool:
    """True bila profil session yang terlihat punya bagian yang butuh candle 1 menit (selain garis open session)."""
    for item in active:
        if ci.get(item["key"]).kind == ci.KIND_SESSION and item.get("visible", True):
            if sim.session_parts_on(item["params"]):
                return True
    return False


def structure(drawn: Mapping[str, Any]) -> str:
    """Susunan garis di chart (nomor garis dan panelnya). Berubah = chart harus dibangun ulang."""
    lines = "|".join(f"{row['id']}:{row['pane']}:{row.get('style', '')}" for row in drawn["overlays"])
    layers = "|".join(f"{row['group']}:{row['pane']}" for row in drawn["drawings"])
    return f"{lines}#{layers}"


def tails(drawn: Mapping[str, Any], count: int) -> list[Row]:
    """`count` titik terakhir tiap garis, untuk kiriman tiap detik (`NumoraLive.update`, `overlay_tail`)."""
    return [{"id": row["id"], "data": row["data"][-count:]} for row in drawn["overlays"]]
