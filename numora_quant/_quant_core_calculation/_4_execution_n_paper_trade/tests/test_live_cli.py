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
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import cli
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.cli import (
    LIVE_VERSION,
    base_interval,
    build_parser,
    compare_results,
    live_payload,
    main,
)
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.journal import SessionStore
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

    names = sorted(p.name for p in folder.iterdir())
    assert names == ["bars.jsonl", "base.jsonl", "journal.jsonl", "live.json", "state.json", "trades.jsonl"]
    # Candle dasar 1 menit: 100 dari pemanasan lalu 200 dari stream, urut tanpa lubang dan tanpa ganda.
    base = read_lines(folder / "base.jsonl")
    assert [b["open_time"] for b in base] == [T0 + k * MINUTE for k in range(300)]
    assert base[0] == {
        "open_time": T0,
        "open": ROWS[0].open,
        "high": ROWS[0].high,
        "low": ROWS[0].low,
        "close": ROWS[0].close,
        "volume": ROWS[0].volume,
        "taker_buy_base": 0.5,
        "equity": None,
    }
    assert base[299]["close"] == ROWS[299].close and base[299]["volume"] == ROWS[299].volume
    bars = read_lines(folder / "bars.jsonl")
    # Ekuitas dicatat tiap candle dasar yang diproses engine (bukan pemanasan), dan pada menit yang menutup
    # candle strategi nilainya sama persis dengan catatan candle strategi itu.
    assert all(b["equity"] is None for b in base[:100]) and all(b["equity"] is not None for b in base[100:])
    by_close = {b["open_time"] + 5 * MINUTE: b["equity"] for b in bars if b["equity"] is not None}
    matched = [b for b in base if b["open_time"] + MINUTE in by_close]
    assert len(matched) == 40 and all(b["equity"] == by_close[b["open_time"] + MINUTE] for b in matched)
    assert (
        base[299]["equity"] == json.loads((folder / "state.json").read_text(encoding="utf-8"))["engine"]["last_equity"]
    )
    # Nilainya bergerak di dalam candle strategi juga, bukan hanya di ujungnya.
    moved = [
        b["open_time"] for before, b in zip(base[100:], base[101:], strict=False) if b["equity"] != before["equity"]
    ]
    assert sum(1 for t in moved if (t + MINUTE) % (5 * MINUTE)) >= 10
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
    # Candle dasar untuk layar: sesi yang putus menyimpan candle yang sama (candle tambalan ikut tersimpan).
    assert _base_times(folder) == _base_times(whole) == [T0 + k * MINUTE for k in range(300)]
    assert "diisi mundur" not in text  # filenya sudah ada: tidak diunduh ulang
    # Melanjutkan sesi bukan pengujian baru.
    records = TestTracker(tmp_path / "tracker.jsonl").records()
    assert [r["session"] for r in records] == ["utuh", "putus"]
    kinds = [row["type"] for row in read_lines(folder / "journal.jsonl")]
    assert kinds.count("start") == 1 and kinds.count("resume") == 1 and kinds.count("stop") == 2


def _base_times(folder):
    return sorted({row["open_time"] for row in read_lines(folder / "base.jsonl")})


