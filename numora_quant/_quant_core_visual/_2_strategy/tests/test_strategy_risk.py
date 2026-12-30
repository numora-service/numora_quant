"""Periksa keadaan tab dan data Plotly tanpa server atau data pasar."""

import asyncio

import pytest

from numora_quant._quant_core_calculation._3_backtest_n_optimizing import archive
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import risk_view as rv
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import strategy_view as stv
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.tests.test_risk_view import NAME, make_run
from numora_quant._quant_core_visual._2_strategy import _risk_charts as charts
from numora_quant._quant_core_visual._2_strategy._risk_charts import PLOT_CONFIG
from numora_quant._quant_core_visual._2_strategy._states import Strategy_State


@pytest.fixture
def state(tmp_path, monkeypatch):
    """Pakai hanya katalog dan Parquet buatan. Tidak ada tracker di disk."""
    catalog = stv.build_catalog(records=[make_run(tmp_path)])
    monkeypatch.setattr(stv, "build_catalog", lambda: catalog)
    monkeypatch.setattr(archive, "DEFAULT_RUNS_ROOT", tmp_path)
    obj = Strategy_State(_reflex_internal_init=True)
    obj.on_load()
    return obj


def test_lazy_detail(state):
    assert not state.Has_Equity
    assert not state.Risk_Rows
    assert state.Risk_Names == [NAME]
    assert PLOT_CONFIG["scrollZoom"] is False
    state.open_detail(NAME)
    assert state.Has_Equity and "T000001" in state.Equity_Note
    assert list(state.Equity_Figure.data[0].y) == [100, 90, 72, 110]
    assert list(state.Equity_Figure.data[1].y) == pytest.approx([0, 10, 28, 0])
    state.set_sub_tab("Daftar")
    assert not state.Has_Equity and not state.Equity_Figure.data


def test_simulate_and_clear(state):
    state.set_risk("name", "../outside")
    assert state.Risk_Name == NAME
    state.set_risk("paths", "100")
    state.set_risk("block", "")
    state.set_risk("method", "iid")
    assert not state.Risk_Settings and not state.Risk_Figure.data
    asyncio.run(Strategy_State.simulate.fn(state))
    assert not state.Risk_Busy and not state.Risk_Error
    assert "100 jalur" in state.Risk_Settings and "iid" in state.Risk_Settings
    traces = {trace.name: trace for trace in state.Risk_Figure.data if trace.name}
    assert {"P5–P95", "P25–P75", "P50", "Urutan asli", "Sebaran hasil akhir"} <= set(traces)
    assert state.Risk_Headline and [row["topik"] for row in state.Risk_Conclusion][0] == "Hasil akhir"
    assert list(traces["Urutan asli"].y) == pytest.approx([0, -10, -28, 10])
    # Batang sebaran: semua jalur terhitung, dan analisisnya memakai angka yang sama dengan tabel peluang.
    assert sum(traces["Sebaran hasil akhir"].x) == pytest.approx(100)
    areas = {row["topik"]: row["isi"] for row in state.Risk_Analysis}
    assert state.Risk_Probabilities[0]["peluang"] in areas["Area merah"]
    state.set_risk("seed", "-3")
    assert not state.Risk_Figure.data and not state.Risk_Rows and not state.Risk_Source
    assert not state.Risk_Headline and not state.Risk_Conclusion and not state.Risk_Analysis
    asyncio.run(Strategy_State.simulate.fn(state))
    assert "Seed" in state.Risk_Error and not state.Risk_Busy
    state._clear("Tracker rusak")
    assert not state.Risk_Error and not state.Risk_Names


def test_discard_stale_result(state, monkeypatch):
    async def reload_while_busy(*args, **kwargs):
        assert state.Risk_Busy
        state.reload()
        return {"settings": "hasil lama"}

    monkeypatch.setattr(asyncio, "to_thread", reload_while_busy)
    asyncio.run(Strategy_State.simulate.fn(state))
    assert not state.Risk_Settings and not state.Risk_Busy


