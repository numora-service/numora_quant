"""`run_live.py --mode testnet` dari ujung ke ujung dengan bursa tiruan. Tanpa jaringan dan tanpa kunci asli."""

from __future__ import annotations

import dataclasses
import json
import re
import sys
from decimal import Decimal

import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io.base import DataSourceError
from numora_quant._quant_core_calculation._1_data_n_research.io.binance_signed import (
    ENV_KEY,
    ENV_SECRET,
    OrderRejected,
)
from numora_quant._quant_core_calculation._2_strategy.risk.models import SymbolFilters
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.tracker import TestTracker
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import cli
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.cli import main
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.exchange_mirror import ORDERS_FILE

from ._helpers import MINUTE, T0, FakeClock
from .test_exchange_mirror import MemoryExchange
from .test_live_cli import NOW, PAPER, connector, fetcher, read_lines

RULES = SymbolFilters(
    symbol="BTCUSDT",
    tick_size=Decimal("0.1"),
    step_size=Decimal("0.001"),
    min_qty=Decimal("0.001"),
    min_notional=Decimal("5"),
    max_qty=Decimal("1000"),
)
SIZE_ARGS = ("--step", "--min-qty", "--min-notional")


def _without_size_rules(argv):
    out, skip = [], False
    for item in argv:
        if skip:
            skip = False
            continue
        if item in SIZE_ARGS:
            skip = True
            continue
        out.append(item)
    return out


BASE_ARGS = _without_size_rules(PAPER)[2:]  # tanpa "--mode paper"


def run(
    tmp_path,
    session,
    *extra,
    mode="testnet",
    ex=None,
    script=range(100, 300),
    minute=100.5,
    hypothesis=True,
    rules=RULES,
    fetch=None,
    urls=None,
    use_exchange=True,
    size_rules=False,
):
    ex = MemoryExchange() if ex is None and use_exchange else ex
    lines: list[str] = []
    argv = ["--mode", mode, *BASE_ARGS, "--session", session, "--runtime-dir", str(tmp_path / "live")]
    argv += ["--tracker", str(tmp_path / "tracker.jsonl")]
    if size_rules:
        argv += ["--step", "0.001", "--min-qty", "0.001", "--min-notional", "5"]
    if hypothesis:
        argv += ["--hypothesis", "Uji pipa order testnet; bukan penilaian strategi"]
    asked: list[str] = []

    def filters(symbol):
        asked.append(symbol)
        return rules

    code = main(
        [*argv, *extra],
        out=lines.append,
        now=NOW,
        connect=connector(script, urls=urls),
        fetch_bars=fetch or fetcher(),
        clock=FakeClock(T0 + int(minute * MINUTE)),
        exchange=ex if use_exchange else None,
        exchange_filters=filters,
        sleep=lambda s: None,
    )
    text = "\n".join(lines)
    return code, text, tmp_path / "live" / session, ex


def orders(folder):
    return read_lines(folder / ORDERS_FILE)


def trade_events(folder):
    return [row for row in read_lines(folder / "journal.jsonl") if row.get("type") in ("entry", "exit")]


def test_sesi_testnet_baru_dari_ujung_ke_ujung(tmp_path):
    urls: list[str] = []
    code, text, folder, ex = run(tmp_path, "tn1", urls=urls)
    assert code == 0, text
    first = text.splitlines()[0]
    assert first.startswith("TESTNET") and "BTCUSDT futures_testnet" in first and "sesi 'tn1'" in first
    assert urls and all(url.startswith("wss://demo-fstream.binance.com/") for url in urls)
    (record,) = TestTracker(tmp_path / "tracker.jsonl").records()
    assert record["n_tests"] == 1 and record["session"] == "tn1"
    assert "testnet" in record["note"]

    rows = orders(folder)
    kinds = [row["kind"] for row in rows]
    assert kinds[:2] == ["session", "start"]
    intents = [row for row in rows if row["kind"] == "intent"]
    results = [row for row in rows if row["kind"] == "result"]
    assert intents and len(intents) == len(results) == len(ex.sent)
    events = trade_events(folder)
    assert len(ex.sent) == len(events) >= 2
    assert [row["event"] for row in intents] == [event["type"] for event in events]
    assert ex.position == Decimal(results[-1]["held"])

    live = json.loads((folder / "live.json").read_text(encoding="utf-8"))
    block = live["exchange"]
    assert block["venue"] == "futures_testnet" and block["sent"] == len(ex.sent)
    assert Decimal(block["held"]) == ex.position
    assert "Order testnet   :" in text and "Order uang mainan dikirim ke Binance Demo Trading" in text
    journal = read_lines(folder / "journal.jsonl")
    assert journal[0]["type"] == "start" and journal[0].get("mode") == "testnet"
    assert not (folder / "orders.lock").exists()


