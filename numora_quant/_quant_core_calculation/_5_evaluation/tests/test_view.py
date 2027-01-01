"""Isi layar Trade Evaluation: dua sumber menghasilkan bentuk yang sama, dan galat menjadi pesan."""

import ast
from pathlib import Path

import pytest

from numora_quant._quant_core_calculation._5_evaluation import trade_log as tl
from numora_quant._quant_core_calculation._5_evaluation import view as ev

from ._helpers import WEB_CSV, make_session, trade

ORDERS = [
    {"kind": "intent", "client_id": "a", "event": "entry"},
    {
        "kind": "result",
        "client_id": "a",
        "event": "entry",
        "executed_qty": "0.010",
        "slip_bps": 2.0,
        "delay_ms": 400,
        "paper_price": 80_000.0,
    },
    {"kind": "rejected", "client_id": "b", "code": -2019},
]


@pytest.fixture
def folders(tmp_path):
    live, real = tmp_path / "live", tmp_path / "real"
    rows = [trade(0, 10.0, r=1.0), trade(30, -5.0, r=-0.5, side="SHORT"), trade(60, -5.0, r=-0.5)]
    make_session(live, "paper1", rows)
    make_session(live, "cermin", rows[:1], orders=ORDERS, mode="testnet")
    make_session(live, "buatan", [], data_source="synthetic", mode="demo")
    return {"runtime_dir": live, "real_dir": real}


def values(rows):
    return {row["label"]: row["value"] for row in rows}


def test_session_view_shows_summary_costs_breakdowns_curve_and_trades(folders):
    view = ev.build(ev.SOURCE_SESSION, "paper1", ev.DEFAULT_FORM, **folders)
    assert view["ready"] and view["error"] == "" and view["has_r"] and view["symbols"] == ["BTCUSDT"]
    summary = values(view["summary"])
    assert summary["Jumlah trade"] == "3 (1 menang, 2 rugi, 0 impas)"
    assert summary["Hasil bersih"] == "+0,00 USDT (+0,00% dari modal awal 10.000,00)"
    assert summary["Rentang"] == "2026-11-02 08:00 s.d. 2026-11-04 21:00 WITA"
    assert summary["Penurunan terdalam"] == "10,00 USDT (0,10%)"
    assert summary["Rata-rata R"] == "+0,00 R (median -0,50 R)"
    costs = values(view["costs"])
    assert costs["Biaya total"] == "4,5000 USDT" and costs["Funding"] == "0,0000 USDT"
    about = values(view["about"])
    assert about["Mode"].startswith("paper") and about["Cermin ke bursa"] == "tidak"
    assert about["Model biaya paper"] == "fee 5,0 bps, slippage 2,0 bps per sisi"
    assert view["execution"] == [] and "tidak mengirim order" in view["execution_note"]
    assert set(view["breakdowns"]) == set(ev.BREAK_TABS)
    days = view["breakdowns"]["Hari"]
    assert [row["label"] for row in days] == ["Senin", "Selasa", "Rabu"]
    assert days[0]["win_alpha"] == "0.80" and days[1]["win_alpha"] == "0"  # tertinggi paling pekat, nol tanpa warna
    assert {row["share_alpha"] for row in days} == {"0.80"}
    assert [row["n"] for row in view["breakdowns"]["R"]] == ["0", "0", "2", "0", "1", "0", "0"]
    assert view["curve"]["time"][0] == "2026-11-02 08:00:00" and view["curve"]["pnl"] == [0.0, 10.0, 5.0, 0.0]
    newest = view["trades"][0]
    assert (newest["no"], newest["entry_time"], newest["net_pnl"], newest["cumulative"]) == (
        "3",
        "2026-11-04 20:00",
        "-5,0000",
        "+0,00",
    )
    assert newest["hold"] == "1 j 00 m" and view["lines"][0].startswith("3 trade selesai")


def test_filters_narrow_the_trades_and_say_so(folders):
    form = {**ev.DEFAULT_FORM, "side": "SHORT"}
    view = ev.build(ev.SOURCE_SESSION, "paper1", form, **folders)
    assert values(view["summary"])["Jumlah trade"] == "1 (0 menang, 1 rugi, 0 impas)"
    assert "Saringan aktif: 1 dari 3 trade dinilai." in view["warnings"]
    dated = ev.build(ev.SOURCE_SESSION, "paper1", {**ev.DEFAULT_FORM, "start": "2026-11-04"}, **folders)
    assert [row["no"] for row in dated["trades"]] == ["1"]
    ignored = ev.build(ev.SOURCE_SESSION, "paper1", {**ev.DEFAULT_FORM, "side": "x", "symbol": "XRPUSDT"}, **folders)
    assert len(ignored["trades"]) == 3


