"""
feature_adapter.py — Jembatan UI (Reflex) ↔ Pilar 1 `load_features()`.

Tujuan:
    Membuat UI (Chart_State, Research_State, Data_State) tetap kompatibel dengan
    bentuk DataFrame lama (`df_ori` 1-minute, dengan kolom `datetime` di zona
    Asia/Makassar) sambil di **belakang layar** memakai pintu tunggal Pilar 1
    (`numora_quant._quant_core_calculation._1_data_n_research.api.load_features`).

Prinsip:
    1. UI tidak boleh pecah saat parquet "Pilar 1 baru" belum di-seed
       (yearly parquet di `_offline_data/<SYMBOL>/<derivative>/<TF>/YYYY.parquet`).
       Jika `load_features()` return DataFrame kosong → fallback ke legacy
       `read_monthly_parquet` (glob daily files YYYY-MM-DD.parquet).
    2. Logika TPO/VP/Aggression/Footprint TIDAK diubah di sini — modul ini hanya
       lapisan transport DataFrame.
    3. Default tz UI = `Asia/Makassar` (chart memakai jam WITA, sesuai konvensi
       parquete_manager existing pada baris save).

Public API:
    - load_monthly_df(symbol, timeframe, year_month, derivative="futures",
                      tz="Asia/Makassar", features=None, params=None) -> pd.DataFrame
    - load_daily_df(symbol, date_str, derivative="futures", timeframe="1m",
                    tz="Asia/Makassar") -> pd.DataFrame

Catatan migrasi (Tahap 4):
    Modul ini sengaja hidup di folder `data_cmp_helper/` agar UI cukup mengganti
    import-line. Tidak menyentuh logika compute. Saat Tahap 5, parquete_manager
    legacy akan dihapus dan adapter ini menjadi satu-satunya entry-point.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from numora_quant._quant_core_calculation._1_data_n_research.api import (
    FeatureLoader,
    load_features,
)

# Lazy fallback import — kalau modul legacy hilang (Tahap 5), adapter tetap jalan.
try:  # pragma: no cover - thin import guard
    from .parquete_manager import (
        read_daily_parquet as _legacy_read_daily,
        read_monthly_parquet as _legacy_read_monthly,
    )

    _LEGACY_AVAILABLE = True
except Exception:  # pragma: no cover
    _legacy_read_daily = None  # type: ignore[assignment]
    _legacy_read_monthly = None  # type: ignore[assignment]
    _LEGACY_AVAILABLE = False


# Default lokasi data offline (sama dengan UI lama)
DATA_DIR_BASE = Path("numora_quant/_quant_core_calculation/_1_data_n_research/_offline_data")

# Default timezone tampilan UI (UTC at storage, WITA di UI — sesuai blueprint)
DEFAULT_UI_TZ = "Asia/Makassar"


# =============================================================================
#  HELPERS
# =============================================================================
def _parse_year_month_window(year_month: str) -> tuple[pd.Timestamp, pd.Timestamp]:
    """`year_month` boleh "YYYY-MM" atau "YYYY-MM-DD". Return (start, end_excl) UTC."""
    parts = year_month.split("-")
    y = int(parts[0])
    m = int(parts[1])
    start = pd.Timestamp(year=y, month=m, day=1, tz="UTC")
    # akhir bulan (eksklusif)
    # if m == 12:
    #     end = pd.Timestamp(year=y + 1, month=1, day=1, tz="UTC")
    # else:
    #     end = pd.Timestamp(year=y, month=m + 1, day=1, tz="UTC")
    
    end = start + pd.DateOffset(months=1) - pd.Timedelta(seconds=1)
    return start, end


def _ensure_dt_tz(df: pd.DataFrame, tz: str | None) -> pd.DataFrame:
    """Pastikan kolom `datetime` ada & berada di zona `tz` (atau biarkan kalau tz=None)."""
    if df.empty or "datetime" not in df.columns:
        return df
    s = df["datetime"]
    if not pd.api.types.is_datetime64_any_dtype(s):
        s = pd.to_datetime(s, utc=True)
    if s.dt.tz is None:
        s = s.dt.tz_localize("UTC")
    if tz:
        s = s.dt.tz_convert(tz)
    df = df.copy()
    df["datetime"] = s
    return df


# =============================================================================
#  PUBLIC: MONTHLY LOADER (drop-in untuk Chart_State.set_Monthly_DF)
# =============================================================================
def load_monthly_df(
    symbol              : str,
    timeframe           : str,
    year_month          : str,
    *,
    derivative          : str                               = "futures",
    tz                  : str | None                        = DEFAULT_UI_TZ,
    features            : list[str] | None                  = None,
    params              : dict[str, dict[str, Any]] | None  = None,
    data_dir            : Path | None                       = None,
    use_legacy_fallback : bool                              = True,
    
) -> pd.DataFrame:  
    """Ambil DataFrame 1m (atau timeframe yang diminta) untuk satu bulan kalender.

    Pipeline:
        1. Coba `load_features()` (Pilar 1 baru → parquet yearly + cache + API fallback).
        2. Kalau hasil kosong **dan** `use_legacy_fallback=True`, baca via
           `read_monthly_parquet` legacy (glob daily files YYYY-MM-*.parquet).
        3. Konversi tz `datetime` ke `tz` (default Asia/Makassar) — sama dengan
           perilaku parquete_manager lama (line 343 `tz_convert("Asia/Makassar")`).

    Args:
        symbol      : "BTCUSDT", "HYPEUSDT", dst.
        timeframe   : "1m", "5m", "1h", dst (notasi UI).
        year_month  : "YYYY-MM" atau "YYYY-MM-DD" (hari diabaikan).
        derivative  : "spot" / "futures".
        tz          : Zona tampilan datetime (default Asia/Makassar). `None` = UTC.
        features    : Fitur tambahan (mis. ["aggression"]); None = tier-1 saja.
        params      : Parameter feature (TPO/Footprint).
        data_dir    : Override folder _offline_data (testing).
        use_legacy_fallback: Kalau Pilar 1 belum punya data, jatuh ke parquete_manager.

    Returns:
        DataFrame OHLCV+optional features. Kosong kalau benar-benar tidak ada data.
    """
    data_dir = Path(data_dir) if data_dir is not None else DATA_DIR_BASE
    start, end = _parse_year_month_window(year_month)

    # 1) coba Pilar 1 baru
    df = pd.DataFrame()
    try:
        print("START END", start, end)
        
        
        loader = FeatureLoader(data_dir=data_dir)
        df = loader.load_features(
            symbol          = symbol,
            timeframe       = timeframe,
            start           = start,
            end             = end,
            features        = features,
            derivative      = derivative,
            cache           = True,
            params          = params,
        )
        
        print(f"✅ FEATURE ADAPTER data yang tersedia: {df.shape} | Jumlah Baris: {len(df)}")
        
    except Exception as exc:  # noqa: BLE001 — adapter must be resilient
        # Jangan crash UI — log saja.
        print(f"[feature_adapter] load_features() error → fallback legacy: {exc}")
        df = pd.DataFrame()

    # 2) Fallback legacy bila perlu
    if (df is None or df.empty) and use_legacy_fallback and _LEGACY_AVAILABLE:
        try:
            # Legacy butuh format "YYYY-MM-DD" atau "YYYY-MM"; cukup hari pertama bulan itu.
            yymm_first = f"{start.year:04d}-{start.month:02d}-01"
            df = _legacy_read_monthly(
                data_dir=data_dir,
                symbol=symbol,
                derivative=derivative,
                timeframe=timeframe,
                year_month=yymm_first,
            )
        except Exception as exc:  # noqa: BLE001
            print(f"[feature_adapter] legacy read_monthly_parquet error: {exc}")
            df = pd.DataFrame()

    # 3) Normalize tz untuk UI
    if df is None:
        return pd.DataFrame()
    return _ensure_dt_tz(df, tz)


# =============================================================================
#  PUBLIC: DAILY LOADER (drop-in untuk Data_State_Parquete_Getter)
# =============================================================================
def load_daily_df(
    symbol              : str,
    date_str            : str,
    *,
    derivative          : str = "futures",
    timeframe           : str = "1m",
    tz                  : str | None = DEFAULT_UI_TZ,
    data_dir            : Path | None = None,
    use_legacy_fallback : bool = True,
) -> pd.DataFrame:
    """Ambil DataFrame untuk satu hari kalender (00:00 → 24:00 UTC).

    Sama strategi: Pilar 1 dulu, fallback ke `read_daily_parquet` legacy.
    """
    data_dir = Path(data_dir) if data_dir is not None else DATA_DIR_BASE

    d = pd.Timestamp(date_str)
    start = pd.Timestamp(d.date(), tz="UTC")
    end = start + pd.Timedelta(days=1)

    df = pd.DataFrame()
    try:
        df = load_features(
            symbol=symbol,
            timeframe=timeframe,
            start=start,
            end=end,
            features=None,
            derivative=derivative,
            cache=True,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[feature_adapter] load_features() daily error → fallback legacy: {exc}")
        df = pd.DataFrame()

    if (df is None or df.empty) and use_legacy_fallback and _LEGACY_AVAILABLE:
        try:
            df = _legacy_read_daily(
                data_dir=data_dir,
                symbol=symbol,
                derivative=derivative,
                timeframe=timeframe,
                date_str=date_str,
            )
        except FileNotFoundError:
            df = pd.DataFrame()
        except Exception as exc:  # noqa: BLE001
            print(f"[feature_adapter] legacy read_daily_parquet error: {exc}")
            df = pd.DataFrame()

    if df is None:
        return pd.DataFrame()
    return _ensure_dt_tz(df, tz)


def load_entire_df(
    symbol              : str,
    # date_str            : str,
    *,
    derivative          : str           = "futures",
    timeframe           : str           = "1m",
    tz                  : str | None    = DEFAULT_UI_TZ,
    data_dir            : Path | None   = None,
    use_legacy_fallback : bool          = True,
    
) -> pd.DataFrame:
    data_dir = Path(data_dir) if data_dir is not None else DATA_DIR_BASE
    
    

__all__ = [
    "DATA_DIR_BASE",
    "DEFAULT_UI_TZ",
    "load_monthly_df",
    "load_daily_df",
    "load_entire_df"
]
