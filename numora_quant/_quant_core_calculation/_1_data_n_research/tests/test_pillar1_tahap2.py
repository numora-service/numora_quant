"""Smoke test Tahap 2 — split compute vs visual.

Jalankan: python -m pytest numora_quant/_quant_core_calculation/_1_data_n_research/tests/

Test ini memverifikasi:
    1. Compute layer (_tpo_compute) bisa di-import tanpa Plotly.
    2. Output Ultra_TPO BARU identik dengan output TPO.py LAMA (parity).
    3. Footprint metrics keluar valid.
    4. Figure builders Plotly masih bekerja.
"""

import numpy as np
import pandas as pd
import pytest


@pytest.fixture
def sample_df():
    np.random.seed(123)
    n = 240
    df = pd.DataFrame({
        'datetime': pd.date_range('2025-01-01', periods=n, freq='min', tz='UTC'),
        'symbol': 'BTCUSDT', 'timeframe': '1m',
    })
    df['open']   = 50000 + np.cumsum(np.random.randn(n) * 5)
    df['close']  = df['open'] + np.random.randn(n) * 3
    df['high']   = df[['open','close']].max(axis=1) + np.abs(np.random.randn(n)) * 2
    df['low']    = df[['open','close']].min(axis=1) - np.abs(np.random.randn(n)) * 2
    df['volume'] = 1000.0 + np.random.randint(0, 500, n)
    df['taker_buy_base_asset_volume'] = df['volume'] * np.random.uniform(0.3, 0.7, n)
    return df


def _patch_resample():
    """Patch resample_dataframe karena parquete_manager butuh deps berat."""
    import numora_quant._quant_core_calculation._1_data_n_research.features._tpo_compute as tc
    if tc.resample_dataframe is None:
        def fake_resample(df, freq):
            return (df.set_index('datetime')
                      .resample(freq)
                      .agg({'open':'first','high':'max','low':'min','close':'last','volume':'sum'})
                      .dropna()
                      .reset_index())
        tc.resample_dataframe = fake_resample


def test_compute_importable_without_plotly():
    """_tpo_compute harus bisa di-import tanpa Plotly (untuk Pilar 2-5)."""
    from numora_quant._quant_core_calculation._1_data_n_research.features._tpo_compute import (
        Segmented_TPO, Ultra_TPO, Generate_Value_Area
    )
    assert callable(Ultra_TPO)


def test_ultra_tpo_parity(sample_df):
    """Compute baru harus produce output identik dengan TPO.py original."""
    _patch_resample()
    from numora_quant._quant_core_calculation._1_data_n_research.features._tpo_compute import Ultra_TPO as NewUltra
    
    # Patch juga modul lama
    try:
        import numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.research_cmp_helper.TPO as oldmod
        from numora_quant._quant_core_calculation._1_data_n_research.features._tpo_compute import resample_dataframe as fake
        if not hasattr(oldmod, 'resample_dataframe') or oldmod.resample_dataframe is None:
            oldmod.resample_dataframe = fake
        OldUltra = oldmod.Ultra_TPO
    except Exception:
        pytest.skip("Old TPO.py tidak bisa di-load di environment ini")
    
    new = NewUltra(sample_df, 'BTCUSDT', '30min', 10, 70)
    old = OldUltra(sample_df, 'BTCUSDT', '30min', 10, 70)
    
    assert new['tpo_poc'] == old['tpo_poc']
    assert new['tpo_vah'] == old['tpo_vah']
    assert new['tpo_val'] == old['tpo_val']
    assert new['tpo_profile'] == old['tpo_profile']


def test_footprint_metrics(sample_df):
    """Footprint metrics harus extract angka valid."""
    _patch_resample()
    from numora_quant._quant_core_calculation._1_data_n_research.features import (
        Ultra_TPO, extract_footprint_metrics, FootprintMetrics
    )
    
    ultra = Ultra_TPO(sample_df, 'BTCUSDT', '30min', 10, 70)
    metrics = extract_footprint_metrics(ultra)
    
    assert isinstance(metrics, FootprintMetrics)
    assert metrics.fp_total_delta != 0  # harus ada delta
    assert metrics.fp_stacked_imbalance_buy >= 0
    assert metrics.fp_stacked_imbalance_sell >= 0


def test_schema_validation():
    """validate_ohlcv harus reject data buruk dan accept data baik."""
    from numora_quant._quant_core_calculation._1_data_n_research.normalize import (
        validate_ohlcv, add_deterministic_features, SCHEMA_VERSION
    )
    
    df = pd.DataFrame({
        'datetime': pd.date_range('2025-01-01', periods=3, freq='min', tz='UTC'),
        'open': [100.0, 101.0, 102.0],
        'high': [102.0, 103.0, 104.0],
        'low':  [99.0, 100.0, 101.0],
        'close': [101.0, 102.0, 103.0],
        'volume': [1000.0, 1500.0, 1200.0],
        'taker_buy_base_asset_volume': [600.0, 800.0, 700.0],
        'symbol': 'BTCUSDT', 'timeframe': '1m',
    })
    df = validate_ohlcv(df)
    df = add_deterministic_features(df)
    
    assert df.attrs['schema_version'] == SCHEMA_VERSION
    assert 'delta' in df.columns
    assert 'cumulative_delta' in df.columns


def test_registry_aggression(sample_df):
    """Feature registry 'aggression' harus tambah kolom z-score."""
    from numora_quant._quant_core_calculation._1_data_n_research.normalize import (
        validate_ohlcv, add_deterministic_features
    )
    from numora_quant._quant_core_calculation._1_data_n_research.features import (
        apply_features, list_features
    )
    
    assert 'aggression' in list_features()
    
    df = validate_ohlcv(sample_df)
    df = add_deterministic_features(df)
    df = apply_features(df, ['aggression'])
    
    assert 'delta_zscore' in df.columns
    assert 'is_buy_spike' in df.columns
    assert 'is_sell_spike' in df.columns


def test_figures_still_work(sample_df):
    """Figure builders Plotly harus tetap menerima output Segmented_TPO."""
    pytest.importorskip('plotly')
    _patch_resample()
    
    from numora_quant._quant_core_calculation._1_data_n_research.features._tpo_compute import Segmented_TPO
    from numora_quant._quant_core_visual._1_data_n_research.figures.tpo_figures import (
        TPO_Figure, VP_Figure, Footprint_Figure
    )
    from plotly.subplots import make_subplots
    
    segments = Segmented_TPO(sample_df, 'BTCUSDT', '30min', 10, 70, hours=4)
    fig = make_subplots(rows=1, cols=2, shared_yaxes=True)
    fig = TPO_Figure(fig, segments, Hours_Segment=4, col_index=1)
    fig = VP_Figure(fig, segments, Hours_Segment=4)
    fig = Footprint_Figure(fig, segments, Hours_Segment=4, col_index=2)
    
    assert len(fig.data) > 0
