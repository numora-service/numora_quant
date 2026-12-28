"""Tes pemeriksaan kualitas candle."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io.kline_store import rows_to_frame
from numora_quant._quant_core_calculation._1_data_n_research.normalize.data_quality import check_klines

from ._binance_fakes import MINUTE, T0, klines


def _frame(count=10, drop=()):
    rows = [r for i, r in enumerate(klines(T0, count)) if i not in drop]
    return rows_to_frame(rows)


def test_data_bersih():
    report = check_klines(_frame(10), "1m")
    assert report.ok and not report.is_corrupt
    assert (report.rows, report.expected_rows, report.missing_candles) == (10, 10, 0)
    assert report.first == pd.Timestamp(T0, unit="ms", tz="UTC")
    assert report.problems() == {}
    assert "bersih" in report.summary()


def test_gap_di_tengah_dilaporkan_dengan_rentang_dan_jumlah():
    report = check_klines(_frame(10, drop=(3, 4, 7)), "1m")
    assert not report.ok and not report.is_corrupt
    assert report.missing_candles == 3
    assert [(g.start, g.end, g.missing) for g in report.gaps] == [
        (pd.Timestamp(T0 + 3 * MINUTE, unit="ms", tz="UTC"), pd.Timestamp(T0 + 4 * MINUTE, unit="ms", tz="UTC"), 2),
        (pd.Timestamp(T0 + 7 * MINUTE, unit="ms", tz="UTC"), pd.Timestamp(T0 + 7 * MINUTE, unit="ms", tz="UTC"), 1),
    ]
    assert report.expected_rows == 10


def test_gap_di_awal_dan_akhir_rentang():
    start = pd.Timestamp(T0 - 2 * MINUTE, unit="ms", tz="UTC")
    end = pd.Timestamp(T0 + 12 * MINUTE, unit="ms", tz="UTC")  # eksklusif
    report = check_klines(_frame(10), "1m", start=start, end=end)
    assert report.expected_rows == 14
    assert [g.missing for g in report.gaps] == [2, 2]
    assert report.missing_candles == 4


def test_rentang_tanpa_data_sama_sekali():
    report = check_klines(rows_to_frame([]), "1m", start="2026-12-26 00:00", end="2026-12-26 00:05")
    assert (report.rows, report.expected_rows, report.missing_candles) == (0, 5, 5)
    assert not report.ok


def test_duplikat_dan_urutan_mundur():
    frame = _frame(5)
    frame = pd.concat([frame, frame.iloc[[1]], frame.iloc[[0]]], ignore_index=True)
    report = check_klines(frame, "1m")
    assert report.duplicates == 2
    assert report.out_of_order == 2
    assert not report.ok and not report.is_corrupt
    assert report.missing_candles == 0


def test_waktu_tidak_pas_di_kelipatan_timeframe():
    frame = _frame(3)
    frame["datetime"] = frame["datetime"] + pd.Timedelta(seconds=7)
    report = check_klines(frame, "1m")
    assert report.misaligned == 3 and report.is_corrupt


@pytest.mark.parametrize(
    ("column", "value", "field"),
    [
        ("high", 50.0, "bad_ohlc"),
        ("low", 500.0, "bad_ohlc"),
        ("close", 0.0, "bad_ohlc"),
        ("volume", -1.0, "negative_volume"),
        ("taker_buy_base_asset_volume", 999.0, "taker_gt_volume"),
        ("open", np.nan, "nan_rows"),
    ],
)
def test_isi_candle_rusak_tertangkap(column, value, field):
    frame = _frame(5)
    frame.loc[2, column] = value
    report = check_klines(frame, "1m")
    assert getattr(report, field) == 1
    assert report.is_corrupt and not report.ok


def test_volume_nol_bukan_kerusakan():
    frame = _frame(5)
    frame.loc[1, ["volume", "taker_buy_base_asset_volume"]] = 0.0
    report = check_klines(frame, "1m")
    assert report.zero_volume == 1 and report.ok


def test_zona_waktu_lain_dan_tanpa_zona_dibaca_sebagai_instan_yang_sama():
    frame = _frame(5)
    naive = frame.assign(datetime=frame["datetime"].dt.tz_convert("UTC").dt.tz_localize(None))
    assert check_klines(frame, "1m").first == check_klines(naive, "1m").first
    assert check_klines(naive, "1m").ok


def test_timeframe_lain_dan_tidak_dikenal():
    rows = klines(T0, 4, step=60 * MINUTE)
    assert check_klines(rows_to_frame(rows), "1h").ok
    assert check_klines(rows_to_frame(rows), "1m").missing_candles == 3 * 59
    with pytest.raises(ValueError, match="tidak didukung"):
        check_klines(rows_to_frame(rows), "7m")


def test_to_dict_bisa_disimpan_sebagai_json():
    import json

    data = check_klines(_frame(10, drop=(3,)), "1m").to_dict()
    text = json.dumps(data)
    assert json.loads(text)["gap_count"] == 1
    assert data["ok"] is False and data["gaps"][0]["missing"] == 1
