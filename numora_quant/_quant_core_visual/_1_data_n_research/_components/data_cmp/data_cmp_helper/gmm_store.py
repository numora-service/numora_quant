"""Hasil tab Machine Learning di ``_offline_data/<SYMBOL>/analysis/gmm``.

features_<kunci>.parquet : fitur harian (kunci = tick, periode TPO, value area)
result_days.parquet      : kelompok + probabilitas hasil terakhir
result_model.json        : parameter model hasil terakhir, agar tidak dilatih ulang saat dibuka
settings.json            : setting tab, saved_days.json : tanggal yang ditandai
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np
import pandas as pd

from numora_quant._quant_core_calculation._1_data_n_research.analytics import day_types as dt
from numora_quant._quant_core_calculation._1_data_n_research.io.parquet_store import daily_files

VERSION = 4             # naikkan bila rumus fitur berubah
_COLS = ["datetime", "open", "high", "low", "close", "volume", "taker_buy_base_asset_volume"]


def gmm_dir(data_dir, symbol: str = "BTCUSDT") -> Path:
    return Path(data_dir) / symbol.upper() / "analysis" / "gmm"


def _save_parquet(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.stem}.tmp.parquet")
    df.to_parquet(tmp, index=False)
    os.replace(tmp, path)


def read_json(data_dir, name: str, default, symbol: str = "BTCUSDT"):
    try:
        return json.loads((gmm_dir(data_dir, symbol) / name).read_text())
    except (OSError, ValueError):
        return default


def write_json(data_dir, name: str, value, symbol: str = "BTCUSDT") -> None:
    path = gmm_dir(data_dir, symbol) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


def read_presets(data_dir, kind: str, symbol: str = "BTCUSDT") -> dict:
    """Susunan setting bernama. ``kind`` = "fitur" atau "chart"."""
    return read_json(data_dir, "presets.json", {}, symbol).get(kind, {})


def write_preset(data_dir, kind: str, name: str, values: dict | None, symbol: str = "BTCUSDT") -> list[str]:
    """Simpan (``values``) atau hapus (None) satu preset; kembalikan nama yang tersisa."""
    every = read_json(data_dir, "presets.json", {}, symbol)
    presets = every.setdefault(kind, {})
    if values is None:
        presets.pop(name, None)
    else:
        presets[name] = values
    write_json(data_dir, "presets.json", every, symbol)
    return list(presets)


_ARRAYS = ("mean", "std", "center", "axes", "means", "covs")


def save_result(data_dir, result: dict, symbol: str = "BTCUSDT") -> None:
    _save_parquet(result["days"], gmm_dir(data_dir, symbol) / "result_days.parquet")
    model = {k: v for k, v in result.items() if k != "days"}
    model.update({k: model[k].tolist() for k in _ARRAYS})
    write_json(data_dir, "result_model.json", model, symbol)


def load_result(data_dir, symbol: str = "BTCUSDT") -> dict | None:
    model = read_json(data_dir, "result_model.json", None, symbol)
    if not model:
        return None
    try:
        model["days"] = pd.read_parquet(gmm_dir(data_dir, symbol) / "result_days.parquet")
        model.update({k: np.array(model[k]) for k in _ARRAYS})
    except (OSError, KeyError, ValueError):
        return None
    return model


def _cache_path(data_dir, symbol, ticks, period, va, tf) -> Path:
    suffix = "" if tf >= dt.DAY_MIN else f"_tf{tf}"
    return gmm_dir(data_dir, symbol) / f"features_v{VERSION}_t{ticks}_p{period}_va{va}{suffix}.parquet"


def _file_rows(df: pd.DataFrame, day: str, symbol: str, ticks: int, period: int, va: int, tf: int) -> list[dict]:
    """Baris fitur dari satu file 1m (satu sesi): 1 baris harian, atau 1 baris per candle intraday."""
    if tf >= dt.DAY_MIN:
        row = {"date": day, "ok": len(df) >= dt.MIN_BARS}
        if row["ok"]:
            row.update(dt.day_features(df, symbol, ticks, period, va))
        return [row]
    period, ib_min = dt.tf_params(tf, period)
    start = pd.Timestamp(f"{day} 08:00", tz="Asia/Makassar")
    slot = ((df["datetime"] - start).dt.total_seconds() // (tf * 60)).astype(int)
    rows = []
    for i, part in df.groupby(slot.to_numpy()):
        if i < 0 or (i + 1) * tf > dt.DAY_MIN or len(part) < int(np.ceil(tf * 0.97)):
            continue                                   # sisa sesi / candle bolong
        if part["volume"].sum() <= 0:
            continue                                   # bursa gangguan: tidak ada transaksi
        stamp = (start + pd.Timedelta(minutes=int(i) * tf)).strftime("%Y-%m-%d %H:%M")
        rows.append({"date": stamp, "ok": True,
                     **dt.day_features(part, symbol, ticks, period, va, ib_min)})
    return rows or [{"date": day, "ok": False}]        # tetap dicatat agar tidak dihitung ulang


def build_features(data_dir, ticks: int, period: int, va: int, symbol: str = "BTCUSDT", chunk: int = 100,
                   tf: int = dt.DAY_MIN):
    """Generator: (selesai, total, None) tiap ``chunk`` file hari, terakhir (total, total, DataFrame).

    ``tf`` = timeframe candle dalam menit; di bawah 1440 kolom ``date`` berisi "YYYY-MM-DD HH:MM" WITA.

    Hanya file 1m lokal yang baru atau berubah yang dihitung ulang.
    """
    files = daily_files(Path(data_dir) / symbol.upper() / "futures" / "1m")     # file tahunan bukan satu session
    stamps = {fp.stem: f"{fp.stat().st_size}:{fp.stat().st_mtime_ns}" for fp in files}
    path = _cache_path(data_dir, symbol, ticks, period, va, tf)
    try:
        cache = pd.read_parquet(path)
    except Exception:
        cache = pd.DataFrame(columns=["date", "stamp"])
    source = cache["file"] if "file" in cache else cache["date"]     # cache harian lama: file = tanggal
    same = [stamps.get(d) == s for d, s in zip(source, cache["stamp"])]
    keep = cache[pd.Series(same, index=cache.index, dtype=bool)]     # list kosong tanpa dtype = pilih kolom
    done = set(source[keep.index])
    todo = [fp for fp in files if fp.stem not in done]

    rows = []
    for i, fp in enumerate(todo, 1):
        try:
            df = pd.read_parquet(fp, columns=_COLS)
            df["datetime"] = pd.to_datetime(df["datetime"], utc=True).dt.tz_convert("Asia/Makassar")
            df = df.drop_duplicates("datetime").sort_values("datetime")
            for row in _file_rows(df, fp.stem, symbol, ticks, period, va, tf):
                rows.append({**row, "file": fp.stem, "stamp": stamps[fp.stem]})
        except Exception as e:
            print(f"[gmm_store] lewati {fp.name}: {e}")
        if i % chunk == 0 and i < len(todo):
            yield i, len(todo), None

    frames = [f for f in (keep, pd.DataFrame(rows)) if not f.empty]
    out = pd.concat(frames, ignore_index=True) if frames else cache.iloc[0:0]
    if rows:
        try:
            _save_parquet(out, path)
        except OSError as e:
            print(f"[gmm_store] gagal menyimpan: {e}")
    if out.empty:
        yield len(todo), len(todo), out
        return
    days = out[out["ok"].astype(bool)].drop(columns=["stamp", "ok", "file"], errors="ignore")
    days = dt.add_prev_candle(dt.add_relative_volume(days), tf)
    yield len(todo), len(todo), dt.add_weekday_norm(dt.add_candle_ratios(days, tf))