def test_resume_of_an_old_session_backfills_the_base_candles_for_the_screen(tmp_path):
    code, _, folder = paper(tmp_path, "lama", script=range(100, 180))
    assert code == 0
    (folder / "base.jsonl").unlink()  # sesi yang dibuat sebelum candle dasar disimpan
    calls: list[tuple[int, int]] = []
    code, text, _ = paper(
        tmp_path, "lama", "--resume", script=range(219, 300), minute=220.5, fetch=fetcher(calls), hypothesis=False
    )
    assert code == 0, text
    first = read_lines(folder / "bars.jsonl")[0]["open_time"]
    # Panggilan pertama: isi mundur dari candle strategi pertama sampai candle dasar terakhir yang diproses.
    assert calls[0] == (first, ROWS[179].open_time) and len(calls) == 2
    count = (ROWS[179].open_time - first) // MINUTE + 1
    assert f"Candle dasar untuk Volume Profile dan TPO diisi mundur: {count:,} candle." in text
    rows = read_lines(folder / "base.jsonl")
    assert _base_times(folder) == list(range(first, ROWS[299].open_time + 1, MINUTE))
    assert len(rows) == len(_base_times(folder))  # tidak ada baris ganda
    assert rows[0]["taker_buy_base"] == 0.5 and rows[0]["close"] == ROWS[first // MINUTE - T0 // MINUTE].close
    journal = read_lines(folder / "journal.jsonl")
    fills = [row for row in journal if row["type"] == "base_backfill"]
    assert len(fills) == 1 and fills[0]["count"] == count and fills[0]["error"] == ""
    kinds = [row["type"] for row in journal]
    assert kinds.index("resume") < kinds.index("base_backfill")
    # Hasil sesi tidak berubah oleh isi mundur ini.
    code, _, whole = paper(tmp_path, "utuh", script=range(100, 300))
    assert code == 0 and _final(folder) == _final(whole)
    # Melanjutkan sekali lagi: filenya sudah ada, tidak diunduh ulang.
    code, text, _ = paper(tmp_path, "lama", "--resume", script=range(299, 300), minute=300.5, hypothesis=False)
    assert code == 0 and "diisi mundur" not in text
    assert sum(row["type"] == "base_backfill" for row in read_lines(folder / "journal.jsonl")) == 1


def test_base_backfill_is_capped_at_the_newest_candles(tmp_path, monkeypatch):
    code, _, folder = paper(tmp_path, "lama", script=range(100, 180))
    assert code == 0
    (folder / "base.jsonl").unlink()
    monkeypatch.setattr(cli, "BASE_BACKFILL_LIMIT", 30)
    calls: list[tuple[int, int]] = []
    code, text, _ = paper(tmp_path, "lama", "--resume", script=range(179, 180), minute=180.5, fetch=fetcher(calls))
    assert code == 0, text
    assert calls[0] == (ROWS[150].open_time, ROWS[179].open_time)
    assert "diisi mundur: 30 candle" in text
    assert _base_times(folder) == [ROWS[k].open_time for k in range(150, 180)]


def test_base_backfill_drops_repeats_and_candles_outside_the_range(tmp_path):
    code, _, folder = paper(tmp_path, "lama", script=range(100, 180))
    assert code == 0
    (folder / "base.jsonl").unlink()
    first = read_lines(folder / "bars.jsonl")[0]["open_time"]

    def messy(start_ms, end_ms):
        rows = fetcher()(start_ms - 3 * MINUTE, end_ms + 3 * MINUTE)  # bursa mengembalikan lebih dari yang diminta
        return [*reversed(rows), *rows[:5]]  # tidak urut dan ada yang berulang

    code, text, _ = paper(tmp_path, "lama", "--resume", script=range(179, 180), minute=180.5, fetch=messy)
    assert code == 0, text
    times = [row["open_time"] for row in read_lines(folder / "base.jsonl")]
    assert times == list(range(first, ROWS[179].open_time + 1, MINUTE))


@pytest.mark.parametrize(
    ("error", "needle"),
    [
        (OSError("jaringan putus"), "OSError: jaringan putus"),
        (RuntimeError("HTTP 451"), "RuntimeError: HTTP 451"),
        (ValueError("isi rusak"), "ValueError: isi rusak"),
    ],
)
def test_failed_base_backfill_does_not_stop_the_session(tmp_path, error, needle):
    code, _, folder = paper(tmp_path, "lama", script=range(100, 180))
    assert code == 0
    (folder / "base.jsonl").unlink()
    attempts: list[int] = []

    def flaky(start_ms, end_ms):
        attempts.append(start_ms)
        if len(attempts) == 1:
            raise error
        return fetcher()(start_ms, end_ms)

    code, text, _ = paper(tmp_path, "lama", "--resume", script=range(219, 300), minute=220.5, fetch=flaky)
    assert code == 0, text
    assert f"gagal diunduh ({needle}). Sesi tetap jalan." in text
    fills = [row for row in read_lines(folder / "journal.jsonl") if row["type"] == "base_backfill"]
    assert fills == [{**fills[0], "count": 0, "error": needle}]
    # Sesi tetap berjalan sampai habis dan hasilnya sama dengan sesi yang tidak pernah putus.
    code, _, whole = paper(tmp_path, "utuh", script=range(100, 300))
    assert code == 0 and _final(folder) == _final(whole)
    # Candle setelah itu tetap disimpan; bagian lama memang kosong.
    assert _base_times(folder) == [ROWS[k].open_time for k in range(180, 300)]


def test_session_survives_when_the_base_file_cannot_be_written(tmp_path, monkeypatch):
    code, _, whole = paper(tmp_path, "utuh", script=range(100, 300))
    assert code == 0
    seen: list[int] = []

    def broken(self, bar, equity=None):
        seen.append(bar.open_time)
        raise OSError("disk penuh")

    monkeypatch.setattr(SessionStore, "append_base", broken)
    code, text, folder = paper(tmp_path, "rusak", script=range(100, 300))
    assert code == 0, text
    assert len(seen) == 200 and _final(folder) == _final(whole)
    assert _base_times(folder) == [ROWS[k].open_time for k in range(100)]  # hanya candle pemanasan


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


# ---------------------------------------------------------------------- live.json (denyut untuk chart)
def test_live_json_is_written_and_marks_the_session_as_stopped_at_the_end(tmp_path):
    code, _, folder = paper(tmp_path, "denyut", script=range(100, 300))
    assert code == 0
    live = json.loads((folder / "live.json").read_text(encoding="utf-8"))
    state = json.loads((folder / "state.json").read_text(encoding="utf-8"))["engine"]
    assert live["version"] == LIVE_VERSION and live["running"] is False and live["connected"] is False
    assert live["reason"] == "rekaman pesan habis"
    assert live["written_ms"] == T0 + int(100.5 * MINUTE) and live["reconnects"] == 0
    # Menit 299 menutup candle 5 menit, jadi tidak ada candle yang sedang berjalan.
    assert live["forming"] is None and live["price"] is None and live["forming_base"] is None
    assert live["equity_mark"] == state["last_equity"]
    assert not (folder / "live.json.tmp").exists()
    assert journal_start(folder)["data_source"] == "binance" and journal_start(folder)["market"] == "futures"


def journal_start(folder):
    return read_lines(folder / "journal.jsonl")[0]


def test_live_json_carries_the_running_strategy_candle(tmp_path):
    # Berhenti di menit 297: candle 5 menit 295-299 baru terisi 3 menit, lalu ada pembaruan menit 298 yang belum tutup.
    half = dataclasses.replace(ROWS[298], close=ROWS[298].open, high=ROWS[298].open, low=ROWS[298].open, volume=0.25)
    script = [kline_message(ROWS[k]) for k in range(100, 298)] + [kline_message(half, closed=False)]

    async def connect(url):
        return ReplayConnection(script)

    code, _, folder = paper(tmp_path, "jalan", connect=connect, minute=100.5)
    assert code == 0
    live = json.loads((folder / "live.json").read_text(encoding="utf-8"))
    part = ROWS[295:298]
    assert live["forming"] == {
        "open_time": ROWS[295].open_time,
        "open": part[0].open,
        "high": max([b.high for b in part] + [half.high]),
        "low": min([b.low for b in part] + [half.low]),
        "close": half.close,
        "volume": pytest.approx(sum(b.volume for b in part) + 0.25),
        "taker_buy_base": 2.0,  # tiga candle tutup dan satu yang berjalan, masing-masing 0,5 (isi pesan)
    }
    assert live["forming_base"] == {
        "open_time": ROWS[298].open_time,
        "open": half.open,
        "high": half.high,
        "low": half.low,
        "close": half.close,
        "volume": 0.25,
        "taker_buy_base": 0.5,
    }
    assert live["price"] == half.close and live["running"] is False


def test_heartbeat_zero_writes_no_live_json(tmp_path):
    code, _, folder = paper(tmp_path, "tanpa", "--heartbeat-seconds", "0", script=range(100, 200))
    assert code == 0 and not (folder / "live.json").exists()
    code, text, _ = paper(tmp_path, "minus", "--heartbeat-seconds", "-1", script=range(100, 200))
    assert code == 2 and "--heartbeat-seconds tidak boleh negatif" in text


def test_heartbeat_keeps_ticking_between_candles_and_survives_a_write_error(tmp_path, monkeypatch):
    import asyncio

    from numora_quant._quant_core_calculation._4_execution_n_paper_trade import cli as live_cli
    from numora_quant._quant_core_calculation._4_execution_n_paper_trade.journal import SessionStore

    writes: list[dict] = []
    real = SessionStore.write_live

    def flaky(self, payload):
        writes.append(dict(payload))
        if len(writes) == 2:
            raise OSError("disk penuh")
        real(self, payload)

    monkeypatch.setattr(SessionStore, "write_live", flaky)

    class Slow(ReplayConnection):
        async def recv(self):
            await asyncio.sleep(0.03)  # pasar sepi: jeda antara pesan lebih panjang dari jeda denyut
            return await super().recv()

    script = [kline_message(ROWS[k]) for k in range(100, 104)]

    async def slow(url):
        return Slow(script)

    lines: list[str] = []
    argv = [*PAPER, "--session", "sepi", "--runtime-dir", str(tmp_path / "live"), "--heartbeat-seconds", "0.005"]
    argv += ["--tracker", str(tmp_path / "tracker.jsonl"), "--hypothesis", "uji denyut"]
    code = live_cli.main(
        argv,
        out=lines.append,
        now=NOW,
        connect=slow,
        fetch_bars=fetcher(),
        clock=FakeClock(T0 + int(100.5 * MINUTE)),
    )
    assert code == 0, lines
    # 4 candle tutup + 1 penutup = 5 tulisan bila tanpa detak; detak menambah banyak tulisan di antaranya,
    # dan satu kegagalan tulis tidak menghentikan sesi.
    assert len(writes) > 8
    assert writes[-1]["running"] is False and all(w["running"] for w in writes[:-1])
    assert json.loads((tmp_path / "live" / "sepi" / "live.json").read_text(encoding="utf-8"))["running"] is False


# ---------------------------------------------------------------------- demo (candle buatan)
DEMO = ["--mode", "demo", "--strategy", "random_entry", "--tf", "5", "--param", "probability=0.6"]
DEMO += ["--speed", "1e9", "--warmup-bars", "30"]


def demo(tmp_path, session, *extra, bars="60"):
    lines: list[str] = []
    argv = [*DEMO, "--session", session, "--runtime-dir", str(tmp_path / "live"), "--demo-bars", bars]
    argv += ["--tracker", str(tmp_path / "asli.jsonl")]
    code = main([*argv, *extra], out=lines.append, now=NOW, clock=FakeClock(T0 + int(100.5 * MINUTE)))
    return code, "\n".join(lines), tmp_path / "live" / session


def test_demo_session_runs_end_to_end_without_touching_the_real_tracker(tmp_path):
    code, text, folder = demo(tmp_path, "demo")
    assert code == 0, text
    assert text.startswith("Candle di sesi ini BUATAN (jalan acak).")
    assert "DEMO (candle buatan) | random_entry | BTCUSDT futures | 5 menit | sesi 'demo'" in text
    assert "Berhenti: candle demo habis (--demo-bars)" in text
    assert "Sesi demo tidak bisa dilanjutkan" in text and "--resume" not in text
    # Tracker asli tidak disentuh; catatan demo ada di folder sesinya sendiri.
    assert not (tmp_path / "asli.jsonl").exists()
    (record,) = TestTracker(folder / "demo_tracker.jsonl").records()
    assert record["kind"] == KIND_PAPER and "candle buatan" in record["note"]
    start = journal_start(folder)
    assert start["data_source"] == "synthetic" and start["hypothesis"].startswith("Demo candle buatan")
    bars = read_lines(folder / "bars.jsonl")
    assert len(bars) == 30 + 12 and bars[29]["equity"] is None and bars[30]["equity"] is not None
    steps = {b["open_time"] - a["open_time"] for a, b in zip(bars, bars[1:], strict=False)}
    assert steps == {5 * MINUTE}
    assert bars[30]["open_time"] == T0 + 100 * MINUTE  # candle live pertama mulai di menit jam tiruan
    live = json.loads((folder / "live.json").read_text(encoding="utf-8"))
    assert live["running"] is False and live["reason"] == "candle demo habis (--demo-bars)"


def test_demo_is_repeatable_for_the_same_seed_and_differs_for_another(tmp_path):
    _, _, a = demo(tmp_path, "a")
    _, _, b = demo(tmp_path, "b")
    _, _, c = demo(tmp_path, "c", "--seed", "8")
    assert (a / "bars.jsonl").read_text() == (b / "bars.jsonl").read_text()
    assert (a / "bars.jsonl").read_text() != (c / "bars.jsonl").read_text()


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        (["--resume"], "Sesi demo tidak bisa dilanjutkan"),
        (["--speed", "0"], "--speed harus lebih dari 0"),
        (["--demo-bars", "0"], "--demo-bars minimal 1"),
    ],
)
def test_demo_rejects_bad_arguments(tmp_path, extra, message):
    code, text, folder = demo(tmp_path, "salah", *extra)
    assert code == 2 and message in text and not folder.exists()