def test_mode_testnet_menolak_pasar_lain(tmp_path):
    code, text, folder, ex = run(tmp_path, "tn", "--market", "futures")
    assert code == 2 and "futures_testnet" in text and "'futures' ditolak" in text
    assert not folder.exists() and ex.reads == []


def test_market_bawaan_per_mode(tmp_path):
    code, text, _, _ = run(tmp_path, "tn", "--market", "futures_testnet")
    assert code == 0 and "BTCUSDT futures_testnet" in text.splitlines()[0]
    code, text, _, _ = run(tmp_path, "pp", mode="paper", use_exchange=False, size_rules=True)
    assert code == 0, text
    assert text.splitlines()[0].startswith("PAPER") and "BTCUSDT futures |" in text.splitlines()[0]


def test_tanpa_kunci_tidak_ada_jaringan_dan_tidak_ada_catatan(tmp_path, monkeypatch):
    monkeypatch.delenv(ENV_KEY, raising=False)
    monkeypatch.delenv(ENV_SECRET, raising=False)
    calls: list[tuple[int, int]] = []
    asked = []

    def boom(symbol):
        asked.append(symbol)
        raise AssertionError("exchangeInfo tidak boleh diminta tanpa kunci")

    lines: list[str] = []
    argv = ["--mode", "testnet", *BASE_ARGS, "--session", "tn", "--runtime-dir", str(tmp_path / "live")]
    argv += ["--tracker", str(tmp_path / "tracker.jsonl"), "--hypothesis", "uji"]
    code = main(
        argv,
        out=lines.append,
        now=NOW,
        connect=connector(range(100, 120)),
        fetch_bars=fetcher(calls),
        clock=FakeClock(T0 + int(100.5 * MINUTE)),
        exchange_filters=boom,
        sleep=lambda s: None,
    )
    text = "\n".join(lines)
    assert code == 2 and ENV_KEY in text
    assert calls == [] and asked == []
    assert not (tmp_path / "live").exists()
    assert TestTracker(tmp_path / "tracker.jsonl").records() == []


@pytest.mark.parametrize("setup", [{"position": "0.010"}, {"open_orders": 1}, {"hedge": True}])
def test_akun_belum_bersih_tidak_membuat_catatan(tmp_path, setup):
    code, text, folder, ex = run(tmp_path, "tn", ex=MemoryExchange(**setup))
    assert code == 2 and "Tidak bisa dijalankan" in text
    assert TestTracker(tmp_path / "tracker.jsonl").records() == []
    assert not (folder / ORDERS_FILE).exists()
    assert ex.sent == []


def test_aturan_ukuran_diisi_dari_bursa(tmp_path):
    code, text, folder, _ = run(tmp_path, "tn", script=range(100, 140))
    assert code == 0, text
    state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    flat = json.dumps(state)
    assert "0.001" in flat


@pytest.mark.parametrize(
    ("extra", "needle"),
    [
        (["--step", "0.01"], "--step 0.01 (bursa: 0.001)"),
        (["--min-notional", "100"], "--min-notional 100 (bursa: 5)"),
        (["--min-qty", "0.002"], "--min-qty 0.002 (bursa: 0.001)"),
    ],
)
def test_aturan_ukuran_yang_berbeda_dari_bursa_ditolak(tmp_path, extra, needle):
    code, text, folder, ex = run(tmp_path, "tn", *extra)
    assert code == 2 and needle in text
    assert not folder.exists() and ex.sent == []
    assert TestTracker(tmp_path / "tracker.jsonl").records() == []


def test_aturan_ukuran_yang_sama_dengan_bursa_diterima(tmp_path):
    code, text, _, _ = run(tmp_path, "tn", "--step", "0.0010", "--min-qty", "0.001", script=range(100, 140))
    assert code == 0, text


def test_aturan_ukuran_bukan_angka_ditolak(tmp_path):
    code, text, folder, _ = run(tmp_path, "tn", "--step", "abc")
    assert code == 2 and "Tidak bisa dijalankan" in text and not folder.exists()


def test_aturan_ukuran_bursa_dipakai_utuh_termasuk_max_qty(tmp_path, monkeypatch):
    configs = []
    real = cli.LiveEngine

    def capture(spec, params, config, **kwargs):
        configs.append(config)
        return real(spec, params, config, **kwargs)

    monkeypatch.setattr(cli, "LiveEngine", capture)
    tiny = dataclasses.replace(RULES, max_qty=Decimal("0.001"), tick_size=Decimal("0.5"))
    code, text, _, ex = run(tmp_path, "tn", rules=tiny)
    assert code == 0, text
    (config,) = configs
    assert config.filters == tiny
    assert ex.sent and all(Decimal(call["quantity"]) <= Decimal("0.001") for call in ex.sent)


