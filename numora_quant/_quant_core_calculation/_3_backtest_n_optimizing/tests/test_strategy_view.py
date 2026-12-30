"""Katalog strategi untuk halaman Strategy (M8): pemilihan bukti, format, holdout, dan perbandingan.

Sebagian besar tes memakai catatan dan strategi buatan. Beberapa tes membaca `research/test_tracker.jsonl` asli
sebagai pengaman angka yang tampil di layar (tanpa jaringan, tanpa candle, tanpa membuka holdout).
"""

from __future__ import annotations

import copy
import json
import time
from typing import Any

import pytest

from numora_quant._quant_core_calculation._2_strategy.strategies import STRATEGY_REGISTRY
from numora_quant._quant_core_calculation._2_strategy.strategies.base import StrategySpec
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import strategy_view as sv
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.tracker import DEFAULT_TRACKER_PATH, TestTracker

# Angka buatan yang mencolok: bila muncul di layar padahal tidak boleh, gampang dicari.
SECRET_NET = -77.123456
SECRET_COST = 9876.54321
SECRET_TRADES = 4321


def fake_signals(bars, params):  # pragma: no cover - tidak pernah dipanggil oleh katalog
    raise AssertionError("katalog tidak boleh menjalankan strategi")


def spec(name: str, **kwargs: Any) -> StrategySpec:
    kwargs.setdefault("defaults", {"length": 20, "mult": 2.5, "short": True})
    kwargs.setdefault("description", f"Uraian {name}")
    kwargs.setdefault("note", f"Catatan {name}")
    return StrategySpec(name, fake_signals, **kwargs)


SPECS = {"beta": spec("beta"), "alpha": spec("alpha")}


def record(rid: str, strategy: str = "alpha", kind: str = "backtest", **changes: Any) -> dict[str, Any]:
    """Catatan hasil lengkap berbentuk seperti catatan tracker asli."""
    base: dict[str, Any] = {
        "id": rid,
        "recorded_at": "2026-12-29T09:29:08+00:00",
        "kind": kind,
        "family": "keluarga A",
        "strategy": strategy,
        "hypothesis": "Hipotesis uji",
        "n_tests": 1,
        "note": "",
        "params": {"length": 20, "mult": 2.5},
        "symbol": "BTCUSDT",
        "market": "futures",
        "timeframe_minutes": 60,
        "data_start": "2024-01-01 00:00",
        "data_end": "2026-05-01 00:00",
        "touches_holdout": False,
        "initial_equity": 10000.0,
        "fee_rate": 0.0005,
        "slippage_rate": 0.0002,
        "funding_rate_8h": 0.0,
        "risk": {"risk_per_trade": 0.005, "max_leverage": 3.0, "max_open_positions": 1},
        "n_trades": 72,
        "total_cost": 325.214,
        "p_value": 0.87448,
        "metrics": {
            "net_return_pct": -5.766,
            "net_pnl": -576.64,
            "gross_pnl": -251.43,
            "max_drawdown_pct": 10.42,
            "win_rate_pct": 37.5,
            "profit_factor": 0.717,
            "mean_r": -0.163,
            "sharpe_annual": -0.903,
            "kill_switch": True,
            "family_tests": 1,
            "all_tests": 2629,
            "p_adjusted": 0.87448,
            "p_adjusted_all": 1.0,
        },
        "stability": {"n_periods": 3, "n_positive": 1},
        "verdict": "BELUM LAYAK",
        "checklist": {
            "verdict": "BELUM LAYAK",
            "items": [
                {"name": "Tanpa look-ahead", "status": "LULUS", "detail": "tidak ada"},
                {"name": "Ada tes", "status": "PERIKSA MANUAL", "detail": "periksa sendiri"},
            ],
        },
    }
    base.update(changes)
    return base


def secret(rid: str, strategy: str = "alpha", kind: str = "backtest", **changes: Any) -> dict[str, Any]:
    """Catatan hasil dengan angka mencolok (untuk memastikan angka itu tidak bocor)."""
    metrics = {"net_return_pct": SECRET_NET, "max_drawdown_pct": 55.5, "net_pnl": -7712.3}
    return record(rid, strategy, kind, n_trades=SECRET_TRADES, total_cost=SECRET_COST, metrics=metrics, **changes)


def other(rid: str, kind: str, strategy: str | None = "alpha", n_tests: int = 1, **changes: Any) -> dict[str, Any]:
    """Catatan bukan hasil (legacy/paper/parity/model_eval), kecil seperti di tracker asli."""
    out: dict[str, Any] = {
        "id": rid,
        "recorded_at": "2026-12-29T11:47:06+00:00",
        "kind": kind,
        "family": "keluarga A",
        "strategy": strategy,
        "n_tests": n_tests,
    }
    out.update(changes)
    return out


def catalog(*records: dict[str, Any], specs: dict[str, StrategySpec] | None = None) -> dict[str, Any]:
    return sv.build_catalog(SPECS if specs is None else specs, list(records))


def entry(cat: dict[str, Any], name: str = "alpha") -> dict[str, Any]:
    return next(item for item in cat["entries"] if item["name"] == name)


def row(cat: dict[str, Any], name: str = "alpha") -> dict[str, str]:
    return next(item for item in sv.list_rows(cat) if item["name"] == name)


def dump(value: Any) -> str:
    """Semua isi keluaran sebagai satu teks, untuk mencari angka yang bocor."""
    return json.dumps(value, ensure_ascii=False, default=str)


def leaked(text: str) -> bool:
    needles = ("77,12", "77.12", "9.876", "9876", "4.321", "4321", "55,5", "7712", "7.712")
    return any(needle in text for needle in needles)


def write(path, *lines: str) -> None:
    path.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")


# ---------------------------------------------------------------------- membaca tracker
def test_berkas_tracker_tidak_ada_berarti_katalog_kosong(tmp_path):
    rows = sv.read_records(tmp_path / "tidak_ada.jsonl")
    assert rows == []
    cat = sv.build_catalog(SPECS, rows)
    assert cat["total_tests"] == 0 and cat["n_records"] == 0 and cat["families"] == []
    assert [item["name"] for item in cat["entries"]] == ["alpha", "beta"]
    assert all(item["record"] is None and item["n_tests"] == 0 and item["history"] == [] for item in cat["entries"])
    assert sv.summary_fields(cat) == {
        "strategies": "2",
        "with_result": "0",
        "total_tests": "0",
        "n_records": "0",
        "families": "-",
    }


def test_berkas_kosong_dan_baris_kosong_dilewati(tmp_path):
    path = tmp_path / "tracker.jsonl"
    write(path, "", "   ")
    assert sv.read_records(path) == []
    write(path, json.dumps(other("T1", "legacy")), "", json.dumps(other("T2", "paper")))
    assert [item["id"] for item in sv.read_records(path)] == ["T1", "T2"]


@pytest.mark.parametrize(
    "line",
    ["{bukan json", "[1, 2]", json.dumps({"id": "T1"}), json.dumps({"n_tests": 1}), '"teks"'],
    ids=["json_rusak", "daftar", "tanpa_n_tests", "tanpa_id", "teks"],
)
def test_berkas_rusak_menjadi_error_tanpa_alamat_folder(tmp_path, line):
    path = tmp_path / "rahasia_folder" / "test_tracker.jsonl"
    path.parent.mkdir()
    write(path, json.dumps(other("T1", "legacy")), line)
    with pytest.raises(sv.StrategyViewError) as caught:
        sv.read_records(path)
    message = str(caught.value)
    assert message.startswith("Catatan pengujian tidak bisa dibaca:")
    assert "test_tracker.jsonl" in message and "baris 2" in message
    assert str(tmp_path) not in message and "rahasia_folder" not in message


def test_berkas_yang_tidak_bisa_dibuka_menjadi_error_tanpa_alamat(tmp_path):
    folder = tmp_path / "rahasia_folder" / "test_tracker.jsonl"
    folder.mkdir(parents=True)  # sebuah folder, bukan berkas
    with pytest.raises(sv.StrategyViewError) as caught:
        sv.read_records(folder)
    message = str(caught.value)
    assert message == "Catatan pengujian tidak bisa dibaca (IsADirectoryError)." and str(tmp_path) not in message


@pytest.mark.parametrize(
    ("content", "kind"),
    [
        (b'{"id": "T1", "n_tests": 1, "note": "\xff\xfe"}\n', "UnicodeDecodeError"),
        (b'{"id": "T1", "n_tests": 1, "total_cost": ' + b"9" * 4350 + b"}\n", "ValueError"),
    ],
    ids=["bukan_utf8", "angka_4350_digit"],
)
def test_berkas_yang_tidak_bisa_diurai_menjadi_error_yang_aman(tmp_path, content, kind):
    path = tmp_path / "rahasia_folder" / "test_tracker.jsonl"
    path.parent.mkdir()
    path.write_bytes(content)
    with pytest.raises(sv.StrategyViewError) as caught:
        sv.read_records(path)
    message = str(caught.value)
    assert message == f"Catatan pengujian tidak bisa dibaca ({kind})."
    assert str(tmp_path) not in message and "rahasia_folder" not in message


@pytest.mark.parametrize(
    "count", [True, False, -1, "1", 1.0, None, [1]], ids=["true", "false", "negatif", "teks", "float", "null", "list"]
)
def test_n_tests_tidak_sah_ditolak_di_semua_jalur(tmp_path, count):
    bad = other("T2", "legacy", n_tests=1)
    bad["n_tests"] = count
    records = [other("T1", "legacy"), bad]
    with pytest.raises(sv.StrategyViewError, match="ke-2 punya n_tests"):
        sv.check_records(records)
    with pytest.raises(sv.StrategyViewError, match="ke-2"):
        sv.build_catalog(SPECS, records)
    path = tmp_path / "test_tracker.jsonl"
    write(path, *(json.dumps(item) for item in records))
    with pytest.raises(sv.StrategyViewError, match="tidak bisa dipercaya"):
        sv.read_records(path)


def test_n_tests_terlalu_besar_ditolak():
    sv.check_records([{"id": "T1", "n_tests": sv.MAX_COUNT}])  # batas atas masih sah
    with pytest.raises(sv.StrategyViewError, match="ke-1 punya n_tests"):
        sv.check_records([{"id": "T1", "n_tests": sv.MAX_COUNT + 1}])
    with pytest.raises(sv.StrategyViewError):
        sv.build_catalog(SPECS, [other("T1", "legacy", n_tests=10**15)])


def test_catatan_tanpa_n_tests_atau_bukan_mapping_ditolak():
    with pytest.raises(sv.StrategyViewError, match="ke-1"):
        sv.check_records([{"id": "T1"}])
    with pytest.raises(sv.StrategyViewError, match="ke-2"):
        sv.check_records([{"id": "T1", "n_tests": 0}, ["bukan", "catatan"]])
    sv.check_records([{"id": "T1", "n_tests": 0}])  # nol sah


def test_read_records_membaca_tracker_buatan_tracker(tmp_path):
    path = tmp_path / "test_tracker.jsonl"
    tracker = TestTracker(path)
    tracker.append(kind="legacy", family="lama", n_tests=7, strategy="alpha", hypothesis="riset lama")
    rows = sv.read_records(path)
    assert len(rows) == 1 and rows[0]["n_tests"] == 7
    assert sv.build_catalog(SPECS, rows)["total_tests"] == 7


