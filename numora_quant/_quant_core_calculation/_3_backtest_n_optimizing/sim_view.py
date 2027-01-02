"""Data untuk sub-tab Simulasi di halaman Strategy: trade yang SUDAH tercatat digambar di atas candle.

Modul ini penampil. Ia tidak menjalankan backtest, tidak menulis ke test tracker, dan tidak mengubah arsip:

- Trade dibaca dari arsip pengujian (`research/runs/<nomor>/trades.parquet`), yaitu trade yang sama persis dengan
  yang menghasilkan angka di sub-tab Detail.
- Candle dibaca dari store 1 menit lalu digabung ke timeframe pengujian. Jendela candle dibatasi rentang data
  catatan itu (`data_start` sampai `data_end`) dan pembacaan melewati `check_range`, jadi holdout tidak tersentuh.
- Indikator (`_2_strategy/chart_indicators.py`) dan garis strategi (`StrategySpec.plots`) hanya digambar. Mengubah
  periode indikator tidak mengubah satu pun trade dan bukan pengujian baru.

Karena tidak ada strategi yang dijalankan dan tidak ada angka kinerja baru yang dihasilkan, membuka layar ini tidak
menambah hitungan pengujian.

Batasan yang perlu diketahui pembaca chart:

- Harga masuk dan keluar di kotak trade adalah harga SETELAH slippage; hasil bersih sudah dikurangi fee dan funding.
- Garis strategi pada walk-forward memakai parameter lipatan yang jendela ujinya memuat candle itu. Di batas
  lipatan garis bisa melompat karena parameternya berganti.
- Volume Profile dan TPO dihitung dari candle 1 menit lewat `Segmented_TPO` (lihat `live_profile.py`). Profil hari
  terakhir di layar hanya memakai candle sampai tepi kanan layar.
- Footprint tidak tersedia: data transaksi (aggTrades) hanya ada untuk beberapa hari.
"""

from __future__ import annotations

import math
from collections import OrderedDict
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .._1_data_n_research.features._tpo_compute import session_median
from .._1_data_n_research.features.kit import render as kit_render
from .._1_data_n_research.features.kit import script as kit_script
from .._1_data_n_research.io import coin_store, metrics_store, option_store
from .._1_data_n_research.io.kline_store import kline_folder, read_klines
from .._1_data_n_research.io.trade_store import TradeDays
from .._2_strategy import chart_indicators as ci
from .._2_strategy.strategies import STRATEGY_REGISTRY, SignalError
from .._4_execution_n_paper_trade import live_profile as lp
from . import archive
from . import strategy_view as stv
from .bars import DEFAULT_DATA_DIR, BarError, normalize_bars, resample_minutes
from .holdout import PROJECT_HOLDOUT, HoldoutError, check_range

MINUTE_MS = 60_000
DAY_MS = 86_400_000
WITA_SECONDS = 8 * 3600
DEFAULT_BARS = 300
MIN_BARS = 50
MAX_BARS = 2000
MAX_WARMUP = 5000  # candle sebelum layar yang paling banyak ikut dihitung untuk indikator
MAX_TIMEFRAME = 1440  # timeframe chart bebas dalam menit, paling besar satu hari
# Candle chart digabung dari candle 1 menit, jadi yang dibatasi adalah MENIT yang dibaca untuk layar: sama dengan
# 2000 candle 60 menit (sekitar 83 hari).
MAX_SPAN_MINUTES = MAX_BARS * 60
MAX_RANGES = 8
PALETTE = ("#4c9aff", "#f5a623", "#b388ff", "#26c6da", "#ff7eb6", "#9ccc65", "#ffd54f", "#ff8a65")
UP, DOWN, NEUTRAL = "#26a69a", "#ef5350", "#f5a623"
STORE_TAKER = "taker_buy_base_asset_volume"
NO_FOOTPRINT = "Footprint tidak tersedia di sini: data transaksi (aggTrades) hanya ada untuk beberapa hari."
NOT_A_TEST = (
    "Ini tampilan dari trade yang sudah tercatat. Tidak ada strategi yang dijalankan, jadi bukan pengujian baru dan "
    "hitungan pengujian tidak bertambah."
)

# Chart bebas: tidak terikat catatan pengujian. Hanya candle, indikator, skrip, dan profil; tidak ada trade.
FREE_ID = "BEBAS"
FREE_SYMBOL = "BTCUSDT"  # bawaan lama; chart Bebas sekarang memakai coin aktif (`coin_store.active`)
FREE_MARKET = "futures"
FREE_TIMEFRAME = 60
TRADE_HEAD = ("trade", "trade_entry", "trade_exit", "trade_stop", "trade_result", "trade_cost", "trade_fold")
FREE_NOTE = (
    "Chart bebas: candle yang sudah diunduh, di tanggal mana pun di luar holdout. Tidak ada strategi yang dijalankan "
    "dan tidak ada trade yang digambar, jadi bukan pengujian dan hitungan pengujian tidak bertambah."
)

Row = dict[str, Any]
_MINUTES: OrderedDict[tuple[Any, ...], tuple[pd.DataFrame, list[Row]]] = OrderedDict()
_MINUTES_MAX = 3
_RUNS: OrderedDict[tuple[Any, ...], archive.RunArchive] = OrderedDict()
_RUNS_MAX = 4


class SimError(ValueError):
    """Simulasi tidak bisa ditampilkan. Pesannya ditulis untuk pemilik dan ditampilkan apa adanya."""


def clear_cache() -> None:
    """Kosongkan ingatan candle dan arsip (dipakai tes)."""
    _MINUTES.clear()
    _RUNS.clear()


# ---------------------------------------------------------------------- teks
def _wita(ms: Any, *, seconds: bool = False) -> str:
    if not isinstance(ms, (int, float, np.integer, np.floating)) or not math.isfinite(float(ms)):
        return stv.EMPTY
    moment = datetime.fromtimestamp(int(ms) / 1000, tz=UTC) + timedelta(seconds=WITA_SECONDS)
    return moment.strftime("%Y-%m-%d %H:%M:%S" if seconds else "%Y-%m-%d %H:%M")


def _text_ms(text: Any) -> int | None:
    """Teks waktu UTC di catatan (`YYYY-MM-DD HH:MM`) menjadi milidetik. None bila tidak dikenal."""
    if not isinstance(text, str):
        return None
    try:
        moment = datetime.fromisoformat(text.strip())
    except ValueError:
        return None
    moment = moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)
    return int(moment.timestamp() * 1000)


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


# ---------------------------------------------------------------------- catatan dan arsip
def sources(records: Iterable[Mapping[str, Any]], runs_root: str | Path | None = None) -> list[Row]:
    """Catatan pengujian yang bisa digambar: backtest atau walk-forward yang arsip trade-nya ada. Terbaru dulu."""
    root = runs_root or archive.DEFAULT_RUNS_ROOT
    rows: list[Row] = []
    for record in records:
        key = record.get("id")
        # Aturan yang sama dengan sub-tab Detail: catatan yang menyentuh holdout atau tanpa tanda holdout tidak tampil.
        if not stv._is_result(record) or not isinstance(key, str):
            continue
        try:
            if not archive.has_run(root, key):
                continue
        except (archive.ArchiveError, OSError, ValueError):
            continue
        rows.append(
            {
                "id": key,
                "strategy": str(record.get("strategy", "")),
                "label": (
                    f"{key} · {record.get('strategy', '?')} · {stv.kind_text(record.get('kind'))} · "
                    f"{stv.whole(record.get('n_trades'))} trade · {stv.timeframe_text(record)}"
                ),
            }
        )
    return rows[::-1]


def _record(records: Iterable[Mapping[str, Any]], run_id: str) -> Mapping[str, Any]:
    for record in records:
        if record.get("id") == run_id:
            return record
    raise SimError(f"Catatan {run_id} tidak ada di test tracker.")


def _run(record: Mapping[str, Any], runs_root: str | Path | None) -> archive.RunArchive:
    root = Path(runs_root or archive.DEFAULT_RUNS_ROOT)
    key = str(record.get("id"))
    try:
        stamp = (root / key / archive.META_FILE).stat().st_mtime_ns
    except OSError:
        raise SimError(
            f"Arsip untuk catatan {key} belum ada. Buat dengan: python scripts/run_backtest.py --rearchive {key}"
        ) from None
    cache_key = (str(root), key, stamp)
    run = _RUNS.get(cache_key)
    if run is None:
        try:
            run = archive.load_run(root, key)
        except archive.ArchiveError as exc:
            raise SimError(f"Arsip {key} tidak bisa dibaca: {exc}") from exc
        if archive.check_against_record(run.meta, record):
            raise SimError(f"Arsip {key} tidak cocok dengan catatan pengujian. Periksa kembali arsipnya.")
        _RUNS[cache_key] = run
        while len(_RUNS) > _RUNS_MAX:
            _RUNS.popitem(last=False)
    else:
        _RUNS.move_to_end(cache_key)
    return run


def _trades(run: archive.RunArchive) -> pd.DataFrame:
    """Trade arsip urut waktu masuk, diberi nomor 1..N (kolom `no`)."""
    trades = run.trades.sort_values(["entry_time", "exit_time"], kind="stable").reset_index(drop=True)
    trades.insert(0, "no", np.arange(1, len(trades) + 1))
    return trades


def date_ms(date_text: Any) -> int:
    """Waktu WITA `YYYY-MM-DD` (boleh dengan `HH:MM`) menjadi milidetik UTC.

    Raises:
        SimError: Tanggal tidak dikenal.
    """
    try:
        moment = datetime.fromisoformat(date_text.strip())
    except (ValueError, AttributeError):
        raise SimError("Tanggal ditulis YYYY-MM-DD, mis. 2024-03-15.") from None
    return int((moment.replace(tzinfo=UTC) - timedelta(seconds=WITA_SECONDS)).timestamp() * 1000)


def trade_at(records: Iterable[Mapping[str, Any]], run_id: str, date_text: str, runs_root: Any = None) -> int:
    """Nomor trade pertama yang masuk pada atau sesudah tanggal WITA `YYYY-MM-DD` (boleh dengan `HH:MM`).

    Raises:
        SimError: Tanggal tidak dikenal, atau tidak ada trade sesudahnya.
    """
    target = date_ms(date_text)
    trades = _trades(_run(_record(records, run_id), runs_root))
    later = trades.loc[trades["entry_time"] >= target, "no"]
    if later.empty:
        raise SimError("Tidak ada trade pada atau sesudah tanggal itu di catatan ini.")
    return int(later.iloc[0])


# ---------------------------------------------------------------------- candle
def _minutes(
    symbol: str, market: str, start_ms: int, end_ms: int, data_dir: str | Path | None
) -> tuple[pd.DataFrame, list[Row]]:
    """Candle 1 menit `[start_ms, end_ms)` (batas hari UTC) dan bentuk barisnya untuk profil. Holdout ditolak."""
    folder = Path(data_dir or DEFAULT_DATA_DIR)
    key = (str(folder), symbol, market, start_ms, end_ms)
    held = _MINUTES.get(key)
    if held is not None:
        _MINUTES.move_to_end(key)
        return held
    try:
        check_range(start_ms, end_ms, PROJECT_HOLDOUT, None)
    except HoldoutError as exc:
        raise SimError(f"Rentang candle menyentuh holdout ({PROJECT_HOLDOUT.label}); tidak dibaca.") from exc
    lo = pd.Timestamp(start_ms, unit="ms", tz="UTC")
    hi = pd.Timestamp(end_ms - 1, unit="ms", tz="UTC")
    raw = read_klines(folder, symbol, "1m", lo, hi, derivative=market)
    if raw.empty:
        raise SimError(
            f"Candle 1 menit {symbol} ({market}) untuk {lo.date()} sampai {hi.date()} tidak ada di store. Unduh dulu "
            "lewat tab Download (data publik, tanpa API key)."
        )
    if STORE_TAKER in raw.columns:
        raw = raw.rename(columns={STORE_TAKER: "taker_buy_base"})
    try:
        frame = normalize_bars(raw)
    except BarError as exc:
        raise SimError(f"Candle di store tidak bisa dipakai: {exc}") from exc
    rows: list[Row] = frame.to_dict("records")
    _MINUTES[key] = (frame, rows)
    while len(_MINUTES) > _MINUTES_MAX:
        _MINUTES.popitem(last=False)
    return frame, rows


