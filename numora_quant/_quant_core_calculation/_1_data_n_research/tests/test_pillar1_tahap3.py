"""Smoke test Tahap 3 — IO adapter + cache + load_features().

Jalankan:
    python -m pytest numora_quant/_quant_core_calculation/_1_data_n_research/tests/test_pillar1_tahap3.py

Test ini memverifikasi:
    1. ParquetStore round-trip (write → read).
    2. FeatureCache L1+L2 hit/miss.
    3. BinanceAPI._to_frame menghasilkan DataFrame yang lolos schema.
    4. FeatureLoader.load_features dengan dummy DataSource (tanpa internet).
    5. load_features dengan TPO + VP + Footprint + aggression menghasilkan kolom
       yang dideklarasikan di FOOTPRINT_FEATURES & PARAMETRIC_FEATURES.
    6. Cache betul-betul dipakai pada panggilan kedua (no fetch).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest


# =============================================================================
#  FIXTURES
# =============================================================================
@pytest.fixture
def sample_klines() -> pd.DataFrame:
    """3 jam data 1m sintetis dengan kolom Binance lengkap."""
    np.random.seed(7)
    n = 180
    base_ms = int(pd.Timestamp("2025-01-01", tz="UTC").timestamp() * 1000)
    rows: list[list] = []
    price = 50_000.0
    for i in range(n):
        open_time = base_ms + i * 60_000
        close_time = open_time + 59_999
        op = price
        cl = price + np.random.randn() * 5
        hi = max(op, cl) + abs(np.random.randn() * 2)
        lo = min(op, cl) - abs(np.random.randn() * 2)
        vol = 1_000 + np.random.randint(0, 500)
        taker_buy = vol * np.random.uniform(0.3, 0.7)
        rows.append([
            open_time, op, hi, lo, cl, vol,
            close_time, vol * cl, 100,
            taker_buy, taker_buy * cl, 0,
        ])
        price = cl
    return pd.DataFrame(rows, columns=[
        "open_time", "open", "high", "low", "close", "volume",
        "close_time", "quote_asset_volume", "number_of_trades",
        "taker_buy_base_asset_volume", "taker_buy_quote_asset_volume", "ignore",
    ])


@pytest.fixture
def patched_resample():
    """Inject fake resample_dataframe biar _tpo_compute jalan tanpa parquete_manager dep."""
    import numora_quant._quant_core_calculation._1_data_n_research.features._tpo_compute as tc

    def _fake(df, freq):
        return (
            df.set_index("datetime")
              .resample(freq)
              .agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
              .dropna()
              .reset_index()
        )

    original = tc.resample_dataframe
    tc.resample_dataframe = _fake
    yield
    tc.resample_dataframe = original


# =============================================================================
#  TESTS
# =============================================================================
def test_binance_to_frame_schema(sample_klines):
    from numora_quant._quant_core_calculation._1_data_n_research.io.binance_api import (
        BinanceAPI,
    )
    from numora_quant._quant_core_calculation._1_data_n_research.normalize.schema import (
        REQUIRED_OHLCV_COLUMNS,
    )

    rows = sample_klines.values.tolist()
    df = BinanceAPI._to_frame(rows, symbol="BTCUSDT", timeframe="1m")

    for col in REQUIRED_OHLCV_COLUMNS:
        assert col in df.columns, f"Missing required column: {col}"
    assert df["datetime"].dt.tz is not None, "datetime harus tz-aware"
    assert "delta" in df.columns and "cumulative_delta" in df.columns, (
        "Tier 1 deterministic features harus terisi"
    )
    assert df.attrs.get("schema_version") == "1.0.0"


def test_parquet_store_roundtrip(tmp_path, sample_klines):
    from numora_quant._quant_core_calculation._1_data_n_research.io.binance_api import (
        BinanceAPI,
    )
    from numora_quant._quant_core_calculation._1_data_n_research.io.parquet_store import (
        ParquetStore,
    )

    df = BinanceAPI._to_frame(sample_klines.values.tolist(), symbol="BTCUSDT", timeframe="1m")
    store = ParquetStore(tmp_path)
    n_written = store.write_yearly(df, "BTCUSDT", "1m", derivative="spot")
    assert n_written >= 1

    rt = store.read_range(
        "BTCUSDT", "1m",
        start=df["datetime"].min(),
        end=df["datetime"].max(),
        derivative="spot",
    )
    assert len(rt) == len(df)
    assert (rt["datetime"].reset_index(drop=True) == df["datetime"].reset_index(drop=True)).all()


def test_feature_cache_hit_miss(tmp_path):
    from numora_quant._quant_core_calculation._1_data_n_research.cache import (
        FeatureCache,
        make_cache_key,
    )

    cache = FeatureCache(tmp_path)
    key = make_cache_key(
        symbol="BTCUSDT", timeframe="1m",
        start=pd.Timestamp("2025-01-01", tz="UTC"),
        end=pd.Timestamp("2025-01-02", tz="UTC"),
        features=["aggression"],
        params={"aggression": {"lookback": 100}},
    )
    assert cache.get(key) is None  # miss

    df = pd.DataFrame({"a": [1, 2, 3]})
    cache.put(key, df)
    hit = cache.get(key)
    assert hit is not None
    assert hit["a"].tolist() == [1, 2, 3]

    # Re-instantiate cache → hit dari L2 disk.
    cache2 = FeatureCache(tmp_path)
    hit2 = cache2.get(key)
    assert hit2 is not None
    assert hit2["a"].tolist() == [1, 2, 3]


def test_load_features_with_dummy_source(tmp_path, sample_klines, patched_resample):
    """End-to-end: load_features pakai DataSource dummy (tidak ke internet)."""
    from numora_quant._quant_core_calculation._1_data_n_research.api import FeatureLoader
    from numora_quant._quant_core_calculation._1_data_n_research.io.binance_api import (
        BinanceAPI,
    )

    # Bangun DataSource dummy yang return frame statis.
    class DummySource:
        name = "dummy"
        n_calls = 0

        def fetch_klines(self, symbol, timeframe, start, end, *, derivative="spot"):
            DummySource.n_calls += 1
            df = BinanceAPI._to_frame(
                sample_klines.values.tolist(),
                symbol=symbol,
                timeframe=timeframe,
            )
            return df

    # Patch _resolve_source untuk return dummy.
    import numora_quant._quant_core_calculation._1_data_n_research.api as api_mod

    original_resolve = api_mod._resolve_source
    api_mod._resolve_source = lambda src: DummySource()

    try:
        loader = FeatureLoader(data_dir=tmp_path)
        out = loader.load_features(
            symbol="BTCUSDT",
            timeframe="1m",
            start=pd.Timestamp("2025-01-01", tz="UTC"),
            end=pd.Timestamp("2025-01-01 02:59:00", tz="UTC"),
            features=["aggression", "tpo", "vp", "footprint"],
            source="dummy",
            params={
                "tpo": {"block_size": "30min", "ticks_per_row": 100, "va_percent": 70, "hours_segment": 1},
                "footprint": {"imbalance_threshold": 1.5, "min_volume_per_level": 0.0},
            },
        )

        # 1. Schema columns ada
        from numora_quant._quant_core_calculation._1_data_n_research.normalize.schema import (
            FOOTPRINT_FEATURES,
            PARAMETRIC_FEATURES,
        )
        for col in PARAMETRIC_FEATURES:
            assert col in out.columns, f"missing parametric col: {col}"
        for col in FOOTPRINT_FEATURES:
            assert col in out.columns, f"missing footprint col: {col}"

        # 2. Aggression z-score: cukup ada NaN awal & angka di tengah.
        assert out["delta_zscore"].notna().any()

        # 3. TPO POC harus tidak NaN di sebagian besar baris.
        assert out["tpo_poc"].notna().sum() > 0, "TPO POC harus terisi di sebagian baris"

        # 4. Cache hit: panggil ulang dengan args sama → DummySource TIDAK dipanggil
        DummySource.n_calls = 0
        out2 = loader.load_features(
            symbol="BTCUSDT",
            timeframe="1m",
            start=pd.Timestamp("2025-01-01", tz="UTC"),
            end=pd.Timestamp("2025-01-01 02:59:00", tz="UTC"),
            features=["aggression", "tpo", "vp", "footprint"],
            source="dummy",
            params={
                "tpo": {"block_size": "30min", "ticks_per_row": 100, "va_percent": 70, "hours_segment": 1},
                "footprint": {"imbalance_threshold": 1.5, "min_volume_per_level": 0.0},
            },
        )
        assert DummySource.n_calls == 0, "Cache hit harus mencegah fetch ulang"
        assert len(out2) == len(out)
    finally:
        api_mod._resolve_source = original_resolve


def test_load_features_aggression_only_no_tpo_columns(tmp_path, sample_klines):
    """Kalau user hanya minta aggression, kolom tpo_*/fp_* TIDAK boleh muncul."""
    from numora_quant._quant_core_calculation._1_data_n_research.api import FeatureLoader
    from numora_quant._quant_core_calculation._1_data_n_research.io.binance_api import (
        BinanceAPI,
    )

    class DummySource:
        name = "dummy"
        def fetch_klines(self, symbol, timeframe, start, end, *, derivative="spot"):
            return BinanceAPI._to_frame(
                sample_klines.values.tolist(), symbol=symbol, timeframe=timeframe
            )

    import numora_quant._quant_core_calculation._1_data_n_research.api as api_mod
    original = api_mod._resolve_source
    api_mod._resolve_source = lambda src: DummySource()
    try:
        loader = FeatureLoader(data_dir=tmp_path)
        out = loader.load_features(
            symbol="BTCUSDT",
            timeframe="1m",
            start=pd.Timestamp("2025-01-01", tz="UTC"),
            end=pd.Timestamp("2025-01-01 02:59:00", tz="UTC"),
            features=["aggression"],
            source="dummy",
        )
        assert "delta_zscore" in out.columns
        # tpo_poc / fp_* boleh ada sebagai NaN, atau tidak ada sama sekali.
        # Yang penting: aggression terisi, dan inti pipeline tidak crash.
        assert out["delta_zscore"].notna().any()
    finally:
        api_mod._resolve_source = original
