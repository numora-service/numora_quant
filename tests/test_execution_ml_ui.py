"""Uji impor dan pembangunan pohon komponen halaman Execution (tanpa `reflex run`)."""

from __future__ import annotations

from numora_quant._quant_core_visual._4_execution_n_paper_trade import _states, index


def test_execution_page_and_ml_subtab_build():
    """Halaman Execution dan kartu Indikator chart (dengan sub-tab Volatilitas ML) terbangun tanpa galat."""
    fields = _states.Execution_State.get_fields()
    assert fields["Show_ML_Bounds"].default is False
    assert fields["Indicator_Tab"].default == _states.INDICATOR_TABS[0]
    assert "Volatilitas ML" in _states.INDICATOR_TABS

    card_comp = index._indicator_card()
    usage_comp = index._usage()
    page_comp = index.index if not callable(index.index) else index.index()
    assert card_comp is not None
    assert usage_comp is not None
    assert page_comp is not None
