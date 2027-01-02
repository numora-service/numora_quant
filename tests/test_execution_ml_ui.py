"""Uji impor dan pembangunan pohon komponen halaman Execution (tanpa `reflex run`)."""

from __future__ import annotations

from numora_quant._quant_core_visual._4_execution_n_paper_trade import _states, index


def test_execution_page_and_ml_panel_build():
    """Halaman Execution, kartu Umum di dock Indikator profil, dan panel Indikator ML terbangun tanpa galat."""
    fields = _states.Execution_State.get_fields()
    assert fields["Show_ML_Bounds"].default is False and fields["ML_Open"].default is False
    assert fields["General_Tab"].default == _states.GENERAL_TABS[0]
    assert "ML" not in _states.GENERAL_TABS and "Simpan" in _states.GENERAL_TABS  # ML punya tombol sendiri
    assert "Prediksi volatilitas" not in str(index._general_card())

    card_comp = index._ml_panel()
    assert "Prediksi volatilitas sesi ini" in str(card_comp) and "Garis batas gerak (bukan target)" in str(card_comp)
    usage_comp = index._usage()
    page_comp = index.index if not callable(index.index) else index.index()
    assert card_comp is not None
    assert usage_comp is not None
    assert page_comp is not None


def test_wheel_zoom_and_position_switches():
    """Zoom roda mouse dan garis posisi adalah saklar biasa (ikut kunci chart), keduanya menyala sejak awal."""
    fields = _states.Execution_State.get_fields()
    assert fields["Wheel_Zoom"].default is True and fields["Show_Lines"].default is True
    assert "Wheel_Zoom" in _states.FLAGS and "Show_Lines" in _states.FLAGS
    assert all(name in fields for name in _states.FLAGS)
    assert index.settings_dock() is not None
