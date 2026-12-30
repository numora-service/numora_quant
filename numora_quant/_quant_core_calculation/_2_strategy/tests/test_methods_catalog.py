"""Katalog Method Library: isinya konsisten dengan repo, dan teks layar tidak mengarang putusan."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from numora_quant._quant_core_calculation._2_strategy.methods import catalog as mc
from numora_quant._quant_core_calculation._2_strategy.strategies import STRATEGY_REGISTRY

REPO = Path(__file__).resolve().parents[4]
BASE = mc.get_method("tsmom")
PLANNED = mc.get_method("carry_basis")


def changed(spec: mc.MethodSpec = BASE, **fields: object) -> mc.MethodSpec:
    return dataclasses.replace(spec, **fields)  # type: ignore[arg-type]


# ---------------------------------------------------------------------- isi katalog terhadap repo
def test_katalog_bawaan_lolos_validasi_dan_key_unik():
    mc.validate_catalog()
    keys = [m.key for m in mc.METHODS]
    assert len(keys) == len(set(keys)) == 17


@pytest.mark.parametrize("method", [m for m in mc.METHODS if m.status == mc.STATUS_AVAILABLE], ids=lambda m: m.key)
def test_metode_tersedia_menunjuk_berkas_yang_benar_benar_ada(method):
    for path in (*method.modules, *method.tests, method.doc):
        assert (REPO / path).is_file(), f"{method.key}: {path} tidak ada"


@pytest.mark.parametrize("method", mc.METHODS, ids=lambda m: m.key)
def test_dokumen_tiap_metode_ada_dan_rujukan_berupa_https(method):
    assert (REPO / method.doc).is_file()
    assert all(ref.url.startswith("https://") and ref.text for ref in method.references)


def test_nama_strategi_di_katalog_terdaftar_di_registry():
    named = {m.key: m.strategy for m in mc.METHODS if m.strategy}
    assert named == {"tsmom": "tsmom", "meta_labeling": "meta_impas_tsmom"}
    assert set(named.values()) <= set(STRATEGY_REGISTRY)


def test_metode_dari_prompt_induk_semuanya_ada():
    wanted = {
        "tsmom",
        "meta_labeling",
        "triple_barrier",
        "garch",
        "har",
        "pairs_kalman",
        "hrp_markowitz",
        "carry_basis",
        "wasserstein_profile",
    }
    assert wanted <= {m.key for m in mc.METHODS}


def test_metode_tick_dan_opsi_berstatus_blocked_dan_tidak_menunjuk_kode():
    tier5 = [m for m in mc.METHODS if m.tier == 5]
    assert {m.key for m in tier5} == {"vpin", "order_book_imbalance", "gamma_exposure"}
    for m in tier5:
        assert m.status == mc.STATUS_BLOCKED and m.blocker and not m.modules and not m.tests and not m.strategy


def test_tier_1_dan_2_semuanya_tersedia():
    assert {m.status for m in mc.METHODS if m.tier in (1, 2)} == {mc.STATUS_AVAILABLE}
    assert [m.key for m in mc.METHODS if m.status == mc.STATUS_PLANNED] == ["carry_basis"]


@pytest.mark.parametrize(
    "key, text", [("garch", "BELUM dinilai pada data asli"), ("wasserstein_profile", "BELUM dinilai sebagai sinyal")]
)
def test_metode_yang_belum_dinilai_pada_data_asli_mengatakannya(key, text):
    assert text in mc.get_method(key).limits


def test_portofolio_tersedia_tetapi_kosong():
    m = mc.get_method("hrp_markowitz")
    assert m.status == mc.STATUS_AVAILABLE and not m.blocker and m.doc == "docs/PORTFOLIO.md"
    assert "KOSONG" in m.reading and "dua strategi LAYAK" in m.limits


def test_carry_basis_punya_data_funding_tetapi_belum_ada_strategi():
    m = mc.get_method("carry_basis")
    assert m.status == mc.STATUS_PLANNED and not m.strategy and not m.modules
    assert "Strategi carry belum ditulis" in m.blocker and "sudah ada" in m.data
    assert "T000020" in m.limits and "T000021" in m.limits and m.doc == "docs/DATA_FUNDING.md"


def test_meta_labeling_menyebut_catatan_uji_dan_hasilnya():
    m = mc.get_method("meta_labeling")
    assert "T000018" in m.limits and "T000019" in m.limits and "tidak membantu" in m.limits
    assert "T000022" in m.limits and "T000023" in m.limits and "titik impas" in m.reading
    assert m.strategy == "meta_impas_tsmom"
    pbo = mc.get_method("pbo")
    assert "T000021" in pbo.limits and "tidak menambah hitungan pengujian" in pbo.limits


def test_katalog_tidak_menjanjikan_hasil():
    banned = ("pasti untung", "dijamin", "terbukti menguntungkan", "profit")
    for m in mc.METHODS:
        text = " ".join((m.purpose, m.reading, m.limits)).lower()
        assert not any(word in text for word in banned), m.key


# ---------------------------------------------------------------------- validasi
@pytest.mark.parametrize(
    ("spec", "message"),
    [
        (changed(key=""), "key metode tidak sah"),
        (changed(key="TSMOM"), "key metode tidak sah"),
        (changed(key="ts mom"), "key metode tidak sah"),
        (changed(key="ts-mom"), "key metode tidak sah"),
        (changed(tier=0), "tier 0 tidak dikenal"),
        (changed(tier=6), "tier 6 tidak dikenal"),
        (changed(status="SIAP"), "status 'SIAP' tidak dikenal"),
        (changed(name=" "), "name kosong"),
        (changed(category=""), "category kosong"),
        (changed(purpose=""), "purpose kosong"),
        (changed(reading=" "), "reading kosong"),
        (changed(limits=""), "limits kosong"),
        (changed(data=""), "data kosong"),
        (changed(modules=()), "wajib menyebut letak kode dan tesnya"),
        (changed(tests=()), "wajib menyebut letak kode dan tesnya"),
        (changed(blocker="belum ada"), "tidak boleh punya penghalang"),
        (changed(PLANNED, blocker=" "), "wajib menyebut apa yang belum ada"),
        (changed(PLANNED, modules=("a.py",)), "tidak boleh menunjuk kode"),
        (changed(PLANNED, tests=("t.py",)), "tidak boleh menunjuk kode"),
        (changed(PLANNED, strategy="tsmom"), "tidak boleh menunjuk kode"),
        (changed(PLANNED, tier=5), "harus BLOCKED"),
        (changed(references=(mc.Reference("Makalah", "http://contoh.org"),)), "URL https"),
        (changed(references=(mc.Reference(" ", "https://contoh.org"),)), "URL https"),
    ],
)
def test_katalog_yang_bertentangan_ditolak(spec, message):
    with pytest.raises(mc.CatalogError, match=message):
        mc.validate_catalog([spec])


def test_key_ganda_ditolak_dan_katalog_kosong_diterima():
    with pytest.raises(mc.CatalogError, match="key metode ganda: tsmom"):
        mc.validate_catalog([BASE, BASE])
    mc.validate_catalog([])


@pytest.mark.parametrize("status", [mc.STATUS_PLANNED, mc.STATUS_NEEDS_DATA, mc.STATUS_BLOCKED])
def test_tiap_status_selain_tersedia_wajib_punya_penghalang(status):
    spec = changed(PLANNED, status=status, tier=5 if status == mc.STATUS_BLOCKED else 1)
    mc.validate_catalog([spec])
    with pytest.raises(mc.CatalogError, match="wajib menyebut apa yang belum ada"):
        mc.validate_catalog([changed(spec, blocker="")])


# ---------------------------------------------------------------------- teks untuk layar
def test_ringkasan_menjumlah_per_status():
    s = mc.summary_fields()
    assert s == {"total": "17", "available": "12", "planned": "1", "needs_data": "1", "blocked": "3"}
    assert sum(int(s[k]) for k in ("available", "planned", "needs_data", "blocked")) == int(s["total"])


def test_baris_tier_lengkap_dan_jumlahnya_cocok():
    rows = mc.tier_rows()
    assert [r["tier"] for r in rows] == ["1", "2", "3", "4", "5"]
    assert [r["count"] for r in rows] == ["8", "3", "1", "2", "3"]
    assert all(r["title"] and r["note"] for r in rows)
    assert all(isinstance(v, str) for r in rows for v in r.values())


def test_baris_metode_urut_tier_dan_urutan_katalog():
    rows = mc.method_rows({})
    assert [r["key"] for r in rows] == mc.method_keys()
    assert [r["tier"] for r in rows] == sorted(r["tier"] for r in rows)
    assert rows[0]["key"] == "tsmom" and rows[-1]["key"] == "gamma_exposure"
    tier1 = [m.key for m in mc.METHODS if m.tier == 1]
    assert [r["key"] for r in rows[: len(tier1)]] == tier1
    assert set(rows[0]) == {"key", "tier", "name", "category", "status", "purpose", "verdict"}
    assert all(isinstance(v, str) for r in rows for v in r.values())


def test_putusan_hanya_untuk_strategi_dan_hanya_dari_argumen():
    by_key = {r["key"]: r["verdict"] for r in mc.method_rows({})}
    strategies = {"tsmom", "meta_labeling"}
    assert all(by_key[k] == mc.NOT_TESTED for k in strategies)
    assert all(v == mc.NOT_A_STRATEGY for k, v in by_key.items() if k not in strategies)

    given = {"tsmom": "BELUM LAYAK", "garch": "LAYAK", "donchian_breakout": "LAYAK"}
    by_key = {r["key"]: r["verdict"] for r in mc.method_rows(given)}
    assert by_key["tsmom"] == "BELUM LAYAK"
    assert by_key["garch"] == mc.NOT_A_STRATEGY  # bukan strategi: putusan orang lain tidak menempel
    assert "LAYAK" not in by_key.values()

    assert mc.method_rows({"tsmom": ""})[0]["verdict"] == mc.NOT_TESTED


def test_detail_metode_tersedia():
    shown = mc.method_detail("tsmom", {"tsmom": "BELUM LAYAK"})
    f = shown["fields"]
    assert shown["found"] is True
    assert f["tier"] == "Tier 1: Satu aset, candle yang sudah ada"
    assert f["status"] == mc.STATUS_AVAILABLE and f["blocker"] == ""
    assert f["strategy"] == "tsmom" and f["verdict"] == "BELUM LAYAK"
    assert f["purpose"] == BASE.purpose and f["reading"] == BASE.reading and f["limits"] == BASE.limits
    assert f["data"] == BASE.data and f["doc"] == BASE.doc and f["name"] == BASE.name
    assert shown["modules"] == list(BASE.modules) and shown["tests"] == list(BASE.tests)
    assert shown["references"] == [{"text": r.text, "url": r.url} for r in BASE.references]
    assert all(isinstance(v, str) for v in f.values())


def test_detail_metode_blocked_dan_bukan_strategi():
    shown = mc.method_detail("vpin", {"tsmom": "LAYAK"})
    f = shown["fields"]
    assert f["status"] == mc.STATUS_BLOCKED and "BLOCKED" in f["blocker"]
    assert f["strategy"] == mc.EMPTY and f["verdict"] == mc.NOT_A_STRATEGY
    assert shown["modules"] == [] and shown["tests"] == []
    assert f["tier"].startswith("Tier 5: ") and f["tier_note"] == mc.TIERS[5][1]


@pytest.mark.parametrize("key", ["", "tidak_ada", "TSMOM"])
def test_detail_key_tidak_dikenal_kosong_bukan_galat(key):
    assert mc.method_detail(key, {}) == {"found": False, "fields": {}, "modules": [], "tests": [], "references": []}
    with pytest.raises(KeyError):
        mc.get_method(key)


def test_katalog_tidak_mengimpor_mesin_backtest_atau_ui():
    source = (REPO / "numora_quant/_quant_core_calculation/_2_strategy/methods/catalog.py").read_text()
    for banned in ("_3_backtest", "reflex", "plotly", "_quant_core_visual"):
        assert f"import {banned}" not in source and f"from .{banned}" not in source and f"..{banned}" not in source


def test_tracker_tidak_terbaca_putusan_tidak_diketahui_bukan_belum_diuji():
    """`None` = tracker gagal dibaca. Itu berbeda dari tracker terbaca yang memang belum punya hasil (`{}`)."""
    unknown = {r["key"]: r["verdict"] for r in mc.method_rows(None)}
    assert unknown["tsmom"] == mc.UNKNOWN_VERDICT != mc.NOT_TESTED
    assert unknown["garch"] == mc.NOT_A_STRATEGY
    assert mc.method_detail("tsmom", None)["fields"]["verdict"] == mc.UNKNOWN_VERDICT
    assert mc.method_detail("vpin", None)["fields"]["verdict"] == mc.NOT_A_STRATEGY
    assert {r["key"]: r["verdict"] for r in mc.method_rows({})}["tsmom"] == mc.NOT_TESTED
