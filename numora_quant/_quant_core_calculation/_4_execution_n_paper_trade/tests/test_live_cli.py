"""Perintah `run_live.py` dari ujung ke ujung: replay, parity, dan paper (koneksi dan REST tiruan)."""

from __future__ import annotations

import dataclasses
import json
from datetime import UTC, datetime

import pandas as pd
import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io.kline_store import rows_to_frame, write_klines
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.cli import main as backtest_main
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.engine import BacktestConfig, run_backtest
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.tests._helpers import (
    FILTERS,
    random_bars,
    raw_klines,
)
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.tracker import (
    KIND_PAPER,
    KIND_PARITY,
    KIND_REPLAY,
    TestTracker,
)
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.cli import (
    base_interval,
    build_parser,
    compare_results,
    main,
)
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.replay import ReplayConnection

from ._helpers import MINUTE, T0, FakeClock, FakeConnection, Hang, gappy_bars, kline_message, to_bars

NOW = datetime(2026, 12, 29, 9, 0, tzinfo=UTC)
RULES = ["--step", "0.001", "--min-qty", "0.001", "--min-notional", "5"]
HYPOTHESIS = ["--hypothesis", "Breakout menutup biaya; lulus bila checklist LAYAK"]


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    """12 hari candle 1 menit buatan (jalan acak) mulai 1 Jan 2024."""
    root = tmp_path_factory.mktemp("store")
    bars = random_bars(12 * 1440, seed=21, step=MINUTE, vol=0.0006)
    write_klines(root, rows_to_frame(raw_klines(bars)), "BTCUSDT", "1m")
    return root


@pytest.fixture(scope="module")
def holed_store(tmp_path_factory):
    """Sama, tetapi satu menit hilang di hari kedua."""
    root = tmp_path_factory.mktemp("holed")
    bars = random_bars(4 * 1440, seed=21, step=MINUTE, vol=0.0006).drop(index=2000)
    write_klines(root, rows_to_frame(raw_klines(bars)), "BTCUSDT", "1m")
    return root


def run(store, tmp_path, mode, *extra, strategy="donchian_breakout", dates=("2024-01-01", "2024-01-10")):
    lines: list[str] = []
    tracker_path = tmp_path / "tracker.jsonl"
    argv = ["--mode", mode, "--data-dir", str(store), "--tracker", str(tracker_path)]
    argv += ["--strategy", strategy, "--tf", "60", "--start", dates[0], "--end", dates[1]]
    code = main([*argv, *extra], out=lines.append, now=NOW)
    return code, "\n".join(lines), TestTracker(tracker_path)


# ---------------------------------------------------------------------- replay
def test_replay_end_to_end_records_one_test(store, tmp_path):
    out_dir = tmp_path / "hasil"
    code, text, tracker = run(
        store, tmp_path, "replay", *RULES, *HYPOTHESIS, "--param", "entry_period=10", "--out", str(out_dir)
    )
    assert code == 0, text
    for needle in ("REPLAY live engine", "Jumlah trade", "Biaya total", "Kesimpulan:", "14,400 candle 1 menit"):
        assert needle in text
    assert "Riwayat untuk sinyal: 5000 candle strategi" in text
    (record,) = tracker.records()
    assert record["kind"] == KIND_REPLAY and record["n_tests"] == 1
    assert record["family"] == "donchian_breakout" and record["params"]["entry_period"] == 10
    assert record["engine"] == "live_replay" and record["base_minutes"] == 1 and record["max_history"] == 5000
    assert record["timeframe_minutes"] == 60 and record["n_trades"] >= 3
    assert tracker.total_tests() == 1
    trades = pd.read_parquet(out_dir / "trades.parquet")
    assert len(trades) == record["n_trades"]
    assert len(pd.read_parquet(out_dir / "equity.parquet")) == 10 * 24
    assert json.loads((out_dir / "record.json").read_text(encoding="utf-8"))["id"] == record["id"]