def test_tanpa_argumen_memakai_registry_dan_tracker_asli():
    cat = sv.build_catalog()
    assert sv.names(cat) == sorted(STRATEGY_REGISTRY)
    assert cat["n_records"] == len(TestTracker(DEFAULT_TRACKER_PATH).records())


# ---------------------------------------------------------------------- null bukan nol
def test_kosong_ditulis_strip_dan_nol_tetap_nol():
    metrics = {key: None for key in ("net_return_pct", "max_drawdown_pct", "win_rate_pct", "profit_factor")}
    empty = catalog(record("T1", n_trades=None, total_cost=None, metrics=metrics))
    assert (row(empty)["trades"], row(empty)["cost"], row(empty)["net"], row(empty)["drawdown"]) == ("-",) * 4
    zero_metrics = {"net_return_pct": 0, "max_drawdown_pct": 0.0, "win_rate_pct": 0, "profit_factor": 0.0}
    zero = catalog(record("T1", n_trades=0, total_cost=0.0, metrics=zero_metrics))
    assert row(zero)["trades"] == "0" and row(zero)["cost"] == "0,00"
    assert row(zero)["net"] == "+0,00%" and row(zero)["drawdown"] == "0,00%"
    fields = sv.detail(zero, "alpha")["result"]
    assert fields["win_rate"] == "0,00%" and fields["profit_factor"] == "0,00"
    assert sv.detail(empty, "alpha")["result"]["win_rate"] == "-"


def test_metrics_bukan_mapping_semua_strip():
    cat = catalog(record("T1", metrics=None))
    assert row(cat)["net"] == "-" and row(cat)["net_opacity"] == "1"
    fields = sv.detail(cat, "alpha")["result"]
    assert fields["net"] == fields["drawdown"] == fields["family_tests"] == fields["p_adjusted"] == "-"
    assert fields["kill_switch"] == "-"


@pytest.mark.parametrize(
    ("value", "digits", "signed", "text"),
    [
        (1974.1766, 2, False, "1.974,18"),
        (1234567.891, 2, False, "1.234.567,89"),
        (-20.972, 2, True, "-20,97"),
        (5.0, 2, True, "+5,00"),
        (0, 2, False, "0,00"),
        (0.87448, 4, False, "0,8745"),
        (None, 2, False, "-"),
        (True, 2, False, "-"),
        ("12", 2, False, "-"),
        (float("nan"), 2, False, "-"),
        (float("inf"), 2, True, "-"),
    ],
)
def test_format_angka_indonesia(value, digits, signed, text):
    assert sv.num(value, digits, signed=signed) == text


def test_format_bilangan_bulat_persen_dan_pecahan():
    assert sv.whole(2636) == "2.636" and sv.whole(0) == "0" and sv.whole(1_000_000) == "1.000.000"
    assert sv.whole(True) == "-" and sv.whole(3.0) == "-" and sv.whole(None) == "-"
    assert sv.percent(-5.766, signed=True) == "-5,77%" and sv.percent(None) == "-"
    assert sv.rate(0.0005, 3) == "0,050%" and sv.rate(0.005) == "0,50%" and sv.rate(None) == "-"
    assert sv.number(3) == 3.0 and sv.number(False) is None and sv.number(float("-inf")) is None


# ---------------------------------------------------------------------- pemilihan bukti
def test_hasil_terakhir_dipakai_walau_lebih_buruk():
    good = record("T1", metrics={"net_return_pct": 50.0, "max_drawdown_pct": 1.0}, verdict="LAYAK")
    bad = record("T2", metrics={"net_return_pct": -30.0, "max_drawdown_pct": 40.0}, verdict="BELUM LAYAK")
    cat = catalog(good, bad)
    assert entry(cat)["record"]["id"] == "T2" and entry(cat)["n_results"] == 2
    assert row(cat)["net"] == "-30,00%" and row(cat)["verdict"] == "BELUM LAYAK"
    assert row(cat)["evidence"] == "T2 · Backtest"


def test_hasil_terakhir_yang_tidak_lengkap_tidak_diganti_catatan_lain():
    full = record("T1")
    thin = {"id": "T2", "kind": "walk_forward", "strategy": "alpha", "n_tests": 1, "touches_holdout": False}
    cat = catalog(full, thin)
    lines = row(cat)
    assert lines["evidence"] == "T2 · Walk-forward"
    assert lines["trades"] == lines["cost"] == lines["net"] == lines["drawdown"] == lines["period"] == "-"
    assert lines["verdict"] == "-"  # bukan putusan catatan T1
    fields = sv.detail(cat, "alpha")["result"]
    assert fields["id"] == "T2" and fields["hypothesis"] == "-" and fields["costs"] == "-"
    assert fields["walk"].startswith("- konfigurasi, - lipatan")


def test_urutan_tulis_bukan_urutan_waktu_atau_id():
    newer_stamp = record("T9", recorded_at="2030-01-01T00:00:00+00:00", metrics={"net_return_pct": 1.0})
    later = record("T1", recorded_at="2020-01-01T00:00:00+00:00", metrics={"net_return_pct": 2.0})
    assert entry(catalog(newer_stamp, later))["record"]["id"] == "T1"


@pytest.mark.parametrize("kind", ["legacy", "parity", "paper", "model_eval", "holdout_open"])
def test_catatan_bukan_hasil_tidak_pernah_menjadi_hasil_tetapi_dihitung(kind):
    cat = catalog(record("T1"), secret("T2", kind=kind, n_tests=3))
    item = entry(cat)
    assert item["record"]["id"] == "T1" and item["n_results"] == 1 and item["n_hidden"] == 0
    assert item["n_tests"] == 4 and cat["total_tests"] == 4
    assert not leaked(dump(sv.list_rows(cat))) and not leaked(dump(sv.detail(cat, "alpha")))
    alone = catalog(secret("T2", kind=kind, n_tests=3))
    assert entry(alone)["record"] is None and row(alone)["verdict"] == sv.NO_RESULT
    assert row(alone)["evidence"] == sv.NO_RESULT and row(alone)["n_tests"] == "3"


def test_jenis_tidak_dikenal_tidak_menjadi_hasil():
    cat = catalog(record("T1", kind="optimasi"))
    assert entry(cat)["record"] is None and entry(cat)["history"][0]["kind"] == sv.OTHER_KIND  # tidak disalin
    assert entry(cat)["history"][0]["use"] == "Bukan hasil historis strategi"


def test_replay_dipisah_tidak_menjadi_hasil_historis():
    """Keputusan pemilik 30 Des 2026: replay dipisah dari backtest dan walk-forward."""
    replay = record("T2", kind="replay", metrics={"net_return_pct": 1.5})
    cat = catalog(record("T1"), replay)
    assert entry(cat)["record"]["id"] == "T1" and row(cat)["evidence"] == "T1 · Backtest"
    assert entry(cat)["n_results"] == 1 and entry(cat)["n_hidden"] == 0 and entry(cat)["n_tests"] == 2
    history = {line["id"]: line for line in entry(cat)["history"]}
    assert (
        history["T2"]["kind"] == "Replay" and history["T2"]["use"] == "Replay engine live; dipisah dari hasil historis"
    )
    only = catalog(replay)
    assert entry(only)["record"] is None and row(only)["verdict"] == sv.NO_RESULT and row(only)["score"] == "-"
    assert sv.score_parts(replay) is None  # replay juga tidak diberi skor bila dipanggil langsung


@pytest.mark.parametrize("flag", [True, None, "missing", "false", 0], ids=["true", "none", "hilang", "teks", "nol"])
def test_replay_yang_menyentuh_holdout_juga_tidak_bocor(flag):
    risky = secret("T2", kind="replay", n_tests=5)
    if flag == "missing":
        del risky["touches_holdout"]
    else:
        risky["touches_holdout"] = flag
    for records in ([record("T1"), risky], [risky]):
        cat = catalog(*records)
        item = entry(cat)
        assert item["record"] is None or item["record"]["id"] == "T1"
        assert item["n_tests"] == sum(r["n_tests"] for r in records)
        shown = [sv.list_rows(cat), sv.detail(cat, "alpha"), sv.compare(cat, "alpha", "beta"), item["history"]]
        assert not leaked(dump(shown))


@pytest.mark.parametrize("kind", ["backtest", "walk_forward"])
@pytest.mark.parametrize("flag", [True, None, "missing", "false", 0], ids=["true", "none", "hilang", "teks", "nol"])
def test_catatan_hasil_yang_menyentuh_holdout_tidak_bocor(kind, flag):
    risky = secret("T2", kind=kind, n_tests=5)
    if flag == "missing":
        del risky["touches_holdout"]
    else:
        risky["touches_holdout"] = flag
    for records in ([record("T1"), risky], [risky]):
        cat = catalog(*records)
        item = entry(cat)
        assert item["n_hidden"] == 1 and item["n_tests"] == sum(r["n_tests"] for r in records)
        assert item["record"] is None or item["record"]["id"] == "T1"
        shown = [sv.list_rows(cat), sv.detail(cat, "alpha"), sv.compare(cat, "alpha", "beta"), item["history"]]
        assert not leaked(dump(shown))
        history = next(line for line in item["history"] if line["id"] == "T2")
        assert history["use"].startswith("Tidak ditampilkan")
        assert sv.detail(cat, "alpha")["about"]["counts"].endswith(
            ", 1 catatan tidak ditampilkan (menyentuh holdout atau tanpa tanda holdout)"
        )


def test_catatan_holdout_milik_strategi_lain_tidak_masuk_hitungan_tersembunyi():
    cat = catalog(record("T1"), secret("T2", strategy="beta", touches_holdout=True))
    assert entry(cat)["n_hidden"] == 0 and entry(cat, "beta")["n_hidden"] == 1
    assert "holdout" not in sv.detail(cat, "alpha")["about"]["counts"]


def test_riwayat_berisi_semua_catatan_strategi_tanpa_angka_hasil():
    records = [
        record("T1"),
        other("T2", "parity", n_tests=0),
        other("T3", "paper"),
        secret("T4", touches_holdout=True),
        other("T5", "legacy", strategy="beta"),
    ]
    item = entry(catalog(*records))
    assert [line["id"] for line in item["history"]] == ["T1", "T2", "T3", "T4"]
    assert set(item["history"][0]) == {"id", "recorded", "kind", "family", "n_tests", "use"}
    assert [line["use"] for line in item["history"]] == [
        "Hasil historis",
        "Pemeriksaan mesin, bukan pengujian strategi",
        "Catatan mulai sesi; hasilnya ada di halaman Execution",
        "Tidak ditampilkan (menyentuh holdout atau tanpa tanda holdout)",
    ]
    assert [line["kind"] for line in item["history"]] == ["Backtest", "Cek paritas mesin", "Sesi paper", "Backtest"]
    assert item["history"][1]["n_tests"] == "0" and item["history"][0]["recorded"] == "2026-12-29 17:29"


