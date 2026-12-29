"""Pembaca folder sesi untuk halaman Execution: candle chart, penanda, kesehatan sesi, dan teks tampilan."""

from __future__ import annotations

import json
import os
import shutil

import pytest

from numora_quant._quant_core_calculation._4_execution_n_paper_trade import live_profile as lp
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import session_view as sv
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.cli import main

from ._helpers import MINUTE, T0, FakeClock

FIVE = 5 * MINUTE
QUARTER = 15 * MINUTE


@pytest.fixture(autouse=True)
def _fresh_cache():
    sv.clear_cache()
    lp.clear_cache()
    yield
    sv.clear_cache()
    lp.clear_cache()


def row(k, price=100.0, *, step=FIVE, volume=1.0, equity=None, taker=None):
    """Candle sesi ke-k (5 menit) dengan bentuk yang mudah dihitung tangan."""
    return {
        "open_time": T0 + k * step,
        "open": price,
        "high": price + 2,
        "low": price - 3,
        "close": price + 1,
        "volume": volume,
        "taker_buy_base": taker,
        "equity": equity,
    }


def build(bars, forming=None, chart=QUARTER, mark=None):
    return sv.build_candles(bars, forming, tf_ms=FIVE, chart_ms=chart, equity_mark=mark)


# ---------------------------------------------------------------------- build_candles
def test_same_timeframe_passes_candles_through_and_appends_the_running_one():
    bars = [row(0, 100.0, equity=None), row(1, 110.0, equity=10_001.0)]
    forming = {"open_time": T0 + 2 * FIVE, "open": 111.0, "high": 115.0, "low": 109.0, "close": 112.0, "volume": 0.4}
    closed, running, dropped = build(bars, forming, chart=FIVE, mark=10_005.5)
    assert closed == bars and dropped == 0
    assert running == {**forming, "taker_buy_base": None, "equity": 10_005.5}


def test_groups_are_merged_like_ohlc_and_the_last_equity_is_kept():
    bars = [row(0, 100.0, equity=1.0), row(1, 120.0, volume=2.0, equity=2.0), row(2, 90.0, volume=4.0, equity=3.0)]
    bars += [row(3, 50.0), row(4, 60.0), row(5, 70.0, equity=9.0)]
    closed, running, dropped = build(bars)
    assert running is None and dropped == 0
    assert closed == [
        {
            "open_time": T0,
            "open": 100.0,
            "high": 122.0,
            "low": 87.0,
            "close": 91.0,
            "volume": 7.0,
            "taker_buy_base": None,
            "equity": 3.0,
        },
        {
            "open_time": T0 + QUARTER,
            "open": 50.0,
            "high": 72.0,
            "low": 47.0,
            "close": 71.0,
            "volume": 3.0,
            "taker_buy_base": None,
            "equity": 9.0,
        },
    ]


def test_incomplete_groups_are_dropped_and_counted_except_the_last_one():
    # Sesi mulai di tengah kelompok (k=1), lalu kelompok kedua kehilangan candle tengah (k=4).
    bars = [row(1), row(2), row(3), row(5), row(6), row(7), row(8), row(9)]
    closed, running, dropped = build(bars)
    assert [c["open_time"] for c in closed] == [T0 + 2 * QUARTER]
    assert dropped == 2
    # Kelompok terakhir yang belum penuh tidak dibuang: ia tampil sebagai candle berjalan.
    assert running is not None and running["open_time"] == T0 + 3 * QUARTER
    assert (running["open"], running["close"], running["volume"]) == (100.0, 101.0, 1.0)


def test_running_candle_merges_the_unfinished_group_with_the_forming_candle():
    bars = [row(0), row(1), row(2), row(3, 200.0, equity=5.0), row(4, 210.0, volume=2.0, equity=6.0)]
    forming = {"open_time": T0 + 5 * FIVE, "open": 211.0, "high": 300.0, "low": 150.0, "close": 220.0, "volume": 0.5}
    closed, running, dropped = build(bars, forming, mark=7.5)
    assert len(closed) == 1 and dropped == 0
    assert running == {
        "open_time": T0 + QUARTER,
        "open": 200.0,
        "high": 300.0,
        "low": 150.0,
        "close": 220.0,
        "volume": 3.5,
        "taker_buy_base": None,
        "equity": 7.5,
    }


def test_forming_candle_in_a_new_group_leaves_the_old_unfinished_group_dropped():
    bars = [row(0), row(1), row(2), row(3)]  # kelompok kedua baru berisi satu candle
    forming = {"open_time": T0 + 7 * FIVE, "open": 9.0, "high": 9.5, "low": 8.5, "close": 9.1, "volume": 0.1}
    closed, running, dropped = build(bars, forming)
    assert len(closed) == 1 and dropped == 1
    assert running == {
        "open_time": T0 + 2 * QUARTER,
        "open": 9.0,
        "high": 9.5,
        "low": 8.5,
        "close": 9.1,
        "volume": 0.1,
        "taker_buy_base": None,
        "equity": None,
    }