def test_demo_needs_a_session_name(tmp_path):
    lines: list[str] = []
    assert main(DEMO, out=lines.append, now=NOW) == 2
    assert "--mode demo butuh --session NAMA" in lines[-1]


# ---------------------------------------------------------------------- live_payload (isi denyut)
def _payload_parts(*, held=(), last_base=None, forming=None, connected=True, heard=12.5, taker=0.25):
    """Engine dan stream tiruan seperlunya: penggabung asli, akun yang ekuitasnya mudah dikenali."""
    from types import SimpleNamespace

    from numora_quant._quant_core_calculation._1_data_n_research.features.incremental.bar import Bar
    from numora_quant._quant_core_calculation._4_execution_n_paper_trade.aggregator import BarAggregator

    aggregator = BarAggregator(5, 1)
    for k, price in held:
        aggregator.push(Bar(T0 + k * MINUTE, price, price + 1, price - 1, price, 1.0, taker))
    engine = SimpleNamespace(
        aggregator=aggregator,
        last_base_time=last_base,
        status=lambda: {"equity": 1000.0},
        broker=SimpleNamespace(equity=lambda price: 2 * price),
    )
    stream = SimpleNamespace(forming=forming, connected=connected, last_message_at=heard, reconnects=2, backfilled=7)
    return engine, stream


