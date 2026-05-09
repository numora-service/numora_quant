"""
_tutorial_state.py — State untuk Tutorial UI Pilar 1.

State ini meng-orkestrasi 4 langkah workflow:
    1. AMBIL DATA  (load_features dari parquet/Binance)
    2. FEATURE     (apply_features dari registry, pilih lewat checkbox)
    3. RESAMPLE    (resample_with_features ke TF target, default 1D offset 8h)
    4. LABEL       (apply_labelers, pilih lewat checkbox)
    5. ANALYTICS   (correlation_matrix, hit_rate, kmeans_regime)

Semua step sudah terhubung ke modul kalkulasi nyata, jadi user bisa lihat
output sungguhan di UI tanpa nulis code.
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import plotly.graph_objects as go
import reflex as rx

# === Pilar 1 — Calculation imports ===
from numora_quant._quant_core_calculation._1_data_n_research.api import FeatureLoader
from numora_quant._quant_core_calculation._1_data_n_research.resampler import (
    resample_with_features,
)
from numora_quant._quant_core_calculation._1_data_n_research.labelers import (
    apply_labelers,
)
from numora_quant._quant_core_calculation._1_data_n_research.analytics import (
    correlation_matrix,
    hit_rate,
    kmeans_regime,
)
from numora_quant._quant_core_calculation._1_data_n_research.normalize.schema import (
    add_deterministic_features,
    validate_ohlcv,
)


# Path absolut ke folder offline parquet (relatif ke root repo).
# Penting: api.FeatureLoader default-nya pakai './_offline_data' yang relatif ke
# CWD — kalau Reflex dijalankan dari root repo, path itu salah dan loader bakal
# fallback ke Binance API. Jadi kita inject DATA_DIR eksplisit ke loader.
_REPO_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = _REPO_ROOT / "numora_quant" / "_quant_core_calculation" / "_1_data_n_research" / "_offline_data"

# Loader singleton — re-use cache di RAM antar run.
_LOADER: FeatureLoader | None = None


def _get_loader() -> FeatureLoader:
    global _LOADER
    if _LOADER is None:
        _LOADER = FeatureLoader(data_dir=DATA_DIR)
    return _LOADER


class TutorialState(rx.State):
    """State untuk Tutorial UI Pilar 1 (4 step end-to-end)."""

    # -------------------------------------------------------------- INPUTS
    symbol          : str = "BTCUSDT"
    derivative      : str = "futures"
    start_date      : str = (date.today() - timedelta(days=120)).strftime("%Y-%m-%d")
    end_date        : str = (date.today() - timedelta(days=1)).strftime("%Y-%m-%d")
    base_timeframe  : str = "1m"

    # Step 2 — Feature picker (dipakai feature_checkbox_grid)
    selected_features: list[str] = ["vwap", "ema", "bollinger", "aggression"]

    # Mode offline-only: kalau True, tidak akan fallback ke Binance API.
    # Default True karena environment user belum tentu punya akses Binance.
    offline_only: bool = True

    # Step 3 — Timeframe picker (dipakai timeframe_picker)
    selected_timeframe: str = "1D"

    # Step 4 — Labeler picker (dipakai labeler_checkbox_grid)
    selected_labelers: list[str] = ["forward_return", "volatility_regime"]

    # Step 5 — Analytics target columns
    correlation_columns: list[str] = ["close", "fr_return"]

    # -------------------------------------------------------------- STATUS
    status_message: str = "Klik 'Jalankan Pipeline' untuk mulai."
    is_running: bool = False
    n_rows_raw: int = 0
    n_rows_resampled: int = 0
    n_rows_labeled: int = 0

    # -------------------------------------------------------------- OUTPUT (tabel preview)
    # Format: headers (list[str]) + rows (list[list[str]]) — render-friendly di rx.foreach.
    feature_preview_headers: list[str] = []
    feature_preview_rows: list[list[str]] = []

    label_preview_headers: list[str] = []
    label_preview_rows: list[list[str]] = []

    correlation_headers: list[str] = []
    correlation_rows: list[list[str]] = []

    hit_rate_headers: list[str] = []
    hit_rate_rows: list[list[str]] = []

    # -------------------------------------------------------------- SAVE TO PARQUET
    is_saving: bool = False
    save_message: str = ""
    saved_files: list[str] = []  # list path file parquet yang ditulis

    # ===================================================================
    # EVENT HANDLERS
    # ===================================================================

    @rx.event
    def toggle_feature(self, name: str):
        """Toggle satu feature di selected_features (dipakai feature_checkbox_grid)."""
        if name in self.selected_features:
            self.selected_features = [f for f in self.selected_features if f != name]
        else:
            self.selected_features = [*self.selected_features, name]

    @rx.event
    def toggle_labeler(self, name: str):
        """Toggle satu labeler di selected_labelers (dipakai labeler_checkbox_grid)."""
        if name in self.selected_labelers:
            self.selected_labelers = [l for l in self.selected_labelers if l != name]
        else:
            self.selected_labelers = [*self.selected_labelers, name]

    @rx.event
    def set_timeframe(self, value: str):
        """Set TF target untuk resampler (dipakai timeframe_picker)."""
        self.selected_timeframe = value

    @rx.event
    def set_symbol(self, value: str):
        self.symbol = value

    @rx.event
    def set_start_date(self, value: str):
        self.start_date = value

    @rx.event
    def set_end_date(self, value: str):
        self.end_date = value

    @rx.event
    def toggle_offline_only(self, value: bool):
        self.offline_only = bool(value)

    # ===================================================================
    # PIPELINE
    # ===================================================================

    @rx.event
    def run_pipeline(self):
        """Jalankan 4-step pipeline: load → feature → resample → label → analytics."""
        self.is_running = True
        self.status_message = "⏳ Step 1/5: Mengambil data..."
        yield

        try:
            # ===== STEP 1 — AMBIL DATA =====
            loader = _get_loader()
            if self.offline_only:
                # Hanya baca dari parquet — tanpa fallback ke Binance API.
                df_raw = loader.store.read_range(
                    self.symbol,
                    self.base_timeframe,
                    self.start_date,
                    self.end_date,
                    derivative=self.derivative,
                )
                # Mirror normalisasi yang dilakukan FeatureLoader.load_features
                # supaya schema downstream konsisten (datetime UTC, deterministik features).
                if not df_raw.empty:
                    df_raw = validate_ohlcv(df_raw, strict=False)
                    df_raw = add_deterministic_features(df_raw)
            else:
                df_raw = loader.load_features(
                    self.symbol,
                    self.base_timeframe,
                    self.start_date,
                    self.end_date,
                    features=[],
                    derivative=self.derivative,
                )
            self.n_rows_raw = len(df_raw)
            if df_raw.empty:
                self.status_message = (
                    f"⚠️ Data kosong untuk {self.symbol} {self.base_timeframe} "
                    f"{self.start_date}→{self.end_date}. "
                    f"Pastikan file parquet ada di {DATA_DIR}/{self.symbol}/"
                    f"{self.derivative}/{self.base_timeframe}/, atau matikan mode offline."
                )
                self.is_running = False
                yield
                return

            self.status_message = (
                f"✅ Step 1 OK ({self.n_rows_raw:,} baris). Step 2/5: Resample + feature..."
            )
            yield

            # ===== STEP 2 + 3 — FEATURE + RESAMPLE =====
            tf_map = {
                "1m": "1min", "5m": "5min", "15m": "15min",
                "1h": "1h", "4h": "4h", "1D": "24h", "1W": "168h",
            }
            tf_pandas = tf_map.get(self.selected_timeframe, "24h")

            df_resampled = resample_with_features(
                df_raw,
                TF=tf_pandas,
                features=list(self.selected_features),
                offset="8h",  # Numora convention: 08:00 WITA boundary
            )
            self.n_rows_resampled = len(df_resampled)

            # Preview 5 baris pertama (max 8 kolom biar muat layar)
            preview_df = df_resampled.head(5).copy()
            cols_show = list(preview_df.columns)[:8]
            self.feature_preview_headers = cols_show
            self.feature_preview_rows = _df_to_str_rows(preview_df, cols_show)

            self.status_message = (
                f"✅ Step 2-3 OK ({self.n_rows_resampled} candle {self.selected_timeframe}). "
                f"Step 4/5: Apply labeler..."
            )
            yield

            # ===== STEP 4 — LABEL =====
            df_labeled = df_resampled
            if self.selected_labelers:
                df_labeled = apply_labelers(
                    df_resampled,
                    list(self.selected_labelers),
                )
            self.n_rows_labeled = len(df_labeled)

            label_preview_df = df_labeled.head(5).copy()
            # Prioritaskan kolom label di depan supaya kelihatan di preview
            label_cols = [c for c in label_preview_df.columns if c.endswith(("_label", "_return", "regime"))]
            other_cols = [c for c in label_preview_df.columns if c not in label_cols][:6]
            cols_show2 = (other_cols + label_cols)[:10]
            self.label_preview_headers = cols_show2
            self.label_preview_rows = _df_to_str_rows(label_preview_df, cols_show2)

            self.status_message = "✅ Step 4 OK. Step 5/5: Analytics..."
            yield

            # ===== STEP 5 — ANALYTICS =====
            # 5a. Correlation matrix antar feature numerik utama
            numeric_cols = [
                c for c in df_labeled.columns
                if df_labeled[c].dtype.kind in "fi"
                and c not in ("open_time", "close_time")
            ][:8]  # batasi 8 kolom biar matrix-nya readable

            if len(numeric_cols) >= 2:
                corr = correlation_matrix(df_labeled, numeric_cols, method="pearson")
                self.correlation_headers = ["feature"] + list(corr.columns)
                rows = []
                for c1 in corr.index:
                    row = [str(c1)]
                    for c2 in corr.columns:
                        v = corr.loc[c1, c2]
                        row.append(f"{v:.3f}" if pd.notna(v) else "-")
                    rows.append(row)
                self.correlation_rows = rows
            else:
                self.correlation_headers = []
                self.correlation_rows = []

            # 5b. Hit rate per volatility regime (kalau labeler vol_regime aktif)
            if (
                "volatility_regime" in self.selected_labelers
                and "vol_regime" in df_labeled.columns
                and "fr_return" in df_labeled.columns
            ):
                hr = hit_rate(
                    df_labeled,
                    group_col="vol_regime",
                    target_col="fr_return",
                    threshold=0.0,
                )
                hr_cols = list(hr.columns)
                self.hit_rate_headers = hr_cols
                self.hit_rate_rows = _df_to_str_rows(hr, hr_cols)
            else:
                self.hit_rate_headers = []
                self.hit_rate_rows = []

            self.status_message = (
                f"✅ Pipeline selesai. "
                f"Raw={self.n_rows_raw:,} → Resample={self.n_rows_resampled} → "
                f"Label={self.n_rows_labeled}. "
                f"Lihat tabel di bawah."
            )

        except Exception as e:
            self.status_message = f"❌ Error: {type(e).__name__}: {e}"

        finally:
            self.is_running = False
            yield

    # ===================================================================
    # COMPUTED VARS — display string
    # ===================================================================

    @rx.var
    def selected_features_display(self) -> str:
        return ", ".join(self.selected_features) if self.selected_features else "(none)"

    @rx.var
    def selected_labelers_display(self) -> str:
        return ", ".join(self.selected_labelers) if self.selected_labelers else "(none)"

    # ===================================================================
    # SAVE LABELS TO PARQUET (apply_labels dengan save=True)
    # ===================================================================

    @rx.event
    def save_labels_to_disk(self):
        """Persist hasil labeler ke parquet.

        Pipeline-nya identik dengan ``run_pipeline`` (1m → resample → label),
        tapi memakai ``run_labelers_pipeline(save=True)`` supaya hasilnya
        di-tulis ke ``_offline_data/labeled/<SYMBOL>/{ohlc,flow,performance}/``.
        """
        from numora_quant._quant_core_calculation._1_data_n_research.labelers.run import (
            run_labelers_pipeline,
        )
        from numora_quant._quant_core_calculation._1_data_n_research.labelers.io import (
            DEFAULT_LABELED_ROOT,
            list_ohlc_indicators,
            list_flow_indicators,
        )

        if not self.selected_labelers:
            self.save_message = "⚠️ Pilih minimal 1 labeler dulu."
            yield
            return

        self.is_saving = True
        self.save_message = "⏳ Menyimpan ke parquet..."
        self.saved_files = []
        yield

        try:
            # ===== STEP 1 — LOAD =====
            loader = _get_loader()
            if self.offline_only:
                df_raw = loader.store.read_range(
                    self.symbol,
                    self.base_timeframe,
                    self.start_date,
                    self.end_date,
                    derivative=self.derivative,
                )
                if not df_raw.empty:
                    df_raw = validate_ohlcv(df_raw, strict=False)
                    df_raw = add_deterministic_features(df_raw)
            else:
                df_raw = loader.load_features(
                    self.symbol,
                    self.base_timeframe,
                    self.start_date,
                    self.end_date,
                    features=[],
                    derivative=self.derivative,
                )

            if df_raw.empty:
                self.save_message = (
                    f"⚠️ Data kosong untuk {self.symbol} {self.base_timeframe} "
                    f"{self.start_date}→{self.end_date}."
                )
                self.is_saving = False
                yield
                return

            # ===== STEP 2+3 — RESAMPLE + FEATURE =====
            tf_map = {
                "1m": "1min", "5m": "5min", "15m": "15min",
                "1h": "1h", "4h": "4h", "1D": "24h", "1W": "168h",
            }
            tf_pandas = tf_map.get(self.selected_timeframe, "24h")
            df_resampled = resample_with_features(
                df_raw,
                TF=tf_pandas,
                features=list(self.selected_features),
                offset="8h",
            )

            # ===== STEP 4 — RUN LABELERS PIPELINE (save=True) =====
            run_labelers_pipeline(
                df_resampled,
                symbol=self.symbol,
                timeframe=self.selected_timeframe,
                labelers=list(self.selected_labelers),
                base_dir=DEFAULT_LABELED_ROOT,
                save=True,
                yearly_backtest=True,
            )

            sym = self.symbol.upper()
            ohlc_inds = list_ohlc_indicators(sym, base_dir=DEFAULT_LABELED_ROOT)
            flow_inds = list_flow_indicators(sym, base_dir=DEFAULT_LABELED_ROOT)

            files: list[str] = []
            for ind in ohlc_inds:
                files.append(f"ohlc/{ind}.parquet")
            for ind in flow_inds:
                files.append(f"flow/{ind}.parquet")
            self.saved_files = files

            base_rel = DEFAULT_LABELED_ROOT / sym
            self.save_message = (
                f"✅ Tersimpan ke {base_rel}. "
                f"OHLC={len(ohlc_inds)} file, Flow={len(flow_inds)} file."
            )
        except Exception as e:
            self.save_message = f"❌ Save error: {type(e).__name__}: {e}"
        finally:
            self.is_saving = False
            yield


def _df_to_str_rows(df: pd.DataFrame, columns: list[str]) -> list[list[str]]:
    """Konversi DataFrame → list[list[str]] aman untuk Reflex Var rendering."""
    out: list[list[str]] = []
    for _, r in df[columns].iterrows():
        row = []
        for c in columns:
            v = r[c]
            if pd.isna(v):
                row.append("-")
            elif isinstance(v, float):
                row.append(f"{v:.4f}")
            else:
                row.append(str(v))
        out.append(row)
    return out


__all__ = ["TutorialState"]

"""
_tutorial_state.py — State untuk Tutorial UI Pilar 1.