def test_akun_belum_bersih_lalu_dibereskan_nama_sesi_tetap_bisa_dipakai(tmp_path):
    ex = MemoryExchange(position="0.010")
    code, text, folder, _ = run(tmp_path, "tn", ex=ex, script=range(100, 140))
    assert code == 2
    assert not (folder / "orders.lock").exists()
    ex.position = Decimal(0)
    code, text, folder, _ = run(tmp_path, "tn", ex=ex, script=range(100, 140))
    assert code == 0, text
    assert len(TestTracker(tmp_path / "tracker.jsonl").records()) == 1


def test_mati_sebelum_order_keluar_terkirim_lalu_resume_berhenti_tanpa_menutup_posisi_yatim(tmp_path):
    # Sesi rujukan: cari order keluar yang candlenya tidak sekaligus membuka posisi baru.
    code, _, reference, _ = run(tmp_path, "rujukan")
    assert code == 0
    events = trade_events(reference)
    entries = {event["time_ms"] for event in events if event["type"] == "entry"}
    lonely = [
        e["time_ms"] for e in events if e["type"] == "exit" and e["time_ms"] - e["time_ms"] % MINUTE not in entries
    ]
    assert lonely
    target = f"-{lonely[0]}-x"
    ex = MemoryExchange()

    def die_on_exit(call):
        if call["client_id"].endswith(target):
            ex.on_send = None
            raise KeyboardInterrupt  # program mati: engine sudah menyimpan posisi tertutup, order belum berangkat

    ex.on_send = die_on_exit
    code, text, folder, _ = run(tmp_path, "tn", ex=ex, script=range(100, 300))
    assert code == 0, text
    exit_intent = [row for row in orders(folder) if row["kind"] == "intent"][-1]
    assert exit_intent["reduce_only"] is True
    held_before = ex.position
    assert held_before != 0  # order keluar tidak pernah sampai: posisi bursa yatim
    state = json.loads((folder / "state.json").read_text(encoding="utf-8"))["engine"]
    assert state["broker"]["position"] is None  # akun paper sudah keluar
    stopped = state["last_base_time"]
    k = (stopped - T0) // MINUTE
    sent, cancels, stops = len(ex.sent), len(ex.cancels), {cid: stop.status for cid, stop in ex.stops.items()}
    code, text, _, _ = run(tmp_path, "tn", "--resume", ex=ex, script=range(k, k + 1), minute=k + 1.5, hypothesis=False)
    # Keputusan pemilik 30 Des 2026: tidak ditutup otomatis. Berhenti, KILL, stop dibiarkan, pesan berisi langkah.
    assert code == 2, text
    assert len(ex.sent) == sent and ex.position == held_before and len(ex.cancels) == cancels
    assert {cid: stop.status for cid, stop in ex.stops.items()} == stops
    assert (folder / "KILL").exists() and not (folder / "orders.lock").exists()
    assert "TIDAK ditutup otomatis" in text and f"{abs(held_before)}" in text and "--adopt-position" in text
    rows = orders(folder)
    assert [row["client_id"] for row in rows if row["kind"] == "resolved"] == [exit_intent["client_id"]]
    assert not [row for row in rows if row["kind"] == "intent" and row["event"] == "orphan"]
    assert [row["kind"] for row in rows].count("orphan") == 1
    journal = [row["type"] for row in read_lines(folder / "journal.jsonl")]
    assert journal.count("resume") == 0  # sesi yang ditolak cermin tidak tercatat dilanjutkan

    # Pemilik menutup posisi sendiri di Demo Trading, menghapus KILL, lalu menjalankan ulang sesuai pesan.
    ex.position = Decimal(0)
    (folder / "KILL").unlink()
    code, text, _, _ = run(
        tmp_path, "tn", "--resume", "--adopt-position", ex=ex, script=range(k, k + 1), minute=k + 1.5, hypothesis=False
    )
    assert code == 0, text
    assert len(ex.sent) == sent  # tetap tidak ada order penutup dari cermin
    assert [row["type"] for row in read_lines(folder / "journal.jsonl")].count("resume") == 1