def test_replay_on_strategy_candles_matches_the_backtest_command(store, tmp_path):
    """Candle dasar = timeframe dan riwayat penuh: angka replay harus sama dengan `run_backtest.py`."""
    args = [*RULES, "--param", "entry_period=10", "--max-hold-bars", "12"]
    code, text, tracker = run(
        store, tmp_path, "replay", *args, *HYPOTHESIS, "--base-minutes", "60", "--max-history", "0"
    )
    assert code == 0, text
    lines: list[str] = []
    other = tmp_path / "bt.jsonl"
    argv = ["--data-dir", str(store), "--tracker", str(other), "--strategy", "donchian_breakout", "--tf", "60"]
    argv += ["--start", "2024-01-01", "--end", "2024-01-10", *HYPOTHESIS, *args]
    assert backtest_main(argv, out=lines.append, now=NOW) == 0
    replay, backtest = tracker.records()[0], TestTracker(other).records()[0]
    assert replay["max_history"] is None
    assert "Riwayat untuk sinyal: semua candle strategi" in text
    skip = {"id", "kind", "engine", "base_minutes", "max_history", "recorded_at"}
    assert {k: v for k, v in replay.items() if k not in skip} == {k: v for k, v in backtest.items() if k not in skip}
    assert replay["n_trades"] >= 3


@pytest.mark.parametrize(
    ("extra", "dates", "needle"),
    [
        ([], ("2024-01-01", "2024-01-10"), "--hypothesis wajib"),
        (["--hypothesis", "   "], ("2024-01-01", "2024-01-10"), "--hypothesis wajib"),
        (HYPOTHESIS, ("2026-06-01", "2026-06-05"), "holdout"),
        (HYPOTHESIS, ("2024-01-10", "2026-05-01"), "holdout"),
        (HYPOTHESIS, ("2025-01-01", "2025-01-05"), "Tidak ada candle"),
        ([*HYPOTHESIS, "--max-history", "-1"], ("2024-01-01", "2024-01-10"), "--max-history"),
        ([*HYPOTHESIS, "--param", "entry_period"], ("2024-01-01", "2024-01-10"), "--param"),
    ],
)
def test_replay_refusals_record_nothing(store, tmp_path, extra, dates, needle):
    code, text, tracker = run(store, tmp_path, "replay", *RULES, *extra, dates=dates)
    assert code == 2 and needle in text and text.startswith("Tidak bisa dijalankan")
    assert tracker.records() == []


def test_replay_refuses_a_range_with_missing_candles(holed_store, tmp_path):
    code, text, tracker = run(holed_store, tmp_path, "replay", *RULES, *HYPOTHESIS, dates=("2024-01-01", "2024-01-04"))
    assert code == 2 and "1 lubang" in text and "sync_binance.py" in text
    assert tracker.records() == []


def test_replay_and_parity_need_a_date_range_and_a_known_strategy(store, tmp_path):
    for mode in ("replay", "parity"):
        lines: list[str] = []
        argv = ["--mode", mode, "--strategy", "donchian_breakout", "--tf", "60", *RULES, *HYPOTHESIS]
        assert main([*argv, "--tracker", str(tmp_path / "t.jsonl")], out=lines.append, now=NOW) == 2
        assert f"--mode {mode} butuh --start dan --end" in lines[0]
        code, text, tracker = run(store, tmp_path, mode, *RULES, *HYPOTHESIS, strategy="tidak_ada")
        assert code == 2 and "tidak_ada" in text and tracker.records() == []


# ---------------------------------------------------------------------- parity
def test_parity_reports_identical_and_does_not_count_as_a_test(store, tmp_path):
    code, text, tracker = run(store, tmp_path, "parity", *RULES, "--param", "entry_period=10", "--max-hold-bars", "12")
    assert code == 0, text
    assert "Hasil           : IDENTIK" in text and "BERBEDA" not in text
    (record,) = tracker.records()
    assert record["kind"] == KIND_PARITY and record["n_tests"] == 0 and record["identical"] is True
    assert record["differences"] == [] and record["n_trades"] >= 3
    assert record["data_start"].startswith("2024-01-01") and record["timeframe_minutes"] == 60
    assert tracker.total_tests() == 0
    assert f"backtest {record['n_trades']}, live engine {record['n_trades']}" in text
    assert "240 candle" in text and "hitungan pengujian tidak bertambah" in text
    # Mode ini tidak boleh membocorkan untung rugi: tidak ada angka ekuitas atau hasil bersih.
    for forbidden in ("Bersih", "bersih", "Ekuitas", "Biaya total", "Kesimpulan"):
        assert forbidden not in text
    assert not any(key in record for key in ("final_equity", "net_return", "total_costs", "metrics"))


