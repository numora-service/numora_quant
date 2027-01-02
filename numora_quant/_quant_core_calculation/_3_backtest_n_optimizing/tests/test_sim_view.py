"""Tes penyusun layar chart simulasi. Arsip dan candle buatan (2024), tanpa jaringan. Bukan uji strategi."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io import coin_store
from numora_quant._quant_core_calculation._1_data_n_research.io import metrics_store as ms
from numora_quant._quant_core_calculation._1_data_n_research.io import option_store as ops
from numora_quant._quant_core_calculation._1_data_n_research.io import trade_store as ts
from numora_quant._quant_core_calculation._1_data_n_research.io.kline_store import rows_to_frame, write_klines
from numora_quant._quant_core_calculation._2_strategy import chart_indicators as ci
from numora_quant._quant_core_calculation._2_strategy.strategies import STRATEGY_REGISTRY
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import archive
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import sim_view as sv
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import strategy_view as stv
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.bars import resample_minutes
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.engine import TRADE_COLUMNS
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.holdout import PROJECT_HOLDOUT
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import live_profile as lp

from ._helpers import DAY, HOUR, MINUTE, T0, random_bars, raw_klines

DAYS = 12
RUN = "T000001"
# (jam masuk sejak T0, jam keluar sejak T0, sisi, hasil bersih)
PLAN = [(30, 34, "LONG", 12.0), (100, 101, "SHORT", -8.0), (150, 170, "LONG", -5.0), (250, 251, "SHORT", 20.0)]


def record(**changes):
    base = {
        "id": RUN,
        "strategy": "donchian_breakout",
        "n_tests": 1,
        "kind": "backtest",
        "touches_holdout": False,
        "symbol": "BTCUSDT",
        "market": "futures",
        "timeframe_minutes": 60,
        "initial_equity": 10_000,
        "n_trades": len(PLAN),
        "total_cost": 8,
        "verdict": "BELUM LAYAK",
        "params": {"entry_period": 24, "exit_period": 12, "atr_period": 14, "atr_mult": 2.0},
        "metrics": {"final_equity": 10_019, "net_return_pct": 0.19},
        "risk": {"max_drawdown": 0.15, "max_consecutive_losses": 2},
        "data_start": "2024-01-01 00:00",
        "data_end": f"2024-01-{DAYS + 1:02d} 00:00",
    }
    return {**base, **changes}


def make_trades():
    trades = pd.DataFrame(0.0, columns=list(TRADE_COLUMNS), index=range(len(PLAN)))
    trades["entry_time"] = [T0 + a * HOUR for a, _, _, _ in PLAN]
    trades["signal_time"] = trades["entry_time"]
    trades["exit_time"] = [T0 + b * HOUR + HOUR - 1 for _, b, _, _ in PLAN]
    trades["side"] = [side for _, _, side, _ in PLAN]
    trades["net_pnl"] = [net for _, _, _, net in PLAN]
    trades["entry_price"] = 30_000.0
    trades["exit_price"] = 30_100.0
    trades["stop"] = 29_500.0
    trades["take_profit"] = np.nan
    trades["exit_reason"] = "STOP"
    trades["bound_by"] = "RISK"
    trades["bars_held"] = [b - a for a, b, _, _ in PLAN]
    trades["fees"] = 1.5
    trades["slippage_cost"] = 0.5
    trades["r_multiple"] = [net / 10 for _, _, _, net in PLAN]
    trades["equity_before"] = 10_000.0
    return trades


def save(root, rec, trades=None):
    trades = make_trades() if trades is None else trades
    equity = pd.DataFrame(
        {"time_ms": trades["exit_time"], "equity": rec["initial_equity"] + trades["net_pnl"].cumsum()}
    )
    archive.save_run(root, rec, trades, equity)
    return rec


@pytest.fixture(scope="module")
def minute_bars():
    return random_bars(DAYS * 1440, seed=4, step=MINUTE, vol=0.0005)


@pytest.fixture(scope="module")
def store(tmp_path_factory, minute_bars):
    root = tmp_path_factory.mktemp("store")
    write_klines(root, rows_to_frame(raw_klines(minute_bars)), "BTCUSDT", "1m")
    return root


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    root = tmp_path_factory.mktemp("runs")
    return root, [save(root, record())]


@pytest.fixture(autouse=True)
def _fresh():
    sv.clear_cache()
    yield
    sv.clear_cache()


def view(runs, store, **kwargs):
    root, records = runs
    kwargs.setdefault("bars", 60)
    return sv.build(records, RUN, runs_root=root, data_dir=store, **kwargs)


# ---------------------------------------------------------------------- daftar catatan
def test_sources_list_only_archived_results_outside_the_holdout(runs, tmp_path):
    root, records = runs
    held = record(id="T000002", touches_holdout=True)
    unmarked = {key: value for key, value in record(id="T000003").items() if key != "touches_holdout"}
    inside = record(id="T000004", data_end="2026-06-01 00:00")  # berakhir di dalam holdout
    no_archive = record(id="T000005")
    other_kind = record(id="T000006", kind="catatan")
    rows = sv.sources([*records, held, unmarked, inside, no_archive, other_kind, {"id": 7}], root)
    assert [row["id"] for row in rows] == [RUN]
    assert rows[0]["strategy"] == "donchian_breakout" and "4 trade" in rows[0]["label"]
    assert sv.sources(records, tmp_path) == []  # folder arsip kosong


def test_unknown_record_missing_archive_and_bad_inputs_are_refused_with_a_message(runs, store, tmp_path):
    root, records = runs
    with pytest.raises(sv.SimError, match="tidak ada di test tracker"):
        sv.build(records, "T999999", runs_root=root, data_dir=store)
    with pytest.raises(sv.SimError, match="--rearchive"):
        sv.build(records, RUN, runs_root=tmp_path, data_dir=store)
    for bad in (0, 5, True, 2.5, len(PLAN) + 1):
        with pytest.raises(sv.SimError, match="Nomor trade"):
            view(runs, store, trade_no=bad)
    for bad in (sv.MIN_BARS - 1, sv.MAX_BARS + 1, "300", True):
        with pytest.raises(sv.SimError, match="Jumlah candle"):
            view(runs, store, bars=bad)
    for bad in (0, -15, sv.MAX_TIMEFRAME + 1, "15", True, 7.5):
        with pytest.raises(sv.SimError, match="Timeframe diisi bilangan bulat"):
            view(runs, store, timeframe=bad)
    with pytest.raises(sv.SimError, match="timeframe"):
        sv.build([record(timeframe_minutes="60")], RUN, runs_root=root, data_dir=store)
    with pytest.raises(sv.SimError, match="tidak ada di store"):
        sv.build(records, RUN, runs_root=root, data_dir=tmp_path)


def test_a_record_inside_the_holdout_is_never_drawn(tmp_path, store):
    start = pd.Timestamp(PROJECT_HOLDOUT.start_ms, unit="ms")
    rec = record(
        data_start=start.strftime("%Y-%m-%d %H:%M"), data_end=(start + pd.Timedelta(days=5)).strftime("%Y-%m-%d %H:%M")
    )
    with pytest.raises(sv.SimError, match="holdout"):
        sv._span(rec)
    # Catatan yang berakhir di dalam holdout dipotong tepat di awal holdout.
    assert sv._span(record(data_end="2026-12-01 00:00")) == (T0, PROJECT_HOLDOUT.start_ms)
    with pytest.raises(sv.SimError, match="holdout"):
        sv._minutes("BTCUSDT", "futures", PROJECT_HOLDOUT.start_ms, PROJECT_HOLDOUT.start_ms + DAY, store)
    with pytest.raises(sv.SimError, match="rentang data"):
        sv._span(record(data_start=None))


# ---------------------------------------------------------------------- jendela dan candle
def test_window_centres_the_trade_and_stays_inside_the_record():
    span = (T0, T0 + DAYS * DAY)
    trade = {"entry_time": T0 + 150 * HOUR, "exit_time": T0 + 171 * HOUR - 1}
    start, end = sv._window(trade, 60, HOUR, span)
    assert end - start == 60 * HOUR and start % HOUR == 0
    assert start <= trade["entry_time"] and trade["exit_time"] < end
    assert sv._window({"entry_time": T0, "exit_time": T0 + HOUR}, 60, HOUR, span) == (T0, T0 + 60 * HOUR)
    late = {"entry_time": span[1] - HOUR, "exit_time": span[1] - 1}
    assert sv._window(late, 60, HOUR, span) == (span[1] - 60 * HOUR, span[1])
    assert sv._window(late, 2000, HOUR, span) == (T0, span[1])  # catatan lebih pendek dari layar


def test_candles_equal_the_resampled_store_and_nothing_after_the_window_is_sent(runs, store, minute_bars):
    out = view(runs, store, trade_no=3)
    payload = out["payload"]
    assert out["total"] == len(PLAN) and out["trade_no"] == 3 and out["tf_ms"] == HOUR
    candles = payload["candles"]
    assert len(candles) == 60 == payload["visible_bars"]
    times = [candle["time"] for candle in candles]
    assert times == sorted(times) and np.diff(times).tolist() == [3600] * 59
    assert out["start_ms"] == times[0] * 1000 and out["end_ms"] == times[-1] * 1000
    frame = minute_bars.assign(taker_buy_base=0.5)
    expected, dropped = resample_minutes(frame, 60)
    assert dropped == 0
    by_time = expected.set_index("open_time")
    for candle in (candles[0], candles[31], candles[-1]):
        row = by_time.loc[candle["time"] * 1000]
        assert (candle["open"], candle["high"], candle["low"], candle["close"]) == pytest.approx(
            (row["open"], row["high"], row["low"], row["close"])
        )
        assert candle["volume"] == pytest.approx(60.0)
        assert candle["delta"] == pytest.approx(2 * 0.5 * 60 - 60.0)
    assert payload["chart_seconds"] == 3600 and payload["tz_offset_seconds"] == 8 * 3600
    assert payload["focus"] == 3 and payload["keep_view"] is True
    assert payload["options"]["wheel"] is True and payload["options"]["trades"] is True
    assert view(runs, store, trade_no=3, wheel=False)["payload"]["options"]["wheel"] is False


def test_trades_in_the_window_become_boxes_markers_and_table_rows(runs, store):
    out = view(runs, store, trade_no=3, bars=120)
    payload = out["payload"]
    boxes = {box["no"]: box for box in payload["trades"]}
    assert set(boxes) == {2, 3}
    assert boxes[3]["from"] == (T0 + 150 * HOUR) // 1000 and boxes[3]["to"] == (T0 + 170 * HOUR) // 1000
    assert boxes[3]["side"] == "LONG" and boxes[3]["win"] is False and boxes[2]["side"] == "SHORT"
    assert boxes[3]["stop"] == 29_500.0 and boxes[3]["take_profit"] is None
    assert not boxes[3]["open_left"] and not boxes[3]["open_right"]
    assert "-5,00 USDT" in boxes[3]["text"] and "Trade #3 LONG" in boxes[3]["info"]
    kinds = [(mark["kind"], mark["text"]) for mark in payload["markers"]]
    assert ("entry", "#3") in kinds and ("entry", "#2") in kinds
    assert sum(kind == "exit" for kind, _ in kinds) == 2
    rows = out["rows"]
    assert [row["no"] for row in rows] == ["2", "3"] and [row["selected"] for row in rows] == ["0", "1"]
    assert rows[1]["entry_time"] == "2024-01-07 14:00" and rows[1]["cost"] == "2,00" and rows[1]["fold"] == stv.EMPTY
    head = out["head"]
    assert head["trade"] == "#3 LONG" and head["trades_window"] == "2 dari 4" and head["net_window"] == "-13,00 USDT"
    assert head["verdict"] == "BELUM LAYAK" and head["net_total"] == "+0,19%" and head["candles"] == "120"
    assert "fee 1,50" in head["trade_cost"] and head["trade_fold"] == stv.EMPTY


def test_a_trade_cut_by_the_window_edge_is_marked_open(runs, store):
    rows = sv._trade_rows(
        make_trades().assign(no=range(1, 5)),
        T0 + 160 * HOUR,
        T0 + 220 * HOUR,
        HOUR,
        [T0 + hour * HOUR for hour in range(160, 220)],
    )
    (box,) = sv._boxes(rows)
    assert box["no"] == 3 and box["open_left"] and not box["open_right"]
    assert [mark["kind"] for mark in sv._markers(rows)] == ["exit"]
    assert sv._trade_rows(make_trades().assign(no=range(1, 5)), T0, T0 + HOUR, HOUR, []) == []


def test_trade_at_reads_the_date_as_wita(runs):
    root, records = runs
    assert sv.trade_at(records, RUN, "2024-01-01", root) == 1
    assert sv.trade_at(records, RUN, "2024-01-05 12:00", root) == 2  # 100 jam sejak 08.00 WITA 1 Jan = 5 Jan 12.00
    assert sv.trade_at(records, RUN, "2024-01-05 12:01", root) == 3
    with pytest.raises(sv.SimError, match="YYYY-MM-DD"):
        sv.trade_at(records, RUN, "5 Januari", root)
    with pytest.raises(sv.SimError, match="YYYY-MM-DD"):
        sv.trade_at(records, RUN, None, root)
    with pytest.raises(sv.SimError, match="Tidak ada trade"):
        sv.trade_at(records, RUN, "2025-01-01", root)


# ---------------------------------------------------------------------- indikator terpasang
def test_default_active_and_new_item_rules():
    active = sv.default_active("donchian_breakout")
    assert [item["key"] for item in active] == ["strategy", "volume", "session"]
    assert [item["id"] for item in active] == ["i1", "i2", "i3"] and all(item["visible"] for item in active)
    assert [item["key"] for item in sv.default_active("random_entry")] == ["volume", "session"]
    assert [item["key"] for item in sv.default_active("tidak_terdaftar")] == ["volume", "session"]
    with pytest.raises(ci.IndicatorError, match="sudah terpasang"):
        sv.new_item("session", active)
    first = sv.new_item("ema", active, {"period": "50"})
    assert first == {"id": "i4", "key": "ema", "params": {"period": 50}, "visible": True}
    second = sv.new_item("ema", [active[0], active[2], first])  # nomor yang kosong dipakai lagi
    assert second["id"] == "i2"
    with pytest.raises(ci.IndicatorError):
        sv.new_item("ema", active, {"period": "0"})
    with pytest.raises(ci.IndicatorError):
        sv.new_item("tidak_ada", active)


def test_with_params_edit_fields_and_about():
    active = [sv.new_item("bollinger", [])]
    changed = sv.with_params(active, "i1", {"period": "30", "num_dev": "2,5"})
    assert changed[0]["params"] == {"period": 30, "num_dev": 2.5} and active[0]["params"]["period"] == 20
    assert sv.with_params(active, "i9", {"period": "30"}) == active
    with pytest.raises(ci.IndicatorError):
        sv.with_params(active, "i1", {"period": "abc"})
    fields = {field["key"]: field for field in sv.edit_fields(changed[0])}
    assert fields["period"]["value"] == "30" and fields["num_dev"]["value"] == "2,5"
    assert fields["period"]["label"] and fields["period"]["kind"] == ci.INT
    switches = {field["key"]: field["value"] for field in sv.edit_fields(sv.new_item("range", []))}
    assert switches["vp"] in {"0", "1"} and set(switches) >= {"vp", "tpo", "levels", "ticks_per_row", "va_percent"}
    about = sv.about("vp")
    assert set(about) == {"name", "use", "read", "limits"} and all(about.values())
    with pytest.raises(ci.IndicatorError):
        sv.about("tidak_ada")


def test_place_range_adds_moves_and_refuses():
    active = sv.default_active("donchian_breakout")
    placed = sv.place_range(active, "", T0, T0 + 5 * HOUR)
    assert len(placed) == len(active) + 1 and len(active) == 3
    fresh = placed[-1]
    assert fresh["key"] == "range" and fresh["params"]["from_ms"] == T0 and fresh["params"]["to_ms"] == T0 + 5 * HOUR
    edited = sv.with_params(placed, fresh["id"], {"va_percent": "60"})
    assert edited[-1]["params"]["va_percent"] == 60 and edited[-1]["params"]["from_ms"] == T0  # rentang tidak hilang
    moved = sv.place_range(edited, fresh["id"], T0 + HOUR, T0 + 9 * HOUR)
    assert moved[-1]["params"]["to_ms"] == T0 + 9 * HOUR and moved[-1]["params"]["va_percent"] == 60
    for start, end in ((T0, T0), (T0 + HOUR, T0), (float(T0), T0 + HOUR), (True, T0), ("a", "b")):
        with pytest.raises(ci.IndicatorError):
            sv.place_range(active, "", start, end)
    with pytest.raises(ci.IndicatorError, match="tidak terpasang"):
        sv.place_range(active, "i2", T0, T0 + HOUR)  # i2 = volume, bukan profil rentang
    full = active
    for index in range(sv.MAX_RANGES):
        full = sv.place_range(full, None, T0 + index * HOUR, T0 + (index + 2) * HOUR)
    with pytest.raises(ci.IndicatorError, match="Paling banyak"):
        sv.place_range(full, "", T0, T0 + HOUR)


# ---------------------------------------------------------------------- isi chart
def test_legend_panes_and_hidden_indicators(runs, store):
    active = sv.default_active("donchian_breakout")[:2]
    for key in ("vp", "ema", "rsi", "delta", "atr"):
        active.append(sv.new_item(key, active))
    out = view(runs, store, trade_no=3, active=active)
    payload, legend = out["payload"], out["legend"]
    assert [row["key"] for row in legend] == ["strategy", "volume", "vp", "ema", "rsi", "delta", "atr"]
    # Judul legenda = nama ditambah angka setting; keterangan panjang tinggal di `detail` (tooltip).
    assert legend[0]["title"] == "Garis strategi donchian_breakout 24 12 14 2" and legend[0]["settings"] is False
    assert legend[3]["title"] == "EMA 20" and legend[3]["settings"] is True
    assert not any(row["problem"] for row in legend)
    assert payload["options"]["volume"] and payload["options"]["delta"] and payload["options"]["vp"]
    groups = {row["group"]: row["pane"] for row in payload["overlays"]}
    assert groups[active[0]["id"]] == 0 and groups[active[3]["id"]] == 0
    assert groups[active[4]["id"]] == 2 and groups[active[6]["id"]] == 3  # panel 1 = delta
    rsi = next(row for row in payload["overlays"] if row["group"] == active[4]["id"])
    assert rsi["title"] == "RSI 14" and [level["price"] for level in rsi["levels"]]
    assert all(len(row["data"]) == 60 for row in payload["overlays"])
    assert len(payload["profiles"]) >= 2 and all(entry["show"]["vp"] for entry in payload["profiles"])

    hidden = [dict(item, visible=item["key"] not in {"rsi", "delta", "vp", "strategy"}) for item in active]
    quiet = view(runs, store, trade_no=3, active=hidden)
    quiet_groups = {row["group"]: row["pane"] for row in quiet["payload"]["overlays"]}
    assert set(quiet_groups) == {active[3]["id"], active[6]["id"]} and quiet_groups[active[6]["id"]] == 1
    assert not quiet["payload"]["options"]["delta"] and not quiet["payload"]["profiles"]
    assert [row["visible"] for row in quiet["legend"]] == [False, True, False, True, False, False, True]
    # Indikator yang disembunyikan bukan masalah, dan garis strategi yang tidak dihitung tidak membawa angka.
    assert not any(row["problem"] for row in quiet["legend"])
    assert quiet["legend"][0]["title"] == "Garis strategi donchian_breakout"
    assert quiet["payload"]["key"] != payload["key"] and quiet["payload"]["view_key"] == payload["view_key"]


def test_indicator_lines_equal_the_catalog_on_all_history_and_do_not_depend_on_the_window(runs, store, minute_bars):
    active = [sv.new_item("ema", [], {"period": "20"})]
    out = view(runs, store, trade_no=3, active=active)
    (line,) = out["payload"]["overlays"]
    frame, _ = resample_minutes(minute_bars.assign(taker_buy_base=0.5), 60)
    expected = frame["close"].ewm(span=20, adjust=False).mean()
    by_time = dict(zip(frame["open_time"] // 1000, expected, strict=True))
    for point in (line["data"][0], line["data"][-1]):
        assert point["value"] == pytest.approx(by_time[point["time"]], rel=1e-3)  # pemanasan cukup panjang
    wider = view(runs, store, trade_no=3, active=active, bars=120)["payload"]["overlays"][0]["data"]
    wide = {point["time"]: point["value"] for point in wider}
    assert all(wide[point["time"]] == pytest.approx(point["value"], rel=1e-3) for point in line["data"])


def test_strategy_lines_use_the_recorded_parameters(runs, store, minute_bars):
    active = sv.default_active("donchian_breakout")[:1]
    out = view(runs, store, trade_no=3, active=active)
    lines = out["payload"]["overlays"]
    assert [line["name"] for line in lines] == ["Masuk LONG", "Masuk SHORT", "Keluar LONG", "Keluar SHORT"]
    assert [line["dashed"] for line in lines] == [False, False, True, True]
    assert out["legend"][0]["detail"] == stv.params_text(record()["params"])
    frame, _ = resample_minutes(minute_bars, 60)
    upper = frame["high"].rolling(24).max().shift(1)
    by_time = dict(zip(frame["open_time"] // 1000, upper, strict=True))
    long_line = next(line for line in lines if line["name"].startswith("Masuk LONG"))
    point = long_line["data"][30]
    assert point["value"] == pytest.approx(by_time[point["time"]])

    root, _ = runs
    for changes, text in (
        ({"strategy": "random_entry"}, "tidak punya garis"),
        ({"strategy": "hilang"}, "tidak terdaftar"),
        ({"params": {"entry_period": [24, 48]}}, "tidak tercatat"),
    ):
        other = sv.build([record(**changes)], RUN, bars=60, active=active, runs_root=root, data_dir=store)
        assert not other["payload"]["overlays"] and text in other["legend"][0]["detail"]
        assert other["legend"][0]["problem"] is True  # tidak digambar: legenda menandainya, sebabnya di `detail`


def test_walk_forward_lines_follow_the_fold_that_owns_each_candle(tmp_path, store):
    folds = [
        {"fold": 0, "test_start": "2024-01-01 00:00", "test_end": "2024-01-07 00:00", "params": {"entry_period": 24}},
        {"fold": 1, "test_start": "2024-01-07 00:00", "test_end": "2024-01-13 00:00", "params": {"entry_period": 48}},
    ]
    rec = record(kind="walk_forward", folds=folds, params={"entry_period": [24, 48]})
    spec = STRATEGY_REGISTRY["donchian_breakout"]
    parsed = sv._fold_params(rec, spec.defaults)
    assert [params["entry_period"] for _, _, _, params in parsed] == [24, 48]
    trades = make_trades().assign(fold=[0, 0, 1, 1])
    save(tmp_path, rec, trades)
    out = sv.build(
        [rec],
        RUN,
        trade_no=3,
        bars=120,
        active=sv.default_active(rec["strategy"])[:1],
        runs_root=tmp_path,
        data_dir=store,
    )
    assert out["head"]["trade_fold"] == "1" and out["rows"][0]["fold"] == "0"
    assert "Parameter berganti" in " ".join([*out["notes"], out["legend"][0]["detail"]])
    assert len(out["payload"]["overlays"]) == 4


def test_range_profile_in_and_out_of_the_window(runs, store):
    base = view(runs, store, trade_no=3)
    first, last = base["start_ms"], base["end_ms"]
    active = sv.place_range([], "", first + 5 * HOUR, first + 16 * HOUR)
    out = view(runs, store, trade_no=3, active=active)
    (entry,) = out["payload"]["ranges"]
    assert entry["id"] == "i1" and entry["range"] is True and entry["from"] == (first + 5 * HOUR) // 1000
    assert entry["to"] == (first + 16 * HOUR) // 1000 and entry["span"] == 12 * 3600
    assert entry["show"] == {"vp": True, "tpo": False, "delta": True, "both": False, "levels": True}
    assert "fp_session" not in entry and "prints" not in entry  # footprint mati kecuali dinyalakan
    assert len(entry["prices"]) == len(entry["vp"]) == len(entry["tpo"]) and sum(entry["vp"]) == pytest.approx(12 * 60)
    assert entry["vp_val"] <= entry["vp_poc"] <= entry["vp_vah"]
    assert "WITA" in out["legend"][0]["detail"] and "terpotong" not in out["legend"][0]["detail"]

    long_range = sv.place_range([], "", first - 10 * HOUR, first + 40 * HOUR)
    cut = view(runs, store, trade_no=3, active=long_range)
    assert cut["payload"]["ranges"][0]["from"] == first // 1000
    assert "terpotong tepi layar" in cut["legend"][0]["detail"] and "gabungan 2 potong" in cut["legend"][0]["detail"]

    away = sv.place_range([], "", last + 30 * HOUR, last + 40 * HOUR)
    gone = view(runs, store, trade_no=3, active=away)
    assert gone["payload"]["ranges"] == [] and "di luar layar" in gone["legend"][0]["detail"]

    hidden = [dict(active[0], visible=False)]
    assert view(runs, store, trade_no=3, active=hidden)["payload"]["ranges"] == []

    tiny = sv.with_params(active, "i1", {"ticks_per_row": "10"})
    tiny[0]["params"]["ticks_per_row"] = 1  # di bawah batas mesin: pesannya sampai ke legenda, chart tetap jalan
    refused = view(runs, store, trade_no=3, active=tiny)
    assert refused["payload"]["ranges"][0].get("empty") is True and refused["legend"][0]["detail"]
    assert refused["payload"]["ranges"][0]["reason"] == refused["legend"][0]["detail"]  # sebabnya ikut ke chart


def test_range_profile_enlarges_ticks_instead_of_refusing(runs, store):
    base = view(runs, store, trade_no=3)
    first = base["start_ms"]
    narrow = sv.with_params(sv.place_range([], "", first + 5 * HOUR, first + 7 * HOUR), "i1", {"ticks_per_row": "10"})
    plain = view(runs, store, trade_no=3, active=narrow)
    assert plain["payload"]["ranges"][0]["row_size"] == 1 and "dipakai" not in plain["legend"][0]["detail"]

    # 36 jam dengan baris setinggi 1 USDT menjadi lebih dari 800 baris: dulu ditolak, sekarang barisnya ditebalkan.
    wide = sv.with_params(sv.place_range([], "", first + 5 * HOUR, first + 40 * HOUR), "i1", {"ticks_per_row": "10"})
    out = view(runs, store, trade_no=3, active=wide)
    (entry,) = out["payload"]["ranges"]
    assert "prices" in entry and not entry.get("empty")
    assert entry["row_size"] > 1 and len(entry["prices"]) <= lp.MAX_ROWS_PER_DAY + 1
    assert (entry["prices"][-1] - entry["prices"][0]) > lp.MAX_ROWS_PER_DAY  # memang tidak muat dengan baris 1 USDT
    assert sum(entry["vp"]) == pytest.approx(36 * 60, rel=1e-4)  # volumenya utuh, hanya barisnya lebih tebal
    assert f"dipakai {entry['row_size'] * 10} tick per baris (diminta 10" in out["legend"][0]["detail"]


def test_range_footprints_segment_and_session(runs, store):
    base = view(runs, store, trade_no=3)
    first = base["start_ms"]
    placed = sv.place_range([], "", first + 5 * HOUR, first + 16 * HOUR)
    active = sv.with_params(
        placed,
        "i1",
        {"ticks_per_row": "10", "fp_segment": "1", "fp_session": "1", "fp_ticks": "50", "fp_session_ticks": "100"},
    )
    out = view(runs, store, trade_no=3, active=active)
    (entry,) = out["payload"]["ranges"]
    candles = {row["time"]: row for row in out["payload"]["candles"]}

    prints = entry["prints"]
    assert [row["time"] for row in prints] == [(first + hour * HOUR) // 1000 for hour in range(5, 17)]
    for row in prints:
        candle = candles[row["time"]]
        assert row["row_size"] == 5 and len(row["prices"]) == len(row["buy"]) == len(row["sell"])
        assert sum(row["buy"]) + sum(row["sell"]) == pytest.approx(candle["volume"], rel=1e-6)
        assert row["prices"][-1] >= candle["high"] and row["prices"][0] - row["row_size"] < candle["low"]
        assert row["delta"] == pytest.approx(sum(row["buy"]) - sum(row["sell"]), abs=1e-4)
        assert row["poc"] in row["prices"]
    assert "footprint segment 12 candle" in out["legend"][0]["detail"]

    session = entry["fp_session"]
    assert session["row_size"] == 10 and session["prices"] == sorted(session["prices"])
    assert session["ticks"] == 100  # dipakai chart untuk menyarankan tick bila barisnya terlalu tipis
    assert sum(session["buy"]) + sum(session["sell"]) == pytest.approx(sum(entry["vp"]), rel=1e-6)
    assert sum(session["buy"]) == pytest.approx(sum(sum(row["buy"]) for row in prints), rel=1e-6)
    assert all(0 <= index < len(session["prices"]) for index in session["buy_marks"] + session["sell_marks"])

    same = sv.with_params(active, "i1", {"fp_session": "1", "fp_session_ticks": "10", "ticks_per_row": "10"})
    shared = view(runs, store, trade_no=3, active=same)["payload"]["ranges"][0]
    assert shared["fp_session"]["prices"] == shared["prices"] and shared["fp_session"]["buy"] == shared["vp_bull"]
    assert "prints" not in shared  # fp_segment kembali ke bawaan (mati)

    strict = sv.with_params(active, "i1", {"fp_session": "1", "fp_session_ticks": "100", "imb_pct": "100"})
    loose = sv.with_params(active, "i1", {"fp_session": "1", "fp_session_ticks": "100", "imb_pct": "10000"})
    marks = [
        len(view(runs, store, trade_no=3, active=items)["payload"]["ranges"][0]["fp_session"]["buy_marks"])
        for items in (strict, loose)
    ]
    assert marks[0] >= marks[1]  # ambang makin tinggi, tanda imbalance tidak bertambah

    old = [dict(placed[0], params={key: placed[0]["params"][key] for key in ("from_ms", "to_ms", "ticks_per_row")})]
    old[0]["params"].update(va_percent=70, vp=True, tpo=False, levels=True)  # rentang dari versi sebelum footprint
    assert view(runs, store, trade_no=3, active=old)["payload"]["ranges"][0]["show"]["delta"] is True


def test_range_footprint_segment_refuses_too_many_candles(runs, store, monkeypatch):
    base = view(runs, store, trade_no=3)
    first = base["start_ms"]
    active = sv.with_params(sv.place_range([], "", first + 5 * HOUR, first + 16 * HOUR), "i1", {"fp_segment": "1"})
    monkeypatch.setattr(lp, "MAX_FOOTPRINT_CANDLES", 5)
    out = view(runs, store, trade_no=3, active=active)
    (entry,) = out["payload"]["ranges"]
    assert entry["prints"] == [] and "prices" in entry  # profilnya tetap digambar
    assert (
        "footprint segment tidak digambar" in out["legend"][0]["detail"] and "12 candle" in out["legend"][0]["detail"]
    )


def test_edit_fields_carry_group_headings():
    fields = sv.edit_fields(sv.new_item("range", []))
    heads = [(field["key"], field["head"]) for field in fields if field["head"]]
    assert heads == [("ticks_per_row", "Profil"), ("fp_segment", "Footprint"), ("trades", "Sumber volume")]
    session = [(field["key"], field["head"]) for field in sv.edit_fields(sv.new_item("session", [])) if field["head"]]
    assert session == [*heads, ("dev_vp", "Garis developing dan median"), ("gap", "Tata letak")]
    assert [field["key"] for field in fields][:6] == ["ticks_per_row", "va_percent", "vp", "delta", "tpo", "levels"]
    assert all(field["head"] == "" for field in sv.edit_fields(sv.new_item("bollinger", [])))


def test_daily_profiles_merge_when_vp_and_tpo_share_settings(runs, store):
    both = [sv.new_item("vp", []), sv.new_item("tpo", [{"id": "i1"}])]
    same = view(runs, store, trade_no=3, active=both)["payload"]
    days = {entry["from"] for entry in same["profiles"]}
    assert len(same["profiles"]) == len(days) and all(entry["show"]["both"] for entry in same["profiles"])
    assert same["options"]["vp"] and same["options"]["tpo"]
    split = sv.with_params(both, "i2", {"va_percent": "60"})
    apart = view(runs, store, trade_no=3, active=split)["payload"]
    assert len(apart["profiles"]) == 2 * len(days)
    only_tpo = view(runs, store, trade_no=3, active=both[1:])["payload"]
    assert only_tpo["options"]["tpo"] and not only_tpo["options"]["vp"]
    broken = [dict(both[0], params={**both[0]["params"], "ticks_per_row": 1})]
    out = view(runs, store, trade_no=3, active=broken)
    assert not out["payload"]["profiles"] and any("Profil harian tidak digambar" in note for note in out["notes"])


def test_caches_are_bounded_and_cleared(runs, store):
    view(runs, store, trade_no=1)
    view(runs, store, trade_no=4)
    assert sv._RUNS and sv._MINUTES and len(sv._MINUTES) <= sv._MINUTES_MAX
    sv.clear_cache()
    assert not sv._RUNS and not sv._MINUTES
    assert "bukan pengujian" in sv.NOT_A_TEST.lower() and "aggTrades" in sv.NO_FOOTPRINT


# ---------------------------------------------------------------------- skrip kit indikator
def test_scripts_send_styled_plots_and_drawings(runs, store, minute_bars):
    import json

    from numora_quant._quant_core_calculation._1_data_n_research.features.kit import run as run_script

    active = [
        sv.new_item("skrip_contoh_kotak_hari", []),
    ]
    active.append(sv.new_item("skrip_contoh_macd", active))
    active.append(sv.new_item("skrip_contoh_rsi", active, {"period": "7"}))
    active.append(sv.new_item("skrip_contoh_zigzag", active, {"bars": "2"}))
    out = view(runs, store, active=active)
    payload = out["payload"]
    json.dumps(payload)
    by_group = {}
    for line in payload["overlays"]:
        by_group.setdefault(line["group"], []).append(line)
    assert [line["style"] for line in by_group["i1"]] == ["stepline"] and by_group["i1"][0]["pane"] == 0
    macd = by_group["i2"]
    assert [(line["name"], line["style"], line["pane"]) for line in macd] == [
        ("Histogram", "columns", 1),
        ("MACD", "line", 1),
        ("Sinyal", "line", 1),
    ]
    assert macd[0]["title"] == "Contoh: MACD 12 26 9" and macd[1]["title"] == ""
    assert all("color" in point for point in macd[0]["data"] if "value" in point)  # batang diwarnai per candle
    assert by_group["i3"][0]["pane"] == 2 and "i4" not in by_group  # zigzag hanya objek gambar

    layers = {(layer["group"], layer["pane"]): layer for layer in payload["drawings"]}
    assert set(layers) == {("i1", 0), ("i2", 1), ("i3", 2), ("i4", 0)}
    assert layers[("i2", 1)]["anchor"] == "i2-0" and layers[("i3", 2)]["anchor"] == "i3-0"
    assert layers[("i1", 0)]["boxes"] and layers[("i1", 0)]["lines"] and layers[("i1", 0)]["labels"]
    assert len(layers[("i3", 2)]["hlines"]) == 3 and layers[("i3", 2)]["fills"][0]["band"] == [30.0, 70.0]
    assert len(layers[("i4", 0)]["polylines"]) == 1
    first, last = payload["candles"][0]["time"], payload["candles"][-1]["time"]
    assert all(first <= item["time"] <= last for item in layers[("i1", 0)]["bgcolors"])

    # Nilai plot = skrip dijalankan pada seluruh riwayat (bukan hanya jendela layar).
    frame, _ = resample_minutes(minute_bars, 60)
    whole = run_script("contoh_rsi", frame, {"period": 7}).frame()["RSI"]
    by_time = dict(zip((frame["open_time"] // 1000).tolist(), whole.tolist(), strict=True))
    points = by_group["i3"][0]["data"]
    assert sum("value" in point for point in points) >= 40
    for point in points:
        if "value" in point:
            assert point["value"] == pytest.approx(by_time[point["time"]], abs=1e-3)
        else:
            assert np.isnan(by_time[point["time"]])

    legend = {row["id"]: row for row in out["legend"]}
    assert legend["i1"]["title"] == "Contoh: kotak hari" and "boxes" in legend["i1"]["detail"]
    assert legend["i3"]["title"] == "Contoh: RSI berpita 7 70 30" and legend["i3"]["settings"]
    assert [field["key"] for field in sv.edit_fields(active[2])] == ["period", "upper", "lower"]
    assert sv.about("skrip_contoh_rsi")["limits"]

    hidden = [dict(item, visible=False) for item in active]
    quiet = view(runs, store, active=hidden)["payload"]
    assert quiet["overlays"] == [] and quiet["drawings"] == []


def test_a_broken_script_says_why_and_the_chart_survives(runs, store):
    from numora_quant._quant_core_calculation._1_data_n_research.features.kit import SCRIPTS, indicator

    before = dict(SCRIPTS)
    try:
        indicator("Uji rusak", use="a", read="b", limits="c", key="uji_rusak")(lambda s: s.plot(s.bars["tidak_ada"]))
        indicator("Uji gaya", use="a", read="b", limits="c", key="uji_gaya")(lambda s: s.plot(s.close, style="x"))
        active = [sv.new_item("skrip_uji_rusak", [])]
        active.append(sv.new_item("skrip_uji_gaya", active))
        active.append(sv.new_item("ema", active))
        out = view(runs, store, active=active)
        legend = {row["id"]: row["detail"] for row in out["legend"]}
        assert legend["i1"].startswith("tidak bisa dihitung: KeyError") and "tidak_ada" in legend["i1"]
        assert "ScriptError" in legend["i2"] and "stepline" in legend["i2"]  # pesan menyebut pilihan yang sah
        assert [row["problem"] for row in out["legend"]] == [True, True, False]
        assert {line["group"] for line in out["payload"]["overlays"]} == {"i3"} and out["payload"]["drawings"] == []
    finally:
        SCRIPTS.clear()
        SCRIPTS.update(before)
        for key in ("skrip_uji_rusak", "skrip_uji_gaya"):
            ci.CATALOG.pop(key, None)


# ---------------------------------------------------------------------- navigator tanggal
def test_days_window_spans_first_to_last_picked_day():
    one = sv.days_window(["2024-01-05T08:00:00+08:00"])  # awal session WITA = 00.00 UTC
    assert one == (T0 + 4 * DAY, T0 + 5 * DAY)
    assert sv.days_window(["2024-01-05"]) == one  # tanpa zona waktu: hari mulai 08.00 WITA
    assert sv.days_window(["2024-01-05T00:00:00+00:00"]) == one
    # urutan klik bebas, tanggal tidak berurutan menjadi satu rentang
    assert sv.days_window(["2024-01-09T08:00:00+08:00", "2024-01-05T08:00:00+08:00"]) == (T0 + 4 * DAY, T0 + 9 * DAY)
    with pytest.raises(sv.SimError, match="Belum ada tanggal"):
        sv.days_window([])
    with pytest.raises(sv.SimError, match="tidak dikenal"):
        sv.days_window(["kemarin"])


def test_date_window_shows_that_day_and_picks_its_first_trade(runs, store):
    window = sv.days_window(["2024-01-05"])
    out = view(runs, store, trade_no=4, window=window)
    times = [row["time"] * 1000 for row in out["payload"]["candles"]]
    assert times == [T0 + 4 * DAY + hour * HOUR for hour in range(24)]  # tepat satu session, tidak lebih
    assert out["trade_no"] == 2 and out["payload"]["focus"] == 2  # trade jam ke-100 ada di hari itu
    assert out["bars"] == 24 and out["head"]["candles"] == "24"
    assert out["head"]["window"] == "2024-01-05 08:00 sampai 2024-01-06 08:00 WITA"
    assert [row["no"] for row in out["rows"]] == ["2"]
    assert any("navigator tanggal" in note for note in out["notes"])
    assert not any("Tidak ada trade" in note for note in out["notes"])
    # jumlah candle isian tidak dipakai di mode tanggal
    assert view(runs, store, bars=sv.MAX_BARS, window=window)["payload"]["candles"] == out["payload"]["candles"]

    several = view(runs, store, window=sv.days_window(["2024-01-07", "2024-01-05"]))
    assert len(several["payload"]["candles"]) == 72 and several["trade_no"] == 2


def test_date_window_without_trades_keeps_the_trade_card_and_says_so(runs, store):
    out = view(runs, store, trade_no=3, window=sv.days_window(["2024-01-01"]))
    assert out["trade_no"] == 3 and out["rows"] == []
    assert any("Tidak ada trade di tanggal itu" in note and "#3" in note for note in out["notes"])


def test_date_window_is_clipped_to_the_record_and_to_the_screen_limit(runs, store, monkeypatch):
    with pytest.raises(sv.SimError, match="di luar data catatan"):
        view(runs, store, window=sv.days_window(["2025-03-01"]))
    with pytest.raises(sv.SimError, match="di luar data catatan"):
        view(runs, store, window=sv.days_window(["2023-12-25"]))
    for bad in ((1,), ("a", "b"), None.__class__):
        with pytest.raises(sv.SimError, match="Jendela tanggal"):
            view(runs, store, window=bad)
    edge = view(runs, store, window=(T0 - 2 * DAY, T0 + DAY))  # sebagian di luar: dipotong ke awal data
    assert edge["payload"]["candles"][0]["time"] * 1000 == T0 and len(edge["payload"]["candles"]) == 24

    monkeypatch.setattr(sv, "MAX_BARS", 60)
    cut = view(runs, store, window=sv.days_window(["2024-01-05", "2024-01-07"]))  # 72 candle diminta
    assert len(cut["payload"]["candles"]) == 60
    assert cut["payload"]["candles"][0]["time"] * 1000 == T0 + 4 * DAY  # yang dibuang adalah ujung belakang
    assert any("dipotong menjadi 60 candle" in note for note in cut["notes"])


def test_date_window_never_enters_the_holdout():
    span = sv._span(record(data_end="2026-12-01 00:00"))  # catatan berakhir di dalam holdout: dipotong di awalnya
    day = PROJECT_HOLDOUT.start_ms
    for window in ((day, day + DAY), (day + 30 * DAY, day + 31 * DAY)):
        with pytest.raises(sv.SimError, match="di luar data catatan"):
            sv._date_window(window, HOUR, span)
    # jendela yang melewati batas dipotong tepat di awal holdout
    assert sv._date_window((day - DAY, day + DAY), HOUR, span) == (day - DAY, day, False)


# ---------------------------------------------------------------------- timeframe bebas (menit)
def test_free_timeframe_draws_candles_resampled_from_the_one_minute_store(runs, store, minute_bars):
    base = view(runs, store, trade_no=3)
    same = view(runs, store, trade_no=3, timeframe=60)
    assert same["payload"] == base["payload"] and same["head"] == base["head"]  # 60 = timeframe catatan
    assert base["timeframe"] == base["own_timeframe"] == 60 and base["bars_limit"] == sv.MAX_BARS
    assert not any("timeframe" in note for note in base["notes"])

    frame = minute_bars.assign(taker_buy_base=0.5)
    for minutes in (15, 45, 7, 1):
        out = view(runs, store, trade_no=3, timeframe=minutes)
        payload, candles = out["payload"], out["payload"]["candles"]
        assert out["tf_ms"] == minutes * MINUTE and out["timeframe"] == minutes and out["own_timeframe"] == 60
        assert payload["chart_seconds"] == minutes * 60 and len(candles) == 60
        assert set(np.diff([candle["time"] for candle in candles]).tolist()) == {minutes * 60}
        expected, _ = resample_minutes(frame, minutes)
        by_time = expected.set_index("open_time")
        for candle in (candles[0], candles[-1]):
            row = by_time.loc[candle["time"] * 1000]
            assert (candle["open"], candle["high"], candle["low"], candle["close"], candle["volume"]) == pytest.approx(
                (row["open"], row["high"], row["low"], row["close"], float(minutes))
            )
        assert out["head"]["timeframe"] == f"{minutes} menit (catatan 60 menit)"
        assert any(f"timeframe {minutes} menit" in note and "Trade arsip tetap" in note for note in out["notes"])
        assert payload["view_key"] != base["payload"]["view_key"] and payload["key"] != base["payload"]["key"]
        assert out["total"] == len(PLAN) and out["trade_no"] == 3  # trade arsip tidak berubah


def test_trades_sit_on_the_chart_candle_that_holds_their_time(runs, store):
    quarter = 15 * MINUTE
    trades = make_trades()
    trades.loc[0, "entry_time"] = T0 + 30 * HOUR + 20 * MINUTE  # masuk di tengah jam: candle 15 menit yang memuatnya
    root = runs[0].parent / "runs_quarter"
    rec = save(root, record(), trades)
    out = sv.build([rec], RUN, trade_no=1, bars=60, timeframe=15, runs_root=root, data_dir=store)
    box = next(row for row in out["payload"]["trades"] if row["no"] == 1)
    assert box["from"] * 1000 == T0 + 30 * HOUR + 15 * MINUTE
    assert box["to"] * 1000 == (T0 + 34 * HOUR + HOUR - 1) // quarter * quarter
    assert not box["open_left"] and not box["open_right"]


def test_screen_limit_follows_the_timeframe(runs, store, monkeypatch):
    assert [sv.bars_limit(minutes) for minutes in (1, 15, 60, 61, 240, 1440)] == [2000, 2000, 2000, 1967, 500, 83]
    monkeypatch.setattr(sv, "MAX_SPAN_MINUTES", 55 * 120)
    assert sv.bars_limit(120) == 55 and sv.bars_limit(1440) == sv.MIN_BARS  # tidak pernah di bawah batas bawah
    out = view(runs, store, trade_no=3, bars=80, timeframe=120)
    assert out["bars"] == 55 == out["bars_limit"] and len(out["payload"]["candles"]) == 55
    assert any("dikecilkan dari 80 menjadi 55" in note for note in out["notes"])
    ok = view(runs, store, trade_no=3, bars=55, timeframe=120)
    assert not any("dikecilkan" in note for note in ok["notes"])
    cut = view(runs, store, timeframe=120, window=sv.days_window(["2024-01-03", "2024-01-09"]))  # 84 candle diminta
    assert len(cut["payload"]["candles"]) == 55 and any("dipotong menjadi 55 candle" in note for note in cut["notes"])


def test_strategy_lines_keep_the_record_timeframe_and_are_spread_over_smaller_candles(runs, store):
    active = sv.default_active("donchian_breakout")[:1]
    screen = (T0 + 96 * HOUR, T0 + 156 * HOUR)  # layar yang sama untuk dua timeframe: 60 jam
    hourly = view(runs, store, active=active, window=screen)
    lines = {line["name"]: {p["time"]: p.get("value") for p in line["data"]} for line in hourly["payload"]["overlays"]}

    out = view(runs, store, active=active, timeframe=15, window=screen)
    assert out["legend"][0]["detail"].startswith("dihitung di timeframe catatan (60 menit) · ")
    spread = out["payload"]["overlays"]
    assert [line["name"] for line in spread] == list(lines)
    for line in spread:
        assert len(line["data"]) == 240
        for point in line["data"]:  # tiap candle 15 menit memakai nilai candle 60 menit yang memuatnya
            assert point.get("value") == lines[line["name"]][point["time"] // 3600 * 3600]
    assert any("value" in point for point in spread[0]["data"])

    # Layar yang berakhir di tengah jam: jam yang belum selesai di tepi layar tidak punya nilai (tidak melihat
    # candle sesudah layar).
    half = view(runs, store, active=active, timeframe=15, window=(T0 + 96 * HOUR, T0 + 100 * HOUR + 30 * MINUTE))
    tail = half["payload"]["overlays"][0]["data"]
    assert len(tail) == 18 and all("value" in point for point in tail[:16])
    assert all("value" not in point for point in tail[16:])

    for minutes in (45, 7, 120):  # tidak membagi habis 60: tidak digambar, sebabnya ditulis
        other = view(runs, store, trade_no=3, active=active, timeframe=minutes, bars=50)
        assert other["payload"]["overlays"] == [] and "tidak membagi habis" in other["legend"][0]["detail"]
        assert "mis. 5, 15, 30" in other["legend"][0]["detail"]
    assert sv._divisor_hint(1) == "1" and sv._divisor_hint(240) == "30, 60, 120"


def test_indicators_are_computed_on_the_chart_timeframe(runs, store, minute_bars):
    active = [sv.new_item("ema", [], {"period": "20"})]
    out = view(runs, store, trade_no=3, active=active, timeframe=15)
    (line,) = out["payload"]["overlays"]
    frame, _ = resample_minutes(minute_bars.assign(taker_buy_base=0.5), 15)
    expected = frame["close"].ewm(span=20, adjust=False).mean()
    by_time = dict(zip(frame["open_time"] // 1000, expected, strict=True))
    for point in (line["data"][0], line["data"][-1]):
        assert point["value"] == pytest.approx(by_time[point["time"]], rel=1e-3)


# ---------------------------------------------------------------------- profil session (tata letak Research)
def test_session_profiles_cover_every_day_on_screen_without_reading_past_it(runs, store):
    active = [sv.new_item("session", [])]
    out = view(runs, store, trade_no=3, active=active)
    payload = out["payload"]
    times = [candle["time"] * 1000 for candle in payload["candles"]]
    days = sorted({time // DAY * DAY for time in times})
    entries = payload["ranges"]
    assert len(entries) == len(days) >= 3 and out["legend"][0]["detail"].startswith(f"{len(days)} session")
    assert out["legend"][0]["title"].startswith("Profil session") and out["legend"][0]["settings"] is True
    assert payload["profiles"] == []  # profil harian lama tidak ikut terpasang
    for day, entry in zip(days, entries, strict=True):
        inside = [time for time in times if day <= time < day + DAY]
        assert entry["fixed"] is True and entry["range"] is True and entry["id"] == f"i1@{day // 1000}"
        assert (entry["from"] * 1000, entry["to"] * 1000) == (inside[0], inside[-1])
        assert entry["show"] == {"vp": True, "tpo": False, "delta": True, "both": False, "levels": True}
        assert len(entry["prices"]) == len(entry["vp"]) and entry["vp_val"] <= entry["vp_poc"] <= entry["vp_vah"]
    # Session pertama dan tengah dihitung satu hari penuh (sebagian candle-nya di kiri layar, itu masa lalu).
    assert sum(entries[0]["vp"]) == pytest.approx(1440) and sum(entries[1]["vp"]) == pytest.approx(1440)
    # Session di tepi kanan layar berhenti di candle terakhir yang terlihat: tidak ada menit sesudah layar.
    seen = (times[-1] + HOUR - days[-1]) // MINUTE
    assert 0 < seen < 1440 and sum(entries[-1]["vp"]) == pytest.approx(seen)

    # Satu session penuh = profil rentang yang diseret tepat di hari itu.
    dragged = sv.place_range([], "", days[1], days[1] + 23 * HOUR)
    (same,) = view(runs, store, trade_no=3, active=dragged)["payload"]["ranges"]
    for name in ("prices", "vp", "tpo", "vp_poc", "vp_vah", "vp_val", "vp_bull", "vp_bear"):
        assert entries[1][name] == same[name], name
    assert "fixed" not in same

    # Timeframe chart tidak mengubah hitungannya: profil selalu dari candle 1 menit.
    fine = view(runs, store, active=active, timeframe=15, window=(days[1], days[1] + DAY))["payload"]["ranges"]
    assert len(fine) == 1 and fine[0]["vp"] == entries[1]["vp"] and fine[0]["span"] == 24 * 3600

    hidden = [dict(active[0], visible=False)]
    assert view(runs, store, trade_no=3, active=hidden)["payload"]["ranges"] == []
    with pytest.raises(ci.IndicatorError, match="sudah terpasang"):
        sv.new_item("session", active)


def test_session_profiles_with_tpo_footprints_and_a_dragged_range(runs, store, monkeypatch):
    active = [sv.new_item("session", [], {"tpo": "1", "fp_segment": "1", "fp_session": "1"})]
    base = view(runs, store, trade_no=3, active=active)
    first = base["start_ms"]
    active = sv.place_range(active, "", first + 5 * HOUR, first + 16 * HOUR)
    out = view(runs, store, trade_no=3, active=active)
    fixed = [entry for entry in out["payload"]["ranges"] if entry.get("fixed")]
    loose = [entry for entry in out["payload"]["ranges"] if not entry.get("fixed")]
    assert len(loose) == 1 and loose[0]["id"] == "i2" and len(fixed) >= 3
    assert all(entry["show"]["tpo"] and entry["show"]["both"] for entry in fixed)
    assert all(entry["fp_session"]["prices"] and entry["prints"] for entry in fixed)
    printed = sum(len(entry["prints"]) for entry in fixed)
    detail = out["legend"][0]["detail"]
    assert printed == 60 and f"footprint segment {printed} candle" in detail and detail.count("footprint segment") == 1

    monkeypatch.setattr(lp, "MAX_DAYS", 2)
    few = view(runs, store, trade_no=3, active=active[:1])
    assert len(few["payload"]["ranges"]) == 2 and "hanya 2 session terakhir" in few["legend"][0]["detail"]
    assert few["payload"]["ranges"][-1]["to"] == out["payload"]["candles"][-1]["time"]

    bad = [dict(active[0], params={**active[0]["params"], "ticks_per_row": 0})]  # di bawah batas mesin
    refused = view(runs, store, trade_no=3, active=bad)
    assert refused["payload"]["ranges"] == [] and refused["legend"][0]["detail"].startswith("tidak digambar")


def test_session_tpo_with_its_own_tick_is_drawn_as_a_second_profile(runs, store):
    same = [sv.new_item("session", [], {"tpo": "1"})]  # tick TPO = tick Volume Profile: satu isi per session
    joined = view(runs, store, trade_no=3, active=same)
    count = len(joined["payload"]["ranges"])
    assert count >= 3 and all(entry["id"].startswith("i1@") for entry in joined["payload"]["ranges"])
    assert all(entry["show"]["tpo"] and entry["show"]["both"] for entry in joined["payload"]["ranges"])

    own = [sv.new_item("session", [], {"tpo": "1", "tpo_ticks": "50"})]
    out = view(runs, store, trade_no=3, active=own)
    entries = out["payload"]["ranges"]
    main = [entry for entry in entries if entry["id"].startswith("i1@")]
    tpo = [entry for entry in entries if entry["id"].startswith("i1t@")]
    assert len(main) == len(tpo) == count and len(entries) == 2 * count
    assert out["legend"][0]["detail"].startswith(f"{count} session")  # dihitung per session, bukan per isi
    for volume, letters in zip(main, tpo, strict=True):
        assert volume["id"].split("@")[1] == letters["id"].split("@")[1]
        assert (volume["from"], volume["to"]) == (letters["from"], letters["to"])
        assert volume["show"]["vp"] and not volume["show"]["tpo"] and not volume["show"]["both"]
        assert letters["show"] == {"vp": False, "tpo": True, "delta": False, "both": True, "levels": True}
        assert len(letters["prices"]) > len(volume["prices"])  # tick lebih kecil = baris lebih banyak
        assert sum(volume["vp"]) == pytest.approx(sum(joined["payload"]["ranges"][main.index(volume)]["vp"]))

    alone = [sv.new_item("session", [], {"tpo": "1", "tpo_ticks": "50", "vp": "0", "delta": "0"})]
    only = view(runs, store, trade_no=3, active=alone)["payload"]["ranges"]
    assert len(only) == count and all(entry["id"].startswith("i1t@") for entry in only)
    assert all(entry["show"]["tpo"] and not entry["show"]["both"] for entry in only)

    off = [sv.new_item("session", [], {"tpo_ticks": "50"})]  # TPO mati: tick-nya tidak berpengaruh
    assert len(view(runs, store, trade_no=3, active=off)["payload"]["ranges"]) == count


def test_cvd_is_drawn_in_its_own_pane(runs, store):
    active = [sv.new_item("cvd", [])]
    out = view(runs, store, trade_no=3, active=active)
    (line,) = [row for row in out["payload"]["overlays"] if row["group"] == active[0]["id"]]
    assert line["pane"] >= 1 and len(line["data"]) == 60 and out["legend"][0]["title"].startswith("CVD")
    # CVD digambar sebagai candle (seperti tab Research), bukan garis: tiap titik punya buka, tinggi, rendah, tutup.
    assert line["style"] == "candle" and line["name"] == "CVD"
    assert all(
        row["low"] <= min(row["open"], row["close"]) <= max(row["open"], row["close"]) <= row["high"]
        for row in line["data"]
    )
    # Buka candle = tutup candle sebelumnya selama masih di session yang sama (CVD bawaan mulai nol tiap session).
    pairs = [
        (a, b)
        for a, b in zip(line["data"], line["data"][1:], strict=False)
        if a["time"] // 86_400 == b["time"] // 86_400
    ]
    assert pairs and all(b["open"] == pytest.approx(a["close"], abs=1e-4) for a, b in pairs)
    with pytest.raises(ci.IndicatorError, match="sudah terpasang"):
        sv.new_item("cvd", active)


# ---------------------------------------------------------------------- data transaksi, developing, zona imbalance
BUY_SHARE = 0.75  # bagian volume tiap menit yang dibuat sebagai pembeli agresif di data transaksi buatan
TRADE_DAY = T0 + DAY  # satu-satunya session yang punya berkas aggTrades di `traded_store`


@pytest.fixture(scope="module")
def traded_store(tmp_path_factory, minute_bars):
    """Store candle 1 menit ditambah berkas aggTrades untuk satu session saja (`TRADE_DAY`)."""
    root = tmp_path_factory.mktemp("traded_store")
    write_klines(root, rows_to_frame(raw_klines(minute_bars)), "BTCUSDT", "1m")
    day = minute_bars[(minute_bars["open_time"] >= TRADE_DAY) & (minute_bars["open_time"] < TRADE_DAY + DAY)]
    frame = pd.DataFrame(
        {
            "transact_time": np.repeat(day["open_time"].to_numpy(), 2) + np.tile([1_000, 2_000], len(day)),
            "price": np.column_stack([day["high"], day["low"]]).ravel(),  # beli agresif di high, jual agresif di low
            "quantity": np.tile([BUY_SHARE, 1 - BUY_SHARE], len(day)) * np.repeat(day["volume"].to_numpy(), 2),
            "is_buyer_maker": np.tile(["false", "true"], len(day)),
        }
    )
    path = ts.day_path(root, "BTCUSDT", "futures", TRADE_DAY)
    path.parent.mkdir(parents=True)
    frame.to_parquet(path, index=False)
    return root


def test_session_volume_comes_from_trades_only_where_the_day_file_exists(runs, store, traded_store):
    window = (TRADE_DAY, TRADE_DAY + 2 * DAY)
    active = [sv.new_item("session", [], {"fp_segment": "1", "fp_session": "1"})]
    out = view(runs, traded_store, active=active, timeframe=60, window=window)
    with_file, without = out["payload"]["ranges"]
    assert (with_file["source"], without["source"]) == (lp.SOURCE_TRADES, lp.SOURCE_CANDLE)
    assert with_file["sources"] == [lp.SOURCE_TRADES] and without["sources"] == [lp.SOURCE_CANDLE]
    assert sum(with_file["vp"]) == pytest.approx(1440) and sum(without["vp"]) == pytest.approx(1440)
    assert sum(with_file["vp_bull"]) == pytest.approx(BUY_SHARE * 1440)  # pembeli agresif, bukan arah candle
    assert sum(without["vp_bull"]) != pytest.approx(BUY_SHARE * 1440)
    assert sum(with_file["fp_session"]["buy"]) == pytest.approx(BUY_SHARE * 1440)
    assert len(with_file["prints"]) == 24 and all("source" not in row for row in with_file["prints"])
    assert all(sum(row["buy"]) == pytest.approx(BUY_SHARE * 60) for row in with_file["prints"])
    assert any(sum(row["buy"]) != pytest.approx(BUY_SHARE * 60) for row in without["prints"])
    detail = out["legend"][0]["detail"]
    assert "sumber volume: transaksi (aggTrades) untuk 1 session, candle 1 menit untuk session lain" in detail

    one = view(runs, traded_store, active=active, timeframe=60, window=(TRADE_DAY, TRADE_DAY + DAY))
    assert "sumber volume: transaksi (aggTrades): Bull dan Bear = sisi agresor" in one["legend"][0]["detail"]

    # Saklar dimatikan: semuanya kembali dari candle 1 menit, sama persis dengan store tanpa berkas transaksi.
    off = [dict(active[0], params={**active[0]["params"], "trades": False})]
    plain = view(runs, traded_store, active=off, timeframe=60, window=window)
    assert "candle 1 menit: Bull dan Bear = arah candle (data transaksi dimatikan)" in plain["legend"][0]["detail"]
    bare = view(runs, store, active=active, timeframe=60, window=window)
    assert "(berkas aggTrades tidak ada untuk tanggal ini)" in bare["legend"][0]["detail"]
    for left, right in zip(plain["payload"]["ranges"], bare["payload"]["ranges"], strict=True):
        assert left == right

    # Profil rentang yang diseret memakai aturan yang sama dan menulis sumbernya.
    dragged = sv.place_range([], "", TRADE_DAY + 2 * HOUR, TRADE_DAY + 9 * HOUR)
    drawn = view(runs, traded_store, active=dragged, timeframe=60, window=window)
    assert drawn["payload"]["ranges"][0]["source"] == lp.SOURCE_TRADES
    assert sum(drawn["payload"]["ranges"][0]["vp_bull"]) == pytest.approx(BUY_SHARE * 8 * 60)
    assert "sumber volume: transaksi (aggTrades)" in drawn["legend"][0]["detail"]
    across = sv.place_range([], "", TRADE_DAY + 20 * HOUR, TRADE_DAY + 30 * HOUR)  # melewati hari tanpa berkas
    mixed = view(runs, traded_store, active=across, timeframe=60, window=window)
    assert mixed["payload"]["ranges"][0]["source"] == lp.SOURCE_CANDLE


def test_session_developing_lines_median_and_zones(runs, store, minute_bars):
    day = T0 + 2 * DAY
    switches = {"dev_vp": "1", "dev_tpo": "1", "median": "1", "dev_median": "1", "imb_zone": "1"}
    quiet = view(runs, store, active=[sv.new_item("session", [])], timeframe=60, window=(day, day + DAY))
    assert not {"dev", "median", "zones", "zone_size"} & set(quiet["payload"]["ranges"][0])

    active = [sv.new_item("session", [], switches)]
    out = view(runs, store, active=active, timeframe=60, window=(day, day + DAY))
    (entry,) = out["payload"]["ranges"]
    times = [candle["time"] for candle in out["payload"]["candles"]]
    dev = entry["dev"]
    names = {"vp_poc", "vp_vah", "vp_val", "tpo_poc", "tpo_vah", "tpo_val", "tpo_median"}
    assert set(dev) == {"times", *names} and dev["times"] == times and len(times) == 24
    assert all(len(dev[name]) == 24 and None not in dev[name] for name in names)
    for name in names - {"tpo_median"}:  # candle terakhir session: garis berakhir di level akhir session
        assert dev[name][-1] == pytest.approx(entry[name]), name
    bars = minute_bars[(minute_bars["open_time"] >= day) & (minute_bars["open_time"] < day + DAY)]
    high, low = bars["high"].cummax().to_numpy(), bars["low"].cummin().to_numpy()
    running = (high - low) / 2 + low
    assert dev["tpo_median"] == pytest.approx(running[59::60])  # nilai saat tiap candle 60 menit DITUTUP
    assert entry["median"] == pytest.approx(running[-1]) == pytest.approx(dev["tpo_median"][-1])

    zones = entry["zones"]
    assert zones and entry["zone_size"] == 100 and f"{len(zones)} zona imbalance" in out["legend"][0]["detail"]
    for zone in zones:
        assert zone["side"] in ("bear", "bull") and zone["price"] % 100 == 0
        assert day // 1000 <= zone["from"] < zone["to"] <= (day + DAY) // 1000
    loose = [dict(active[0], params={**active[0]["params"], "imb_pct": 10_000})]
    fewer = view(runs, store, active=loose, timeframe=60, window=(day, day + DAY))["payload"]["ranges"][0]["zones"]
    assert len(fewer) < len(zones)  # ambang lebih tinggi: zona lebih sedikit

    # Tanpa look-ahead: layar yang berhenti di tengah session memberi garis yang sama untuk candle yang sama.
    half = view(runs, store, active=active, timeframe=60, window=(day, day + 12 * HOUR))
    early = half["payload"]["ranges"][-1]
    shown = len(early["dev"]["times"])
    assert 0 < shown < 24 and early["dev"]["times"] == times[:shown]
    for name in names:
        assert early["dev"][name] == pytest.approx(dev[name][:shown]), name
    assert all(zone["to"] <= early["to"] + 3600 for zone in early["zones"])

    # Timeframe chart lain: tetap satu titik per candle chart, diambil dari menit terakhir candle itu.
    fine = view(runs, store, active=active, timeframe=15, window=(day, day + DAY))["payload"]["ranges"][0]
    assert len(fine["dev"]["times"]) == 96 and fine["dev"]["tpo_median"] == pytest.approx(running[14::15])
    assert fine["dev"]["vp_poc"][3::4] == pytest.approx(dev["vp_poc"])

    # Tick TPO sendiri: garis developing TPO ikut isi TPO; garis VP, median, dan zona ikut isi utama.
    own = [sv.new_item("session", [], {**switches, "tpo": "1", "tpo_ticks": "50", "vp": "0", "delta": "0"})]
    main, letters = view(runs, store, active=own, timeframe=60, window=(day, day + DAY))["payload"]["ranges"]
    assert set(main["dev"]) == {"times", "vp_poc", "vp_vah", "vp_val", "tpo_median"} and "zones" in main
    assert set(letters["dev"]) == {"times", "tpo_poc", "tpo_vah", "tpo_val"}
    assert "median" in main and not {"median", "zones"} & set(letters)
    assert letters["dev"]["tpo_poc"][-1] == pytest.approx(letters["tpo_poc"])


# ---------------------------------------------------------------------- panel per jam dan per menit (blok)
def test_block_spans_merge_neighbours_and_refuse_bad_input():
    day = T0 + 4 * DAY
    assert sv.block_spans(day, 60) == [(day, day + DAY)]  # None = seluruh session
    assert sv.block_spans(day, 60, [5, 0, 1, 1]) == [(day, day + 2 * HOUR), (day + 5 * HOUR, day + 6 * HOUR)]
    assert sv.block_spans(day, 60, range(24)) == [(day, day + DAY)]
    assert sv.block_spans(day, 60, [24, -1]) == []  # nomor di luar session dibuang
    # blok terakhir tidak melewati akhir session (1440 tidak habis dibagi 100)
    assert sv.block_spans(day, 100, [14]) == [(day + 1400 * MINUTE, day + DAY)]
    with pytest.raises(sv.SimError, match="08.00 WITA"):
        sv.block_spans(day + HOUR, 60)
    with pytest.raises(sv.SimError, match="1 sampai 1440"):
        sv.block_spans(day, 0)


def test_spans_draw_only_the_picked_blocks_and_one_profile_per_run_of_blocks(runs, store):
    day = T0 + 4 * DAY
    active = [sv.new_item("session", [], {"fp_segment": "1"})]
    whole = view(runs, store, active=active, timeframe=60, spans=sv.block_spans(day, 60))
    times = [row["time"] * 1000 for row in whole["payload"]["candles"]]
    assert times == [day + hour * HOUR for hour in range(24)] and whole["bars"] == 24
    assert whole["trade_no"] == 2 and whole["trade_day_ms"] == day  # trade jam ke-100 ada di session itu
    assert not any("navigator tanggal" in note for note in whole["notes"])
    # Seluruh session lewat blok = chart yang dibuka dari navigator untuk hari yang sama.
    same = view(runs, store, active=active, timeframe=60, window=(day, day + DAY))
    assert whole["payload"]["candles"] == same["payload"]["candles"]
    assert whole["payload"]["ranges"][0]["vp"] == same["payload"]["ranges"][0]["vp"]
    assert whole["legend"][0]["detail"].startswith("1 rentang blok")

    # Blok 0, 1, dan 5 (tidak berurutan), candle 1 menit: dua profil, masing-masing hanya dari menitnya sendiri.
    spans = sv.block_spans(day, 60, [0, 1, 5])
    out = view(runs, store, active=active, timeframe=1, spans=spans)
    minutes = [row["time"] * 1000 for row in out["payload"]["candles"]]
    wanted = [day + m * MINUTE for m in range(120)] + [day + 5 * HOUR + m * MINUTE for m in range(60)]
    assert minutes == wanted
    first, second = out["payload"]["ranges"]
    assert (first["id"], second["id"]) == (f"i1@{day // 1000}", f"i1@{(day + 5 * HOUR) // 1000}")
    assert sum(first["vp"]) == pytest.approx(120) and sum(second["vp"]) == pytest.approx(60)
    assert (first["from"] * 1000, first["to"] * 1000) == (day, day + 119 * MINUTE)
    assert (second["from"] * 1000, second["to"] * 1000) == (day + 5 * HOUR, day + 5 * HOUR + 59 * MINUTE)
    # Footprint tiap candle hanya untuk candle di dalam rentangnya sendiri.
    assert 100 < len(first["prints"]) <= 120 and 50 < len(second["prints"]) <= 60
    assert all(day <= row["time"] * 1000 < day + 2 * HOUR for row in first["prints"])
    assert all(day + 5 * HOUR <= row["time"] * 1000 < day + 6 * HOUR for row in second["prints"])
    assert out["legend"][0]["detail"].startswith("2 rentang blok")
    # Profil rentang kedua tidak berubah bila blok sesudahnya ikut dipilih (tidak membaca ke depan).
    more = view(runs, store, active=active, timeframe=1, spans=sv.block_spans(day, 60, [0, 1, 5, 9]))
    assert more["payload"]["ranges"][1]["vp"] == second["vp"]

    with pytest.raises(sv.SimError, match="Belum ada blok"):
        view(runs, store, active=active, timeframe=1, spans=[])
    with pytest.raises(sv.SimError, match="di luar data catatan"):
        view(runs, store, active=active, timeframe=1, spans=sv.block_spans(T0 - 30 * DAY, 60))


# ---------------------------------------------------------------------- open interest (arsip metrics futures)
def test_open_interest_comes_from_the_archive_and_breaks_at_holes(runs, store, minute_bars, tmp_path_factory):
    root = tmp_path_factory.mktemp("oi_store")
    write_klines(root, rows_to_frame(raw_klines(minute_bars)), "BTCUSDT", "1m")
    stamps = np.arange(T0, T0 + DAYS * DAY, ms.STEP_MS)
    amounts = 1000.0 + np.arange(len(stamps), dtype=float)
    table = pd.DataFrame({ms.TIME: stamps, ms.OPEN_INTEREST: amounts, ms.OPEN_INTEREST_VALUE: amounts * 2.0})
    for number, name in enumerate(ms.RATIOS, start=1):
        table[name] = number + amounts / 1e6  # tiap kolom rasio membawa angka yang bisa dikenali
    hole = (table[ms.TIME] >= T0 + 101 * HOUR) & (table[ms.TIME] < T0 + 102 * HOUR)  # satu jam tanpa potret
    table = table[~hole]
    folder = ms.metrics_folder(root, "BTCUSDT")
    folder.mkdir(parents=True)
    for day, part in table.groupby(table[ms.TIME] // DAY):
        part.to_parquet(folder / f"{pd.Timestamp(int(day) * DAY, unit='ms'):%Y-%m-%d}.parquet", index=False)

    active = [sv.new_item("open_interest", [])]
    active.append(sv.new_item("oi_change", active))
    out = view(runs, root, trade_no=2, active=active)  # 60 candle 60 menit di sekitar jam ke-100
    level, change = ([row for row in out["payload"]["overlays"] if row["group"] == item["id"]] for item in active)
    assert level[0]["name"] == "OI (koin)" and level[0]["pane"] != change[0]["pane"] and change[0]["pane"] >= 1
    assert change[0]["levels"] == [{"price": 0.0, "title": "0"}]
    by_time = {point["time"] * 1000: point.get("value") for point in level[0]["data"]}
    assert len(by_time) == 60 and (T0 + 101 * HOUR) in by_time
    for open_ms, value in by_time.items():
        if open_ms == T0 + 101 * HOUR:
            assert value is None  # lubang arsip: garis terputus, tidak ditambal
        else:  # potret terakhir sebelum candle tutup = potret 55 menit sesudah candle buka
            assert value == 1000.0 + (open_ms + 55 * MINUTE - T0) // ms.STEP_MS
    changes = {point["time"] * 1000: point.get("value") for point in change[0]["data"]}
    assert changes[T0 + 100 * HOUR] == pytest.approx(12 / by_time[T0 + 99 * HOUR] * 100, abs=1e-5)
    assert changes[T0 + 101 * HOUR] is None and changes[T0 + 102 * HOUR] is None

    money = sv.with_params(active, active[0]["id"], {"usdt": True})
    out = view(runs, root, trade_no=2, active=money)
    (line,) = [row for row in out["payload"]["overlays"] if row["group"] == active[0]["id"]]
    assert line["name"] == "OI (USDT)" and line["data"][0]["value"] == 2 * by_time[line["data"][0]["time"] * 1000]

    # Rasio long/short: tiga garis dari kolom arsip yang sama, potret yang sama dengan open interest.
    ratios = [sv.new_item("long_short_ratio", [])]
    out = view(runs, root, trade_no=2, active=ratios)
    drawn = [row for row in out["payload"]["overlays"] if row["group"] == ratios[0]["id"]]
    assert [row["name"] for row in drawn] == ["Trader besar, akun", "Trader besar, posisi", "Semua akun"]
    assert {row["pane"] for row in drawn} == {1} and drawn[0]["levels"] == [{"price": 1.0, "title": "1"}]
    columns = (ci.RATIO_TOP_ACCOUNTS, ci.RATIO_TOP_POSITIONS, ci.RATIO_ALL_ACCOUNTS)
    for row, column in zip(drawn, columns, strict=True):
        points = {point["time"] * 1000: point.get("value") for point in row["data"]}
        assert points[T0 + 101 * HOUR] is None
        assert points[T0 + 100 * HOUR] == pytest.approx(
            ms.RATIOS.index(column) + 1 + by_time[T0 + 100 * HOUR] / 1e6, abs=1e-6
        )

    # Store tanpa arsip: chart tetap terbuka dan legenda mengatakan apa yang harus diunduh.
    out = view(runs, store, trade_no=2, active=active)
    assert not [row for row in out["payload"]["overlays"] if row["group"] == active[0]["id"]]
    assert all("sync_open_interest.py" in row["detail"] for row in out["legend"])


def test_gamma_exposure_comes_from_the_option_archive_and_never_uses_a_later_snapshot(
    runs, store, minute_bars, tmp_path_factory
):
    root = tmp_path_factory.mktemp("gex_store")
    write_klines(root, rows_to_frame(raw_klines(minute_bars)), "BTCUSDT", "1m")
    stamps = np.arange(T0 + HOUR, T0 + DAYS * DAY + HOUR, HOUR)
    order = (stamps - T0) // HOUR  # potret bercap jam ke-k membawa angka k
    table = pd.DataFrame({ms.TIME: stamps, "spot": 100.0})
    table = table.assign(call_gex=order * 2e6, put_gex=order * 1e6, net_gex=order * 1e6, total_gex=order * 3e6)
    walls = {ops.CALL_WALL: 30_000.0 + order, ops.PUT_WALL: 20_000.0 + order}
    table = table.assign(**walls, call_oi=1.0, put_oi=1.0, contracts=2)
    table = table[list(ops.GEX_COLUMNS)]
    table = table[table[ms.TIME] != T0 + 101 * HOUR]  # satu jam tanpa potret
    folder = ops.option_folder(root, "BTCUSDT", "gex_1h")
    folder.mkdir(parents=True)
    for day, part in table.groupby((table[ms.TIME] - HOUR) // DAY):  # potret 00.00 disimpan di berkas hari sebelumnya
        part.to_parquet(folder / f"{pd.Timestamp(int(day) * DAY, unit='ms'):%Y-%m-%d}.parquet", index=False)

    active = [sv.new_item("gex", [])]
    active.append(sv.new_item("gex_walls", active))
    out = view(runs, root, trade_no=2, active=active)  # 60 candle 60 menit di sekitar jam ke-100
    lines, walls = ([row for row in out["payload"]["overlays"] if row["group"] == item["id"]] for item in active)
    assert [row["name"] for row in lines] == ["Net GEX (juta USDT per 1%)", "Total GEX"]
    assert [row["name"] for row in walls] == ["Call wall", "Put wall"]
    assert lines[0]["pane"] >= 1 and lines[0]["pane"] == lines[1]["pane"] and walls[0]["pane"] == 0
    assert lines[0]["levels"] == [{"price": 0.0, "title": "0"}]
    net = {point["time"] * 1000: point.get("value") for point in lines[0]["data"]}
    call = {point["time"] * 1000: point.get("value") for point in walls[0]["data"]}
    assert len(net) == 60 and (T0 + 101 * HOUR) in net
    for open_ms, value in net.items():
        hour = (open_ms - T0) // HOUR
        if hour == 101:
            assert value is None and call[open_ms] is None  # jam tanpa potret: garis terputus
        else:  # candle yang buka di jam k memakai potret bercap jam k, bukan potret jam k+1 saat candle tutup
            assert value == pytest.approx(hour) and call[open_ms] == 30_000.0 + hour

    only_net = sv.with_params(active, active[0]["id"], {"total": False})
    out = view(runs, root, trade_no=2, active=only_net)
    assert [row["name"] for row in out["payload"]["overlays"] if row["group"] == active[0]["id"]] == [
        "Net GEX (juta USDT per 1%)"
    ]

    # Store tanpa arsip opsi: chart tetap terbuka dan legenda mengatakan apa yang harus diunduh.
    out = view(runs, store, trade_no=2, active=active)
    assert not [row for row in out["payload"]["overlays"] if row["group"] in {item["id"] for item in active}]
    assert all("sync_option_gex.py" in row["detail"] for row in out["legend"])


def test_gamma_per_strike_sends_one_profile_per_snapshot_and_never_uses_a_later_snapshot(
    runs, store, minute_bars, tmp_path_factory
):
    root = tmp_path_factory.mktemp("strike_store")
    write_klines(root, rows_to_frame(raw_klines(minute_bars)), "BTCUSDT", "1m")
    pieces = []
    for stamp in np.arange(T0 + HOUR, T0 + DAYS * DAY + HOUR, HOUR):
        hour = int(stamp - T0) // HOUR  # potret bercap jam ke-k: GEX call di strike 110 = k juta USDT
        if hour == 101:
            continue  # satu jam tanpa potret
        # (strike, sisi, gamma); open interest 10.000 kontrak, harga acuan 100: GEX = gamma x 1 juta USDT.
        chain = [(90.0, "P", 2.0), (100.0, "C", 3.0), (100.0, "P", 1.0), (110.0, "C", float(hour)), (200.0, "C", 5.0)]
        for strike, side, gamma in chain:
            pieces.append(
                {
                    ms.TIME: int(stamp),
                    "contract": f"BTC-991231-{strike:g}-{side}",
                    "expiry": "991231",
                    "side": side,
                    "strike": strike,
                    "mark_price": 1.0,
                    "mark_iv": 0.5,
                    "delta": 0.5,
                    "gamma": gamma,
                    "open_interest": 10_000.0,
                    "open_interest_usdt": 1_000_000.0,
                }
            )
    table = pd.DataFrame(pieces)[list(ops.CONTRACT_COLUMNS)]
    folder = ops.option_folder(root, "BTCUSDT", "eoh")
    folder.mkdir(parents=True)
    for day, part in table.groupby((table[ms.TIME] - HOUR) // DAY):  # potret 00.00 disimpan di berkas hari sebelumnya
        part.to_parquet(folder / f"{pd.Timestamp(int(day) * DAY, unit='ms'):%Y-%m-%d}.parquet", index=False)

    active = [sv.new_item(ci.GEX_STRIKES, [])]
    out = view(runs, root, trade_no=2, active=active)  # 60 candle 60 menit di sekitar jam ke-100
    body = out["payload"]["strikes"]
    (legend,) = [row for row in out["legend"] if row["key"] == ci.GEX_STRIKES]
    assert not legend["problem"] and legend["detail"] == "59 potret, 59 dari 60 candle"
    assert (body["group"], body["width"], body["split"], body["fit"]) == (active[0]["id"], 22.0, False, False)
    assert not [row for row in out["payload"]["overlays"] if row["group"] == active[0]["id"]]  # bukan garis
    at = {time * 1000: body["snaps"][index] for time, index in body["at"]}
    candles = [row["time"] * 1000 for row in out["payload"]["candles"]]
    assert len(candles) == 60 and (T0 + 101 * HOUR) in candles and (T0 + 101 * HOUR) not in at
    for open_ms in candles:
        hour = (open_ms - T0) // HOUR
        if hour == 101:
            continue
        snap = at[open_ms]  # candle yang buka di jam k memakai potret bercap jam k, bukan potret jam k+1
        assert snap["time"] * 1000 == open_ms and snap["spot"] == 100.0
        assert snap["strikes"] == [90.0, 100.0, 110.0]  # strike 200 lebih jauh dari 15% harga
        assert snap["call"] == [0.0, 3.0, float(hour)] and snap["put"] == [2.0, 1.0, 0.0]
        assert snap["net_all"] == pytest.approx(3.0 + hour + 5.0 - 3.0)  # semua strike, termasuk yang tidak digambar
    assert at[T0 + 100 * HOUR]["label"].endswith(":00") and len(body["snaps"]) == 59

    wide = sv.with_params(active, active[0]["id"], {"span": "100", "split": True, "fit": True, "width": "30"})
    body = view(runs, root, trade_no=2, active=wide)["payload"]["strikes"]
    assert body["snaps"][0]["strikes"] == [90.0, 100.0, 110.0, 200.0]
    assert (body["split"], body["fit"], body["width"]) == (True, True, 30.0)
    with pytest.raises(ci.IndicatorError):
        sv.with_params(active, active[0]["id"], {"span": "0.5"})

    # Timeframe 240 menit: candle memakai potret terakhir SEBELUM candle itu tutup (bercap jam buka + 3).
    out = view(runs, root, trade_no=2, active=active, timeframe=240)
    body = out["payload"]["strikes"]
    for time, index in body["at"]:
        assert body["snaps"][index]["time"] * 1000 in (time * 1000 + 3 * HOUR, time * 1000 + 2 * HOUR)
        assert body["snaps"][index]["time"] * 1000 < time * 1000 + 4 * HOUR

    # Indikator disembunyikan: tidak ada yang dikirim. Store tanpa data opsi: legenda mengatakan apa yang diunduh.
    hidden = [{**active[0], "visible": False}]
    assert view(runs, root, trade_no=2, active=hidden)["payload"]["strikes"] is None
    out = view(runs, store, trade_no=2, active=active)
    (legend,) = [row for row in out["legend"] if row["key"] == ci.GEX_STRIKES]
    assert out["payload"]["strikes"] is None and legend["problem"] and "sync_option_gex.py" in legend["detail"]


# ---------------------------------------------------------------------- chart bebas
def free(store, **kwargs):
    kwargs.setdefault("bars", 60)
    return sv.build([], sv.FREE_ID, data_dir=store, **kwargs)


def test_free_chart_follows_the_active_coin(store, minute_bars, tmp_path):
    other = tmp_path / "store"
    write_klines(other, rows_to_frame(raw_klines(minute_bars)), "ETHUSDT", "1m")
    assert free(other, free_symbol="ETHUSDT")["head"]["symbol"] == "ETHUSDT (futures)"
    with pytest.raises(sv.SimError):  # coin aktif bawaan (BTCUSDT) tidak punya candle di folder ini
        free(other)
    coin_store.add("ETHUSDT")
    coin_store.set_active("ETHUSDT")
    shown = free(other)  # tanpa `free_symbol`: coin aktif dari pemilih coin
    assert shown["head"]["symbol"] == "ETHUSDT (futures)" and len(shown["payload"]["candles"]) == 60
    with pytest.raises(sv.SimError):
        free(store)  # folder yang hanya berisi BTCUSDT


def test_free_chart_needs_no_record_and_opens_on_the_newest_candles(store, minute_bars):
    shown = free(store)
    end = T0 + DAYS * DAY
    candles = shown["payload"]["candles"]
    assert len(candles) == 60 and candles[-1]["time"] * 1000 == end - HOUR  # 60 candle terakhir di store
    expected, _ = resample_minutes(minute_bars, 60)
    assert candles[-1]["close"] == pytest.approx(float(expected["close"].iloc[-1]))
    assert shown["total"] == 0 and shown["rows"] == [] and shown["trade_no"] == 1
    payload = shown["payload"]
    assert payload["trades"] == [] and payload["markers"] == [] and payload["focus"] is None
    assert payload["options"]["trades"] is False and payload["options"]["markers"] is False
    head = shown["head"]
    assert head["record"] == sv.FREE_ID and head["kind"] == "Chart bebas" and head["timeframe"] == "60 menit"
    assert head["symbol"] == "BTCUSDT (futures)" and head["candles"] == "60"
    assert all(head[name] == stv.EMPTY for name in sv.TRADE_HEAD)
    assert shown["notes"][0] == sv.FREE_NOTE
    assert shown["own_timeframe"] == 60 and shown["timeframe"] == 60


def test_free_chart_opens_dates_the_record_does_not_cover(tmp_path, store):
    short = save(  # catatan yang hanya memakai dua hari pertama
        tmp_path,
        record(
            data_end="2024-01-03 00:00",
            n_trades=1,
            total_cost=2,
            metrics={"final_equity": 10_012, "net_return_pct": 0.12},
        ),
        make_trades().iloc[:1],
    )
    window = sv.days_window(["2024-01-08"])
    with pytest.raises(sv.SimError, match="pindah ke chart Bebas"):
        sv.build([short], RUN, runs_root=tmp_path, data_dir=store, bars=60, window=window)
    shown = free(store, window=window)
    times = [row["time"] * 1000 for row in shown["payload"]["candles"]]
    assert times[0] == window[0] and times[-1] == window[1] - HOUR and len(times) == 24
    moved = free(store, window=window, timeframe=45)  # timeframe bebas; tidak ada timeframe catatan
    assert moved["timeframe"] == 45 and moved["own_timeframe"] == 45
    assert moved["payload"]["chart_seconds"] == 45 * 60 and moved["head"]["timeframe"] == "45 menit"
    with pytest.raises(sv.SimError, match="tidak ada di store"):
        free(store, window=sv.days_window(["2025-03-01"]))  # tanggal tanpa data: pesan, bukan chart kosong


def test_free_chart_draws_indicators_and_blocks_but_never_strategy_lines(store, minute_bars):
    active = [sv.new_item("strategy", [])]
    active.append(sv.new_item("ema", active, {"period": 5}))
    active.append(sv.new_item("session", active))
    shown = free(store, active=active)
    legend = {row["key"]: row for row in shown["legend"]}
    assert legend["strategy"]["problem"] is True and "chart bebas" in legend["strategy"]["detail"]
    assert legend["ema"]["problem"] is False
    overlays = shown["payload"]["overlays"]
    assert [row["id"].split("-")[0] for row in overlays] == [active[1]["id"]]  # hanya EMA; tanpa garis strategi
    frame, _ = resample_minutes(minute_bars, 60)
    expected = frame["close"].ewm(span=5, adjust=False).mean()
    assert overlays[0]["data"][-1]["value"] == pytest.approx(float(expected.iloc[-1]), rel=1e-3)
    assert len(shown["payload"]["ranges"]) >= 3  # profil session tetap digambar, satu per session di layar
    spans = sv.block_spans(T0 + 3 * DAY, 60, [2, 5])
    blocks = free(store, timeframe=5, spans=spans)
    times = [row["time"] * 1000 for row in blocks["payload"]["candles"]]
    assert len(times) == 24 and all(any(first <= t < last for first, last in spans) for t in times)


def test_free_window_never_enters_the_holdout():
    lo, hi = PROJECT_HOLDOUT.start_ms, PROJECT_HOLDOUT.end_ms
    for window in ((lo, lo + DAY), (lo + 30 * DAY, lo + 31 * DAY), (hi - DAY, hi)):
        with pytest.raises(sv.SimError, match="di dalam holdout"):
            sv._free_window(window, HOUR)
    start, end, notes = sv._free_window((lo - DAY, lo + DAY), HOUR)  # melintasi awal holdout: dipotong di awalnya
    assert (start, end) == (lo - DAY, lo) and "holdout" in notes[0]
    start, end, notes = sv._free_window((hi - DAY, hi + DAY), HOUR)  # melintasi akhir holdout: mulai sesudahnya
    assert (start, end) == (hi, hi + DAY) and "holdout" in notes[0]
    start, end, notes = sv._free_window((lo - DAY, hi + DAY), HOUR)  # menutupi seluruh holdout: bagian sebelumnya
    assert (start, end) == (lo - DAY, lo)
    assert sv._free_window((hi, hi + DAY), HOUR) == (hi, hi + DAY, [])
    assert sv._free_window((T0, T0 + 100 * HOUR), HOUR, 60)[:2] == (T0, T0 + 60 * HOUR)  # batas layar
    for bad in ((1,), ("a", "b"), None):
        with pytest.raises(sv.SimError, match="Jendela tanggal"):
            sv._free_window(bad, HOUR)
    with pytest.raises(sv.SimError, match="kosong"):
        sv._free_window((T0 + DAY, T0), HOUR)


def test_free_chart_around_the_holdout_reads_only_candles_outside_it(tmp_path, monkeypatch):
    lo, hi = PROJECT_HOLDOUT.start_ms, PROJECT_HOLDOUT.end_ms
    # Store buatan yang juga berisi candle DI DALAM holdout: chart bebas tidak boleh membaca atau menggambarnya.
    for start, days, seed in ((lo - 2 * DAY, 4, 1), (hi - 2 * DAY, 4, 2)):
        bars = random_bars(days * 1440, seed=seed, step=MINUTE, start=start, vol=0.0005)
        write_klines(tmp_path, rows_to_frame(raw_klines(bars)), "BTCUSDT", "1m")
    read: list[tuple[int, int]] = []
    original = sv.read_klines

    def spy(folder, symbol, interval, first, last, **kwargs):
        read.append((int(first.timestamp() * 1000), int(last.timestamp() * 1000) + 1))
        return original(folder, symbol, interval, first, last, **kwargs)

    monkeypatch.setattr(sv, "read_klines", spy)
    newest = free(tmp_path, bars=50)  # tanpa tanggal: candle terbaru, yaitu sesudah holdout
    times = [row["time"] * 1000 for row in newest["payload"]["candles"]]
    assert times[-1] == hi + 2 * DAY - HOUR and times[0] == hi  # 48 candle sesudah holdout, tidak lebih
    assert any("dipotong di batas holdout" in note for note in newest["notes"])
    assert any("dimulai sesudah holdout" in note for note in newest["notes"])
    before = free(tmp_path, window=(lo - DAY, lo + DAY))
    times = [row["time"] * 1000 for row in before["payload"]["candles"]]
    assert times[0] == lo - DAY and times[-1] == lo - HOUR
    with pytest.raises(sv.SimError, match="di dalam holdout"):
        free(tmp_path, window=(lo, lo + DAY))
    assert read and not any(PROJECT_HOLDOUT.overlaps(first, last) for first, last in read)

    monkeypatch.setattr(sv, "read_klines", original)
    inside_only = tmp_path / "inside"
    bars = random_bars(1440, seed=3, step=MINUTE, start=lo + 5 * DAY, vol=0.0005)
    write_klines(inside_only, rows_to_frame(raw_klines(bars)), "BTCUSDT", "1m")
    with pytest.raises(sv.SimError, match="belum ada di store"):
        free(inside_only)  # hanya ada candle holdout: dianggap belum ada data
    with pytest.raises(sv.SimError, match="belum ada di store"):
        free(tmp_path / "kosong")


def test_free_shift_moves_one_screen_and_jumps_over_the_holdout():
    lo, hi = PROJECT_HOLDOUT.start_ms, PROJECT_HOLDOUT.end_ms
    assert sv.free_shift(T0 + 100 * HOUR, T0 + 160 * HOUR, 60, HOUR, -1) == (T0 + 40 * HOUR, T0 + 100 * HOUR)
    assert sv.free_shift(T0 + 100 * HOUR, T0 + 160 * HOUR, 60, HOUR, 1) == (T0 + 160 * HOUR, T0 + 220 * HOUR)
    # layar terakhir sebelum holdout digeser ke kanan: layar pertama sesudah holdout
    assert sv.free_shift(lo - 60 * HOUR, lo, 60, HOUR, 1) == (hi, hi + 60 * HOUR)
    # layar pertama sesudah holdout digeser ke kiri: layar terakhir sebelum holdout
    assert sv.free_shift(hi, hi + 60 * HOUR, 60, HOUR, -1) == (lo - 60 * HOUR, lo)
    # geseran yang baru akan menyentuh holdout berhenti tepat di batasnya
    assert sv.free_shift(lo - 90 * HOUR, lo - 30 * HOUR, 60, HOUR, 1) == (lo - 60 * HOUR, lo)
    assert sv.free_shift(hi + 30 * HOUR, hi + 90 * HOUR, 60, HOUR, -1) == (hi, hi + 60 * HOUR)
    for window in (sv.free_shift(lo - 60 * HOUR, lo, 60, HOUR, 1), sv.free_shift(hi, hi + 60 * HOUR, 60, HOUR, -1)):
        assert not PROJECT_HOLDOUT.overlaps(*window)


def test_date_ms_reads_wita_and_refuses_other_text():
    assert sv.date_ms("2024-01-02") == T0 + DAY - 8 * HOUR  # 00.00 WITA = 16.00 UTC hari sebelumnya
    assert sv.date_ms(" 2024-01-02 08:00 ") == T0 + DAY
    for bad in ("", "besok", None, 20240102):
        with pytest.raises(sv.SimError, match="YYYY-MM-DD"):
            sv.date_ms(bad)


# ---------------------------------------------------------------------- garis open session
def test_session_opens_take_the_open_of_the_candle_that_starts_the_session():
    hour = 3_600_000
    times = T0 + np.arange(72) * hour  # tiga session penuh, candle 1 jam
    frame = pd.DataFrame({"open_time": times, "open": 100.0 + np.arange(72)})
    rows = sv.session_opens(frame, list(times[20:60]))  # layar: akhir session 1, session 2, awal session 3
    assert rows == [
        {"from": int(times[20]) // 1000, "to": (T0 + DAY) // 1000, "price": 100.0},
        {"from": (T0 + DAY) // 1000, "to": (T0 + 2 * DAY) // 1000, "price": 124.0},
        {"from": (T0 + 2 * DAY) // 1000, "to": (T0 + 3 * DAY) // 1000, "price": 148.0},
    ]
    # Candle awal session tidak ada di tabel chart: diambil dari candle 1 menit; tidak ada juga = session dilewati.
    cut = frame.iloc[1:]
    assert sv.session_opens(cut, list(times[20:24])) == []
    minute = [{"open_time": int(T0), "open": 99.5}, {"open_time": int(T0) + 60_000, "open": 1.0}]
    assert sv.session_opens(cut, list(times[20:24]), minute) == [
        {"from": int(times[20]) // 1000, "to": (T0 + DAY) // 1000, "price": 99.5}
    ]
    assert sv.session_opens(frame, []) == []


def test_open_line_alone_draws_no_profile_and_is_off_by_default(runs, store, minute_bars):
    assert ci.get("session").defaults()["open_line"] is False
    off = dict.fromkeys(sv.SESSION_PARTS, False)
    assert not sv.session_parts_on(off) and sv.session_parts_on({**off, sv.SESSION_PARTS[0]: True})
    active = [sv.new_item("session", [], {**off, "open_line": True})]
    out = view(runs, store, trade_no=3, active=active)
    payload = out["payload"]
    assert payload["opens"] and payload["profiles"] == []  # hanya garis: profil session tidak dihitung
    for row in payload["opens"]:
        start = minute_bars[minute_bars["open_time"] == row["to"] * 1000 - DAY]
        assert row["price"] == pytest.approx(float(start["open"].iloc[0])) and row["from"] < row["to"]
    assert "garis open" in out["legend"][0]["title"] + str(out["legend"][0])
    plain = view(runs, store, trade_no=3, active=[sv.new_item("session", [], off)])
    assert plain["payload"]["opens"] == [] and plain["payload"]["profiles"] == []


# ---------------------------------------------------------------------- developing Bull dan Bear, jarak, gaya footprint
def test_session_developing_bull_and_bear_lines_use_one_side_and_never_look_ahead(runs, store):
    day = T0 + 2 * DAY
    window = (day, day + DAY)
    names = {"vpbull_poc", "vpbull_vah", "vpbull_val", "vpbear_poc", "vpbear_vah", "vpbear_val"}
    quiet = view(runs, store, active=[sv.new_item("session", [])], timeframe=60, window=window)
    assert "dev" not in quiet["payload"]["ranges"][0]  # bawaan mati: tidak ada garis dan tidak dihitung

    active = [sv.new_item("session", [], {"dev_vp_bull": "1", "dev_vp_bear": "1"})]
    out = view(runs, store, active=active, timeframe=60, window=window)
    (entry,) = out["payload"]["ranges"]
    dev = entry["dev"]
    assert set(dev) == {"times", *names} and len(dev["times"]) == 24
    assert dev["times"] == [candle["time"] for candle in out["payload"]["candles"]]
    prices = entry["prices"]
    for side in ("bull", "bear"):
        poc, vah, val = (dev[f"vp{side}_{level}"] for level in ("poc", "vah", "val"))
        seen = [index for index, value in enumerate(poc) if value is not None]
        assert seen and seen == list(range(seen[0], 24))  # kosong hanya sebelum sisi itu punya volume
        for index in seen:
            assert val[index] <= poc[index] <= vah[index]
        # Candle terakhir session: POC sisi itu = baris bervolume terbesar sisi itu di profil session.
        volume = entry[f"vp_{side}"]
        assert volume[prices.index(poc[-1])] == pytest.approx(max(volume))

    # Hitungannya sama dengan garis developing Bullish dan Bearish tab Research (`Segmented_TPO(dev_split=True)`):
    # kolom biasa tidak berubah oleh `dev_split`.
    both = [sv.new_item("session", [], {"dev_vp": "1", "dev_vp_bull": "1", "dev_vp_bear": "1"})]
    plain = [sv.new_item("session", [], {"dev_vp": "1"})]
    wide = view(runs, store, active=both, timeframe=60, window=window)["payload"]["ranges"][0]["dev"]
    narrow = view(runs, store, active=plain, timeframe=60, window=window)["payload"]["ranges"][0]["dev"]
    assert set(narrow) == {"times", "vp_poc", "vp_vah", "vp_val"} and set(wide) == set(narrow) | names
    for name in ("vp_poc", "vp_vah", "vp_val"):
        assert wide[name] == narrow[name], name
    for name in names:
        assert wide[name] == dev[name], name

    # Tanpa look-ahead: layar yang berhenti di tengah session memberi nilai yang sama untuk candle yang sama.
    half = view(runs, store, active=active, timeframe=60, window=(day, day + 12 * HOUR))["payload"]["ranges"][-1]
    shown = len(half["dev"]["times"])
    assert 0 < shown < 24 and half["dev"]["times"] == dev["times"][:shown]
    for name in names:
        assert half["dev"][name] == dev[name][:shown], name

    only = [sv.new_item("session", [], {"dev_vp_bear": "1"})]
    bear = view(runs, store, active=only, timeframe=60, window=window)["payload"]["ranges"][0]["dev"]
    assert set(bear) == {"times", "vpbear_poc", "vpbear_vah", "vpbear_val"}
    # Semua bagian profil mati kecuali satu garis developing: tetap dihitung dan digambar.
    alone = [sv.new_item("session", [], {"dev_vp_bull": "1", "vp": "0", "delta": "0"})]
    assert sv.session_parts_on(alone[0]["params"])
    assert "vpbull_poc" in view(runs, store, active=alone, timeframe=60, window=window)["payload"]["ranges"][0]["dev"]


def test_session_gap_is_off_by_default_and_only_adds_layout_hints_when_switched_on(runs, store):
    assert sv.session_gap({}) == (0, [], []) and sv.session_gap({"gap": True, "gap_bars": 9}) == (0, [], [])
    on = {"gap": True, "gap_bars": 9, "vp": True, "tpo": True, "fp_session": True}
    # Bawaan: Volume Profile dan Delta di awal session; footprint session dan TPO di akhir (footprint paling dekat).
    assert sv.session_gap(on) == (9, ["lanes"], ["fp", "tpo"])
    assert sv.session_gap({**on, "vp": False, "delta": True, "tpo": False}) == (9, ["lanes"], ["fp"])
    assert sv.session_gap({**on, "gap": False}) == (0, ["lanes"], ["fp", "tpo"])
    # Posisi tiap bagian dipilih pemilik (nyala = akhir session).
    moved = {**on, "gap_lanes_end": True, "gap_tpo_end": False, "gap_fp_end": False}
    assert sv.session_gap(moved) == (9, ["fp", "tpo"], ["lanes"])
    assert sv.session_gap({**on, "gap_lanes_end": True}) == (9, [], ["fp", "tpo", "lanes"])
    assert sv.gap_slots(9, ["fp", "tpo"]) == 27 and sv.gap_slots(9, ["lanes"]) == 9 and sv.gap_slots(9, []) == 0
    assert sv.session_gap(on, spans=[(0, 1)])[0] == 0  # panel per jam dan per menit: tidak diberi jarak
    assert sv.session_gap({**on, "gap_bars": 10_000})[0] == ci.MAX_GAP_BARS

    parts = {"tpo": "1", "fp_session": "1"}
    plain = view(runs, store, trade_no=3, active=[sv.new_item("session", [], parts)])["payload"]
    assert "session_gap" not in plain["options"]
    assert not {"session_gap_start", "session_gap_end"} & set(plain["options"])
    assert all(not {"gap", "gap_start", "gap_end", "fp_dynamic"} & set(entry["show"]) for entry in plain["ranges"])

    spaced_items = [sv.new_item("session", [], {**parts, "gap": "1", "gap_bars": "9", "fp_dynamic": "1"})]
    spaced = view(runs, store, trade_no=3, active=spaced_items)["payload"]
    assert spaced["options"]["session_gap"] == 9 and spaced["key"] != plain["key"]  # chart dibangun ulang
    # Slot kosong: awal = Volume Profile dan Delta (1 bagian), akhir = footprint (2 bagian) + TPO (1 bagian).
    assert (spaced["options"]["session_gap_start"], spaced["options"]["session_gap_end"]) == (9, 27)
    assert spaced["view_key"] == plain["view_key"] and spaced["keep_view"] is True  # layar dipertahankan
    assert spaced["candles"] == plain["candles"]  # jarak hanya tampilan: tidak ada candle yang ditambahkan
    assert len(spaced["ranges"]) == len(plain["ranges"]) >= 3
    for before, after in zip(plain["ranges"], spaced["ranges"], strict=True):
        layout = {"gap": 9, "gap_start": ["lanes"], "gap_end": ["fp", "tpo"], "fp_dynamic": True}
        assert after["show"] == {**before["show"], **layout}
        assert {key: value for key, value in after.items() if key != "show"} == {
            key: value for key, value in before.items() if key != "show"
        }  # angkanya sama persis; hanya petunjuk tata letak yang bertambah

    # Tick TPO sendiri (dua isi per session): keduanya membawa daftar bagian yang sama, jadi petaknya sama.
    own = [sv.new_item("session", [], {**parts, "tpo_ticks": "50", "gap": "1"})]
    bodies = view(runs, store, trade_no=3, active=own)["payload"]["ranges"]
    assert {tuple(entry["show"]["gap_end"]) for entry in bodies} == {("fp", "tpo")}
    assert {tuple(entry["show"]["gap_start"]) for entry in bodies} == {("lanes",)}
    assert {entry["show"]["gap"] for entry in bodies} == {12} and any(entry["show"]["tpo"] for entry in bodies)

    # Semua bagian dipindah ke awal session: tidak ada slot di akhir, dan kunci chart ikut berubah.
    front_items = [
        sv.new_item("session", [], {**parts, "gap": "1", "gap_bars": "9", "gap_tpo_end": "0", "gap_fp_end": "0"})
    ]
    front = view(runs, store, trade_no=3, active=front_items)["payload"]
    assert (front["options"]["session_gap_start"], front["options"]["session_gap_end"]) == (36, 0)
    assert all(entry["show"]["gap_start"] == ["fp", "tpo", "lanes"] for entry in front["ranges"])
    assert front["key"] != spaced["key"]

    # Hanya garis (tanpa bagian yang menempati ruang): tidak ada jarak.
    lines = [sv.new_item("session", [], {"vp": "0", "delta": "0", "dev_vp": "1", "gap": "1"})]
    assert "session_gap" not in view(runs, store, trade_no=3, active=lines)["payload"]["options"]
    hidden = [dict(spaced_items[0], visible=False)]
    assert "session_gap" not in view(runs, store, trade_no=3, active=hidden)["payload"]["options"]

    # Panel per jam dan per menit (blok): profil tetap menyatu.
    day = T0 + 4 * DAY
    block = view(runs, store, active=spaced_items, timeframe=60, spans=sv.block_spans(day, 60))["payload"]
    assert "session_gap" not in block["options"] and all("gap" not in entry["show"] for entry in block["ranges"])


def test_footprint_style_is_a_drawing_hint_on_session_and_dragged_profiles(runs, store):
    base = view(runs, store, trade_no=3)
    first = base["start_ms"]
    session_on = [sv.new_item("session", [], {"fp_session": "1", "fp_dynamic": "1"})]
    session_off = [sv.new_item("session", [], {"fp_session": "1"})]
    dynamic = view(runs, store, trade_no=3, active=session_on)["payload"]["ranges"]
    static = view(runs, store, trade_no=3, active=session_off)["payload"]["ranges"]
    assert all(entry["show"]["fp_dynamic"] is True for entry in dynamic)
    assert all("fp_dynamic" not in entry["show"] for entry in static)
    for one, other in zip(dynamic, static, strict=True):
        assert one["fp_session"] == other["fp_session"]  # angkanya sama; hanya cara gambarnya yang berbeda
    dragged = sv.place_range([], "", first + 5 * HOUR, first + 16 * HOUR)  # profil rentang: selalu statis
    assert "fp_dynamic" not in view(runs, store, trade_no=3, active=dragged)["payload"]["ranges"][0]["show"]
