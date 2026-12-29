"""Footprint dari aliran transaksi: penumpuk per menit, penggabung per candle chart, dan cache candle tutup."""

from __future__ import annotations

import math

import numpy as np
import pytest

from numora_quant._quant_core_calculation._1_data_n_research.features.footprint import diagonal_imbalance
from numora_quant._quant_core_calculation._1_data_n_research.io.binance_ws import AggTradeEvent
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import trade_flow
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.trade_flow import (
    COVERAGE_FORMING,
    COVERAGE_OK,
    MAX_ROWS_PER_CANDLE,
    STORE_STEP,
    FlowBuilder,
    FlowError,
    candle_footprint,
    check_settings,
    clean_minute,
    clean_minutes,
    footprints,
    store_key,
)

from ._helpers import MINUTE, T0


@pytest.fixture(autouse=True)
def _fresh_cache():
    trade_flow.clear_cache()
    yield
    trade_flow.clear_cache()


def ev(k, time, price=100.0, quantity=1.0, maker=False):
    """aggTrade buatan: id `k`, waktu `time` (ms), `maker` True = penjual agresif."""
    return AggTradeEvent("BTCUSDT", time + 1, k, price, quantity, k, k, time, maker)


def minute(open_time, prices, buy, sell, partial=False, last_id=1):
    return {
        "open_time": open_time,
        "prices": list(prices),
        "buy": [float(v) for v in buy],
        "sell": [float(v) for v in sell],
        "partial": partial,
        "last_id": last_id,
    }


# ---------------------------------------------------------------------- store_key
@pytest.mark.parametrize(
    ("price", "key"),
    [(100.0, 100), (100.01, 101), (99.999, 100), (0.2, 1), (42_000.1, 42_001), (42_000.0, 42_000)],
)
def test_store_key_is_the_upper_edge_of_a_one_unit_row(price, key):
    assert STORE_STEP == 1
    assert store_key(price) == key and isinstance(store_key(price), int)


# ---------------------------------------------------------------------- FlowBuilder
def test_builder_sums_per_price_and_side_and_closes_a_minute_on_the_next_minutes_trade():
    b = FlowBuilder(MINUTE, first_partial=False)
    assert b.forming() is None
    assert b.add(ev(1, T0 + 1, 100.4, 0.5)) == []
    assert b.add(ev(2, T0 + 2, 100.9, 0.25)) == []  # baris yang sama: (99, 100] dibulatkan ke atas jadi 101
    assert b.add(ev(3, T0 + 3, 99.5, 2.0, maker=True)) == []  # pembeli maker = penjual agresif
    assert b.add(ev(4, T0 + 4, 100.0, 1.0, maker=True)) == []
    forming = b.forming()
    assert forming == {
        "open_time": T0,
        "step": 1,
        "prices": [100, 101],
        "buy": [0.0, 0.75],
        "sell": [3.0, 0.0],
        "trades": 4,
        "first_id": 1,
        "last_id": 4,
        "partial": False,
    }
    (done,) = b.add(ev(5, T0 + MINUTE + 10, 105.0))
    assert done == forming
    assert b.closed == 1 and b.late == 0
    assert b.last_trade_id == 5 and b.last_trade_time == T0 + MINUTE + 10
    assert b.forming()["open_time"] == T0 + MINUTE and b.forming()["first_id"] == 5


def test_buyer_is_maker_goes_to_the_sell_column_only():
    b = FlowBuilder(first_partial=False)
    b.add(ev(1, T0, 200.0, 3.0, maker=True))
    row = b.forming()
    assert row["sell"] == [3.0] and row["buy"] == [0.0]
    b.add(ev(2, T0, 200.0, 1.0, maker=False))
    assert b.forming()["buy"] == [1.0] and b.forming()["sell"] == [3.0]


def test_volumes_are_rounded_to_six_decimals_in_the_row():
    b = FlowBuilder(first_partial=False)
    for k in range(3):
        b.add(ev(k + 1, T0 + k, 50.0, 0.1))
    assert b.forming()["buy"] == [0.3]  # 0.1 + 0.1 + 0.1 = 0.30000000000000004 sebelum dibulatkan


@pytest.mark.parametrize(
    ("price", "quantity"),
    [(0.0, 1.0), (-5.0, 1.0), (100.0, 0.0), (100.0, -1.0), (math.nan, 1.0), (100.0, math.inf), (math.inf, 1.0)],
)
def test_invalid_trades_are_ignored_without_counting(price, quantity):
    b = FlowBuilder(first_partial=False)
    assert b.add(ev(1, T0, price, quantity)) == []
    assert b.forming() is None and b.late == 0 and b.last_trade_id is None


def test_first_partial_marks_only_the_first_minute():
    b = FlowBuilder()
    b.add(ev(1, T0 + 30_000))
    (first,) = b.add(ev(2, T0 + MINUTE))
    (second,) = b.add(ev(3, T0 + 2 * MINUTE))
    assert first["partial"] is True and second["partial"] is False

    resumed = FlowBuilder(first_partial=False)
    resumed.add(ev(1, T0 + 30_000))
    assert resumed.forming()["partial"] is False