# ---------------------------------------------------------------------- setting
def default_active(strategy: str) -> list[Row]:
    """Indikator yang terpasang saat catatan dibuka: garis strategi (bila ada), volume, dan profil session."""
    active: list[Row] = []
    spec = STRATEGY_REGISTRY.get(strategy)
    if spec is not None and spec.plots is not None:
        active.append(new_item("strategy", active))
    active.append(new_item("volume", active))
    active.append(new_item("session", active))
    return active


def new_item(key: str, active: Iterable[Mapping[str, Any]], values: Mapping[str, Any] | None = None) -> Row:
    """Satu indikator terpasang dengan nomor unik. Angka diperiksa terhadap batas katalog.

    Raises:
        IndicatorError: Indikator tidak dikenal, angkanya salah, atau hanya boleh dipasang sekali dan sudah ada.
    """
    indicator = ci.get(key)
    existing = list(active)
    if indicator.single and any(item.get("key") == key for item in existing):
        raise ci.IndicatorError(f"{indicator.name} sudah terpasang.")
    used = {int(str(item.get("id", "i0"))[1:]) for item in existing if str(item.get("id", "")).startswith("i")}
    number = 1
    while number in used:
        number += 1
    return {"id": f"i{number}", "key": key, "params": indicator.clean(values), "visible": True}


def with_params(active: Iterable[Mapping[str, Any]], item_id: str, values: Mapping[str, Any]) -> list[Row]:
    """Salinan daftar terpasang dengan angka indikator `item_id` diganti (diperiksa dulu)."""
    out: list[Row] = []
    for item in active:
        row = dict(item)
        if row["id"] == item_id:
            extra = {name: row["params"][name] for name in ("from_ms", "to_ms") if name in row["params"]}
            row["params"] = {**ci.get(row["key"]).clean(values), **extra}
        out.append(row)
    return out


def place_range(active: Iterable[Mapping[str, Any]], item_id: str | None, from_ms: int, to_ms: int) -> list[Row]:
    """Salinan daftar terpasang dengan satu profil rentang ditaruh di `[from_ms, to_ms]` (waktu buka candle, UTC).

    `item_id` kosong = rentang baru (angka bawaan); selain itu rentang `item_id` dipindah dan angkanya tetap.

    Raises:
        IndicatorError: Rentang terbalik, `item_id` bukan profil rentang, atau sudah ada `MAX_RANGES` rentang.
    """
    if (
        isinstance(from_ms, bool)
        or isinstance(to_ms, bool)
        or not isinstance(from_ms, int)
        or not isinstance(to_ms, int)
    ):
        raise ci.IndicatorError("Rentang tidak terbaca.")
    if to_ms <= from_ms:
        raise ci.IndicatorError("Rentang perlu paling sedikit dua candle: seret dari candle awal ke candle akhir.")
    items = [dict(item) for item in active]
    if not item_id:
        if sum(1 for item in items if item.get("key") == "range") >= MAX_RANGES:
            raise ci.IndicatorError(f"Paling banyak {MAX_RANGES} profil rentang. Hapus satu dulu.")
        fresh = new_item("range", items)
        fresh["params"] = {**fresh["params"], "from_ms": from_ms, "to_ms": to_ms}
        return [*items, fresh]
    for item in items:
        if item.get("id") == item_id and item.get("key") == "range":
            item["params"] = {**item["params"], "from_ms": from_ms, "to_ms": to_ms}
            return items
    raise ci.IndicatorError("Profil rentang itu sudah tidak terpasang.")


def about(key: str) -> dict[str, str]:
    """Teks penjelasan satu indikator untuk panel setting: nama, kegunaan, cara baca, batasan."""
    indicator = ci.get(key)
    return {"name": indicator.name, "use": indicator.use, "read": indicator.read, "limits": indicator.limits}


def edit_fields(item: Mapping[str, Any]) -> list[dict[str, str]]:
    """Baris isian panel setting untuk satu indikator terpasang."""
    indicator = ci.get(item["key"])
    fields = []
    previous = ""
    for spec in indicator.params:
        value = item["params"].get(spec.key, spec.default)
        if spec.kind == ci.BOOL:
            text = "1" if value else "0"
        else:
            text = f"{value:g}".replace(".", ",") if isinstance(value, float) else str(value)
        # `head` = judul kelompok, hanya di isian pertama kelompok itu (panel menggambar judul di atasnya).
        head = spec.group if spec.group != previous else ""
        previous = spec.group
        fields.append(
            {"key": spec.key, "label": spec.label, "value": text, "kind": spec.kind, "hint": spec.hint, "head": head}
        )
    return fields


