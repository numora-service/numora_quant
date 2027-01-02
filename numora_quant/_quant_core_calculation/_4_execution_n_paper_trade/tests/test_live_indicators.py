"""Indikator chart live Execution: candle sesi dihitung mesin yang sama dengan chart Simulasi. Tanpa jaringan."""

import json
import shutil

import pytest

from numora_quant._quant_core_calculation._2_strategy import chart_indicators as ci
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import sim_view as sim
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import live_indicators as li
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import live_profile as lp
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import session_view as sv
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.cli import main

from ._helpers import MINUTE, T0, FakeClock


@pytest.fixture(autouse=True)
def _fresh_cache():
    sv.clear_cache()
    lp.clear_cache()
    yield
    sv.clear_cache()
    lp.clear_cache()


@pytest.fixture(scope="module")
def recorded(tmp_path_factory):
    """Folder sesi yang ditulis engine sungguhan: 600 menit candle buatan, timeframe 5 menit."""
    root = tmp_path_factory.mktemp("rekam")
    argv = ["--mode", "demo", "--strategy", "random_entry", "--tf", "5", "--param", "probability=0.6"]
    argv += ["--speed", "1e9", "--demo-bars", "600", "--session", "asal", "--runtime-dir", str(root)]
    lines: list[str] = []
    assert main(argv, out=lines.append, clock=FakeClock(T0 + int(100.5 * MINUTE))) == 0, lines
    return root / "asal"


@pytest.fixture
def folder(recorded, tmp_path):
    target = tmp_path / "live" / "sesi"
    shutil.copytree(recorded, target)
    return target


def items(*keys):
    active = []
    for key in keys:
        active.append(sim.new_item(key, active))
    return active


def test_catalog_for_the_live_chart_leaves_out_what_the_live_session_cannot_feed():
    keys = {row["key"] for row in li.listing()}
    assert {"ema", "vwap", "rsi", "aggression", "cvd", "session", "session_levels"} <= keys
    for key in ("strategy", "volume", "delta", "vp", "tpo", "open_interest", "gex", "gex_strikes"):
        assert key not in keys and not li.available(key)
    assert "range" in keys and li.available("range")  # profil rentang: diseret di chart live seperti di Simulasi
    assert li.ci.KIND_RANGE in li.HEAVY_KINDS  # dihitung ulang tiap candle dasar tutup, bukan tiap detik
    saved = [{"key": "range", "params": {}}, {"key": "ema", "params": {}}]
    assert [row["key"] for row in li.clean_items(saved)] == ["ema"]  # rentang tidak dipulihkan dari simpanan
    assert li.listing("ema")[0]["key"] == "ema"
    assert all(row["use"] for row in li.listing())  # tiap indikator membawa kegunaannya


def test_lines_are_computed_from_the_session_candles_including_the_running_one(folder):
    view = sv.load_view(folder, chart_minutes=5, max_bars=200)
    bars = li.frame(view)
    assert len(bars) == len(view["candles"]) + (1 if view["forming"] is not None else 0)
    assert "taker_buy_base" in bars.columns  # candle demo membawa volume beli agresif
    active = items("ema", "rsi", "aggression")
    drawn = li.draw(view, active, first_pane=2)
    by_id = {row["id"]: row for row in drawn["overlays"]}
    assert [row["pane"] for row in drawn["overlays"]] == [0, 3, 4]  # panel 1 dan 2 milik ekuitas dan volume delta
    ema = by_id["i1-0"]["data"]
    assert len(ema) == len(bars) and ema[-1]["time"] == int(bars["open_time"].iloc[-1]) // 1000
    expected = ci.compute("ema", bars, active[0]["params"])
    (series,) = expected.values()
    assert ema[-1]["value"] == pytest.approx(float(series.iloc[-1]), abs=1e-5)
    assert [row["problem"] for row in drawn["legend"]] == [False, False, False]
    json.dumps(drawn, allow_nan=False)  # kiriman ke chart harus JSON sah


