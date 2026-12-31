"""Keputusan dieksekusi saat candle dasar MULAI (`on_open`), bukan saat candle itu tutup.

Yang dijaga di sini:

- Hasil akun paper sama persis dengan menunggu candle tutup (dan karena itu sama dengan backtest).
- Kejadian masuk dan keluar terbit saat candle mulai, sehingga order ke bursa tidak telat satu candle dasar.
- Tidak ada angka dari candle yang belum tutup yang dipakai selain harga bukanya.
- Sesi yang mati di antara `on_open` dan `on_bar` bisa dilanjutkan tanpa trade ganda atau hilang.
"""

from __future__ import annotations

import asyncio
import contextlib
import json

import numpy as np
import pandas as pd
import pytest

from numora_quant._quant_core_calculation._1_data_n_research.features.incremental.bar import Bar
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.engine import BacktestConfig, run_backtest
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.tests._helpers import FILTERS
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.cli import main
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.engine import (
    EVENT_ENTRY,
    EVENT_EXIT,
    EVENT_OPEN_MISMATCH,
    EngineConfig,
    LiveEngine,
)
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.journal import SessionStore
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.replay import ReplayConnection
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.stream import (
    UPDATE_CLOSED,
    UPDATE_OPENED,
    KlineStream,
    StreamError,
)

from ._helpers import (
    HOUR,
    MINUTE,
    T0,
    FakeClock,
    FakeConnection,
    FakeNetwork,
    flat_bar,
    gappy_bars,
    kline_message,
    random_signal_table,
    scripted_spec,
    to_bars,
)
from .test_exchange_mirror import MemoryExchange
from .test_live_cli import NOW, ROWS, fetcher, read_lines
from .test_live_engine import PARITY_CASES, _assert_same
from .test_testnet_cli import BASE_ARGS, RULES


def _config(**overrides):
    values = {"filters": FILTERS, "timeframe_minutes": 60, "base_minutes": 60, "max_history": None}
    values.update(overrides)
    return EngineConfig(**values)


def _drive(engine, bars, *, opens, final=True):
    """Jalankan candle satu per satu. `opens` True = `on_open` dipanggil dulu, seperti sesi live."""
    at_open, at_close = [], []
    last = len(bars) - 1
    for index, bar in enumerate(bars):
        if opens:
            at_open += engine.on_open(bar.open_time, bar.open)
        at_close += engine.on_bar(bar, final=final and index == last)
    return at_open, at_close


def _table(entries, bars):
    table = pd.DataFrame(
        {"side": 0, "stop": np.nan, "take_profit": np.nan, "exit_long": False, "exit_short": False},
        index=pd.Index([b.open_time for b in bars], name="open_time"),
    )
    for index, values in entries.items():
        for column, value in values.items():
            table.loc[bars[index].open_time, column] = value
    return table


def _flat(n, price=100.0):
    return [flat_bar(T0 + k * HOUR, price) for k in range(n)]


# ---------------------------------------------------------------------- hasil akun paper tidak berubah
@pytest.mark.parametrize(("seed", "max_hold", "risk"), PARITY_CASES)
def test_hasil_dengan_on_open_sama_persis_dengan_backtest(seed, max_hold, risk):
    frame = gappy_bars(140, seed=seed)
    spec = scripted_spec(random_signal_table(frame, seed=seed))
    backtest = run_backtest(
        frame, spec.signals(frame), BacktestConfig(filters=FILTERS, risk=risk, bar_ms=HOUR, max_hold_bars=max_hold)
    )
    engine = LiveEngine(spec, {}, _config(risk=risk, max_hold_bars=max_hold))
    at_open, at_close = _drive(engine, to_bars(frame), opens=True)
    _assert_same(engine.result(), backtest)

    plain = LiveEngine(spec, {}, _config(risk=risk, max_hold_bars=max_hold))
    _, expected = _drive(plain, to_bars(frame), opens=False)
    assert plain.state_dict() == engine.state_dict()
    # Kejadian yang sama, hanya sebagian terbit lebih awal (saat candle mulai).
    key = lambda event: json.dumps(event, sort_keys=True, default=str)  # noqa: E731
    assert sorted(map(key, at_open + at_close)) == sorted(map(key, expected))
    assert at_open, "skenario ini harus punya eksekusi saat candle mulai"


