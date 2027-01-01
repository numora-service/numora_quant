"""Riwayat unduhan: dihitung dari nama berkas di folder sementara. Tanpa jaringan, bukan uji strategi."""

from __future__ import annotations

import pandas as pd
import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io import data_coverage as dc
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.holdout import utc_ms

SYMBOL = "BTCUSDT"
NOW = utc_ms(2024, 3, 11) + 3_600_000  # 11 Mar 2024 01.00 UTC, jadi "kemarin" = 10 Mar 2024


def touch(tmp_path, key, dates, derivative="futures", size=1024):
    folder = dc.dataset_folder(tmp_path, SYMBOL, derivative, key)
    folder.mkdir(parents=True, exist_ok=True)
    for text in dates:
        (folder / f"{text}.parquet").write_bytes(b"x" * size)
    return folder


def span(first, last):
    return [day.strftime("%Y-%m-%d") for day in pd.date_range(first, last, freq="D")]


def test_folders_match_the_stores(tmp_path):
    assert dc.dataset_folder(tmp_path, SYMBOL, "futures", "klines") == tmp_path / SYMBOL / "futures" / "1m"
    assert dc.dataset_folder(tmp_path, SYMBOL, "spot", "aggTrades") == tmp_path / SYMBOL / "spot" / "aggtrades"
    assert dc.dataset_folder(tmp_path, SYMBOL, "spot", "openInterest") == tmp_path / SYMBOL / "futures" / "metrics"
    assert dc.dataset_folder(tmp_path, SYMBOL, "futures", "optionGex") == tmp_path / SYMBOL / "option" / "eoh"
    assert dc.dataset_folder(tmp_path, SYMBOL, "spot", "funding") == tmp_path / SYMBOL / "futures" / "funding"
    with pytest.raises(ValueError, match="Jenis data"):
        dc.dataset_folder(tmp_path, SYMBOL, "futures", "liquidations")


def test_ranges_gaps_and_tail_until_yesterday(tmp_path):
    folder = touch(tmp_path, "klines", [*span("2024-02-27", "2024-03-02"), *span("2024-03-05", "2024-03-06")])
    (folder / "catatan.parquet").write_bytes(b"x")  # nama bukan tanggal: diabaikan
    (folder / "2024-03-08.parquet.tmp").write_bytes(b"x")  # sisa tulis yang terputus: diabaikan
    found = dc.coverage(tmp_path, SYMBOL, "futures", "klines", now_ms=NOW)
    assert (found["first"], found["last"], found["until"]) == ("2024-02-27", "2024-03-06", "2024-03-10")
    assert found["days"] == 7 and found["gaps"] == 6
    assert found["share"] == pytest.approx(100 * 7 / 13, abs=0.05)
    assert found["size_mb"] == pytest.approx(7 * 1024 / 1_048_576, abs=0.05)
    assert found["have"] == [
        {"start": "2024-03-05", "end": "2024-03-06", "days": 2, "locked": False},
        {"start": "2024-02-27", "end": "2024-03-02", "days": 5, "locked": False},
    ]
    assert found["missing"] == [
        {"start": "2024-03-07", "end": "2024-03-10", "days": 4, "locked": False},
        {"start": "2024-03-03", "end": "2024-03-04", "days": 2, "locked": False},
    ]
    assert found["have_total"] == 2 and found["missing_total"] == 2


def test_month_grid_counts_days_per_month(tmp_path):
    touch(tmp_path, "aggTrades", [*span("2024-02-27", "2024-03-02"), "2024-03-05"])
    found = dc.coverage(tmp_path, SYMBOL, "futures", "aggTrades", now_ms=NOW)
    assert [row["year"] for row in found["months"]] == ["2024"]
    cells = found["months"][0]["cells"]
    assert len(cells) == 12
    assert cells[1] == {"label": "Feb 2024", "have": 3, "total": 29, "share": round(3 / 29, 3)}
    assert cells[2] == {"label": "Mar 2024", "have": 3, "total": 10, "share": 0.3}  # bulan berjalan: sampai kemarin
    assert cells[0]["have"] == 0 and cells[0]["total"] == 0  # bulan sebelum berkas pertama
    assert cells[3]["total"] == 0 and cells[3]["share"] == 0.0  # bulan yang belum datang


def test_open_interest_gap_is_split_at_holdout(tmp_path):
    touch(tmp_path, "openInterest", span("2026-04-28", "2026-04-30"))
    found = dc.coverage(tmp_path, SYMBOL, "futures", "openInterest", now_ms=utc_ms(2026, 12, 31))
    assert found["missing"] == [
        {"start": "2026-12-26", "end": "2026-12-30", "days": 5, "locked": False},
        {"start": "2026-05-01", "end": "2026-12-25", "days": 239, "locked": True},
    ]
    touch(tmp_path, "klines", span("2026-04-28", "2026-04-30"))
    candles = dc.coverage(tmp_path, SYMBOL, "futures", "klines", now_ms=utc_ms(2026, 12, 31))
    assert candles["missing"] == [{"start": "2026-05-01", "end": "2026-12-30", "days": 244, "locked": False}]


