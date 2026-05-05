"""
labelers/io.py — Storage layer untuk hasil labeler.

Struktur folder (per request user, Tahap 7+):

    labeled/
    └── {SYMBOL}/
        ├── ohlc/                       ← indikator turunan OHLC (flat array)
        │   ├── rsi_14.parquet          ← {"rsi_14": [48.1, 50.0, ...]} TANPA tanggal
        │   ├── macd.parquet
        │   ├── atr.parquet
        │   ├── index.json              ← metadata: start, end, timeframe, row_count
        │   └── performance/            ← yearly backtest result
        │       ├── 2024.parquet
        │       └── 2025.parquet
        └── flow/                       ← indikator Non-OHLC (dengan tanggal)
            ├── vp_poc.parquet          ← {"date": "...", "poc": 67800.5}
            ├── tpo_vah.parquet
            ├── mp_shape.parquet        ← {"mp_shape": ["D", "P", "b", ...]}
            └── agg_delta.parquet

Pemisahan ini sengaja untuk mempercepat backtest:
    - OHLC indicator → flat array, row-aligned dgn OHLCV utama (tidak perlu join).
    - Flow indicator → dengan tanggal, karena bisa beda timeframe / sparse.

API publik:

    save_ohlc(df, symbol, indicator_name, base_dir, *, timeframe="1D",
              start=None, end=None)
    load_ohlc(symbol, indicator_name, base_dir) -> pd.Series
    save_flow(df, symbol, indicator_name, base_dir, *, date_col="datetime")
    load_flow(symbol, indicator_name, base_dir) -> pd.DataFrame
    get_ohlc_index(symbol, base_dir) -> dict
    save_yearly_performance(df, symbol, year, base_dir) -> Path
    load_yearly_performance(symbol, year, base_dir) -> pd.DataFrame
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

import pandas as pd


# ---------------------------------------------------------------------------
# Constants & paths
# ---------------------------------------------------------------------------

DEFAULT_LABELED_ROOT = (
    Path(__file__).resolve().parents[1] / "_offline_data" / "labeled"
)

INDEX_FILENAME = "index.json"


class LabelIOError(Exception):
    """Base error untuk operasi IO labeler."""


# ---------------------------------------------------------------------------
# Path helpers
# ---------------------------------------------------------------------------

def _symbol_dir(symbol: str, base_dir: Path | str | None) -> Path:
    base = Path(base_dir) if base_dir is not None else DEFAULT_LABELED_ROOT
    return base / symbol.upper()


def _ohlc_dir(symbol: str, base_dir: Path | str | None) -> Path:
    return _symbol_dir(symbol, base_dir) / "ohlc"


def _flow_dir(symbol: str, base_dir: Path | str | None) -> Path:
    return _symbol_dir(symbol, base_dir) / "flow"


def _performance_dir(symbol: str, base_dir: Path | str | None) -> Path:
    return _ohlc_dir(symbol, base_dir) / "performance"


def _ensure_dir(p: Path) -> Path:
    p.mkdir(parents=True, exist_ok=True)
    return p


# ---------------------------------------------------------------------------
# Index metadata (untuk OHLC)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class OHLCIndex:
    """Metadata untuk folder ohlc/ — semua file flat array di-align pada index ini."""

    symbol: str
    timeframe: str
    start: str  # ISO 8601 UTC
    end: str
    row_count: int
    indicators: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "timeframe": self.timeframe,
            "start": self.start,
            "end": self.end,
            "row_count": self.row_count,
            "indicators": list(self.indicators),
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "OHLCIndex":
        return cls(
            symbol=str(d["symbol"]),
            timeframe=str(d["timeframe"]),
            start=str(d["start"]),
            end=str(d["end"]),
            row_count=int(d["row_count"]),
            indicators=tuple(d.get("indicators", [])),
        )


def _read_index(symbol: str, base_dir: Path | str | None) -> dict[str, Any]:
    f = _ohlc_dir(symbol, base_dir) / INDEX_FILENAME
    if not f.exists():
        return {}
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except Exception as e:
        raise LabelIOError(f"Gagal baca {f}: {e}") from e


def _write_index(symbol: str, base_dir: Path | str | None, data: dict[str, Any]) -> Path:
    folder = _ensure_dir(_ohlc_dir(symbol, base_dir))
    f = folder / INDEX_FILENAME
    f.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return f


def get_ohlc_index(
    symbol: str, base_dir: Path | str | None = None
) -> dict[str, Any]:
    """Baca index.json untuk OHLC labels symbol."""
    return _read_index(symbol, base_dir)


def _update_index_on_save(
    symbol: str,
    base_dir: Path | str | None,
    *,
    indicator_name: str,
    timeframe: str,
    start: str,
    end: str,
    row_count: int,
) -> dict[str, Any]:
    """Idempoten: kalau indicator sudah ada di indicators, jangan duplikat."""
    idx = _read_index(symbol, base_dir)
    indicators = list(idx.get("indicators", []))
    if indicator_name not in indicators:
        indicators.append(indicator_name)

    # Validasi konsistensi: row_count + timeframe harus sama untuk semua indicator.
    if idx and idx.get("row_count") != row_count:
        # Tetap timpa pakai versi terbaru, tapi warning via field "warnings".
        idx.setdefault("_warnings", []).append(
            f"row_count mismatch saat save {indicator_name}: "
            f"old={idx.get('row_count')} new={row_count}"
        )

    new_idx = OHLCIndex(
        symbol=symbol.upper(),
        timeframe=timeframe,
        start=start,
        end=end,
        row_count=row_count,
        indicators=tuple(indicators),
    ).to_dict()
    if "_warnings" in idx:
        new_idx["_warnings"] = idx["_warnings"]
    _write_index(symbol, base_dir, new_idx)
    return new_idx


# ---------------------------------------------------------------------------
# OHLC indicators (flat array, no date)
# ---------------------------------------------------------------------------

def save_ohlc(
    df: pd.DataFrame | pd.Series | Iterable,
    symbol: str,
    indicator_name: str,
    base_dir: Path | str | None = None,
    *,
    timeframe: str = "1D",
    start: str | pd.Timestamp | None = None,
    end: str | pd.Timestamp | None = None,
) -> Path:
    """Simpan flat array indicator turunan OHLC.

    Format file: parquet 1 kolom bernama ``indicator_name`` (tanpa kolom datetime).
    Index disimpan di ``ohlc/index.json``.

    Args:
        df               : DataFrame (pakai kolom indicator_name) ATAU Series ATAU iterable.
        symbol           : simbol, mis. "BTCUSDT".
        indicator_name   : nama indicator, mis. "rsi_14".
        base_dir         : root folder labeled/. Default: _offline_data/labeled.
        timeframe        : timeframe data (untuk index metadata).
        start, end       : range tanggal (untuk index metadata). Optional;
                           kalau None & df adalah DataFrame, ambil dari kolom
                           datetime kalau ada.
    """
    folder = _ensure_dir(_ohlc_dir(symbol, base_dir))
    out_file = folder / f"{indicator_name}.parquet"

    # Normalisasi input → DataFrame 1 kolom.
    if isinstance(df, pd.DataFrame):
        if indicator_name in df.columns:
            series = df[indicator_name]
            if start is None and "datetime" in df.columns and len(df):
                start = pd.Timestamp(df["datetime"].iloc[0])
            if end is None and "datetime" in df.columns and len(df):
                end = pd.Timestamp(df["datetime"].iloc[-1])
        elif df.shape[1] == 1:
            series = df.iloc[:, 0].rename(indicator_name)
        else:
            raise LabelIOError(
                f"DataFrame harus punya kolom '{indicator_name}' atau "
                f"hanya 1 kolom. Cols: {list(df.columns)}"
            )
    elif isinstance(df, pd.Series):
        series = df.rename(indicator_name)
    else:
        series = pd.Series(list(df), name=indicator_name)

    # Reset index → flat array tanpa label.
    out = pd.DataFrame({indicator_name: series.reset_index(drop=True).values})
    out.to_parquet(out_file, index=False)

    # Update index.json.
    start_iso = pd.Timestamp(start).isoformat() if start is not None else ""
    end_iso = pd.Timestamp(end).isoformat() if end is not None else ""
    _update_index_on_save(
        symbol,
        base_dir,
        indicator_name=indicator_name,
        timeframe=timeframe,
        start=start_iso,
        end=end_iso,
        row_count=len(out),
    )
    return out_file


def load_ohlc(
    symbol: str,
    indicator_name: str,
    base_dir: Path | str | None = None,
) -> pd.Series:
    """Baca flat array indicator OHLC sebagai Series."""
    f = _ohlc_dir(symbol, base_dir) / f"{indicator_name}.parquet"
    if not f.exists():
        raise LabelIOError(f"OHLC indicator '{indicator_name}' tidak ada di {f}")
    df = pd.read_parquet(f)
    if indicator_name not in df.columns:
        if df.shape[1] == 1:
            return df.iloc[:, 0].rename(indicator_name)
        raise LabelIOError(
            f"File {f} tidak punya kolom '{indicator_name}'. Cols: {list(df.columns)}"
        )
    return df[indicator_name]


# ---------------------------------------------------------------------------
# Flow indicators (dengan tanggal)
# ---------------------------------------------------------------------------

def save_flow(
    df: pd.DataFrame,
    symbol: str,
    indicator_name: str,
    base_dir: Path | str | None = None,
    *,
    date_col: str = "datetime",
) -> Path:
    """Simpan indicator Non-OHLC (TPO/VP/Footprint flow) dengan kolom tanggal.

    Format file: parquet dgn minimal 2 kolom — ``date_col`` + value column(s).

    Args:
        df             : DataFrame, harus punya kolom ``date_col`` (atau index datetime).
        indicator_name : nama indicator, mis. "vp_poc", "mp_shape".
        date_col       : nama kolom tanggal di df. Default "datetime".
    """
    if not isinstance(df, pd.DataFrame):
        raise LabelIOError("save_flow butuh pd.DataFrame")

    folder = _ensure_dir(_flow_dir(symbol, base_dir))
    out_file = folder / f"{indicator_name}.parquet"

    out = df.copy()
    # Normalisasi datetime: pastikan ada kolom date_col, UTC tz-aware.
    if date_col not in out.columns:
        if isinstance(out.index, pd.DatetimeIndex):
            out = out.reset_index().rename(columns={out.index.name or "index": date_col})
        else:
            raise LabelIOError(
                f"Flow indicator '{indicator_name}' butuh kolom '{date_col}' "
                f"atau DatetimeIndex. Cols: {list(out.columns)}"
            )

    # Pastikan UTC tz-aware (storage convention Pilar 1).
    out[date_col] = pd.to_datetime(out[date_col], utc=True)
    out = out.sort_values(date_col).reset_index(drop=True)

    out.to_parquet(out_file, index=False)
    return out_file


def load_flow(
    symbol: str,
    indicator_name: str,
    base_dir: Path | str | None = None,
    *,
    date_col: str = "datetime",
) -> pd.DataFrame:
    """Baca indicator flow Non-OHLC dengan tanggal."""
    f = _flow_dir(symbol, base_dir) / f"{indicator_name}.parquet"
    if not f.exists():
        raise LabelIOError(f"Flow indicator '{indicator_name}' tidak ada di {f}")
    df = pd.read_parquet(f)
    if date_col in df.columns:
        df[date_col] = pd.to_datetime(df[date_col], utc=True)
    return df


# ---------------------------------------------------------------------------
# Yearly performance (backtest result)
# ---------------------------------------------------------------------------

def save_yearly_performance(
    df: pd.DataFrame,
    symbol: str,
    year: int | str,
    base_dir: Path | str | None = None,
) -> Path:
    """Simpan hasil backtest yearly ke ``ohlc/performance/{year}.parquet``."""
    folder = _ensure_dir(_performance_dir(symbol, base_dir))
    out_file = folder / f"{year}.parquet"
    df.to_parquet(out_file, index=False)
    return out_file


def load_yearly_performance(
    symbol: str,
    year: int | str,
    base_dir: Path | str | None = None,
) -> pd.DataFrame:
    """Baca hasil backtest yearly."""
    f = _performance_dir(symbol, base_dir) / f"{year}.parquet"
    if not f.exists():
        raise LabelIOError(f"Yearly performance {year} tidak ada di {f}")
    return pd.read_parquet(f)


def list_yearly_performance(
    symbol: str, base_dir: Path | str | None = None
) -> list[int]:
    """List tahun yang sudah punya hasil backtest."""
    folder = _performance_dir(symbol, base_dir)
    if not folder.exists():
        return []
    years: list[int] = []
    for p in folder.glob("*.parquet"):
        try:
            years.append(int(p.stem))
        except ValueError:
            continue
    return sorted(years)


# ---------------------------------------------------------------------------
# Inventory helpers
# ---------------------------------------------------------------------------

def list_ohlc_indicators(
    symbol: str, base_dir: Path | str | None = None
) -> list[str]:
    folder = _ohlc_dir(symbol, base_dir)
    if not folder.exists():
        return []
    return sorted(p.stem for p in folder.glob("*.parquet"))


def list_flow_indicators(
    symbol: str, base_dir: Path | str | None = None
) -> list[str]:
    folder = _flow_dir(symbol, base_dir)
    if not folder.exists():
        return []
    return sorted(p.stem for p in folder.glob("*.parquet"))


__all__ = [
    "LabelIOError",
    "OHLCIndex",
    "DEFAULT_LABELED_ROOT",
    "save_ohlc",
    "load_ohlc",
    "save_flow",
    "load_flow",
    "get_ohlc_index",
    "save_yearly_performance",
    "load_yearly_performance",
    "list_yearly_performance",
    "list_ohlc_indicators",
    "list_flow_indicators",
]