def test_late_trades_are_dropped_and_counted():
    b = FlowBuilder(first_partial=False)
    b.add(ev(1, T0 + 10))
    b.add(ev(2, T0 + MINUTE + 10))  # menit 0 tutup
    assert b.add(ev(3, T0 + 59_999, 999.0)) == []  # untuk menit yang sudah tutup
    assert b.late == 1
    assert 999 not in b.forming()["prices"] and b.forming()["trades"] == 1
    # Setelah flush tidak ada menit yang ditumpuk: menit yang sudah ditutup tetap menolak transaksi.
    (row,) = b.flush(T0 + 2 * MINUTE + b.grace_ms)
    assert row["open_time"] == T0 + MINUTE
    assert b.forming() is None
    assert b.add(ev(4, T0 + MINUTE + 50_000)) == [] and b.add(ev(5, T0 + 20)) == []
    assert b.late == 3 and b.forming() is None
    # Menit sesudahnya diterima seperti biasa.
    assert b.add(ev(6, T0 + 2 * MINUTE)) == []
    assert b.forming()["open_time"] == T0 + 2 * MINUTE and b.late == 3
    assert b.last_trade_id == 6  # transaksi yang dibuang tidak menggeser id terakhir


def test_minute_jump_closes_the_old_minute_and_writes_nothing_for_empty_minutes():
    b = FlowBuilder(first_partial=False)
    b.add(ev(1, T0))
    (done,) = b.add(ev(2, T0 + 5 * MINUTE + 1))
    assert done["open_time"] == T0
    assert b.forming()["open_time"] == T0 + 5 * MINUTE
    assert b.closed == 1


def test_flush_waits_for_the_grace_after_the_minute_ends():
    b = FlowBuilder(MINUTE, grace_ms=2_000, first_partial=False)
    assert b.flush(T0 + 10 * MINUTE) == []  # belum ada apa-apa
    b.add(ev(1, T0 + 5))
    assert b.flush(T0 + MINUTE) == []
    assert b.flush(T0 + MINUTE + 1_999) == []
    (row,) = b.flush(T0 + MINUTE + 2_000)
    assert row["open_time"] == T0 and b.closed == 1
    assert b.flush(T0 + 10 * MINUTE) == [] and b.forming() is None


def test_grace_zero_closes_right_at_the_end_of_the_minute():
    b = FlowBuilder(1_000, grace_ms=0, first_partial=False)
    b.add(ev(1, T0 + 999))
    assert b.flush(T0 + 999) == []
    assert len(b.flush(T0 + 1_000)) == 1


def test_mark_gap_marks_the_current_minute_and_the_minute_holding_end_ms_but_not_the_next():
    b = FlowBuilder(first_partial=False)
    b.add(ev(1, T0 + 10))
    b.mark_gap(T0 + 2 * MINUTE + 500)  # lubang dari menit 0 sampai di dalam menit 2
    assert b.forming()["partial"] is True
    (zero,) = b.add(ev(2, T0 + 2 * MINUTE + 500))
    (two,) = b.add(ev(3, T0 + 3 * MINUTE))
    (three,) = b.add(ev(4, T0 + 4 * MINUTE))
    assert (zero["open_time"], zero["partial"]) == (T0, True)
    assert (two["open_time"], two["partial"]) == (T0 + 2 * MINUTE, True)
    assert (three["open_time"], three["partial"]) == (T0 + 3 * MINUTE, False)


def test_mark_gap_without_a_current_minute_and_a_smaller_gap_does_not_shrink_the_mark():
    b = FlowBuilder(first_partial=False)
    b.mark_gap(T0 + 3 * MINUTE + 1)
    b.mark_gap(T0 + MINUTE)  # lebih awal: tanda yang lebih jauh tetap berlaku
    b.add(ev(1, T0 + 2 * MINUTE))
    (two,) = b.add(ev(2, T0 + 3 * MINUTE + 1))
    (three,) = b.add(ev(3, T0 + 4 * MINUTE))
    assert two["partial"] is True and three["partial"] is True
    assert b.forming()["partial"] is False


def test_mark_gap_with_a_later_end_extends_the_mark():
    b = FlowBuilder(first_partial=False)
    b.mark_gap(T0 + MINUTE)
    b.mark_gap(T0 + 3 * MINUTE + 1)  # lubang kedua berakhir lebih jauh: tandanya ikut maju
    b.add(ev(1, T0 + 2 * MINUTE))
    (two,) = b.add(ev(2, T0 + 3 * MINUTE + 1))
    (three,) = b.add(ev(3, T0 + 4 * MINUTE))
    assert two["partial"] is True and three["partial"] is True
    assert b.forming()["partial"] is False


@pytest.mark.parametrize(("base_ms", "grace_ms"), [(0, 0), (-1, 0), (MINUTE, -1)])
def test_builder_rejects_bad_settings(base_ms, grace_ms):
    with pytest.raises(ValueError, match="base_ms minimal 1"):
        FlowBuilder(base_ms, grace_ms=grace_ms)


