"""Pembaca data transaksi (aggTrades): ringkasan per menit dan pembacaan per rentang. Tanpa jaringan."""

from __future__ import annotations

import pandas as pd
import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io import trade_store as ts

MINUTE = ts.MINUTE_MS
DAY = ts.DAY_MS
T0 = 1_704_067_200_000  # 2024-01-01 00:00 UTC = 08.00 WITA, awal sebuah session


@pytest.fixture(autouse=True)
def _fresh():
    ts.clear_cache()
    yield
    ts.clear_cache()


def write(root, day_ms, rows, name=None):
    """`rows` = (milidetik sejak awal hari, harga, jumlah, is_buyer_maker)."""
    path = ts.day_path(root, "BTCUSDT", "futures", day_ms) if name is None else root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame(rows, columns=["transact_time", "price", "quantity", "is_buyer_maker"])
    frame["transact_time"] += day_ms
    frame["agg_trade_id"] = range(len(frame))  # kolom lain di berkas asli tidak dibaca
    frame.to_parquet(path, index=False)
    return path


def test_file_name_is_the_utc_date_of_the_session():
    path = ts.day_path("data", "btcusdt", "FUTURES", T0 + 5 * 3_600_000)
    assert path.as_posix() == "data/BTCUSDT/futures/aggtrades/2024-01-01.parquet"
    assert ts.day_path("data", "BTCUSDT", "futures", T0 + DAY).name == "2024-01-02.parquet"


def test_compact_day_sums_trades_of_the_same_minute_price_and_side(tmp_path):
    path = write(
        tmp_path,
        T0,
        [
            (1_000, 100.0, 1.0, "false"),
            (2_000, 100.0, 2.0, "false"),  # menit, harga, dan sisi sama: dijumlahkan
            (3_000, 100.0, 4.0, "true"),  # sisi lain: baris sendiri
            (59_999, 101.0, 8.0, "false"),  # harga lain
            (60_000, 100.0, 16.0, "false"),  # menit berikutnya
        ],
    )
    out = ts.compact_day(path)
    assert list(out.columns) == ["datetime", "price", "quantity", "is_buyer_maker"]
    assert out["datetime"].is_monotonic_increasing and out["datetime"].dt.tz is None
    rows = list(zip(out["datetime"], out["price"], out["quantity"], out["is_buyer_maker"].astype(str), strict=True))
    start = pd.Timestamp(T0, unit="ms")
    assert rows == [
        (start, 100.0, 3.0, "false"),
        (start, 100.0, 4.0, "true"),
        (start, 101.0, 8.0, "false"),
        (start + pd.Timedelta(minutes=1), 100.0, 16.0, "false"),
    ]
    assert out["quantity"].sum() == pytest.approx(31.0)  # tidak ada jumlah yang hilang
    assert ts.compact_day(path) is out  # berkas yang sama tidak dibaca ulang
    write(tmp_path, T0, [(0, 100.0, 5.0, True), (1, 100.0, 7.0, False)])  # berkas berubah: dibaca ulang
    again = ts.compact_day(path)
    assert again is not out and sorted(zip(again["is_buyer_maker"].astype(str), again["quantity"], strict=True)) == [
        ("false", 7.0),
        ("true", 5.0),
    ]


def test_unusable_files_are_treated_as_missing(tmp_path):
    assert ts.compact_day(tmp_path / "tidak_ada.parquet").empty
    broken = tmp_path / "rusak.parquet"
    broken.write_bytes(b"bukan parquet")
    assert ts.compact_day(broken).empty
    other = tmp_path / "kolom_lain.parquet"
    pd.DataFrame({"price": [1.0]}).to_parquet(other, index=False)
    assert ts.compact_day(other).empty
    empty = write(tmp_path, T0, [])
    assert ts.compact_day(empty).empty
    days = ts.TradeDays(tmp_path, "BTCUSDT", "futures")
    assert days.available(T0, T0 + DAY) and days.frame(T0, T0 + DAY) is None  # berkasnya ada tetapi kosong


def test_trade_days_reads_only_whole_available_windows(tmp_path):
    write(tmp_path, T0, [(0, 100.0, 1.0, "false"), (5 * MINUTE, 101.0, 2.0, "true"), (DAY - 1, 102.0, 4.0, "false")])
    write(tmp_path, T0 + DAY, [(0, 103.0, 8.0, "true")])
    days = ts.TradeDays(tmp_path, "BTCUSDT", "futures")
    assert days.available(T0, T0 + DAY) and days.available(T0 + MINUTE, T0 + 2 * DAY)
    assert not days.available(T0 - MINUTE, T0 + DAY)  # menyentuh hari sebelumnya yang berkasnya tidak ada
    assert not days.available(T0, T0 + 2 * DAY + MINUTE) and not days.available(T0 + DAY, T0 + DAY)
    assert days.frame(T0 - MINUTE, T0 + DAY) is None

    part = days.frame(T0 + MINUTE, T0 + 6 * MINUTE)  # [awal, akhir): hanya transaksi menit ke-5
    assert part is not None and part["quantity"].tolist() == [2.0]
    assert days.frame(T0 + MINUTE, T0 + 5 * MINUTE) is None  # tidak ada transaksi di rentang itu
    both = days.frame(T0 + 5 * MINUTE, T0 + DAY + MINUTE)
    assert both is not None and both["quantity"].tolist() == [2.0, 4.0, 8.0]
    assert both["datetime"].is_monotonic_increasing

    # Batas yang boleh dibaca (dipakai agar tanggal holdout tidak pernah dibaca).
    fenced = ts.TradeDays(tmp_path, "BTCUSDT", "futures", T0, T0 + DAY)
    assert fenced.available(T0, T0 + DAY) and not fenced.available(T0, T0 + DAY + MINUTE)
    assert fenced.frame(T0 + DAY, T0 + 2 * DAY) is None
    assert not ts.TradeDays(tmp_path, "ETHUSDT", "futures").available(T0, T0 + DAY)


