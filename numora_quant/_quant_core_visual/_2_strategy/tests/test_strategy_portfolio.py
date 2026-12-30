"""Tampilan Portofolio: tidak boleh meninggalkan kurva lama saat putusan berubah."""

from numora_quant._quant_core_calculation._3_backtest_n_optimizing import archive
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import strategy_view as stv
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.checklist import VERDICT_NO
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.tests.test_portfolio import catalog, make_records
from numora_quant._quant_core_visual._2_strategy._risk_charts import PLOT_CONFIG
from numora_quant._quant_core_visual._2_strategy._states import SUB_TABS, Strategy_State


def test_portfolio_state(tmp_path, monkeypatch):
    records = make_records(tmp_path)
    initial = catalog(records)
    records[-1]["verdict"] = VERDICT_NO
    updated = catalog(records)
    monkeypatch.setattr(archive, "DEFAULT_RUNS_ROOT", tmp_path)
    monkeypatch.setattr(stv, "build_catalog", lambda: initial)
    state = Strategy_State(_reflex_internal_init=True)
    state.on_load()
    assert SUB_TABS == ["Daftar", "Detail", "Simulasi", "Bandingkan", "Metode", "Portofolio"]
    assert not state.Portfolio_Ready
    state.set_sub_tab("Portofolio")
    assert state.Portfolio_Ready and state.Portfolio_Choices
    assert state.Portfolio_Rows[0]["weight"] == "50,00%"
    assert PLOT_CONFIG["scrollZoom"] is False
    assert len(state.Portfolio_Figure.data[0].x) == 3
    state.set_portfolio_method("hrp")
    assert state.Portfolio_Rows[0]["weight"] == "80,00%"
    state.set_portfolio_method("terbaik")
    assert state.Portfolio_Method == "hrp"
    monkeypatch.setattr(stv, "build_catalog", lambda: updated)
    state.reload()
    assert not state.Portfolio_Ready and not state.Portfolio_Choices
    assert not state.Portfolio_Rows and not state.Portfolio_Summary and not state.Portfolio_Figure.data
    assert state.Portfolio_Excluded[0]["verdict"] == VERDICT_NO
    state.set_sub_tab("Daftar")
    assert not state.Portfolio_Message and not state.Portfolio_Excluded


def test_empty_tracker(monkeypatch):
    original = stv.build_catalog(records=[])
    monkeypatch.setattr(stv, "build_catalog", lambda: original)
    state = Strategy_State(_reflex_internal_init=True)
    state.on_load()
    state.set_sub_tab("Portofolio")
    assert "Belum ada strategi" in state.Portfolio_Message
    assert all(row["verdict"] == "-" for row in state.Portfolio_Excluded)
    assert not state.Portfolio_Figure.data
    state._clear("Berkas rusak")
    assert not state.Portfolio_Excluded and not state.Portfolio_Message