# ---------------------------------------------------------------------- clean_minute(s)
def _stored(**overrides):
    row = {
        "open_time": T0,
        "step": 1,
        "prices": [100, 101],
        "buy": [1.0, 0],
        "sell": [0.5, 2.0],
        "trades": 3,
        "first_id": 1,
        "last_id": 3,
        "partial": False,
    }
    row.update(overrides)
    return row


def _unmarked(row):
    return {key: value for key, value in row.items() if key != "mark"}


def test_clean_minute_keeps_only_what_the_screen_needs():
    cleaned = clean_minute(_stored())
    assert _unmarked(cleaned) == minute(T0, [100, 101], [1.0, 0.0], [0.5, 2.0], last_id=3)
    assert isinstance(cleaned["mark"], int)
    assert clean_minute(_stored(partial=1))["partial"] is True
    assert clean_minute({k: v for k, v in _stored().items() if k != "step"}) is not None  # step bawaan
    assert clean_minute(_stored(last_id=True))["last_id"] is None
    assert clean_minute(_stored(last_id="3"))["last_id"] is None


@pytest.mark.parametrize(
    "overrides",
    [
        {"open_time": True},
        {"open_time": float(T0)},
        {"open_time": None},
        {"prices": "100"},
        {"prices": [100, 101.5]},
        {"prices": [True, 101]},
        {"step": 10},
        {"buy": [1.0]},
        {"buy": None},
        {"sell": [0.5, -1.0]},
        {"sell": [0.5, math.nan]},
        {"buy": [True, 0]},
        {"buy": ["1", 0]},
        {"sell": [0.5, math.inf]},
    ],
)
def test_clean_minute_rejects_rows_it_cannot_use(overrides):
    assert clean_minute(_stored(**overrides)) is None


def test_clean_minutes_keeps_the_last_row_per_minute_in_time_order():
    rows = [
        _stored(open_time=T0 + MINUTE, last_id=9),
        _stored(open_time=T0, last_id=3),
        _stored(open_time=T0 + MINUTE, last_id=12, buy=[5.0, 0]),
        _stored(open_time="x"),
    ]
    out = clean_minutes(rows)
    assert [r["open_time"] for r in out] == [T0, T0 + MINUTE]
    assert out[1]["last_id"] == 12 and out[1]["buy"] == [5.0, 0.0]
    assert clean_minutes([]) == []


# ---------------------------------------------------------------------- check_settings
@pytest.mark.parametrize("row_size", [0, -1, 1.5, True, "10", None])
def test_check_settings_rejects_bad_row_sizes(row_size):
    with pytest.raises(FlowError, match="Tinggi baris footprint"):
        check_settings(row_size, 3.0)


@pytest.mark.parametrize("ratio", [0.99, 0, -2, math.nan, math.inf, True, "3"])
def test_check_settings_rejects_bad_ratios(ratio):
    with pytest.raises(FlowError, match="Perbandingan imbalance"):
        check_settings(10, ratio)


def test_check_settings_accepts_the_edges():
    check_settings(1, 1)
    check_settings(500, 1.0)
    assert issubclass(FlowError, ValueError)


# ---------------------------------------------------------------------- candle_footprint
@pytest.mark.parametrize("seed", range(12))
def test_regrouping_matches_ceil_of_the_raw_price_and_keeps_totals(seed):
    """Baris dari ringkasan per 1 satuan harga = baris yang dihitung langsung dari harga mentah."""
    rng = np.random.default_rng(seed)
    row_size = int(rng.integers(1, 60))
    count = int(rng.integers(1, 300))
    base = float(rng.uniform(50, 60_000))
    raw = base + rng.uniform(0, row_size * 30, count)
    raw = np.round(raw, int(rng.integers(0, 3)))  # sebagian harga bulat, sebagian berdesimal
    quantity = np.round(rng.uniform(0.001, 3.0, count), 3)
    maker = rng.random(count) < 0.5
    order = np.argsort(rng.integers(0, 3 * MINUTE, count))  # tersebar ke tiga menit
    times = np.sort(rng.integers(0, 3 * MINUTE, count))

    builder = FlowBuilder(first_partial=False)
    stored = []
    for k, index in enumerate(order):
        stored += builder.add(
            ev(k + 1, T0 + int(times[k]), float(raw[index]), float(quantity[index]), bool(maker[index]))
        )
    stored += builder.flush(T0 + 10 * MINUTE)
    minutes = clean_minutes(stored)
    fp = candle_footprint(minutes, row_size=row_size)

    want_buy: dict[int, float] = {}
    want_sell: dict[int, float] = {}
    for price, qty, seller in zip(raw, quantity, maker, strict=True):
        key = math.ceil(float(price) / row_size) * row_size
        side = want_sell if seller else want_buy
        side[key] = side.get(key, 0.0) + float(qty)
    keys = set(want_buy) | set(want_sell)
    assert fp["prices"] == list(range(min(keys), max(keys) + 1, row_size))
    assert fp["row_size"] == row_size and fp["minutes"] == len(minutes)
    for index, price in enumerate(fp["prices"]):
        assert fp["buy"][index] == pytest.approx(want_buy.get(price, 0.0), abs=1e-5)
        assert fp["sell"][index] == pytest.approx(want_sell.get(price, 0.0), abs=1e-5)
    assert fp["buy_total"] == pytest.approx(float(quantity[~maker].sum()), abs=1e-5)
    assert fp["sell_total"] == pytest.approx(float(quantity[maker].sum()), abs=1e-5)
    assert fp["delta"] == pytest.approx(fp["buy_total"] - fp["sell_total"], abs=1e-5)