def test_mirrored_session_shows_exchange_fills_and_synthetic_data_is_flagged(folders):
    view = ev.build(ev.SOURCE_SESSION, "cermin", ev.DEFAULT_FORM, **folders)
    execution = values(view["execution"])
    assert (execution["Order dikirim"], execution["Terisi"]) == ("1", "1")
    assert execution["Ditolak bursa"] == "1 (kode -2019: 1)"
    assert execution["Selisih isian rata-rata"].startswith("+2,00 bps")
    assert execution["Perkiraan selisih dalam USDT"] == "+0,1600 USDT"
    assert view["execution_rows"] == [{"event": "entry", "n": "1", "slip": "+2,00", "delay": "400"}]
    assert values(view["about"])["Cermin ke bursa"].startswith("ya")
    fake = ev.build(ev.SOURCE_SESSION, "buatan", ev.DEFAULT_FORM, **folders)
    assert any("candle BUATAN" in text for text in fake["warnings"]) and fake["trades"] == []


def test_real_account_view_comes_from_an_imported_file(folders):
    name, message = ev.import_file(WEB_CSV.encode(), "Riwayat Trade.csv", real_dir=folders["real_dir"])
    assert name == "Riwayat_Trade" and "5 isian terbaca menjadi 2 trade selesai" in message
    assert "1 posisi belum tertutup" in message
    view = ev.build(ev.SOURCE_REAL, name, {**ev.DEFAULT_FORM, "capital": "1000"}, **folders)
    assert view["ready"] and not view["has_r"] and view["symbols"] == ["BTCUSDT"]
    summary = values(view["summary"])
    assert summary["Jumlah trade"] == "2 (2 menang, 0 rugi, 0 impas)"
    assert summary["Hasil bersih"] == "+23,39 USDT (+2,34% dari modal awal 1.000,00)"
    assert summary["Rata-rata R"].startswith("- (")
    costs = values(view["costs"])
    assert costs["Funding"] == "tidak ada di berkas" and costs["Slippage"] == "sudah termasuk di harga isian"
    execution = values(view["execution"])
    assert execution["Porsi maker"] == "tidak ada di berkas" and execution["Tarif fee nyata"] == "3,34 bps"
    assert any("belum tertutup" in text for text in view["warnings"])
    assert any("BNB" in text and "TIDAK dikurangkan" in text for text in view["warnings"])
    assert view["breakdowns"]["R"] == [] and view["lines"][-1].startswith("Akun asli: funding")
    plain = ev.build(ev.SOURCE_REAL, name, ev.DEFAULT_FORM, **folders)
    assert values(plain["summary"])["Hasil bersih"] == "+23,39 USDT"


def test_import_message_reports_what_was_skipped_or_missing(folders):
    text = (
        "time,symbol,side,price,qty\n1793581200000,BTCUSDT,BUY,100,1\n1793584800000,BTCUSDT,SELL,110,1\nx,B,BUY,1,1\n"
    )
    _, message = ev.import_file(text.encode(), "a.csv", real_dir=folders["real_dir"])
    assert (
        "2 isian terbaca menjadi 1 trade selesai" in message and "1 baris dilewati (waktu tidak terbaca: 1)" in message
    )
    assert "kolom laba terealisasi tidak ada" in message and "kolom fee tidak ada" in message
    with pytest.raises(tl.ImportFailed):
        ev.import_file(b"bukan,riwayat\n1,2\n", "b.csv", real_dir=folders["real_dir"])
    assert tl.list_imports(folders["real_dir"]) == ["a"]  # berkas yang gagal dibaca tidak disimpan


def test_missing_sources_become_a_message_not_an_exception(folders):
    for source, name in ((ev.SOURCE_SESSION, "tidak_ada"), (ev.SOURCE_REAL, "tidak_ada"), (ev.SOURCE_SESSION, "../x")):
        view = ev.build(source, name, ev.DEFAULT_FORM, **folders)
        assert not view["ready"] and view["error"] != "" and view["trades"] == []
    assert "Belum ada sesi" in ev.build(ev.SOURCE_SESSION, "", ev.DEFAULT_FORM, **folders)["error"]
    assert "Belum ada berkas" in ev.build(ev.SOURCE_REAL, "", ev.DEFAULT_FORM, **folders)["error"]
    found = ev.sources(**folders)
    assert sorted(found["sessions"]) == ["buatan", "cermin", "paper1"] and found["imports"] == []


def test_capital_and_hold_text():
    assert ev.parse_capital("1000") == 1000.0 and ev.parse_capital("1.500,5") == 1500.5
    assert [ev.parse_capital(text) for text in ("", "abc", "0", "-5")] == [None] * 4
    assert [ev._hold(m) for m in (5, 65, 1500, None)] == ["5 m", "1 j 05 m", "1 h 1 j", "-"]


def test_calculation_modules_do_not_import_reflex_or_plotly():
    folder = Path(ev.__file__).parent
    for path in folder.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names = [
            n.names[0].name if isinstance(n, ast.Import) else (n.module or "")
            for n in ast.walk(tree)
            if isinstance(n, (ast.Import, ast.ImportFrom))
        ]
        assert not any(name.split(".")[0] in ("reflex", "plotly") or "_quant_core_visual" in name for name in names)