def test_semua_masuk_dan_keluar_karena_sinyal_terbit_saat_candle_mulai():
    frame = gappy_bars(140, seed=1)
    spec = scripted_spec(random_signal_table(frame, seed=1))
    engine = LiveEngine(spec, {}, _config(max_hold_bars=3))
    at_open, at_close = _drive(engine, to_bars(frame), opens=True)
    assert [e for e in at_close if e["type"] == EVENT_ENTRY] == []
    late_reasons = {e["exit_reason"] for e in at_close if e["type"] == EVENT_EXIT}
    early_reasons = {e["exit_reason"] for e in at_open if e["type"] == EVENT_EXIT}
    assert early_reasons == {"SIGNAL", "TIME"}
    assert late_reasons <= {"STOP", "STOP_GAP", "TAKE_PROFIT", "END"} and late_reasons
    assert any(e["type"] == EVENT_ENTRY for e in at_open)


# ---------------------------------------------------------------------- aturan on_open
def test_on_open_memakai_harga_buka_dan_waktu_buka_candle_baru():
    bars = _flat(4)
    spec = scripted_spec(_table({0: {"side": 1, "stop": 90.0}}, bars))
    engine = LiveEngine(spec, {}, _config())
    engine.on_bar(bars[0])
    events = engine.on_open(bars[1].open_time, 101.0)
    (entry,) = events
    assert entry["type"] == EVENT_ENTRY and entry["time_ms"] == bars[1].open_time
    assert entry["ref_price"] == 101.0 and entry["stop"] == 90.0
    assert engine.status()["position"]["side"] == "LONG" and not engine.status()["pending_signal"]
    # Dipanggil lagi untuk candle yang sama: tidak ada yang menunggu, jadi tidak masuk dua kali.
    assert engine.on_open(bars[1].open_time, 101.0) == []


def test_on_bar_sesudah_on_open_tidak_masuk_lagi_dan_stop_tetap_diperiksa_di_candle_itu():
    bars = _flat(4)
    bars[1] = flat_bar(bars[1].open_time, 100.0, low=89.0)  # menyentuh stop di candle masuk
    spec = scripted_spec(_table({0: {"side": 1, "stop": 90.0}}, bars))
    engine = LiveEngine(spec, {}, _config())
    engine.on_bar(bars[0])
    assert [e["type"] for e in engine.on_open(bars[1].open_time, bars[1].open)] == [EVENT_ENTRY]
    events = engine.on_bar(bars[1])
    assert [e["type"] for e in events if e["type"] in (EVENT_ENTRY, EVENT_EXIT)] == [EVENT_EXIT]
    exit_event = next(e for e in events if e["type"] == EVENT_EXIT)
    assert exit_event["exit_reason"] == "STOP" and exit_event["exit_ref"] == 90.0
    assert engine.entry_signals == 1


@pytest.mark.parametrize("shift", [-HOUR, 0, 2 * HOUR])
def test_on_open_untuk_candle_yang_bukan_berikutnya_diabaikan(shift):
    bars = _flat(4)
    spec = scripted_spec(_table({0: {"side": 1, "stop": 90.0}}, bars))
    engine = LiveEngine(spec, {}, _config())
    engine.on_bar(bars[0])
    assert engine.on_open(bars[0].open_time + shift, 100.0) == []
    assert engine.status()["pending_signal"] and engine.status()["position"] is None


def test_on_open_tanpa_keputusan_atau_sebelum_candle_pertama_tidak_berbuat_apa_apa():
    bars = _flat(3)
    engine = LiveEngine(scripted_spec(_table({}, bars)), {}, _config())
    assert engine.on_open(bars[0].open_time, 100.0) == []
    engine.on_bar(bars[0])
    assert engine.on_open(bars[1].open_time, 100.0) == []
    assert engine.status()["position"] is None


@pytest.mark.parametrize("price", [0.0, -1.0, float("nan"), float("inf")])
def test_on_open_menolak_harga_buka_yang_tidak_sah(price):
    bars = _flat(3)
    engine = LiveEngine(scripted_spec(_table({0: {"side": 1, "stop": 90.0}}, bars)), {}, _config())
    engine.on_bar(bars[0])
    with pytest.raises(ValueError, match="Harga buka"):
        engine.on_open(bars[1].open_time, price)
    assert engine.status()["pending_signal"]  # keputusan tidak hilang karena harga yang rusak