State ini meng-orkestrasi 4 langkah workflow:
    1. AMBIL DATA  (load_features dari parquet/Binance)
    2. FEATURE     (apply_features dari registry, pilih lewat checkbox)
    3. RESAMPLE    (resample_with_features ke TF target, default 1D offset 8h)
    4. LABEL       (apply_labelers, pilih lewat checkbox)
    5. ANALYTICS   (correlation_matrix, hit_rate, kmeans_regime)

Semua step sudah terhubung ke modul kalkulasi nyata, jadi user bisa lihat
output sungguhan di UI tanpa nulis code.
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import plotly.graph_objects as go
import reflex as rx

# === Pilar 1 — Calculation imports ===
from numora_quant._quant_core_calculation._1_data_n_research.api import FeatureLoader
from numora_quant._quant_core_calculation._1_data_n_research.resampler import (
    resample_with_features,
)
from numora_quant._quant_core_calculation._1_data_n_research.labelers import (
    apply_labelers,
)
from numora_quant._quant_core_calculation._1_data_n_research.analytics import (
    correlation_matrix,
    hit_rate,
    kmeans_regime,
)
from numora_quant._quant_core_calculation._1_data_n_research.normalize.schema import (
    add_deterministic_features,
    validate_ohlcv,
)


# Path absolut ke folder offline parquet (relatif ke root repo).
# Penting: api.FeatureLoader default-nya pakai './_offline_data' yang relatif ke
# CWD — kalau Reflex dijalankan dari root repo, path itu salah dan loader bakal
# fallback ke Binance API. Jadi kita inject DATA_DIR eksplisit ke loader.
_REPO_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = _REPO_ROOT / "numora_quant" / "_quant_core_calculation" / "_1_data_n_research" / "_offline_data"

