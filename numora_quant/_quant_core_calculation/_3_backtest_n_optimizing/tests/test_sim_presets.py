"""Periksa setting indikator bernama chart Simulasi: simpan, baca, muat, hapus, dan penolakannya."""

import json

import pytest

from numora_quant._quant_core_calculation._3_backtest_n_optimizing import sim_presets as sp
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import sim_view as sv


def active():
    """Indikator bawaan (garis strategi, volume, profil session) ditambah EMA 50 dan RSI yang disembunyikan."""
    items = sv.default_active("donchian_breakout")
    items.append(sv.new_item("ema", items, {"period": "50"}))
    items.append({**sv.new_item("rsi", items), "visible": False})
    return items


def test_names_are_trimmed_and_bounded():
    assert sp.clean_name("  EMA   pagi ") == "EMA pagi"
    for bad in ("", "   ", None):
        with pytest.raises(sp.PresetError, match="Isi nama"):
            sp.clean_name(bad)
    with pytest.raises(sp.PresetError, match=f"{sp.MAX_NAME} huruf"):
        sp.clean_name("x" * (sp.MAX_NAME + 1))


def test_pack_keeps_lines_and_skips_profiles_and_the_strategy():
    packed = sp.pack(active())
    assert [row["key"] for row in packed] == ["volume", "ema", "rsi"]
    assert packed[1]["params"]["period"] == 50 and packed[2]["visible"] is False
    assert all(set(row) == {"key", "params", "visible"} for row in packed)  # nomor isi tidak ikut disimpan


def test_save_read_overwrite_and_delete(tmp_path):
    path = tmp_path / "settings" / "sets.json"
    assert sp.read_sets(path) == {} and sp.names(path) == []  # berkas belum ada
    assert sp.save_set(" EMA pagi ", active(), path) == ["EMA pagi"]
    assert sp.save_set("Kedua", active()[:4], path) == ["EMA pagi", "Kedua"]
    assert [row["key"] for row in sp.read_sets(path)["Kedua"]] == ["volume", "ema"]
    assert sp.save_set("EMA pagi", active()[:4], path) == ["EMA pagi", "Kedua"]  # nama sama ditimpa
    assert len(sp.read_sets(path)["EMA pagi"]) == 2
    assert not list(path.parent.glob("*.tmp")) and json.loads(path.read_text(encoding="utf-8"))
    assert sp.delete_set("tidak ada", path) == ["EMA pagi", "Kedua"]
    assert sp.delete_set("EMA pagi", path) == ["Kedua"] and sp.names(path) == ["Kedua"]


def test_save_refuses_an_empty_choice_and_too_many(tmp_path, monkeypatch):
    path = tmp_path / "sets.json"
    only_profiles = [item for item in active() if item["key"] in sp.SKIPPED_KEYS]
    with pytest.raises(sp.PresetError, match="Belum ada indikator"):
        sp.save_set("kosong", only_profiles, path)
    with pytest.raises(sp.PresetError, match="Isi nama"):
        sp.save_set("", active(), path)
    assert not path.exists()
    monkeypatch.setattr(sp, "MAX_ITEMS", 2)
    with pytest.raises(sp.PresetError, match="Paling banyak 2 indikator"):
        sp.save_set("banyak", active(), path)
    monkeypatch.setattr(sp, "MAX_ITEMS", 40)
    monkeypatch.setattr(sp, "MAX_SETS", 1)
    sp.save_set("satu", active(), path)
    sp.save_set("satu", active(), path)  # menimpa tetap boleh
    with pytest.raises(sp.PresetError, match="Paling banyak 1 setting"):
        sp.save_set("dua", active(), path)


def test_apply_replaces_lines_and_keeps_profiles_and_the_strategy(tmp_path):
    path = tmp_path / "sets.json"
    sp.save_set("EMA", active(), path)
    now = sv.default_active("donchian_breakout")
    now.append(sv.new_item("atr", now))
    now = sv.place_range(now, "", 1_704_067_200_000, 1_704_067_200_000 + 6 * 3_600_000)
    out, notes = sp.apply_set("EMA", now, path)
    assert notes == []
    assert [item["key"] for item in out] == ["strategy", "session", "range", "volume", "ema", "rsi"]
    assert out[0] == now[0] and out[1]["params"] == next(i for i in now if i["key"] == "session")["params"]
    assert out[4]["params"]["period"] == 50 and out[5]["visible"] is False
    assert len({item["id"] for item in out}) == len(out)  # nomor isi tidak bentrok
    with pytest.raises(sp.PresetError, match="sudah tidak ada"):
        sp.apply_set("lain", now, path)


def test_apply_skips_what_the_catalog_no_longer_knows(tmp_path):
    path = tmp_path / "sets.json"
    rows = [
        {"key": "skrip_yang_dihapus", "params": {}, "visible": True},
        {"key": "ema", "params": {"period": 0}, "visible": True},  # angka tidak lagi sah
        {"key": "session", "params": {}, "visible": True},  # profil di berkas lama tidak dipasang
        {"key": "ema", "params": "rusak"},  # angka rusak = bawaan
    ]
    path.write_text(json.dumps({"Lama": rows, "bukan daftar": 3}), encoding="utf-8")
    assert sp.names(path) == ["Lama"]
    out, notes = sp.apply_set("Lama", [], path)
    assert [item["key"] for item in out] == ["ema"] and out[0]["params"]["period"] == 20 and out[0]["visible"] is True
    assert len(notes) == 1 and "2 indikator dilewati" in notes[0] and "skrip_yang_dihapus" in notes[0]


def test_a_broken_file_is_refused_with_a_message(tmp_path):
    path = tmp_path / "sets.json"
    path.write_text("{bukan json", encoding="utf-8")
    with pytest.raises(sp.PresetError, match="tidak terbaca"):
        sp.read_sets(path)
    with pytest.raises(sp.PresetError, match="tidak terbaca"):
        sp.save_set("x", active(), path)
    assert path.read_text(encoding="utf-8") == "{bukan json"  # berkas rusak tidak ditimpa diam-diam
    path.write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(sp.PresetError, match="bukan daftar bernama"):
        sp.names(path)
    blocked = tmp_path / "berkas"
    blocked.write_text("x", encoding="utf-8")
    with pytest.raises(sp.PresetError, match="tidak bisa disimpan"):
        sp.save_set("x", active(), blocked / "sets.json")