def test_rows_are_contiguous_with_empty_rows_and_marks_match_diagonal_imbalance():
    # Baris (tinggi 10): 110, 120, 130 (kosong), 140, 150.
    minutes = [
        minute(T0, [105, 118, 140], [1.0, 9.0, 0.0], [2.0, 0.0, 1.0]),
        minute(T0 + MINUTE, [150, 108], [8.0, 0.0], [0.5, 1.0]),
    ]
    fp = candle_footprint(minutes, row_size=10, ratio=3.0)
    assert fp["prices"] == [110, 120, 130, 140, 150]
    assert fp["buy"] == [1.0, 9.0, 0.0, 0.0, 8.0]
    assert fp["sell"] == [3.0, 0.0, 0.0, 1.0, 0.5]
    sell_flags, buy_flags = diagonal_imbalance(fp["sell"], fp["buy"], 3.0)
    assert fp["buy_marks"] == [i for i, flag in enumerate(buy_flags) if flag]
    assert fp["sell_marks"] == [i for i, flag in enumerate(sell_flags) if flag]
    # Beli 120 (9) >= 3 x jual 110 (3): imbalance beli. Beli 150 (8) vs jual 140 (1): imbalance beli.
    # Baris kosong 130 tidak menandai 140 (sisi pembanding harus bervolume).
    assert fp["buy_marks"] == [1, 4] and fp["sell_marks"] == []
    assert fp["poc"] == 120  # 9 + 0 terbesar
    assert fp["delta"] == pytest.approx(18.0 - 4.5)
    assert fp["delta_min"] == pytest.approx(-2.0) and fp["delta_max"] == pytest.approx(9.0)
    assert fp["delta_poc"] == 120.0
    assert fp["stacked_buy"] == 1 and fp["stacked_sell"] == 0
    assert fp["minutes"] == 2 and fp["flagged"] is False


def test_sell_imbalance_and_stacked_rows():
    # Jual P >= 2 x beli P+1, tiga baris berurutan.
    prices = [1, 2, 3, 4]
    fp = candle_footprint([minute(T0, prices, [1, 1, 1, 1], [5, 5, 5, 0])], row_size=1, ratio=2.0)
    assert fp["sell_marks"] == [0, 1, 2] and fp["stacked_sell"] == 3
    sell_flags, buy_flags = diagonal_imbalance(fp["sell"], fp["buy"], 2.0)
    assert fp["sell_marks"] == [i for i, f in enumerate(sell_flags) if f]
    assert fp["buy_marks"] == [i for i, f in enumerate(buy_flags) if f] == []
    # Perbandingan lebih tinggi: tidak ada lagi imbalance.
    assert candle_footprint([minute(T0, prices, [1, 1, 1, 1], [5, 5, 5, 0])], row_size=1, ratio=6.0)["sell_marks"] == []


def test_ratio_boundary_is_inclusive():
    fp = candle_footprint([minute(T0, [1, 2], [0, 3], [1, 0])], row_size=1, ratio=3.0)
    assert fp["buy_marks"] == [1]
    fp = candle_footprint([minute(T0, [1, 2], [0, 2.99], [1, 0])], row_size=1, ratio=3.0)
    assert fp["buy_marks"] == []


def test_candle_without_volume_has_no_footprint_and_flagged_follows_partial_minutes():
    assert candle_footprint([], row_size=10) is None
    assert candle_footprint([minute(T0, [100], [0], [0])], row_size=10) is None
    fp = candle_footprint(
        [minute(T0, [100], [1], [0]), minute(T0 + MINUTE, [100], [1], [0], partial=True)], row_size=10
    )
    assert fp["flagged"] is True and fp["prices"] == [100]


def test_too_many_rows_raise_flow_error():
    edge = [minute(T0, [1, MAX_ROWS_PER_CANDLE], [1, 1], [0, 0])]
    assert len(candle_footprint(edge, row_size=1)["prices"]) == MAX_ROWS_PER_CANDLE
    over = [minute(T0, [1, MAX_ROWS_PER_CANDLE + 1], [1, 1], [0, 0])]
    with pytest.raises(FlowError, match=f"{MAX_ROWS_PER_CANDLE + 1} baris"):
        candle_footprint(over, row_size=1)
    assert len(candle_footprint(over, row_size=2)["prices"]) <= MAX_ROWS_PER_CANDLE


# ---------------------------------------------------------------------- footprints
FIVE = 5 * MINUTE


def _candle(k, volume):
    return {"open_time": T0 + k * FIVE, "volume": volume}


def _flow(volume_per_minute, first=0, count=5, price=100):
    return [
        minute(T0 + (first + i) * MINUTE, [price], [volume_per_minute], [0.0], last_id=first + i) for i in range(count)
    ]


