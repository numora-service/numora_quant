"""Candle CVD (`ci.cvd_candles`): sama dengan jalur kumulatif delta 1 menit, tanpa menit tidak mengarang sumbu."""

import numpy as np
import pandas as pd

from numora_quant._quant_core_calculation._2_strategy import chart_indicators as ci

DAY = 86_400_000
MINUTE = 60_000
T0 = 1_700_000_000_000 // DAY * DAY
TF = 15


def _minutes(days: int = 3) -> pd.DataFrame:
    rng = np.random.default_rng(1)
    n = days * 1440
    frame = pd.DataFrame({"open_time": T0 + np.arange(n) * MINUTE, "volume": rng.uniform(1, 5, n)})
    frame["taker_buy_base"] = frame["volume"] * rng.uniform(0, 1, n)
    frame["open"] = 100 + np.arange(n) * 0.01
    return frame


def _bars(minutes: pd.DataFrame) -> pd.DataFrame:
    groups = minutes.groupby(minutes["open_time"] // (TF * MINUTE))
    return pd.DataFrame(
        {
            "open_time": groups["open_time"].first(),
            "open": groups["open"].first(),
            "volume": groups["volume"].sum(),
            "taker_buy_base": groups["taker_buy_base"].sum(),
        }
    ).reset_index(drop=True)


def test_cvd_candles_equal_the_one_minute_cumulative_path():
    minutes = _minutes()
    bars = _bars(minutes)
    delta = 2 * minutes["taker_buy_base"] - minutes["volume"]
    bucket = minutes["open_time"] // (TF * MINUTE)
    for reset in (True, False):
        out = ci.cvd_candles(bars, {"reset": reset}, minutes.to_dict("records"), TF * MINUTE)
        path = delta.groupby(minutes["open_time"] // DAY).cumsum() if reset else delta.cumsum()
        start = path - delta  # CVD sebelum tiap menit
        first, last = start.groupby(bucket).first().to_numpy(), path.groupby(bucket).last().to_numpy()
        np.testing.assert_allclose(out["open"], first, atol=1e-9)
        np.testing.assert_allclose(out["close"], last, atol=1e-9)
        np.testing.assert_allclose(out["high"], np.maximum(path.groupby(bucket).max().to_numpy(), first), atol=1e-9)
        np.testing.assert_allclose(out["low"], np.minimum(path.groupby(bucket).min().to_numpy(), first), atol=1e-9)
        # Tutup candle CVD = garis CVD yang lama, jadi angka di legenda tidak berubah.
        np.testing.assert_allclose(out["close"], ci.compute("cvd", bars, {"reset": reset})["CVD"], atol=1e-9)


def test_cvd_candles_without_minutes_have_no_wicks_and_partial_minutes_are_ignored():
    minutes = _minutes(1)
    bars = _bars(minutes)
    plain = ci.cvd_candles(bars, {"reset": True})
    assert (plain["high"] == plain[["open", "close"]].max(axis=1)).all()
    assert (plain["low"] == plain[["open", "close"]].min(axis=1)).all()
    # Candle yang menit pertamanya tidak ada: sumbunya tidak dikarang dari sebagian menit.
    cut = minutes.iloc[5:].to_dict("records")
    mixed = ci.cvd_candles(bars, {"reset": True}, cut, TF * MINUTE)
    assert mixed.loc[0, "high"] == max(mixed.loc[0, "open"], mixed.loc[0, "close"])
    full = ci.cvd_candles(bars, {"reset": True}, minutes.to_dict("records"), TF * MINUTE)
    pd.testing.assert_frame_equal(mixed.iloc[1:], full.iloc[1:])