# Loader singleton — re-use cache di RAM antar run.
_LOADER: FeatureLoader | None = None


def _get_loader() -> FeatureLoader:
    global _LOADER
    if _LOADER is None:
        _LOADER = FeatureLoader(data_dir=DATA_DIR)
    return _LOADER


class TutorialState(rx.State):
    """State untuk Tutorial UI Pilar 1 (4 step end-to-end)."""

    # -------------------------------------------------------------- INPUTS
    symbol: str = "BTCUSDT"
    derivative: str = "futures"
    start_date: str = (date.today() - timedelta(days=120)).strftime("%Y-%m-%d")
    end_date: str = (date.today() - timedelta(days=1)).strftime("%Y-%m-%d")
    base_timeframe: str = "1m"

    # Step 2 — Feature picker (dipakai feature_checkbox_grid)
    selected_features: list[str] = ["vwap", "ema", "bollinger", "aggression"]

    # Mode offline-only: kalau True, tidak akan fallback ke Binance API.
    # Default True karena environment user belum tentu punya akses Binance.
    offline_only: bool = True

    # Step 3 — Timeframe picker (dipakai timeframe_picker)
    selected_timeframe: str = "1D"

    # Step 4 — Labeler picker (dipakai labeler_checkbox_grid)
    selected_labelers: list[str] = ["forward_return", "volatility_regime"]

    # Step 5 — Analytics target columns
    correlation_columns: list[str] = ["close", "fr_return"]

    # -------------------------------------------------------------- STATUS
    status_message: str = "Klik 'Jalankan Pipeline' untuk mulai."
    is_running: bool = False
    n_rows_raw: int = 0
    n_rows_resampled: int = 0
    n_rows_labeled: int = 0

    # -------------------------------------------------------------- OUTPUT (tabel preview)
    # Format: headers (list[str]) + rows (list[list[str]]) — render-friendly di rx.foreach.
    feature_preview_headers: list[str] = []
    feature_preview_rows: list[list[str]] = []

    label_preview_headers: list[str] = []
    label_preview_rows: list[list[str]] = []

    correlation_headers: list[str] = []
    correlation_rows: list[list[str]] = []

    hit_rate_headers: list[str] = []
    hit_rate_rows: list[list[str]] = []

    # ===================================================================
    # EVENT HANDLERS
    # ===================================================================

    @rx.event
    def toggle_feature(self, name: str):
        """Toggle satu feature di selected_features (dipakai feature_checkbox_grid)."""
        if name in self.selected_features:
            self.selected_features = [f for f in self.selected_features if f != name]
        else:
            self.selected_features = [*self.selected_features, name]

    @rx.event
    def toggle_labeler(self, name: str):
        """Toggle satu labeler di selected_labelers (dipakai labeler_checkbox_grid)."""
        if name in self.selected_labelers:
            self.selected_labelers = [l for l in self.selected_labelers if l != name]
        else:
            self.selected_labelers = [*self.selected_labelers, name]

    @rx.event
    def set_timeframe(self, value: str):
        """Set TF target untuk resampler (dipakai timeframe_picker)."""
        self.selected_timeframe = value

    @rx.event
    def set_symbol(self, value: str):
        self.symbol = value

    @rx.event
    def set_start_date(self, value: str):
        self.start_date = value

    @rx.event
    def set_end_date(self, value: str):
        self.end_date = value

    @rx.event
    def toggle_offline_only(self, value: bool):
        self.offline_only = bool(value)

    # ===================================================================
    # PIPELINE
    # ===================================================================

    @rx.event
    def run_pipeline(self):
        """Jalankan 4-step pipeline: load → feature → resample → label → analytics."""
        self.is_running = True
        self.status_message = "⏳ Step 1/5: Mengambil data..."
        yield

        try:
            # ===== STEP 1 — AMBIL DATA =====
            loader = _get_loader()
            if self.offline_only:
                # Hanya baca dari parquet — tanpa fallback ke Binance API.
                df_raw = loader.store.read_range(
                    self.symbol,
                    self.base_timeframe,
                    self.start_date,
                    self.end_date,
                    derivative=self.derivative,
                )
                # Mirror normalisasi yang dilakukan FeatureLoader.load_features
                # supaya schema downstream konsisten (datetime UTC, deterministik features).
                if not df_raw.empty:
                    df_raw = validate_ohlcv(df_raw, strict=False)
                    df_raw = add_deterministic_features(df_raw)
            else:
                df_raw = loader.load_features(
                    self.symbol,
                    self.base_timeframe,
                    self.start_date,
                    self.end_date,
                    features=[],
                    derivative=self.derivative,
                )
            self.n_rows_raw = len(df_raw)
            if df_raw.empty:
                self.status_message = (
                    f"⚠️ Data kosong untuk {self.symbol} {self.base_timeframe} "
                    f"{self.start_date}→{self.end_date}. "
                    f"Pastikan file parquet ada di {DATA_DIR}/{self.symbol}/"
                    f"{self.derivative}/{self.base_timeframe}/, atau matikan mode offline."
                )
                self.is_running = False
                yield
                return

            self.status_message = (
                f"✅ Step 1 OK ({self.n_rows_raw:,} baris). Step 2/5: Resample + feature..."
            )
            yield

            # ===== STEP 2 + 3 — FEATURE + RESAMPLE =====
            tf_map = {
                "1m": "1min", "5m": "5min", "15m": "15min",
                "1h": "1h", "4h": "4h", "1D": "24h", "1W": "168h",
            }
            tf_pandas = tf_map.get(self.selected_timeframe, "24h")

            df_resampled = resample_with_features(
                df_raw,
                TF=tf_pandas,
                features=list(self.selected_features),
                offset="8h",  # Numora convention: 08:00 WITA boundary
            )
            self.n_rows_resampled = len(df_resampled)

            # Preview 5 baris pertama (max 8 kolom biar muat layar)
            preview_df = df_resampled.head(5).copy()
            cols_show = list(preview_df.columns)[:8]
            self.feature_preview_headers = cols_show
            self.feature_preview_rows = _df_to_str_rows(preview_df, cols_show)

            self.status_message = (
                f"✅ Step 2-3 OK ({self.n_rows_resampled} candle {self.selected_timeframe}). "
                f"Step 4/5: Apply labeler..."
            )
            yield

            # ===== STEP 4 — LABEL =====
            df_labeled = df_resampled
            if self.selected_labelers:
                df_labeled = apply_labelers(
                    df_resampled,
                    list(self.selected_labelers),
                )
            self.n_rows_labeled = len(df_labeled)

            label_preview_df = df_labeled.head(5).copy()
            # Prioritaskan kolom label di depan supaya kelihatan di preview
            label_cols = [c for c in label_preview_df.columns if c.endswith(("_label", "_return", "regime"))]
            other_cols = [c for c in label_preview_df.columns if c not in label_cols][:6]
            cols_show2 = (other_cols + label_cols)[:10]
            self.label_preview_headers = cols_show2
            self.label_preview_rows = _df_to_str_rows(label_preview_df, cols_show2)

            self.status_message = "✅ Step 4 OK. Step 5/5: Analytics..."
            yield

            # ===== STEP 5 — ANALYTICS =====
            # 5a. Correlation matrix antar feature numerik utama
            numeric_cols = [
                c for c in df_labeled.columns
                if df_labeled[c].dtype.kind in "fi"
                and c not in ("open_time", "close_time")
            ][:8]  # batasi 8 kolom biar matrix-nya readable

            if len(numeric_cols) >= 2:
                corr = correlation_matrix(df_labeled, numeric_cols, method="pearson")
                self.correlation_headers = ["feature"] + list(corr.columns)
                rows = []
                for c1 in corr.index:
                    row = [str(c1)]
                    for c2 in corr.columns:
                        v = corr.loc[c1, c2]
                        row.append(f"{v:.3f}" if pd.notna(v) else "-")
                    rows.append(row)
                self.correlation_rows = rows
            else:
                self.correlation_headers = []
                self.correlation_rows = []

            # 5b. Hit rate per volatility regime (kalau labeler vol_regime aktif)
            if (
                "volatility_regime" in self.selected_labelers
                and "vol_regime" in df_labeled.columns
                and "fr_return" in df_labeled.columns
            ):
                hr = hit_rate(
                    df_labeled,
                    group_col="vol_regime",
                    target_col="fr_return",
                    threshold=0.0,
                )
                hr_cols = list(hr.columns)
                self.hit_rate_headers = hr_cols
                self.hit_rate_rows = _df_to_str_rows(hr, hr_cols)
            else:
                self.hit_rate_headers = []
                self.hit_rate_rows = []

            self.status_message = (
                f"✅ Pipeline selesai. "
                f"Raw={self.n_rows_raw:,} → Resample={self.n_rows_resampled} → "
                f"Label={self.n_rows_labeled}. "
                f"Lihat tabel di bawah."
            )

        except Exception as e:
            self.status_message = f"❌ Error: {type(e).__name__}: {e}"

        finally:
            self.is_running = False
            yield

    # ===================================================================
    # COMPUTED VARS — display string
    # ===================================================================

    @rx.var
    def selected_features_display(self) -> str:
        return ", ".join(self.selected_features) if self.selected_features else "(none)"

    @rx.var
    def selected_labelers_display(self) -> str:
        return ", ".join(self.selected_labelers) if self.selected_labelers else "(none)"


def _df_to_str_rows(df: pd.DataFrame, columns: list[str]) -> list[list[str]]:
    """Konversi DataFrame → list[list[str]] aman untuk Reflex Var rendering."""
    out: list[list[str]] = []
    for _, r in df[columns].iterrows():
        row = []
        for c in columns:
            v = r[c]
            if pd.isna(v):
                row.append("-")
            elif isinstance(v, float):
                row.append(f"{v:.4f}")
            else:
                row.append(str(v))
        out.append(row)
    return out


__all__ = ["TutorialState"]