# ---------------------------------------------------------------------- hitungan dan keluarga
def test_hitungan_keluarga_lintas_strategi_dan_total_dari_satu_potret():
    records = [
        other("T1", "legacy", strategy="riset lama", n_tests=2605, family="arah harian"),
        other("T2", "legacy", strategy="setup lama", n_tests=5, family="setup 1 jam"),
        record("T3", strategy="alpha", family="setup 1 jam"),
        record("T4", strategy="beta", family="pembanding acak"),
        other("T5", "model_eval", strategy="HAR-X", n_tests=1, family="prediksi volatilitas"),
        other("T6", "parity", strategy="alpha", n_tests=0, family="alpha"),
        other("T7", "paper", strategy="alpha", n_tests=1, family="alpha"),
        other("T8", "legacy", strategy=None, n_tests=4, family=None),
    ]
    cat = catalog(*records)
    assert cat["total_tests"] == 2605 + 5 + 1 + 1 + 1 + 0 + 1 + 4 and cat["n_records"] == 8
    assert cat["families"] == [
        {"family": "-", "tests": 4},
        {"family": "alpha", "tests": 1},
        {"family": "arah harian", "tests": 2605},
        {"family": "pembanding acak", "tests": 1},
        {"family": "prediksi volatilitas", "tests": 1},
        {"family": "setup 1 jam", "tests": 6},
    ]
    assert entry(cat)["n_tests"] == 2 and entry(cat, "beta")["n_tests"] == 1
    summary = sv.summary_fields(cat)
    assert summary["total_tests"] == "2.618" and summary["with_result"] == "2" and summary["n_records"] == "8"
    assert summary["families"].startswith("- 4; alpha 1; arah harian 2.605;")
    counts = sv.detail(cat, "alpha")["about"]["counts"]
    assert counts == (
        "2 pengujian tercatat atas nama strategi ini; 1 catatan hasil historis, 2 catatan lain (bukan hasil historis)"
    )


def test_strategi_terdaftar_tanpa_catatan_dan_catatan_tanpa_strategi_terdaftar():
    cat = catalog(record("T1", strategy="hilang"))
    assert cat["total_tests"] == 1 and all(item["n_tests"] == 0 for item in cat["entries"])
    assert sv.names(cat) == ["alpha", "beta"]  # urut nama, bukan urutan dict


def test_katalog_tidak_mengubah_catatan_dan_spec_masukan():
    records = [
        record("T1"),
        secret("T2", touches_holdout=True),
        other("T3", "paper"),
        record("T4", kind="walk_forward"),
    ]
    records[3]["folds"] = [{"fold": 0, "params": {"length": [1, 2]}, "test_net_return_pct": 1.0}]
    before = copy.deepcopy(records)
    defaults = dict(SPECS["alpha"].defaults)
    cat = sv.build_catalog(SPECS, records)
    sv.list_rows(cat)
    sv.summary_fields(cat)
    sv.detail(cat, "alpha")
    sv.compare(cat, "alpha", "beta")
    assert records == before
    assert dict(SPECS["alpha"].defaults) == defaults
    entry(cat)["defaults"]["length"] = 999
    assert SPECS["alpha"].defaults["length"] == 20  # salinan, bukan objek spec


def test_detail_tidak_mengubah_katalog():
    cat = catalog(record("T1"), other("T2", "paper"))
    before = copy.deepcopy(cat)
    shown = sv.detail(cat, "alpha")
    shown["history"].append({"id": "palsu"})
    sv.compare(cat, "alpha", "beta")
    assert cat == before


# ---------------------------------------------------------------------- waktu
@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("2026-05-01 00:00", "2026-05-01 08:00"),
        ("2024-12-31 20:30", "2025-01-01 04:30"),
        (" 2024-01-01 00:00 ", "2024-01-01 08:00"),
        ("2020-01-01", "2020-01-01 08:00"),  # tanggal saja = 00.00 UTC (dikenali supaya cek holdout tidak terlewat)
        ("2024-01-01T00:00:00+08:00", "2024-01-01 00:00"),
        ("bukan tanggal", "-"),
        ("2024-13-01 00:00", "-"),
        ("", "-"),
        (None, "-"),
        (1704067200000, "-"),
    ],
)
def test_waktu_data_utc_menjadi_wita(text, shown):
    assert sv.wita_text(text) == shown


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("2026-12-29T09:29:08+00:00", "2026-12-29 17:29"),
        ("2026-12-29T23:30:00+07:00", "2026-12-30 00:30"),
        ("2026-12-29T09:29:08Z", "2026-12-29 17:29"),
        ("2026-12-29T09:29:08", "2026-12-29 17:29"),  # tanpa zona dianggap UTC
        ("kemarin", "-"),
        (None, "-"),
        (12, "-"),
    ],
)
def test_waktu_catatan_menjadi_wita(text, shown):
    assert sv.wita_stamp(text) == shown


def test_rentang_data_ujung_kanan_sampai_sebelum():
    assert sv.period_text(record("T1")) == "2024-01-01 08:00 sampai sebelum 2026-05-01 08:00 WITA"
    assert sv.period_text({"data_start": "2024-01-01 00:00"}) == "2024-01-01 08:00 sampai sebelum - WITA"
    assert sv.period_text({"data_start": "rusak", "data_end": None}) == "-"
    assert sv.period_text({}) == "-"


# ---------------------------------------------------------------------- teks detail
def test_grid_walk_forward_dan_label_parameter():
    walk = record(
        "T1", kind="walk_forward", params={"exit_period": [12], "entry_period": [24, 48, 96], "atr_mult": [2, 3]}
    )
    walk.update(n_configs=6, n_folds=21, n_train_runs=126, objective="net_return_pct", min_train_trades=30)
    fields = sv.detail(catalog(walk), "alpha")["result"]
    assert fields["params"] == "exit_period = 12; entry_period = 24 / 48 / 96; atr_mult = 2 / 3"
    assert fields["params_label"] == "Grid yang dicoba"
    assert fields["walk"] == (
        "6 konfigurasi, 21 lipatan, 126 pelatihan; sasaran net_return_pct; minimal 30 trade pelatihan"
    )
    plain = sv.detail(catalog(record("T1")), "alpha")["result"]
    assert plain["params_label"] == "Parameter saat diuji" and plain["walk"] == "-"
    assert sv.detail(catalog(), "alpha")["result"]["params_label"] == "Parameter"


def test_teks_parameter_berbagai_nilai():
    assert sv.params_text({"a": True, "b": False, "c": None, "d": 2.5, "e": [], "f": "x", "g": float("nan")}) == (
        "a = ya; b = tidak; c = -; d = 2,5; e = -; f = x; g = -"
    )
    assert sv.params_text({}) == "-" and sv.params_text(None) == "-" and sv.params_text([1]) == "-"
    assert sv.params_text({"grid": (1, 2.0)}) == "grid = 1 / 2"


def test_teks_biaya_risiko_pasar_dan_timeframe():
    base = record("T1")
    assert sv.costs_text(base) == "fee 0,050% dan slippage 0,020% per sisi; funding tidak dihitung"
    assert sv.costs_text({**base, "funding_rate_8h": 0.0001}).endswith("funding 0,0100% per 8 jam")
    assert sv.costs_text({**base, "funding_rate_8h": None}).endswith("funding tidak diketahui")
    assert sv.costs_text({"fee_rate": None, "slippage_rate": "x"}) == "-"
    risk = {
        "risk_per_trade": 0.005,
        "daily_loss_limit": 0.02,
        "max_drawdown": 0.1,
        "max_leverage": 3.0,
        "max_symbol_leverage": None,
        "max_open_positions": 1,
        "max_trades_per_session": 10,
        "max_consecutive_losses": 3,
        "min_stop_fraction": 0.001,
        "fee_rate": 0.0005,  # bukan aturan risiko: tidak ditampilkan
        "session_start_utc_hour": 0,
    }
    assert sv.risk_text(risk) == (
        "Risiko per trade 0,50%; Batas rugi harian 2,00%; Batas drawdown 10,00%; Leverage maksimum 3x; "
        "Leverage maksimum per simbol mengikuti batas total; Posisi terbuka maksimum 1; Trade maksimum per session 10; "
        "Rugi beruntun maksimum 3; Jarak stop minimum 0,10%; Awal session 0.00 UTC"
    )
    assert sv.risk_text({"risk_per_trade": None, "max_leverage": None, "max_open_positions": None}) == (
        "Risiko per trade tidak diketahui; Leverage maksimum tidak diketahui; Posisi terbuka maksimum tidak diketahui"
    )
    assert sv.risk_text({"fee_rate": 0.1}) == "-" and sv.risk_text({}) == "-" and sv.risk_text(None) == "-"
    assert sv.market_text(base) == "BTCUSDT (futures)" and sv.market_text({"symbol": " "}) == "-"
    assert sv.market_text({"symbol": "ETHUSDT"}) == "ETHUSDT (-)"
    assert sv.timeframe_text(base) == "60 menit"
    for bad in (0, -5, True, 60.0, "60", None):
        assert sv.timeframe_text({"timeframe_minutes": bad}) == "-"
    assert sv.kind_text("walk_forward") == "Walk-forward" and sv.kind_text("paper") == "Sesi paper"
    assert sv.kind_text("x") == sv.OTHER_KIND and sv.kind_text("<script>") == sv.OTHER_KIND
    for bad in (None, "", "   ", 1, True, ["backtest"]):
        assert sv.kind_text(bad) == "-"


def test_detail_hasil_lengkap():
    shown = sv.detail(catalog(record("T1"), other("T2", "paper")), "alpha")
    assert shown["found"] is True and shown["has_result"] is True
    assert shown["about"] == {
        "name": "alpha",
        "description": "Uraian alpha",
        "note": "Catatan alpha",
        "defaults": "length = 20; mult = 2,5; short = ya",
        "counts": (
            "2 pengujian tercatat atas nama strategi ini; 1 catatan hasil historis, 1 catatan lain (bukan hasil "
            "historis)"
        ),
    }
    fields = shown["result"]
    assert fields["recorded"] == "2026-12-29 17:29" and fields["equity"] == "10.000,00"
    assert fields["net"] == "-5,77%" and fields["net_pnl"] == "-576,64" and fields["gross_pnl"] == "-251,43"
    assert fields["mean_r"] == "-0,16" and fields["sharpe"] == "-0,90" and fields["kill_switch"] == "ya"
    assert fields["p_value"] == "0,8745" and fields["p_adjusted_all"] == "1,0000"
    assert fields["family_tests"] == "1" and fields["all_tests"] == "2.629"
    assert fields["stability"] == "1 dari 3 periode positif" and fields["verdict"] == "BELUM LAYAK"
    assert set(fields) == set(sv._result_fields(None))  # bentuk yang sama dengan/atau tanpa hasil


def test_detail_stabilitas_rusak_dan_teks_kosong():
    cat = catalog(record("T1", stability={"n_periods": "3"}, hypothesis="   ", verdict=None))
    fields = sv.detail(cat, "alpha")["result"]
    assert fields["stability"] == "-" and fields["hypothesis"] == "-" and fields["verdict"] == "-"
    assert sv.detail(catalog(record("T1", stability=None)), "alpha")["result"]["stability"] == "-"
    blank = {"alpha": spec("alpha", description="", note="  ", defaults={})}
    about = sv.detail(catalog(specs=blank), "alpha")["about"]
    assert about["description"] == about["note"] == about["defaults"] == "-"


def test_detail_tanpa_hasil():
    shown = sv.detail(catalog(other("T1", "paper")), "alpha")
    assert shown["found"] is True and shown["has_result"] is False
    assert shown["result"]["verdict"] == sv.NO_RESULT and shown["result"]["net"] == "-"
    assert shown["checklist"] == [] and shown["folds"] == [] and len(shown["history"]) == 1


@pytest.mark.parametrize("name", ["gamma", "", "Alpha"])
def test_detail_nama_tidak_terdaftar(name):
    shown = sv.detail(catalog(record("T1")), name)
    assert shown["found"] is False and shown["has_result"] is False and shown["about"] == {}
    assert shown["result"]["verdict"] == sv.NO_RESULT and shown["checklist"] == shown["folds"] == shown["history"] == []


