"""`run_live.py --mode testnet` dari ujung ke ujung dengan bursa tiruan. Tanpa jaringan dan tanpa kunci asli."""

from __future__ import annotations

import dataclasses
import json
from decimal import Decimal

import pytest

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


def test_mati_sebelum_order_keluar_terkirim_lalu_resume_menutup_posisi_yatim(tmp_path):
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
    code, text, _, _ = run(tmp_path, "tn", "--resume", ex=ex, script=range(k, k + 1), minute=k + 1.5, hypothesis=False)
    assert code == 0, text
    rows = orders(folder)
    resolved = [row for row in rows if row["kind"] == "resolved"]
    assert [row["client_id"] for row in resolved] == [exit_intent["client_id"]]
    orphan = [row for row in rows if row["kind"] == "intent" and row["event"] == "orphan"]
    assert len(orphan) == 1 and orphan[0]["client_id"].endswith("-o") and orphan[0]["reduce_only"] is True
    close = next(call for call in ex.sent if call["client_id"] == orphan[0]["client_id"])
    assert close["reduce_only"] is True and Decimal(close["quantity"]) == abs(held_before)
    assert close["side"] == ("SELL" if held_before > 0 else "BUY")
    assert "ditutup sekarang" in text
    journal = [row["type"] for row in read_lines(folder / "journal.jsonl")]
    assert journal.count("resume") == 1


@pytest.mark.parametrize(
    ("extra", "mode", "needle"),
    [
        (["--adopt-position"], "testnet", "--adopt-position"),
        (["--adopt-position"], "paper", "--adopt-position"),
        (["--reconcile-seconds", "-1"], "testnet", "--reconcile-seconds"),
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


def test_posisi_masih_terbuka_saat_berhenti_diperingatkan(tmp_path):
    for end in range(140, 300, 5):
        code, text, folder, ex = run(tmp_path, f"tn{end}", script=range(100, end))
        assert code == 0, text
        if ex.position != 0:
            assert "PERHATIAN: posisi" in text and "TIDAK punya order stop" in text
            return
        assert "PERHATIAN: posisi" not in text
    pytest.fail("tidak ada rentang yang berhenti dengan posisi terbuka")


def test_sesi_paper_biasa_tidak_punya_blok_exchange(tmp_path):
    code, text, folder, _ = run(tmp_path, "pp", mode="paper", use_exchange=False, size_rules=True)
    assert code == 0, text
    live = json.loads((folder / "live.json").read_text(encoding="utf-8"))
    assert "exchange" not in live
    assert not (folder / ORDERS_FILE).exists()
    assert "Order testnet" not in text and "PERHATIAN" not in text