def test_footprints_group_minutes_into_chart_candles_and_skip_candles_without_trades():
    minutes = _flow(1.0, count=5) + _flow(2.0, first=10, count=3)
    candles = [_candle(0, 5.0), _candle(1, 4.0), _candle(2, 6.0)]
    out = footprints(minutes, candles, chart_ms=FIVE, row_size=10)
    assert [item["open_time"] for item in out] == [T0, T0 + 2 * FIVE]
    assert out[0]["minutes"] == 5 and out[0]["buy_total"] == 5.0 and out[0]["coverage"] == 1.0
    assert out[1]["minutes"] == 3 and out[1]["coverage"] == 1.0 and out[1]["partial"] is False


def test_footprints_ignore_minutes_before_the_first_wanted_candle_and_respect_max_candles():
    minutes = _flow(1.0, count=15)
    candles = [_candle(0, 5.0), _candle(1, 5.0), _candle(2, 5.0)]
    out = footprints(minutes, candles, chart_ms=FIVE, row_size=10, max_candles=2)
    assert [item["open_time"] for item in out] == [T0 + FIVE, T0 + 2 * FIVE]
    assert footprints([], candles, chart_ms=FIVE, row_size=10) == []
    assert footprints(minutes, [], chart_ms=FIVE, row_size=10) == []


@pytest.mark.parametrize(
    ("traded", "volume", "running", "coverage", "partial"),
    [
        (COVERAGE_OK * 100, 100.0, False, COVERAGE_OK, False),
        (99.4, 100.0, False, 0.994, True),
        (COVERAGE_FORMING * 100, 100.0, True, COVERAGE_FORMING, False),
        (89.9, 100.0, True, 0.899, True),
        # Ambang dibandingkan SEBELUM dibulatkan: tampil 0.9 / 0.995 tetapi tetap sebagian.
        (89.999, 100.0, True, 0.9, True),
        (99.4999, 100.0, False, 0.995, True),
        (99.5, 100.0, False, 0.995, False),
        (5.0, math.inf, False, None, False),
        (5.0, math.nan, False, None, False),
        (5.0, -1.0, False, None, False),
        (95.0, 100.0, True, 0.95, False),
        (95.0, 100.0, False, 0.95, True),
        (5.0, 0.0, False, None, False),
        (5.0, None, False, None, False),
        (5.0, True, False, None, False),
    ],
)
def test_coverage_thresholds_for_closed_and_forming_candles(traded, volume, running, coverage, partial):
    minutes = [minute(T0, [100], [traded], [0.0])]
    (item,) = footprints(
        minutes, [{"open_time": T0, "volume": volume}], chart_ms=FIVE, row_size=10, forming_time=T0 if running else None
    )
    assert item["coverage"] == coverage and item["partial"] is partial


def test_flagged_minute_makes_the_candle_partial_even_with_full_coverage():
    minutes = [minute(T0, [100], [5.0], [0.0], partial=True)]
    (item,) = footprints(minutes, [_candle(0, 5.0)], chart_ms=FIVE, row_size=10)
    assert item["coverage"] == 1.0 and item["flagged"] is True and item["partial"] is True


@pytest.mark.parametrize(
    ("kwargs", "needle"),
    [
        ({"row_size": 0}, "Tinggi baris"),
        ({"ratio": 0.5}, "Perbandingan imbalance"),
        ({"chart_ms": 0}, "chart_ms dan max_candles"),
        ({"max_candles": 0}, "chart_ms dan max_candles"),
    ],
)
def test_footprints_reject_bad_settings(kwargs, needle):
    values = {"chart_ms": FIVE, "row_size": 10, **kwargs}
    with pytest.raises(FlowError, match=needle):
        footprints(_flow(1.0), [_candle(0, 5.0)], **values)


def test_footprints_skip_only_the_candles_with_too_many_rows():
    wide = [minute(T0, [100, 100 + MAX_ROWS_PER_CANDLE], [1, 1], [0, 0])]
    narrow = [minute(T0 + FIVE, [100], [2], [0], last_id=2)]
    candles = [_candle(0, 2.0), _candle(1, 2.0)]
    skipped: list[int] = []
    out = footprints(wide + narrow, candles, chart_ms=FIVE, row_size=1, skipped=skipped)
    assert [item["open_time"] for item in out] == [T0 + FIVE]  # candle lain tetap keluar
    assert skipped == [T0]
    # Hasil "terlalu banyak baris" ikut di-cache: panggilan kedua tetap mengisi `skipped`.
    again: list[int] = []
    assert footprints(wide + narrow, candles, chart_ms=FIVE, row_size=1, skipped=again) == out
    assert again == [T0]
    # Tanpa daftar `skipped` tidak melempar; candle sempit tidak ikut terlewati.
    assert footprints(wide, candles, chart_ms=FIVE, row_size=1) == []
    # Tepat di batas tidak dilewati; row_size lebih besar membuatnya muat.
    edge = [minute(T0, [100, 100 + MAX_ROWS_PER_CANDLE - 1], [1, 1], [0, 0])]
    fits: list[int] = []
    assert len(footprints(edge, candles[:1], chart_ms=FIVE, row_size=1, skipped=fits)) == 1 and fits == []
    assert len(footprints(wide, candles[:1], chart_ms=FIVE, row_size=2, skipped=fits)) == 1 and fits == []


