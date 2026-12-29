"""Folder sesi: simpan tiap candle, lalu lanjut di proses baru harus sama dengan jalan tanpa putus."""

from __future__ import annotations

import json
import shutil

import pandas as pd
import pytest

from numora_quant._quant_core_calculation._2_strategy.risk import RiskConfig
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.tests._helpers import FILTERS
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.engine import (
    EngineConfig,
    EngineStateError,
    LiveEngine,
)
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.journal import (
    DEFAULT_RUNTIME_DIR,
    SessionError,
    SessionStore,
)
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.replay import replay_bars

from ._helpers import MINUTE, T0, gappy_bars, random_signal_table, scripted_spec, to_bars


def _config(**overrides):
    values = {"filters": FILTERS, "timeframe_minutes": 60, "base_minutes": 60, "max_history": None}
    values.update(overrides)
    return EngineConfig(**values)


def _hourly():
    bars = gappy_bars(120, seed=8)
    spec = scripted_spec(random_signal_table(bars, seed=8, entry_prob=0.3))
    config = _config(max_hold_bars=3, risk=RiskConfig(max_consecutive_losses=2))
    return bars, spec, config


def _run_saved(spec, config, rows, store, start=0, stop=None, engine=None):
    engine = engine or LiveEngine(spec, {}, config, kill_file=store.kill_path)
    stop = len(rows) if stop is None else stop
    for index in range(start, stop):
        events = engine.on_bar(rows[index], final=index == len(rows) - 1)
        store.save(engine, events)
    return engine


def _assert_same(a, b):
    pd.testing.assert_frame_equal(a.trades, b.trades, check_exact=True)
    pd.testing.assert_frame_equal(a.equity, b.equity, check_exact=True)
    assert a.rejections == b.rejections and a.final_equity == b.final_equity
    assert a.kill_switch_ms == b.kill_switch_ms and a.n_bars == b.n_bars