def test_stale_forming_candle_and_repeated_rows_are_ignored():
    bars = [row(0), row(1), row(1, 999.0), row(0, 999.0), row(2)]
    stale = {"open_time": T0 + 2 * FIVE, "open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 1.0}
    closed, running, dropped = build(bars, stale)
    assert running is None and dropped == 0
    assert len(closed) == 1 and closed[0]["high"] == 102.0 and closed[0]["volume"] == 3.0


def test_empty_inputs():
    assert build([]) == ([], None, 0)
    forming = {"open_time": T0 + FIVE, "open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5, "volume": 3.0}
    closed, running, dropped = build([], forming, mark=4.0)
    assert closed == [] and dropped == 0
    assert running == {**forming, "open_time": T0, "taker_buy_base": None, "equity": 4.0}


# ---------------------------------------------------------------------- volume delta
def test_taker_volume_is_summed_per_chart_candle_and_delta_is_buy_minus_sell():
    bars = [row(0, volume=4.0, taker=3.0), row(1, volume=2.0, taker=0.5), row(2, volume=1.0, taker=0.25)]
    forming = {"open_time": T0 + 3 * FIVE, "open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5, "volume": 3.0}
    closed, running, _ = build(bars, {**forming, "taker_buy_base": 1.0})
    assert closed[0]["taker_buy_base"] == 3.75 and running["taker_buy_base"] == 1.0
    view = {"candles": closed, "forming": running}
    # Beli agresif 3,75 dari volume 7: jual agresif 3,25, delta +0,5. Candle berjalan: beli 1 dari 3, delta -1.
    assert [r["delta"] for r in sv.chart_rows(view)] == [0.5, -1.0]


def test_delta_is_unknown_when_any_member_lacks_taker_volume():
    bars = [row(0, volume=4.0, taker=3.0), row(1, volume=2.0), row(2, volume=1.0, taker=0.25)]
    closed, running, _ = build(
        bars, {"open_time": T0 + 3 * FIVE, "open": 1, "high": 2, "low": 1, "close": 1, "volume": 3}
    )
    assert closed[0]["taker_buy_base"] is None and running["taker_buy_base"] is None
    assert [r["delta"] for r in sv.chart_rows({"candles": closed, "forming": running})] == [None, None]
    # Angka yang bukan angka (NaN, teks) juga dianggap tidak ada, bukan nol.
    odd, _, _ = build([row(0, taker=float("nan")), row(1, taker="x"), row(2, taker=True)])
    assert odd[0]["taker_buy_base"] is None


@pytest.mark.parametrize("chart", [MINUTE, 7 * MINUTE, 12 * MINUTE])
def test_chart_timeframe_must_be_a_multiple_of_the_session_timeframe(chart):
    with pytest.raises(sv.ViewError, match="kelipatannya"):
        build([row(0)], chart=chart)


# ---------------------------------------------------------------------- format
def test_wita_is_utc_plus_eight():
    assert sv.wita(0) == "1970-01-01 08:00"
    assert sv.wita(T0 + 16 * 60 * MINUTE + 59_999) == "2024-01-02 00:00"
    assert sv.wita(T0 + 59_999, seconds=True) == "2024-01-01 08:00:59"
    assert sv.wita(None) == "-"


def test_num_uses_indonesian_separators():
    assert sv.num(1234567.891) == "1.234.567,89"
    assert sv.num(-1234.5, 1) == "-1.234,5"
    assert sv.num(12.3456, 4, signed=True) == "+12,3456"
    assert sv.num(-0.5, signed=True) == "-0,50"
    assert sv.num(7) == "7,00"
    assert sv.num(1000, 0) == "1.000"
    for bad in (None, "12", True, float("nan")):
        assert sv.num(bad) == "-"


# ---------------------------------------------------------------------- sesi asli dari engine (mode demo)
@pytest.fixture(scope="module")
def recorded(tmp_path_factory):
    """Folder sesi yang ditulis engine sungguhan: 600 menit candle buatan, timeframe 5 menit."""
    root = tmp_path_factory.mktemp("rekam")
    argv = ["--mode", "demo", "--strategy", "random_entry", "--tf", "5", "--param", "probability=0.6"]
    argv += ["--speed", "1e9", "--demo-bars", "600", "--session", "asal", "--runtime-dir", str(root)]
    lines: list[str] = []
    code = main(argv, out=lines.append, clock=FakeClock(T0 + int(100.5 * MINUTE)))
    assert code == 0, lines
    return root / "asal"


@pytest.fixture
def folder(recorded, tmp_path):
    target = tmp_path / "live" / "sesi"
    shutil.copytree(recorded, target)
    return target


def lines_of(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def set_live(folder, **changes):
    path = folder / "live.json"
    live = json.loads(path.read_text(encoding="utf-8"))
    live.update(changes)
    path.write_text(json.dumps(live), encoding="utf-8")
    return live


def beat_time(folder):
    return (folder / "live.json").stat().st_mtime


def test_view_of_a_real_session(folder):
    bars, trades = lines_of(folder / "bars.jsonl"), lines_of(folder / "trades.jsonl")
    state = json.loads((folder / "state.json").read_text(encoding="utf-8"))["engine"]
    live = json.loads((folder / "live.json").read_text(encoding="utf-8"))
    view = sv.load_view(folder, now=beat_time(folder) + 1)

    assert view["session"] == "sesi" and view["synthetic"] is True
    assert view["identity"]["strategy"] == "random_entry" and view["identity"]["timeframe_minutes"] == 5
    assert view["chart_minutes"] == 5 and view["dropped_candles"] == 0
    assert len(trades) >= 2, "sesi rekaman harus punya trade supaya penanda teruji"

    # Candle: semua baris bars.jsonl (pemanasan tanpa ekuitas, lalu candle sesi), dibatasi 500 terakhir.
    assert len(bars) == 300 + 120
    assert [c["open_time"] for c in view["candles"]] == [b["open_time"] for b in bars]
    assert view["candles"][0]["equity"] is None and view["candles"][-1]["equity"] == bars[-1]["equity"]
    assert view["forming"] is None and live["forming"] is None  # menit ke-600 menutup candle 5 menit

    # Ringkasan dihitung dari trades.jsonl.
    costs = sum(t["fees"] + t["slippage_cost"] + t["funding"] for t in trades)
    assert view["summary"]["n_trades"] == len(trades) == state["counters"]["n_trades"]
    assert view["summary"]["costs"] == pytest.approx(costs) and costs > 0
    assert view["summary"]["net_pnl"] == pytest.approx(sum(t["net_pnl"] for t in trades))
    assert view["summary"]["live_bars"] == 120 and view["summary"]["warmup_bars"] == 300

    # Tabel trade: terbaru di atas, waktu WITA, angka gaya Indonesia.
    first, last = view["trade_rows"][-1], view["trade_rows"][0]
    assert first["no"] == "1" and last["no"] == str(len(trades))
    assert first["entry_time"] == sv.wita(trades[0]["entry_time"])
    assert first["net_pnl"] == sv.num(trades[0]["net_pnl"], 4, signed=True)
    assert first["costs"] == sv.num(trades[0]["fees"] + trades[0]["slippage_cost"], 4)

    # Penanda: satu masuk + satu keluar per trade, ditambah masuk posisi yang masih terbuka.
    held = state["broker"]["position"]
    entries = [m for m in view["markers"] if m["kind"] == "entry"]
    exits = [m for m in view["markers"] if m["kind"] == "exit"]
    assert len(exits) == len(trades) and len(entries) == len(trades) + (held is not None)
    assert entries[0] == {
        "time_ms": trades[0]["entry_time"] // FIVE * FIVE,
        "kind": "entry",
        "side": trades[0]["side"],
        "text": trades[0]["side"],
        "price": trades[0]["entry_price"],
    }
    assert exits[0]["time_ms"] == trades[0]["exit_time"] // FIVE * FIVE
    assert exits[0]["text"] == f"Keluar {trades[0]['exit_reason']} {sv.num(trades[0]['net_pnl'], 2, signed=True)}"
    assert [m["time_ms"] for m in view["markers"]] == sorted(m["time_ms"] for m in view["markers"])

    # Akun: nilai dari state.json; belum direalisasi = selisih harga terakhir dan harga masuk.
    account = view["account"]
    assert account["cash"] == state["broker"]["cash"] and account["equity"] == state["last_equity"]
    assert account["price"] == bars[-1]["close"]
    if held is None:
        assert view["lines"] == [] and account["unrealized"] is None
    else:
        expected = (account["price"] - held["entry_price"]) * held["qty"] * held["side"]
        assert account["unrealized"] == pytest.approx(expected)
        assert view["lines"][0] == {"kind": "entry", "price": held["entry_price"], "title": "Masuk"}
        assert view["lines"][1] == {"kind": "stop", "price": held["stop"], "title": "Stop"}
        assert len(view["lines"]) == 2  # take profit kosong: tidak ada garisnya

    # Risiko berasal dari RiskEngine sendiri, bukan rumus baru.
    assert view["risk"]["can_open"] is True and view["risk"]["blocks"] == []
    assert view["risk"]["config"] == state["risk"]["config"]
    assert view["risk"]["equity"] == state["last_equity"]


def test_position_lines_include_take_profit_when_set(folder):
    path = folder / "state.json"
    state = json.loads(path.read_text(encoding="utf-8"))
    state["engine"]["broker"]["position"] = {
        "side": -1,
        "qty": 0.5,
        "entry_price": 100.0,
        "stop": 110.0,
        "take_profit": 80.0,
        "entry_time": state["engine"]["last_base_time"],
    }
    path.write_text(json.dumps(state), encoding="utf-8")
    view = sv.load_view(folder)
    assert [(line["kind"], line["price"], line["title"]) for line in view["lines"]] == [
        ("entry", 100.0, "Masuk"),
        ("stop", 110.0, "Stop"),
        ("take_profit", 80.0, "TP"),
    ]
    assert view["markers"][-1]["side"] == "SHORT" and view["markers"][-1]["kind"] == "entry"
    money = sv.display_fields(view)["account"]
    assert money["position"] == "SHORT qty 0,500" and money["take_profit"] == "80,00" and money["stop"] == "110,00"

    state["engine"]["broker"]["position"] = None
    path.write_text(json.dumps(state) + " ", encoding="utf-8")
    view = sv.load_view(folder)
    assert view["lines"] == [] and view["account"]["unrealized"] is None
    money = sv.display_fields(view)["account"]
    assert (money["position"], money["entry"], money["stop"], money["unrealized"]) == ("Tidak ada", "-", "-", "-")


def test_chart_timeframe_multiple_and_running_candle(folder):
    bars = lines_of(folder / "bars.jsonl")
    last = bars[-1]["open_time"]
    forming = {"open_time": last + FIVE, "open": 5.0, "high": 90_000_000.0, "low": 1.0, "close": 7.0, "volume": 2.0}
    set_live(folder, forming=forming, price=7.0, equity_mark=4321.0)
    view = sv.load_view(folder, chart_minutes=15)
    start = (last + FIVE) // QUARTER * QUARTER
    same = [b for b in bars if b["open_time"] >= start]
    assert view["chart_minutes"] == 15
    assert view["forming"] == {
        "open_time": start,
        "open": same[0]["open"] if same else 5.0,
        "high": 90_000_000.0,
        "low": 1.0,
        "close": 7.0,
        "volume": pytest.approx(sum(b["volume"] for b in same) + 2.0),
        "taker_buy_base": None,
        "equity": 4321.0,
    }
    assert view["account"]["price"] == 7.0 and view["account"]["equity_mark"] == 4321.0
    # Tiap candle chart 15 menit = tiga candle sesi berurutan.
    candle = view["candles"][-1]
    members = [b for b in bars if candle["open_time"] <= b["open_time"] < candle["open_time"] + QUARTER]
    assert len(members) == 3 and candle["open_time"] % QUARTER == 0
    assert candle["open"] == members[0]["open"] and candle["close"] == members[-1]["close"]
    assert candle["high"] == max(b["high"] for b in members) and candle["low"] == min(b["low"] for b in members)
    assert candle["volume"] == pytest.approx(sum(b["volume"] for b in members))
    assert candle["equity"] == members[-1]["equity"]
    # Penanda ikut dibulatkan ke awal candle chart.
    assert all(m["time_ms"] % QUARTER == 0 for m in view["markers"])

    rows = sv.chart_rows(view)
    assert len(rows) == len(view["candles"]) + 1
    assert rows[-1] == {
        "time": start // 1000,
        "open": view["forming"]["open"],
        "high": 90_000_000.0,
        "low": 1.0,
        "close": 7.0,
        "volume": view["forming"]["volume"],
        "delta": None,
        "equity": 4321.0,
    }
    marks = sv.chart_markers(view)
    assert [m["time"] for m in marks] == [m["time_ms"] // 1000 for m in view["markers"]]


def test_max_bars_limits_candles_and_drops_markers_outside_the_range(folder):
    whole = sv.load_view(folder)
    view = sv.load_view(folder, max_bars=12)
    assert [c["open_time"] for c in view["candles"]] == [c["open_time"] for c in whole["candles"][-12:]]
    first = view["candles"][0]["open_time"]
    assert view["markers"] == [m for m in whole["markers"] if m["time_ms"] >= first]
    assert len(view["markers"]) < len(whole["markers"])
    assert len(sv.load_view(folder, max_bars=1)["candles"]) == 10  # batas bawah
    assert len(sv.load_view(folder, max_bars=10**9)["candles"]) == 420  # batas atas 5000 tidak memotong 420


@pytest.mark.parametrize(
    ("minutes", "message"),
    [(7, "bukan kelipatan timeframe sesi"), (1, "bukan kelipatan timeframe sesi"), (0, "minimal 1 menit")],
)
def test_bad_chart_timeframe_is_refused_with_a_reason(folder, minutes, message):
    with pytest.raises(sv.ViewError, match=message):
        sv.load_view(folder, chart_minutes=minutes)


def test_folder_that_is_not_a_session_is_refused(tmp_path):
    with pytest.raises(sv.ViewError, match="bukan folder sesi"):
        sv.load_view(tmp_path / "tidak-ada")
    (tmp_path / "state.json").write_text("[]", encoding="utf-8")
    with pytest.raises(sv.ViewError, match="bukan folder sesi"):
        sv.load_view(tmp_path)
    sv.clear_cache()
    (tmp_path / "state.json").write_text('{"engine": {"identity": {}}}', encoding="utf-8")
    with pytest.raises(sv.ViewError, match="tidak dikenali"):
        sv.load_view(tmp_path)


# ---------------------------------------------------------------------- kesehatan sesi
def test_health_follows_the_heartbeat_file_age_not_the_synthetic_clock(folder):
    set_live(folder, running=True, connected=True)
    # Waktu ubah dibuat detik bulat supaya `beat + 10` tepat 10 detik (pecahan detik bisa meleset sepersejuta
    # detik karena pembulatan angka pecahan, dan tes ini memeriksa tepat di batas).
    os.utime(folder / "live.json", (1_700_000_000, 1_700_000_000))
    beat = beat_time(folder)
    fresh = sv.load_view(folder, now=beat + sv.STALE_SECONDS)
    assert fresh["health"] == sv.HEALTH_RUNNING and fresh["beat_age_seconds"] == pytest.approx(sv.STALE_SECONDS)
    stale = sv.load_view(folder, now=beat + sv.STALE_SECONDS + 0.5)
    assert stale["health"] == sv.HEALTH_STALE
    # Jam di masa lalu (jam sistem mundur) tidak menghasilkan umur negatif.
    assert sv.load_view(folder, now=beat - 100)["beat_age_seconds"] == 0.0

    head = sv.display_fields(fresh)["head"]
    assert head["health"] == "Berjalan" and head["health_detail"] == "Denyut terakhir 10 detik lalu."
    assert head["connection"].startswith("Tersambung; pesan terakhir 0 detik")
    head = sv.display_fields(stale)["head"]
    assert head["health"] == "Diam" and "kemungkinan mati atau macet" in head["health_detail"]
    assert head["connection"] == "Tidak tersambung (sesi tidak berjalan)"

    set_live(folder, running=True, connected=False)
    os.utime(folder / "live.json", (beat, beat))
    head = sv.display_fields(sv.load_view(folder, now=beat + 1))["head"]
    assert head["connection"] == "Terputus; sedang menyambung ulang"


def test_stopped_and_unknown_health(folder):
    view = sv.load_view(folder, now=beat_time(folder) + 10_000)
    assert view["health"] == sv.HEALTH_STOPPED  # berhenti rapi: umur denyut tidak dipakai
    head = sv.display_fields(view)["head"]
    assert head["health"] == "Berhenti" and head["health_detail"] == "Alasan: candle demo habis (--demo-bars)."
    assert head["source"] == "Candle BUATAN (demo), bukan data pasar"

    (folder / "live.json").unlink()
    view = sv.load_view(folder)
    assert view["health"] == sv.HEALTH_UNKNOWN and view["beat_age_seconds"] is None and view["forming"] is None
    assert view["connection"] == {"connected": False, "silence_seconds": None, "reconnects": 0, "backfilled": 0}
    assert view["account"]["equity_mark"] == view["account"]["equity"]  # tanpa denyut: ekuitas candle terakhir
    head = sv.display_fields(view)["head"]
    assert head["health"] == "Tidak diketahui" and "tidak punya live.json" in head["health_detail"]


def test_connection_numbers_come_from_the_heartbeat(folder):
    live = set_live(folder, running=True, connected=True, reconnects=3, backfilled=41)
    set_live(folder, last_message_ms=live["written_ms"] - 125_000)
    view = sv.load_view(folder, now=beat_time(folder))
    assert view["connection"] == {"connected": True, "silence_seconds": 125.0, "reconnects": 3, "backfilled": 41}
    head = sv.display_fields(view)["head"]
    assert head["reconnects"] == "3 kali; 41 candle diisi dari REST"
    assert head["connection"] == "Tersambung; pesan terakhir 2 menit sebelum denyut"


# ---------------------------------------------------------------------- kill file dan order ditolak
def test_kill_file_shows_up_in_the_view_and_blocks_opening(folder):
    assert sv.load_view(folder)["kill_file"] is False
    (folder / "KILL").write_text("", encoding="utf-8")
    view = sv.load_view(folder)
    assert view["kill_file"] is True
    rules = sv.display_fields(view)["risk"]
    assert rules["kill"] == "AKTIF lewat file KILL: order pembuka posisi ditolak"
    assert view["risk"]["can_open"] is False and view["risk"]["blocks"] == ["KILL_SWITCH"]
    assert rules["can_open"] == "Diblokir"
    assert rules["blocks"] == "Kill switch aktif. Order baru ditolak sampai direset manual."
    (folder / "KILL").unlink()
    assert sv.display_fields(sv.load_view(folder))["risk"]["can_open"] == "Boleh"


def test_rejections_are_listed_once_even_if_the_journal_repeats_them(folder):
    bars = lines_of(folder / "bars.jsonl")
    when = bars[-2]["open_time"]
    reject = {"type": "order_rejected", "time_ms": when, "side": "SHORT", "price": 86437.27, "stop": 86981.45}
    reject["reasons"] = ["KILL_SWITCH"]
    other = {**reject, "time_ms": bars[-1]["open_time"], "side": "LONG", "reasons": ["DAILY_LOSS", "KILL_SWITCH"]}
    with (folder / "journal.jsonl").open("a", encoding="utf-8") as handle:
        for item in (reject, reject, other, reject):
            handle.write(json.dumps(item) + "\n")
        handle.write('{"type": "order_rejected", "time_ms"')  # baris terakhir terpotong: dilewati
    view = sv.load_view(folder)
    assert view["summary"]["rejections"] == 2 and len(view["rejection_rows"]) == 2
    newest, oldest = view["rejection_rows"]
    assert oldest["time"] == sv.wita(when) and oldest["side"] == "SHORT" and oldest["codes"] == "KILL_SWITCH"
    assert oldest["price"] == "86.437,27" and oldest["stop"] == "86.981,45"
    assert oldest["reasons"] == "Kill switch aktif. Order baru ditolak sampai direset manual."
    assert newest["codes"] == "DAILY_LOSS, KILL_SWITCH" and newest["side"] == "LONG"
    marks = [m for m in view["markers"] if m["kind"] == "rejected"]
    assert [(m["time_ms"], m["side"], m["text"]) for m in marks] == [
        (when, "SHORT", "Ditolak"),
        (bars[-1]["open_time"], "LONG", "Ditolak"),
    ]
    assert sv.display_fields(view)["account"]["rejections"] == "2"
    # Jurnal di layar: terbaru di atas, baris yang tidak dikenal dibuang.
    top = view["journal_rows"][0]
    assert top["kind"] == "order_rejected" and top["text"].startswith("ORDER DITOLAK risk engine: ")
    assert top["time"] == sv.wita(when, seconds=True)


def test_journal_rows_are_capped_and_described_in_plain_words(folder):
    rows = sv.load_view(folder)["journal_rows"]
    kinds = {r["kind"] for r in rows}
    assert {"start", "stop", "entry", "exit", "stream_connected"} <= kinds
    text = {r["kind"]: r["text"] for r in rows}
    assert text["start"] == "Sesi dimulai dengan candle BUATAN (demo). Catatan tracker T000001."
    assert text["stop"] == "Sesi berhenti: candle demo habis (--demo-bars)."
    assert text["entry"].startswith("MASUK ") and text["exit"].startswith("KELUAR ")
    assert rows[0]["kind"] == "stop" and rows[-1]["kind"] == "start"

    extra = [{"type": "stream_reconnect", "time_ms": T0, "reason": "putus"}] * 150
    extra += [{"type": "stream_backfill", "time_ms": T0, "count": 4}] * 150
    extra += [{"type": "tidak_dikenal", "time_ms": T0}, {"type": "signal", "time_ms": T0, "side": 0}]
    with (folder / "journal.jsonl").open("a", encoding="utf-8") as handle:
        handle.writelines(json.dumps(item) + "\n" for item in extra)
    rows = sv.load_view(folder)["journal_rows"]
    assert len(rows) == sv.MAX_JOURNAL_ROWS == 200
    assert rows[0]["text"] == "Candle yang terlewat diisi dari REST: 4 candle."
    assert rows[-1]["text"] == "Stream putus, menyambung ulang (putus)."


# ---------------------------------------------------------------------- teks kartu
def test_display_fields_of_a_real_session(folder):
    view = sv.load_view(folder)
    state = json.loads((folder / "state.json").read_text(encoding="utf-8"))["engine"]
    fields = sv.display_fields(view)
    assert set(fields) == {"head", "account", "risk"}
    assert all(isinstance(value, str) for group in fields.values() for value in group.values())
    head, money, rules = fields["head"], fields["account"], fields["risk"]
    assert head["strategy"] == "random_entry" and head["symbol"] == "BTCUSDT" and head["market"] == "futures"
    assert head["timeframe"] == "5 menit (candle dasar 1 menit)"
    assert head["params"].startswith("probability=0.6, ")
    assert head["started"] == "2024-01-01 09:40"  # jam tiruan 01:40 UTC ditampilkan dalam WITA
    assert head["bars"] == "120 candle sesi, 300 pemanasan"
    assert head["tracker_id"] == "T000001" and head["hypothesis"].startswith("Demo candle buatan")

    change = state["last_equity"] - 10_000.0
    assert money["initial"] == "10.000,00" and money["equity"] == sv.num(state["last_equity"])
    assert money["equity_change"] == f"{sv.num(change, 2, signed=True)} ({sv.num(change / 100, 2, signed=True)}%)"
    assert money["n_trades"] == str(state["counters"]["n_trades"])
    assert money["entry_signals"] == str(state["counters"]["entry_signals"])

    config = state["risk"]["config"]
    assert rules["can_open"] == "Boleh" and rules["blocks"] == "Tidak ada" and rules["kill"] == "Tidak aktif"
    assert rules["risk_per_trade"] == "0,50%" and rules["daily_loss_limit"] == "2,00%"
    assert rules["max_leverage"] == "3,0x" and rules["drawdown"].endswith("dari batas 10,00%")
    assert rules["trades_in_session"].endswith(f"dari {config['max_trades_per_session']}")
    assert rules["consecutive_losses"].endswith(f"dari {config['max_consecutive_losses']}")


def test_display_fields_when_the_risk_state_is_unreadable(folder):
    path = folder / "state.json"
    state = json.loads(path.read_text(encoding="utf-8"))
    state["engine"]["risk"] = {"config": {"risk_per_trade": "rusak"}}
    path.write_text(json.dumps(state), encoding="utf-8")
    view = sv.load_view(folder)
    assert view["risk"] == {}
    rules = sv.display_fields(view)["risk"]
    assert rules["can_open"] == "-" and rules["risk_per_trade"] == "-" and rules["kill"] == "Tidak aktif"


# ---------------------------------------------------------------------- daftar sesi, tanda perubahan, cache
def test_list_sessions_newest_first_and_only_real_sessions(recorded, tmp_path):
    root = tmp_path / "live"
    assert sv.list_sessions(root) == []
    for name in ("lama", "baru", "tanpa_denyut"):
        shutil.copytree(recorded, root / name)
    (root / "tanpa_denyut" / "live.json").unlink()
    (root / "bukan_sesi").mkdir()
    (root / "catatan.txt").write_text("x", encoding="utf-8")
    for name, age in (("lama", 300), ("baru", 5), ("tanpa_denyut", 100)):
        for file in ("state.json", "live.json"):
            if (root / name / file).exists():
                os.utime(root / name / file, (1_800_000_000 - age, 1_800_000_000 - age))
    # Denyut yang lebih baru dari state.json ikut dihitung.
    os.utime(root / "lama" / "live.json", (1_800_000_000 - 50, 1_800_000_000 - 50))
    assert [s["name"] for s in sv.list_sessions(root)] == ["baru", "lama", "tanpa_denyut"]


def test_signature_changes_when_any_session_file_changes(folder):
    before = sv.signature(folder)
    assert sv.signature(folder) == before
    (folder / "KILL").write_text("", encoding="utf-8")
    with_kill = sv.signature(folder)
    assert with_kill != before
    with (folder / "bars.jsonl").open("a", encoding="utf-8") as handle:
        handle.write("\n")
    with_bar = sv.signature(folder)
    assert with_bar != with_kill
    with (folder / "base.jsonl").open("a", encoding="utf-8") as handle:
        handle.write("\n")
    assert sv.signature(folder) != with_bar


def test_half_written_file_keeps_the_previous_reading(folder):
    set_live(folder, running=True, reconnects=9)
    assert sv.load_view(folder)["connection"]["reconnects"] == 9
    (folder / "live.json").write_text('{"running": tru', encoding="utf-8")  # proses lain sedang menulis
    view = sv.load_view(folder, now=beat_time(folder))
    assert view["connection"]["reconnects"] == 9 and view["health"] == sv.HEALTH_RUNNING
    sv.clear_cache()
    assert sv.load_view(folder)["health"] == sv.HEALTH_UNKNOWN  # tanpa bacaan lama: dianggap tidak ada


def test_files_are_parsed_again_only_when_they_change(folder, monkeypatch):
    calls: list[int] = []
    real = sv._parse_lines

    def counting(text):
        calls.append(len(text))
        return real(text)

    monkeypatch.setattr(sv, "_parse_lines", counting)
    sv.load_view(folder)
    assert len(calls) == 3  # bars, trades, journal
    sv.load_view(folder, chart_minutes=15)
    assert len(calls) == 3
    with (folder / "trades.jsonl").open("a", encoding="utf-8") as handle:
        handle.write("\n")
    sv.load_view(folder)
    assert len(calls) == 4


@pytest.mark.parametrize("name", ["", ".", "..", "../sesi", "sesi/..", "a/b", "a\\b", "/etc", "sesi\x00", "tidak_ada"])
def test_session_dir_refuses_names_that_are_not_a_plain_session_folder(folder, name):
    with pytest.raises(sv.ViewError):
        sv.session_dir(folder.parent, name)


def test_session_dir_returns_the_folder_of_a_real_session(folder):
    assert sv.session_dir(folder.parent, "sesi") == folder
    (folder.parent / "kosong").mkdir()
    with pytest.raises(sv.ViewError, match="tidak ditemukan"):
        sv.session_dir(folder.parent, "kosong")  # folder tanpa state.json bukan sesi


@pytest.mark.parametrize("name", ["../sesi", "dalam/../../sesi", "..\\sesi", "sesi/", "/sesi"])
def test_session_dir_refuses_a_path_even_when_it_reaches_a_real_session(folder, name):
    # Dari root `live/dalam`, nama "../sesi" menunjuk sesi sungguhan di luar root. Tetap harus ditolak.
    root = folder.parent / "dalam"
    root.mkdir()
    shutil.copytree(folder, root / "sesi")
    assert sv.session_dir(root, "sesi") == root / "sesi"
    with pytest.raises(sv.ViewError, match="tidak sah"):
        sv.session_dir(root, name)


# ---------------------------------------------------------------------- volume profile dan TPO di view
DAY = lp.DAY_MS


def test_profiles_are_off_unless_asked_for(folder):
    view = sv.load_view(folder)
    assert view["profiles"] == [] and view["profile_note"] == "" and view["profile_error"] == ""
    assert sv.chart_profiles(view) == [] and sv.profile_key(view) == ""


def test_view_carries_daily_profiles_anchored_to_chart_candles(folder):
    base = lines_of(folder / "base.jsonl")
    view = sv.load_view(folder, profile_ticks=100, va_percent=60)
    days = view["profiles"]
    times = [c["open_time"] for c in view["candles"]]
    # Sesi rekaman: pemanasan mulai 2023-12-30 23.00 UTC... sampai menit 700 tanggal 2024-01-01.
    assert [d["day_ms"] for d in days] == sorted({t // DAY * DAY for t in times})
    assert len(days) >= 2 and view["profile_error"] == ""
    expected = lp.day_profiles(base, symbol="BTCUSDT", ticks_per_row=100, va_percent=60, since_ms=times[0])
    for day, direct in zip(days, expected, strict=True):
        inside = [t for t in times if day["day_ms"] <= t < day["end_ms"]]
        assert (day["from_ms"], day["to_ms"]) == (inside[0], inside[-1])
        assert {key: day[key] for key in direct} == direct
    last = days[-1]
    assert last["developing"] is True and last["partial"] is False and last["day_ms"] == T0
    assert last["last_ms"] == base[-1]["open_time"] and last["row_size"] == 10
    assert sum(last["vp"]) == pytest.approx(sum(b["volume"] for b in base if b["open_time"] >= T0), rel=1e-6)
    # Hari pertama di chart mulai di tengah hari: ditandai dan dijelaskan.
    assert days[0]["partial"] is True
    assert view["profile_note"].startswith(f"1 dari {len(days)} hari ditandai 'sebagian'")

    rows = sv.chart_profiles(view)
    assert [(r["from"], r["to"]) for r in rows] == [(d["from_ms"] // 1000, d["to_ms"] // 1000) for d in days]
    assert set(rows[0]) == {"from", "to", *sv._PROFILE_KEYS}
    assert rows[-1]["prices"] == last["prices"] and rows[-1]["tpo"] == last["tpo"] and rows[-1]["vp"] == last["vp"]
    assert rows[-1]["vp_poc"] == last["vp_poc"] and rows[-1]["tpo_vah"] == last["tpo_vah"]
    json.dumps(rows, allow_nan=False)  # siap dikirim ke browser


def test_profile_days_follow_the_chart_range_and_timeframe(folder):
    whole = sv.load_view(folder, profile_ticks=100)
    short = sv.load_view(folder, profile_ticks=100, max_bars=20)  # 20 candle 5 menit terakhir: hanya hari terakhir
    assert len(whole["profiles"]) >= 2 and [d["day_ms"] for d in short["profiles"]] == [T0]
    assert short["profiles"][0]["from_ms"] == short["candles"][0]["open_time"]
    assert short["profile_note"] == ""  # hari terakhir bersambung dari 00.00: tidak ada yang 'sebagian'
    hourly = sv.load_view(folder, profile_ticks=100, chart_minutes=60)
    assert all(d["from_ms"] % (60 * MINUTE) == 0 and d["to_ms"] % (60 * MINUTE) == 0 for d in hourly["profiles"])
    # Candle berjalan ikut dihitung sebagai candle chart terakhir hari itu.
    last = lines_of(folder / "bars.jsonl")[-1]["open_time"]
    forming = {"open_time": last + FIVE, "open": 5.0, "high": 6.0, "low": 4.0, "close": 5.5, "volume": 2.0}
    set_live(folder, forming=forming)
    assert sv.load_view(folder, profile_ticks=100)["profiles"][-1]["to_ms"] == last + FIVE


def test_profile_key_changes_when_a_base_candle_arrives_or_the_row_size_changes(folder):
    view = sv.load_view(folder, profile_ticks=100)
    key = sv.profile_key(view)
    assert key and sv.profile_key(sv.load_view(folder, profile_ticks=100)) == key
    assert sv.profile_key(sv.load_view(folder, profile_ticks=200)) != key
    base = lines_of(folder / "base.jsonl")
    extra = {**base[-1], "open_time": base[-1]["open_time"] + MINUTE}
    with (folder / "base.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(extra) + "\n")
    grown = sv.load_view(folder, profile_ticks=100)
    assert grown["profiles"][-1]["bars"] == view["profiles"][-1]["bars"] + 1
    assert sv.profile_key(grown) != key


def test_session_without_base_file_explains_how_to_get_it(folder):
    (folder / "base.jsonl").unlink()
    view = sv.load_view(folder, profile_ticks=100)
    assert view["profiles"] == [] and view["profile_error"] == ""
    assert view["profile_note"] == sv.NO_BASE_NOTE and "--resume" in sv.NO_BASE_NOTE
    assert len(view["candles"]) > 100  # chart tetap tampil
    assert sv.load_view(folder)["profile_note"] == ""  # profil dimatikan: tidak perlu catatan


def test_bad_profile_settings_become_a_message_not_a_crash(folder):
    view = sv.load_view(folder, profile_ticks=5)
    assert view["profiles"] == [] and "terlalu kecil untuk BTCUSDT" in view["profile_error"]
    assert len(view["candles"]) > 100
    view = sv.load_view(folder, profile_ticks=100, va_percent=0)
    assert view["profiles"] == [] and "Value area harus" in view["profile_error"]
    view = sv.load_view(folder, profile_ticks=10)  # baris setinggi 1 pada harga 80-90 ribu: terlalu banyak baris
    assert view["profiles"] == [] and "Perbesar angkanya" in view["profile_error"]


def test_profile_uses_the_symbol_and_base_minutes_of_the_session(folder, monkeypatch):
    seen: dict = {}

    def spy(rows, **kwargs):
        seen.update(kwargs)
        return []

    monkeypatch.setattr(sv, "day_profiles", spy)
    path = folder / "state.json"
    state = json.loads(path.read_text(encoding="utf-8"))
    state["engine"]["identity"]["symbol"] = "ETHUSDT"
    state["engine"]["identity"]["base_minutes"] = 5
    path.write_text(json.dumps(state), encoding="utf-8")
    view = sv.load_view(folder, profile_ticks=300, va_percent=65)
    assert seen == {
        "symbol": "ETHUSDT",
        "ticks_per_row": 300,
        "va_percent": 65,
        "base_ms": 5 * MINUTE,
        "since_ms": view["candles"][0]["open_time"],
    }


def test_empty_base_file_gives_no_profiles_and_no_note(folder):
    (folder / "base.jsonl").write_text("", encoding="utf-8")
    view = sv.load_view(folder, profile_ticks=100)
    assert view["profiles"] == [] and view["profile_note"] == "" and view["profile_error"] == ""


def test_base_backfill_is_described_in_the_journal(folder):
    with (folder / "journal.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"type": "base_backfill", "time_ms": T0, "count": 1234, "error": ""}) + "\n")
        handle.write(json.dumps({"type": "base_backfill", "time_ms": T0, "count": 0, "error": "OSError: putus"}) + "\n")
    texts = [row["text"] for row in sv.load_view(folder)["journal_rows"][:2]]
    assert texts == [
        "Candle dasar untuk Volume Profile dan TPO gagal diunduh: OSError: putus.",
        "Candle dasar untuk Volume Profile dan TPO diisi mundur: 1234 candle.",
    ]


def test_delta_of_a_real_session_matches_the_taker_volume_in_the_bars_file(folder):
    bars = lines_of(folder / "bars.jsonl")
    rows = sv.chart_rows(sv.load_view(folder, max_bars=50))
    tail = bars[-50:]
    assert [r["delta"] for r in rows] == [pytest.approx(2 * b["taker_buy_base"] - b["volume"]) for b in tail]
    assert any(r["delta"] > 0 for r in rows) and any(r["delta"] < 0 for r in rows)