# ---------------------------------------------------------------------- checklist dan lipatan
def test_checklist_diambil_apa_adanya():
    items = [
        {"name": f"Butir {i}", "status": status, "detail": f"isi {i}"}
        for i, status in enumerate(
            ["LULUS", "LULUS", "PERINGATAN", "GAGAL", "GAGAL", "PERIKSA MANUAL", "PERIKSA MANUAL"]
        )
    ]
    cat = catalog(record("T1", checklist={"verdict": "BELUM LAYAK", "items": items}))
    rows = sv.detail(cat, "alpha")["checklist"]
    assert rows == items
    assert [line["status"] for line in rows].count("PERIKSA MANUAL") == 2  # tidak dikonfirmasi oleh layar


@pytest.mark.parametrize(
    "checklist",
    [None, "LULUS", {"items": "x"}, {"verdict": "LAYAK"}, {"items": None}, []],
)
def test_checklist_rusak_menjadi_daftar_kosong(checklist):
    assert sv.checklist_rows(record("T1", checklist=checklist)) == []


def test_checklist_butir_rusak_dilewati_dan_isian_kosong_strip():
    items = ["teks", {"name": "Ada tes", "status": None}, 5]
    assert sv.checklist_rows(record("T1", checklist={"items": items})) == [
        {"name": "Ada tes", "status": "-", "detail": "-"}
    ]
    assert sv.checklist_rows(None) == []


def test_lipatan_walk_forward():
    folds = [
        {
            "fold": 0,
            "params": {"entry_period": 48, "atr_mult": 2},
            "train_score": 30.5921,
            "test_trades": 43,
            "test_net_return_pct": -5.8718,
            "test_max_drawdown_pct": 8.9345,
            "test_kill_switch": False,
            "test_start": "2020-12-31 00:00",
            "test_end": "2021-03-31 00:00",
        },
        "rusak",
        {"fold": 1, "test_net_return_pct": 4.0, "test_kill_switch": True},
        {"fold": True, "test_net_return_pct": None},
        {"fold": "3", "test_start": "2021-06-30 00:00"},
    ]
    rows = sv.fold_rows(record("T1", kind="walk_forward", folds=folds))
    assert [line["fold"] for line in rows] == ["1", "2", "-", "-"]
    first = rows[0]
    assert first == {
        "fold": "1",
        "test": "2020-12-31 08:00 sampai sebelum 2021-03-31 08:00",
        "params": "entry_period = 48; atr_mult = 2",
        "train_score": "30,59",
        "trades": "43",
        "net": "-5,87%",
        "net_opacity": "0.45",
        "drawdown": "8,93%",
        "kill_switch": "tidak",
    }
    assert rows[1]["net_opacity"] == "1.00" and rows[1]["kill_switch"] == "ya" and rows[1]["test"] == "-"
    assert rows[2]["net"] == "-" and rows[2]["net_opacity"] == "1"
    assert rows[3]["test"] == "2021-06-30 08:00 sampai sebelum -" and rows[3]["params"] == "-"


@pytest.mark.parametrize("folds", [None, "x", {"fold": 0}, []])
def test_lipatan_rusak_menjadi_daftar_kosong(folds):
    assert sv.fold_rows(record("T1", kind="walk_forward", folds=folds)) == []
    assert sv.fold_rows(None) == []


# ---------------------------------------------------------------------- kecerahan
def test_kecerahan_teks_persentase():
    assert sv.opacities([-20.0, 10.0, None, -2.0]) == ["0.45", "1.00", "1", "0.78"]
    assert sv.opacities([3.0, 3.0]) == ["1", "1"]
    assert sv.opacities([None, None]) == ["1", "1"]
    assert sv.opacities([7.0]) == ["1"]
    assert sv.opacities([]) == []
    assert float(sv.opacities([0.0, 1.0])[0]) == sv.MIN_OPACITY


def test_kecerahan_daftar_mengikuti_hasil_bersih():
    cat = catalog(
        record("T1", metrics={"net_return_pct": -20.0}),
        record("T2", strategy="beta", metrics={"net_return_pct": 5.0}),
    )
    assert [line["net_opacity"] for line in sv.list_rows(cat)] == ["0.45", "1.00"]
    assert [line["name"] for line in sv.list_rows(cat)] == ["alpha", "beta"]  # urut nama, bukan peringkat


# ---------------------------------------------------------------------- bandingkan
def test_bandingkan_nama_sama_atau_tidak_terdaftar():
    cat = catalog(record("T1"), record("T2", strategy="beta"))
    same = sv.compare(cat, "alpha", "alpha")
    assert same["ok"] is False and same["error"] == "Pilih dua strategi yang berbeda." and same["rows"] == []
    for left, right in (("alpha", "gamma"), ("gamma", "beta"), ("gamma", "gamma"), ("", "")):
        wrong = sv.compare(cat, left, right)
        assert wrong["ok"] is False and wrong["error"] == "Pilih dua strategi yang terdaftar." and wrong["rows"] == []
        assert (wrong["left"], wrong["right"]) == (left, right)


def test_bandingkan_yang_gagal_tetap_berbentuk_sama():
    cat = catalog(record("T1"), record("T2", strategy="beta"))
    good = sv.compare(cat, "alpha", "beta")
    for left, right in (("alpha", "alpha"), ("alpha", "gamma")):
        failed = sv.compare(cat, left, right)
        assert set(failed) == set(good) and failed["warnings"] == []


def test_bandingkan_kondisi_identik_tanpa_peringatan_dan_tanpa_selisih():
    cat = catalog(
        record("T1", metrics={"net_return_pct": -5.0, "max_drawdown_pct": 10.0}),
        record("T2", strategy="beta", metrics={"net_return_pct": 3.0, "max_drawdown_pct": 4.0}),
    )
    result = sv.compare(cat, "alpha", "beta")
    assert result["ok"] is True and result["error"] == "" and result["warnings"] == []
    assert [line["label"] for line in result["rows"]] == [label for label, _ in sv._COMPARE]
    for line in result["rows"]:
        assert set(line) == {"label", "left", "right", "left_opacity", "right_opacity"}  # tanpa selisih/peringkat
    net = next(line for line in result["rows"] if line["label"] == "Hasil bersih")
    assert (net["left"], net["right"], net["left_opacity"], net["right_opacity"]) == (
        "-5,00%",
        "+3,00%",
        "0.45",
        "1.00",
    )
    drawdown = next(line for line in result["rows"] if line["label"] == "Drawdown terdalam")
    assert (drawdown["left"], drawdown["right"]) == ("10,00%", "4,00%")
    assert drawdown["left_opacity"] == drawdown["right_opacity"] == "1"
    evidence = next(line for line in result["rows"] if line["label"] == "Bukti")
    assert (evidence["left"], evidence["right"]) == ("T1 · Backtest", "T2 · Backtest")
    for word in ("menang", "lebih baik", "selisih", "peringkat", "rekomendasi"):
        assert word not in dump(result).lower()


@pytest.mark.parametrize(
    ("change", "label"),
    [
        ({"kind": "walk_forward"}, "metode pengujian"),
        ({"data_start": "2020-12-31 00:00"}, "rentang data"),
        ({"data_end": "2026-03-05 00:00"}, "rentang data"),
        ({"symbol": "ETHUSDT"}, "simbol atau pasar"),
        ({"market": "spot"}, "simbol atau pasar"),
        ({"timeframe_minutes": 15}, "timeframe"),
        ({"initial_equity": 5000.0}, "modal awal"),
        ({"risk": {"risk_per_trade": 0.01}}, "aturan risiko"),
        ({"fee_rate": 0.0004}, "tarif biaya"),
        ({"slippage_rate": 0.0}, "tarif biaya"),
        ({"funding_rate_8h": 0.0001}, "tarif biaya"),
    ],
)
def test_bandingkan_kondisi_berbeda_diperingatkan(change, label):
    cat = catalog(record("T1"), record("T2", strategy="beta", **change))
    assert sv.compare(cat, "alpha", "beta")["warnings"] == [f"Kondisi uji berbeda: {label}."]


@pytest.mark.parametrize(
    ("change", "label"),
    [
        ({"kind": None}, "metode pengujian"),
        ({"data_end": None}, "rentang data"),
        ({"market": None}, "simbol atau pasar"),
        ({"timeframe_minutes": None}, "timeframe"),
        ({"initial_equity": None}, "modal awal"),
        ({"risk": {}}, "aturan risiko"),
        ({"risk": None}, "aturan risiko"),
        ({"funding_rate_8h": None}, "tarif biaya"),
    ],
)
def test_bandingkan_kondisi_tidak_diketahui_diperingatkan(change, label):
    # kind None tidak bisa menjadi hasil, jadi untuk metode, katalognya disunting tangan.
    left, right = record("T1"), record("T2", strategy="beta", **change)
    cat = catalog(left, right)
    if "kind" in change:
        cat = copy.deepcopy(cat)
        entry(cat, "beta")["record"] = right
    warnings = sv.compare(cat, "alpha", "beta")["warnings"]
    assert warnings == [f"Kondisi uji tidak lengkap: {label} tidak diketahui pada salah satu catatan."]
    swapped = sv.compare(cat, "beta", "alpha")["warnings"]
    assert swapped == warnings


def test_bandingkan_salah_satu_tanpa_hasil():
    cat = catalog(record("T1"), other("T2", "paper", strategy="beta"))
    result = sv.compare(cat, "alpha", "beta")
    assert result["ok"] is True
    assert result["warnings"] == ["beta: belum ada hasil historis, jadi tidak ada yang bisa dibandingkan."]
    verdict = next(line for line in result["rows"] if line["label"] == "Putusan checklist")
    assert (verdict["left"], verdict["right"]) == ("BELUM LAYAK", sv.NO_RESULT)
    evidence = next(line for line in result["rows"] if line["label"] == "Bukti")
    assert evidence["right"] == sv.NO_RESULT
    net = next(line for line in result["rows"] if line["label"] == "Hasil bersih")
    assert net["right"] == "-" and net["left_opacity"] == net["right_opacity"] == "1"
    both = sv.compare(catalog(), "alpha", "beta")
    assert len(both["warnings"]) == 2 and all("belum ada hasil historis" in line for line in both["warnings"])


def test_bandingkan_banyak_kondisi_berbeda_sekaligus_urut_tetap():
    cat = catalog(
        record("T1"),
        record("T2", strategy="beta", kind="walk_forward", data_start="2020-12-31 00:00", initial_equity=None),
    )
    assert sv.compare(cat, "alpha", "beta")["warnings"] == [
        "Kondisi uji berbeda: metode pengujian.",
        "Kondisi uji berbeda: rentang data.",
        "Kondisi uji tidak lengkap: modal awal tidak diketahui pada salah satu catatan.",
    ]


# ---------------------------------------------------------------------- tracker asli (pengaman angka)
@pytest.fixture(scope="module")
def real():
    return sv.build_catalog(STRATEGY_REGISTRY, sv.read_records())


