"""Snapshot satu trade di halaman Trade Evaluation: candle satu hari tempat trade itu terjadi, dengan posisi masuk,
stop loss, take profit, dan harga keluarnya.

Modul ini penampil. Ia tidak menjalankan strategi dan tidak menulis ke test tracker. Kiriman ke chart berbentuk
sama dengan chart Simulasi (`sim_view`), jadi kotak trade digambar oleh pustaka chart yang sama.

Jendela candle = hari trade itu MASUK (08.00 WITA sampai 08.00 WITA besoknya, yaitu satu hari UTC). Bila trade
keluar di hari lain, jendela diperpanjang sampai akhir hari keluar, paling banyak `MAX_DAYS` hari.

Sumber candle berbeda menurut sumber trade:

- Sesi engine: candle yang dicatat sesi itu sendiri (`bars.jsonl`, atau `base.jsonl` untuk timeframe lain).
  Tidak ada data pasar lain yang dibaca.
- Akun asli: candle 1 menit dari store (`_offline_data`). Pembacaan melewati pemeriksaan holdout yang sama dengan
  chart Simulasi, jadi hari di dalam holdout ditolak.

Batasan: berkas riwayat trade akun asli tidak memuat stop loss dan take profit, jadi untuk akun asli hanya harga
masuk dan keluar yang digambar.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pandas as pd

from numora_quant._quant_core_calculation._3_backtest_n_optimizing import sim_view as sim
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.bars import BarError, resample_minutes
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import session_view as sv
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.journal import DEFAULT_RUNTIME_DIR
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.live_profile import clean_base_cached
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.session_view import num, wita

from . import report
from . import trade_log as tl
from . import view as ev

Row = dict[str, Any]

MINUTE_MS = 60_000
DAY_MS = 86_400_000
WITA_SECONDS = 8 * 3600
AUTO_MINUTES = 15  # timeframe bawaan: 96 candle per hari
MAX_MINUTES = 1440
MAX_DAYS = 7
MARKET = "futures"  # berkas akun asli adalah riwayat trade Binance Futures
NO_LEVELS = "tidak ada di berkas"
_SYMBOL = re.compile(r"[A-Z0-9_]{2,30}")


class SnapshotError(ValueError):
    """Snapshot tidak bisa disusun; pesannya untuk pemilik."""


def empty(message: str = "", *, total: int = 0, trade_no: int = 0, timeframe: str = "") -> Row:
    return {
        "ready": False,
        "error": message,
        "payload": None,
        "head": [],
        "notes": [],
        "trade_no": trade_no,
        "total": total,
        "timeframe": timeframe,
    }


def parse_minutes(text: Any) -> int | None:
    """Isian timeframe bebas dalam menit. Kosong = otomatis (None).

    Raises:
        SnapshotError: Bukan angka bulat 1 sampai `MAX_MINUTES`.
    """
    text = str(text or "").strip()
    if not text:
        return None
    if not (text.isascii() and text.isdigit()) or len(text) > 6:
        raise SnapshotError("Timeframe diisi angka menit bulat, mis. 5, 15, 45, 60.")
    minutes = int(text)
    if not 1 <= minutes <= MAX_MINUTES:
        raise SnapshotError(f"Timeframe diisi 1 sampai {MAX_MINUTES} menit.")
    return minutes


def window(trade: Mapping[str, Any]) -> tuple[int, int, bool]:
    """Jendela `[awal, akhir)` dalam milidetik dan apakah jendelanya dipotong di `MAX_DAYS` hari."""
    start = int(trade["entry_time"]) // DAY_MS * DAY_MS
    end = (max(int(trade["exit_time"]), int(trade["entry_time"])) // DAY_MS + 1) * DAY_MS
    limit = start + MAX_DAYS * DAY_MS
    return start, min(end, limit), end > limit


# ---------------------------------------------------------------------- candle
def _chart_row(bar: Mapping[str, Any]) -> Row:
    volume = float(bar.get("volume") or 0.0)
    taker = bar.get("taker_buy_base")
    taker = float(taker) if isinstance(taker, (int, float)) and taker == taker else None
    return {
        "time": int(bar["open_time"]) // 1000,
        "open": float(bar["open"]),
        "high": float(bar["high"]),
        "low": float(bar["low"]),
        "close": float(bar["close"]),
        "volume": round(volume, 6),
        "delta": None if taker is None else round(2.0 * taker - volume, 6),
    }


def _session_candles(
    runtime_dir: str | Path, name: str, start_ms: int, end_ms: int, minutes: int | None
) -> tuple[list[Row], int, str]:
    """Candle sesi di jendela itu pada timeframe `minutes` (None = otomatis). Mengembalikan juga catatan sumber.

    Raises:
        SnapshotError: Timeframe tidak bisa disusun dari catatan sesi, atau sesi tidak punya candle di hari itu.
    """
    folder = sv.session_dir(runtime_dir, name)
    state = sv._cached(folder / "state.json", sv._parse_object, None)
    engine = state.get("engine") if isinstance(state, dict) else None
    identity = engine.get("identity") if isinstance(engine, dict) else None
    if not isinstance(identity, dict):
        raise SnapshotError("Sesi ini tidak mencatat timeframe-nya (state.json), jadi candle tidak bisa disusun.")
    try:
        tf_minutes = int(identity["timeframe_minutes"])
        base_minutes = int(identity.get("base_minutes", 1))
    except (KeyError, TypeError, ValueError):
        raise SnapshotError(
            "Sesi ini tidak mencatat timeframe-nya (state.json), jadi candle tidak bisa disusun."
        ) from None
    if tf_minutes < 1 or base_minutes < 1:
        raise SnapshotError("Timeframe sesi di state.json tidak sah.")
    has_base = sv._stamp(folder / "base.jsonl") is not None

    def source_of(chart_minutes: int) -> str:
        return sv.chart_source(
            tf_minutes=tf_minutes, base_minutes=base_minutes, chart_minutes=chart_minutes, has_base=has_base
        )

    if minutes is None:
        try:
            source, minutes = source_of(AUTO_MINUTES), AUTO_MINUTES
        except sv.ViewError:
            source, minutes = sv.SOURCE_BARS, tf_minutes
    else:
        try:
            source = source_of(minutes)
        except sv.ViewError as exc:
            raise SnapshotError(str(exc)) from exc
    if source == sv.SOURCE_BARS:
        rows, source_ms = sv._cached(folder / "bars.jsonl", sv._parse_lines, []), tf_minutes * MINUTE_MS
    else:
        rows = clean_base_cached(sv._cached(folder / "base.jsonl", sv._parse_lines, None) or [])
        source_ms = base_minutes * MINUTE_MS
    chart_ms = minutes * MINUTE_MS
    lo, hi = start_ms // chart_ms * chart_ms, -(-end_ms // chart_ms) * chart_ms
    try:
        inside = [row for row in rows if lo <= int(row["open_time"]) < hi]
        closed, running, dropped = sv.build_candles(inside, None, tf_ms=source_ms, chart_ms=chart_ms)
        last_known = max((int(row["open_time"]) for row in rows), default=0)
    except (KeyError, TypeError, ValueError, sv.ViewError) as exc:
        raise SnapshotError(f"Candle sesi tidak terbaca ({type(exc).__name__}).") from exc
    # Kelompok terakhir yang belum lengkap hanya digambar bila catatan sesi memang berakhir di situ (candle yang
    # sedang berjalan). Di tengah catatan, kelompok tidak lengkap berarti ada lubang data dan tidak digambar.
    if running is not None and last_known < hi:
        closed = [*closed, running]
    elif running is not None:
        dropped += 1
    if not closed:
        raise SnapshotError(
            "Sesi ini tidak mencatat candle untuk hari trade itu. Catatan candle sesi dimulai saat sesi dijalankan."
        )
    note = "candle sesi (bars.jsonl)" if source == sv.SOURCE_BARS else "candle dasar sesi (base.jsonl)"
    if dropped:
        note += f"; {dropped} candle tidak lengkap tidak digambar"
    return [_chart_row(bar) for bar in closed], minutes, note


def _store_candles(
    symbol: str, start_ms: int, end_ms: int, minutes: int | None, data_dir: str | Path | None
) -> tuple[list[Row], int, str]:
    """Candle store 1 menit digabung ke `minutes` menit. Hari di dalam holdout ditolak oleh `sim_view`.

    Raises:
        SnapshotError: Simbol tidak sah, candle tidak ada di store, atau rentang menyentuh holdout.
    """
    if not _SYMBOL.fullmatch(symbol):
        raise SnapshotError(f"Simbol '{symbol}' tidak dikenali, jadi candle-nya tidak dicari.")
    minutes = minutes or AUTO_MINUTES
    try:
        frame, _ = sim._minutes(symbol, MARKET, start_ms, end_ms, data_dir)
        bars, dropped = resample_minutes(frame, minutes)
    except (sim.SimError, BarError) as exc:
        raise SnapshotError(str(exc)) from exc
    chart_ms = minutes * MINUTE_MS
    bars = bars[(bars["open_time"] >= start_ms // chart_ms * chart_ms) & (bars["open_time"] < end_ms)]
    if bars.empty:
        raise SnapshotError(f"Tidak ada candle {minutes} menit yang lengkap untuk {symbol} di hari trade itu.")
    note = "candle 1 menit dari store"
    if dropped:
        note += f"; {dropped} candle tidak lengkap tidak digambar"
    return [_chart_row(bar) for bar in bars.to_dict("records")], minutes, note


# ---------------------------------------------------------------------- teks
def _level(trade: Mapping[str, Any], key: str, *, real: bool, missing: str) -> str:
    price, entry = trade.get(key), trade.get("entry_price")
    if not isinstance(price, (int, float)) or price != price:
        return NO_LEVELS if real else missing
    text = num(price)
    if isinstance(entry, (int, float)) and entry:
        text += f" ({num((price - entry) / entry * 100, 2, signed=True)}% dari harga masuk)"
    return text


def _head(trade: Mapping[str, Any], number: int, *, real: bool, days: str, candles: str) -> list[Row]:
    result = f"{num(trade['net_pnl'], 2, signed=True)} USDT"
    if trade.get("r_multiple") is not None:
        result += f" · {num(trade['r_multiple'], 2, signed=True)}R"
    rows = [
        ("Trade", f"#{number} {trade['side']} {trade['symbol']} · ukuran {num(trade['qty'], 3)}"),
        ("Masuk", f"{wita(trade['entry_time'])} WITA di {num(trade['entry_price'])}"),
        ("Keluar", f"{wita(trade['exit_time'])} WITA di {num(trade['exit_price'])} ({trade['exit_reason']})"),
        ("Stop loss", _level(trade, "stop", real=real, missing="tidak dipasang")),
        ("Take profit", _level(trade, "take_profit", real=real, missing="tidak dipasang")),
        ("Hasil bersih", result),
        ("Hari di chart", days),
        ("Candle", candles),
    ]
    return [{"label": label, "value": value} for label, value in rows]


def _days_text(start_ms: int, end_ms: int) -> str:
    count = (end_ms - start_ms) // DAY_MS
    first = f"{report.day_name(start_ms)}, {wita(start_ms)} WITA"
    return f"{first} sampai {wita(end_ms)} WITA" + ("" if count == 1 else f" ({count} hari)")


# ---------------------------------------------------------------------- susun
def load_trades(
    source: str,
    name: str,
    form: Mapping[str, str],
    *,
    runtime_dir: str | Path = DEFAULT_RUNTIME_DIR,
    real_dir: str | Path = tl.REAL_DIR,
) -> list[Row]:
    """Trade yang sedang dinilai layar (sumber dan saringan yang sama dengan `view.build`), urut seperti tabel.

    Raises:
        sv.ViewError, tl.ImportFailed: Sumber tidak terbaca.
    """
    if source == ev.SOURCE_REAL:
        trades, _ = tl.build_trades(tl.load_import(real_dir, name))
    else:
        trades = tl.load_session(runtime_dir, name)["trades"]
    return ev.filtered(trades, form)


def build(
    source: str,
    name: str,
    form: Mapping[str, str],
    *,
    trade_no: int | None = None,
    timeframe: Any = "",
    wheel: bool = False,
    runtime_dir: str | Path = DEFAULT_RUNTIME_DIR,
    real_dir: str | Path = tl.REAL_DIR,
    data_dir: str | Path | None = None,
) -> Row:
    """Snapshot trade nomor `trade_no` (nomor pada tabel; None = trade terbaru). Tidak pernah melempar.

    Mengembalikan dict: `ready`, `error`, `payload` (kiriman ke `NumoraLive.setData`), `head` (baris label dan
    nilai), `notes`, `trade_no`, `total`, `timeframe` (menit yang dipakai, sebagai teks).
    """
    if not name:
        return empty()
    real = source == ev.SOURCE_REAL
    try:
        trades = load_trades(source, name, form, runtime_dir=runtime_dir, real_dir=real_dir)
    except (sv.ViewError, tl.ImportFailed) as exc:
        return empty(str(exc))
    total = len(trades)
    if not total:
        return empty()
    number = total if trade_no is None else max(1, min(int(trade_no), total))
    trade = trades[number - 1]
    asked = str(timeframe or "").strip()
    try:
        minutes = parse_minutes(asked)
        start_ms, end_ms, cut = window(trade)
        if real:
            candles, used, origin = _store_candles(str(trade["symbol"]), start_ms, end_ms, minutes, data_dir)
        else:
            candles, used, origin = _session_candles(runtime_dir, name, start_ms, end_ms, minutes)
    except (SnapshotError, sv.ViewError) as exc:
        return empty(str(exc), total=total, trade_no=number, timeframe=asked)
    except Exception as exc:  # layar tidak boleh mati karena satu berkas rusak
        return empty(f"Snapshot tidak bisa disusun ({type(exc).__name__}).", total=total, trade_no=number)

    tf_ms = used * MINUTE_MS
    times = [row["time"] * 1000 for row in candles]
    table = pd.DataFrame(
        [{**row, "no": index} for index, row in enumerate(trades, start=1) if row["symbol"] == trade["symbol"]]
    )
    inside = sim._trade_rows(table, times[0], times[-1] + tf_ms, tf_ms, times)
    notes: list[str] = []
    if cut:
        notes.append(f"Trade ini lebih panjang dari {MAX_DAYS} hari; chart dipotong di hari ke-{MAX_DAYS}.")
    if real:
        notes.append(
            "Berkas riwayat trade tidak memuat stop loss dan take profit, jadi hanya harga masuk dan keluar yang "
            "digambar. Harga masuk dan keluar = rata-rata tertimbang isiannya."
        )
    if len(inside) > 1:
        notes.append(f"{len(inside)} trade terlihat di hari ini; yang dipilih bergaris tepi putih.")
    # `trades` menyalakan kotak posisi (area stop, take profit, dan hasil) di pustaka chart.
    options = {
        "trades": True,
        "volume": True,
        "delta": False,
        "markers": True,
        "lines": False,
        "equity": False,
        "wheel": bool(wheel),
    }
    payload = {
        "key": f"eval|{source}|{name}|{used}|{sorted(options.items())}",
        "view_key": f"eval|{source}|{name}|{used}|{start_ms}|{end_ms}",
        "keep_view": True,
        "chart_seconds": used * 60,
        "tz_offset_seconds": WITA_SECONDS,
        "visible_bars": len(candles),
        "candles": candles,
        "markers": sim._markers(inside),
        "trades": sim._boxes(inside),
        "focus": number,
        "overlays": [],
        "drawings": [],
        "profiles": [],
        "ranges": [],
        "strikes": None,
        "options": options,
    }
    return {
        "ready": True,
        "error": "",
        "payload": payload,
        "head": _head(
            trade,
            number,
            real=real,
            days=_days_text(start_ms, end_ms),
            candles=f"{len(candles)} candle {used} menit · {origin}",
        ),
        "notes": notes,
        "trade_no": number,
        "total": total,
        "timeframe": str(used),
    }


__all__ = ["AUTO_MINUTES", "MAX_DAYS", "MAX_MINUTES", "SnapshotError", "build", "empty", "load_trades", "parse_minutes"]
