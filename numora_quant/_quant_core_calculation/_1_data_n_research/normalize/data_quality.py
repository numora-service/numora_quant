"""
normalize/data_quality.py - Pemeriksaan kualitas data candle (klines).

Fungsi murni: menerima DataFrame, mengembalikan laporan. Tidak membaca file,
tidak mengunduh, tidak mengubah data.

Yang diperiksa:
    - duplikat waktu buka,
    - urutan waktu yang mundur,
    - waktu buka yang tidak pas di kelipatan timeframe,
    - candle yang hilang (gap), termasuk di awal dan akhir rentang bila diminta,
    - harga yang tidak masuk akal (high di bawah open/close, low di atas open/close, harga <= 0),
    - volume negatif, taker buy lebih besar dari volume,
    - nilai kosong (NaN).

Kegunaan: data yang bolong atau rusak membuat fitur, backtest, dan model ML
menghasilkan angka yang salah tanpa pesan error. Laporan ini menangkapnya lebih awal.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

import pandas as pd

from ..io.binance_endpoints import INTERVAL_MS

_PRICE_COLUMNS = ("open", "high", "low", "close")
_TAKER_COLUMN = "taker_buy_base_asset_volume"
_REL_TOL = 1e-9


class DataQualityError(ValueError):
    """Data rusak sehingga tidak boleh disimpan. Laporannya ada di `report`."""

    def __init__(self, message: str, report: KlineQualityReport) -> None:
        super().__init__(message)
        self.report = report


@dataclass(frozen=True)
class Gap:
    """Rentang candle yang hilang. `start` dan `end` adalah waktu buka candle hilang pertama dan terakhir."""

    start: pd.Timestamp
    end: pd.Timestamp
    missing: int


@dataclass(frozen=True)
class KlineQualityReport:
    """Hasil pemeriksaan kualitas satu rangkaian candle."""

    timeframe: str
    rows: int
    expected_rows: int
    first: pd.Timestamp | None
    last: pd.Timestamp | None
    duplicates: int = 0
    out_of_order: int = 0
    misaligned: int = 0
    missing_candles: int = 0
    bad_ohlc: int = 0
    negative_volume: int = 0
    taker_gt_volume: int = 0
    nan_rows: int = 0
    zero_volume: int = 0
    gaps: list[Gap] = field(default_factory=list)

    @property
    def is_corrupt(self) -> bool:
        """True bila isi candle rusak (bukan sekadar bolong atau dobel)."""
        return bool(self.misaligned or self.bad_ohlc or self.negative_volume or self.taker_gt_volume or self.nan_rows)

    @property
    def ok(self) -> bool:
        """True bila tidak ada masalah sama sekali."""
        return not (self.is_corrupt or self.duplicates or self.out_of_order or self.missing_candles)

    def problems(self) -> dict[str, int]:
        """Hanya hitungan masalah yang tidak nol."""
        keys = (
            "duplicates",
            "out_of_order",
            "misaligned",
            "missing_candles",
            "bad_ohlc",
            "negative_volume",
            "taker_gt_volume",
            "nan_rows",
        )
        return {k: int(getattr(self, k)) for k in keys if getattr(self, k)}

    def summary(self) -> str:
        """Ringkasan satu baris untuk log atau terminal."""
        span = "kosong" if self.first is None else f"{self.first:%Y-%m-%d %H:%M} s.d. {self.last:%Y-%m-%d %H:%M} UTC"
        state = "bersih" if self.ok else ", ".join(f"{k}={v}" for k, v in self.problems().items())
        return f"{self.timeframe}: {self.rows} dari {self.expected_rows} candle, {span}; {state}"

    def to_dict(self, *, max_gaps: int = 200) -> dict[str, Any]:
        """Bentuk yang bisa disimpan sebagai JSON."""
        data = asdict(self)
        data["first"] = None if self.first is None else self.first.isoformat()
        data["last"] = None if self.last is None else self.last.isoformat()
        data["gaps"] = [
            {"start": g.start.isoformat(), "end": g.end.isoformat(), "missing": g.missing} for g in self.gaps[:max_gaps]
        ]
        data["gap_count"] = len(self.gaps)
        data["ok"] = self.ok
        data["is_corrupt"] = self.is_corrupt
        return data


def _to_utc(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series, utc=True, errors="coerce")


def _as_utc(value: Any) -> pd.Timestamp:
    ts = pd.Timestamp(value)
    return ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")


def check_klines(
    df: pd.DataFrame,
    timeframe: str,
    *,
    start: Any = None,
    end: Any = None,
) -> KlineQualityReport:
    """Periksa kualitas candle.

    Args:
        df: Candle dengan kolom `datetime` (waktu buka) dan `open/high/low/close/volume`.
        timeframe: Interval candle ("1m", "1h", "1d", ...).
        start: Bila diisi, candle pertama yang diharapkan adalah yang buka pada atau setelah waktu ini.
        end: Bila diisi, candle terakhir yang diharapkan adalah yang buka sebelum waktu ini (eksklusif).

    Returns:
        `KlineQualityReport`. Data masukan tidak diubah.
    """
    if timeframe not in INTERVAL_MS:
        raise ValueError(f"Timeframe '{timeframe}' tidak didukung. Pilihan: {sorted(INTERVAL_MS)}")
    step_ms = INTERVAL_MS[timeframe]
    step = pd.Timedelta(milliseconds=step_ms)

    lo = None if start is None else _as_utc(start).ceil(step)
    hi = None if end is None else _as_utc(end)
    if hi is not None:
        last_expected = hi.floor(step)
        if last_expected >= hi:
            last_expected -= step
    else:
        last_expected = None

    if df.empty or "datetime" not in df.columns:
        expected = 0
        gaps: list[Gap] = []
        if lo is not None and last_expected is not None and last_expected >= lo:
            expected = int((last_expected - lo) / step) + 1
            gaps = [Gap(lo, last_expected, expected)]
        return KlineQualityReport(
            timeframe=timeframe,
            rows=0,
            expected_rows=expected,
            first=None,
            last=None,
            missing_candles=expected,
            gaps=gaps,
        )

    dt = _to_utc(df["datetime"])
    nan_mask = dt.isna()
    for col in (*_PRICE_COLUMNS, "volume"):
        if col in df.columns:
            nan_mask |= df[col].isna()

    valid = dt.dropna()
    epoch = valid.dt.as_unit("ms").astype("int64")
    misaligned = int((epoch % step_ms != 0).sum())
    duplicates = int(valid.duplicated().sum())
    out_of_order = int((valid.diff() < pd.Timedelta(0)).sum())

    unique = pd.DatetimeIndex(valid.drop_duplicates().sort_values())
    first, last = unique[0], unique[-1]

    gaps = []
    if lo is not None and first > lo:
        gaps.append(Gap(lo, first - step, int((first - lo) / step)))
    diffs = unique[1:] - unique[:-1]
    for i in (diffs > step).nonzero()[0]:
        missing = int(diffs[i] / step) - 1
        if missing > 0:
            gaps.append(Gap(unique[i] + step, unique[i + 1] - step, missing))
    if last_expected is not None and last < last_expected:
        gaps.append(Gap(last + step, last_expected, int((last_expected - last) / step)))
    missing_candles = sum(g.missing for g in gaps)

    range_first = lo if lo is not None else first
    range_last = last_expected if last_expected is not None else last
    expected_rows = int((range_last - range_first) / step) + 1 if range_last >= range_first else 0

    bad_ohlc = 0
    if all(c in df.columns for c in _PRICE_COLUMNS):
        o, h, low, c = (df[k] for k in _PRICE_COLUMNS)
        body_hi = pd.concat([o, c], axis=1).max(axis=1)
        body_lo = pd.concat([o, c], axis=1).min(axis=1)
        bad = (h < body_hi) | (low > body_lo) | (h < low) | (o <= 0) | (h <= 0) | (low <= 0) | (c <= 0)
        bad_ohlc = int(bad.sum())

    negative_volume = zero_volume = taker_gt_volume = 0
    if "volume" in df.columns:
        vol = df["volume"]
        negative_volume = int((vol < 0).sum())
        zero_volume = int((vol == 0).sum())
        if _TAKER_COLUMN in df.columns:
            taker = df[_TAKER_COLUMN]
            taker_gt_volume = int(((taker > vol * (1 + _REL_TOL) + _REL_TOL) | (taker < 0)).sum())

    return KlineQualityReport(
        timeframe=timeframe,
        rows=int(len(df)),
        expected_rows=expected_rows,
        first=first,
        last=last,
        duplicates=duplicates,
        out_of_order=out_of_order,
        misaligned=misaligned,
        missing_candles=missing_candles,
        bad_ohlc=bad_ohlc,
        negative_volume=negative_volume,
        taker_gt_volume=taker_gt_volume,
        nan_rows=int(nan_mask.sum()),
        zero_volume=zero_volume,
        gaps=gaps,
    )


__all__ = ["DataQualityError", "Gap", "KlineQualityReport", "check_klines"]