def test_tracker_asli_jumlah_catatan_dan_pengujian(real):
    # Tracker hanya ditambah di ujung: 15 catatan pertama dikunci, catatan sesudahnya boleh bertambah.
    first = sv.read_records()[:15]
    assert [item["id"] for item in first] == [f"T{number:06d}" for number in range(1, 16)]
    assert sum(item["n_tests"] for item in first) == 2636
    old = sv.build_catalog(STRATEGY_REGISTRY, first)
    families_old = {item["family"]: item["tests"] for item in old["families"]}
    assert families_old["setup 1 jam"] == 6 and families_old["pembanding acak"] == 1
    assert real["n_records"] >= 15 and real["total_tests"] >= 2636
    families = {item["family"]: item["tests"] for item in real["families"]}
    assert sum(families.values()) == real["total_tests"]
    summary = sv.summary_fields(real)
    assert summary["total_tests"] == sv.whole(real["total_tests"]) and summary["n_records"] == sv.whole(
        real["n_records"]
    )
    assert int(summary["with_result"]) >= 2


@pytest.fixture(scope="module")
def first16():
    """Tracker sampai T000016 (sebelum pengujian 30 Des 2026 siang): angka lama tetap dikunci."""
    return sv.build_catalog(STRATEGY_REGISTRY, sv.read_records()[:16])


@pytest.fixture(scope="module")
def first19():
    """Tracker sampai T000019 (sebelum pengujian funding historis 30 Des 2026 malam)."""
    return sv.build_catalog(STRATEGY_REGISTRY, sv.read_records()[:19])


def test_tracker_asli_random_entry(real, first16):
    item = entry(first16, "random_entry")
    assert item["n_tests"] == 1 and item["n_results"] == 1 and item["n_hidden"] == 0
    assert [line["id"] for line in item["history"]] == ["T000005", "T000012", "T000013"]
    line = row(first16, "random_entry")
    assert line["evidence"] == "T000005 · Backtest" and line["trades"] == "72" and line["cost"] == "325,21"
    assert line["net"] == "-5,77%" and line["verdict"] == "BELUM LAYAK"
    assert line["period"] == "2024-01-01 08:00 sampai sebelum 2026-05-01 08:00 WITA"
    fields = sv.detail(first16, "random_entry")["result"]
    assert fields["costs"] == "fee 0,050% dan slippage 0,020% per sisi; funding tidak dihitung"
    assert fields["symbol"] == "BTCUSDT (futures)" and fields["timeframe"] == "60 menit"
    assert fields["family_tests"] == "1" and fields["all_tests"] == "2.629"
    # Sesudah T000017 (walk-forward pada rentang yang sama dengan strategi lain) catatan terbaru yang tampil.
    item = entry(real, "random_entry")
    assert [line["id"] for line in item["history"]][:4] == ["T000005", "T000012", "T000013", "T000017"]
    assert item["n_tests"] >= 2 and item["n_results"] >= 2


def test_tracker_asli_pengujian_30_des_siang():
    cat = sv.build_catalog(STRATEGY_REGISTRY, sv.read_records()[:19])
    assert cat["n_records"] == 19 and cat["total_tests"] == 2640
    families = {item["family"]: item["tests"] for item in cat["families"]}
    assert families["setup 1 jam"] == 9 and families["pembanding acak"] == 2
    by_name = {line["name"]: line for line in sv.list_rows(cat)}
    shown = {
        name: (line["evidence"], line["trades"], line["cost"], line["net"], line["verdict"])
        for name, line in by_name.items()
        if name in ("random_entry", "meta_tsmom", "meta_donchian")
    }
    assert shown == {
        "random_entry": ("T000017 · Walk-forward", "687", "3.541,63", "+2,94%", "BELUM LAYAK"),
        "meta_tsmom": ("T000018 · Walk-forward", "43", "78,52", "+5,57%", "BELUM LAYAK"),
        "meta_donchian": ("T000019 · Walk-forward", "15", "32,09", "-0,51%", "BELUM LAYAK"),
    }
    # Saringan membuat 17 dari 21 jendela uji tidak berdagang: harus terlihat sebagai peringatan.
    idle = sv.IDLE_FOLDS.format(traded=4, total=21)
    assert by_name["meta_tsmom"]["warning"] == idle
    assert by_name["meta_donchian"]["warning"] == f"{sv.FEW_TRADES}; {idle}"
    assert by_name["random_entry"]["warning"] == by_name["tsmom"]["warning"] == ""
    assert sv.detail(cat, "meta_tsmom")["result"]["warning"] == idle
    # Keputusan pemilik 30 Des 2026 sore: jendela uji kosong menurunkan skor, bukan hanya peringatan.
    ranked = [(line["rank"], line["name"], line["score"]) for line in sv.list_rows(cat) if line["rank"] != "-"]
    assert ranked[:3] == [("1", "tsmom", "25,2"), ("2", "random_entry", "14,0"), ("3", "meta_tsmom", "9,1")]
    assert sv.detail(cat, "meta_tsmom")["result"]["score_parts"].endswith("dikali 4/21 jendela uji yang berdagang")
    assert sv.detail(cat, "tsmom")["result"]["pbo"] == "-"  # catatan lama tidak menyimpan return semua kombinasi


def test_tracker_asli_pengujian_30_des_malam():
    """T000020 sampai T000023: funding historis dan meta-labeling titik impas, dengan PBO tercatat."""
    cat = sv.build_catalog(STRATEGY_REGISTRY, sv.read_records()[:23])
    assert cat["n_records"] == 23 and cat["total_tests"] == 2644
    assert {item["family"]: item["tests"] for item in cat["families"]}["setup 1 jam"] == 13
    by_name = {line["name"]: line for line in sv.list_rows(cat)}
    shown = {
        name: tuple(by_name[name][key] for key in ("evidence", "trades", "cost", "net", "drawdown", "verdict"))
        for name in ("tsmom", "donchian_breakout", "meta_impas_tsmom", "meta_impas_donchian")
    }
    assert shown == {
        "tsmom": ("T000020 · Walk-forward", "680", "2.763,53", "+17,94%", "17,75%", "BELUM LAYAK"),
        "donchian_breakout": ("T000021 · Walk-forward", "670", "2.254,32", "-24,80%", "27,70%", "BELUM LAYAK"),
        "meta_impas_tsmom": ("T000022 · Walk-forward", "531", "2.119,57", "+24,23%", "14,08%", "BELUM LAYAK"),
        "meta_impas_donchian": ("T000023 · Walk-forward", "631", "2.647,37", "-6,62%", "17,54%", "BELUM LAYAK"),
    }
    assert all(by_name[name]["warning"] == "" for name in shown)  # semua 21 jendela uji berdagang
    ranked = [(line["rank"], line["name"], line["score"]) for line in sv.list_rows(cat) if line["rank"] != "-"]
    assert ranked[:4] == [
        ("1", "tsmom", "23,4"),
        ("2", "meta_impas_tsmom", "22,5"),
        ("3", "random_entry", "14,0"),
        ("4", "meta_tsmom", "9,1"),
    ]
    pbo = {name: sv.detail(cat, name)["result"]["pbo"] for name in shown}
    assert pbo == {
        "tsmom": "0,63 dari 70 pembagian (6 kombinasi, 1.888 hari uji)",
        "donchian_breakout": "0,14 dari 70 pembagian (6 kombinasi, 1.888 hari uji)",
        "meta_impas_tsmom": "0,64 dari 70 pembagian (6 kombinasi, 1.888 hari uji)",
        "meta_impas_donchian": "0,67 dari 70 pembagian (6 kombinasi, 1.888 hari uji)",
    }
    fields = sv.detail(cat, "meta_impas_tsmom")["result"]
    assert fields["costs"].endswith("funding historis Binance, 6.765 kejadian")
    assert fields["family_tests"] == "12" and fields["all_tests"] == "2.643"
    # Banding yang setara: funding sama. Catatan lama tanpa funding memunculkan peringatan tarif biaya.
    assert sv.compare(cat, "tsmom", "meta_impas_tsmom")["warnings"] == []
    assert sv.compare(cat, "donchian_breakout", "random_entry")["warnings"] == ["Kondisi uji berbeda: tarif biaya."]


@pytest.mark.parametrize(
    ("counts", "expected"),
    [
        ([5, 0, 0, 0], (1, 4)),
        ([5, 3, 0, 0], None),  # tepat separuh berdagang: belum diperingatkan
        ([0, 0], (0, 2)),
        ([1, 2, 3], None),
        ([], None),
        ([1, None], None),  # lipatan tidak terbaca: tidak menebak
        ([True, 0, 0], None),
    ],
)
def test_peringatan_jendela_uji_yang_tidak_berdagang(counts, expected):
    item = {"folds": [{"test_trades": count} for count in counts]}
    assert sv.idle_folds(item) == expected
    assert sv.idle_folds(None) is None and sv.idle_folds({"folds": "rusak"}) is None
    assert sv.idle_folds({"folds": ["rusak", {"test_trades": 0}]}) is None
    text = sv.record_warning({**item, "n_trades": 100})
    assert text == ("" if expected is None else sv.IDLE_FOLDS.format(traded=expected[0], total=expected[1]))


def test_tracker_asli_donchian_breakout(first19):
    real = first19
    item = entry(real, "donchian_breakout")
    assert item["n_tests"] == 2 and item["n_results"] == 1  # termasuk sesi paper T000015
    line = row(real, "donchian_breakout")
    assert line["evidence"] == "T000006 · Walk-forward" and line["trades"] == "637" and line["cost"] == "1.974,18"
    assert line["net"] == "-20,97%" and line["drawdown"] == "24,06%" and line["verdict"] == "BELUM LAYAK"
    assert line["period"] == "2020-12-31 08:00 sampai sebelum 2026-03-05 08:00 WITA"
    shown = sv.detail(real, "donchian_breakout")
    assert len(shown["folds"]) == 21 and shown["folds"][0]["fold"] == "1" and shown["folds"][-1]["fold"] == "21"
    assert len(shown["checklist"]) == 7
    assert [item["status"] for item in shown["checklist"]].count("PERIKSA MANUAL") == 2
    fields = shown["result"]
    assert fields["params_label"] == "Grid yang dicoba"
    assert fields["params"] == "exit_period = 12; entry_period = 24 / 48 / 96; atr_mult = 2 / 3"
    assert fields["walk"].startswith("6 konfigurasi, 21 lipatan, 126 pelatihan")
    assert fields["family_tests"] == "6" and fields["all_tests"] == "2.630" and fields["verdict"] == "BELUM LAYAK"


def test_tracker_asli_perbandingan_memperingatkan_metode_dan_rentang(first19, first16):
    real = first19
    result = sv.compare(first16, "donchian_breakout", "random_entry")
    assert result["ok"] is True
    assert result["warnings"] == ["Kondisi uji berbeda: metode pengujian.", "Kondisi uji berbeda: rentang data."]
    # T000017 memakai metode dan rentang yang sama dengan T000006: peringatan itu hilang.
    assert sv.compare(real, "donchian_breakout", "random_entry")["warnings"] == []


def test_tracker_asli_tidak_ada_layak_dan_tidak_ada_catatan_holdout_yang_tampil(real):
    assert all(entry_["n_hidden"] == 0 for entry_ in real["entries"])
    # Strategi terdaftar yang belum punya catatan hasil (mis. tsmom) tampil "Belum ada hasil historis".
    verdicts = {line["name"]: line["verdict"] for line in sv.list_rows(real)}
    assert verdicts["random_entry"] == verdicts["donchian_breakout"] == "BELUM LAYAK"
    assert all(verdict in ("BELUM LAYAK", sv.NO_RESULT) for verdict in verdicts.values())


