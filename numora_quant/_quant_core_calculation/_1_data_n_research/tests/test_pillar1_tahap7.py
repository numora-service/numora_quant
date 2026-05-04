"""
Test Tahap 7 — Resampler adapter + Analytics + Labeler plug-and-play.

Konvensi waktu: offset 8h (jam 08:00 WITA = 00:00 UTC).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _build_dummy_1m(days: int = 30, seed: int = 0) -> pd.DataFrame:
    rng = pd.date_range("2026-04-01", periods=days * 24 * 60, freq="1min", tz="UTC")
    np.random.seed(seed)
    close = 100 + np.cumsum(np.random.randn(len(rng)) * 0.01)
    return pd.DataFrame(
        {
            "datetime": rng,
            "open": close + np.random.randn(len(rng)) * 0.005,
            "high": close + np.abs(np.random.randn(len(rng))) * 0.05,
            "low": close - np.abs(np.random.randn(len(rng))) * 0.05,
            "close": close,
            "volume": np.random.randint(1, 100, len(rng)).astype(float),
            "taker_buy_base_asset_volume": np.random.randint(1, 50, len(rng)).astype(float),
            "number_of_trades": np.random.randint(1, 20, len(rng)),
        }
    )


# ---------------------------------------------------------------------------
# 1. Backward-compat: numora_resampler bisa diimport dari lokasi LAMA
# ---------------------------------------------------------------------------


def test_numora_resampler_backward_compat_import():
    from numora_quant._quant_core_calculation._1_data_n_research.resampler import (
        numora_resampler as new_path,
    )
    from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.research_chart_figures import (
        numora_resampler as old_path,
    )
    assert new_path is old_path, "Re-export harus point ke fungsi yang sama"


# ---------------------------------------------------------------------------
# 2. Boundary 08:00 — offset 8h harus menghasilkan first daily candle di 08:00
# ---------------------------------------------------------------------------


def test_numora_resampler_offset_8h_boundary():
    from numora_quant._quant_core_calculation._1_data_n_research.resampler import (
        numora_resampler,
    )

    df = _build_dummy_1m(days=3)
    daily, _ = numora_resampler(df, TF="24h", offset="8h", aggression=True)
    first = pd.to_datetime(daily["datetime"].iloc[0])
    assert first.hour == 8, f"Daily candle pertama harus jam 08:00 UTC, dapat {first}"


# ---------------------------------------------------------------------------
# 3. resample_with_features VWAP recompute correctness
# ---------------------------------------------------------------------------


def test_resample_with_features_vwap_recomputed():
    from numora_quant._quant_core_calculation._1_data_n_research.resampler import (
        resample_with_features,
    )

    df = _build_dummy_1m(days=10)
    daily = resample_with_features(
        df,
        TF="24h",
        features=["vwap", "ema"],
        offset="8h",
        feature_params={"vwap": {"anchor": "day"}},
    )
    assert "vwap" in daily.columns
    assert "ema_9" in daily.columns
    # Anchor=day di TF daily → setiap bar reset → VWAP = typical price (h+l+c)/3
    # yang otomatis berada di antara low dan high.
    valid = daily.dropna(subset=["vwap", "low", "high"])
    assert len(valid) > 0
    assert (valid["vwap"] >= valid["low"]).all()
    assert (valid["vwap"] <= valid["high"]).all()
    # EMA harus finite
    assert daily["ema_9"].notna().sum() > 0


# ---------------------------------------------------------------------------
# 4. Triple Barrier label correctness
# ---------------------------------------------------------------------------


def test_triple_barrier_labels_in_set():
    from numora_quant._quant_core_calculation._1_data_n_research.labelers import (
        apply_labelers,
    )

    df = _build_dummy_1m(days=5)
    # Pakai 1m langsung untuk volume label besar
    labeled = apply_labelers(df, ["triple_barrier"])
    assert "tb_label" in labeled.columns
    assert "tb_horizon_bar" in labeled.columns
    valid = labeled["tb_label"].dropna().unique()
    assert set(int(v) for v in valid).issubset({-1, 0, 1})


# ---------------------------------------------------------------------------
# 5. Event calendar Tier B — merge by date dengan offset 8h
# ---------------------------------------------------------------------------


def test_event_calendar_merge_with_offset(tmp_path):
    from numora_quant._quant_core_calculation._1_data_n_research.labelers import (
        apply_labelers,
    )
    from numora_quant._quant_core_calculation._1_data_n_research.resampler import (
        resample_with_features,
    )

    df = _build_dummy_1m(days=5)
    daily = resample_with_features(df, TF="24h", offset="8h")
    cal = tmp_path / "ev.csv"
    cal.write_text("date,label\n2026-04-02,foo\n2026-04-04,bar\n")

    out = apply_labelers(
        daily,
        ["event_calendar"],
        params_overrides={"event_calendar": {"path": str(cal), "offset_hours": 8}},
    )
    assert "event_label" in out.columns
    labels = out["event_label"].dropna().tolist()
    assert "foo" in labels
    assert "bar" in labels


# ---------------------------------------------------------------------------
# 6. Manual overlay Tier C — precedence over default
# ---------------------------------------------------------------------------


def test_manual_overlay_yaml_loads(tmp_path):
    pytest.importorskip("yaml")
    from numora_quant._quant_core_calculation._1_data_n_research.labelers import (
        apply_labelers,
    )
    from numora_quant._quant_core_calculation._1_data_n_research.resampler import (
        resample_with_features,
    )

    df = _build_dummy_1m(days=5)
    daily = resample_with_features(df, TF="24h", offset="8h")

    yml = tmp_path / "manual.yaml"
    yml.write_text(
        "overlays:\n"
        "  - start: 2026-04-03\n"
        "    end:   2026-04-05\n"
        "    label: news_event\n"
    )
    out = apply_labelers(
        daily,
        ["manual_overlay"],
        params_overrides={"manual_overlay": {"path": str(yml), "offset_hours": 8}},
    )
    n = (out["manual_label"] == "news_event").sum()
    assert n >= 1, f"Manual overlay tidak ter-merge (n={n})"


# ---------------------------------------------------------------------------
# 7. Broadcast daily \u2192 1m dengan offset 8h
# ---------------------------------------------------------------------------


def test_broadcast_label_to_intraday():
    from numora_quant._quant_core_calculation._1_data_n_research.labelers import (
        apply_labelers,
        broadcast_label_to_intraday,
    )
    from numora_quant._quant_core_calculation._1_data_n_research.resampler import (
        resample_with_features,
    )

    df = _build_dummy_1m(days=5)
    daily = resample_with_features(df, TF="24h", offset="8h")
    daily_lbl = apply_labelers(daily, ["forward_return"])
    bcast = broadcast_label_to_intraday(
        daily_lbl, df, ["fr_label"], offset_hours=8, suffix="_d"
    )
    assert "fr_label_d" in bcast.columns
    assert len(bcast) == len(df)
    assert bcast["fr_label_d"].notna().sum() > 0


# ---------------------------------------------------------------------------
# 8. Analytics: correlation matrix + KMeans label assignment
# ---------------------------------------------------------------------------


def test_analytics_correlation_and_kmeans():
    from numora_quant._quant_core_calculation._1_data_n_research.analytics import (
        correlation_matrix,
        kmeans_regime,
    )

    np.random.seed(1)
    df = pd.DataFrame(
        {
            "a": np.random.randn(200),
            "b": np.random.randn(200),
        }
    )
    df["c"] = df["a"] * 0.8 + np.random.randn(200) * 0.1

    corr = correlation_matrix(df)
    assert corr.shape == (3, 3)
    assert abs(corr.loc["a", "c"]) > 0.9

    labels = kmeans_regime(df, ["a", "b", "c"], n_clusters=3)
    assert labels.notna().sum() == len(df)
    assert set(labels.dropna().unique()).issubset({0, 1, 2})