def test_session_profile_comes_from_the_one_minute_base_candles_and_light_pass_skips_it(folder):
    view = sv.load_view(folder, chart_minutes=5, max_bars=200)
    assert len(sv.minute_rows(view)) > 100
    active = items("ema", "session", "skrip_contoh_zigzag")
    full = li.draw(view, active)
    assert full["ranges"] and all(body["fixed"] for body in full["ranges"])
    assert full["drawings"]  # skrip zigzag menggambar polyline dan label
    light = li.draw(view, active, light_only=True)
    assert light["ranges"] == [] and light["drawings"] == []
    assert [row["id"] for row in light["overlays"]] == ["i1-0"]  # hanya garis ringan yang ikut tiap detik
    tail = li.tails(light, 4)
    assert tail == [{"id": "i1-0", "data": full["overlays"][0]["data"][-4:]}]


def test_session_profile_says_why_when_the_session_has_no_one_minute_candles(folder):
    view = sv.load_view(folder, chart_minutes=5, max_bars=200)
    view["identity"]["base_minutes"] = 5
    assert sv.minute_rows(view) == []
    drawn = li.draw(view, items("session", "ema"))
    entry = drawn["legend"][0]
    assert entry["problem"] and "candle dasar 1 menit" in entry["detail"] and drawn["ranges"] == []
    assert drawn["overlays"]  # garis lain tetap digambar


def test_flow_indicators_refuse_when_any_candle_lacks_taker_volume(folder):
    view = sv.load_view(folder, chart_minutes=5, max_bars=50)
    view["candles"][3] = {**view["candles"][3], "taker_buy_base": None}
    assert "taker_buy_base" not in li.frame(view).columns
    drawn = li.draw(view, items("aggression"))
    assert drawn["legend"][0]["problem"]


def test_stamp_changes_only_when_candles_change_and_structure_tracks_panes(folder):
    view = sv.load_view(folder, chart_minutes=5, max_bars=200)
    again = sv.load_view(folder, chart_minutes=5, max_bars=200)
    assert li.stamp(view) == li.stamp(again)
    shorter = {**view, "candles": view["candles"][:-1]}
    assert li.stamp(shorter) != li.stamp(view)
    one = li.structure(li.draw(view, items("ema", "rsi"), first_pane=0))
    two = li.structure(li.draw(view, items("ema", "rsi"), first_pane=2))
    assert one != two


def test_saved_list_is_cleaned_and_empty_chart_keeps_the_legend(folder):
    raw = [
        {"key": "ema", "params": {"period": 50}, "visible": False},
        {"key": "gex"},  # tidak tersedia di chart live
        {"key": "tidak_ada"},
        "rusak",
        {"key": "rsi", "params": {"period": "abc"}},  # angka salah: dibuang
        {"key": "session"},
        {"key": "session"},  # sekali pasang
    ]
    active = li.clean_items(raw)
    assert [(item["id"], item["key"], item["visible"]) for item in active] == [
        ("i1", "ema", False),
        ("i2", "session", True),
    ]
    assert active[0]["params"]["period"] == 50
    assert li.clean_items("bukan daftar") == [] and len(li.clean_items([{"key": "ema"}] * 50)) == li.MAX_ITEMS
    view = sv.load_view(folder, chart_minutes=5, max_bars=200)
    empty = {**view, "candles": [], "forming": None}
    drawn = li.draw(empty, active)
    assert [row["id"] for row in drawn["legend"]] == ["i1", "i2"] and drawn["overlays"] == []
    assert li.draw(view, []) == {
        "legend": [],
        "overlays": [],
        "drawings": [],
        "ranges": [],
        "opens": [],
        "notes": [],
        "session_gap": 0,  # profil session tidak dipasang: tidak ada jarak antar session
        "session_gap_start": 0,
        "session_gap_end": 0,
    }