def test_on_open_sesudah_engine_ditutup_ditolak():
    bars = _flat(2)
    engine = LiveEngine(scripted_spec(_table({}, bars)), {}, _config())
    engine.on_bar(bars[0], final=True)
    with pytest.raises(RuntimeError, match="sudah ditutup"):
        engine.on_open(bars[1].open_time, 100.0)


def test_on_open_di_tengah_candle_strategi_tidak_berbuat_apa_apa():
    """Timeframe 5 menit dari candle 1 menit: keputusan hanya menunggu di menit pertama candle strategi."""
    minutes = [flat_bar(T0 + k * MINUTE, 100.0) for k in range(12)]
    table = _table({0: {"side": 1, "stop": 90.0}}, [minutes[0], minutes[5]])
    engine = LiveEngine(scripted_spec(table), {}, _config(timeframe_minutes=5, base_minutes=1))
    seen = []
    for bar in minutes:
        seen.append((bar.open_time, [e["type"] for e in engine.on_open(bar.open_time, bar.open)]))
        engine.on_bar(bar)
    acted = [(time, kinds) for time, kinds in seen if kinds]
    assert acted == [(T0 + 5 * MINUTE, [EVENT_ENTRY])]


def test_harga_buka_yang_berubah_setelah_dieksekusi_dicatat_bukan_dikoreksi():
    bars = _flat(3)
    spec = scripted_spec(_table({0: {"side": 1, "stop": 90.0}}, bars))
    engine = LiveEngine(spec, {}, _config())
    engine.on_bar(bars[0])
    engine.on_open(bars[1].open_time, 101.0)
    events = engine.on_bar(bars[1])  # candle tutup dengan harga buka 100.0
    (note,) = [e for e in events if e["type"] == EVENT_OPEN_MISMATCH]
    assert note["open_used"] == 101.0 and note["open_final"] == 100.0 and note["time_ms"] == bars[1].open_time
    assert engine.broker.position.entry_ref == 101.0
    assert [e for e in engine.on_bar(bars[2]) if e["type"] == EVENT_OPEN_MISMATCH] == []


# ---------------------------------------------------------------------- simpan dan lanjut
def _resumed(tmp_path, spec, config, bars, cut, *, save_open=True):
    """Jalan sampai candle `cut` mulai, simpan, lalu lanjutkan dengan engine baru sampai habis."""
    store = SessionStore(tmp_path / "s")
    first = LiveEngine(spec, {}, config)
    for bar in bars[:cut]:
        store.save(first, first.on_bar(bar))
    events = first.on_open(bars[cut].open_time, bars[cut].open)
    assert events
    if save_open:
        store.save(first, events)
    else:  # proses mati setelah baris trade ditulis tetapi sebelum `state.json` diganti
        store._append(store.trades_path, [{k: v for k, v in e.items() if k not in ("type", "time_ms")} for e in events])
    second = LiveEngine(spec, {}, config)
    counts = store.restore(second)
    for index, bar in enumerate(bars[cut:], start=cut):
        store.save(second, second.on_bar(bar, final=index == len(bars) - 1))
    return second, counts, read_lines(store.trades_path)


def _straight(spec, config, bars):
    engine = LiveEngine(spec, {}, config)
    _drive(engine, bars, opens=False)
    return engine


def test_mati_sesudah_masuk_di_awal_candle_lalu_lanjut_tanpa_masuk_dua_kali(tmp_path):
    bars = _flat(6)
    spec = scripted_spec(_table({0: {"side": 1, "stop": 90.0}, 2: {"exit_long": True}}, bars))
    resumed, counts, _ = _resumed(tmp_path, spec, _config(), bars, 1)
    expected = _straight(spec, _config(), bars)
    assert counts["dropped_lines"] == 0
    pd.testing.assert_frame_equal(resumed.result().trades, expected.result().trades, check_exact=True)
    assert resumed.entry_signals == 1 and resumed.state_dict() == expected.state_dict()


def test_mati_sesudah_keluar_di_awal_candle_trade_itu_tetap_dihitung(tmp_path):
    bars = _flat(6)
    spec = scripted_spec(_table({0: {"side": 1, "stop": 90.0}, 2: {"exit_long": True}}, bars))
    resumed, counts, rows = _resumed(tmp_path, spec, _config(), bars, 3)
    expected = _straight(spec, _config(), bars)
    assert counts == {"bars": 3, "trades": 1, "dropped_lines": 0}
    assert len(rows) == 1 and rows[0]["exit_time"] == bars[3].open_time and rows[0]["exit_reason"] == "SIGNAL"
    pd.testing.assert_frame_equal(resumed.result().trades, expected.result().trades, check_exact=True)