def test_live_payload_marks_equity_at_the_last_price_of_the_running_candle():
    from numora_quant._quant_core_calculation._1_data_n_research.features.incremental.bar import Bar

    forming = Bar(T0 + 2 * MINUTE, 50.0, 60.0, 40.0, 55.0, 0.5, 0.125)
    engine, stream = _payload_parts(held=[(0, 100.0), (1, 110.0)], last_base=T0 + MINUTE, forming=forming)
    payload = live_payload(engine, stream, 99)
    assert payload == {
        "version": LIVE_VERSION,
        "running": True,
        "reason": "",
        "written_ms": 99,
        "connected": True,
        "last_message_ms": 12_500,
        "reconnects": 2,
        "backfilled": 7,
        "price": 55.0,
        "equity_mark": 110.0,  # akun dinilai di harga terakhir (55), bukan di tutup candle terakhir
        "forming": {
            "open_time": T0,
            "open": 100.0,
            "high": 111.0,
            "low": 40.0,
            "close": 55.0,
            "volume": 2.5,
            "taker_buy_base": 0.625,  # dua menit tutup (0,25 + 0,25) ditambah menit berjalan (0,125)
        },
        # Candle dasar yang belum tutup, apa adanya: dipakai chart timeframe yang disusun dari candle dasar.
        "forming_base": {
            "open_time": T0 + 2 * MINUTE,
            "open": 50.0,
            "high": 60.0,
            "low": 40.0,
            "close": 55.0,
            "volume": 0.5,
            "taker_buy_base": 0.125,
        },
    }


