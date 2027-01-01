"""Snapshot satu trade: jendela satu hari, candle dari sesi atau store, kotak posisi dengan stop dan take profit."""

import json

import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io.kline_store import rows_to_frame, write_klines
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import sim_view
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.tests._helpers import T0 as STORE_T0
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.tests._helpers import random_bars, raw_klines
from numora_quant._quant_core_calculation._5_evaluation import snapshot as snap
from numora_quant._quant_core_calculation._5_evaluation import trade_log as tl
from numora_quant._quant_core_calculation._5_evaluation import view as ev

from ._helpers import DAY, HOUR, T0, bars, make_session, trade, write_lines

MINUTE = 60_000
FORM = dict(ev.DEFAULT_FORM)


def session(root, trades, *, tf=15, days=3, base=False, base_minutes=1):
    folder = make_session(root, "s1", trades)
    state = json.loads((folder / "state.json").read_text())
    state["engine"]["identity"]["timeframe_minutes"] = tf
    state["engine"]["identity"]["base_minutes"] = base_minutes
    (folder / "state.json").write_text(json.dumps(state))
    write_lines(folder / "bars.jsonl", bars(T0, days * 1440 // tf, tf * MINUTE))
    if base:
        write_lines(folder / "base.jsonl", bars(T0, days * 1440 // base_minutes, base_minutes * MINUTE))
    return folder


def build(root, **kwargs):
    return snap.build(ev.SOURCE_SESSION, "s1", FORM, runtime_dir=root, real_dir=root / "real", **kwargs)


def with_levels(row, *, stop=79_000.0, take_profit=82_000.0):
    return {**row, "stop": stop, "take_profit": take_profit}


# ---------------------------------------------------------------------- jendela dan isian
def test_window_is_the_entry_day_and_extends_to_the_exit_day():
    one = {"entry_time": T0 + 5 * HOUR, "exit_time": T0 + 9 * HOUR}
    assert snap.window(one) == (T0, T0 + DAY, False)
    two = {"entry_time": T0 + 23 * HOUR, "exit_time": T0 + 25 * HOUR}
    assert snap.window(two) == (T0, T0 + 2 * DAY, False)
    long = {"entry_time": T0, "exit_time": T0 + 30 * DAY}
    assert snap.window(long) == (T0, T0 + snap.MAX_DAYS * DAY, True)


def test_timeframe_is_a_free_number_of_minutes():
    assert snap.parse_minutes("") is None and snap.parse_minutes(" 45 ") == 45
    assert snap.parse_minutes("1") == 1 and snap.parse_minutes("1440") == 1440
    for bad in ("0", "1441", "15.5", "-5", "lima belas", "9999999"):
        with pytest.raises(snap.SnapshotError):
            snap.parse_minutes(bad)


# ---------------------------------------------------------------------- sesi
def test_session_snapshot_shows_one_day_with_entry_stop_and_take_profit(tmp_path):
    session(tmp_path, [with_levels(trade(2, 10.0, r=1.0, hours=3)), with_levels(trade(30, -5.0, r=-0.5))])
    out = build(tmp_path, trade_no=1)
    assert out["ready"] and out["error"] == "" and out["trade_no"] == 1 and out["total"] == 2
    payload = out["payload"]
    assert out["timeframe"] == "15" and payload["chart_seconds"] == 900 and len(payload["candles"]) == 96
    assert payload["candles"][0]["time"] == T0 // 1000 and payload["candles"][-1]["time"] == (T0 + DAY) // 1000 - 900
    assert payload["tz_offset_seconds"] == 8 * 3600 and payload["options"]["wheel"] is False
    assert payload["options"]["trades"] is True and payload["options"]["volume"] is True  # kotak posisi digambar
    assert payload["focus"] == 1 and [box["no"] for box in payload["trades"]] == [1]  # trade kedua di hari lain
    box = payload["trades"][0]
    assert box["entry"] == 80_000.0 and box["exit"] == 80_100.0 and box["stop"] == 79_000.0
    assert box["take_profit"] == 82_000.0 and box["side"] == "LONG" and box["win"]
    assert box["from"] == (T0 + 2 * HOUR) // 1000 and box["to"] == (T0 + 5 * HOUR) // 1000
    assert [mark["kind"] for mark in payload["markers"]] == ["entry", "exit"]
    head = {row["label"]: row["value"] for row in out["head"]}
    assert head["Trade"].startswith("#1 LONG BTCUSDT") and "08:00 WITA di 80.000,00" not in head["Masuk"]
    assert head["Masuk"].startswith("2026-11-02 10:00") and head["Stop loss"].startswith("79.000,00 (-1,25%")
    assert head["Take profit"].startswith("82.000,00 (+2,50%") and "+1,00R" in head["Hasil bersih"]
    assert head["Hari di chart"].startswith("Senin, 2026-11-02 08:00") and "96 candle 15 menit" in head["Candle"]


def test_newest_trade_is_shown_by_default_and_numbers_are_clamped(tmp_path):
    session(tmp_path, [with_levels(trade(2, 10.0)), with_levels(trade(30, -5.0))])
    assert build(tmp_path)["trade_no"] == 2 and build(tmp_path, trade_no=99)["trade_no"] == 2
    out = build(tmp_path, trade_no=0)
    assert out["trade_no"] == 1 and out["payload"]["focus"] == 1
    assert build(tmp_path)["payload"]["candles"][0]["time"] == (T0 + DAY) // 1000  # hari trade kedua


def test_trade_without_take_profit_says_so_and_multi_day_trade_extends_the_chart(tmp_path):
    session(tmp_path, [trade(22, 10.0, hours=4)])  # masuk 22.00 UTC, keluar 02.00 UTC besoknya
    out = build(tmp_path)
    assert len(out["payload"]["candles"]) == 192 and out["payload"]["trades"][0]["take_profit"] is None
    head = {row["label"]: row["value"] for row in out["head"]}
    assert head["Take profit"] == "tidak dipasang" and "(2 hari)" in head["Hari di chart"]


def test_other_timeframes_use_session_bars_or_base_candles(tmp_path):
    session(tmp_path, [with_levels(trade(2, 10.0))], tf=60, base=True)
    auto = build(tmp_path)
    assert auto["timeframe"] == "15" and len(auto["payload"]["candles"]) == 96 and "base.jsonl" in str(auto["head"])
    hourly = build(tmp_path, timeframe="120")
    assert hourly["timeframe"] == "120" and len(hourly["payload"]["candles"]) == 12
    assert "bars.jsonl" in str(hourly["head"])
    odd = build(tmp_path, timeframe="45")  # 1440 / 45 = 32 candle, disusun dari candle dasar
    assert odd["ready"] and len(odd["payload"]["candles"]) == 32
    first = odd["payload"]["candles"][0]
    assert first["high"] == 80_000.0 + 60.0 + 30.0 and first["volume"] == 90.0 and first["delta"] == 45.0


def test_session_without_base_candles_falls_back_to_its_own_timeframe(tmp_path):
    session(tmp_path, [with_levels(trade(2, 10.0))], tf=60)
    auto = build(tmp_path)
    assert auto["timeframe"] == "60" and len(auto["payload"]["candles"]) == 24
    refused = build(tmp_path, timeframe="15")
    assert not refused["ready"] and "base.jsonl" in refused["error"] and refused["total"] == 1
    assert refused["trade_no"] == 1 and refused["timeframe"] == "15"
    assert not build(tmp_path, timeframe="abc")["ready"]


def test_missing_candles_are_reported_not_invented(tmp_path):
    folder = session(tmp_path, [with_levels(trade(2, 10.0))])
    write_lines(folder / "bars.jsonl", bars(T0 + 10 * DAY, 96, 15 * MINUTE))
    out = build(tmp_path)
    assert not out["ready"] and "tidak mencatat candle" in out["error"] and out["payload"] is None
    (folder / "state.json").write_text(json.dumps({"engine": {"identity": {"symbol": "BTCUSDT"}}}))
    assert "timeframe" in build(tmp_path)["error"]


def test_empty_source_and_filter_follow_the_page(tmp_path):
    assert snap.build(ev.SOURCE_SESSION, "", FORM, runtime_dir=tmp_path)["ready"] is False
    assert "tidak" in snap.build(ev.SOURCE_SESSION, "tidak_ada", FORM, runtime_dir=tmp_path)["error"].lower()
    session(tmp_path, [with_levels(trade(2, 10.0)), with_levels(trade(30, -5.0, side="SHORT"))])
    only_short = snap.build(ev.SOURCE_SESSION, "s1", {**FORM, "side": "SHORT"}, runtime_dir=tmp_path)
    assert only_short["total"] == 1 and only_short["payload"]["trades"][0]["side"] == "SHORT"
    nothing = snap.build(ev.SOURCE_SESSION, "s1", {**FORM, "start": "2030-01-01"}, runtime_dir=tmp_path)
    assert not nothing["ready"] and nothing["total"] == 0 and nothing["error"] == ""


# ---------------------------------------------------------------------- akun asli
REAL_CSV = """Date(UTC),Symbol,Side,Price,Quantity,Fee,Realized Profit
2024-01-03 02:00:00,BTCUSDT,BUY,30000,0.010,0.12 USDT,0
2024-01-03 06:30:00,BTCUSDT,SELL,30200,0.010,0.12 USDT,2
"""


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    root = tmp_path_factory.mktemp("store")
    minute_bars = random_bars(4 * 1440, seed=7, step=MINUTE, vol=0.0005)
    write_klines(root, rows_to_frame(raw_klines(minute_bars)), "BTCUSDT", "1m")
    return root


def real(tmp_path, store, text=REAL_CSV, **kwargs):
    real_dir = tmp_path / "real"
    name, _ = ev.import_file(text.encode(), "riwayat.csv", real_dir=real_dir)
    sim_view.clear_cache()
    return snap.build(ev.SOURCE_REAL, name, FORM, runtime_dir=tmp_path, real_dir=real_dir, data_dir=store, **kwargs)


def test_real_account_snapshot_reads_the_candle_store(tmp_path, store):
    out = real(tmp_path, store)
    assert out["ready"] and out["timeframe"] == "15" and len(out["payload"]["candles"]) == 96
    assert out["payload"]["candles"][0]["time"] == (STORE_T0 + 2 * DAY) // 1000
    box = out["payload"]["trades"][0]
    assert box["entry"] == 30_000.0 and box["exit"] == 30_200.0 and box["stop"] is None and box["take_profit"] is None
    assert box["from"] == (STORE_T0 + 2 * DAY + 2 * HOUR) // 1000
    head = {row["label"]: row["value"] for row in out["head"]}
    assert head["Stop loss"] == snap.NO_LEVELS and head["Take profit"] == snap.NO_LEVELS
    assert any("tidak memuat stop loss" in note for note in out["notes"])
    assert len(real(tmp_path, store, timeframe="60")["payload"]["candles"]) == 24


def test_real_account_snapshot_refuses_holdout_missing_data_and_odd_symbols(tmp_path, store):
    holdout = REAL_CSV.replace("2024-01-03", "2026-11-02")
    out = real(tmp_path, store, holdout)
    assert not out["ready"] and "holdout" in out["error"] and out["total"] == 1
    missing = real(tmp_path, store, REAL_CSV.replace("2024-01-03", "2025-06-10"))
    assert not missing["ready"] and "tidak ada di store" in missing["error"]
    odd = real(tmp_path, store, REAL_CSV.replace("BTCUSDT", "../../x"))
    assert not odd["ready"] and "tidak dikenali" in odd["error"]


def test_shared_trade_shape_carries_stop_and_take_profit():
    row = tl.session_trade(with_levels(trade(0, 1.0)), "BTCUSDT")
    assert row is not None and row["stop"] == 79_000.0 and row["take_profit"] == 82_000.0
    plain = tl.session_trade(trade(0, 1.0), "BTCUSDT")
    assert plain is not None and plain["stop"] == 79_000.0 and plain["take_profit"] is None