def test_mati_sebelum_keadaan_tersimpan_baris_trade_yatim_dibuang_dan_keluar_diulang(tmp_path):
    bars = _flat(6)
    spec = scripted_spec(_table({0: {"side": 1, "stop": 90.0}, 2: {"exit_long": True}}, bars))
    resumed, counts, rows = _resumed(tmp_path, spec, _config(), bars, 3, save_open=False)
    expected = _straight(spec, _config(), bars)
    assert counts["dropped_lines"] == 1 and counts["trades"] == 0
    assert len(rows) == 1  # satu trade, bukan dua
    pd.testing.assert_frame_equal(resumed.result().trades, expected.result().trades, check_exact=True)


def test_keadaan_versi_lama_tanpa_catatan_awal_candle_tetap_bisa_dimuat():
    bars = _flat(3)
    spec = scripted_spec(_table({}, bars))
    engine = LiveEngine(spec, {}, _config())
    engine.on_bar(bars[0])
    state = engine.state_dict()
    assert state["open_seen"] is None
    del state["open_seen"]
    fresh = LiveEngine(spec, {}, _config())
    fresh.load_state_dict(state, history=[bars[0]])
    assert fresh.state_dict()["open_seen"] is None


# ---------------------------------------------------------------------- stream
def _bar(k, price=100.0):
    return flat_bar(T0 + k * MINUTE, price + k)


def _msg(k, **kwargs):
    return kline_message(_bar(k), **kwargs)


def _stream(messages, *, last=None):
    network = FakeNetwork([FakeConnection(messages)])
    clock = FakeClock(T0 + 60 * MINUTE)
    return KlineStream(
        "BTCUSDT",
        "1m",
        last_open_time=last,
        connect=network.connect,
        fetch_bars=lambda start, end: [],
        now=clock,
        sleep=clock.sleep,
        rng=lambda: 0.0,
        max_retries=0,
        stale_seconds=0.05,
    )


def _collect(stream, *, closed_only=False):
    async def run():
        out = []
        source = stream.bars() if closed_only else stream.updates()
        with contextlib.suppress(StreamError):
            async with contextlib.aclosing(source) as feed:
                async for item in feed:
                    out.append(item)
        return out

    return asyncio.run(run())