# ---------------------------------------------------------------------- rentang yang bersinggungan holdout
@pytest.mark.parametrize(
    ("start", "end", "allowed"),
    [
        ("2024-01-01 00:00", "2026-05-01 00:00", True),  # ujung kanan eksklusif: tepat di awal holdout boleh
        ("2026-12-26 00:00", "2027-03-01 00:00", True),  # mulai tepat saat holdout berakhir boleh
        ("2024-01-01 00:00", "2026-05-01 00:01", False),  # satu menit masuk holdout
        ("2026-06-01 00:00", "2026-07-01 00:00", False),  # seluruhnya di dalam
        ("2026-04-01 00:00", "2027-01-01 00:00", False),  # melingkupi holdout
        ("2026-12-25 23:59", "2027-01-01 00:00", False),  # menit terakhir holdout
        ("2026-05-01 00:00", None, False),  # satu tanggal saja juga dicek
        (None, "2026-05-01 00:01", False),
        (None, "2026-05-01 00:00", True),
        ("2026-12-26 00:00", None, True),
        (None, None, True),  # tanggal hilang: ikut tanda touches_holdout
        ("rusak", "", True),
    ],
)
def test_rentang_yang_bersinggungan_holdout_tidak_dipakai_walau_bertanda_aman(start, end, allowed):
    risky = secret("T2", data_start=start, data_end=end)
    cat = catalog(record("T1"), risky)
    item = entry(cat)
    if allowed:
        assert item["record"]["id"] == "T2" and item["n_hidden"] == 0
    else:
        assert item["record"]["id"] == "T1" and item["n_hidden"] == 1 and item["n_results"] == 1
        assert item["history"][1]["use"].startswith("Tidak ditampilkan")
        shown = [sv.list_rows(cat), sv.detail(cat, "alpha"), sv.compare(cat, "alpha", "beta"), item["history"]]
        assert not leaked(dump(shown))


# ---------------------------------------------------------------------- nilai ekstrem
def test_tahun_ekstrem_dan_angka_raksasa_menjadi_strip():
    assert sv.wita_text("9999-12-31 20:00") == "-"
    assert sv.wita_stamp("9999-12-31T20:00:00+00:00") == "-"
    assert sv.wita_stamp("0001-01-01T00:00:00+08:00") == "-"
    assert sv.num(10**320) == "-" and sv.number(10**320) is None
    assert sv.whole(sv.MAX_COUNT + 1) == "-" and sv.whole(sv.MAX_COUNT) == "1.000.000.000.000"
    assert sv.params_text({"x": 10**13}) == "x = -"
    cat = catalog(
        record(
            "T1",
            data_start="2027-01-01 00:00",
            data_end="9999-12-31 20:00",
            recorded_at="9999-12-31T23:00:00+00:00",
            total_cost=10**320,
            n_trades=10**13,
        )
    )
    line = row(cat)
    assert line["cost"] == "-" and line["trades"] == "-" and line["period"] == "2027-01-01 08:00 sampai sebelum - WITA"
    assert sv.detail(cat, "alpha")["result"]["recorded"] == "-"


# ---------------------------------------------------------------------- kondisi uji memakai aturan layar
@pytest.mark.parametrize(
    ("change", "label"),
    [
        ({"data_start": ""}, "rentang data"),
        ({"data_end": "kemarin"}, "rentang data"),
        ({"symbol": "  "}, "simbol atau pasar"),
        ({"timeframe_minutes": True}, "timeframe"),
        ({"timeframe_minutes": 0}, "timeframe"),
        ({"initial_equity": "10000"}, "modal awal"),
        ({"fee_rate": ""}, "tarif biaya"),
        ({"slippage_rate": "0.0002"}, "tarif biaya"),
        ({"risk": {"foo": 1}}, "aturan risiko"),
        ({"risk": "risiko 0,5%"}, "aturan risiko"),
    ],
)
def test_bandingkan_kondisi_yang_tampil_strip_dihitung_tidak_diketahui(change, label):
    cat = catalog(record("T1"), record("T2", strategy="beta", **change))
    assert sv.compare(cat, "alpha", "beta")["warnings"] == [
        f"Kondisi uji tidak lengkap: {label} tidak diketahui pada salah satu catatan."
    ]


def test_bandingkan_kondisi_sama_walau_bentuk_angka_berbeda():
    # 10000 dan 10000.0 tampil sama di layar dan memang sama.
    cat = catalog(record("T1"), record("T2", strategy="beta", initial_equity=10000, timeframe_minutes=60))
    assert sv.compare(cat, "alpha", "beta")["warnings"] == []


@pytest.mark.parametrize(
    "risk",
    [{"risk_per_trade": None}, {"risk_per_trade": "0.005"}, {"max_leverage": True}, {"risk_per_trade": float("nan")}],
    ids=["none", "teks", "bool", "nan"],
)
def test_bandingkan_isian_risiko_wajib_yang_tidak_sah_dihitung_tidak_diketahui(risk):
    # Dua catatan dengan aturan risiko yang SAMA tetapi isinya tidak terbaca: tidak boleh dianggap setara.
    cat = catalog(record("T1", risk=dict(risk)), record("T2", strategy="beta", risk=dict(risk)))
    assert sv.compare(cat, "alpha", "beta")["warnings"] == [
        "Kondisi uji tidak lengkap: aturan risiko tidak diketahui pada salah satu catatan."
    ]


def test_bandingkan_batas_per_simbol_kosong_tetap_sah():
    risk = {"risk_per_trade": 0.005, "max_leverage": 3.0, "max_symbol_leverage": None}
    cat = catalog(record("T1", risk=dict(risk)), record("T2", strategy="beta", risk=dict(risk)))
    assert sv.compare(cat, "alpha", "beta")["warnings"] == []
    other_risk = dict(risk, max_symbol_leverage=2.0)
    cat = catalog(record("T1", risk=dict(risk)), record("T2", strategy="beta", risk=other_risk))
    assert sv.compare(cat, "alpha", "beta")["warnings"] == ["Kondisi uji berbeda: aturan risiko."]


@pytest.mark.parametrize(
    "fold",
    [
        {"test_start": "2026-05-02 00:00", "test_end": "2026-05-03 00:00"},
        {"train_start": "2025-01-01 00:00", "test_start": "2026-04-01 00:00", "test_end": "2026-05-01 00:01"},
        {"train_start": "2026-06-01 00:00"},
        {"test_end": "2026-12-25 00:00"},
        {"train_start": "2026-04-30 00:00", "test_start": "2026-05-01 00:01"},
    ],
    ids=["uji_di_dalam", "uji_melewati_awal", "latih_saja", "akhir_saja", "latih_melewati_awal"],
)
def test_lipatan_yang_menyentuh_holdout_menyembunyikan_seluruh_catatan(fold):
    # Tanda dan rentang induk bersih, tetapi satu lipatan jelas berada di holdout: seluruh bukti ditolak.
    walk = record("T1", kind="walk_forward", touches_holdout=False)
    walk["folds"] = [{"fold": 0, "test_net_return_pct": 1.0}, dict(fold, fold=1, test_net_return_pct=88.0)]
    cat = catalog(walk)
    assert entry(cat)["record"] is None and entry(cat)["n_hidden"] == 1
    shown = sv.detail(cat, "alpha")
    assert shown["has_result"] is False and shown["folds"] == []
    assert "88" not in repr(shown) and "88" not in repr(sv.list_rows(cat))
    assert shown["history"][0]["use"].startswith("Tidak ditampilkan")


@pytest.mark.parametrize(
    "fold",
    [
        {"train_start": "2025-01-01 00:00", "test_start": "2026-02-01 00:00", "test_end": "2026-05-01 00:00"},
        {"train_start": "2026-12-26 00:00", "test_start": "2027-01-01 00:00", "test_end": "2027-02-01 00:00"},
        {"test_start": "rusak", "test_end": None},
        "bukan lipatan",
    ],
    ids=["tepat_sebelum", "tepat_sesudah", "tanggal_rusak", "bentuk_rusak"],
)
def test_lipatan_di_luar_holdout_tetap_dipakai(fold):
    walk = record("T1", kind="walk_forward", touches_holdout=False)
    walk["folds"] = [fold]
    assert entry(catalog(walk))["record"] is not None


def test_parameter_bersarang_dalam_tidak_meledak():
    deep: Any = 3
    for _ in range(600):
        deep = [deep]
    walk = record("T1", params={"a": deep, "b": {"x": 1}, "c": [[1, 2], [3]], "d": "teks"})
    assert sv.detail(catalog(walk), "alpha")["result"]["params"] == "a = -; b = -; c = 1 / 2 / 3; d = teks"


@pytest.mark.parametrize("given", [["x"], [None], "valid_then_5"], ids=["teks", "none", "sah_lalu_angka"])
def test_build_catalog_menolak_isi_yang_bukan_catatan(given):
    rows = [record("T1"), 5] if given == "valid_then_5" else given
    position = 2 if given == "valid_then_5" else 1
    with pytest.raises(sv.StrategyViewError, match=f"ke-{position} punya n_tests"):
        sv.build_catalog(SPECS, rows)


# ---------------------------------------------------------------------- penutup celah uji mutasi
def test_ujung_kanan_tepat_di_akhir_holdout_tanpa_awal_tetap_menyentuh():
    # [?, 26 Des 00:00) masih memuat menit terakhir holdout bila awalnya tidak diketahui.
    cat = catalog(record("T1"), secret("T2", data_start=None, data_end="2026-12-26 00:00"))
    assert entry(cat)["record"]["id"] == "T1" and entry(cat)["n_hidden"] == 1


def test_lipatan_rusak_tidak_menghentikan_pemeriksaan_lipatan_berikutnya():
    folds = [
        5,
        "lipatan",
        {"train_start": "2025-01-01 00:00", "test_start": "2026-06-01 00:00", "test_end": "2026-07-01 00:00"},
    ]
    cat = catalog(record("T1"), secret("T2", kind="walk_forward", folds=folds))
    assert entry(cat)["record"]["id"] == "T1" and entry(cat)["n_hidden"] == 1


def test_kedalaman_daftar_parameter_tepat_di_batas():
    assert sv.MAX_DEPTH == 3
    assert sv.params_text({"x": [[[1]]]}) == "x = 1"  # nilai pada kedalaman 3 masih ditulis
    assert sv.params_text({"x": [[[[1]]]]}) == "x = -"  # kedalaman 4 tidak


def test_bandingkan_batas_per_simbol_kosong_di_kedua_catatan_tetap_sebanding():
    risk = {"risk_per_trade": 0.005, "max_symbol_leverage": None}
    cat = catalog(record("T1", risk=risk), record("T2", strategy="beta", risk=dict(risk)))
    assert sv.compare(cat, "alpha", "beta")["warnings"] == []
    changed = catalog(record("T1", risk=risk), record("T2", strategy="beta", risk={**risk, "max_symbol_leverage": 2}))
    assert sv.compare(changed, "alpha", "beta")["warnings"] == ["Kondisi uji berbeda: aturan risiko."]


def test_waktu_tanpa_zona_dianggap_utc_walau_zona_mesin_berbeda(monkeypatch):
    monkeypatch.setenv("TZ", "Asia/Tokyo")
    time.tzset()
    try:
        assert sv.wita_stamp("2026-12-29T09:29:08") == "2026-12-29 17:29"
    finally:
        monkeypatch.undo()
        time.tzset()


def test_teks_hitungan_detail_persis_dengan_catatan_tersembunyi():
    cat = catalog(record("T1"), secret("T2", touches_holdout=True), other("T3", "paper", n_tests=0))
    assert sv.detail(cat, "alpha")["about"]["counts"] == (
        "2 pengujian tercatat atas nama strategi ini; 1 catatan hasil historis, 1 catatan lain (bukan hasil "
        "historis), 1 catatan tidak ditampilkan (menyentuh holdout atau tanpa tanda holdout)"
    )