@pytest.mark.parametrize("cut", [1, 17, 58, 60, 61, 119])
def test_restore_from_disk_equals_uninterrupted_run(tmp_path, cut):
    bars, spec, config = _hourly()
    rows = to_bars(bars)
    whole = replay_bars(LiveEngine(spec, {}, config), bars)
    store = SessionStore(tmp_path / "sesi")
    assert not store.exists()
    _run_saved(spec, config, rows, store, stop=cut)
    assert store.exists()

    fresh = LiveEngine(spec, {}, config, kill_file=store.kill_path)
    loaded = SessionStore(tmp_path / "sesi").restore(fresh)
    assert loaded["bars"] == cut and loaded["dropped_lines"] == 0
    assert loaded["trades"] == len(fresh.trades)
    _run_saved(spec, config, rows, store, start=cut, engine=fresh)
    assert whole.n_trades > 10
    _assert_same(fresh.result(), whole)
    # File di disk juga lengkap dan tanpa baris ganda.
    lines = (tmp_path / "sesi" / "bars.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["open_time"] for line in lines] == [b.open_time for b in rows]
    assert len((tmp_path / "sesi" / "trades.jsonl").read_text(encoding="utf-8").splitlines()) == whole.n_trades


def test_restore_with_one_minute_base_and_sliding_history(tmp_path):
    bars = gappy_bars(240, seed=10, step=MINUTE, vol=0.004)
    frame = pd.DataFrame({"open_time": [T0 + k * 15 * MINUTE for k in range(16)], "close": 30_000.0})
    spec = scripted_spec(random_signal_table(frame, seed=10, entry_prob=0.7))
    config = _config(timeframe_minutes=15, base_minutes=1, max_hold_bars=2, max_history=5)
    rows = to_bars(bars)
    whole = replay_bars(LiveEngine(spec, {}, config), bars)
    for cut in (7, 44, 45, 46, 100, 201):
        store = SessionStore(tmp_path / f"sesi{cut}")
        _run_saved(spec, config, rows, store, stop=cut)
        fresh = LiveEngine(spec, {}, config)
        loaded = store.restore(fresh)
        assert loaded["bars"] == cut // 15
        assert fresh.history_length == min(5, cut // 15)  # riwayat dibatasi max_history
        _run_saved(spec, config, rows, store, start=cut, engine=fresh)
        _assert_same(fresh.result(), whole)
    assert whole.n_trades >= 3


@pytest.mark.parametrize("cut", [20, 59, 90])
def test_lines_written_after_the_last_state_are_dropped_and_files_repaired(tmp_path, cut):
    """Proses mati setelah menulis bars/trades tetapi sebelum state.json: baris berlebih dibuang."""
    bars, spec, config = _hourly()
    rows = to_bars(bars)
    whole = replay_bars(LiveEngine(spec, {}, config), bars)
    store = SessionStore(tmp_path / "sesi")
    engine = _run_saved(spec, config, rows, store, stop=cut)
    old_state = store.state_path.read_text(encoding="utf-8")
    trades_before = len(engine.trades)
    # Tiga candle lagi tertulis ke file tambahan, lalu state.json dikembalikan ke keadaan lama.
    _run_saved(spec, config, rows, store, start=cut, stop=cut + 3, engine=engine)
    extra_trades = len(engine.trades) - trades_before
    store.state_path.write_text(old_state, encoding="utf-8")

    fresh = LiveEngine(spec, {}, config)
    loaded = store.restore(fresh)
    assert loaded == {"bars": cut, "trades": trades_before, "dropped_lines": 3 + extra_trades}
    assert len(store.bars_path.read_text(encoding="utf-8").splitlines()) == cut
    assert len(store.trades_path.read_text(encoding="utf-8").splitlines() if store.trades_path.exists() else []) == (
        trades_before
    )
    assert not store.bars_path.with_name("bars.jsonl.tmp").exists()
    _run_saved(spec, config, rows, store, start=cut, engine=fresh)
    _assert_same(fresh.result(), whole)
    assert len(store.bars_path.read_text(encoding="utf-8").splitlines()) == len(rows)


def test_extra_trades_are_dropped_somewhere_in_the_crash_cases(tmp_path):
    """Pastikan kasus 'trade berlebih' sungguh teruji, bukan hanya candle berlebih."""
    bars, spec, config = _hourly()
    rows = to_bars(bars)
    found = False
    for cut in range(10, 110):
        store = SessionStore(tmp_path / f"s{cut}")
        engine = _run_saved(spec, config, rows, store, stop=cut)
        before = len(engine.trades)
        old_state = store.state_path.read_text(encoding="utf-8")
        _run_saved(spec, config, rows, store, start=cut, stop=cut + 1, engine=engine)
        if len(engine.trades) == before:
            shutil.rmtree(store.directory)
            continue
        store.state_path.write_text(old_state, encoding="utf-8")
        fresh = LiveEngine(spec, {}, config)
        assert store.restore(fresh)["trades"] == before
        assert len(fresh.trades) == before
        assert len(store.trades_path.read_text(encoding="utf-8").splitlines()) == before
        found = True
        break
    assert found


def test_repeated_candle_lines_are_loaded_once(tmp_path):
    bars, spec, config = _hourly()
    rows = to_bars(bars)
    whole = replay_bars(LiveEngine(spec, {}, config), bars)
    store = SessionStore(tmp_path / "sesi")
    _run_saved(spec, config, rows, store, stop=40)
    lines = store.bars_path.read_text(encoding="utf-8").splitlines()
    store.bars_path.write_text("\n".join([*lines, lines[3], lines[39]]) + "\n", encoding="utf-8")

    fresh = LiveEngine(spec, {}, config)
    loaded = store.restore(fresh)
    assert loaded["bars"] == 40 and loaded["dropped_lines"] == 2 and fresh.history_length == 40
    assert fresh.history()["open_time"].tolist() == [bar.open_time for bar in rows[:40]]
    assert store.bars_path.read_text(encoding="utf-8").splitlines() == lines
    _run_saved(spec, config, rows, store, start=40, engine=fresh)
    _assert_same(fresh.result(), whole)


def test_trade_file_that_disagrees_with_the_state_is_refused(tmp_path):
    """Baris trade yang hilang atau bertambah di masa lalu bukan sisa proses mati: sesi ditolak, tidak ditebak."""
    bars, spec, config = _hourly()
    rows = to_bars(bars)
    store = SessionStore(tmp_path / "sesi")
    engine = _run_saved(spec, config, rows, store, stop=80)
    lines = store.trades_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == len(engine.trades) >= 3
    for tampered in ([*lines, lines[0]], lines[:-1]):
        store.trades_path.write_text("\n".join(tampered) + "\n", encoding="utf-8")
        with pytest.raises(EngineStateError, match="Jumlah trade"):
            store.restore(LiveEngine(spec, {}, config))


def test_restored_history_keeps_only_max_history_candles(tmp_path):
    bars, spec, config = _hourly()
    rows = to_bars(bars)
    limited = _config(max_hold_bars=3, risk=RiskConfig(max_consecutive_losses=2), max_history=25)
    store = SessionStore(tmp_path / "sesi")
    _run_saved(spec, limited, rows, store, stop=70)
    fresh = LiveEngine(spec, {}, limited)
    assert store.restore(fresh)["bars"] == 70
    assert fresh.history()["open_time"].tolist() == [bar.open_time for bar in rows[45:70]]


def test_warmup_from_a_failed_start_is_replaced_not_appended(tmp_path):
    """Percobaan mulai yang mati sebelum `state.json` tertulis meninggalkan `bars.jsonl`; mulai ulang menggantinya."""
    bars, spec, config = _hourly()
    rows = to_bars(bars)
    store = SessionStore(tmp_path / "sesi")
    crashed = LiveEngine(spec, {}, config)
    crashed.warmup(rows[:20])
    store.write_warmup(crashed.history())
    assert not store.exists()

    engine = LiveEngine(spec, {}, config)
    engine.warmup(rows[10:40])
    store.write_warmup(engine.history())
    store.save(engine)
    written = [json.loads(line)["open_time"] for line in store.bars_path.read_text(encoding="utf-8").splitlines()]
    assert written == [bar.open_time for bar in rows[10:40]]
    assert not store.bars_path.with_name("bars.jsonl.tmp").exists()
    fresh = LiveEngine(spec, {}, config)
    assert store.restore(fresh) == {"bars": 30, "trades": 0, "dropped_lines": 0}


def test_truncated_last_line_is_ignored_but_a_broken_middle_line_is_an_error(tmp_path):
    bars, spec, config = _hourly()
    rows = to_bars(bars)
    store = SessionStore(tmp_path / "sesi")
    _run_saved(spec, config, rows, store, stop=30)
    with store.bars_path.open("a", encoding="utf-8") as handle:
        handle.write('{"open_time": 17040')  # proses mati saat menulis baris
    fresh = LiveEngine(spec, {}, config)
    loaded = store.restore(fresh)
    assert loaded["bars"] == 30 and loaded["dropped_lines"] == 0
    assert fresh.history_length == 30

    lines = store.bars_path.read_text(encoding="utf-8").splitlines()
    lines[10] = lines[10][:25]
    store.bars_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(SessionError, match="baris 11 bukan JSON"):
        store.restore(LiveEngine(spec, {}, config))


def test_blank_lines_are_skipped_and_journal_is_readable(tmp_path):
    store = SessionStore(tmp_path / "sesi")
    assert store.read_journal() == []
    store.log("start", 5, tracker_id="T000001")
    with store.journal_path.open("a", encoding="utf-8") as handle:
        handle.write("\n   \n")
    store.log("stop", None, reason="selesai")
    assert store.read_journal() == [
        {"type": "start", "time_ms": 5, "tracker_id": "T000001"},
        {"type": "stop", "time_ms": None, "reason": "selesai"},
    ]


def test_restore_errors(tmp_path):
    bars, spec, config = _hourly()
    store = SessionStore(tmp_path / "sesi")
    with pytest.raises(SessionError, match="belum ada"):
        store.restore(LiveEngine(spec, {}, config))
    _run_saved(spec, config, to_bars(bars), store, stop=5)
    good = store.state_path.read_text(encoding="utf-8")
    store.state_path.write_text(good[:40], encoding="utf-8")
    with pytest.raises(SessionError, match="bukan JSON"):
        store.restore(LiveEngine(spec, {}, config))
    payload = json.loads(good)
    payload["store_version"] = 99
    store.state_path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(SessionError, match="Versi folder sesi 99"):
        store.restore(LiveEngine(spec, {}, config))
    store.state_path.write_text(good, encoding="utf-8")
    assert store.restore(LiveEngine(spec, {}, config))["bars"] == 5


def test_state_file_is_written_atomically_and_is_strict_json(tmp_path):
    bars, spec, config = _hourly()
    store = SessionStore(tmp_path / "a" / "b" / "sesi")  # folder dibuat sendiri
    engine = _run_saved(spec, config, to_bars(bars), store, stop=40)
    assert not store.state_path.with_name("state.json.tmp").exists()
    text = store.state_path.read_text(encoding="utf-8")
    assert "NaN" not in text and "Infinity" not in text
    payload = json.loads(text)
    assert payload["store_version"] == 1
    assert payload["engine"]["last_base_time"] == engine.last_base_time
    for path in (store.bars_path, store.trades_path, store.journal_path):
        assert "NaN" not in path.read_text(encoding="utf-8")
    kinds = {row["type"] for row in store.read_journal()}
    assert {"signal", "entry", "exit"} <= kinds and "bar" not in kinds
    trade = json.loads(store.trades_path.read_text(encoding="utf-8").splitlines()[0])
    assert "type" not in trade and "time_ms" not in trade and trade["exit_reason"]


def test_warmup_history_is_saved_and_restored(tmp_path):
    bars, spec, config = _hourly()
    rows = to_bars(bars)
    whole_engine = LiveEngine(spec, {}, config)
    assert whole_engine.warmup(rows[:30]) == 30
    for index in range(30, len(rows)):
        whole_engine.on_bar(rows[index], final=index == len(rows) - 1)

    store = SessionStore(tmp_path / "sesi")
    engine = LiveEngine(spec, {}, config)
    engine.warmup(rows[:30])
    store.write_warmup(engine.history())
    store.save(engine)
    first = json.loads(store.bars_path.read_text(encoding="utf-8").splitlines()[0])
    assert first["equity"] is None and first["time_ms"] is None and first["taker_buy_base"] is None
    _run_saved(spec, config, rows, store, start=30, stop=70, engine=engine)

    fresh = LiveEngine(spec, {}, config)
    loaded = store.restore(fresh)
    assert loaded["bars"] == 70 and fresh.history_length == 70
    assert len(fresh.equity_curve) == 40  # candle pemanasan tidak punya ekuitas
    _run_saved(spec, config, rows, store, start=70, engine=fresh)
    _assert_same(fresh.result(), whole_engine.result())
    assert whole_engine.result().n_trades > 5


def test_taker_volume_survives_the_round_trip(tmp_path):
    bars, spec, config = _hourly()
    frame = bars.assign(taker_buy_base=bars["volume"] * 0.4)
    store = SessionStore(tmp_path / "sesi")
    engine = LiveEngine(spec, {}, config)
    engine.warmup(
        [
            type(b)(b.open_time, b.open, b.high, b.low, b.close, b.volume, b.volume * 0.4)
            for b in to_bars(frame.iloc[:10])
        ]
    )
    store.write_warmup(engine.history())
    store.save(engine)
    fresh = LiveEngine(spec, {}, config)
    store.restore(fresh)
    pd.testing.assert_frame_equal(fresh.history(), engine.history(), check_exact=True)
    assert fresh.history()["taker_buy_base"].notna().all()


def test_kill_file_lives_in_the_session_folder_and_default_dir_is_outside_the_package(tmp_path):
    store = SessionStore(tmp_path / "sesi")
    assert store.kill_path == tmp_path / "sesi" / "KILL"
    assert DEFAULT_RUNTIME_DIR.parts[-2:] == ("runtime", "live")
    assert (DEFAULT_RUNTIME_DIR.parents[1] / "rxconfig.py").exists()


# ---------------------------------------------------------------------- live.json
def test_live_file_round_trip_is_atomic_and_strict(tmp_path):
    store = SessionStore(tmp_path / "sesi")
    assert store.live_path == tmp_path / "sesi" / "live.json" and store.read_live() is None
    store.write_live({"running": True, "forming": {"open_time": 1, "close": 2.5}, "price": None})
    assert store.read_live() == {"running": True, "forming": {"open_time": 1, "close": 2.5}, "price": None}
    assert not (tmp_path / "sesi" / "live.json.tmp").exists()
    with pytest.raises(ValueError):
        store.write_live({"price": float("nan")})  # NaN bukan JSON yang sah untuk browser
    assert store.read_live()["running"] is True  # tulisan gagal tidak merusak file lama
    store.live_path.write_text("{terpotong", encoding="utf-8")
    assert store.read_live() is None
    store.live_path.write_text("[1, 2]", encoding="utf-8")
    assert store.read_live() is None


# ---------------------------------------------------------------------- base.jsonl (candle dasar untuk layar)
def test_base_file_is_replaced_by_write_and_grows_by_append(tmp_path):
    from numora_quant._quant_core_calculation._1_data_n_research.features.incremental.bar import Bar

    store = SessionStore(tmp_path / "sesi")
    assert store.base_path == tmp_path / "sesi" / "base.jsonl" and not store.base_path.exists()
    first = [Bar(T0 + k * MINUTE, 100.0 + k, 101.0 + k, 99.0 + k, 100.5 + k, 2.0, 0.75) for k in range(3)]
    assert store.write_base(first) == 3
    store.append_base(Bar(T0 + 3 * MINUTE, 7.0, 8.0, 6.0, 7.5, 1.0))  # tanpa angka beli agresif (NaN)
    store.append_base(Bar(T0 + 4 * MINUTE, 7.0, 8.0, 6.0, 7.5, 1.0), 10_012)  # dengan ekuitas saat tutup
    store.append_base(Bar(T0 + 5 * MINUTE, 7.0, 8.0, 6.0, 7.5, 1.0), float("nan"))
    rows = [json.loads(line) for line in store.base_path.read_text(encoding="utf-8").splitlines()]
    assert [row["open_time"] for row in rows] == [T0 + k * MINUTE for k in range(6)]
    # Candle pemanasan dan isi mundur tidak punya ekuitas; NaN juga ditulis null.
    assert [row["equity"] for row in rows] == [None, None, None, None, 10_012.0, None]
    assert isinstance(rows[4]["equity"], float)
    assert rows[1] == {
        "open_time": T0 + MINUTE,
        "open": 101.0,
        "high": 102.0,
        "low": 100.0,
        "close": 101.5,
        "volume": 2.0,
        "taker_buy_base": 0.75,
        "equity": None,
    }
    assert rows[3]["taker_buy_base"] is None  # NaN ditulis null supaya tetap JSON yang sah
    assert "NaN" not in store.base_path.read_text(encoding="utf-8")
    # Menulis ulang MENGGANTI isi, tidak menambah; tulisan kosong pun membuat filenya ada.
    assert store.write_base(first[:1]) == 1
    assert len(store.base_path.read_text(encoding="utf-8").splitlines()) == 1
    assert not (tmp_path / "sesi" / "base.jsonl.tmp").exists()
    assert store.write_base([]) == 0 and store.base_path.read_text(encoding="utf-8") == ""


def test_base_file_is_not_needed_to_restore_a_session(tmp_path):
    bars, spec, config = _hourly()
    store = SessionStore(tmp_path / "sesi")
    engine = LiveEngine(spec, {}, config)
    _run_saved(spec, config, to_bars(bars.iloc[:40]), store, engine=engine)
    store.base_path.write_text("ini bukan json\n", encoding="utf-8")  # rusak pun tidak mengganggu engine
    fresh = LiveEngine(spec, {}, config)
    store.restore(fresh)
    _assert_same(fresh.result(), engine.result())


# ---------------------------------------------------------------------- flow.jsonl (Footprint)
def _flow_row(open_time, last_id):
    return {"open_time": open_time, "step": 1, "prices": [100], "buy": [1.0], "sell": [0.0], "last_id": last_id}


def test_append_flow_writes_one_line_per_minute_and_last_flow_id_reads_the_tail(tmp_path):
    store = SessionStore(tmp_path / "sesi")
    assert store.flow_path == tmp_path / "sesi" / "flow.jsonl"
    assert store.last_flow_id() is None  # file belum ada
    store.append_flow([])
    assert not store.flow_path.exists()  # tidak ada baris = tidak ada file
    store.append_flow([_flow_row(T0, 7), _flow_row(T0 + MINUTE, 12)])
    store.append_flow([_flow_row(T0 + 2 * MINUTE, 30)])
    lines = store.flow_path.read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["last_id"] for line in lines] == [7, 12, 30]
    assert store.last_flow_id() == 30


@pytest.mark.parametrize(
    "tail",
    [
        '{"open_time": 1, "last_id": 9',  # proses mati di tengah menulis
        '{"open_time": 1, "last_id": null}\n',
        '{"open_time": 1, "last_id": true}\n',
        '{"open_time": 1, "last_id": "40"}\n',
        '{"open_time": 1}\n',
        "[1, 2]\n",
        "\n\n",
    ],
)
def test_last_flow_id_skips_unusable_last_lines(tmp_path, tail):
    store = SessionStore(tmp_path / "sesi")
    store.append_flow([_flow_row(T0, 25)])
    with store.flow_path.open("a", encoding="utf-8") as handle:
        handle.write(tail)
    assert store.last_flow_id() == 25


def test_last_flow_id_without_any_usable_line(tmp_path):
    store = SessionStore(tmp_path / "sesi")
    store.directory.mkdir(parents=True)
    store.flow_path.write_text('{"last_id": null}\nrusak\n', encoding="utf-8")
    assert store.last_flow_id() is None
    store.flow_path.write_text("", encoding="utf-8")
    assert store.last_flow_id() is None


def test_last_flow_id_reads_only_the_tail_of_a_big_file(tmp_path, monkeypatch):
    from numora_quant._quant_core_calculation._4_execution_n_paper_trade import journal

    store = SessionStore(tmp_path / "sesi")
    store.append_flow([_flow_row(T0 + k * MINUTE, k) for k in range(200)])
    monkeypatch.setattr(journal, "_FLOW_TAIL_BYTES", 300)  # ekor memotong baris pertamanya
    assert store.last_flow_id() == 199
    with store.flow_path.open("a", encoding="utf-8") as handle:
        handle.write("x" * 400 + "\n")  # ekor hanya berisi sampah: tidak menebak dari bagian depan file
    assert store.last_flow_id() is None


def test_last_flow_id_when_the_path_cannot_be_read(tmp_path):
    store = SessionStore(tmp_path / "sesi")
    store.flow_path.mkdir(parents=True)  # folder, bukan file
    assert store.last_flow_id() is None


def test_append_flow_starts_a_new_line_after_a_broken_tail(tmp_path):
    store = SessionStore(tmp_path / "sesi")
    store.append_flow([_flow_row(T0, 1)])
    with store.flow_path.open("a", encoding="utf-8") as handle:
        handle.write('{"open_time": 1, "last_id": 9')  # proses mati di tengah menulis
    store.append_flow([_flow_row(T0 + MINUTE, 2), _flow_row(T0 + 2 * MINUTE, 3)])
    lines = store.flow_path.read_text(encoding="utf-8").splitlines()
    assert lines[1] == '{"open_time": 1, "last_id": 9'
    assert [json.loads(line)["last_id"] for line in (lines[0], *lines[2:])] == [1, 2, 3]
    assert store.last_flow_id() == 3


def test_append_flow_adds_no_blank_line_to_a_clean_or_empty_file(tmp_path):
    store = SessionStore(tmp_path / "sesi")
    store.directory.mkdir(parents=True)
    store.flow_path.write_bytes(b"")
    store.append_flow([_flow_row(T0, 1)])
    store.append_flow([_flow_row(T0 + MINUTE, 2)])
    assert store.flow_path.read_text(encoding="utf-8").count("\n") == 2
    assert "\n\n" not in store.flow_path.read_text(encoding="utf-8")


def test_last_flow_row_returns_the_whole_last_usable_row(tmp_path):
    store = SessionStore(tmp_path / "sesi")
    assert store.last_flow_row() is None
    rows = [_flow_row(T0, 1), {**_flow_row(T0 + MINUTE, 2), "open": True, "partial": False}]
    store.append_flow(rows)
    with store.flow_path.open("a", encoding="utf-8") as handle:
        handle.write('{"last_id": null}\nrusak\n')
    assert store.last_flow_row() == rows[1]
    assert store.last_flow_id() == 2


@pytest.mark.parametrize(
    "junk",
    [
        '{"last_id":' + "9" * 4301 + "}",  # angka melewati batas digit int Python: ValueError
        "[" * 100_000 + "]" * 100_000,  # susunan terlalu dalam: RecursionError
        '{"a":' * 100_000 + "1" + "}" * 100_000,
        "\x00\xff",
    ],
)
def test_last_flow_row_skips_lines_that_break_the_json_reader(tmp_path, monkeypatch, junk):
    from numora_quant._quant_core_calculation._4_execution_n_paper_trade import journal

    monkeypatch.setattr(journal, "_FLOW_TAIL_BYTES", 1_000_000)
    store = SessionStore(tmp_path / "sesi")
    store.append_flow([_flow_row(T0, 41)])
    with store.flow_path.open("a", encoding="utf-8") as handle:
        handle.write(junk + "\n")
    assert store.last_flow_row() == _flow_row(T0, 41)
    assert store.last_flow_id() == 41