def test_recover_from_error(state, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("lokasi privat")

    monkeypatch.setattr(rv, "monte_carlo_view", fail)
    asyncio.run(Strategy_State.simulate.fn(state))
    assert not state.Risk_Busy and state.Risk_Error and "privat" not in state.Risk_Error


def test_hover_box_is_dark_on_every_chart():
    """Latar kartu bening: tanpa warna sendiri, kotak keterangan "x unified" tampil putih dengan teks terang."""
    fan = {"trade": [0, 1], "actual": [0.0, 1.0], **{f"p{q}": [0.0, 1.0] for q in (5, 25, 50, 75, 95)}}
    figures = [
        charts.equity_figure({"time": ["2026-01-01 08:00:00"], "equity": [100.0], "drawdown": [0.0]}),
        charts.portfolio_figure({"time": ["2026-01-01 08:00:00"], "index": [100.0]}),
        charts.fan_figure(fan),
        charts.fan_figure({}),
    ]
    for fig in figures:
        assert fig.layout.paper_bgcolor == "rgba(0,0,0,0)" and fig.layout.hovermode == "x unified"
        red, green, blue, alpha = (float(x) for x in fig.layout.hoverlabel.bgcolor[5:-1].split(","))
        assert max(red, green, blue) < 60 and alpha > 0.9  # gelap dan hampir tidak tembus
        assert fig.layout.hoverlabel.font.color == charts.HOVER_TEXT == "#f6f8fc"


def test_spread_bars_share_the_axis_and_split_at_zero():
    fan = {"trade": [0.0, 1.0, 2.0], "actual": [0.0, 80.0, 5.0]}
    fan.update({f"p{q}": [0.0, q / 10 - 5, q / 5 - 10] for q in (5, 25, 50, 75, 95)})
    spread = {
        "edges": [-20.0, -10.0, 0.0, 10.0, 20.0],
        "count": [1, 3, 5, 0],
        "share_pct": [11.1, 33.3, 55.6, 0.0],
        "positive": [False, False, True, True],
        "step": 10.0,
    }
    sample = {"trade": [0.0, 1.0, 2.0], "paths": [[0.0, -3.0, -15.0], [0.0, 2.0, 5.0]], "positive": [False, True]}
    fig = charts.fan_figure(fan, spread, sample)
    bar = next(trace for trace in fig.data if trace.type == "bar")
    assert bar.orientation == "h" and bar.yaxis == "y2" and fig.layout.yaxis2.matches == "y"
    assert list(bar.y) == [-15.0, -5.0, 5.0, 15.0] and list(bar.x) == spread["share_pct"]
    assert [charts.LOSS_RGB in c for c in bar.marker.color] == [True, True, False, False]
    assert [charts.GAIN_RGB in c for c in bar.marker.color] == [False, False, True, True]
    assert list(bar.text) == ["11,1%", "33,3%", "55,6%", ""]  # batang kosong tanpa tulisan
    assert bar.hoverinfo == "skip"
    # Sumbu tegak memuat semua batang dan dilebarkan sampai urutan asli (80%) ikut terlihat.
    low, high = fig.layout.yaxis.range
    assert low < -20 and high > 80
    paths = [trace for trace in fig.data if trace.type == "scatter" and trace.hoverinfo == "skip" and len(trace.x) > 1]
    assert [list(trace.y) for trace in paths] == [[0.0, -3.0, -15.0, None], [0.0, 2.0, 5.0, None]]
    assert {"Berakhir untung", "Berakhir rugi atau impas"} <= {trace.name for trace in fig.data}
    assert fig.layout.hoverlabel.bgcolor == charts.HOVER_BG


def test_fan_without_spread_still_draws():
    fan = {"trade": [0.0, 1.0], "actual": [0.0, 1.0]}
    fan.update({f"p{q}": [0.0, 1.0] for q in (5, 25, 50, 75, 95)})
    assert len(charts.fan_figure(fan).data) == 6
    assert not charts.fan_figure({}).data