@pytest.mark.parametrize(
    ("extra", "mode", "needle"),
    [
        (["--adopt-position"], "testnet", "--adopt-position"),
        (["--adopt-position"], "paper", "--adopt-position"),
        (["--reconcile-seconds", "-1"], "testnet", "--reconcile-seconds harus angka biasa dan tidak boleh negatif"),
        (["--reconcile-seconds", "nan"], "testnet", "--reconcile-seconds harus angka biasa"),
        (["--reconcile-seconds", "inf"], "testnet", "--reconcile-seconds harus angka biasa"),
        (["--reconcile-seconds=-inf"], "testnet", "--reconcile-seconds harus angka biasa"),
        (["--reconcile-seconds", "0"], "testnet", "--reconcile-seconds 0 tidak bisa dipakai bersama order stop"),
        (["--no-exchange-stop"], "paper", "--no-exchange-stop hanya untuk --mode testnet"),
        (["--no-exchange-stop"], "demo", "--no-exchange-stop hanya untuk --mode testnet"),
        (["--no-exchange-take-profit"], "paper", "--no-exchange-take-profit hanya untuk --mode testnet"),
        (["--no-exchange-take-profit"], "demo", "--no-exchange-take-profit hanya untuk --mode testnet"),
        (["--on-reject", "close"], "paper", "--on-reject hanya untuk --mode testnet"),
        (["--on-reject", "halt"], "demo", "--on-reject hanya untuk --mode testnet"),
    ],
)
def test_argumen_testnet_yang_salah(tmp_path, extra, mode, needle):
    code, text, folder, _ = run(tmp_path, "tn", *extra, mode=mode, size_rules=mode == "paper")
    assert code == 2 and needle in text
    assert not folder.exists()


def test_resume_sesi_testnet(tmp_path):
    code, text, folder, ex = run(tmp_path, "tn", script=range(100, 180))
    assert code == 0, text
    sent = len(ex.sent)
    code, text, _, _ = run(tmp_path, "tn", "--resume", ex=ex, script=range(219, 300), minute=220.5, hypothesis=False)
    assert code == 0, text
    assert len(ex.sent) >= sent
    rows = orders(folder)
    assert [row["kind"] for row in rows].count("session") == 1
    assert [row["kind"] for row in rows].count("start") == 2
    assert len(TestTracker(tmp_path / "tracker.jsonl").records()) == 1
    held = [row for row in rows if row["kind"] in ("result", "adopt")]
    assert ex.position == (Decimal(held[-1].get("held") or held[-1].get("after")) if held else 0)
    journal = [row["type"] for row in read_lines(folder / "journal.jsonl")]
    assert journal.count("resume") == 1


def test_resume_dengan_posisi_terbuka_meneruskan_arah_dan_ukuran_akun_paper(tmp_path, monkeypatch):
    seen: list[dict] = []
    real = cli.ExchangeMirror.start

    def spy(self, **kwargs):
        seen.append(kwargs)
        return real(self, **kwargs)

    monkeypatch.setattr(cli.ExchangeMirror, "start", spy)
    for end in range(140, 300, 3):
        code, text, folder, ex = run(tmp_path, f"tn{end}", script=range(100, end))
        assert code == 0, text
        if ex.position == 0:
            continue
        held, sent = ex.position, len(ex.sent)
        state = json.loads((folder / "state.json").read_text(encoding="utf-8"))["engine"]
        k = (state["last_base_time"] - T0) // MINUTE
        code, text, _, _ = run(
            tmp_path, f"tn{end}", "--resume", ex=ex, script=range(k, k + 1), minute=k + 1.5, hypothesis=False
        )
        assert code == 0, text
        # Rekaman uji ini berhenti dengan posisi SHORT: arah yang salah (+1) akan menutupnya sebagai posisi yatim.
        assert seen[-1]["resume"] is True and seen[-1]["paper_side"] == (1 if held > 0 else -1)
        assert Decimal(str(seen[-1]["paper_qty"])) == abs(held)
        after = orders(folder)
        assert not [row for row in after if row["kind"] in ("size_note", "adopt")]
        assert not [row for row in after if row["kind"] == "intent" and row["event"] == "orphan"]
        assert "ditutup sekarang" not in text and "PERHATIAN: akun testnet" not in text
        assert len(ex.sent) == sent
        return
    pytest.fail("tidak ada rentang yang berhenti dengan posisi terbuka")


def test_sesi_berhenti_menandai_cermin_agar_tidak_membuka_posisi_lagi(tmp_path, monkeypatch):
    reasons: list[str] = []
    real = cli.ExchangeMirror.stop_opening

    def spy(self, reason):
        reasons.append(reason)
        return real(self, reason)

    monkeypatch.setattr(cli.ExchangeMirror, "stop_opening", spy)
    code, text, _, _ = run(tmp_path, "tn", script=range(100, 140))
    assert code == 0, text
    assert reasons == ["sesi berhenti"]