def test_forming_candle_with_too_many_rows_is_skipped_every_time():
    wide = [minute(T0, [100, 100 + MAX_ROWS_PER_CANDLE], [1, 1], [0, 0])]
    for _ in range(2):
        skipped: list[int] = []
        out = footprints(wide, [_candle(0, 2.0)], chart_ms=FIVE, row_size=1, forming_time=T0, skipped=skipped)
        assert out == [] and skipped == [T0]
    assert not trade_flow._CANDLE_CACHE  # candle berjalan tidak di-cache


# ---------------------------------------------------------------------- cache candle tutup
def test_cache_follows_row_size_ratio_and_added_minutes():
    minutes = [minute(T0, [101, 102, 115], [0.0, 9.0, 1.0], [2.0, 0.0, 0.0], last_id=1)]
    candles = [_candle(0, 12.0)]
    first = footprints(minutes, candles, chart_ms=FIVE, row_size=1, ratio=3.0)
    again = footprints(minutes, candles, chart_ms=FIVE, row_size=1, ratio=3.0)
    assert again == first and first[0]["buy_marks"] == [1]
    assert len(trade_flow._CANDLE_CACHE) == 1

    wider = footprints(minutes, candles, chart_ms=FIVE, row_size=10, ratio=3.0)
    assert wider[0]["prices"] == [110, 120] and wider[0]["row_size"] == 10

    strict = footprints(minutes, candles, chart_ms=FIVE, row_size=1, ratio=5.0)
    assert strict[0]["buy_marks"] == []

    grown = [*minutes, minute(T0 + MINUTE, [101], [0.0], [4.0], last_id=2)]
    more = footprints(grown, candles, chart_ms=FIVE, row_size=1, ratio=3.0)
    assert more[0]["sell_total"] == 6.0 and more[0]["minutes"] == 2

    # Volume kline tidak ikut cache: cakupan dihitung ulang.
    fuller = footprints(grown, [_candle(0, 1_000.0)], chart_ms=FIVE, row_size=1, ratio=3.0)
    assert fuller[0]["coverage"] == 0.016 and fuller[0]["partial"] is True

    # Bila chart_ms berganti, menit dikelompokkan ulang.
    hourly = footprints(grown, [{"open_time": T0, "volume": 16.0}], chart_ms=60 * MINUTE, row_size=1)
    assert hourly[0]["sell_total"] == 6.0


def test_forming_candle_is_not_cached():
    candles = [_candle(0, 10.0)]
    a = footprints([minute(T0, [100], [1.0], [0.0], last_id=5)], candles, chart_ms=FIVE, row_size=10, forming_time=T0)
    # Menit yang sedang berjalan membesar tanpa menambah jumlah menit dan id terakhirnya sama.
    b = footprints([minute(T0, [100], [3.0], [0.0], last_id=5)], candles, chart_ms=FIVE, row_size=10, forming_time=T0)
    assert a[0]["buy_total"] == 1.0 and b[0]["buy_total"] == 3.0
    assert trade_flow._CANDLE_CACHE == {}


def test_cache_size_is_bounded(monkeypatch):
    monkeypatch.setattr(trade_flow, "_CACHE_MAX", 3)
    minutes = [minute(T0 + k * FIVE, [100], [1.0], [0.0], last_id=k) for k in range(6)]
    candles = [_candle(k, 1.0) for k in range(6)]
    out = footprints(minutes, candles, chart_ms=FIVE, row_size=10)
    assert len(out) == 6 and len(trade_flow._CANDLE_CACHE) == 3
    assert [key[3] for key in trade_flow._CANDLE_CACHE] == [T0 + k * FIVE for k in (3, 4, 5)]
    trade_flow.clear_cache()
    assert trade_flow._CANDLE_CACHE == {}


def test_empty_candle_result_is_cached_as_none_and_skipped():
    minutes = [minute(T0, [100], [0.0], [0.0])]
    assert footprints(minutes, [_candle(0, 1.0)], chart_ms=FIVE, row_size=10) == []
    assert list(trade_flow._CANDLE_CACHE.values()) == [None]
    assert footprints(minutes, [_candle(0, 1.0)], chart_ms=FIVE, row_size=10) == []


# ---------------------------------------------------------------------- sidik isi (mark) dan cache
def test_clean_minute_mark_follows_the_content():
    base = clean_minute(_stored())
    assert clean_minute(_stored())["mark"] == base["mark"]  # isi sama, sidik sama
    for overrides in (
        {"open_time": T0 + MINUTE},
        {"prices": [100, 102]},
        {"buy": [1.5, 0.0]},
        {"sell": [0.5, 2.5]},
        {"partial": True},
        {"open": True},
    ):
        assert clean_minute(_stored(**overrides))["mark"] != base["mark"], overrides
    # last_id, trades, first_id bukan isi footprint: tidak mengubah sidik.
    assert clean_minute(_stored(last_id=99, trades=7, first_id=5))["mark"] == base["mark"]