def test_parity_with_random_entry_and_free_minutes(store, tmp_path):
    code, text, tracker = run(
        store, tmp_path, "parity", *RULES, "--tf", "45", "--param", "probability=0.2", strategy="random_entry"
    )
    assert code == 0 and "IDENTIK" in text and "45 menit" in text
    assert tracker.records()[0]["n_trades"] >= 5


def test_parity_refuses_holes_and_holdout(store, holed_store, tmp_path):
    code, text, tracker = run(holed_store, tmp_path, "parity", *RULES, dates=("2024-01-01", "2024-01-04"))
    assert code == 2 and "lubang" in text and tracker.records() == []
    code, text, tracker = run(store, tmp_path, "parity", *RULES, dates=("2026-06-01", "2026-06-05"))
    assert code == 2 and "holdout" in text and tracker.records() == []


def test_compare_results_lists_every_kind_of_difference():
    from numora_quant._quant_core_calculation._2_strategy.strategies import get_strategy

    bars = random_bars(400, seed=5)
    spec = get_strategy("random_entry")
    config = BacktestConfig(filters=FILTERS, max_hold_bars=6)
    signals = spec.signals(bars, {"probability": 0.2})
    a = run_backtest(bars, signals, config)
    b = run_backtest(bars, signals, config)
    assert a.n_trades > 5 and compare_results(a, b) == []

    fewer = dataclasses.replace(b, trades=b.trades.iloc[:-1])
    assert compare_results(a, fewer) == [f"jumlah trade: live {a.n_trades}, backtest {a.n_trades - 1}"]
    price = b.trades.copy()
    price.loc[0, "exit_price"] += 1e-9
    assert compare_results(a, dataclasses.replace(b, trades=price)) == ["kolom trade 'exit_price' berbeda"]
    reason = b.trades.copy()
    reason.loc[0, "exit_reason"] = "LAIN"
    assert compare_results(a, dataclasses.replace(b, trades=reason)) == ["kolom trade 'exit_reason' berbeda"]
    equity = b.equity.copy()
    equity.loc[3, "equity"] += 1e-9
    assert compare_results(a, dataclasses.replace(b, equity=equity)) == ["kurva ekuitas 'equity' berbeda"]
    assert compare_results(a, dataclasses.replace(b, equity=b.equity.iloc[1:])) == [
        f"panjang kurva ekuitas: live {len(a.equity)}, backtest {len(a.equity) - 1}"
    ]
    assert compare_results(a, dataclasses.replace(b, rejections={"X": 1})) == ["rejections berbeda"]
    assert compare_results(a, dataclasses.replace(b, entry_signals=-1)) == ["entry_signals berbeda"]
    assert compare_results(a, dataclasses.replace(b, kill_switch_ms=5)) == ["kill_switch_ms berbeda"]
    # NaN di kolom yang sama (take_profit kosong) bukan perbedaan.
    assert a.trades["take_profit"].isna().all()


# ---------------------------------------------------------------------- paper
BARS = gappy_bars(400, seed=4, step=MINUTE, vol=0.002)
ROWS = to_bars(BARS)
PAPER = ["--mode", "paper", "--strategy", "random_entry", "--tf", "5", "--param", "probability=0.6"]
PAPER += ["--param", "atr_period=3", "--max-hold-bars", "3", "--max-history", "0", "--warmup-bars", "20", *RULES]


def fetcher(calls=None, drop=()):
    def fetch(start_ms, end_ms):
        if calls is not None:
            calls.append((start_ms, end_ms))
        chosen = [b for b in ROWS if start_ms <= b.open_time <= end_ms and b.open_time not in drop]
        return [dataclasses.replace(b, taker_buy_base=0.5) for b in chosen]  # sama dengan isi pesan WebSocket

    return fetch


def connector(*scripts, urls=None):
    """Tiap percobaan sambung memakai skrip berikutnya (daftar indeks candle, atau koneksi jadi)."""
    queue = list(scripts)

    async def connect(url):
        if urls is not None:
            urls.append(url)
        item = queue.pop(0)
        if isinstance(item, BaseException):
            raise item
        if isinstance(item, FakeConnection):
            return item
        return ReplayConnection([kline_message(ROWS[k]) for k in item])

    return connect


