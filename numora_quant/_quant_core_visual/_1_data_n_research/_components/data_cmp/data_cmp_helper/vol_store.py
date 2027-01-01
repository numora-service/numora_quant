"""Hasil Prediksi Volatilitas di ``_offline_data/<SYMBOL>/analysis/vol``.

days_v<versi>.parquet : ringkasan tiap session dari data 1 menit (hanya file baru yang dihitung ulang)
result.parquet        : prediksi hasil terakhir; result.json : setting yang dipakai
settings.json         : setting layar
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pandas as pd

from numora_quant._quant_core_calculation._1_data_n_research.analytics import volatility as vol
from numora_quant._quant_core_calculation._1_data_n_research.analytics.day_types import MIN_BARS
from numora_quant._quant_core_calculation._1_data_n_research.io.parquet_store import daily_files

VERSION = 2             # naikkan bila rumus session_row berubah
_COLS = ["datetime", "open", "high", "low", "close", "volume"]


def vol_dir(data_dir, symbol: str = "BTCUSDT") -> Path:
    return Path(data_dir) / symbol.upper() / "analysis" / "vol"


def read_json(data_dir, name: str, default, symbol: str = "BTCUSDT"):
    try:
        return json.loads((vol_dir(data_dir, symbol) / name).read_text())
    except (OSError, ValueError):
        return default


def write_json(data_dir, name: str, value, symbol: str = "BTCUSDT") -> None:
    path = vol_dir(data_dir, symbol) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


def _save_parquet(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.stem}.tmp.parquet")
    df.to_parquet(tmp, index=False)
    os.replace(tmp, path)


def build_days(data_dir, symbol: str = "BTCUSDT", chunk: int = 100):
    """Generator: (selesai, total, None) tiap ``chunk`` file, terakhir (total, total, DataFrame siap pakai).

    Session yang belum lengkap tidak dipakai, termasuk session hari ini yang masih berjalan.
    """
    files = daily_files(Path(data_dir) / symbol.upper() / "futures" / "1m")     # file tahunan bukan satu session
    stamps = {fp.stem: f"{fp.stat().st_size}:{fp.stat().st_mtime_ns}" for fp in files}
    path = vol_dir(data_dir, symbol) / f"days_v{VERSION}.parquet"
    try:
        cache = pd.read_parquet(path)
        cache = cache[[stamps.get(d) == s for d, s in zip(cache["date"], cache["stamp"])]]
    except Exception:
        cache = pd.DataFrame(columns=["date", "stamp"])
    done = set(cache["date"])
    todo, rows = [fp for fp in files if fp.stem not in done], []
    for i, fp in enumerate(todo, 1):
        try:
            df = pd.read_parquet(fp, columns=_COLS).drop_duplicates("datetime").sort_values("datetime")
            row = {"date": fp.stem, "stamp": stamps[fp.stem], "ok": len(df) >= MIN_BARS}
            rows.append({**row, **vol.session_row(df)} if row["ok"] else row)
        except Exception as e:
            print(f"[vol_store] lewati {fp.name}: {e}")
        if i % chunk == 0 and i < len(todo):
            yield i, len(todo), None
    frames = [f for f in (cache, pd.DataFrame(rows)) if not f.empty]
    if not frames:
        yield 0, 0, pd.DataFrame()
        return
    out = pd.concat(frames, ignore_index=True).sort_values("date")
    if rows:
        try:
            _save_parquet(out, path)
        except OSError as e:
            print(f"[vol_store] gagal menyimpan: {e}")
    days = out[out["ok"].astype(bool)].drop(columns=["stamp", "ok"])
    yield len(todo), len(todo), vol.add_columns(days) if len(days) else pd.DataFrame()


def save_result(data_dir, result: dict, symbol: str = "BTCUSDT") -> None:
    frame = pd.concat([result["days"], result["pred"].add_prefix("pred|")], axis=1)
    _save_parquet(frame, vol_dir(data_dir, symbol) / "result.parquet")
    write_json(data_dir, "result.json", result["meta"], symbol)


def load_result(data_dir, symbol: str = "BTCUSDT") -> dict | None:
    """Hasil terakhir; None bila belum ada atau dibuat versi lama."""
    meta = read_json(data_dir, "result.json", None, symbol)
    try:
        frame = pd.read_parquet(vol_dir(data_dir, symbol) / "result.parquet")
    except (OSError, ValueError):
        return None
    pred = frame[[c for c in frame if c.startswith("pred|")]].rename(columns=lambda c: c.split("|", 1)[1])
    days = frame[[c for c in frame if "|" not in c]]
    ok = meta and {"actual", *vol.MODELS, "reach", "inner", "outer"} <= set(pred) and {"up", "down", "le"} <= set(days)
    return {"days": days, "pred": pred, "meta": meta} if ok else None


def load_candles(data_dir, dates: list[str], minutes: int, symbol: str = "BTCUSDT") -> pd.DataFrame:
    """Candle ``minutes`` menit, dihitung dari pukul 08.00 WITA tiap session. Kolom ``time`` = jam WITA.

    Session yang masih berjalan ikut ditampilkan bila file 1 menitnya sudah ada.
    """
    folder, frames = Path(data_dir) / symbol.upper() / "futures" / "1m", []
    for date in dates:
        try:
            df = pd.read_parquet(folder / f"{date}.parquet", columns=_COLS[:5])
        except (OSError, ValueError):
            continue
        df = df.drop_duplicates("datetime").sort_values("datetime")
        start = pd.Timestamp(date, tz="UTC")
        slot = (df["datetime"] - start) // pd.Timedelta(minutes=minutes)
        bars = df.groupby(slot).agg({"open": "first", "high": "max", "low": "min", "close": "last"})
        bars.insert(0, "time", start.tz_localize(None) + pd.Timedelta(hours=8) + bars.index * pd.Timedelta(minutes=minutes))
        frames.append(bars)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=["time", *_COLS[1:5]])