def test_catatan_strategi_dengan_nama_mirip_tidak_ikut():
    cat = catalog(record("T1"), secret("T2", strategy="alpha_v2"), other("T3", "paper", strategy="alph"))
    item = entry(cat)
    assert item["record"]["id"] == "T1" and item["n_tests"] == 1 and len(item["history"]) == 1
    assert cat["total_tests"] == 3


@pytest.mark.parametrize("bad", ["dua", True, float("nan"), [2]])
def test_bandingkan_batas_per_simbol_rusak_tidak_sama_dengan_kosong(bad):
    # Hanya None yang berarti "mengikuti batas total"; isian rusak berarti tidak diketahui.
    cat = catalog(
        record("T1", risk={"risk_per_trade": 0.005, "max_symbol_leverage": None}),
        record("T2", strategy="beta", risk={"risk_per_trade": 0.005, "max_symbol_leverage": bad}),
    )
    assert sv.compare(cat, "alpha", "beta")["warnings"] == [
        "Kondisi uji tidak lengkap: aturan risiko tidak diketahui pada salah satu catatan."
    ]


# ---------------------------------------------------------------------- skor komposit dan peringkat
# Catatan untung buatan untuk hitungan tangan:
#   sharpe 1,2 / 2           = 0,6    x 30 = 18,0
#   hasil 10% dalam 730 hari  -> (1,1 ** 0,5 - 1) x 100 = 4,880885% setahun; / drawdown 5 = 0,976177;
#                               / 3 = 0,325392 x 25 = 8,134808
#   3 dari 4 periode positif  = 0,75   x 20 = 15,0
#   profit factor (1,5-1)/1   = 0,5    x 15 = 7,5
#   1 - p terkoreksi 0,2      = 0,8    x 10 = 8,0
#   total = 56,634808
GOOD_METRICS: dict[str, Any] = {
    "net_return_pct": 10.0,
    "max_drawdown_pct": 5.0,
    "n_days": 730,
    "sharpe_annual": 1.2,
    "profit_factor": 1.5,
    "p_adjusted": 0.2,
}


def good(
    rid: str, strategy: str = "alpha", n_trades: Any = 40, stability: Any = None, **metrics: Any
) -> dict[str, Any]:
    """Catatan hasil untung yang lengkap untuk skor. `metrics` menimpa `GOOD_METRICS` (nilai `...` = hapus)."""
    merged = {**record(rid)["metrics"], **GOOD_METRICS, **metrics}
    merged = {key: value for key, value in merged.items() if value is not ...}
    return record(
        rid,
        strategy,
        n_trades=n_trades,
        metrics=merged,
        stability={"n_periods": 4, "n_positive": 3} if stability is None else stability,
    )


def test_skor_hitungan_tangan_satu_catatan_untung():
    item = good("T1")
    parts = sv.score_parts(item)
    yearly = (1.1**0.5 - 1.0) * 100.0
    assert parts == pytest.approx(
        {"sharpe": 0.6, "calmar": yearly / 5.0 / 3.0, "stability": 0.75, "profit_factor": 0.5, "significance": 0.8}
    )
    assert parts["calmar"] == pytest.approx(0.325392, abs=1e-6)
    assert sv.composite_score(item) == pytest.approx(18.0 + 25 * yearly / 15.0 + 15.0 + 7.5 + 8.0)
    assert sv.composite_score(item) == pytest.approx(56.634808, abs=1e-6)
    assert sv.score_text(item) == (
        "Sharpe tahunan 18,0 dari 30; hasil tahunan dibanding drawdown 8,1 dari 25; periode positif 15,0 dari 20; "
        "profit factor 7,5 dari 15; signifikansi 8,0 dari 10"
    )
    assert sum(weight for _, weight, _ in sv.SCORE_PARTS) == 100
    result = sv.detail(catalog(item), "alpha")["result"]
    assert (result["score"], result["score_parts"], result["warning"]) == ("56,6", sv.score_text(item), "")
    line = row(catalog(item))
    assert (line["rank"], line["score"], line["warning"]) == ("1", "56,6", "")


def test_skor_penyetahunan_memakai_n_days():
    # Hasil 10% dalam 365 hari = 10% setahun; dalam 182,5 hari = 21% setahun.
    one_year = sv.score_parts(good("T1", n_days=365, max_drawdown_pct=10.0))
    half_year = sv.score_parts(good("T1", n_days=182.5, max_drawdown_pct=10.0))
    assert one_year["calmar"] == pytest.approx(10.0 / 10.0 / 3.0)
    assert half_year["calmar"] == pytest.approx(21.0 / 10.0 / 3.0)


@pytest.mark.parametrize(
    ("changes", "key", "expected"),
    [
        ({"sharpe_annual": 9.0}, "sharpe", 1.0),
        ({"sharpe_annual": -3.0}, "sharpe", 0.0),
        ({"sharpe_annual": 2.0}, "sharpe", 1.0),
        ({"max_drawdown_pct": 0.01}, "calmar", 1.0),
        ({"profit_factor": 5.0}, "profit_factor", 1.0),
        ({"profit_factor": 0.4}, "profit_factor", 0.0),
        ({"profit_factor": 1.0}, "profit_factor", 0.0),
        ({"p_adjusted": 1.0}, "significance", 0.0),
        ({"p_adjusted": 0.0}, "significance", 1.0),
    ],
)
def test_tiap_bagian_skor_dipotong_ke_nol_dan_satu(changes, key, expected):
    assert sv.score_parts(good("T1", **changes))[key] == expected


def test_skor_penuh_dan_stabilitas_penuh():
    item = good(
        "T1",
        stability={"n_periods": 5, "n_positive": 5},
        sharpe_annual=3.0,
        max_drawdown_pct=0.5,
        profit_factor=4.0,
        p_adjusted=0.0,
    )
    assert sv.composite_score(item) == 100.0 and row(catalog(item))["score"] == "100,0"
    assert sv.score_parts(good("T1", stability={"n_periods": 5, "n_positive": 0}))["stability"] == 0.0


@pytest.mark.parametrize("key", list(GOOD_METRICS))
@pytest.mark.parametrize("bad", [..., None, float("nan"), float("inf"), float("-inf"), True, "1.5"])
def test_satu_bahan_skor_rusak_membuat_skor_kosong(key, bad):
    item = good("T1", **{key: bad})
    assert sv.score_parts(item) is None and sv.composite_score(item) is None and sv.score_text(item) == "-"
    line = row(catalog(item))
    assert line["score"] == "-" and line["rank"] == "-"
    result = sv.detail(catalog(item), "alpha")["result"]
    assert result["score"] == "-" and result["score_parts"] == "-"


@pytest.mark.parametrize(
    "stability",
    [
        "3 dari 4",
        {"n_periods": 4},
        {"n_positive": 3},
        {"n_periods": "4", "n_positive": 3},
        {"n_periods": 4, "n_positive": True},
        {"n_periods": 4, "n_positive": 5},  # lebih banyak periode positif daripada periode
        {"n_periods": 4, "n_positive": -1},
        {"n_periods": 0, "n_positive": 0},
        {"n_periods": -2, "n_positive": -1},
    ],
)
def test_stabilitas_rusak_membuat_skor_kosong(stability):
    item = good("T1", stability=stability)
    assert sv.score_parts(item) is None and sv.composite_score(item) is None
    item_without = good("T1")
    del item_without["stability"]
    assert sv.score_parts(item_without) is None


@pytest.mark.parametrize("days", [0, -1, -365.0, 0.0])
def test_n_days_nol_atau_negatif_membuat_skor_kosong(days):
    assert sv.score_parts(good("T1", n_days=days)) is None


def test_drawdown_negatif_membuat_skor_kosong():
    assert sv.score_parts(good("T1", max_drawdown_pct=-1.0)) is None


@pytest.mark.parametrize("net", [0.0, -0.001, -5.0, -99.99])
def test_hasil_bersih_tidak_positif_diberi_skor_nol(net):
    item = good("T1", net_return_pct=net, sharpe_annual=3.0, profit_factor=4.0, p_adjusted=0.0)
    assert sv.score_parts(item) is not None  # bagiannya tetap ada; aturan rugi yang membuatnya nol
    assert sv.composite_score(item) == 0.0 and sv.score_text(item) == sv.LOSS_SCORE
    line = row(catalog(item))
    assert line["score"] == "0,0" and line["rank"] == "1"
    assert sv.detail(catalog(item), "alpha")["result"]["score_parts"] == sv.LOSS_SCORE


@pytest.mark.parametrize("net", [-100.0, -100.5, -250.0])
def test_hasil_bersih_minus_seratus_atau_lebih_membuat_skor_kosong(net):
    assert sv.score_parts(good("T1", net_return_pct=net)) is None
    assert sv.composite_score(good("T1", net_return_pct=net)) is None


def test_drawdown_nol_pada_catatan_untung_dan_rugi():
    profit = good("T1", max_drawdown_pct=0.0)
    assert sv.score_parts(profit)["calmar"] == 1.0
    assert sv.composite_score(profit) == pytest.approx(18.0 + 25.0 + 15.0 + 7.5 + 8.0)
    flat = good("T1", max_drawdown_pct=0.0, net_return_pct=0.0)
    assert sv.score_parts(flat)["calmar"] == 0.0 and sv.composite_score(flat) == 0.0
    loss = good("T1", max_drawdown_pct=0.0, net_return_pct=-3.0)
    assert sv.score_parts(loss)["calmar"] == 0.0 and sv.score_text(loss) == sv.LOSS_SCORE


def test_untung_dengan_semua_bagian_nol_bukan_teks_rugi():
    item = good(
        "T1", sharpe_annual=-1.0, profit_factor=0.9, p_adjusted=1.0, stability={"n_periods": 2, "n_positive": 0}
    )
    item["metrics"]["max_drawdown_pct"] = 10.0**9  # calmar mendekati nol
    assert sv.composite_score(item) == pytest.approx(0.0, abs=1e-6)
    assert sv.score_text(item).startswith("Sharpe tahunan 0,0 dari 30")


def test_penyetahunan_yang_meluap_membuat_skor_kosong():
    assert sv.score_parts(good("T1", net_return_pct=1000.0, n_days=0.001)) is None


@pytest.mark.parametrize(("trades", "few"), [(29, True), (30, False), (0, True), (1, True)])
def test_batas_jumlah_trade_untuk_peringatan_dan_peringkat(trades, few):
    """Keputusan pemilik 30 Des 2026: kurang dari 30 trade cukup diberi peringatan; nomor peringkat tetap ada."""
    item = good("T1", n_trades=trades)
    assert sv.few_trades(item) is few
    line = row(catalog(item))
    assert line["warning"] == (sv.FEW_TRADES if few else "")
    assert line["rank"] == "1" and line["score"] == "56,6"
    assert sv.detail(catalog(item), "alpha")["result"]["warning"] == line["warning"]
    assert sv.FEW_TRADES == "Kurang dari 30 trade: angka belum bisa dipegang"


@pytest.mark.parametrize("trades", [..., None, True, "40", float("nan")])
def test_jumlah_trade_tidak_tercatat_tanpa_peringatan_dan_tanpa_peringkat(trades):
    item = good("T1")
    if trades is ...:
        del item["n_trades"]
    else:
        item["n_trades"] = trades
    assert sv.few_trades(item) is False
    line = row(catalog(item))
    assert (line["warning"], line["rank"], line["score"]) == ("", "-", "56,6")
    assert sv.few_trades(None) is False