@pytest.mark.parametrize("flags", [{"open": True}, {"open": 1}, {"partial": True, "open": True}])
def test_clean_minute_treats_a_still_open_row_as_partial(flags):
    cleaned = clean_minute(_stored(**flags))
    assert cleaned["partial"] is True and "open" not in cleaned
    assert clean_minute(_stored(open=False))["partial"] is False


@pytest.mark.parametrize("field", ["buy", "sell"])
def test_clean_minute_rejects_giant_volumes_without_overflow(field):
    assert clean_minute(_stored(**{field: [10**400, 0.0]})) is None
    assert clean_minute(_stored(**{field: [0.0, -(10**400)]})) is None


def test_cache_sees_a_rewritten_minute_with_the_same_last_id():
    candles = [_candle(0, 4.0)]
    complete = clean_minutes([minute(T0, [100], [4.0], [0.0], last_id=7)])
    first = footprints(complete, candles, chart_ms=FIVE, row_size=10)
    assert first[0]["buy_total"] == 4.0 and first[0]["partial"] is False
    # Sesi lain (atau baris yang ditulis ulang) berakhir di id yang sama dengan isi berbeda.
    rewritten = clean_minutes([minute(T0, [100], [1.0], [0.0], partial=True, last_id=7)])
    second = footprints(rewritten, candles, chart_ms=FIVE, row_size=10)
    assert second[0]["buy_total"] == 1.0 and second[0]["partial"] is True and second[0]["flagged"] is True
    assert footprints(complete, candles, chart_ms=FIVE, row_size=10) == first


def test_minutes_without_mark_still_work_and_share_the_cache():
    hand = [minute(T0, [100], [4.0], [0.0], last_id=7)]  # dibuat tangan, tanpa `mark`
    candles = [_candle(0, 4.0)]
    out = footprints(hand, candles, chart_ms=FIVE, row_size=10)
    assert out[0]["buy_total"] == 4.0
    assert footprints(clean_minutes(hand), candles, chart_ms=FIVE, row_size=10) == out
    assert len(trade_flow._CANDLE_CACHE) == 1  # sidik dihitung sama dengan yang dari clean_minute
    changed = [minute(T0, [100], [3.0], [0.0], last_id=7)]
    assert footprints(changed, candles, chart_ms=FIVE, row_size=10)[0]["buy_total"] == 3.0


@pytest.mark.parametrize("prices", [[0], [-5], [10**12 + 1], [10**400], [100, 10**400]])
def test_clean_minute_rejects_prices_out_of_range(prices):
    assert clean_minute(_stored(prices=prices, buy=[1.0] * len(prices), sell=[0.0] * len(prices))) is None


def test_clean_minute_accepts_the_price_edges():
    assert clean_minute(_stored(prices=[1, 10**12], buy=[1.0, 1.0], sell=[0.0, 0.0])) is not None


# ---------------------------------------------------------------------- FlowBuilder.restore
def _open_row(**overrides):
    row = {
        "open": True,
        "open_time": T0,
        "step": 1,
        "prices": [100],
        "buy": [999.0],
        "sell": [0.0],
        "trades": 1,
        "first_id": 1,
        "last_id": 1,
        "partial": False,
    }
    row.update(overrides)
    return row


def test_restore_merges_the_same_minute_and_rewrites_it_on_close():
    b = FlowBuilder(first_partial=True)
    assert b.restore(_open_row()) is True
    assert b.last_trade_id == 1
    assert b.add(ev(2, T0 + 59_000, quantity=1.0)) == []
    (row,) = b.add(ev(3, T0 + MINUTE + 4_000, price=101.0))
    assert row["buy"] == [1000.0] and row["prices"] == [100]
    assert (row["first_id"], row["last_id"], row["trades"]) == (1, 2, 2)
    assert row["partial"] is False and "open" not in row  # tanda `open` baris lama tidak dibawa
    assert b.forming()["partial"] is False  # `_first` mati: menit berikutnya tidak sebagian
    assert b.late == 0 and b.closed == 1


def test_restore_keeps_the_stored_partial_and_both_sides():
    b = FlowBuilder()
    assert b.restore(_open_row(partial=True, prices=[100, 101], buy=[1.0, 0.0], sell=[0.0, 2.0])) is True
    assert b.forming()["prices"] == [100, 101] and b.forming()["sell"] == [0.0, 2.0]
    (row,) = b.add(ev(2, T0 + MINUTE))  # ditutup normal oleh menit berikutnya: ditulis ulang
    assert row["partial"] is True and "open" not in row
    assert row["prices"] == [100, 101] and row["buy"] == [1.0, 0.0] and row["sell"] == [0.0, 2.0]


def test_restore_tolerates_bad_counters():
    b = FlowBuilder()
    assert b.restore(_open_row(trades="1", first_id=True)) is True
    kept = b.forming()
    assert kept["trades"] == 0 and kept["first_id"] is None and kept["last_id"] == 1
    b.add(ev(2, T0 + 30_000))
    (row,) = b.finish(T0 + MINUTE)
    assert row["trades"] == 1 and row["last_id"] == 2