def test_resume_sesi_testnet_dengan_mode_paper_ditolak(tmp_path):
    assert run(tmp_path, "tn", script=range(100, 140))[0] == 0
    code, text, _, _ = run(
        tmp_path,
        "tn",
        "--resume",
        mode="paper",
        use_exchange=False,
        size_rules=True,
        script=range(140, 160),
        hypothesis=False,
    )
    assert code == 2 and "--mode testnet" in text


def test_resume_sesi_paper_dengan_mode_testnet_ditolak(tmp_path):
    code, text, _, _ = run(tmp_path, "pp", mode="paper", use_exchange=False, size_rules=True, script=range(100, 140))
    assert code == 0, text
    code, text, folder, ex = run(tmp_path, "pp", "--resume", script=range(140, 160), hypothesis=False)
    assert code == 2 and ORDERS_FILE in text
    assert not (folder / ORDERS_FILE).exists() and ex.sent == []
    journal = [row["type"] for row in read_lines(folder / "journal.jsonl")]
    assert "resume" not in journal


def test_bursa_menolak_order_sesi_tetap_selesai(tmp_path):
    ex = MemoryExchange()

    def refuse(ex, call):
        raise OrderRejected("Margin is insufficient.", code=-2019, status=400)

    ex.reply = refuse
    code, text, folder, _ = run(tmp_path, "tn", ex=ex)
    assert code == 0, text
    assert (folder / "KILL").exists()
    assert len(ex.sent) == 1  # order pembuka berikutnya tidak dikirim
    assert "Cermin BERHENTI" in text
    rows = orders(folder)
    assert [row["kind"] for row in rows].count("rejected") == 1


@pytest.mark.parametrize(
    ("extra", "closed"), [((), True), (("--on-reject", "close"), True), (("--on-reject", "halt"), False)]
)
def test_stop_ditolak_bawaan_menutup_posisi_testnet(tmp_path, extra, closed):
    ex = MemoryExchange()

    def refuse(ex, call):
        raise OrderRejected("ditolak", code=-1111, status=400)

    ex.stop_reply = refuse
    code, text, folder, _ = run(tmp_path, "tn", *extra, ex=ex)
    assert code == 0, text
    assert (folder / "KILL").exists() and "Cermin BERHENTI" in text
    kinds = [row["kind"] for row in orders(folder)]
    live = json.loads((folder / "live.json").read_text(encoding="utf-8"))["exchange"]
    assert live["on_reject"] == ("halt" if extra[-1:] == ("halt",) else "close")
    assert len(ex.placed) == 1  # order pembuka berikutnya tidak dikirim, jadi tidak ada stop kedua
    if closed:
        assert ex.position == 0 and "flat" in kinds and "sudah DITUTUP" in text
        assert all(call["reduce_only"] for call in ex.sent[1:])
    else:
        # Perilaku lama: tidak ada order penutup dari cermin; hanya order keluar akun paper (bila ada) yang dikirim.
        assert "flatten" not in kinds and not any(re.search(r"-f\d+$", call["client_id"]) for call in ex.sent)


def first_open_end(tmp_path, *extra, ex_factory=MemoryExchange, prefix="tn"):
    """Jalankan sesi dengan akhir rekaman berbeda sampai ada yang berhenti dengan posisi terbuka."""
    for end in range(140, 300, 5):
        ex = ex_factory()
        code, text, folder, ex = run(tmp_path, f"{prefix}{end}", *extra, ex=ex, script=range(100, end))
        assert code == 0, text
        if ex.position != 0:
            return text, folder, ex
        assert "PERHATIAN: posisi" not in text
    pytest.fail("tidak ada rentang yang berhenti dengan posisi terbuka")


def test_posisi_masih_terbuka_dengan_stop_aktif_diperingatkan_dengan_harga_stop(tmp_path):
    text, folder, ex = first_open_end(tmp_path)
    (open_id,) = ex.open_stop_ids("BTCUSDT")
    trigger = ex.stops[open_id].trigger_price
    assert "PERHATIAN: posisi" in text
    assert f"Order stop di {trigger} (aktif pada pengecekan terakhir)" in text
    assert "take profit dan sinyal keluar strategi TIDAK jalan" in text
    assert "TIDAK punya order stop" not in text


def test_posisi_masih_terbuka_tanpa_stop_bursa_diperingatkan(tmp_path):
    text, folder, ex = first_open_end(tmp_path, "--no-exchange-stop")
    assert "PERHATIAN: posisi" in text and "TIDAK punya order stop yang dipastikan aktif di bursa" in text
    assert "aktif pada pengecekan terakhir" not in text and ex.placed == []