def test_urutan_daftar_skor_tertinggi_seri_urut_nama_lalu_tanpa_peringkat_urut_nama():
    names = ["zeta", "eta", "delta", "gamma", "beta", "alpha", "kappa", "iota", "theta"]
    specs = {name: spec(name) for name in names}
    rows = [
        good("T1", "zeta", sharpe_annual=2.0),  # skor tertinggi
        good("T2", "eta"),  # seri dengan delta, urut nama: delta lalu eta
        good("T3", "delta"),
        good("T4", "gamma", net_return_pct=-4.0),  # rugi: skor 0 tetapi tetap berperingkat
        good("T5", "beta", n_trades=29),  # sedikit trade: tetap berperingkat (seri dengan delta dan eta), berperingatan
        good("T6", "kappa", n_days=None),  # skor kosong: tanpa peringkat
        good("T7", "iota", n_trades=None),  # trade tidak tercatat: tanpa peringkat
        # alpha dan theta tanpa hasil
        secret("T8", "theta", touches_holdout=True),
    ]
    lines = sv.list_rows(sv.build_catalog(specs, rows))
    assert [(line["rank"], line["name"]) for line in lines] == [
        ("1", "zeta"),
        ("2", "beta"),
        ("3", "delta"),
        ("4", "eta"),
        ("5", "gamma"),
        ("-", "alpha"),
        ("-", "iota"),
        ("-", "kappa"),
        ("-", "theta"),
    ]
    by_name = {line["name"]: line for line in lines}
    assert by_name["alpha"]["score"] == "-" and by_name["alpha"]["verdict"] == sv.NO_RESULT
    assert by_name["beta"]["warning"] == sv.FEW_TRADES and by_name["beta"]["score"] == "56,6"
    assert by_name["gamma"]["score"] == "0,0" and by_name["kappa"]["score"] == "-"
    assert by_name["theta"]["score"] == "-" and by_name["theta"]["warning"] == ""


def test_kecerahan_menempel_ke_baris_yang_benar_setelah_diurutkan():
    specs = {name: spec(name) for name in ("alpha", "beta", "gamma")}
    rows = [
        good("T1", "alpha", n_trades=None, net_return_pct=20.0),  # trade tidak tercatat: tanpa peringkat, ke bawah
        good("T2", "beta", net_return_pct=2.0),
        good("T3", "gamma", net_return_pct=-10.0),
    ]
    lines = sv.list_rows(sv.build_catalog(specs, rows))
    assert [line["name"] for line in lines] == ["beta", "gamma", "alpha"]
    shade = {line["name"]: (line["net"], line["net_opacity"]) for line in lines}
    assert shade == {"alpha": ("+20,00%", "1.00"), "beta": ("+2,00%", "0.67"), "gamma": ("-10,00%", "0.45")}


def test_catatan_yang_menyentuh_holdout_tidak_memberi_skor():
    hidden = good("T2", sharpe_annual=3.0, n_trades=SECRET_TRADES)
    hidden["touches_holdout"] = True
    cat = catalog(record("T1"), hidden)
    line = row(cat)
    assert (line["evidence"], line["score"], line["rank"]) == ("T1 · Backtest", "-", "-")
    assert sv.detail(cat, "alpha")["result"]["score"] == "-"
    inside = good("T3")  # bertanda aman, tetapi rentangnya di dalam holdout
    inside.update(data_start="2026-06-01 00:00", data_end="2026-07-01 00:00")
    assert row(catalog(inside))["score"] == "-" and entry(catalog(inside))["n_hidden"] == 1


def test_detail_tanpa_hasil_punya_isian_skor_kosong():
    result = sv.detail(catalog(), "alpha")["result"]
    assert (result["score"], result["score_parts"], result["warning"]) == ("-", "-", "")
    assert sv.detail(catalog(), "tidak_ada")["result"]["score"] == "-"
    assert sv.score_parts(None) is None and sv.composite_score(None) is None and sv.score_text(None) == "-"


def test_skor_tidak_mengubah_catatan():
    item = good("T1")
    before = copy.deepcopy(item)
    sv.score_parts(item), sv.composite_score(item), sv.score_text(item), sv.few_trades(item)
    sv.list_rows(catalog(item))
    assert item == before


def test_tracker_asli_skor_dan_peringkat(first16):
    real = first16
    by_name = {line["name"]: line for line in sv.list_rows(real)}
    # Keduanya rugi setelah biaya: skor 0, seri, urut nama (donchian tepat di atas random_entry).
    # Strategi lain (mis. tsmom) boleh berada di atasnya; angkanya tidak dikunci di sini.
    lines = sv.list_rows(real)
    assert by_name["donchian_breakout"]["score"] == by_name["random_entry"]["score"] == "0,0"
    donchian, random_ = int(by_name["donchian_breakout"]["rank"]), int(by_name["random_entry"]["rank"])
    assert random_ == donchian + 1
    ranks = [line["rank"] for line in lines]
    numbered = [rank for rank in ranks if rank != "-"]
    assert numbered == [str(place) for place in range(1, len(numbered) + 1)] and ranks[: len(numbered)] == numbered
    assert by_name["donchian_breakout"]["warning"] == by_name["random_entry"]["warning"] == ""
    assert sv.detail(real, "random_entry")["result"]["score_parts"] == sv.LOSS_SCORE


def test_calmar_untuk_drawdown_kecil_tetap_dihitung_bukan_nilai_penuh():
    # 0,3% setahun dengan drawdown 0,2% -> calmar 1,5 -> setengah dari CALMAR_FULL.
    item = good("T1", net_return_pct=0.3, n_days=365, max_drawdown_pct=0.2)
    assert sv.score_parts(item)["calmar"] == pytest.approx(0.5)


def test_untung_dengan_skor_tepat_nol_tidak_ditulis_sebagai_rugi():
    # Untung sangat kecil dalam rentang sangat panjang: hasil tahunan menjadi tepat 0 di float.
    item = good(
        "T1",
        net_return_pct=1e-12,
        n_days=1e9,
        sharpe_annual=-1.0,
        profit_factor=1.0,
        p_adjusted=1.0,
        stability={"n_periods": 2, "n_positive": 0},
    )
    assert sv.composite_score(item) == 0.0
    assert sv.score_text(item) == (
        "Sharpe tahunan 0,0 dari 30; hasil tahunan dibanding drawdown 0,0 dari 25; periode positif 0,0 dari 20; "
        "profit factor 0,0 dari 15; signifikansi 0,0 dari 10"
    )


def test_urutan_tidak_bergantung_pada_urutan_entri_katalog():
    # Katalog dari luar boleh tidak urut nama; list_rows tetap mengurutkan seri dan sisa menurut nama.
    specs = {name: spec(name) for name in ("alpha", "beta", "gamma", "delta")}
    rows = [
        good("T1", "alpha"),
        good("T2", "beta"),
        good("T3", "gamma", n_trades=None),
        good("T4", "delta", n_trades=None),
    ]
    cat = sv.build_catalog(specs, rows)
    shuffled = {**cat, "entries": list(reversed(cat["entries"]))}
    assert [(line["rank"], line["name"]) for line in sv.list_rows(shuffled)] == [
        ("1", "alpha"),
        ("2", "beta"),
        ("-", "delta"),
        ("-", "gamma"),
    ]


# ---------------------------------------------------------------- tindak lanjut tinjauan M9
@pytest.mark.parametrize("p_adjusted", [-1.0, -1e-9, 1.0 + 1e-9, 1.7])
def test_p_terkoreksi_di_luar_nol_sampai_satu_tanpa_skor(p_adjusted):
    """p di luar 0 sampai 1 adalah catatan rusak. Dulu p = -1 MENAMBAH skor (bagian signifikansi penuh)."""
    item = good("T1", p_adjusted=p_adjusted)
    assert sv.score_parts(item) is None and sv.composite_score(item) is None and sv.score_text(item) == "-"
    assert row(catalog(item))["score"] == "-" and row(catalog(item))["rank"] == "-"


@pytest.mark.parametrize("p_adjusted", [0.0, 1.0])
def test_p_terkoreksi_tepat_di_batas_tetap_diberi_skor(p_adjusted):
    assert sv.score_parts(good("T1", p_adjusted=p_adjusted)) is not None


@pytest.mark.parametrize(
    "changes",
    [
        {"touches_holdout": True},
        {"touches_holdout": None},
        {"kind": "holdout_open"},
        {"data_start": "2026-05-01 00:00", "data_end": "2026-06-01 00:00"},
    ],
)
def test_fungsi_skor_dipanggil_langsung_menolak_catatan_holdout_atau_bukan_hasil(changes):
    """Bukan hanya `build_catalog`: fungsi publiknya sendiri tidak memberi skor pada catatan seperti ini."""
    item = {**good("T1"), **changes}
    assert sv.composite_score(good("T1")) is not None  # kontrol: catatan yang sama tanpa perubahan punya skor
    assert sv.score_parts(item) is None and sv.composite_score(item) is None and sv.score_text(item) == "-"


@pytest.mark.parametrize(("n_trades", "warned"), [(30.0, False), (29.5, False), (30.1, False), (29, True), (30, False)])
def test_jumlah_trade_bukan_bilangan_bulat_tanpa_peringkat_dan_tanpa_peringatan(n_trades, warned):
    """Peringkat dan peringatan memakai aturan yang sama dengan kolom Trade: hanya bilangan bulat yang sah."""
    shown = row(catalog(good("T1", n_trades=n_trades)))
    whole_number = isinstance(n_trades, int)
    assert (shown["trades"] == "-") is (not whole_number)
    assert sv.few_trades(good("T1", n_trades=n_trades)) is warned
    assert (shown["warning"] != "") is warned
    assert shown["rank"] == ("1" if whole_number else "-")


# ---------------------------------------------------------------- tindak lanjut tinjauan arsip (30 Des 2026)
@pytest.mark.parametrize(
    ("start", "end"),
    [
        ("2026-05-02", "2026-05-06"),  # tanggal saja, tanpa jam
        ("2026-05-02T00:00:00", "2026-05-06T00:00:00"),
        ("2026-05-02T00:00:00+00:00", "2026-05-06T00:00:00+00:00"),
        ("2026-05-02 08:00:00+08:00", "2026-05-06 08:00:00+08:00"),  # zona lain, saat yang sama
        ("2026-04-01", "2026-05-02"),  # hanya ujungnya yang masuk holdout
    ],
)
def test_tanggal_holdout_dalam_bentuk_lain_tetap_ditolak(start, end):
    """Dulu hanya `YYYY-MM-DD HH:MM` yang dikenali, jadi tanggal tanpa jam lolos dari pemeriksaan holdout."""
    inside = secret("T1")
    inside.update(touches_holdout=False, data_start=start, data_end=end)
    cat = catalog(inside)
    assert entry(cat)["record"] is None and entry(cat)["n_hidden"] == 1
    assert not leaked(dump([sv.list_rows(cat), sv.detail(cat, "alpha")]))


def test_tanggal_saja_di_luar_holdout_tetap_dipakai_dan_ditampilkan_wita():
    item = good("T1")
    item.update(data_start="2024-01-01", data_end="2024-02-01T00:00:00+00:00")
    cat = catalog(item)
    assert entry(cat)["record"]["id"] == "T1"
    assert sv.wita_text("2024-01-01") == sv.wita_text("2024-01-01 00:00")