def test_live_payload_writes_null_when_taker_volume_is_unknown():
    from numora_quant._quant_core_calculation._1_data_n_research.features.incremental.bar import Bar

    # Menit berjalan tanpa angka beli agresif (NaN): NaN tidak boleh masuk live.json, jadi ditulis null.
    forming = Bar(T0 + 2 * MINUTE, 50.0, 60.0, 40.0, 55.0, 0.5)
    engine, stream = _payload_parts(held=[(0, 100.0)], last_base=T0, forming=forming)
    payload = live_payload(engine, stream, 99)
    assert payload["forming"]["taker_buy_base"] is None and payload["forming_base"]["taker_buy_base"] is None
    assert payload["forming_base"]["open_time"] == T0 + 2 * MINUTE and payload["forming_base"]["volume"] == 0.5
    json.dumps(payload, allow_nan=False)
    # Sumber tanpa angka itu sama sekali (candle tutup NaN, tanpa menit berjalan) juga null.
    engine, stream = _payload_parts(held=[(0, 100.0)], last_base=T0, taker=float("nan"))
    assert live_payload(engine, stream, 99)["forming"]["taker_buy_base"] is None


def test_live_payload_ignores_a_forming_minute_the_engine_already_processed():
    from numora_quant._quant_core_calculation._1_data_n_research.features.incremental.bar import Bar

    # Setelah sambung ulang, stream masih memegang menit 1 yang belum tutup, padahal engine sudah memproses
    # menit 1 dari REST. Sisa itu tidak boleh ikut digabung (volumenya akan terhitung dua kali).
    stale = Bar(T0 + MINUTE, 110.0, 999.0, 1.0, 500.0, 9.0)
    engine, stream = _payload_parts(held=[(0, 100.0), (1, 110.0)], last_base=T0 + MINUTE, forming=stale)
    payload = live_payload(engine, stream, 99)
    assert payload["forming"] == {
        "open_time": T0,
        "open": 100.0,
        "high": 111.0,
        "low": 99.0,
        "close": 110.0,
        "volume": 2.0,
        "taker_buy_base": 0.5,
    }
    assert payload["forming_base"] is None  # sisa basi juga tidak dikirim sebagai candle dasar berjalan
    assert payload["price"] == 110.0 and payload["equity_mark"] == 220.0


def test_live_payload_without_any_candle_and_after_the_session_stopped():
    engine, stream = _payload_parts(heard=None)
    payload = live_payload(engine, stream, 5, running=False, reason="selesai")
    assert payload["forming"] is None and payload["price"] is None and payload["forming_base"] is None
    assert payload["equity_mark"] == 1000.0  # tanpa harga: ekuitas candle terakhir dari engine
    assert payload["last_message_ms"] is None
    # Sesi yang sudah berhenti tidak pernah dilaporkan tersambung, apa pun kata stream.
    assert payload["running"] is False and payload["connected"] is False and payload["reason"] == "selesai"
