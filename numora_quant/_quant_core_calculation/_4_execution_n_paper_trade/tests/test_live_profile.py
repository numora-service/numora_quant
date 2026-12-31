"""Tes profil harian chart live: pemotongan per hari, tanda lengkap tidaknya, dan kecocokan dengan rumus Research."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from numora_quant._quant_core_calculation._1_data_n_research.features._tpo_compute import Segmented_TPO
from numora_quant._quant_core_calculation._1_data_n_research.io import trade_store as ts
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import live_profile as lp

from ._helpers import MINUTE, T0

DAY = lp.DAY_MS  # T0 = 2024-01-01 00:00 UTC, tepat di awal hari


@pytest.fixture(autouse=True)
def _fresh_cache():
    lp.clear_cache()
    yield
    lp.clear_cache()


def bar(minute, open_, high, low, close, volume=1.0):
    return {
        "open_time": T0 + minute * MINUTE,
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "volume": volume,
    }


def walk(first_minute, count, *, seed=3, start=48_000.0):
    """Candle 1 menit acak yang bersambung, mulai menit `first_minute` sejak T0."""
    rng = np.random.default_rng(seed)
    close = start + np.cumsum(rng.normal(0, 15, count))
    open_ = np.r_[start, close[:-1]]
    high = np.maximum(open_, close) + rng.uniform(0, 10, count)
    low = np.minimum(open_, close) - rng.uniform(0, 10, count)
    volume = rng.uniform(1, 50, count)
    return [
        bar(first_minute + k, float(open_[k]), float(high[k]), float(low[k]), float(close[k]), float(volume[k]))
        for k in range(count)
    ]


def profiles(rows, **kwargs):
    kwargs.setdefault("symbol", "BTCUSDT")
    kwargs.setdefault("ticks_per_row", 10)
    return lp.day_profiles(rows, **kwargs)


# ---------------------------------------------------------------------- ukuran baris
def test_row_size_follows_the_engine_and_refuses_rows_below_one_price_unit():
    assert lp.row_size("BTCUSDT", 10) == 1 and lp.row_size("BTCUSDT", 1000) == 100
    assert lp.row_size("ETHUSDT", 100) == 1 and lp.row_size("ETHUSDT", 250) == 2
    with pytest.raises(lp.ProfileError, match="isi minimal 10"):
        lp.row_size("BTCUSDT", 9)
    with pytest.raises(lp.ProfileError, match="isi minimal 100"):
        lp.row_size("ETHUSDT", 99)
    for bad in (0, -5, 2.5, "10", True, None):
        with pytest.raises(lp.ProfileError, match="bilangan bulat minimal 1"):
            lp.row_size("BTCUSDT", bad)


# ---------------------------------------------------------------------- pembersihan
def test_clean_base_keeps_the_last_copy_sorts_and_drops_broken_rows():
    rows = [
        bar(2, 10, 12, 9, 11),
        bar(0, 10, 12, 9, 11, volume=1.0),
        bar(1, 10, 12, 9, 11),
        bar(0, 20, 22, 19, 21, volume=7.0),  # candle yang diproses ulang: tulisan terakhir yang dipakai
        {"open_time": T0 + 3 * MINUTE, "open": 1.0},  # kolom kurang
        {**bar(4, 10, 12, 9, 11), "volume": None},
        {**bar(5, 10, 12, 9, 11), "close": float("nan")},
        {**bar(6, 10, 8, 9, 11)},  # high di bawah low
        {**bar(7, 10, 12, 0, 11)},  # harga nol
        {**bar(8, 10, 12, 9, 11), "open_time": "x"},
    ]
    cleaned = lp.clean_base(rows)
    assert [r["open_time"] for r in cleaned] == [T0, T0 + MINUTE, T0 + 2 * MINUTE]
    assert cleaned[0] == {
        "open_time": T0,
        "open": 20.0,
        "high": 22.0,
        "low": 19.0,
        "close": 21.0,
        "volume": 7.0,
        "taker_buy_base": None,
        "equity": None,
    }
    assert lp.clean_base([]) == []
    assert lp.clean_base([{**bar(0, 10, 12, 9, 11), "equity": 10_001.5}])[0]["equity"] == 10_001.5  # diteruskan


def test_clean_base_keeps_taker_volume_and_treats_bad_values_as_unknown():
    # Volume beli agresif dibawa untuk delta di chart timeframe kecil. Angka yang tidak sah = tidak diketahui
    # (None), bukan nol, dan barisnya tetap dipakai.
    takers = [0.25, 0, None, float("nan"), float("inf"), "0.5", True]
    rows = [{**bar(k, 10, 12, 9, 11), "taker_buy_base": taker} for k, taker in enumerate(takers)]
    cleaned = lp.clean_base(rows)
    assert [r["taker_buy_base"] for r in cleaned] == [0.25, 0.0, None, None, None, None, None]
    assert isinstance(cleaned[1]["taker_buy_base"], float)


def test_taker_volume_does_not_change_the_profile():
    rows = walk(0, 300)
    with_taker = [{**row, "taker_buy_base": row["volume"] / 3} for row in rows]
    assert profiles(with_taker) == profiles(rows)
    assert lp.clean_base_cached(rows) is lp.clean_base_cached(rows)  # daftar yang sama tidak dibersihkan ulang


# ---------------------------------------------------------------------- isi profil
def test_hand_checked_profile_rows_are_keyed_by_their_upper_edge():
    # Dua candle 1 menit, keduanya melewati harga 100,5 sampai 103,2 = empat baris setinggi 1: (100,101] .. (103,104].
    rows = [bar(0, 101, 103.2, 100.5, 102, volume=10), bar(1, 102, 103.2, 100.5, 101, volume=6)]
    (day,) = profiles(rows)
    assert day["row_size"] == 1 and day["prices"] == [101.0, 102.0, 103.0, 104.0]
    assert day["tpo"] == [1, 1, 1, 1]  # satu blok 30 menit menyentuh tiap baris
    assert day["vp"] == [4.0, 4.0, 4.0, 4.0]  # 10/4 + 6/4: volume candle dibagi rata ke baris yang dilewati
    assert day["vp_bull"] == [2.5] * 4 and day["vp_bear"] == [1.5] * 4  # candle naik 10, candle turun 6
    assert sum(day["vp"]) == 16.0
    assert (day["high"], day["low"]) == (103.2, 100.5)
    assert day["day_ms"] == T0 and day["end_ms"] == T0 + DAY
    assert (day["first_ms"], day["last_ms"], day["bars"]) == (T0, T0 + MINUTE, 2)
    assert day["developing"] is True and day["partial"] is False


def test_matches_segmented_tpo_called_directly_on_the_same_day():
    rows = walk(0, 1440)
    (day,) = profiles(rows, ticks_per_row=100, va_percent=60)
    frame = pd.DataFrame(rows)
    frame["datetime"] = pd.to_datetime(frame.pop("open_time"), unit="ms")
    (segment,) = Segmented_TPO(frame, "BTCUSDT", "30m", 100, 60, hours=24)
    assert day["prices"] == [float(p) for p in segment["Price_Index"]] and len(day["prices"]) > 20
    assert day["tpo"] == list(segment["TPO_Values"]) and max(day["tpo"]) > 3
    assert day["vp"] == pytest.approx(segment["VP_Values"], abs=1e-6)
    assert day["vp_bull"] == pytest.approx(segment["VP_Values_Bull"], abs=1e-6)
    assert day["vp_bear"] == pytest.approx(segment["VP_Values_Bear"], abs=1e-6)
    for name, key in (("tpo_poc", "TPO_Poc"), ("tpo_vah", "TPO_Vah"), ("tpo_val", "TPO_Val")):
        assert day[name] == segment[key]
    for name, key in (("vp_poc", "VP_Poc"), ("vp_vah", "VP_Vah"), ("vp_val", "VP_Val")):
        assert day[name] == segment[key]
    # Volume tidak hilang dan tidak bertambah; bull + bear = total.
    assert sum(day["vp"]) == pytest.approx(sum(r["volume"] for r in rows), rel=1e-9)
    assert np.allclose(np.add(day["vp_bull"], day["vp_bear"]), day["vp"], atol=1e-5)
    assert day["row_size"] == 10 and day["partial"] is False and day["developing"] is False
    # Value area yang lebih sempit benar-benar diteruskan ke rumus.
    (wide,) = profiles(rows, ticks_per_row=100, va_percent=90)
    assert wide["vp_vah"] - wide["vp_val"] > day["vp_vah"] - day["vp_val"]


def test_duplicates_and_row_order_do_not_change_the_result():
    rows = walk(0, 300)
    (clean,) = profiles(rows)
    lp.clear_cache()
    messy = rows[150:] + rows[:150] + rows[40:60]
    (same,) = profiles(messy)
    assert same == clean


# ---------------------------------------------------------------------- pemotongan per hari
def test_days_are_cut_at_midnight_utc_and_each_day_gets_its_own_profile():
    # Hari pertama hanya 3 menit terakhir (23.57-23.59), hari kedua 5 menit pertama.
    rows = [bar(-3 + k, 100 + k, 100.5 + k, 99.5 + k, 100.2 + k) for k in range(3)]
    rows += [bar(k, 200 + k, 200.5 + k, 199.5 + k, 200.2 + k) for k in range(5)]
    first, second = profiles(rows)
    assert (first["day_ms"], second["day_ms"]) == (T0 - DAY, T0)
    assert first["bars"] == 3 and second["bars"] == 5
    assert max(first["prices"]) < 110 and min(second["prices"]) > 190  # tidak bercampur
    assert first["first_ms"] == T0 - 3 * MINUTE and first["last_ms"] == T0 - MINUTE
    # Hari pertama mulai di tengah hari: sebagian. Hari kedua bersambung dari 00.00 dan masih berjalan.
    assert first["partial"] is True and first["developing"] is False
    assert second["partial"] is False and second["developing"] is True


def test_a_day_with_a_single_base_candle_is_skipped():
    rows = [bar(-2, 100, 101, 99, 100.5), bar(-1, 100, 101, 99, 100.5), bar(0, 100, 101, 99, 100.5)]
    (only,) = profiles(rows)
    assert only["day_ms"] == T0 - DAY
    assert profiles([bar(0, 100, 101, 99, 100.5)]) == [] and profiles([]) == []


@pytest.mark.parametrize(
    ("minutes", "partial", "developing"),
    [
        (range(0, 1440), False, False),  # hari penuh
        (range(0, 600), False, True),  # dari 00.00, belum selesai
        (range(1, 600), True, True),  # menit pertama tidak ada
        ([*range(0, 300), *range(301, 600)], True, True),  # lubang di tengah
        (range(600, 1440), True, False),  # mulai tengah hari sampai tutup
    ],
)
def test_partial_and_developing_flags_of_the_latest_day(minutes, partial, developing):
    rows = [bar(k, 100, 101, 99, 100.5) for k in minutes]
    (day,) = profiles(rows)
    assert (day["partial"], day["developing"]) == (partial, developing)


def test_an_older_day_that_stops_early_is_partial_not_developing():
    rows = [bar(k, 100, 101, 99, 100.5) for k in range(0, 600)]  # hari pertama berhenti di menit 599
    rows += [bar(1440 + k, 100, 101, 99, 100.5) for k in range(0, 10)]
    first, second = profiles(rows)
    assert (first["partial"], first["developing"]) == (True, False)
    assert (second["partial"], second["developing"]) == (False, True)


def test_base_candle_length_decides_when_a_day_is_finished():
    rows = [bar(5 * k, 100, 101, 99, 100.5) for k in range(288)]  # candle dasar 5 menit, sehari penuh
    (day,) = profiles(rows, base_ms=5 * MINUTE)
    assert (day["partial"], day["developing"]) == (False, False)
    lp.clear_cache()
    (as_minutes,) = profiles(rows)  # dibaca sebagai candle 1 menit: empat dari lima menit tidak ada
    assert (as_minutes["partial"], as_minutes["developing"]) == (True, True)


def test_since_and_max_days_limit_which_days_are_returned():
    rows = []
    for day in range(4):
        rows += [bar(day * 1440 + k, 100, 101, 99, 100.5) for k in range(5)]
    starts = [T0 + day * DAY for day in range(4)]
    assert [d["day_ms"] for d in profiles(rows)] == starts
    assert [d["day_ms"] for d in profiles(rows, max_days=2)] == starts[2:]
    # `since_ms` di tengah hari kedua: hari kedua masih ikut (belum berakhir), hari pertama tidak.
    assert [d["day_ms"] for d in profiles(rows, since_ms=starts[1] + 5 * MINUTE)] == starts[1:]
    assert [d["day_ms"] for d in profiles(rows, since_ms=starts[2])] == starts[2:]  # tepat di batas hari
    # Hari terakhir yang dikembalikan tetap dinilai sebagai hari terakhir data.
    assert profiles(rows, max_days=1)[0]["developing"] is True


# ---------------------------------------------------------------------- pengaturan yang ditolak
@pytest.mark.parametrize("bad", [0, 101, -1, 70.0, "70", True, None])
def test_value_area_must_be_a_whole_percent(bad):
    with pytest.raises(lp.ProfileError, match="Value area harus bilangan bulat 1 sampai 100"):
        profiles(walk(0, 10), va_percent=bad)


def test_value_area_bounds_are_accepted():
    rows = walk(0, 60)
    assert profiles(rows, va_percent=1) and profiles(rows, va_percent=100)


def test_bad_ticks_and_limits_are_refused():
    with pytest.raises(lp.ProfileError, match="terlalu kecil untuk BTCUSDT"):
        profiles(walk(0, 10), ticks_per_row=5)
    with pytest.raises(lp.ProfileError, match="minimal 1"):
        profiles(walk(0, 10), base_ms=0)
    with pytest.raises(lp.ProfileError, match="minimal 1"):
        profiles(walk(0, 10), max_days=0)


def test_too_many_price_rows_in_a_day_is_refused_with_advice():
    # Rentang sehari 2.000 dengan baris setinggi 1 = 2.000 baris, di atas batas.
    rows = [bar(0, 40_000, 42_000, 40_000, 41_000), bar(1, 41_000, 41_010, 40_990, 41_000)]
    with pytest.raises(lp.ProfileError, match="lebih dari 800 baris harga. Perbesar angkanya"):
        profiles(rows)
    assert len(profiles(rows, ticks_per_row=100)[0]["prices"]) <= 201  # baris setinggi 10: masih di bawah batas


def test_exactly_at_the_row_limit_is_still_computed():
    rows = [bar(0, 1000.5, 1800.5, 1000.5, 1500), bar(1, 1500, 1501, 1499, 1500)]  # (1800,5 - 1000,5) / 1 = 800
    assert len(profiles(rows)) == 1


# ---------------------------------------------------------------------- cache
def test_finished_days_are_not_recomputed_and_only_the_changed_day_is(monkeypatch):
    calls: list[int] = []
    real = lp.Segmented_TPO

    def counting(frame, *args, **kwargs):
        calls.append(len(frame))
        return real(frame, *args, **kwargs)

    monkeypatch.setattr(lp, "Segmented_TPO", counting)
    rows = walk(-200, 500)  # 200 menit kemarin, 300 menit hari ini
    first = profiles(rows)
    assert calls == [200, 300]
    assert profiles(rows) == first and calls == [200, 300]  # tidak ada yang berubah
    grown = [*rows, bar(300, 48_000, 48_010, 47_990, 48_005, volume=3.0)]
    second = profiles(grown)
    assert calls == [200, 300, 301]  # hanya hari berjalan yang dihitung ulang
    assert second[0] == first[0] and second[1]["bars"] == 301
    # Pengaturan lain = hitungan lain, tidak memakai hasil lama.
    profiles(grown, ticks_per_row=20)
    assert calls[3:] == [200, 301]
    profiles(grown, va_percent=50)
    assert calls[5:] == [200, 301]
    profiles(grown, symbol="ETHUSDT", ticks_per_row=1000)
    assert calls[7:] == [200, 301]


def test_a_rewritten_candle_with_the_same_time_is_recomputed(monkeypatch):
    calls: list[int] = []
    real = lp.Segmented_TPO
    monkeypatch.setattr(lp, "Segmented_TPO", lambda f, *a, **k: calls.append(len(f)) or real(f, *a, **k))
    rows = walk(0, 50)
    profiles(rows)
    changed = [*rows[:-1], {**rows[-1], "volume": rows[-1]["volume"] + 1.0}]
    profiles(changed)
    moved = [*rows[:-1], {**rows[-1], "close": rows[-1]["close"] + 0.5, "high": rows[-1]["high"] + 1.0}]
    profiles(moved)
    assert calls == [50, 50, 50]


def test_a_filled_hole_without_volume_is_recomputed():
    rows = walk(0, 120)
    hole = rows.pop(60)
    before = profiles(rows)[0]
    # Candle yang tadinya hilang datang tanpa volume: jumlah volume, candle pertama, dan candle terakhir tidak
    # berubah, tetapi harga yang disentuhnya ikut dihitung TPO.
    top = before["high"] + 500.0
    filled = sorted([*rows, {**hole, "high": top, "volume": 0.0}], key=lambda row: row["open_time"])
    after = profiles(filled)[0]
    assert after["bars"] == before["bars"] + 1 and after["partial"] is False and before["partial"] is True
    assert after["high"] == top and len(after["prices"]) > len(before["prices"])
    assert sum(after["vp"]) == pytest.approx(sum(before["vp"]), rel=1e-6)


def test_cache_is_bounded():
    rows = []
    for day in range(lp._CACHE_MAX + 5):
        rows += [bar(day * 1440 + k, 100, 101, 99, 100.5) for k in range(2)]
    assert len(profiles(rows, max_days=lp._CACHE_MAX + 5)) == lp._CACHE_MAX + 5
    assert len(lp._DAY_CACHE) == lp._CACHE_MAX


def test_the_same_list_object_is_cleaned_once_until_it_grows(monkeypatch):
    calls: list[int] = []
    real = lp.clean_base
    monkeypatch.setattr(lp, "clean_base", lambda rows: calls.append(1) or real(rows))
    rows = walk(0, 30)
    profiles(rows)
    profiles(rows)
    assert len(calls) == 1
    rows.append(bar(30, 48_000, 48_010, 47_990, 48_005))  # daftar yang sama bertambah isi
    assert profiles(rows)[0]["bars"] == 31 and len(calls) == 2
    profiles(list(rows))  # daftar lain dengan isi sama: dibersihkan lagi
    assert len(calls) == 3
    profiles(iter(rows))  # bukan daftar: selalu dibersihkan
    assert len(calls) == 4


# ---------------------------------------------------------------------- profil rentang bebas
def ranged(rows, start_minute, end_minute, **kwargs):
    kwargs.setdefault("symbol", "BTCUSDT")
    kwargs.setdefault("ticks_per_row", 10)
    return lp.range_profile(rows, start_ms=T0 + start_minute * MINUTE, end_ms=T0 + end_minute * MINUTE, **kwargs)


def test_a_range_covering_one_whole_day_equals_that_days_profile():
    rows = walk(0, 2 * 1440)
    (first, _second) = profiles(rows, ticks_per_row=100)
    whole = ranged(rows, 0, 1440, ticks_per_row=100)
    for key in ("prices", "tpo", "vp", "vp_bull", "vp_bear", "tpo_poc", "tpo_vah", "tpo_val", "vp_poc", "vp_vah"):
        assert whole[key] == first[key], key
    assert whole["parts"] == 1 and whole["bars"] == 1440 and not whole["partial"] and not whole["developing"]
    assert whole["first_ms"] == T0 and whole["last_ms"] == T0 + 1439 * MINUTE and whole["row_size"] == 10


def test_a_range_only_counts_candles_inside_it():
    rows = walk(0, 600)
    inside = ranged(rows, 120, 300)
    alone = ranged(rows[120:300], 0, 600)
    assert inside["prices"] == alone["prices"] and inside["vp"] == alone["vp"] and inside["tpo"] == alone["tpo"]
    assert inside["bars"] == 180 and inside["first_ms"] == T0 + 120 * MINUTE
    assert sum(inside["vp"]) == pytest.approx(sum(row["volume"] for row in rows[120:300]), rel=1e-6)
    assert inside["high"] == max(row["high"] for row in rows[120:300])
    assert inside["low"] == min(row["low"] for row in rows[120:300])


def test_a_range_longer_than_a_day_adds_up_its_24_hour_parts():
    rows = walk(0, 3 * 1440)
    start, end = 600, 600 + 2 * 1440 + 300  # tiga potong: 24 jam, 24 jam, 5 jam
    merged = ranged(rows, start, end, ticks_per_row=100)
    parts = [ranged(rows, start + k * 1440, min(start + (k + 1) * 1440, end), ticks_per_row=100) for k in range(3)]
    assert merged["parts"] == 3 and merged["bars"] == end - start
    volume = {}
    letters = {}
    for part in parts:
        for price, vol, tpo in zip(part["prices"], part["vp"], part["tpo"], strict=True):
            volume[price] = volume.get(price, 0.0) + vol
            letters[price] = letters.get(price, 0) + tpo
    assert merged["prices"] == sorted(volume)
    assert merged["vp"] == pytest.approx([volume[price] for price in merged["prices"]], abs=1e-5)
    assert merged["tpo"] == [letters[price] for price in merged["prices"]]
    assert merged["high"] == max(part["high"] for part in parts)
    assert merged["low"] == min(part["low"] for part in parts)
    top = max(merged["vp"])
    assert merged["vp"][merged["prices"].index(merged["vp_poc"])] == top
    assert merged["vp_val"] <= merged["vp_poc"] <= merged["vp_vah"]
    assert merged["tpo_val"] <= merged["tpo_poc"] <= merged["tpo_vah"]
    inside = sum(
        vol
        for price, vol in zip(merged["prices"], merged["vp"], strict=True)
        if merged["vp_val"] <= price <= merged["vp_vah"]
    )
    assert inside >= 0.70 * sum(merged["vp"]) - 1e-6  # value area memuat paling sedikit 70% volume


def test_range_flags_holes_and_refuses_bad_input():
    rows = walk(0, 300)
    holed = rows[:100] + rows[140:]
    assert ranged(holed, 0, 300)["partial"] and not ranged(rows, 0, 300)["partial"]
    assert ranged(rows, 500, 900) is None and ranged(rows, 299, 400) is None  # kurang dari 2 candle dasar
    with pytest.raises(lp.ProfileError, match="sesudah awalnya"):
        ranged(rows, 100, 100)
    with pytest.raises(lp.ProfileError, match="paling panjang"):
        ranged(rows, 0, (lp.MAX_RANGE_DAYS + 1) * 1440)
    for bad in (0, 101, 70.0, True, "70"):
        with pytest.raises(lp.ProfileError, match="Value area"):
            ranged(rows, 0, 300, va_percent=bad)
    with pytest.raises(lp.ProfileError, match="isi minimal 10"):
        ranged(rows, 0, 300, ticks_per_row=5)
    wide = [bar(0, 48_000, 48_010, 47_990, 48_000), bar(1, 48_000, 48_000 + lp.MAX_ROWS_PER_DAY + 50, 47_990, 48_000)]
    with pytest.raises(lp.ProfileError, match="Perbesar angkanya"):
        ranged(wide, 0, 10)


def test_fit_ticks_picks_the_smallest_multiple_that_fits():
    assert lp.fit_ticks("BTCUSDT", 200, 50_000, 49_000) == 200  # 50 baris: sudah muat
    assert lp.fit_ticks("BTCUSDT", 200, 62_000, 43_000) == 400  # 950 baris -> 475 baris
    assert lp.fit_ticks("BTCUSDT", 200, 62_000, 43_000, max_rows=100) == 2000
    assert lp.fit_ticks("BTCUSDT", 10, 48_000, 48_000) == 10
    with pytest.raises(lp.ProfileError, match="isi minimal 10"):
        lp.fit_ticks("BTCUSDT", 5, 50_000, 49_000)


def test_a_range_with_too_many_rows_is_refused_or_fitted():
    wide = [bar(0, 48_000, 48_010, 47_990, 48_000), bar(1, 48_000, 48_000 + lp.MAX_ROWS_PER_DAY + 50, 47_990, 48_000)]
    with pytest.raises(lp.ProfileError, match="Perbesar angkanya"):
        ranged(wide, 0, 10)
    fitted = ranged(wide, 0, 10, fit_rows=True)
    assert fitted["ticks_asked"] == 10 and fitted["ticks_per_row"] == 20 and fitted["row_size"] == 2
    assert len(fitted["prices"]) <= lp.MAX_ROWS_PER_DAY and sum(fitted["vp"]) == pytest.approx(2.0, abs=1e-3)
    rows = walk(0, 300)
    plain = ranged(rows, 0, 300, fit_rows=True)
    assert plain["ticks_per_row"] == plain["ticks_asked"] == 10 and plain["vp"] == ranged(rows, 0, 300)["vp"]


def test_range_chunks_are_cached_until_the_range_or_settings_change(monkeypatch):
    rows = walk(0, 3 * 1440)
    calls = []
    real = lp._compute_day
    monkeypatch.setattr(lp, "_compute_day", lambda *args, **kwargs: calls.append(1) or real(*args, **kwargs))
    first = ranged(rows, 0, 3 * 1440, ticks_per_row=100)
    assert len(calls) == 3
    assert ranged(rows, 0, 3 * 1440, ticks_per_row=100) == first and len(calls) == 3
    ranged(rows, 60, 3 * 1440, ticks_per_row=100)  # rentang digeser: potongannya berbeda
    assert len(calls) == 6
    ranged(rows, 0, 3 * 1440, ticks_per_row=200)
    assert len(calls) == 9


def test_footprint_rows_mark_diagonal_imbalance_and_poc():
    body = lp.footprint_rows([100.0, 110.0, 120.0], [1.0, 9.0, 2.0], [3.0, 1.0, 4.0], 10, 3.0)
    assert body["buy"] == [1.0, 9.0, 2.0] and body["sell"] == [3.0, 1.0, 4.0] and body["row_size"] == 10
    assert body["buy_marks"] == [1]  # Bull 9 di baris 110 >= 3 x Bear 3 di baris bawahnya
    assert body["sell_marks"] == []  # Bear 3 di baris 100 < 3 x Bull 9 di baris atasnya
    assert body["poc"] == 110.0 and body["delta"] == pytest.approx(4.0)
    assert lp.footprint_rows([100.0, 110.0], [1.0, 1.0], [3.0, 1.0], 10, 3.0)["sell_marks"] == [0]


def test_range_footprints_match_segmented_tpo_per_chart_candle():
    rows = walk(0, 600)
    times = [T0 + minute * MINUTE for minute in range(120, 360, 60)]
    prints, skipped = lp.range_footprints(
        rows, symbol="BTCUSDT", times_ms=times, chart_ms=60 * MINUTE, ticks_per_row=100
    )
    assert skipped == 0 and [row["time_ms"] for row in prints] == times
    for row in prints:
        start = (row["time_ms"] - T0) // MINUTE
        members = rows[start : start + 60]
        frame = pd.DataFrame(members)
        frame["datetime"] = pd.to_datetime(frame.pop("open_time"), unit="ms")
        (segment,) = Segmented_TPO(frame, "BTCUSDT", lp.BLOCK_SIZE, 100, 70, minutes=60)
        assert row["prices"] == [float(price) for price in segment["Price_Index"]]
        assert row["buy"] == pytest.approx(segment["VP_Values_Bull"], abs=1e-5)
        assert row["sell"] == pytest.approx(segment["VP_Values_Bear"], abs=1e-5)
        assert sum(row["buy"]) + sum(row["sell"]) == pytest.approx(sum(m["volume"] for m in members), rel=1e-6)
    # Menit pertama candle pertama tidak ada: candle itu dilewati, candle berikutnya tetap pas di waktunya.
    holed, _ = lp.range_footprints(
        rows[:120] + rows[125:], symbol="BTCUSDT", times_ms=times, chart_ms=60 * MINUTE, ticks_per_row=100
    )
    assert [row["time_ms"] for row in holed] == times[1:]
    assert holed[0]["buy"] == prints[1]["buy"]


def test_range_footprints_refuse_bad_input_and_skip_tall_candles(monkeypatch):
    rows = walk(0, 300)
    times = [T0 + minute * MINUTE for minute in range(0, 300, 60)]
    kwargs = {"symbol": "BTCUSDT", "chart_ms": 60 * MINUTE, "ticks_per_row": 100}
    assert lp.range_footprints(rows, times_ms=[], **kwargs) == ([], 0)
    assert lp.range_footprints([], times_ms=times, **kwargs) == ([], 0)
    for bad in (0.5, True, float("nan"), "3"):
        with pytest.raises(lp.ProfileError, match="imbalance"):
            lp.range_footprints(rows, times_ms=times, ratio=bad, **kwargs)
    with pytest.raises(lp.ProfileError, match="satu menit"):
        lp.range_footprints(rows, times_ms=times, symbol="BTCUSDT", chart_ms=1000)
    monkeypatch.setattr(lp, "MAX_FOOTPRINT_CANDLES", 3)
    with pytest.raises(lp.ProfileError, match="sampai 3 candle"):
        lp.range_footprints(rows, times_ms=times, **kwargs)
    monkeypatch.setattr(lp, "MAX_FOOTPRINT_CANDLES", 300)
    monkeypatch.setattr(lp, "MAX_FOOTPRINT_ROWS", 1)
    prints, skipped = lp.range_footprints(rows, times_ms=times, **kwargs)
    assert skipped + len(prints) == len(times) and skipped >= 1


# ---------------------------------------------------------------------- data transaksi (aggTrades)
BUY_SHARE = 0.75  # bagian volume tiap menit yang dibuat sebagai pembeli agresif di data transaksi buatan


def write_trades(root, rows, *, scale=1.0, days=None):
    """Berkas aggTrades buatan untuk `rows`: tiap menit satu beli agresif di high dan satu jual agresif di low."""
    frame = pd.DataFrame(
        {
            "transact_time": [row["open_time"] + offset for row in rows for offset in (1_000, 2_000)],
            "price": [row[name] for row in rows for name in ("high", "low")],
            "quantity": [row["volume"] * share * scale for row in rows for share in (BUY_SHARE, 1 - BUY_SHARE)],
            "is_buyer_maker": ["false", "true"] * len(rows),
        }
    )
    folder = ts.trade_folder(root, "BTCUSDT", "futures")
    folder.mkdir(parents=True, exist_ok=True)
    for day, part in frame.groupby(frame["transact_time"] // DAY * DAY):
        if days is None or (int(day) - T0) // DAY in days:
            part.to_parquet(ts.day_path(root, "BTCUSDT", "futures", int(day)), index=False)
    return ts.TradeDays(root, "BTCUSDT", "futures")


def test_trades_replace_candle_direction_when_the_day_file_matches_the_candles(tmp_path):
    rows = walk(0, 2 * 1440)
    trades = write_trades(tmp_path, rows, days={0})  # hanya hari pertama yang punya berkas
    volume = sum(row["volume"] for row in rows[:1440])
    candle = ranged(rows, 0, 1440, ticks_per_row=100)
    traded = ranged(rows, 0, 1440, ticks_per_row=100, trades=trades)
    assert candle["source"] == lp.SOURCE_CANDLE and traded["source"] == lp.SOURCE_TRADES
    assert traded["prices"] == candle["prices"] and traded["tpo"] == candle["tpo"]  # TPO tidak memakai volume
    assert sum(traded["vp"]) == pytest.approx(volume) and sum(candle["vp"]) == pytest.approx(volume)
    assert sum(traded["vp_bull"]) == pytest.approx(BUY_SHARE * volume)  # sisi agresor, bukan arah candle
    assert sum(traded["vp_bear"]) == pytest.approx((1 - BUY_SHARE) * volume)
    assert sum(candle["vp_bull"]) != pytest.approx(BUY_SHARE * volume)
    # Hasil dari candle tidak dipakai lagi sesudah berkasnya ada (kunci cache memuat ada tidaknya berkas).
    assert ranged(rows, 0, 1440, ticks_per_row=100)["source"] == lp.SOURCE_CANDLE

    # Hari tanpa berkas tetap dari candle; gabungan dua hari ditandai campuran dan tanpa garis developing.
    assert ranged(rows, 1440, 2880, ticks_per_row=100, trades=trades)["source"] == lp.SOURCE_CANDLE
    both = ranged(rows, 0, 2880, ticks_per_row=100, trades=trades)
    assert both["source"] == lp.SOURCE_MIXED and both["parts"] == 2 and both["dev"] is None and both["flow"] is None
    assert lp.range_zones(both, 3.0, T0 + 2 * DAY) == []

    # Rentang di dalam hari yang berkasnya ada juga memakai transaksi, hanya untuk menit di dalam rentang.
    part = ranged(rows, 60, 420, ticks_per_row=100, trades=trades)
    assert part["source"] == lp.SOURCE_TRADES
    assert sum(part["vp"]) == pytest.approx(sum(row["volume"] for row in rows[60:420]))


def test_a_trade_file_that_disagrees_with_the_candles_is_not_used(tmp_path):
    rows = walk(0, 1440)
    half = write_trades(tmp_path / "half", rows, scale=0.5)  # mis. berkas baru terunduh sebagian
    assert half.available(T0, T0 + DAY) and lp.window_trades(half, rows) is None
    body = ranged(rows, 0, 1440, ticks_per_row=100, trades=half)
    assert body["source"] == lp.SOURCE_CANDLE and body == {**ranged(rows, 0, 1440, ticks_per_row=100), **body}
    near = write_trades(tmp_path / "near", rows, scale=1 + lp.TRADE_TOLERANCE / 2)
    assert lp.window_trades(near, rows) is not None
    assert lp.window_trades(None, rows) is None and lp.window_trades(near, []) is None


def test_live_day_profiles_never_carry_trade_details():
    (day,) = profiles(walk(0, 1440), ticks_per_row=100)
    assert not {"source", "dev", "flow"} & set(day)  # chart live: isinya tidak berubah


def test_developing_lines_end_at_the_final_levels_and_use_only_past_minutes():
    rows = walk(0, 1440)
    whole = ranged(rows, 0, 1440, ticks_per_row=100)
    dev = whole["dev"]
    assert list(dev) == ["time_ms", *lp._DEV_FIELDS] and len(dev["time_ms"]) == 1440
    assert dev["time_ms"][0] == T0 and dev["time_ms"][-1] == T0 + 1439 * MINUTE
    for name in ("tpo_poc", "tpo_vah", "tpo_val", "vp_poc", "vp_vah", "vp_val"):
        assert dev[name][-1] == pytest.approx(whole[name]), name
    highs = np.maximum.accumulate([row["high"] for row in rows])
    lows = np.minimum.accumulate([row["low"] for row in rows])
    assert dev["tpo_median"] == pytest.approx((highs - lows) / 2 + lows)  # (High - Low) / 2 + Low yang berjalan
    # Tanpa look-ahead: garis sampai menit ke-600 sama dengan garis profil yang hanya melihat 600 menit pertama.
    early = ranged(rows, 0, 600, ticks_per_row=100)["dev"]
    for name in lp._DEV_FIELDS:
        assert dev[name][:600] == pytest.approx(early[name]), name


def test_range_zones_follow_the_research_rule_and_refuse_a_bad_threshold():
    flow = {
        "row": np.array([0, 1, 0, 1, 0, 1], dtype="int32"),
        "time_ms": np.array([0, 0, 30, 30, 60, 60], dtype="int64") * MINUTE + T0,
        "bear": np.array([1.0, 1.0, 0.0, 0.0, 0.0, 9.0]),
        "bull": np.array([1.0, 9.0, 0.0, 0.0, 9.0, 0.0]),
    }
    body = {"prices": [100.0, 110.0], "flow": flow}
    zones = lp.range_zones(body, 3.0, T0 + 120 * MINUTE)
    # Blok 1: Bull 9 di baris 110 >= 3 x Bear 1 di baris 100 -> zona Bull terbuka. Blok 3: Bear baris 110 menjadi
    # 10 dan Bull baris 100 menjadi 10, jadi zona Bull tetap (10 >= 3 x 1) sampai akhir rentang.
    assert zones == [{"side": "bull", "price": 110.0, "from_ms": T0, "to_ms": T0 + 120 * MINUTE}]
    flow["bear"][4] = 9.0  # Bear baris 100 naik menjadi 10 di blok 3: Bull 9 < 3 x 10, zonanya tutup di blok itu
    assert lp.range_zones(body, 3.0, T0 + 120 * MINUTE) == [
        {"side": "bull", "price": 110.0, "from_ms": T0, "to_ms": T0 + 60 * MINUTE}
    ]
    assert lp.range_zones({"prices": [100.0], "flow": None}, 3.0, T0) == []
    with pytest.raises(lp.ProfileError, match="minimal 100 persen"):
        lp.range_zones(body, 0.5, T0)

    real = ranged(walk(0, 1440), 0, 1440, ticks_per_row=100)
    found = lp.range_zones(real, 3.0, T0 + DAY)
    assert found and all(T0 <= zone["from_ms"] < zone["to_ms"] <= T0 + DAY for zone in found)
    assert all(zone["price"] in real["prices"] and zone["from_ms"] % (30 * MINUTE) == 0 for zone in found)
    assert found == sorted(found, key=lambda zone: (zone["from_ms"], zone["price"], zone["side"]))


def test_segment_footprints_use_trades_only_when_the_whole_window_has_them(tmp_path):
    rows = walk(0, 2 * 1440)
    trades = write_trades(tmp_path, rows, days={0})
    times = [T0 + minute * MINUTE for minute in range(0, 240, 60)]
    kwargs = {"symbol": "BTCUSDT", "times_ms": times, "chart_ms": 60 * MINUTE, "ticks_per_row": 1000}
    plain, _ = lp.range_footprints(rows, **kwargs)
    traded, skipped = lp.range_footprints(rows, trades=trades, **kwargs)
    assert skipped == 0 and [row["time_ms"] for row in traded] == times
    assert {row["source"] for row in plain} == {lp.SOURCE_CANDLE}
    assert {row["source"] for row in traded} == {lp.SOURCE_TRADES}
    for index, row in enumerate(traded):
        volume = sum(item["volume"] for item in rows[index * 60 : index * 60 + 60])
        assert sum(row["buy"]) == pytest.approx(BUY_SHARE * volume)
        assert sum(row["sell"]) == pytest.approx((1 - BUY_SHARE) * volume)
        assert row["delta"] == pytest.approx((2 * BUY_SHARE - 1) * volume)
    late = [T0 + DAY + minute * MINUTE for minute in range(0, 120, 60)]  # hari kedua: berkasnya tidak ada
    other, _ = lp.range_footprints(rows, trades=trades, **{**kwargs, "times_ms": late})
    assert {row["source"] for row in other} == {lp.SOURCE_CANDLE}