def test_posisi_terbuka_dengan_pengecekan_stop_terakhir_gagal_tidak_disebut_aktif(tmp_path, monkeypatch):
    real = cli.ExchangeMirror.stop_opening

    def deaf(self, reason):
        # Sesi berhenti: pengecekan terakhir (pencocokan saat berhenti) tidak bisa menanyakan order stop.
        self.exchange.errors["find_stop"] = DataSourceError("diam")
        return real(self, reason)

    monkeypatch.setattr(cli.ExchangeMirror, "stop_opening", deaf)
    text, folder, ex = first_open_end(tmp_path)
    live = json.loads((folder / "live.json").read_text(encoding="utf-8"))["exchange"]
    assert live["stop_check_error"]
    assert "TIDAK punya order stop yang dipastikan aktif di bursa" in text
    assert "aktif pada pengecekan terakhir" not in text


def test_sesi_paper_biasa_tidak_punya_blok_exchange(tmp_path):
    code, text, folder, _ = run(tmp_path, "pp", mode="paper", use_exchange=False, size_rules=True)
    assert code == 0, text
    live = json.loads((folder / "live.json").read_text(encoding="utf-8"))
    assert "exchange" not in live
    assert not (folder / ORDERS_FILE).exists()
    assert "Order testnet" not in text and "PERHATIAN" not in text


# ---------------------------------------------------------------------- order stop di bursa
def test_bawaan_memasang_order_stop_di_kelipatan_tick_bursa(tmp_path):
    code, text, folder, ex = run(tmp_path, "tn")
    assert code == 0, text
    assert ex.placed
    for call in ex.placed:
        price = Decimal(call["trigger_price"])
        assert price > 0 and price % RULES.tick_size == 0
        assert call["side"] in ("BUY", "SELL") and call["client_id"].endswith("-s")
    live = json.loads((folder / "live.json").read_text(encoding="utf-8"))["exchange"]
    assert live["use_stop"] is True and live["stops_placed"] == len(ex.placed)
    assert any("order stop terpasang" in line for line in text.splitlines())


def test_order_stop_memakai_tick_dari_aturan_bursa(tmp_path):
    rules = dataclasses.replace(RULES, tick_size=Decimal("0.5"))
    code, text, _, ex = run(tmp_path, "tn", rules=rules)
    assert code == 0, text
    assert ex.placed and all(Decimal(call["trigger_price"]) % Decimal("0.5") == 0 for call in ex.placed)


def test_order_stop_di_sisi_berlawanan_dengan_order_masuk(tmp_path):
    code, text, folder, ex = run(tmp_path, "tn")
    assert code == 0, text
    entries = [call for call in ex.sent if call["client_id"].endswith("-e")]
    assert [call["side"] for call in ex.placed] == ["SELL" if c["side"] == "BUY" else "BUY" for c in entries]


def test_no_exchange_stop_tidak_memasang_order_stop(tmp_path):
    code, text, folder, ex = run(tmp_path, "tn", "--no-exchange-stop")
    assert code == 0, text
    assert ex.sent and ex.placed == [] and ex.cancels == []
    live = json.loads((folder / "live.json").read_text(encoding="utf-8"))["exchange"]
    assert live["use_stop"] is False and live["stop"] is None


def test_no_exchange_stop_boleh_bersama_reconcile_nol(tmp_path):
    code, text, _, ex = run(tmp_path, "tn", "--no-exchange-stop", "--reconcile-seconds", "0")
    assert code == 0, text
    assert ex.placed == []


def test_resume_meneruskan_harga_stop_akun_paper_dan_stop_lama_dipakai(tmp_path, monkeypatch):
    seen = []
    real = cli.ExchangeMirror.start

    def spy(self, **kwargs):
        seen.append(kwargs)
        return real(self, **kwargs)

    monkeypatch.setattr(cli.ExchangeMirror, "start", spy)
    text, folder, ex = first_open_end(tmp_path)
    state = json.loads((folder / "state.json").read_text(encoding="utf-8"))["engine"]
    paper = state["broker"]["position"]
    placed = len(ex.placed)
    k = (state["last_base_time"] - T0) // MINUTE
    code, text, _, _ = run(
        tmp_path, folder.name, "--resume", ex=ex, script=range(k, k + 1), minute=k + 1.5, hypothesis=False
    )
    assert code == 0, text
    assert seen[-1]["paper_stop"] == paper["stop"]
    assert len(ex.placed) == placed  # stop lama di harga stop akun paper tetap dipakai
    assert "masih terpasang" in text


