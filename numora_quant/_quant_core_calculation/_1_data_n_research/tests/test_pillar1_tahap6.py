"""
Tahap 6 — Plug-and-Play feature system tests.

Bukti hidup:
    1. @register_feature decorator mendaftarkan feature ke registry
    2. Schema kontrak (requires) raise MissingColumnError saat kolom hilang
    3. Auto-discovery: VWAP/Bollinger/EMA dari _examples/ otomatis terdaftar
    4. combine_features() deteksi konflik kolom antar feature
    5. End-to-end: load_features() dengan plugin VWAP + segmented TPO + aggression
       \u2192 kolom lengkap & tidak konflik
    6. Tambah indikator baru di runtime (simulasi user drop file) \u2192 langsung jalan
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from numora_quant._quant_core_calculation._1_data_n_research.api import (
    FeatureLoader,
    load_features,
)
from numora_quant._quant_core_calculation._1_data_n_research.features.registry import (
    FEATURE_REGISTRY,
    FeatureConflictError,
    MissingColumnError,
    UnknownFeatureError,
    apply_features,
    combine_features,
    feature_catalog,
    get_feature,
    list_features,
    register_feature,
)
from numora_quant._quant_core_calculation._1_data_n_research.io.parquet_store import (
    ParquetStore,
)


# =============================================================================
#  HELPERS
# =============================================================================
def _make_minute_frame(start_utc: str, n: int = 240) -> pd.DataFrame:
    idx = pd.date_range(start=start_utc, periods=n, freq="1min", tz="UTC")
    return pd.DataFrame(
        {
            "datetime": idx,
            "open": [100.0 + (i % 30) * 0.3 for i in range(n)],
            "high": [101.0 + (i % 30) * 0.3 for i in range(n)],
            "low": [99.0 + (i % 30) * 0.3 for i in range(n)],
            "close": [100.5 + (i % 30) * 0.3 for i in range(n)],
            "volume": [10.0 + i * 0.1 for i in range(n)],
            "number_of_trades": [5 + i for i in range(n)],
            "taker_buy_base_asset_volume": [4.0 + (i % 5) for i in range(n)],
            "symbol": "BTCUSDT",
            "timeframe": "1m",
        }
    )


# =============================================================================
#  TEST 1 \u2014 Decorator end-to-end
# =============================================================================
def test_register_feature_decorator_runtime_add():
    """Simulasi user drop file feature baru runtime \u2192 langsung tersedia."""

    @register_feature(
        name="momentum_test_t6",
        columns=["mom_test"],
        requires=["close"],
        description="Test plug-and-play",
        tier=2,
        default_params={"window": 5},
        override=True,
    )
    def _momentum(df: pd.DataFrame, *, window: int = 5) -> pd.DataFrame:
        df = df.copy()
        df["mom_test"] = df["close"].diff(window)
        return df

    assert "momentum_test_t6" in FEATURE_REGISTRY
    spec = get_feature("momentum_test_t6")
    assert spec.columns == ["mom_test"]
    assert spec.tier == 2

    df = _make_minute_frame("2026-04-01 00:00:00", n=20)
    out = apply_features(df, ["momentum_test_t6"])
    assert "mom_test" in out.columns
    # Pertama window NaN, sisa harus angka
    assert out["mom_test"].iloc[10:].notna().all()


# =============================================================================
#  TEST 2 \u2014 Schema kontrak (MissingColumnError)
# =============================================================================
def test_missing_column_error():
    """VWAP butuh volume \u2014 hapus kolom \u2192 harus raise MissingColumnError."""
    df = _make_minute_frame("2026-04-01 00:00:00", n=20).drop(columns=["volume"])
    with pytest.raises(MissingColumnError) as excinfo:
        apply_features(df, ["vwap"])
    assert "volume" in excinfo.value.missing
    assert excinfo.value.feature == "vwap"


# =============================================================================
#  TEST 3 \u2014 Auto-discovery example features
# =============================================================================
def test_examples_autodiscovered():
    names = list_features(tier=2)
    # demo VWAP/Bollinger/EMA harus auto-terdaftar
    assert "vwap" in names
    assert "bollinger" in names
    assert "ema" in names
    # Aliases bekerja
    spec_via_alias = get_feature("bb")  # alias \u2192 bollinger
    assert spec_via_alias.name == "bollinger"


# =============================================================================
#  TEST 4 \u2014 combine_features konflik detection
# =============================================================================
def test_combine_features_conflict_detection():
    """Daftar dua feature dgn output kolom yang sama \u2192 raise FeatureConflictError."""

    @register_feature(
        name="conflict_a_t6",
        columns=["x_conflict"],
        requires=["close"],
        tier=2,
        override=True,
    )
    def _a(df, **_kw):
        df = df.copy()
        df["x_conflict"] = 1
        return df

    @register_feature(
        name="conflict_b_t6",
        columns=["x_conflict"],  # sengaja sama dengan A
        requires=["close"],
        tier=2,
        override=True,
    )
    def _b(df, **_kw):
        df = df.copy()
        df["x_conflict"] = 2
        return df

    with pytest.raises(FeatureConflictError):
        combine_features(["conflict_a_t6", "conflict_b_t6"])

    # raise_on_conflict=False harus tetap return list
    specs = combine_features(["conflict_a_t6", "conflict_b_t6"], raise_on_conflict=False)
    assert len(specs) == 2


# =============================================================================
#  TEST 5 \u2014 End-to-end via load_features (column-wise + segmented bareng)
# =============================================================================
def test_load_features_combines_plugin_and_segmented(tmp_path: Path):
    """VWAP (plugin) + Bollinger + Aggression + TPO + VP \u2192 semua kolom muncul."""
    store = ParquetStore(tmp_path)
    df_seed = _make_minute_frame("2026-04-15 00:00:00", n=240)
    store.upsert(df_seed, "BTCUSDT", "1m", derivative="futures")

    loader = FeatureLoader(data_dir=tmp_path)
    out = loader.load_features(
        symbol="BTCUSDT",
        timeframe="1m",
        start=pd.Timestamp("2026-04-15", tz="UTC"),
        end=pd.Timestamp("2026-04-16", tz="UTC"),
        features=["vwap", "bollinger", "aggression", "tpo", "vp"],
        derivative="futures",
        cache=False,  # supaya benar-benar jalankan pipeline
    )

    # Plugin column-wise harus ada
    for col in ("vwap", "vwap_upper", "vwap_lower"):
        assert col in out.columns, f"VWAP plugin column '{col}' hilang"
    for col in ("bb_mid", "bb_upper", "bb_lower", "bb_width"):
        assert col in out.columns
    for col in ("delta_zscore", "is_buy_spike", "is_sell_spike"):
        assert col in out.columns
    # Segmented harus ada
    for col in ("tpo_poc", "tpo_vah", "tpo_val"):
        assert col in out.columns
    for col in ("vp_poc", "vp_vah", "vp_val"):
        assert col in out.columns

    # VWAP harus angka valid (no all-NaN)
    assert out["vwap"].notna().any()
    assert out["bb_mid"].notna().any()
    assert len(out) == len(df_seed)


# =============================================================================
#  TEST 6 \u2014 feature_catalog & list_features filter
# =============================================================================
def test_feature_catalog_filters():
    catalog = feature_catalog()
    assert isinstance(catalog, list)
    assert all("name" in r and "tier" in r and "columns" in r for r in catalog)

    seg = list_features(segmented=True)
    assert "tpo" in seg and "vp" in seg and "footprint" in seg

    not_seg = list_features(segmented=False)
    assert "vwap" in not_seg and "aggression" in not_seg
    assert "tpo" not in not_seg


# =============================================================================
#  TEST 7 \u2014 Unknown feature is ignored gracefully
# =============================================================================
def test_unknown_feature_in_load_features_is_skipped(tmp_path: Path):
    store = ParquetStore(tmp_path)
    df_seed = _make_minute_frame("2026-04-01 00:00:00", n=60)
    store.upsert(df_seed, "BTCUSDT", "1m", derivative="futures")

    loader = FeatureLoader(data_dir=tmp_path)
    out = loader.load_features(
        symbol="BTCUSDT",
        timeframe="1m",
        start=pd.Timestamp("2026-04-01", tz="UTC"),
        end=pd.Timestamp("2026-04-02", tz="UTC"),
        features=["this_does_not_exist", "vwap"],
        cache=False,
        derivative="futures",
    )
    # VWAP tetap diapply, unknown di-skip
    assert "vwap" in out.columns
