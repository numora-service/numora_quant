"""
labelers/run.py — Pipeline `apply_labels`.

End-to-end:
    1. Load OHLCV via FeatureLoader (parquet → fallback Binance).
    2. (Optional) hitung feature dependency.
    3. Apply labeler dari registry (LABELER_REGISTRY).
    4. Pisahkan output:
        - OHLC indicator (kolom numeric/scalar yang row-aligned) → ``save_ohlc``
        - Flow indicator (kolom kategori / mp_shape / vp_*) → ``save_flow``
    5. Yearly backtest: simulasi long-only buy/sell sederhana → save_yearly_performance.
    6. Return Dict[labeler_name, DataFrame slice].

Konvensi pemisahan kolom:
    - Output kolom yang **bertipe object/category/string** dianggap "flow" (perlu tanggal).
    - Output kolom **numeric** dianggap "ohlc" (flat array, no date).
    - Bisa di-override via param ``flow_columns`` / ``ohlc_columns``.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pandas as pd

from .io import (
    save_flow,
    save_ohlc,
    save_yearly_performance,
)
from .registry import (
    LABELER_REGISTRY,
    UnknownLabelerError,
    apply_labelers as registry_apply_labelers,
    get_labeler,
    resolve_name,
)


# ---------------------------------------------------------------------------
# Column type inference
# ---------------------------------------------------------------------------

_FLOW_HINT_PREFIXES = ("vp_", "tpo_", "mp_", "fp_", "agg_")
_FLOW_HINT_NAMES = {"mp_shape", "fr_label", "vpc_label", "tb_label", "vol_regime"}


def _is_flow_column(series: pd.Series, name: str) -> bool:
    """Heuristik: kolom flow = kategori/object/string/datetime atau matches hint."""
    if name in _FLOW_HINT_NAMES:
        return True
    if any(name.startswith(p) for p in _FLOW_HINT_PREFIXES):
        return True
    if pd.api.types.is_object_dtype(series):
        return True
    if isinstance(series.dtype, pd.CategoricalDtype):
        return True
    if pd.api.types.is_string_dtype(series):
        return True
    return False


# ---------------------------------------------------------------------------
# Yearly backtest (simple)
# ---------------------------------------------------------------------------

def _simulate_yearly_backtest(
    df: pd.DataFrame,
    *,
    label_col: str,
    long_signal: Any = 1,
    short_signal: Any = -1,
    fee_bps: float = 1.0,
) -> pd.DataFrame:
    """Simulasi backtest long/short sederhana berbasis label_col.

    Asumsi: ``df`` punya kolom ``close`` + ``datetime`` + ``label_col``.
    Sinyal di-eksekusi pada candle berikutnya (avoid look-ahead).

    Output: 1 baris per tahun, kolom:
        year, n_signals_long, n_signals_short, total_return_pct,
        sharpe, max_drawdown_pct, win_rate
    """
    if "close" not in df.columns or label_col not in df.columns:
        return pd.DataFrame()

    if "datetime" in df.columns:
        years = pd.to_datetime(df["datetime"], utc=True).dt.year
    elif isinstance(df.index, pd.DatetimeIndex):
        years = df.index.year
    else:
        years = pd.Series([0] * len(df), index=df.index)

    fee = fee_bps / 10000.0
    fwd = df["close"].shift(-1) / df["close"] - 1
    sig = df[label_col]

<<<<<<< HEAD
    # Handle nullable dtypes (Int64 / boolean) yang bisa berisi pd.NA —
    # konversi NA → False sebelum astype(int).
    long_pos = (sig == long_signal).fillna(False).astype(int)
    short_pos = (sig == short_signal).fillna(False).astype(int)
=======
    long_pos = (sig == long_signal).astype(int)
    short_pos = (sig == short_signal).astype(int)
>>>>>>> b7b37ba (feat(pilar-1): label IO + MP shape classifier + apply_labels pipeline + research lab UI)

    pnl = (long_pos * fwd) - (short_pos * fwd)
    pnl = pnl - (long_pos.diff().abs().fillna(0) + short_pos.diff().abs().fillna(0)) * fee

    rows = []
    for y, mask in pd.Series(years).groupby(years):
        idx = mask.index
        sub_pnl = pnl.loc[idx].dropna()
        if sub_pnl.empty:
            continue
        n_long = int(long_pos.loc[idx].sum())
        n_short = int(short_pos.loc[idx].sum())
        total_ret = float(sub_pnl.sum())
        std = float(sub_pnl.std(ddof=0)) if len(sub_pnl) > 1 else 0.0
        sharpe = float(sub_pnl.mean() / std * np.sqrt(252)) if std > 0 else 0.0
        cum = sub_pnl.cumsum()
        peak = cum.cummax()
        max_dd = float((cum - peak).min())
        wins = (sub_pnl > 0).sum()
        losses = (sub_pnl < 0).sum()
        wr = float(wins / (wins + losses)) if (wins + losses) > 0 else 0.0
        rows.append(
            {
                "year": int(y),
                "n_signals_long": n_long,
                "n_signals_short": n_short,
                "total_return_pct": total_ret * 100,
                "sharpe": sharpe,
                "max_drawdown_pct": max_dd * 100,
                "win_rate": wr,
            }
        )
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Storage helper
# ---------------------------------------------------------------------------

def _persist_labeler_outputs(
    df: pd.DataFrame,
    *,
    symbol: str,
    timeframe: str,
    labeler_name: str,
    new_columns: Iterable[str],
    base_dir: Path | str | None,
    flow_columns: set[str] | None = None,
    ohlc_columns: set[str] | None = None,
) -> dict[str, list[Path]]:
    """Save kolom-kolom baru ke parquet (terpisah ohlc/ vs flow/).

    Return: {"ohlc": [...paths], "flow": [...paths]}
    """
    flow_columns = flow_columns or set()
    ohlc_columns = ohlc_columns or set()

    paths: dict[str, list[Path]] = {"ohlc": [], "flow": []}

    if "datetime" in df.columns and len(df):
        start = pd.Timestamp(df["datetime"].iloc[0])
        end = pd.Timestamp(df["datetime"].iloc[-1])
    else:
        start = end = None

    for col in new_columns:
        if col not in df.columns:
            continue
        force_flow = col in flow_columns
        force_ohlc = col in ohlc_columns
        if force_flow:
            is_flow = True
        elif force_ohlc:
            is_flow = False
        else:
            is_flow = _is_flow_column(df[col], col)

        if is_flow:
            sub_cols = ["datetime", col] if "datetime" in df.columns else [col]
            sub = df[sub_cols].copy()
            paths["flow"].append(
                save_flow(sub, symbol, col, base_dir)
            )
        else:
            paths["ohlc"].append(
                save_ohlc(
                    df[col],
                    symbol,
                    col,
                    base_dir,
                    timeframe=timeframe,
                    start=start,
                    end=end,
                )
            )
    return paths


# ---------------------------------------------------------------------------
# Public pipeline
# ---------------------------------------------------------------------------

def run_labelers_pipeline(
    df: pd.DataFrame,
    *,
    symbol: str,
    timeframe: str,
    labelers: list[str],
    params: dict[str, dict] | None = None,
    base_dir: Path | str | None = None,
    save: bool = True,
    yearly_backtest: bool = True,
    backtest_label_col: str | None = None,
    flow_columns: set[str] | None = None,
    ohlc_columns: set[str] | None = None,
) -> dict[str, pd.DataFrame]:
    """Apply labeler & persist hasil.

    Args:
        df               : Feature_Frame (output ``load_features`` / ``resample_with_features``).
        symbol           : symbol — folder root (di-uppercase otomatis).
        timeframe        : timeframe data (untuk index.json metadata).
        labelers         : daftar nama labeler dari registry.
        params           : per-labeler kwargs override.
        base_dir         : root folder labeled/. Default: ``_offline_data/labeled/``.
        save             : kalau True, save hasil ke parquet (sesuai TASK 1).
        yearly_backtest  : kalau True, simulasi backtest yearly per labeler ber-label int.
        backtest_label_col: nama kolom label untuk backtest. Default auto-detect
                            (cari ``fr_label``, ``tb_label``, dll).
        flow_columns     : set nama kolom yang dipaksa "flow" (override heuristik).
        ohlc_columns     : set nama kolom yang dipaksa "ohlc".

    Returns:
        Dict[labeler_name, DataFrame] — slice df per labeler, isinya kolom asli
        (datetime, close) + kolom output labeler tersebut.
    """
    params = params or {}

    # 1. Validasi labeler ada di registry.
    valid: list[str] = []
    unknown: list[str] = []
    for name in labelers:
        if resolve_name(name) is None:
            unknown.append(name)
        else:
            valid.append(name)
    if unknown:
        raise UnknownLabelerError(
            f"Labeler tidak dikenal: {unknown}. "
            f"Tersedia: {sorted(LABELER_REGISTRY)}"
        )

    # 2. Track kolom sebelum apply (untuk diff).
    cols_before = set(df.columns)

    # 3. Apply semua labeler sekaligus (registry.apply_labelers).
    out_full = registry_apply_labelers(df, valid, params_overrides=params)

    # 4. Slice per labeler (pakai spec.labels dari registry).
    result: dict[str, pd.DataFrame] = {}
    base_cols = [c for c in ("datetime", "open", "high", "low", "close", "volume") if c in out_full.columns]
    for name in valid:
        spec = get_labeler(name)
        out_cols = [c for c in spec.labels if c in out_full.columns]
        cols = base_cols + out_cols
        sub = out_full[cols].copy()
        result[name] = sub

        if save:
            new_cols = [c for c in spec.labels if c not in cols_before]
            _persist_labeler_outputs(
                out_full,
                symbol=symbol,
                timeframe=timeframe,
                labeler_name=name,
                new_columns=new_cols,
                base_dir=base_dir,
                flow_columns=flow_columns,
                ohlc_columns=ohlc_columns,
            )

        if yearly_backtest:
            label_col = backtest_label_col
            if label_col is None:
                # auto-detect: ambil kolom int/Int64 pertama dari output spec.
                for c in spec.labels:
                    if c in out_full.columns and pd.api.types.is_integer_dtype(out_full[c]):
                        label_col = c
                        break
            if label_col and label_col in out_full.columns:
                bt = _simulate_yearly_backtest(out_full, label_col=label_col)
                if save and not bt.empty:
                    for _, row in bt.iterrows():
                        save_yearly_performance(
                            pd.DataFrame([row]),
                            symbol,
                            int(row["year"]),
                            base_dir,
                        )

    return result


__all__ = [
    "run_labelers_pipeline",
]