def test_resume_dengan_stop_lama_di_harga_lain_mengganti_ke_harga_stop_paper(tmp_path):
    text, folder, ex = first_open_end(tmp_path)
    (old,) = ex.open_stop_ids("BTCUSDT")
    shifted = ex.stops[old].trigger_price + Decimal(1) * (1 if ex.stops[old].side == "BUY" else -1)
    ex.stops[old] = dataclasses.replace(ex.stops[old], trigger_price=shifted)
    state = json.loads((folder / "state.json").read_text(encoding="utf-8"))["engine"]
    k = (state["last_base_time"] - T0) // MINUTE
    code, text, _, _ = run(
        tmp_path, folder.name, "--resume", ex=ex, script=range(k, k + 1), minute=k + 1.5, hypothesis=False
    )
    assert code == 0, text
    assert ex.stops[old].status == "CANCELED"
    (new,) = ex.open_stop_ids("BTCUSDT")
    assert new != old and ex.stops[new].trigger_price == shifted - Decimal(1) * (
        1 if ex.stops[new].side == "BUY" else -1
    )
    assert "diganti" in text


def _checker_calls(monkeypatch):
    """Hitung panggilan reconcile yang datang dari pencocokan berkala (bukan dari jalur order)."""
    calls = []
    real = cli.ExchangeMirror.reconcile

    def spy(self):
        caller = sys._getframe(1).f_code.co_name
        if caller not in ("_on_entry", "_on_exit", "_paper_session"):  # jalur order dan pencocokan saat berhenti
            calls.append(caller)
        return real(self)

    monkeypatch.setattr(cli.ExchangeMirror, "reconcile", spy)
    monkeypatch.setattr(cli, "_GUARD_SECONDS", 0.0)  # tanpa jeda sungguhan
    return calls


def test_reconcile_nol_tanpa_stop_yang_dijaga_tidak_mencocokkan_berkala(tmp_path, monkeypatch):
    calls = _checker_calls(monkeypatch)
    asked = []
    real = cli.ExchangeMirror.guarding

    monkeypatch.setattr(cli.ExchangeMirror, "guarding", property(lambda self: asked.append(True) or real.fget(self)))
    code, text, _, ex = run(tmp_path, "tn", "--no-exchange-stop", "--reconcile-seconds", "0")
    assert code == 0, text
    assert asked  # pemeriksa tetap jalan dan menanyakan apakah ada yang harus dijaga
    assert calls == []


def test_reconcile_nol_dengan_stop_warisan_tetap_mencocokkan_berkala(tmp_path, monkeypatch):
    text, folder, ex = first_open_end(tmp_path)  # sesi pertama: order stop terpasang, posisi terbuka
    calls = _checker_calls(monkeypatch)

    # Order stop warisan tidak bisa dibatalkan, jadi tetap dipegang (dan harus dijaga) sampai sesi berhenti.
    def deaf(ex, client_id):
        raise DataSourceError("diam")

    ex.cancel_reply = deaf
    state = json.loads((folder / "state.json").read_text(encoding="utf-8"))["engine"]
    k = (state["last_base_time"] - T0) // MINUTE
    code, text, _, _ = run(
        tmp_path,
        folder.name,
        "--resume",
        "--no-exchange-stop",
        "--reconcile-seconds",
        "0",
        ex=ex,
        script=range(k, k + 40),
        minute=k + 1.5,
        hypothesis=False,
    )
    assert code == 0, text
    assert calls  # order stop warisan sesi sebelumnya tetap dijaga walau pencocokan berkala dimatikan


def test_tanpa_posisi_tetapi_stop_belum_dipastikan_batal_diperingatkan(tmp_path):
    ex = MemoryExchange()

    def deaf(ex, client_id):
        raise DataSourceError("diam")  # pembatalan tidak pernah sampai: order stop tetap terpasang

    ex.cancel_reply = deaf
    code, text, folder, ex = run(tmp_path, "tn", ex=ex)
    assert code == 0, text
    assert ex.position == 0  # order penutup tetap dikirim
    (left,) = ex.open_stop_ids("BTCUSDT")
    assert f"PERHATIAN: catatan sesi tidak memegang posisi, tetapi order stop {left} belum dipastikan batal" in text
    assert "PERHATIAN: posisi" not in text