@pytest.mark.parametrize("stored_open", [False, True])
def test_finish_of_an_untouched_restored_minute_writes_nothing(stored_open):
    """Baris di file sudah benar: menit hasil restore yang tidak berubah tidak diturunkan menjadi `open`."""
    b = FlowBuilder()
    row = _open_row(open=stored_open)
    assert b.restore(row) is True
    assert b.finish(T0 + 30_000, complete=False) == []
    assert b.closed == 0 and b.forming() is None
    assert b.add(ev(2, T0 + 40_000)) == [] and b.late == 1  # menit itu tetap dianggap sudah ditutup


@pytest.mark.parametrize(
    ("now", "grace_ms", "still_open"),
    [
        (T0 + MINUTE + 1_999, None, True),  # jeda bawaan 2 detik: transaksi terakhir bisa masih di jalan
        (T0 + MINUTE + 2_000, None, False),
        (T0 + MINUTE, 0, False),  # sumber buatan yang sudah dihabiskan: tanpa jeda
        (T0 + MINUTE - 1, 0, True),
        (T0 + MINUTE + 4_999, 5_000, True),
    ],
)
def test_finish_waits_for_the_grace_period_like_flush(now, grace_ms, still_open):
    b = FlowBuilder(first_partial=False)
    b.add(ev(1, T0 + 10))
    (row,) = b.finish(now, grace_ms=grace_ms)
    assert row.get("open", False) is still_open


def test_a_gap_touches_a_restored_minute():
    b = FlowBuilder(grace_ms=0)
    assert b.restore(_open_row(open=False)) is True
    b.mark_gap(T0 + 10)
    (row,) = b.finish(T0 + MINUTE)
    assert row["partial"] is True and "open" not in row


def test_restored_minute_closed_by_the_next_minute_is_rewritten_even_without_new_trades():
    b = FlowBuilder()
    assert b.restore(_open_row(open=True)) is True
    (row,) = b.add(ev(2, T0 + MINUTE + 5))
    assert row["buy"] == [999.0] and "open" not in row and row["partial"] is False
    assert b.forming()["partial"] is False


@pytest.mark.parametrize(
    "row",
    [
        _open_row(last_id=None),
        _open_row(last_id=True),
        _open_row(open_time=T0 + 1),
        _open_row(open_time=float(T0)),
        _open_row(prices="100"),
        _open_row(buy=[math.inf]),
        _open_row(step=10),
    ],
)
def test_restore_refuses_rows_it_cannot_continue(row):
    b = FlowBuilder()
    assert b.restore(row) is False
    assert b.forming() is None and b.last_trade_id is None
    (first,) = b.add(ev(5, T0 + 10)) or [None]  # builder tidak berubah: first_partial tetap berlaku
    assert first is None and b.forming()["partial"] is True


def test_restore_only_before_the_first_trade():
    used = FlowBuilder()
    used.add(ev(1, T0))
    assert used.restore(_open_row(open_time=T0 + MINUTE)) is False
    closed = FlowBuilder()
    closed.add(ev(1, T0))
    closed.finish(T0 + MINUTE)
    assert closed.restore(_open_row(open_time=T0 + MINUTE)) is False
    twice = FlowBuilder()
    assert twice.restore(_open_row()) is True and twice.restore(_open_row()) is False


def test_restore_respects_base_ms():
    b = FlowBuilder(base_ms=5 * MINUTE)
    aligned = T0 // (5 * MINUTE) * (5 * MINUTE)
    assert b.restore(_open_row(open_time=aligned + MINUTE)) is False
    assert b.restore(_open_row(open_time=aligned)) is True


# ---------------------------------------------------------------------- FlowBuilder.finish
def test_finish_without_a_minute_gives_nothing():
    assert FlowBuilder().finish(T0) == []


@pytest.mark.parametrize(
    ("now", "complete", "still_open"),
    [
        (T0 + MINUTE - 1, True, True),
        (T0 + MINUTE, True, False),
        (T0 + 5 * MINUTE, True, False),
        (T0 + 5 * MINUTE, False, True),
    ],
)
def test_finish_marks_a_minute_that_is_not_over(now, complete, still_open):
    b = FlowBuilder(first_partial=False, grace_ms=0)
    b.add(ev(1, T0 + 10, quantity=2.0))
    (row,) = b.finish(now, complete=complete)
    assert row.get("open", False) is still_open
    assert row["buy"] == [2.0] and row["partial"] is False and b.closed == 1
    assert b.forming() is None and b.finish(now) == []  # sekali saja
    assert b.add(ev(2, T0 + 20)) == [] and b.late == 1  # menit itu sudah ditutup
    assert b.add(ev(3, T0 + MINUTE)) == [] and b.forming()["open_time"] == T0 + MINUTE


def test_finished_open_row_is_restored_by_the_next_session():
    first = FlowBuilder(first_partial=False)
    first.add(ev(1, T0 + 55_000, quantity=999.0))
    (stored,) = first.finish(T0 + 56_000)
    assert stored["open"] is True and clean_minute(stored)["partial"] is True  # layar: belum lengkap
    second = FlowBuilder()
    assert second.restore(stored) is True
    second.add(ev(2, T0 + 59_000, quantity=1.0))
    (row,) = second.flush(T0 + MINUTE + second.grace_ms)
    assert row["buy"] == [1000.0] and row["partial"] is False and "open" not in row