def _shape(items):
    return [(kind, (bar.open_time - T0) // MINUTE) for kind, bar in items]


def test_awal_candle_dikabarkan_sekali_lalu_candle_tutupnya():
    messages = [_msg(0), _msg(1, closed=False), _msg(1, closed=False), _msg(1), _msg(2, closed=False), _msg(2)]
    items = _collect(_stream(messages))
    assert _shape(items) == [
        (UPDATE_CLOSED, 0),
        (UPDATE_OPENED, 1),
        (UPDATE_CLOSED, 1),
        (UPDATE_OPENED, 2),
        (UPDATE_CLOSED, 2),
    ]


def test_awal_candle_tidak_dikabarkan_sebelum_ada_candle_tutup_yang_dimiliki():
    items = _collect(_stream([_msg(0, closed=False), _msg(0), _msg(1, closed=False)]))
    assert _shape(items) == [(UPDATE_CLOSED, 0), (UPDATE_OPENED, 1)]


def test_awal_candle_yang_melompati_candle_tutup_ditunda_sampai_candle_tutup_itu_datang():
    """Pesan candle 2 datang sebelum candle 1 tutup: bukan candle berikutnya, jadi belum dikabarkan."""
    messages = [_msg(0), _msg(2, closed=False), _msg(1), _msg(2, closed=False), _msg(2)]
    items = _collect(_stream(messages))
    assert _shape(items) == [(UPDATE_CLOSED, 0), (UPDATE_CLOSED, 1), (UPDATE_OPENED, 2), (UPDATE_CLOSED, 2)]


def test_awal_candle_sesudah_candle_terakhir_yang_dimiliki_pemakai_dikabarkan():
    stream = _stream([_msg(6, closed=False), _msg(6)], last=T0 + 5 * MINUTE)
    stream._fetch = lambda start, end: []  # tidak ada yang perlu dikejar
    assert _shape(_collect(stream)) == [(UPDATE_OPENED, 6), (UPDATE_CLOSED, 6)]


def test_bars_tetap_hanya_berisi_candle_tutup():
    messages = [_msg(0), _msg(1, closed=False), _msg(1), _msg(2, closed=False)]
    bars = _collect(_stream(messages), closed_only=True)
    assert all(isinstance(bar, Bar) for bar in bars)
    assert [(bar.open_time - T0) // MINUTE for bar in bars] == [0, 1]


# ---------------------------------------------------------------------- sesi testnet dari ujung ke ujung
class _Counting(ReplayConnection):
    """Koneksi rekaman yang mencatat pesan terakhir yang sudah dibaca stream."""

    def __init__(self, messages, labels):
        super().__init__(messages)
        self.labels = labels
        self.last = None

    async def recv(self):
        message = await super().recv()
        self.last = self.labels[self._index - 1]
        return message


def _session(tmp_path, name, *, with_opens):
    messages, labels = [], []
    for k in range(100, 300):
        row = ROWS[k]
        if with_opens:
            first_tick = Bar(row.open_time, row.open, row.open, row.open, row.open, 0.01, 0.005)
            messages.append(kline_message(first_tick, closed=False))
            labels.append(("opened", row.open_time))
        messages.append(kline_message(row))
        labels.append(("closed", row.open_time))
    connection = _Counting(messages, labels)
    ex = MemoryExchange()
    sent_at: list[tuple[str, tuple[str, int] | None]] = []
    ex.on_send = lambda call: sent_at.append((call["client_id"], connection.last))

    async def connect(url):
        return connection

    lines: list[str] = []
    argv = ["--mode", "testnet", *BASE_ARGS, "--session", name, "--runtime-dir", str(tmp_path / "live")]
    argv += ["--tracker", str(tmp_path / "tracker.jsonl")]
    argv += ["--hypothesis", "Uji pipa order testnet; bukan penilaian strategi"]
    code = main(
        argv,
        out=lines.append,
        now=NOW,
        connect=connect,
        fetch_bars=fetcher(),
        clock=FakeClock(T0 + int(100.5 * MINUTE)),
        exchange=ex,
        exchange_filters=lambda symbol: RULES,
        sleep=lambda s: None,
    )
    assert code == 0, "\n".join(lines)
    folder = tmp_path / "live" / name
    journal = [row for row in read_lines(folder / "journal.jsonl") if row.get("type") in ("entry", "exit")]
    return sent_at, journal, read_lines(folder / "trades.jsonl"), ex


def test_order_masuk_dikirim_saat_candle_mulai_bukan_saat_candle_itu_tutup(tmp_path):
    sent_at, journal, _, _ = _session(tmp_path, "awal", with_opens=True)
    times = {row["time_ms"] for row in journal if row["type"] == "entry"}
    entries = [(cid, seen) for cid, seen in sent_at if cid.endswith("-e")]
    assert entries and times
    for _, seen in entries:
        # Saat order berangkat, pesan terakhir dari stream adalah AWAL candle masuk, bukan tutupnya.
        assert seen is not None and seen[0] == "opened" and seen[1] in times


def test_tanpa_kabar_awal_candle_order_masuk_baru_dikirim_saat_candle_tutup(tmp_path):
    """Pembanding: perilaku lama (dan perilaku sumber candle yang tidak mengabarkan awal candle)."""
    sent_at, journal, _, _ = _session(tmp_path, "tutup", with_opens=False)
    times = {row["time_ms"] for row in journal if row["type"] == "entry"}
    entries = [(cid, seen) for cid, seen in sent_at if cid.endswith("-e")]
    assert entries
    for _, seen in entries:
        assert seen is not None and seen[0] == "closed" and seen[1] in times


def test_trade_akun_paper_sama_dengan_atau_tanpa_kabar_awal_candle(tmp_path):
    early_sent, early_journal, early_trades, early_ex = _session(tmp_path, "awal", with_opens=True)
    late_sent, late_journal, late_trades, late_ex = _session(tmp_path, "tutup", with_opens=False)
    assert early_trades == late_trades and len(early_trades) >= 1
    assert early_journal == late_journal
    # Nomor order = "nq-<sidik sesi>-<waktu kejadian>-<jenis>"; sidik sesi berbeda karena nama sesinya berbeda.
    tail = lambda cid: cid.split("-", 2)[2]  # noqa: E731
    assert [tail(cid) for cid, _ in early_sent] == [tail(cid) for cid, _ in late_sent]
    assert len(early_ex.placed) == len(late_ex.placed)