def test_tanpa_posisi_dan_tanpa_stop_tidak_ada_peringatan(tmp_path):
    for end in range(160, 300, 5):
        code, text, _, ex = run(tmp_path, f"tn{end}", script=range(100, end))
        assert code == 0, text
        if ex.position == 0 and ex.sent:
            assert ex.open_stop_ids("BTCUSDT") == [] and ex.placed  # stop pernah dipasang lalu dibatalkan
            assert "PERHATIAN" not in text
            return
    pytest.fail("tidak ada rentang yang berhenti tanpa posisi setelah berdagang")


@pytest.mark.parametrize("change", ["TRIGGERED", "MISMATCH"])
def test_posisi_terbuka_dengan_stop_bukan_new_tidak_disebut_aktif(tmp_path, monkeypatch, change):
    real = cli.ExchangeMirror.stop_opening

    def twist(self, reason):
        # Sesi berhenti: pengecekan terakhir berhasil, tetapi order stop tidak lagi berstatus NEW yang cocok.
        if self.stop is not None:
            client_id = self.stop["client_id"]
            stop = self.exchange.stops[client_id]
            if change == "TRIGGERED":
                self.exchange.stops[client_id] = dataclasses.replace(stop, status="TRIGGERED")
            else:
                self.exchange.stops[client_id] = dataclasses.replace(stop, trigger_price=stop.trigger_price + 1)
        return real(self, reason)

    monkeypatch.setattr(cli.ExchangeMirror, "stop_opening", twist)
    text, folder, ex = first_open_end(tmp_path)
    live = json.loads((folder / "live.json").read_text(encoding="utf-8"))["exchange"]
    assert live["stop"]["status"] == change and not live["stop_check_error"]
    assert "TIDAK punya order stop yang dipastikan aktif di bursa" in text
    assert "aktif pada pengecekan terakhir" not in text and "tetap hidup di bursa" not in text


# ---------------------------------------------------------------------- order take profit bursa
def with_take_profit(monkeypatch):
    """Strategi uji tidak memakai take profit; beri setiap kejadian masuk take profit 2R supaya jalurnya teruji."""
    real = cli.ExchangeMirror.handle

    def handle(self, events):
        out = []
        for event in events:
            if event.get("type") == "entry":
                risk = event["fill_price"] - event["stop"]
                event = {**event, "take_profit": event["fill_price"] + 2 * risk}
            out.append(event)
        return real(self, out)

    monkeypatch.setattr(cli.ExchangeMirror, "handle", handle)


@pytest.mark.parametrize(
    ("extra", "wanted"),
    [((), True), (("--no-exchange-take-profit",), False), (("--no-exchange-stop",), False)],
)
def test_take_profit_bursa_bawaan_aktif_dan_bisa_dimatikan(tmp_path, monkeypatch, extra, wanted):
    with_take_profit(monkeypatch)
    code, text, folder, ex = run(tmp_path, "tn", *extra)
    assert code == 0, text
    live = json.loads((folder / "live.json").read_text(encoding="utf-8"))["exchange"]
    assert live["use_take_profit"] is wanted
    entries = [call for call in ex.sent if call["client_id"].endswith("-e")]
    if wanted:
        assert entries and len(ex.tp_placed) == len(entries)
        assert [call["side"] for call in ex.tp_placed] == [call["side"] for call in ex.placed]
    else:
        assert ex.tp_placed == []
    if "--no-exchange-stop" not in extra:
        assert len(ex.placed) == len(entries)  # order stop tetap dipasang


def test_resume_meneruskan_take_profit_akun_paper(tmp_path, monkeypatch):
    seen = []
    real = cli.ExchangeMirror.start

    def spy(self, **kwargs):
        seen.append(kwargs)
        return real(self, **kwargs)

    monkeypatch.setattr(cli.ExchangeMirror, "start", spy)
    text, folder, ex = first_open_end(tmp_path)
    state = json.loads((folder / "state.json").read_text(encoding="utf-8"))["engine"]
    paper = state["broker"]["position"]
    k = (state["last_base_time"] - T0) // MINUTE
    code, text, _, _ = run(
        tmp_path, folder.name, "--resume", ex=ex, script=range(k, k + 1), minute=k + 1.5, hypothesis=False
    )
    assert code == 0, text
    assert "paper_take_profit" in seen[-1] and seen[-1]["paper_take_profit"] == paper.get("take_profit")


def test_posisi_masih_terbuka_dengan_take_profit_aktif_disebut_di_peringatan(tmp_path, monkeypatch):
    with_take_profit(monkeypatch)
    text, folder, ex = first_open_end(tmp_path)
    live = [cid for cid in ex.open_stop_ids("BTCUSDT") if cid.endswith("-t")]
    assert len(live) == 1
    assert f"take profit di {ex.stops[live[0]].trigger_price} juga tetap hidup" in text