def paper(tmp_path, session, *extra, script=(), minute=100.5, fetch=None, hypothesis=True, connect=None):
    lines: list[str] = []
    argv = [*PAPER, "--session", session, "--runtime-dir", str(tmp_path / "live")]
    argv += ["--tracker", str(tmp_path / "tracker.jsonl")]
    if hypothesis:
        argv += ["--hypothesis", "Sesi uji mesin; tidak ada harapan untung"]
    code = main(
        [*argv, *extra],
        out=lines.append,
        now=NOW,
        connect=connect or connector(script),
        fetch_bars=fetch or fetcher(),
        clock=FakeClock(T0 + int(minute * MINUTE)),
    )
    return code, "\n".join(lines), tmp_path / "live" / session


def read_lines(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_paper_session_end_to_end_with_fake_connection(tmp_path):
    urls: list[str] = []
    calls: list[tuple[int, int]] = []
    code, text, folder = paper(tmp_path, "coba1", connect=connector(range(100, 300), urls=urls), fetch=fetcher(calls))
    assert code == 0, text
    assert text.startswith("PAPER | random_entry | BTCUSDT futures | 5 menit | sesi 'coba1'")
    assert "Catatan tracker : T000001 (1 pengujian). Pemanasan: 20 candle strategi." in text
    assert "Berhenti: rekaman pesan habis" in text
    assert "Ini akun tiruan: tidak ada order yang dikirim ke bursa" in text
    assert "Posisi terbuka TIDAK ditutup saat berhenti" in text
    assert "MASUK" in text and "KELUAR" in text and "biaya" in text
    assert urls == ["wss://fstream.binance.com/market/ws/btcusdt@kline_1m"]
    # Layar memberi tahu bahwa stream tersambung dan mencetak satu baris tiap candle strategi tutup.
    assert "[stream] tersambung ke wss://fstream.binance.com/market/ws/btcusdt@kline_1m" in text
    assert "tiap candle 5 menit tutup" in text
    candle_lines = [line for line in text.splitlines() if " candle tutup di " in line]
    assert len(candle_lines) == 40
    assert candle_lines[0] == (
        f"2024-01-01 01:45 candle tutup di {ROWS[104].close:.2f}; ekuitas 10000.00; posisi tidak ada"
    )
    assert any("; posisi LONG qty " in line or "; posisi SHORT qty " in line for line in candle_lines)
    # Pemanasan: 20 candle 5 menit sebelum ember yang sedang berjalan (menit 100), sampai jam tiruan.
    assert calls[0] == (T0, T0 + int(100.5 * MINUTE))

    (record,) = TestTracker(tmp_path / "tracker.jsonl").records()
    assert record["kind"] == KIND_PAPER and record["n_tests"] == 1 and record["session"] == "coba1"
    assert record["base_minutes"] == 1 and record["timeframe_minutes"] == 5
    assert record["params"]["probability"] == 0.6 and record["hypothesis"].startswith("Sesi uji mesin")
    assert not any(key in record for key in ("final_equity", "n_trades"))  # dicatat saat mulai, tanpa hasil

    assert sorted(p.name for p in folder.iterdir()) == ["bars.jsonl", "journal.jsonl", "state.json", "trades.jsonl"]
    bars = read_lines(folder / "bars.jsonl")
    assert len(bars) == 60 and bars[0]["equity"] is None and bars[20]["equity"] is not None
    assert [b["open_time"] for b in bars] == [T0 + k * 5 * MINUTE for k in range(60)]
    journal = read_lines(folder / "journal.jsonl")
    kinds = [row["type"] for row in journal]
    assert kinds[0] == "start" and kinds[-1] == "stop" and "stream_connected" in kinds
    assert journal[0]["tracker_id"] == "T000001" and journal[0]["warmup_bars"] == 20
    assert journal[-1]["reason"] == "rekaman pesan habis" and journal[-1]["status"]["n_trades"] >= 3
    trades = read_lines(folder / "trades.jsonl")
    assert len(trades) == journal[-1]["status"]["n_trades"]
    assert f"Trade tertutup           : {len(trades)}" in text
    assert "Candle strategi diproses : 40 (pemanasan 20)" in text
    state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    assert state["engine"]["last_base_time"] == ROWS[299].open_time


def _final(folder):
    state = json.loads((folder / "state.json").read_text(encoding="utf-8"))["engine"]
    return state, read_lines(folder / "trades.jsonl"), read_lines(folder / "bars.jsonl")


def test_resume_gives_the_same_session_as_running_without_a_stop(tmp_path):
    code, _, whole = paper(tmp_path, "utuh", script=range(100, 300))
    assert code == 0
    code, _, folder = paper(tmp_path, "putus", script=range(100, 180))
    assert code == 0
    # Mati 40 menit. Saat dilanjutkan jam sudah di menit 220,5; candle 180-219 ditambal lewat REST.
    calls: list[tuple[int, int]] = []
    code, text, _ = paper(
        tmp_path, "putus", "--resume", script=range(219, 300), minute=220.5, fetch=fetcher(calls), hypothesis=False
    )
    assert code == 0, text
    assert "Sesi dilanjutkan: 36 candle strategi" in text
    assert "backfill" in text and "'count': 40" in text
    assert calls == [(ROWS[180].open_time, T0 + int(220.5 * MINUTE))]
    assert _final(folder) == _final(whole)
    assert len(_final(whole)[1]) >= 3
    # Melanjutkan sesi bukan pengujian baru.
    records = TestTracker(tmp_path / "tracker.jsonl").records()
    assert [r["session"] for r in records] == ["utuh", "putus"]
    kinds = [row["type"] for row in read_lines(folder / "journal.jsonl")]
    assert kinds.count("start") == 1 and kinds.count("resume") == 1 and kinds.count("stop") == 2


def test_session_name_cannot_be_reused_without_resume_and_resume_needs_a_session(tmp_path):
    assert paper(tmp_path, "a", script=range(100, 120))[0] == 0
    code, text, _ = paper(tmp_path, "a", script=range(120, 140))
    assert code == 2 and "sudah ada" in text and "--resume" in text
    code, text, folder = paper(tmp_path, "b", "--resume", script=range(100, 120))
    assert code == 2 and "belum ada" in text and "jalankan tanpa --resume" in text and not folder.exists()
    assert len(TestTracker(tmp_path / "tracker.jsonl").records()) == 1


def test_resume_with_different_settings_is_refused(tmp_path):
    assert paper(tmp_path, "a", script=range(100, 120))[0] == 0
    code, text, _ = paper(tmp_path, "a", "--resume", "--param", "probability=0.5", script=range(120, 140))
    assert code == 2 and "berbeda" in text
    code, text, _ = paper(tmp_path, "a", "--resume", "--equity", "5000", script=range(120, 140))
    assert code == 2 and "berbeda" in text


@pytest.mark.parametrize(
    ("extra", "session", "hypothesis", "needle"),
    [
        ([], "x", False, "--hypothesis wajib"),
        ([], "a/b", True, "tanpa garis miring"),
        ([], ".x", True, "tidak diawali titik"),
        ([], " ", True, "butuh --session"),
        (["--tf", "14", "--base-minutes", "7"], "x", True, "bukan interval Binance"),
        (["--warmup-bars", "0"], "x", True, "--warmup-bars minimal 1"),
        (["--warmup-bars", "1"], "x", True, "butuh minimal 2"),
    ],
)
def test_paper_refusals_create_no_session_and_no_tracker_record(tmp_path, extra, session, hypothesis, needle):
    code, text, _ = paper(tmp_path, session, *extra, script=range(100, 120), hypothesis=hypothesis)
    assert code == 2 and needle in text
    assert not (tmp_path / "live").exists()
    assert TestTracker(tmp_path / "tracker.jsonl").records() == []


def test_paper_needs_a_session_name(tmp_path):
    lines: list[str] = []
    assert main([*PAPER, "--tracker", str(tmp_path / "t.jsonl")], out=lines.append, now=NOW) == 2
    assert "butuh --session" in lines[0]


def test_warmup_with_a_hole_refuses_to_start(tmp_path):
    code, text, folder = paper(tmp_path, "x", script=range(100, 120), fetch=fetcher(drop={ROWS[50].open_time}))
    assert code == 2 and "berlubang" in text and not folder.exists()
    assert TestTracker(tmp_path / "tracker.jsonl").records() == []


def test_warmup_excludes_the_candle_that_is_still_forming(tmp_path):
    # Jam tiruan 1 detik setelah menit 100: candle menit 99 belum melewati margin 2 detik.
    code, _, folder = paper(tmp_path, "x", script=range(99, 130), minute=100 + 1 / 60)
    assert code == 0
    state, _, bars = _final(folder)
    assert state["last_base_time"] == ROWS[129].open_time
    assert [b["open_time"] for b in bars] == [T0 + k * 5 * MINUTE for k in range(26)]


def test_warmup_never_uses_the_unfinished_candle_that_rest_returns(tmp_path):
    """REST ikut mengembalikan candle yang masih berjalan, dengan angka sementara. Angka itu tidak boleh masuk
    riwayat: candle yang sama harus diambil dari WebSocket setelah tutup."""
    now_ms = T0 + int((100 + 1 / 60) * MINUTE)
    clean = fetcher()

    def fetch(start_ms, end_ms):
        out = []
        for bar in clean(start_ms, end_ms):
            unfinished = bar.open_time + MINUTE > now_ms - 2_000
            out.append(dataclasses.replace(bar, high=bar.high * 3, close=bar.close * 2) if unfinished else bar)
        return out

    code, _, folder = paper(tmp_path, "x", script=range(99, 130), minute=100 + 1 / 60, fetch=fetch)
    assert code == 0
    _, _, bars = _final(folder)
    by_time = {b["open_time"]: b for b in bars}
    for first in (95, 100):
        chunk = ROWS[first : first + 5]
        row = by_time[T0 + first * MINUTE]
        assert row["close"] == chunk[-1].close and row["high"] == max(b.high for b in chunk)


def test_record_ws_writes_raw_messages_that_can_be_replayed(tmp_path):
    record = tmp_path / "rekam" / "ws.jsonl"
    code, _, folder = paper(tmp_path, "a", "--record-ws", str(record), script=range(100, 200))
    assert code == 0
    lines = read_lines(record)
    assert len(lines) == 100 and json.loads(lines[0]["raw"])["k"]["t"] == ROWS[100].open_time

    async def replayed(url):
        return ReplayConnection.from_file(record)

    code, _, again = paper(tmp_path, "b", connect=replayed)
    assert code == 0 and _final(again) == _final(folder)


def test_stream_blocked_ends_with_exit_code_3_and_is_journaled(tmp_path):
    class Refused(Exception):
        status_code = 451

    code, text, folder = paper(tmp_path, "a", connect=connector(Refused("wilayah")))
    assert code == 3 and "StreamBlockedError" in text and "451" in text
    journal = read_lines(folder / "journal.jsonl")
    assert journal[-1]["type"] == "stop" and "StreamBlockedError" in journal[-1]["reason"]
    assert (folder / "state.json").exists()  # sesi tetap bisa dilanjutkan nanti


def test_max_minutes_stops_a_quiet_session(tmp_path):
    quiet = FakeConnection([kline_message(ROWS[100]), Hang()])
    code, text, folder = paper(tmp_path, "a", "--max-minutes", "0.002", connect=connector(quiet))
    assert code == 0 and "Berhenti: batas waktu --max-minutes tercapai" in text
    assert quiet.closed
    assert _final(folder)[0]["last_base_time"] == ROWS[100].open_time


def test_kill_file_in_the_session_folder_blocks_new_entries(tmp_path):
    assert paper(tmp_path, "a", script=range(100, 105))[0] == 0
    folder = tmp_path / "live" / "a"
    (folder / "KILL").write_text("", encoding="utf-8")
    code, text, _ = paper(tmp_path, "a", "--resume", script=range(105, 300), minute=105.5, hypothesis=False)
    assert code == 0
    state, trades, _ = _final(folder)
    assert "KILL SWITCH AKTIF: KILL_FILE" in text
    assert "ORDER DITOLAK risk engine: KILL_SWITCH" in text
    opened_after = [t for t in trades if t["entry_time"] >= ROWS[110].open_time]
    assert opened_after == []
    assert state["counters"]["rejections"]["KILL_SWITCH"] >= 5


def test_base_interval_names_and_parser_defaults():
    assert base_interval(1) == "1m" and base_interval(15) == "15m" and base_interval(60) == "1h"
    assert base_interval(1440) == "1d"
    with pytest.raises(ValueError, match="bukan interval Binance"):
        base_interval(45)
    args = build_parser().parse_args(["--mode", "paper", "--strategy", "x", "--tf", "45"])
    assert args.base_minutes == 1 and args.max_history == 5000 and args.warmup_bars == 300
    assert args.equity == 10_000.0 and args.market == "futures" and args.resume is False
    with pytest.raises(SystemExit):
        build_parser().parse_args(["--mode", "live", "--strategy", "x", "--tf", "45"])  # tidak ada mode LIVE