# ---------------------------------------------------------------------- jendela
def bars_limit(minutes: int) -> int:
    """Jumlah candle paling banyak di layar untuk timeframe `minutes` (lihat `MAX_SPAN_MINUTES`)."""
    return min(MAX_BARS, max(MIN_BARS, MAX_SPAN_MINUTES // max(int(minutes), 1)))


def _span(record: Mapping[str, Any]) -> tuple[int, int]:
    """Rentang data catatan `[awal, akhir)` dalam milidetik, dipotong supaya tidak menyentuh holdout."""
    start, end = _text_ms(record.get("data_start")), _text_ms(record.get("data_end"))
    if start is None or end is None or end <= start:
        raise SimError("Catatan ini tidak menyimpan rentang data yang bisa dibaca.")
    if PROJECT_HOLDOUT.overlaps(start, end):
        if start >= PROJECT_HOLDOUT.start_ms:
            raise SimError(f"Catatan ini memakai holdout ({PROJECT_HOLDOUT.label}); tidak ditampilkan di sini.")
        end = PROJECT_HOLDOUT.start_ms
    return start, end


def _window(trade: Mapping[str, Any], bars: int, tf_ms: int, span: tuple[int, int]) -> tuple[int, int]:
    """Jendela `bars` candle dengan trade di tengah, digeser masuk ke rentang data catatan."""
    centre = (int(trade["entry_time"]) + int(trade["exit_time"])) // 2
    start = (centre - bars * tf_ms // 2) // tf_ms * tf_ms
    lo = -(-span[0] // tf_ms) * tf_ms
    hi = span[1] // tf_ms * tf_ms
    start = max(lo, min(start, hi - bars * tf_ms))
    return start, min(start + bars * tf_ms, hi)


def _fold_params(record: Mapping[str, Any], spec_defaults: Mapping[str, Any]) -> list[tuple[int, int, int, Row]]:
    """Daftar `(awal_ms, akhir_ms, nomor_lipatan, parameter)`. Backtest biasa: satu isi untuk seluruh rentang."""
    known = set(spec_defaults)
    folds = record.get("folds")
    if record.get("kind") == stv.KIND_WALK_FORWARD and isinstance(folds, list):
        out: list[tuple[int, int, int, Row]] = []
        for fold in folds:
            if not isinstance(fold, Mapping) or not isinstance(fold.get("params"), Mapping):
                continue
            start, end = _text_ms(fold.get("test_start")), _text_ms(fold.get("test_end"))
            if start is None or end is None:
                continue
            params = {name: value for name, value in fold["params"].items() if name in known}
            out.append((start, end, int(fold.get("fold", len(out))), params))
        return out
    plain = record.get("params")
    if not isinstance(plain, Mapping) or any(isinstance(value, (list, tuple, dict)) for value in plain.values()):
        return []
    return [(-(2**62), 2**62, -1, {name: value for name, value in plain.items() if name in known})]


def _numbers(params: Mapping[str, Any]) -> int:
    """Perkiraan riwayat yang dibutuhkan garis strategi: bilangan bulat terbesar di parameternya, ditambah 2."""
    periods = [value for value in params.values() if isinstance(value, int) and not isinstance(value, bool)]
    return min(max(periods, default=0) + 2, MAX_WARMUP)


# ---------------------------------------------------------------------- isi chart
def _points(times: np.ndarray, series: pd.Series, keep: np.ndarray) -> list[Row]:
    """Titik garis untuk chart. Nilai kosong dikirim tanpa `value`, supaya garis terputus di situ."""
    values = pd.to_numeric(series, errors="coerce").to_numpy(dtype=float)[keep]
    out: list[Row] = []
    for time, value in zip(times, values, strict=True):
        if math.isfinite(value):
            out.append({"time": int(time), "value": round(float(value), 6)})
        else:
            out.append({"time": int(time)})
    return out


def _candle_points(times: np.ndarray, candles: pd.DataFrame, keep: np.ndarray) -> list[Row]:
    """Titik candle untuk chart (seri bergaya "candle"). Baris yang tidak utuh dikirim kosong."""
    values = candles[["open", "high", "low", "close"]].to_numpy(dtype=float)[keep]
    out: list[Row] = []
    for time, (first, top, bottom, last) in zip(times, values, strict=True):
        if math.isfinite(first) and math.isfinite(top) and math.isfinite(bottom) and math.isfinite(last):
            out.append(
                {
                    "time": int(time),
                    "open": round(float(first), 6),
                    "high": round(float(top), 6),
                    "low": round(float(bottom), 6),
                    "close": round(float(last), 6),
                }
            )
        else:
            out.append({"time": int(time)})
    return out


def session_opens(
    frame: pd.DataFrame, times_ms: Sequence[int], minute_rows: Sequence[Mapping[str, Any]] = ()
) -> list[Row]:
    """Harga buka tiap session (hari UTC = 08.00 WITA) yang punya candle di layar, untuk garis open session.

    Harga buka session = harga buka candle yang mulai TEPAT di awal session: candle chart bila ada, kalau tidak
    candle 1 menit. Session yang awalnya tidak ada di data (mis. sesi live baru dimulai siang hari) dilewati,
    supaya garisnya tidak pernah berisi harga selain harga buka session yang sebenarnya.

    Mengembalikan baris `from` (candle pertama session itu di layar), `to` (akhir session), keduanya detik, dan
    `price`. Warna garis ditentukan chart dari harga penutupan candle terakhir tiap session.
    """
    first_seen: dict[int, int] = {}
    for time in times_ms:
        first_seen.setdefault(int(time) // DAY_MS * DAY_MS, int(time))
    if not first_seen:
        return []
    opens: dict[int, float] = {}
    stamps = pd.to_numeric(frame["open_time"]).to_numpy(dtype="int64")
    prices = pd.to_numeric(frame["open"], errors="coerce").to_numpy(dtype=float)
    for index in np.flatnonzero(stamps % DAY_MS == 0):
        if int(stamps[index]) in first_seen and math.isfinite(prices[index]):
            opens[int(stamps[index])] = float(prices[index])
    if len(opens) < len(first_seen):
        for row in minute_rows:
            stamp = int(row["open_time"])
            if stamp % DAY_MS == 0 and stamp in first_seen and stamp not in opens:
                opens[stamp] = float(row["open"])
    return [
        {"from": first_seen[day] // 1000, "to": (day + DAY_MS) // 1000, "price": opens[day]}
        for day in sorted(first_seen)
        if day in opens
    ]


def _strategy_color(name: str) -> str:
    return UP if "LONG" in name else DOWN if "SHORT" in name else NEUTRAL


def _short_params(params: Mapping[str, Any]) -> str:
    """Angka setting saja, berurutan, untuk judul legenda (mis. "96 12 14"). Nilai bukan angka dilewati."""
    numbers = [value for value in params.values() if isinstance(value, (int, float)) and not isinstance(value, bool)]
    return " ".join(f"{value:g}".replace(".", ",") if isinstance(value, float) else str(value) for value in numbers)


def _strategy_lines(
    record: Mapping[str, Any], frame: pd.DataFrame, keep: np.ndarray, times: np.ndarray, item_id: str
) -> tuple[list[Row], str, str, str]:
    """Garis strategi, disambung per lipatan. Mengembalikan `(garis, rincian, catatan, angka setting)`.

    Angka setting adalah milik lipatan terakhir yang tampil di layar; rincian tetap memuat semua lipatan.
    """
    name = str(record.get("strategy", ""))
    spec = STRATEGY_REGISTRY.get(name)
    if spec is None:
        return [], "", f"Strategi {name} tidak terdaftar di kode sekarang, jadi garisnya tidak bisa dihitung.", ""
    if spec.plots is None:
        return [], "", f"Strategi {name} tidak punya garis di panel harga (mis. masuknya acak atau dari model).", ""
    folds = _fold_params(record, spec.defaults)
    if not folds:
        return [], "", "Parameter yang dipakai pengujian ini tidak tercatat, jadi garis strategi tidak digambar.", ""
    open_ms = frame["open_time"].to_numpy(dtype="int64")
    shown = open_ms[keep]
    stitched: list[np.ndarray] = []
    titles: list[str] = []
    used: list[str] = []
    short = ""
    cache: dict[str, dict[str, pd.Series]] = {}
    for start, end, number, params in folds:
        inside = (shown >= start) & (shown < end)
        if not inside.any():
            continue
        token = repr(sorted(params.items()))
        if token not in cache:
            try:
                cache[token] = spec.chart_lines(frame, params)
            except (SignalError, KeyError, ValueError, TypeError) as exc:
                return [], "", f"Garis strategi tidak bisa dihitung: {exc}", ""
        lines = cache[token]
        if not stitched:
            stitched = [np.full(len(shown), np.nan) for _ in lines]
            titles = list(lines)
        for index, series in enumerate(lines.values()):
            if index < len(stitched):
                stitched[index][inside] = series.to_numpy(dtype=float)[keep][inside]
        label = stv.params_text(params)
        short = _short_params(params)
        used.append(label if number < 0 else f"lipatan {number}: {label}")
    if not stitched:
        return [], "", "Candle di layar ini di luar semua jendela uji, jadi garis strategi tidak digambar.", ""
    overlays = [
        {
            "id": f"{item_id}-{index}",
            "group": item_id,
            "name": title.split(":")[0],
            "title": "",
            "pane": 0,
            "color": _strategy_color(title),
            "dashed": title.startswith("Keluar"),
            "width": 1 if title.startswith("Keluar") else 2,
            "data": _points(times, pd.Series(values), np.ones(len(values), dtype=bool)),
        }
        for index, (title, values) in enumerate(zip(titles, stitched, strict=True))
    ]
    note = "Parameter berganti di batas lipatan; garis bisa melompat di sana." if len(used) > 1 else ""
    return overlays, "; ".join(used), note, short


def _spread(points: list[Row], times: list[int], own_ms: int) -> list[Row]:
    """Titik garis per candle catatan direntang ke candle chart yang lebih kecil di dalam candle catatan itu.

    Nilai satu candle catatan dipakai untuk semua candle chart di dalamnya, sehingga garisnya berbentuk tangga
    yang sama dengan di timeframe catatan. Candle chart tanpa nilai dikirim tanpa `value`.
    """
    values = {int(point["time"]): point["value"] for point in points if "value" in point}
    out: list[Row] = []
    for time in times:
        bucket = time // own_ms * own_ms // 1000
        out.append({"time": time // 1000, "value": values[bucket]} if bucket in values else {"time": time // 1000})
    return out


def _divisor_hint(own: int) -> str:
    """Contoh timeframe yang membagi habis timeframe catatan, untuk pesan di legenda."""
    picks = [value for value in (1, 5, 15, 30, 60, 120, 240) if value < own and own % value == 0]
    return ", ".join(str(value) for value in picks[-3:]) or "1"


def _trade_rows(trades: pd.DataFrame, start_ms: int, end_ms: int, tf_ms: int, times: list[int]) -> list[Row]:
    """Trade yang bersinggungan dengan jendela, dengan waktu candle masuk dan keluar yang ada di chart."""
    if not times:
        return []
    first, last = times[0], times[-1]
    known = set(times)
    out: list[Row] = []
    inside = trades[(trades["exit_time"] >= start_ms) & (trades["entry_time"] < end_ms)]
    for trade in inside.to_dict("records"):
        entry_bar = int(trade["entry_time"]) // tf_ms * tf_ms
        exit_bar = int(trade["exit_time"]) // tf_ms * tf_ms
        left, right = max(entry_bar, first), min(exit_bar, last)
        if left not in known or right not in known:  # candle itu tidak ada di store (lubang data)
            left = min(times, key=lambda time: abs(time - left))
            right = min(times, key=lambda time: abs(time - right))
        out.append({**trade, "entry_bar": entry_bar, "exit_bar": exit_bar, "left": left, "right": right})
    return out


def _result_text(trade: Mapping[str, Any]) -> str:
    net, r = _finite(trade.get("net_pnl")), _finite(trade.get("r_multiple"))
    text = f"{stv.num(net, 2, signed=True)} USDT"
    return text if r is None else f"{text} · {stv.num(r, 2, signed=True)}R"


def _boxes(rows: list[Row]) -> list[Row]:
    boxes = []
    for trade in rows:
        net = _finite(trade.get("net_pnl")) or 0.0
        boxes.append(
            {
                "no": int(trade["no"]),
                "side": str(trade["side"]),
                "from": trade["left"] // 1000,
                "to": trade["right"] // 1000,
                "open_left": trade["entry_bar"] < trade["left"],
                "open_right": trade["exit_bar"] > trade["right"],
                "entry": _finite(trade.get("entry_price")),
                "exit": _finite(trade.get("exit_price")),
                "stop": _finite(trade.get("stop")),
                "take_profit": _finite(trade.get("take_profit")),
                "win": net > 0,
                "text": _result_text(trade),
                "info": (
                    f"Trade #{int(trade['no'])} {trade['side']}   masuk {stv.num(trade.get('entry_price'), 1)}   "
                    f"keluar {stv.num(trade.get('exit_price'), 1)} ({trade.get('exit_reason', '?')})   "
                    f"stop {stv.num(trade.get('stop'), 1)}   bersih {_result_text(trade)}"
                ),
            }
        )
    return boxes


def _markers(rows: list[Row]) -> list[Row]:
    marks = []
    for trade in rows:
        if trade["entry_bar"] >= trade["left"]:
            marks.append(
                {"time": trade["left"] // 1000, "side": trade["side"], "kind": "entry", "text": f"#{int(trade['no'])}"}
            )
        if trade["exit_bar"] <= trade["right"]:
            r = _finite(trade.get("r_multiple"))
            text = str(trade.get("exit_reason", "")) + ("" if r is None else f" {stv.num(r, 1, signed=True)}R")
            marks.append({"time": trade["right"] // 1000, "side": trade["side"], "kind": "exit", "text": text})
    return sorted(marks, key=lambda mark: mark["time"])


def _table(rows: list[Row], selected: int) -> list[dict[str, str]]:
    table = []
    for trade in rows:
        fold = trade.get("fold")
        table.append(
            {
                "no": str(int(trade["no"])),
                "selected": "1" if int(trade["no"]) == selected else "0",
                "side": str(trade["side"]),
                "entry_time": _wita(trade["entry_time"]),
                "entry": stv.num(trade.get("entry_price"), 1),
                "exit_time": _wita(trade["exit_time"]),
                "exit": stv.num(trade.get("exit_price"), 1),
                "reason": str(trade.get("exit_reason", stv.EMPTY)),
                "held": stv.whole(int(trade["bars_held"]))
                if _finite(trade.get("bars_held")) is not None
                else stv.EMPTY,
                "net": stv.num(trade.get("net_pnl"), 2, signed=True),
                "r": stv.num(trade.get("r_multiple"), 2, signed=True),
                "cost": stv.num((_finite(trade.get("fees")) or 0.0) + (_finite(trade.get("slippage_cost")) or 0.0), 2),
                "fold": stv.EMPTY if fold is None or _finite(fold) is None else str(int(fold)),
            }
        )
    return table


def _profile_entry(day: Mapping[str, Any], from_ms: int, to_ms: int, show: Mapping[str, bool], **extra: Any) -> Row:
    keys = ("partial", "developing", "row_size", "prices", "tpo", "vp", "vp_bull", "vp_bear")
    levels = ("tpo_poc", "tpo_vah", "tpo_val", "vp_poc", "vp_vah", "vp_val")
    return {
        "from": from_ms // 1000,
        "to": to_ms // 1000,
        "show": dict(show),
        **{key: day[key] for key in (*keys, *levels)},
        **extra,
    }


def _day_profiles(
    rows: list[Row], symbol: str, times: list[int], tf_ms: int, end_ms: int, settings: Mapping[str, Mapping[str, Any]]
) -> tuple[list[Row], list[str]]:
    """Profil harian untuk hari yang punya candle di layar. `settings` = angka indikator `vp` dan/atau `tpo`."""
    if not settings or not times:
        return [], []
    notes: list[str] = []
    bounds: dict[int, tuple[int, int]] = {}
    for time in times:
        day = time // DAY_MS * DAY_MS
        low, high = bounds.get(day, (time, time))
        bounds[day] = (min(low, time), max(high, time))
    if len(bounds) > lp.MAX_DAYS:
        notes.append(
            f"Profil harian hanya digambar untuk {lp.MAX_DAYS} hari terakhir di layar. Kurangi jumlah candle untuk "
            "melihat hari yang lebih awal."
        )
    visible = [row for row in rows if times[0] // DAY_MS * DAY_MS <= row["open_time"] < end_ms]
    same = len(settings) == 2 and all(
        settings["vp"][name] == settings["tpo"][name] for name in ("ticks_per_row", "va_percent", "levels")
    )
    groups: list[tuple[Mapping[str, Any], dict[str, bool]]] = []
    if same:
        groups.append((settings["vp"], {"vp": True, "tpo": True, "both": True}))
    else:
        both = len(settings) == 2
        for key, params in settings.items():
            groups.append((params, {"vp": key == "vp", "tpo": key == "tpo", "both": both}))
    entries: list[Row] = []
    for params, show in groups:
        days = lp.day_profiles(
            visible,
            symbol=symbol,
            ticks_per_row=int(params["ticks_per_row"]),
            va_percent=int(params["va_percent"]),
            since_ms=times[0],
        )
        flags = {**show, "levels": bool(params["levels"])}
        for profile in days:
            if profile["day_ms"] not in bounds:
                continue
            low, high = bounds[profile["day_ms"]]
            entries.append(_profile_entry(profile, low, high, flags))
    return sorted(entries, key=lambda entry: entry["from"]), notes


_SEGMENT_HINT = "(perbesar chart sampai selnya terlihat)"


def session_gap(
    params: Mapping[str, Any], spans: Sequence[tuple[int, int]] | None = None
) -> tuple[int, list[str], list[str]]:
    """Mode Berjarak profil session: lebar tiap bagian (candle) dan bagian yang menempati ruang awal dan akhir.

    Mengembalikan `(lebar, bagian di awal session, bagian di akhir session)`. Bagiannya: `fp` (tabel footprint
    session), `tpo`, `lanes` (Volume Profile dan Delta), urut dari kiri. Posisinya dipilih pemilik lewat saklar
    `gap_fp_end`, `gap_tpo_end`, `gap_lanes_end` (nyala = akhir). Lebar 0 = profil menyatu dengan candle (tampilan
    lama): saklarnya mati, tidak ada bagian yang menyala, atau chartnya panel per jam atau per menit (`spans`;
    satu rentangnya bukan satu session).
    """
    on = {
        "fp": bool(params.get("fp_session")),
        "tpo": bool(params.get("tpo")),
        "lanes": bool(params.get("vp")) or bool(params.get("delta")),
    }
    defaults = ci.get("session").defaults()
    start: list[str] = []
    end: list[str] = []
    for name, key in ci.GAP_POSITION.items():
        if on[name]:
            (end if params.get(key, defaults[key]) else start).append(name)
    if not params.get("gap") or spans is not None or not (start or end):
        return 0, start, end
    return max(0, min(int(params.get("gap_bars", 0)), ci.MAX_GAP_BARS)), start, end


def gap_slots(gap: int, parts: Sequence[str]) -> int:
    """Jumlah slot kosong (candle) untuk satu ruang berisi `parts`, tiap bagian selebar `gap` kali bagiannya."""
    return gap * sum(ci.GAP_SHARE[name] for name in parts)


_DEV_LINES = (
    ("dev_vp", ("vp_poc", "vp_vah", "vp_val")),
    ("dev_vp_bull", ("vpbull_poc", "vpbull_vah", "vpbull_val")),
    ("dev_vp_bear", ("vpbear_poc", "vpbear_vah", "vpbear_val")),
    ("dev_tpo", ("tpo_poc", "tpo_vah", "tpo_val")),
    ("dev_median", ("tpo_median",)),
)
SOURCE_TEXT = {
    lp.SOURCE_TRADES: "transaksi (aggTrades): Bull dan Bear = sisi agresor",
    lp.SOURCE_CANDLE: "candle 1 menit: Bull dan Bear = arah candle",
    lp.SOURCE_MIXED: "campuran transaksi dan candle 1 menit",
}


def _developing(body: Mapping[str, Any], params: Mapping[str, Any], inside: list[int], tf_ms: int) -> Row | None:
    """Garis developing satu session untuk chart: satu titik per candle chart, nilainya saat candle itu DITUTUP.

    Sumbernya `dev` milik profil (`TPO_Developing` dari `Segmented_TPO`, satu baris per candle 1 menit). Untuk tiap
    candle chart diambil baris 1 menit TERAKHIR di dalam candle itu, jadi tidak ada data sesudah candle ditutup
    yang ikut. None bila tidak ada garis yang dinyalakan atau datanya tidak ada.

    Returns:
        `{"times": [detik], "<nama garis>": [harga atau None], ...}` hanya untuk garis yang dinyalakan.
    """
    dev = body.get("dev")
    names = [name for switch, group in _DEV_LINES if params.get(switch) for name in group]
    if not dev or not names or not inside:
        return None
    stamps = dev["time_ms"]
    opens = np.asarray(inside, dtype="int64")
    first = np.searchsorted(stamps, opens, side="left")
    last = np.searchsorted(stamps, opens + tf_ms, side="left") - 1
    keep = last >= first
    if not keep.any():
        return None
    picked = last[keep]
    out: Row = {"times": [int(time) // 1000 for time in opens[keep]]}
    for name in names:
        if name in dev:
            out[name] = [None if math.isnan(value) else round(value, 6) for value in dev[name][picked].tolist()]
    return out if len(out) > 1 else None


def _profile_body(
    params: Mapping[str, Any],
    rows: list[Row],
    symbol: str,
    times: list[int],
    tf_ms: int,
    left: int,
    right: int,
    row_start: int,
    row_stop: int,
    clipped: bool = False,
    trades: Any = None,
    **extra: Any,
) -> tuple[Row | None, list[str]]:
    """Isi satu profil tata letak Research (dipakai profil rentang dan profil session) dan keterangannya.

    Args:
        left, right: Waktu buka candle chart pertama dan terakhir yang ditempati profil di layar.
        row_start, row_stop: Candle 1 menit `[row_start, row_stop)` yang dihitung.
        clipped: True = rentangnya terpotong tepi layar (ditulis di keterangan).
        trades: Pembaca data transaksi (`TradeDays`). Hanya dipakai bila saklar `trades` profil itu nyala.
        extra: Isi tambahan untuk chart (mis. `id`, `range`, `fixed`).

    Isi untuk chart = profil (`_profile_entry`) ditambah `fp_session` (footprint seluruh rentang), `prints`
    (footprint tiap candle), `dev` (garis developing), `median` (garis median), dan `zones` (zona imbalance),
    masing-masing hanya bila dinyalakan, serta `source` dan `sources` (sumber volume yang benar-benar dipakai tiap
    bagian). None bila candle 1 menitnya tidak cukup.
    """
    asked = int(params["ticks_per_row"])
    va_percent = int(params["va_percent"])
    trades = trades if params.get("trades", True) else None
    body: Row | None = lp.range_profile(
        rows, symbol=symbol, start_ms=row_start, end_ms=row_stop, ticks_per_row=asked, va_percent=va_percent,
        fit_rows=True, trades=trades, dev_split=bool(params.get("dev_vp_bull") or params.get("dev_vp_bear")),
    )  # fmt: skip
    if body is None:
        return None, []
    show: dict[str, Any] = {
        "vp": bool(params["vp"]),
        "tpo": bool(params["tpo"]),
        "delta": bool(params["delta"]),
        "both": bool(params["vp"]) and bool(params["tpo"]),
        "levels": bool(params["levels"]),
    }
    if params.get("fp_dynamic"):  # footprint gaya dinamis; tanpa kunci ini chart memakai gaya statis (bawaan)
        show["fp_dynamic"] = True
    known = set(times)
    if left not in known:
        left = min(times, key=lambda time: abs(time - left))
    if right not in known:
        right = min(times, key=lambda time: abs(time - right))
    entry = _profile_entry(body, left, right, show, span=(right - left + tf_ms) // 1000, **extra)
    entry["source"] = body["source"]
    sources = {body["source"]} if show["vp"] or show["delta"] else set()  # sumber tiap bagian yang DIGAMBAR
    remarks: list[str] = []
    inside = [time for time in times if left <= time <= right]
    lines = _developing(body, params, inside, tf_ms)
    if lines is not None:
        entry["dev"] = lines
    if params.get("median"):
        entry["median"] = round(float(session_median(body["high"], body["low"])), 6)
    if body["ticks_per_row"] != asked:
        remarks.append(
            f"dipakai {body['ticks_per_row']} tick per baris (diminta {asked}: rentang ini menjadi lebih dari "
            f"{lp.MAX_ROWS_PER_DAY} baris harga)"
        )
    if body["parts"] != 1:
        remarks.append(f"gabungan {body['parts']} potong 24 jam")
    if clipped:
        remarks.append("terpotong tepi layar")
    ratio = int(params["imb_pct"]) / 100.0
    zoned = bool(params.get("imb_zone"))
    if params["fp_session"] or zoned:
        wanted = int(params["fp_session_ticks"])
        whole: Row | None = body
        if wanted != body["ticks_per_row"]:
            whole = lp.range_profile(
                rows, symbol=symbol, start_ms=row_start, end_ms=row_stop, ticks_per_row=wanted,
                va_percent=va_percent, fit_rows=True, trades=trades,
            )  # fmt: skip
        if whole is not None:
            sources.add(whole["source"])
        if whole is not None and zoned:
            zones = lp.range_zones(whole, ratio, row_stop)
            edge = right + tf_ms  # zona tidak digambar melewati candle terakhir profil di layar
            entry["zones"] = [
                {
                    "side": zone["side"],
                    "price": zone["price"],
                    "from": zone["from_ms"] // 1000,
                    "to": min(zone["to_ms"], edge) // 1000,
                }
                for zone in zones
                if zone["from_ms"] < edge
            ]
            entry["zone_size"] = whole["row_size"]
            remarks.append(
                f"{len(entry['zones'])} zona imbalance"
                + (f" (paling banyak {lp.MAX_ZONES})" if len(zones) >= lp.MAX_ZONES else "")
            )
        if whole is not None and params["fp_session"]:
            entry["fp_session"] = {
                **lp.footprint_rows(whole["prices"], whole["vp_bull"], whole["vp_bear"], whole["row_size"], ratio),
                "ticks": whole["ticks_per_row"],  # untuk saran angka di chart bila barisnya terlalu tipis
            }
            if whole["ticks_per_row"] != wanted:
                remarks.append(f"footprint session memakai {whole['ticks_per_row']} tick per baris (diminta {wanted})")
    if params["fp_segment"]:
        try:
            prints, skipped = lp.range_footprints(
                rows,
                symbol=symbol,
                times_ms=inside,
                chart_ms=tf_ms,
                ticks_per_row=int(params["fp_ticks"]),
                ratio=ratio,
                va_percent=va_percent,
                trades=trades,
            )
        except lp.ProfileError as exc:
            prints, skipped = [], 0
            remarks.append(f"footprint segment tidak digambar: {exc}")
        else:
            remarks.append(f"footprint segment {len(prints)} candle {_SEGMENT_HINT}")
        if skipped:
            remarks.append(
                f"{skipped} candle dilewati (lebih dari {lp.MAX_FOOTPRINT_ROWS} baris; perbesar tick segment)"
            )
        sources.update(row.pop("source") for row in prints)
        entry["prints"] = [{"time": row.pop("time_ms") // 1000, **row} for row in prints]
    entry["sources"] = sorted(sources)
    return entry, remarks


def _source_remark(used: Iterable[str], asked: bool) -> str:
    """Kalimat legenda tentang sumber volume yang benar-benar dipakai. Kosong bila tidak ada yang digambar."""
    kinds = set(used)
    if not kinds:
        return ""
    if kinds == {lp.SOURCE_TRADES}:
        return f"sumber volume: {SOURCE_TEXT[lp.SOURCE_TRADES]}"
    if kinds == {lp.SOURCE_CANDLE}:
        why = "berkas aggTrades tidak ada untuk tanggal ini" if asked else "data transaksi dimatikan"
        return f"sumber volume: {SOURCE_TEXT[lp.SOURCE_CANDLE]} ({why})"
    return f"sumber volume: {SOURCE_TEXT[lp.SOURCE_MIXED]} (berkas aggTrades hanya ada untuk sebagian tanggal)"


def _range_profile(
    item: Mapping[str, Any],
    rows: list[Row],
    symbol: str,
    times: list[int],
    tf_ms: int,
    end_ms: int,
    trades: Any = None,
) -> tuple[Row | None, str]:
    """Profil satu rentang. Mengembalikan `(isi untuk chart, keterangan)`; isi None bila tidak bisa digambar."""
    params = {**ci.get("range").defaults(), **item["params"]}  # rentang lama belum punya angka footprint
    start, last = int(params["from_ms"]), int(params["to_ms"])
    label = f"{_wita(start)} sampai {_wita(last + tf_ms)} WITA"
    if not times or last < times[0] or start > times[-1]:
        return None, f"{label} (di luar layar)"
    left, right = max(start, times[0]), min(last, times[-1])
    stop = min(right + tf_ms, end_ms)
    entry, remarks = _profile_body(
        params, rows, symbol, times, tf_ms, left, right, left, stop, (left, right) != (start, last),
        trades=trades, id=item["id"], range=True,
    )  # fmt: skip
    if entry is None:
        return None, f"{label} (candle 1 menit tidak cukup)"
    origin = _source_remark(entry["sources"], bool(params["trades"]))
    return entry, " · ".join([label, *remarks, *([origin] if origin else [])])


def _gamma_strikes(
    item: Row, data_dir: Path | str, symbol: str, times_ms: Sequence[int], tf_ms: int
) -> tuple[Row | None, str]:
    """Profil gamma per strike untuk candle di layar. Mengembalikan (isi untuk chart atau None, keterangan).

    Tiap candle memakai potret opsi TERAKHIR yang diambil sebelum candle itu tutup dan umurnya tidak lebih dari
    satu candle (atau satu jam untuk candle yang lebih pendek): aturan `metrics_store.align`, sama dengan garis net
    GEX. Potret sesudah candle tutup tidak pernah dipakai. Angka dikirim dalam juta USDT per gerak harga 1%.
    """
    # Isian bawaan dulu: indikator yang disimpan sebelum sebuah isian ditambahkan tetap bisa digambar.
    params = {**ci.get(ci.GEX_STRIKES).defaults(), **item["params"]}
    reach = max(tf_ms, option_store.HOUR_MS)
    first, last = int(times_ms[0]) + tf_ms - reach, int(times_ms[-1]) + tf_ms
    # Store opsi dibaca per hari UTC penuh; baris di luar `[first, last)` dibuang sebelum dihitung.
    contracts = option_store.read_contracts(data_dir, symbol, first // DAY_MS * DAY_MS, -(-last // DAY_MS) * DAY_MS)
    contracts = contracts[contracts[metrics_store.TIME].between(first, last - 1)]
    table = option_store.strike_table(contracts)
    if table.empty:
        return None, ci.GEX_MISSING
    stamps = np.unique(table[metrics_store.TIME].to_numpy(dtype="int64"))
    slots = pd.DataFrame({metrics_store.TIME: stamps, "slot": np.arange(len(stamps), dtype=float)})
    slot = metrics_store.align(slots, list(times_ms), tf_ms, columns=("slot",), spacing_ms=option_store.HOUR_MS)[
        "slot"
    ].to_numpy(dtype=float)
    used = sorted({int(value) for value in slot if math.isfinite(value)})
    if not used:
        return None, ci.GEX_MISSING
    order = {position: index for index, position in enumerate(used)}
    span = float(params["span"]) / 100.0
    snaps: list[Row] = []
    groups = {int(stamp): rows for stamp, rows in table.groupby(metrics_store.TIME, sort=False)}
    for position in used:
        stamp = int(stamps[position])
        rows = groups[stamp]
        spot = float(rows["spot"].iloc[0])
        near = rows[(rows["strike"] - spot).abs() <= span * spot]
        snaps.append(
            {
                "time": stamp // 1000,
                "label": _wita(stamp),
                "spot": round(spot, 2),
                "strikes": [float(value) for value in near["strike"]],
                "call": [round(float(value) / 1e6, 4) for value in near["call_gex"]],
                "put": [round(float(value) / 1e6, 4) for value in near["put_gex"]],
                "net_all": round(float(rows[option_store.NET].sum()) / 1e6, 4),
            }
        )
    at = [
        [int(time) // 1000, order[int(value)]]
        for time, value in zip(times_ms, slot, strict=True)
        if math.isfinite(value)
    ]
    body = {
        "group": item["id"],
        "width": float(params["width"]),
        "split": bool(params["split"]),
        "fit": bool(params["fit"]),
        "snaps": snaps,
        "at": at,
    }
    return body, f"{stv.whole(len(snaps))} potret, {stv.whole(len(at))} dari {stv.whole(len(times_ms))} candle"


def _session_profiles(
    item: Mapping[str, Any],
    rows: list[Row],
    symbol: str,
    times: list[int],
    tf_ms: int,
    end_ms: int,
    trades: Any = None,
    spans: Sequence[tuple[int, int]] | None = None,
) -> tuple[list[Row], str]:
    """Profil tata letak Research untuk tiap session (hari UTC = 08.00 WITA) yang punya candle di layar.

    Bila `spans` diisi (panel per jam dan per menit), profil dihitung untuk tiap rentang `[awal, akhir)` itu, bukan
    per hari: satu rentang = satu deret blok yang berurutan, jadi blok yang tidak berurutan tidak saling tercampur.

    Tiap session dihitung dari awal harinya sampai akhir harinya, tetapi tidak melewati tepi kanan layar
    (`end_ms`), jadi session terakhir di layar bisa belum satu hari penuh. Paling banyak `lp.MAX_DAYS` session
    terakhir. Mengembalikan `(isi untuk chart, keterangan)`; tiap isi bertanda `fixed` (tidak bisa diseret).

    Raises:
        lp.ProfileError: Angka profil tidak bisa dipakai.
    """
    params = {**ci.get("session").defaults(), **item["params"]}
    # Tick TPO boleh berbeda dari tick Volume Profile (seperti di tab Research). Bila berbeda, TPO dihitung sendiri
    # dan dikirim sebagai isi kedua untuk session yang sama; bila sama, satu hitungan dipakai untuk semuanya.
    split = bool(params["tpo"]) and int(params["tpo_ticks"]) != int(params["ticks_per_row"])
    # Garis developing TPO ikut hitungan TPO; garis developing VP, median, dan zona imbalance ikut hitungan utama.
    main = {**params, "tpo": False, "dev_tpo": False} if split else params
    main_names = (
        "vp", "delta", "fp_session", "fp_segment", "imb_zone", "dev_vp", "dev_vp_bull", "dev_vp_bear", "median",
        "dev_median",
    )  # fmt: skip
    main_on = not split or any(bool(main[name]) for name in main_names)
    tpo_only = {**params, "ticks_per_row": int(params["tpo_ticks"]), **dict.fromkeys(main_names, False)}
    days: dict[int, list[int]] = {}
    stops: dict[int, int] = {}
    if spans is None:
        for time in times:
            days.setdefault(time // DAY_MS * DAY_MS, []).append(time)
        stops = {day: day + DAY_MS for day in days}
    else:
        for first, last in spans:
            held = [time for time in times if first <= time < last]
            if held:
                days[first], stops[first] = held, last
    unit = "session" if spans is None else "rentang blok"
    # Daftar bagian sama untuk isi utama dan isi TPO (tick TPO berbeda), supaya keduanya memakai petak yang sama.
    gap, gap_start, gap_end = session_gap(params, spans)
    remarks: list[str] = []
    picked = sorted(days)
    if len(picked) > lp.MAX_DAYS:
        picked = picked[-lp.MAX_DAYS :]
        remarks.append(f"hanya {lp.MAX_DAYS} {unit} terakhir di layar")
    entries: list[Row] = []
    printed = 0
    sessions = 0
    zones = 0
    used: dict[str, int] = {}  # sumber volume -> jumlah session yang memakainya
    for day in picked:
        inside = days[day]
        stop = min(stops[day], end_ms)
        drawn = False
        if main_on:
            entry, notes = _profile_body(
                main, rows, symbol, times, tf_ms, inside[0], inside[-1], day, stop,
                trades=trades, id=f"{item['id']}@{day // 1000}", range=True, fixed=True,
            )  # fmt: skip
            if entry is not None:
                drawn = True
                if gap:  # hanya ditulis bila menyala, supaya isi lama tidak berubah
                    entry["show"].update(gap=gap, gap_start=gap_start, gap_end=gap_end)
                entries.append(entry)
                for origin in entry["sources"]:
                    used[origin] = used.get(origin, 0) + 1
                for note in notes:
                    if note.endswith(_SEGMENT_HINT):  # jumlah candle footprint dijumlahkan, bukan ditulis per session
                        printed += len(entry["prints"])
                    elif "zona imbalance" in note:  # dijumlahkan juga
                        zones += len(entry["zones"])
                    elif note not in remarks:
                        remarks.append(note)
        if split:
            entry, notes = _profile_body(
                tpo_only, rows, symbol, times, tf_ms, inside[0], inside[-1], day, stop,
                id=f"{item['id']}t@{day // 1000}", range=True, fixed=True,
            )  # fmt: skip
            if entry is not None:
                drawn = True
                entry["show"]["both"] = bool(params["vp"])  # label level TPO digeser agar tidak menimpa label VP
                if gap:  # hanya ditulis bila menyala, supaya isi lama tidak berubah
                    entry["show"].update(gap=gap, gap_start=gap_start, gap_end=gap_end)
                entries.append(entry)
                for note in notes:
                    if f"TPO: {note}" not in remarks:
                        remarks.append(f"TPO: {note}")
        sessions += 1 if drawn else 0
    if printed:
        remarks.append(f"footprint segment {printed} candle {_SEGMENT_HINT}")
    if zones:
        remarks.append(f"{zones} zona imbalance")
    if len(used) > 1:
        with_trades = used.get(lp.SOURCE_TRADES, 0) + used.get(lp.SOURCE_MIXED, 0)
        remarks.append(
            f"sumber volume: transaksi (aggTrades) untuk {with_trades} session, candle 1 menit untuk session lain"
        )
    elif used:
        remarks.append(_source_remark(used, bool(params["trades"])))
    return entries, " · ".join([f"{sessions} {unit}", *remarks])


# Saklar profil session yang gambarnya dihitung dari candle 1 menit (garis open session tidak termasuk).
SESSION_PARTS = (
    "vp", "delta", "tpo", "fp_session", "fp_segment", "imb_zone", "dev_vp", "dev_vp_bull", "dev_vp_bear", "dev_tpo",
    "median", "dev_median",
)  # fmt: skip


def session_parts_on(params: Mapping[str, Any]) -> bool:
    """True bila ada bagian profil session yang menyala (selain garis open session)."""
    merged = {**ci.get("session").defaults(), **params}
    return any(bool(merged[name]) for name in SESSION_PARTS)


def days_window(days: Iterable[Any]) -> tuple[int, int]:
    """Jendela `[awal hari pertama, akhir hari terakhir)` dalam milidetik dari tanggal pilihan navigator.

    Args:
        days: Teks ISO awal session tiap tanggal (mis. `2021-01-05T08:00:00+08:00`). Tanggal tanpa zona waktu
            dibaca sebagai hari yang mulai 08.00 WITA (= 00.00 UTC). Urutan bebas; tanggal yang tidak berurutan
            menghasilkan satu jendela dari yang paling awal sampai yang paling akhir.

    Raises:
        SimError: Tidak ada tanggal, atau teksnya tidak dikenal.
    """
    starts: list[int] = []
    for day in days:
        try:
            moment = datetime.fromisoformat(str(day).strip())
        except ValueError:
            raise SimError("Tanggal dari navigator tidak dikenal.") from None
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=UTC)
        starts.append(int(moment.timestamp() * 1000) // DAY_MS * DAY_MS)
    if not starts:
        raise SimError("Belum ada tanggal yang dipilih di navigator.")
    return min(starts), max(starts) + DAY_MS


def _date_window(window: Any, tf_ms: int, span: tuple[int, int], limit: int = MAX_BARS) -> tuple[int, int, bool]:
    """Jendela tanggal dipotong ke rentang data catatan dan ke `limit` candle. Nilai ketiga: True bila dipotong."""
    try:
        start, end = int(window[0]), int(window[1])
    except (TypeError, ValueError, IndexError):
        raise SimError("Jendela tanggal tidak dikenal.") from None
    lo = -(-span[0] // tf_ms) * tf_ms
    hi = span[1] // tf_ms * tf_ms
    start = max(start // tf_ms * tf_ms, lo)
    end = min(-(-end // tf_ms) * tf_ms, hi)
    if end <= start:
        raise SimError(
            f"Tanggal itu di luar data catatan ini ({_wita(span[0])} sampai {_wita(span[1])} WITA). "
            "Pilih tanggal di dalam rentang itu, atau pindah ke chart Bebas untuk melihat tanggal lain."
        )
    if (end - start) // tf_ms > limit:
        return start, start + limit * tf_ms, True
    return start, end, False


def _newest_ms(symbol: str, market: str, data_dir: str | Path | None) -> int:
    """Akhir candle 1 menit terbaru di store yang berada di luar holdout (milidetik).

    Berkas harian di dalam holdout dilewati dari namanya saja; isinya tidak dibaca.

    Raises:
        SimError: Belum ada candle 1 menit di luar holdout.
    """
    folder = kline_folder(data_dir or DEFAULT_DATA_DIR, symbol, market, "1m")
    days: list[int] = []
    for path in folder.glob("*.parquet") if folder.is_dir() else ():
        try:
            day = datetime.strptime(path.stem, "%Y-%m-%d").replace(tzinfo=UTC)
        except ValueError:
            continue
        start = int(day.timestamp() * 1000)
        if not PROJECT_HOLDOUT.overlaps(start, start + DAY_MS):
            days.append(start)
    if not days:
        raise SimError(
            f"Candle 1 menit {symbol} ({market}) belum ada di store. Unduh dulu lewat tab Download (data publik, "
            "tanpa API key)."
        )
    newest = max(days)
    frame, _ = _minutes(symbol, market, newest, newest + DAY_MS, data_dir)
    return int(frame["open_time"].max()) + MINUTE_MS


def _free_window(window: Any, tf_ms: int, limit: int = MAX_BARS) -> tuple[int, int, list[str]]:
    """Jendela chart bebas: bebas di tanggal mana pun, kecuali holdout. Nilai ketiga: keterangan bila dipotong.

    Jendela yang menyentuh holdout dipotong ke bagian di luarnya; yang seluruhnya di dalam holdout ditolak.

    Raises:
        SimError: Jendela tidak dikenal, kosong, atau seluruhnya di dalam holdout.
    """
    try:
        start, end = int(window[0]), int(window[1])
    except (TypeError, ValueError, IndexError):
        raise SimError("Jendela tanggal tidak dikenal.") from None
    start = max(start // tf_ms * tf_ms, 0)
    end = -(-end // tf_ms) * tf_ms
    notes: list[str] = []
    lock_lo, lock_hi = PROJECT_HOLDOUT.start_ms, PROJECT_HOLDOUT.end_ms
    if end > start and PROJECT_HOLDOUT.overlaps(start, end):
        if start < lock_lo:
            end = lock_lo // tf_ms * tf_ms
        else:
            start = -(-lock_hi // tf_ms) * tf_ms
        if end <= start:
            raise SimError(
                f"Tanggal itu di dalam holdout ({PROJECT_HOLDOUT.label}). Holdout terkunci sampai evaluasi final; "
                "pilih tanggal sebelum atau sesudahnya."
            )
        notes.append(
            f"Rentang dipotong di batas holdout ({PROJECT_HOLDOUT.label}); candle holdout tidak dibaca dan tidak "
            "digambar."
        )
    if end <= start:
        raise SimError("Rentang tanggal kosong. Pilih tanggal lain.")
    if (end - start) // tf_ms > limit:
        end = start + limit * tf_ms
        notes.append(f"Rentang dipotong menjadi {limit} candle pertama (batas layar).")
    return start, end, notes


def free_shift(start_ms: int, end_ms: int, bars: int, tf_ms: int, by: int) -> tuple[int, int]:
    """Jendela satu layar sebelum (`by` negatif) atau sesudah layar `[start_ms, end_ms)` di chart bebas.

    Holdout dilompati: layar yang akan menyentuhnya diganti layar terakhir sebelum holdout atau layar pertama
    sesudahnya, searah dengan geseran.
    """
    width = max(int(bars), 1) * tf_ms
    before = PROJECT_HOLDOUT.start_ms // tf_ms * tf_ms
    after = -(-PROJECT_HOLDOUT.end_ms // tf_ms) * tf_ms
    lo, hi = (start_ms - width, start_ms) if by < 0 else (end_ms, end_ms + width)
    if not PROJECT_HOLDOUT.overlaps(lo, hi):
        return lo, hi
    if by < 0:
        return (after, after + width) if start_ms > after else (before - width, before)
    return (before - width, before) if end_ms < before else (after, after + width)


def day_text(day_ms: int) -> str:
    """Nama session untuk layar, mis. `2024-01-05 (mulai 08.00 WITA)`."""
    return f"{_wita(day_ms)[:10]} (mulai 08.00 WITA)"


def block_spans(day_ms: int, block_minutes: int, blocks: Iterable[int] | None = None) -> list[tuple[int, int]]:
    """Rentang waktu `[awal, akhir)` (milidetik) untuk blok terpilih di satu session; blok berurutan digabung.

    Args:
        day_ms: Awal session (00.00 UTC = 08.00 WITA) dalam milidetik.
        block_minutes: Ukuran satu blok dalam menit (1 sampai 1440).
        blocks: Nomor blok (0 = blok pertama session). None = seluruh session. Nomor di luar session dibuang.

    Contoh: blok 60 menit, pilihan `[0, 1, 5]` menghasilkan dua rentang: 08.00-10.00 dan 13.00-14.00 WITA.

    Raises:
        SimError: Awal session bukan batas hari, atau ukuran blok di luar batas.
    """
    if isinstance(day_ms, bool) or not isinstance(day_ms, int) or day_ms % DAY_MS:
        raise SimError("Session tidak dikenal (awal session harus 08.00 WITA).")
    if isinstance(block_minutes, bool) or not isinstance(block_minutes, int) or not 1 <= block_minutes <= 1440:
        raise SimError("Ukuran blok diisi 1 sampai 1440 menit.")
    if blocks is None:
        return [(day_ms, day_ms + DAY_MS)]
    out: list[tuple[int, int]] = []
    for block in sorted({int(block) for block in blocks if 0 <= int(block) * block_minutes < 1440}):
        first = day_ms + block * block_minutes * MINUTE_MS
        last = min(first + block_minutes * MINUTE_MS, day_ms + DAY_MS)
        if out and out[-1][1] == first:
            out[-1] = (out[-1][0], last)
        else:
            out.append((first, last))
    return out


def draw_items(
    items: Sequence[Mapping[str, Any]],
    frame: pd.DataFrame,
    keep: np.ndarray,
    times_ms: list[int],
    tf_ms: int,
    end_ms: int,
    *,
    symbol: str,
    minute_rows: list[Row],
    trade_days: Any = None,
    spans: Sequence[tuple[int, int]] | None = None,
    data_dir: str | Path | None = None,
    first_pane: int = 0,
    strategy: Any = None,
) -> Row:
    """Hitung semua indikator terpasang untuk satu layar candle. Dipakai chart Simulasi dan chart live Execution.

    Args:
        items: Indikator terpasang (`new_item`), urut seperti di legenda.
        frame: Candle di timeframe chart, termasuk riwayat sebelum layar (untuk pemanasan indikator).
        keep: Penanda baris `frame` yang digambar di layar.
        times_ms: Waktu buka candle yang digambar (milidetik), urut.
        tf_ms: Panjang satu candle chart. `end_ms`: tepi kanan layar (profil tidak menghitung melewatinya).
        minute_rows: Candle 1 menit untuk profil (bentuk baris `live_profile`).
        trade_days: Pembaca data transaksi untuk profil (`TradeDays`), atau None = profil dari candle 1 menit.
        first_pane: Panel di bawah harga yang sudah terpakai (mis. volume delta, ekuitas). Indikator berpanel
            sendiri menempati panel sesudahnya.
        strategy: `fungsi(entry, item, visible) -> (garis, catatan)` untuk indikator "Garis strategi". None = chart
            tidak terikat catatan pengujian, garisnya tidak digambar.

    Mengembalikan dict: `legend`, `overlays`, `drawings`, `ranges`, `strikes`, `profile_settings` (setting Volume
    Profile dan TPO harian yang menyala), `series` (batang bawaan yang diminta nyala atau mati), `opens` (garis
    open session, lihat `session_opens`), `session_gap` (slot kosong sesudah tiap session, lihat `session_gap`), dan
    `notes`.
    """
    items = [dict(item) for item in items]
    minutes = tf_ms // MINUTE_MS
    times = np.asarray(times_ms, dtype="int64") // 1000
    has_taker = "taker_buy_base" in frame.columns
    notes: list[str] = []
    legend: list[Row] = []
    overlays: list[Row] = []
    drawings: list[Row] = []
    ranges: list[Row] = []
    strikes: Row | None = None
    opens: list[Row] = []
    gap = 0  # lebar tiap bagian profil session di mode Berjarak (candle); 0 = menyatu
    gap_start = gap_end = 0  # slot kosong sebelum candle pertama dan sesudah candle terakhir tiap session
    profile_settings: dict[str, Mapping[str, Any]] = {}
    switches: dict[str, bool] = {}
    pane = first_pane
    color_index = 0
    for item in items:
        indicator = ci.get(item["key"])
        params = item["params"]
        visible = bool(item.get("visible", True))
        entry: Row = {
            "id": item["id"],
            "key": item["key"],
            "title": indicator.label(params),
            "detail": "",
            "color": "#b2b5be",
            "visible": visible,
            "settings": bool(indicator.params),
            "problem": False,  # True = tidak digambar; `detail` memuat sebabnya
        }
        legend.append(entry)
        if indicator.kind == ci.KIND_SERIES:
            if visible:
                switches[item["key"]] = True
                if item["key"] == "delta" and not has_taker:
                    entry["detail"] = "kolom taker buy tidak ada di candle store"
                    entry["problem"] = True
                    switches["delta"] = False
            continue
        if indicator.kind == ci.KIND_PROFILE:
            entry["color"] = "#f5a623" if item["key"] == "tpo" else UP
            if visible:
                profile_settings[item["key"]] = params
            continue
        if indicator.kind == ci.KIND_RANGE:
            entry["color"] = PALETTE[0]
            reason = "candle 1 menit tidak cukup"  # ditulis di batang judul rentang bila profilnya tidak ada
            try:
                body, detail = _range_profile(item, minute_rows, symbol, times_ms, tf_ms, end_ms, trade_days)
            except lp.ProfileError as exc:
                body, detail = None, str(exc)
                reason = detail
            entry["detail"] = detail
            entry["problem"] = visible and body is None
            bounds = {"id": item["id"], "from": int(params["from_ms"]) // 1000, "to": int(params["to_ms"]) // 1000}
            if visible and body is not None:
                ranges.append(body)
            elif visible and int(params["to_ms"]) >= times_ms[0] and int(params["from_ms"]) <= times_ms[-1]:
                ranges.append(
                    {**bounds, "from": body["from"] if body else bounds["from"], "empty": True, "reason": reason}
                )
            continue
        if indicator.kind == ci.KIND_SESSION:
            entry["color"] = PALETTE[0]
            if visible and params.get("open_line"):
                opens = session_opens(frame, times_ms, minute_rows)
            if visible and not session_parts_on(params):  # semua bagian profil mati: tidak ada yang dihitung
                entry["detail"] = f"garis open {len(opens)} session" if params.get("open_line") else "semua bagian mati"
                continue
            if visible:
                try:
                    bodies, entry["detail"] = _session_profiles(
                        item, minute_rows, symbol, times_ms, tf_ms, end_ms, trade_days, spans
                    )
                except lp.ProfileError as exc:
                    bodies, entry["detail"] = [], f"tidak digambar: {exc}"
                    entry["problem"] = True
                ranges.extend(bodies)
                if bodies:
                    gap, parts_start, parts_end = session_gap(params, spans)
                    gap_start, gap_end = gap_slots(gap, parts_start), gap_slots(gap, parts_end)
            continue
        if indicator.kind == ci.KIND_STRIKES:
            entry["color"] = UP
            if visible:
                strikes, entry["detail"] = _gamma_strikes(item, data_dir or DEFAULT_DATA_DIR, symbol, times_ms, tf_ms)
                entry["problem"] = strikes is None
            continue
        if indicator.kind == ci.KIND_STRATEGY:
            if strategy is None:
                entry["color"] = NEUTRAL
                entry["title"] = "Garis strategi"
                entry["detail"] = "tidak digambar: chart ini tidak terikat catatan pengujian"
                entry["problem"] = visible
            else:
                lines, extra = strategy(entry, item, visible)
                overlays.extend(lines)
                notes.extend(extra)
            continue

        color = PALETTE[color_index % len(PALETTE)]
        color_index += 1
        entry["color"] = color
        if not visible:
            continue
        if indicator.kind == ci.KIND_SCRIPT:
            try:
                result = kit_script.run(indicator.script, frame, params, timeframe_minutes=minutes)
                drawn = kit_render.to_chart(result, keep, fallback_color=color)
            except Exception as exc:  # skrip milik pemilik bisa gagal dengan cara apa pun; chart tidak boleh ikut mati
                entry["detail"] = f"tidak bisa dihitung: {type(exc).__name__}: {exc}"
                entry["problem"] = True
                continue
            own_plots = [plot for plot in drawn["plots"] if not plot["overlay"]]
            if own_plots:
                pane += 1
            anchor = ""
            for index, plot in enumerate(drawn["plots"]):
                first_own = bool(own_plots) and plot is own_plots[0]
                if first_own:
                    anchor = f"{item['id']}-{index}"
                overlays.append(
                    {
                        "id": f"{item['id']}-{index}",
                        "group": item["id"],
                        "name": plot["title"],
                        "title": indicator.label(params) if first_own else "",
                        "pane": 0 if plot["overlay"] else pane,
                        "color": plot["color"],
                        "dashed": plot["line_style"] == "dashed",
                        "width": plot["width"],
                        "style": plot["style"],
                        "line_style": plot["line_style"],
                        "base": plot["base"],
                        "data": plot["data"],
                        "levels": [],
                    }
                )
            for name, where, anchor_id in (("price", 0, ""), ("own", pane, anchor)):
                layer = drawn[name]
                if any(layer.values()):
                    drawings.append({"group": item["id"], "pane": where, "anchor": anchor_id, **layer})
            if drawn["plots"]:
                entry["color"] = drawn["plots"][0]["color"]
            counts = [f"{count} {name}" for name, count in drawn["counts"].items() if count and name != "plots"]
            entry["detail"] = ", ".join(counts)
            if kit_script.get(indicator.script).repaints:
                entry["detail"] = ("repaint; " + entry["detail"]).rstrip("; ")
            notes.extend(f"{indicator.name}: {note}" for note in result.notes)
            continue
        if item["key"] == "cvd":  # candle (rumus tab Research), bukan garis
            entry["color"] = UP
            try:
                cvd = ci.cvd_candles(frame, params, minute_rows, tf_ms)
            except (ci.IndicatorError, KeyError, ValueError, TypeError) as exc:
                entry["detail"] = f"tidak bisa dihitung: {exc}"
                entry["problem"] = True
                continue
            pane += 1
            overlays.append(
                {
                    "id": f"{item['id']}-0",
                    "group": item["id"],
                    "name": "CVD",
                    "title": indicator.label(params),
                    "pane": pane,
                    "color": UP,
                    "dashed": False,
                    "width": 1,
                    "style": "candle",
                    "data": _candle_points(times, cvd, keep),
                    "levels": [],
                }
            )
            continue
        try:
            computed = ci.compute(item["key"], frame, params)
        except (ci.IndicatorError, KeyError, ValueError, TypeError) as exc:
            entry["detail"] = f"tidak bisa dihitung: {exc}"
            entry["problem"] = True
            continue
        own_pane = indicator.pane == ci.PANE_OWN
        if own_pane:
            pane += 1
        for index, (name, series) in enumerate(computed.items()):
            overlays.append(
                {
                    "id": f"{item['id']}-{index}",
                    "group": item["id"],
                    "name": name,
                    "title": indicator.label(params) if own_pane and index == 0 else "",
                    "pane": pane if own_pane else 0,
                    "color": color,
                    "dashed": name in indicator.dashed,
                    "width": 1 if name in indicator.dashed else 2,
                    "data": _points(times, series, keep),
                    "levels": [{"price": level.value, "title": level.title} for level in indicator.level_lines(params)]
                    if own_pane and index == 0
                    else [],
                }
            )
        if item["key"] == "aggression" and not has_taker:
            entry["detail"] = "kolom taker buy tidak ada di candle store"
            entry["problem"] = True

    return {
        "legend": legend,
        "overlays": overlays,
        "drawings": drawings,
        "ranges": ranges,
        "strikes": strikes,
        "profile_settings": profile_settings,
        "series": switches,
        "opens": opens,
        "session_gap": gap,
        "session_gap_start": gap_start,
        "session_gap_end": gap_end,
        "notes": notes,
    }


def build(
    records: Iterable[Mapping[str, Any]],
    run_id: str,
    *,
    trade_no: int = 1,
    bars: int = DEFAULT_BARS,
    active: Iterable[Mapping[str, Any]] = (),
    wheel: bool = True,
    window: tuple[int, int] | None = None,
    timeframe: int | None = None,
    spans: Sequence[tuple[int, int]] | None = None,
    runs_root: str | Path | None = None,
    data_dir: str | Path | None = None,
    free_symbol: str | None = None,
) -> Row:
    """Semua yang dibutuhkan layar untuk satu jendela simulasi.

    Args:
        records: Catatan test tracker (`strategy_view.read_records`).
        run_id: Nomor catatan yang arsipnya digambar.
        trade_no: Nomor trade (1..N, urut waktu masuk) yang ditaruh di tengah layar.
        bars: Jumlah candle di layar (`MIN_BARS` sampai `MAX_BARS`).
        active: Indikator terpasang (`new_item`).
        wheel: Roda mouse men-zoom chart.
        window: Jendela tanggal `[awal, akhir)` dalam milidetik (`days_window`). Bila diisi, layar memuat jendela
            itu (bukan `bars` candle di sekitar trade) dan `trade_no` diganti trade pertama di jendela itu.
        timeframe: Timeframe chart dalam menit, bebas 1 sampai `MAX_TIMEFRAME`. None = timeframe catatan. Trade
            arsip tidak berubah (tetap hasil pengujian di timeframe catatan); hanya candle dan indikator yang
            digambar di timeframe ini. Garis strategi selalu dihitung di timeframe catatan.
        spans: Untuk panel per jam dan per menit (`block_spans`): hanya candle di dalam rentang-rentang ini yang
            digambar (rentang boleh tidak berurutan), profil session dihitung per rentang, dan `window` diabaikan.
            Indikator tetap dihitung dari riwayat penuh sebelum candle itu, sama seperti chart utama.
        free_symbol: Coin chart Bebas. None = coin aktif dari pemilih coin (`coin_store.active`).

    Mengembalikan dict: `payload` (kiriman ke `NumoraLive.setData`), `head` (ringkasan teks), `legend` (baris
    indikator di chart), `rows` (tabel trade di layar), `notes`, `trade_no`, `total`, `bars`.

    Raises:
        SimError: Catatan, arsip, atau candle tidak bisa dipakai. Pesannya untuk pemilik.
    """
    free = run_id == FREE_ID
    record: Mapping[str, Any]
    own: Any
    if free:
        own = FREE_TIMEFRAME if timeframe is None else timeframe  # tidak ada catatan: timeframe chart yang berlaku
        coin = (free_symbol or coin_store.active()).upper()
        record = {"id": FREE_ID, "symbol": coin, "market": FREE_MARKET, "strategy": ""}
    else:
        records = list(records)
        record = _record(records, run_id)
        own = record.get("timeframe_minutes")
        if isinstance(own, bool) or not isinstance(own, int) or own < 1:
            raise SimError("Catatan ini tidak menyimpan timeframe yang bisa dibaca.")
    minutes = own if timeframe is None else timeframe
    if isinstance(minutes, bool) or not isinstance(minutes, int) or not 1 <= minutes <= MAX_TIMEFRAME:
        raise SimError(f"Timeframe diisi bilangan bulat 1 sampai {MAX_TIMEFRAME} menit.")
    symbol, market = str(record.get("symbol", "")), str(record.get("market", "futures"))
    if isinstance(bars, bool) or not isinstance(bars, int) or not MIN_BARS <= bars <= MAX_BARS:
        raise SimError(f"Jumlah candle diisi {MIN_BARS} sampai {MAX_BARS}.")
    limit = bars_limit(minutes)
    bars_note = ""
    if window is None and spans is None and bars > limit:
        bars_note = (
            f"Jumlah candle dikecilkan dari {bars} menjadi {limit}: untuk timeframe {minutes} menit itu batasnya "
            f"(candle 1 menit yang dibaca dibatasi sekitar {MAX_SPAN_MINUTES // 1440} hari)."
        )
        bars = limit
    tf_ms, own_ms = minutes * MINUTE_MS, own * MINUTE_MS
    date_notes: list[str] = [bars_note] if bars_note else []
    trades: pd.DataFrame | None = None
    trade: Row | None = None
    total = 0
    if free:
        trade_no = 1
        if spans is not None:
            spans = sorted((int(first), int(last)) for first, last in spans if int(last) > int(first))
            if not spans:
                raise SimError("Belum ada blok yang dipilih.")
            start_ms, end_ms, cuts = _free_window((spans[0][0], spans[-1][1]), tf_ms, MAX_BARS)
        elif window is None:
            newest = _newest_ms(symbol, FREE_MARKET, data_dir) // tf_ms * tf_ms
            start_ms, end_ms, cuts = _free_window((newest - bars * tf_ms, newest), tf_ms, limit)
        else:
            start_ms, end_ms, cuts = _free_window(window, tf_ms, limit)
        date_notes.extend(cuts)
    else:
        trades = _trades(_run(record, runs_root))
        total = len(trades)
        if total == 0:
            raise SimError("Arsip catatan ini tidak berisi trade.")
        if isinstance(trade_no, bool) or not isinstance(trade_no, int) or not 1 <= trade_no <= total:
            raise SimError(f"Nomor trade diisi 1 sampai {total}.")
        if minutes != own:
            date_notes.append(
                f"Chart digambar di timeframe {minutes} menit. Trade arsip tetap hasil pengujian di timeframe catatan "
                f"({own} menit); waktu masuk dan keluarnya ditaruh di candle {minutes} menit yang memuatnya."
            )
        if spans is not None:
            spans = sorted((int(first), int(last)) for first, last in spans if int(last) > int(first))
            if not spans:
                raise SimError("Belum ada blok yang dipilih.")
            start_ms, end_ms, cut = _date_window((spans[0][0], spans[-1][1]), tf_ms, _span(record), MAX_BARS)
            if cut:
                date_notes.append(f"Rentang dipotong menjadi {MAX_BARS} candle pertama (batas layar).")
            hit = trades.loc[(trades["exit_time"] >= start_ms) & (trades["entry_time"] < end_ms), "no"]
            if not hit.empty:
                trade_no = int(hit.iloc[0])
            trade = trades.iloc[trade_no - 1].to_dict()
        elif window is None:
            trade = trades.iloc[trade_no - 1].to_dict()
            start_ms, end_ms = _window(trade, bars, tf_ms, _span(record))
        else:
            start_ms, end_ms, cut = _date_window(window, tf_ms, _span(record), limit)
            hit = trades.loc[(trades["exit_time"] >= start_ms) & (trades["entry_time"] < end_ms), "no"]
            date_notes.append(
                f"Chart dibuka dari navigator tanggal: {_wita(start_ms)} sampai {_wita(end_ms)} WITA. Mengganti "
                "timeframe tetap di tanggal ini; tombol Tampilkan tanpa mengganti timeframe, panah trade, atau klik "
                "baris tabel mengembalikan chart ke satu trade."
            )
            if cut:
                date_notes.append(f"Rentang tanggal dipotong menjadi {limit} candle pertama (batas layar).")
            if hit.empty:
                date_notes.append(f"Tidak ada trade di tanggal itu. Kartu trade masih menampilkan trade #{trade_no}.")
            else:
                trade_no = int(hit.iloc[0])
            trade = trades.iloc[trade_no - 1].to_dict()

    items = [dict(item) for item in active]
    warmup = 0
    for item in items:
        indicator = ci.get(item["key"])
        if indicator.kind in (ci.KIND_LINES, ci.KIND_SCRIPT) and item.get("visible", True):
            warmup = max(warmup, int(indicator.warmup(item["params"])))
    warm_ms = min(warmup, MAX_WARMUP) * tf_ms
    spec = STRATEGY_REGISTRY.get(str(record.get("strategy", "")))
    strategy_on = any(item["key"] == "strategy" and item.get("visible", True) for item in items)
    lines_fit = own % minutes == 0  # garis strategi dihitung di timeframe catatan lalu direntang ke candle chart
    if spec is not None and strategy_on and lines_fit:
        for _, _, _, params in _fold_params(record, spec.defaults):
            warm_ms = max(warm_ms, _numbers({**spec.defaults, **params}) * own_ms)
    if warm_ms > MAX_WARMUP * own_ms:  # hanya bisa terjadi bila timeframe chart lebih besar dari timeframe catatan
        warm_ms = MAX_WARMUP * own_ms
        date_notes.append(
            f"Riwayat untuk indikator dibatasi {MAX_WARMUP * own // 1440} hari sebelum layar; indikator berperiode "
            "panjang bisa belum stabil di candle awal layar."
        )
    load_start = (start_ms - warm_ms) // DAY_MS * DAY_MS - DAY_MS  # satu hari lebih: level session kemarin
    load_end = -(-end_ms // DAY_MS) * DAY_MS
    if free:
        # Layar sudah di luar holdout; riwayat untuk indikator juga tidak boleh menyentuhnya.
        if start_ms >= PROJECT_HOLDOUT.end_ms and load_start < PROJECT_HOLDOUT.end_ms:
            load_start = -(-PROJECT_HOLDOUT.end_ms // DAY_MS) * DAY_MS
            date_notes.append(
                f"Riwayat untuk indikator dimulai sesudah holdout ({PROJECT_HOLDOUT.label}); indikator berperiode "
                "panjang dan level session kemarin bisa belum tersedia di candle awal layar."
            )
        if end_ms <= PROJECT_HOLDOUT.start_ms:
            load_end = min(load_end, PROJECT_HOLDOUT.start_ms // DAY_MS * DAY_MS)
        date_notes.insert(0, FREE_NOTE)
    minute_frame, minute_rows = _minutes(symbol, market, load_start, load_end, data_dir)
    # Data transaksi hanya boleh dibaca di dalam rentang candle yang baru saja lolos pemeriksaan holdout.
    trade_days = TradeDays(data_dir or DEFAULT_DATA_DIR, symbol, market, load_start, load_end)
    seen = minute_frame[minute_frame["open_time"] < end_ms]
    frame, dropped = resample_minutes(seen, minutes)
    if market == "futures" and any(item["key"] in ci.METRICS_KEYS and item.get("visible", True) for item in items):
        # Rentang yang sama dengan candle di atas, jadi sudah lolos pemeriksaan holdout (dan diperiksa lagi di sana).
        metrics = metrics_store.read_metrics(data_dir or DEFAULT_DATA_DIR, symbol, load_start, load_end)
        if not metrics.empty:
            matched = metrics_store.align(metrics, frame["open_time"], tf_ms)
            frame = frame.assign(**{name: matched[name].to_numpy() for name in matched.columns})
    if any(item["key"] in ci.GEX_KEYS and item.get("visible", True) for item in items):
        gex = option_store.read_gex(data_dir or DEFAULT_DATA_DIR, symbol, load_start, load_end)
        if not gex.empty:
            names = (ci.GEX_NET, ci.GEX_TOTAL, ci.GEX_CALL_WALL, ci.GEX_PUT_WALL)
            matched = metrics_store.align(
                gex, frame["open_time"], tf_ms, columns=names, spacing_ms=option_store.HOUR_MS
            )
            frame = frame.assign(**{name: matched[name].to_numpy() for name in names})
    open_ms = frame["open_time"].to_numpy(dtype="int64")
    keep = (open_ms >= start_ms) & (open_ms < end_ms)
    if spans is not None:
        inside_spans = np.zeros(len(open_ms), dtype=bool)
        for first, last in spans:
            inside_spans |= (open_ms >= first) & (open_ms < last)
        keep &= inside_spans
    if not keep.any():
        if free:
            raise SimError("Tidak ada candle lengkap di rentang itu. Pilih tanggal lain atau unduh datanya dulu.")
        raise SimError("Tidak ada candle lengkap di jendela itu. Coba trade lain atau perbanyak jumlah candle.")
    shown = frame.loc[keep]
    times_ms = [int(value) for value in shown["open_time"]]
    times = np.asarray(times_ms, dtype="int64") // 1000

    has_taker = "taker_buy_base" in shown.columns
    candles: list[Row] = []
    for row in shown.to_dict("records"):
        taker = _finite(row.get("taker_buy_base")) if has_taker else None
        candles.append(
            {
                "time": int(row["open_time"]) // 1000,
                "open": row["open"],
                "high": row["high"],
                "low": row["low"],
                "close": row["close"],
                "volume": round(float(row["volume"]), 6),
                "delta": None if taker is None else round(2.0 * taker - float(row["volume"]), 6),
            }
        )

    notes: list[str] = list(date_notes)
    options = {"volume": False, "delta": False, "markers": True, "lines": False, "equity": False, "wheel": bool(wheel)}
    # Volume delta selalu menempati panel pertama di bawah harga (aturan chart); indikator berpanel sendiri sesudahnya.
    delta_on = has_taker and any(item["key"] == "delta" and item.get("visible", True) for item in items)

    def strategy_lines(entry: Row, item: Mapping[str, Any], visible: bool) -> tuple[list[Row], list[str]]:
        entry["color"] = NEUTRAL
        entry["title"] = f"Garis strategi {record.get('strategy', '')}"
        if free:
            entry["title"] = "Garis strategi"
            entry["detail"] = "tidak digambar: chart bebas tidak terikat catatan pengujian"
            entry["problem"] = visible
            return [], []
        if visible and not lines_fit:
            entry["detail"] = (
                f"tidak digambar: timeframe chart {minutes} menit tidak membagi habis timeframe catatan {own} "
                f"menit. Pakai timeframe yang membagi habis {own} (mis. {_divisor_hint(own)})."
            )
            entry["problem"] = True
        elif visible:
            if minutes == own:
                lines, detail, note, short = _strategy_lines(record, frame, keep, times, item["id"])
            else:
                own_frame, _ = resample_minutes(seen, own)
                own_open = own_frame["open_time"].to_numpy(dtype="int64")
                own_keep = (own_open >= start_ms // own_ms * own_ms) & (own_open < end_ms)
                lines, detail, note, short = _strategy_lines(
                    record, own_frame, own_keep, own_open[own_keep] // 1000, item["id"]
                )
                lines = [{**line, "data": _spread(line["data"], times_ms, own_ms)} for line in lines]
                if detail:
                    detail = f"dihitung di timeframe catatan ({own} menit) · {detail}"
            entry["detail"] = detail or note
            entry["title"] = f"{entry['title']} {short}".strip()
            entry["problem"] = not lines
            return lines, ([note] if detail and note else [])
        return [], []

    drawn = draw_items(
        items, frame, keep, times_ms, tf_ms, end_ms,
        symbol=symbol, minute_rows=minute_rows, trade_days=trade_days, spans=spans, data_dir=data_dir,
        first_pane=1 if delta_on else 0, strategy=strategy_lines,
    )  # fmt: skip
    legend, overlays, drawings, ranges = drawn["legend"], drawn["overlays"], drawn["drawings"], drawn["ranges"]
    strikes, profile_settings = drawn["strikes"], drawn["profile_settings"]
    options.update(drawn["series"])
    if drawn["session_gap"]:  # hanya ditulis bila menyala, supaya kunci chart lama tidak berubah
        options["session_gap"] = drawn["session_gap"]
        options["session_gap_start"] = drawn["session_gap_start"]
        options["session_gap_end"] = drawn["session_gap_end"]
    notes.extend(drawn["notes"])

    try:
        profiles, profile_notes = _day_profiles(minute_rows, symbol, times_ms, tf_ms, end_ms, profile_settings)
    except lp.ProfileError as exc:
        profiles, profile_notes = [], [f"Profil harian tidak digambar: {exc}"]
    notes.extend(profile_notes)
    options.update(
        vp=any(entry["show"]["vp"] for entry in profiles),
        tpo=any(entry["show"]["tpo"] for entry in profiles),
        levels=any(entry["show"]["levels"] for entry in profiles),
        ranges=True,
        trades=not free,
    )
    if free:
        options["markers"] = False

    inside = [] if trades is None else _trade_rows(trades, start_ms, end_ms, tf_ms, times_ms)
    if dropped:
        notes.append(f"{dropped} candle gabungan tidak lengkap (ada menit yang hilang di store) dan tidak digambar.")
    net_window = sum(_finite(row.get("net_pnl")) or 0.0 for row in inside)
    frame_head = {
        "symbol": f"{symbol} ({market})",
        "window": f"{_wita(times_ms[0])} sampai {_wita(times_ms[-1] + tf_ms)} WITA",
        "candles": stv.whole(len(times_ms)),
    }
    structure = "|".join(f"{row['id']}:{row['pane']}" for row in overlays)
    if trade is None:
        head = {
            **frame_head,
            "record": FREE_ID,
            "strategy": stv.EMPTY,
            "kind": "Chart bebas",
            "verdict": stv.EMPTY,
            "timeframe": f"{minutes} menit",
            "trades_window": stv.EMPTY,
            "net_window": stv.EMPTY,
            "net_total": stv.EMPTY,
            **{name: stv.EMPTY for name in TRADE_HEAD},
        }
        return {
            "payload": {
                "key": f"sim|{run_id}|{minutes}|{structure}|{sorted(options.items())}",
                "view_key": f"sim|{run_id}|{minutes}|{start_ms}|{end_ms}|{spans or ''}",
                "keep_view": True,
                "chart_seconds": minutes * 60,
                "tz_offset_seconds": WITA_SECONDS,
                "visible_bars": len(candles),
                "candles": candles,
                "markers": [],
                "trades": [],
                "focus": None,
                "overlays": overlays,
                "drawings": drawings,
                "profiles": profiles,
                "ranges": ranges,
                "opens": drawn["opens"],
                "strikes": strikes,
                "options": options,
            },
            "head": head,
            "legend": legend,
            "rows": [],
            "notes": notes,
            "trade_no": 1,
            "total": 0,
            "bars": bars if window is None and spans is None else len(times_ms),
            "trade_day_ms": times_ms[-1] // DAY_MS * DAY_MS,
            "tf_ms": tf_ms,
            "timeframe": minutes,
            "own_timeframe": own,
            "bars_limit": limit,
            "start_ms": times_ms[0],
            "end_ms": times_ms[-1],
        }
    fold = trade.get("fold")
    head = {
        "record": str(record.get("id")),
        "strategy": str(record.get("strategy", stv.EMPTY)),
        "kind": stv.kind_text(record.get("kind")),
        "verdict": str(record.get("verdict", stv.EMPTY)),
        "timeframe": stv.timeframe_text(record) if minutes == own else f"{minutes} menit (catatan {own} menit)",
        **frame_head,
        "trades_window": f"{stv.whole(len(inside))} dari {stv.whole(total)}",
        "net_window": f"{stv.num(net_window, 2, signed=True)} USDT",
        "net_total": stv.percent(record.get("metrics", {}).get("net_return_pct"), 2, signed=True)
        if isinstance(record.get("metrics"), Mapping)
        else stv.EMPTY,
        "trade": f"#{trade_no} {trade['side']}",
        "trade_entry": f"{_wita(trade['entry_time'])} WITA di {stv.num(trade.get('entry_price'), 1)}",
        "trade_exit": (
            f"{_wita(trade['exit_time'])} WITA di {stv.num(trade.get('exit_price'), 1)} "
            f"({trade.get('exit_reason', '?')})"
        ),
        "trade_stop": stv.num(trade.get("stop"), 1),
        "trade_result": _result_text(trade),
        "trade_cost": (
            f"fee {stv.num(trade.get('fees'), 2)} · slippage {stv.num(trade.get('slippage_cost'), 2)} · "
            f"funding {stv.num(trade.get('funding'), 2)} USDT"
        ),
        "trade_fold": stv.EMPTY if fold is None or _finite(fold) is None else str(int(fold)),
    }
    payload = {
        "key": f"sim|{run_id}|{minutes}|{structure}|{sorted(options.items())}",
        "view_key": f"sim|{run_id}|{minutes}|{start_ms}|{end_ms}|{spans or ''}",
        "keep_view": True,
        "chart_seconds": minutes * 60,
        "tz_offset_seconds": WITA_SECONDS,
        "visible_bars": len(candles),
        "candles": candles,
        "markers": _markers(inside),
        "trades": _boxes(inside),
        "focus": trade_no,
        "overlays": overlays,
        "drawings": drawings,
        "profiles": profiles,
        "ranges": ranges,
        "opens": drawn["opens"],
        "strikes": strikes,
        "options": options,
    }
    return {
        "payload": payload,
        "head": head,
        "legend": legend,
        "rows": _table(inside, trade_no),
        "notes": notes,
        "trade_no": trade_no,
        "total": total,
        "bars": bars if window is None and spans is None else len(times_ms),
        "trade_day_ms": int(trade["entry_time"]) // DAY_MS * DAY_MS,
        "tf_ms": tf_ms,
        "timeframe": minutes,
        "own_timeframe": own,
        "bars_limit": limit,
        "start_ms": times_ms[0],
        "end_ms": times_ms[-1],
    }


__all__ = [
    "DEFAULT_BARS",
    "FREE_ID",
    "FREE_NOTE",
    "FREE_TIMEFRAME",
    "MAX_BARS",
    "MAX_RANGES",
    "MAX_TIMEFRAME",
    "MIN_BARS",
    "NOT_A_TEST",
    "NO_FOOTPRINT",
    "SimError",
    "about",
    "bars_limit",
    "block_spans",
    "build",
    "clear_cache",
    "date_ms",
    "day_text",
    "days_window",
    "default_active",
    "edit_fields",
    "free_shift",
    "new_item",
    "place_range",
    "sources",
    "trade_at",
    "with_params",
]