def test_summary_is_saved_to_parquet_and_reused_until_the_raw_file_changes(tmp_path, monkeypatch):
    path = write(
        tmp_path, T0, [(1_000, 100.0, 1.0, "false"), (2_000, 100.0, 2.0, "false"), (3_000, 100.0, 4.0, "true")]
    )
    saved = ts.summary_path(path)
    assert saved == tmp_path / "BTCUSDT" / "futures" / "aggtrades_1m" / "2024-01-01.parquet" and not saved.exists()
    first = ts.compact_day(path)
    assert saved.is_file() and list(pd.read_parquet(saved).columns) == list(ts.SUMMARY_COLUMNS)
    assert not list(saved.parent.glob("*.tmp"))  # berkas sementara tidak tertinggal
    assert sorted(p.name for p in path.parent.glob("*.parquet")) == [
        "2024-01-01.parquet"
    ]  # folder mentah tidak disentuh

    # Sesudah ingatan dikosongkan (aplikasi dimulai ulang), berkas mentah TIDAK dibaca lagi: cukup ringkasannya.
    ts.clear_cache()
    monkeypatch.setattr(ts, "_group", lambda file: pytest.fail("berkas mentah dibaca ulang"))
    again = ts.compact_day(path)
    pd.testing.assert_frame_equal(again, first)
    monkeypatch.undo()

    # Berkas mentah diunduh ulang (isi lain): ringkasan lama tidak dipakai dan diganti.
    ts.clear_cache()
    write(tmp_path, T0, [(0, 100.0, 5.0, "true")])
    fresh = ts.compact_day(path)
    assert fresh["quantity"].tolist() == [5.0] and pd.read_parquet(saved)["quantity"].tolist() == [5.0]


def test_broken_or_unwritable_summary_never_stops_the_reading(tmp_path, monkeypatch):
    path = write(tmp_path, T0, [(0, 100.0, 1.0, "false"), (60_000, 101.0, 2.0, "true")])
    saved = ts.summary_path(path)
    saved.parent.mkdir(parents=True)
    saved.write_bytes(b"bukan parquet")  # ringkasan rusak: dibuat ulang dari berkas mentah
    assert ts.compact_day(path)["quantity"].tolist() == [1.0, 2.0]
    assert pd.read_parquet(saved)["quantity"].tolist() == [1.0, 2.0]

    # Ringkasan dari versi lain atau berkolom lain tidak dipakai.
    ts.clear_cache()
    other = pd.DataFrame({"minute": [1], "price": [9.0], "quantity": [9.0], "maker": [False]})
    other.attrs = {"numora_source": "0:1:1"}
    other.to_parquet(saved, index=False)
    assert ts.compact_day(path)["quantity"].tolist() == [1.0, 2.0]

    # Folder ringkasan tidak bisa ditulis: hasil tetap benar, tidak ada berkas sementara yang tertinggal.
    ts.clear_cache()
    saved.unlink()

    def refuse(self, *args, **kwargs):
        raise OSError("hanya-baca")

    monkeypatch.setattr(pd.DataFrame, "to_parquet", refuse)
    assert ts.compact_day(path)["quantity"].tolist() == [1.0, 2.0]
    assert not saved.exists() and not list(saved.parent.glob("*"))


def test_summarize_all_reports_what_it_did(tmp_path, capsys):
    write(tmp_path, T0, [(0, 100.0, 1.0, "false")])
    write(tmp_path, T0 + DAY, [(0, 100.0, 2.0, "true")])
    folder = ts.trade_folder(tmp_path, "BTCUSDT", "futures")
    (folder / "2024-01-03.parquet").write_bytes(b"bukan parquet")
    assert ts.summarize_all(tmp_path, "BTCUSDT", "futures") == {"files": 3, "made": 2, "kept": 0, "failed": 1}
    assert ts.summarize_all(tmp_path, "BTCUSDT", "futures") == {"files": 3, "made": 0, "kept": 2, "failed": 1}
    assert ts.summarize_all(tmp_path, "ETHUSDT", "futures") == {"files": 0, "made": 0, "kept": 0, "failed": 0}
    assert ts.main(["--data-dir", str(tmp_path)]) == 0
    text = capsys.readouterr().out
    assert "3 berkas transaksi, 0 ringkasan baru dibuat, 2 sudah ada, 1 tidak bisa dipakai" in text
    assert "aggtrades_1m" in text
