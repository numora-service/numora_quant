"""Periksa keadaan tab dan data Plotly tanpa server atau data pasar."""

import asyncio

import pytest

from numora_quant._quant_core_calculation._3_backtest_n_optimizing import archive
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import risk_view as rv
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import strategy_view as stv
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.tests.test_risk_view import NAME, make_run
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
    assert len(state.Risk_Figure.data) == 6
    assert list(state.Risk_Figure.data[-1].y) == pytest.approx([0, -10, -28, 10])
    state.set_risk("seed", "-3")
    assert not state.Risk_Figure.data and not state.Risk_Rows and not state.Risk_Source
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