def test_empty_folder_spot_open_interest_and_all(tmp_path):
    empty = dc.coverage(tmp_path, SYMBOL, "futures", "aggTrades", now_ms=NOW)
    assert empty["available"] and empty["days"] == 0 and empty["until"] == "2024-03-10"
    assert empty["have"] == [] and empty["missing"] == [] and empty["months"] == []
    spot = dc.coverage(tmp_path, SYMBOL, "spot", "openInterest", now_ms=NOW)
    assert not spot["available"] and spot["days"] == 0
    assert [item["key"] for item in dc.coverage_all(tmp_path, SYMBOL, "futures", now_ms=NOW)] == list(dc.DATASETS)
    with pytest.raises(ValueError, match="Jenis data"):
        dc.coverage(tmp_path, SYMBOL, "futures", "liquidations", now_ms=NOW)


def test_file_newer_than_yesterday_does_not_create_negative_gap(tmp_path):
    touch(tmp_path, "klines", span("2024-03-09", "2024-03-11"))  # berkas hari ini ada (ditulis mesin live)
    found = dc.coverage(tmp_path, SYMBOL, "futures", "klines", now_ms=NOW)
    assert found["days"] == 3 and found["gaps"] == 0 and found["share"] == 100.0 and found["missing"] == []


def test_range_lists_are_capped_but_counted(tmp_path):
    dates = [day.strftime("%Y-%m-%d") for day in pd.date_range("2023-01-01", periods=dc.MAX_RANGES + 5, freq="2D")]
    touch(tmp_path, "klines", dates)
    found = dc.coverage(tmp_path, SYMBOL, "futures", "klines", now_ms=NOW)
    assert found["have_total"] == dc.MAX_RANGES + 5 and len(found["have"]) == dc.MAX_RANGES
    assert found["have"][0]["start"] == dates[-1]  # yang terbaru di atas


def test_option_archive_window_ends_with_the_archive_not_yesterday(tmp_path):
    touch(tmp_path, "optionGex", [*span("2023-05-18", "2023-09-07"), *span("2023-09-19", "2023-10-20")])
    touch(tmp_path, "optionGex", ["2026-12-30"])  # potret di luar arsip tidak ikut dihitung
    found = dc.coverage(tmp_path, SYMBOL, "futures", "optionGex", now_ms=utc_ms(2027, 1, 1))
    assert (found["first"], found["last"], found["until"]) == ("2023-05-18", "2023-10-20", "2023-10-23")
    assert found["days"] == 145 and found["gaps"] == 14
    assert found["missing"] == [
        {"start": "2023-10-21", "end": "2023-10-23", "days": 3, "locked": False},
        {"start": "2023-09-08", "end": "2023-09-18", "days": 11, "locked": False},
    ]
    assert not dc.coverage(tmp_path, SYMBOL, "spot", "optionGex", now_ms=NOW)["available"]


def test_funding_days_come_from_the_event_times_and_holdout_file_is_never_opened(tmp_path):
    folder = dc.dataset_folder(tmp_path, SYMBOL, "futures", "funding")
    folder.mkdir(parents=True)
    hours = 3_600_000
    first = utc_ms(2026, 4, 29)
    stamps = [first + i * 8 * hours for i in range(6)]  # 29 dan 30 Apr 2026, tiga kejadian per hari
    pd.DataFrame({"funding_time": stamps, "funding_rate": 0.0001}).to_parquet(folder / "funding.parquet")
    pd.DataFrame({"funding_time": [utc_ms(2026, 12, 27)], "funding_rate": 0.0001}).to_parquet(
        folder / "forward.parquet"
    )
    (folder / "holdout.parquet").write_bytes(b"bukan parquet: berkas ini tidak boleh dibuka")
    found = dc.coverage(tmp_path, SYMBOL, "futures", "funding", now_ms=utc_ms(2026, 12, 29))
    assert (found["first"], found["last"], found["until"], found["days"]) == (
        "2026-04-29",
        "2026-12-27",
        "2026-12-28",
        3,
    )
    assert found["missing"] == [
        {"start": "2026-12-28", "end": "2026-12-28", "days": 1, "locked": False},
        {"start": "2026-12-26", "end": "2026-12-26", "days": 1, "locked": False},
        {"start": "2026-05-01", "end": "2026-12-25", "days": 239, "locked": True},
    ]
    # Berkas rusak dilewati, bukan menjatuhkan kartu riwayat.
    (folder / "forward.parquet").write_bytes(b"rusak")
    assert dc.funding_days(folder)[0] == [first // dc.DAY_MS, first // dc.DAY_MS + 1]
    assert dc.funding_days(tmp_path / "tidak-ada") == ([], 0)
