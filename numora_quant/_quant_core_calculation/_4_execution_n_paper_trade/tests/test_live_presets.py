"""Simpanan bernama chart live (`live_presets`): simpan, muat, hapus, dan berkas rusak. Hanya menulis ke tmp_path."""

import json

import pytest

from numora_quant._quant_core_calculation._4_execution_n_paper_trade import live_presets as presets

ITEMS = [{"id": "i1", "key": "ema", "params": {"period": 20}, "visible": False}]
SETTINGS = {"Show_Volume": False, "Max_Bars": "300"}


def test_save_load_delete_round_trip(tmp_path):
    path = tmp_path / "sets.json"
    assert presets.names(path) == []
    assert presets.save_set("  harian   pagi ", SETTINGS, ITEMS, path) == ["harian pagi"]
    data = presets.load_set("harian pagi", path)
    assert data["settings"] == SETTINGS
    assert data["items"] == [{"key": "ema", "params": {"period": 20}, "visible": False}]  # id chart tidak ikut
    presets.save_set("harian pagi", {"Show_Volume": True}, [], path)  # nama sama ditimpa
    assert presets.load_set("harian pagi", path) == {"settings": {"Show_Volume": True}, "items": []}
    assert presets.delete_set("harian pagi", path) == [] and presets.delete_set("tidak ada", path) == []
    with pytest.raises(presets.PresetError, match="sudah tidak ada"):
        presets.load_set("harian pagi", path)


def test_bad_names_limits_and_broken_files_are_refused_with_a_message(tmp_path):
    path = tmp_path / "sets.json"
    with pytest.raises(presets.PresetError, match="Isi nama"):
        presets.save_set("   ", SETTINGS, ITEMS, path)
    with pytest.raises(presets.PresetError, match="paling panjang"):
        presets.save_set("x" * (presets.MAX_NAME + 1), SETTINGS, ITEMS, path)
    with pytest.raises(presets.PresetError, match="Paling banyak"):
        presets.save_set("a", SETTINGS, ITEMS * (presets.MAX_ITEMS + 1), path)
    for index in range(presets.MAX_SETS):
        presets.save_set(f"s{index}", SETTINGS, ITEMS, path)
    with pytest.raises(presets.PresetError, match="Hapus satu dulu"):
        presets.save_set("satu lagi", SETTINGS, ITEMS, path)
    path.write_text("bukan json", encoding="utf-8")
    with pytest.raises(presets.PresetError, match="tidak terbaca"):
        presets.read_sets(path)
    path.write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(presets.PresetError, match="bukan daftar bernama"):
        presets.read_sets(path)


def test_hand_edited_content_is_cleaned(tmp_path):
    path = tmp_path / "sets.json"
    raw = {
        "a": {"settings": {"Show_Volume": True, "Max_Bars": "300", "angka": 5, "panjang": "x" * 99}, "items": "bukan"},
        "b": "bukan isi",
        "c": {"items": [{"key": "ema"}, {"tanpa": "kunci"}, 7]},
    }
    path.write_text(json.dumps(raw), encoding="utf-8")
    sets = presets.read_sets(path)
    assert list(sets) == ["a", "c"]
    assert sets["a"] == {"settings": {"Show_Volume": True, "Max_Bars": "300"}, "items": []}
    assert sets["c"] == {"settings": {}, "items": [{"key": "ema"}]}
    assert presets.clean_settings("bukan peta") == {}
