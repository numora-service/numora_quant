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
def test_chart_timeframe_must_be_a_multiple_of_the_source_candle(chart):
    with pytest.raises(sv.ViewError, match="kelipatannya"):
        build([row(0)], chart=chart)


# ---------------------------------------------------------------------- sumber candle dan isian timeframe
@pytest.mark.parametrize(
    ("tf", "base", "chart", "has_base", "expected"),
    [
        (15, 1, 15, False, "bars"),
        (15, 1, 60, False, "bars"),
        (15, 1, 45, True, "bars"),  # kelipatan sesi tetap dari candle strategi walau candle dasar ada
        (15, 1, 1, True, "base"),
        (15, 1, 5, True, "base"),
        (15, 1, 20, True, "base"),  # lebih besar dari sesi tetapi bukan kelipatannya
        (15, 5, 10, True, "base"),
        (1, 1, 7, False, "bars"),  # sesi 1 menit: semua angka kelipatannya
        (15, 1, 43_200, True, "bars"),  # batas atas masih diterima
    ],
)
def test_chart_source_picks_strategy_candles_for_multiples_and_base_candles_otherwise(
    tf, base, chart, has_base, expected
):
    assert sv.chart_source(tf_minutes=tf, base_minutes=base, chart_minutes=chart, has_base=has_base) == expected


@pytest.mark.parametrize(
    ("tf", "base", "chart", "has_base", "message"),
    [
        (15, 1, 0, True, "minimal 1 menit"),
        (15, 1, -5, True, "minimal 1 menit"),
        (15, 1, True, True, "minimal 1 menit"),
        (15, 1, 1.5, True, "minimal 1 menit"),
        (15, 1, "5", True, "minimal 1 menit"),
        (15, 1, 43_201, True, "paling besar 43200 menit"),
        (1, 1, 10**30, True, "paling besar 43200 menit"),
        (15, 5, 7, True, r"bukan kelipatan candle dasar sesi \(5 menit\)"),
        (15, 5, 1, True, r"bukan kelipatan candle dasar sesi \(5 menit\)"),
        (15, 1, 5, False, r"belum menyimpannya \(base.jsonl\).*--resume.*kelipatan 15 menit"),
        (15, 1, 20, False, "bukan kelipatan timeframe sesi"),
    ],
)
def test_chart_source_refuses_what_the_files_cannot_build(tf, base, chart, has_base, message):
    with pytest.raises(sv.ViewError, match=message):
        sv.chart_source(tf_minutes=tf, base_minutes=base, chart_minutes=chart, has_base=has_base)


def pick(text, last=15, *, tf=15, base=1, has_base=True):
    return sv.pick_chart_minutes(text, last, tf_minutes=tf, base_minutes=base, has_base=has_base)


def test_pick_chart_minutes_accepts_any_whole_minute_the_session_can_build():
    assert pick("") == (15, "") and pick("   ", last=60) == (15, "")  # kosong = timeframe sesi
    assert pick("1") == (1, "") and pick(" 5 ") == (5, "") and pick("20") == (20, "") and pick("45") == (45, "")
    assert pick("007") == (7, "")
    assert pick("60", has_base=False) == (60, "")


@pytest.mark.parametrize("text", ["abc", "1.5", "-5", "5m", "1e2", "٥", "²"])
def test_pick_chart_minutes_keeps_the_last_good_value_when_the_text_is_not_a_whole_number(text):
    minutes, message = pick(text, last=45)
    assert minutes == 45 and message.startswith("Timeframe chart harus angka menit bulat")


def test_pick_chart_minutes_explains_a_number_the_session_cannot_build():
    assert pick("0", last=30) == (30, "Timeframe chart minimal 1 menit (angka bulat).")
    minutes, message = pick("5", last=30, has_base=False)
    assert minutes == 30 and "belum menyimpannya" in message
    minutes, message = pick("7", last=30, base=5)
    assert minutes == 30 and "bukan kelipatan candle dasar" in message
    assert pick("43200") == (43_200, "")
    for text in ("43201", "999999999", "9999999999", "9" * 4300, "9" * 5000, "0" * 5000 + "9" * 10):
        assert pick(text, last=30) == (30, "Timeframe chart paling besar 43200 menit (30 hari).")
    assert pick("0" * 5000 + "20") == (20, "")  # nol di depan tidak dihitung


def test_pick_chart_minutes_falls_back_to_the_session_timeframe_when_the_last_value_no_longer_fits():
    # Nilai sah terakhir berasal dari sesi lain (mis. 1 menit) dan sesi ini tidak punya candle dasar.
    assert pick("abc", last=1, has_base=False)[0] == 15
    assert pick("abc", last=0)[0] == 15  # belum pernah diisi
    assert pick("7", last=1, has_base=False)[0] == 15
    assert pick("abc", last=1)[0] == 1  # masih berlaku: dipertahankan


def base_candles(rows, forming=None, *, chart=FIVE, max_bars=3, mark=None):
    return sv._base_candles(rows, forming, base_ms=MINUTE, chart_ms=chart, max_bars=max_bars, equity_mark=mark)


def test_base_candles_merge_only_the_tail_and_never_split_the_first_group(monkeypatch):
    rows = [row(k, 100.0 + k, step=MINUTE) for k in range(3, 100)]  # menit 3..99
    seen = []
    real = sv.build_candles
    monkeypatch.setattr(sv, "build_candles", lambda bars, *a, **kw: seen.append(len(bars)) or real(bars, *a, **kw))
    closed, running, dropped = base_candles(rows)
    # (3 + 2) candle chart x 5 menit = 25 baris terakhir (menit 75..99), tepat di batas 5 menit.
    assert seen == [25] and running is None and dropped == 0
    assert [c["open_time"] for c in closed] == [T0 + k * MINUTE for k in (75, 80, 85, 90, 95)]
    assert closed[-1]["open"] == 195.0 and closed[-1]["close"] == 200.0
    # Hasilnya sama dengan menggabung seluruh baris lalu mengambil ekornya.
    whole, _, whole_dropped = real(rows, None, tf_ms=MINUTE, chart_ms=FIVE)
    assert closed[-3:] == whole[-3:] and whole_dropped == 1  # kelompok menit 3..4 di awal file memang tidak utuh

    # Potongan yang jatuh di tengah kelompok dimundurkan ke awal kelompoknya (7 menit: 7 x 5 = 35 baris -> 65..99,
    # sedangkan kelompok 7 menit yang memuat menit 65 mulai di menit 63).
    seen.clear()
    seven = 7 * MINUTE
    closed, running, dropped = base_candles(rows, chart=seven)
    first = (T0 + 65 * MINUTE) // seven * seven
    assert seen == [(T0 + 100 * MINUTE - first) // MINUTE] and dropped == 0
    assert closed[0]["open_time"] == first and all(c["volume"] == 7.0 for c in closed)

    assert base_candles([]) == ([], None, 0)
    few = base_candles(rows[:7], max_bars=1000)  # baris lebih sedikit dari yang diminta: semua dipakai
    assert [c["open_time"] for c in few[0]] == [T0 + 5 * MINUTE] and few[2] == 1


def test_base_candles_reach_back_over_a_long_hole_until_enough_candles_are_found():
    # 100 menit, lubang 60 menit, lalu 1 menit baru. Ekor berdasarkan jumlah baris saja akan berisi sedikit candle.
    rows = [row(k, step=MINUTE) for k in range(100)] + [row(160, step=MINUTE)]
    closed, running, dropped = base_candles(rows, chart=MINUTE, max_bars=10)
    assert [c["open_time"] for c in closed[-10:]] == [T0 + k * MINUTE for k in (*range(91, 100), 160)]
    assert running is None and dropped == 0
    # Timeframe 5 menit: menit 160 sendirian jadi candle berjalan; 10 candle utuh diambil dari sebelum lubang.
    closed, running, dropped = base_candles(rows, max_bars=10)
    assert len(closed) >= 10 and closed[-1]["open_time"] == T0 + 95 * MINUTE
    assert running is not None and running["open_time"] == T0 + 160 * MINUTE and dropped == 0
    # Minta lebih banyak dari yang ada: berhenti saat seluruh baris sudah dipakai.
    closed, _, _ = base_candles(rows, max_bars=500)
    assert len(closed) == 20


def test_base_candles_reach_back_when_the_newest_groups_are_all_incomplete():
    # 100 menit utuh, lalu 20 kelompok 5 menit yang masing-masing kehilangan satu menit (semuanya dibuang).
    # Ekor pertama (12 kelompok x 5 baris) hanya berisi kelompok rusak; ekornya harus diperpanjang sampai
    # 10 candle utuh dari bagian lama ikut terambil, bukan menampilkan chart kosong.
    broken = [k for k in range(100, 200) if k % 5 != 2]
    rows = [row(k, step=MINUTE) for k in (*range(100), *broken)]
    closed, running, dropped = base_candles(rows, max_bars=10)
    assert len(closed) >= 10 and closed[-1]["open_time"] == T0 + 95 * MINUTE
    assert dropped == 19 and running is not None and running["open_time"] == T0 + 195 * MINUTE
    whole, _, _ = sv.build_candles(rows, None, tf_ms=MINUTE, chart_ms=FIVE)
    assert closed[-10:] == whole[-10:]


def chart(*times):
    return [{"time": t} for t in times]


def test_tail_is_enough_only_when_everything_new_fits_in_the_tail():
    enough = sv.tail_is_enough
    assert enough(chart(1, 2, 3, 4, 5), 5, 0, 0, 3) is True  # tidak ada yang baru
    assert enough(chart(1, 2, 3, 4, 5, 6), 5, 0, 0, 3) is True  # satu candle baru
    assert enough(chart(1, 2, 3, 4, 5, 6, 7, 8), 5, 0, 0, 3) is True  # tiga baru: masih di dalam ekor
    assert enough(chart(1, 2, 3, 4, 5, 6, 7, 8, 9), 5, 0, 0, 3) is False  # empat baru: candle 5 tak ikut terkirim
    assert enough(chart(*range(1, 20)), 5, 0, 0, 3) is False  # tab tertidur atau isi ulang lewat REST
    assert enough(chart(1, 2, 3), 5, 0, 0, 3) is True  # chart memendek: browser membuang kelebihannya sendiri
    # Jumlah candle dibuang berubah = ada kelompok yang hilang atau lubang yang terisi di tengah.
    assert enough(chart(1, 2, 3, 4, 5), 5, 0, 1, 3) is False and enough(chart(1, 2, 3, 4, 5), 5, 2, 1, 3) is False
    # Kosong.
    assert enough([], None, 0, 0, 3) is True and enough([], 5, 0, 0, 3) is False
    assert enough(chart(1, 2, 3, 4), None, 0, 0, 3) is True and enough(chart(1, 2, 3, 4, 5), None, 0, 0, 3) is False
    assert enough(chart(1, 2), 0, 0, 0, 0) is False and enough(chart(1, 2), 2, 0, 0, 0) is True


def test_equity_steps_give_the_last_recorded_equity_at_a_closing_time():
    bars = [row(0, equity=None), row(1, equity=10.0), row(1, equity=99.0), row(2, equity=12.0), row(0, equity=7.0)]
    steps = sv._equity_steps(bars, FIVE)
    assert steps == ([T0 + FIVE, T0 + 2 * FIVE, T0 + 3 * FIVE], [None, 10.0, 12.0])  # ganda dan mundur dilewati
    assert sv._equity_at(steps, T0 + FIVE - 1) is None  # belum ada candle strategi yang tutup
    assert sv._equity_at(steps, T0 + FIVE) is None  # candle pemanasan: ekuitas memang belum dicatat
    assert sv._equity_at(steps, T0 + 2 * FIVE - 1) is None
    assert sv._equity_at(steps, T0 + 2 * FIVE) == 10.0  # tepat saat tutup sudah dihitung
    assert sv._equity_at(steps, T0 + 3 * FIVE - 1) == 10.0
    assert sv._equity_at(steps, T0 + 99 * FIVE) == 12.0
    assert sv._equity_at(([], []), T0) is None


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
        assert view["position_box"] is None and sv.chart_position(view) is None
    else:
        expected = (account["price"] - held["entry_price"]) * held["qty"] * held["side"]
        assert account["unrealized"] == pytest.approx(expected)
        assert view["lines"][0] == {"kind": "entry", "price": held["entry_price"], "title": "Masuk"}
        assert view["lines"][1] == {"kind": "stop", "price": held["stop"], "title": "Stop"}
        assert len(view["lines"]) == 2  # take profit kosong: tidak ada garisnya
        # Kotak posisi: PnL = angka belum direalisasi yang sama, stop dari posisi, tanpa area take profit.
        box = view["position_box"]
        assert box["pnl"] == pytest.approx(expected) and box["entry"] == held["entry_price"]
        assert box["stop"] == held["stop"] and box["take_profit"] is None and box["target_text"] == ""
        assert box["pnl_text"].startswith(f"PnL {sv.num(expected, 2, signed=True)} USDT (")
        assert box["time_ms"] in (None, held["entry_time"] // FIVE * FIVE)
        assert sv.chart_position(view)["time"] == (None if box["time_ms"] is None else box["time_ms"] // 1000)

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
    # Kotak posisi SHORT: stop di atas harga masuk (rugi), target di bawahnya (untung); angka sebelum biaya keluar.
    box = view["position_box"]
    assert (box["side"], box["entry"], box["stop"], box["take_profit"], box["qty"]) == (
        "SHORT",
        100.0,
        110.0,
        80.0,
        0.5,
    )
    assert box["stop_text"] == "Stop -5,00 USDT (-10,00%)" and box["target_text"] == "Target +10,00 USDT (+20,00%)"
    # PnL kotak = angka belum direalisasi milik akun (sama dengan kartu Akun), bukan hitungan ulang dari harga.
    assert box["pnl"] == pytest.approx(view["account"]["unrealized"])
    assert box["pnl_text"] == (
        f"PnL {sv.num(box['pnl'], 2, signed=True)} USDT ({sv.num(box['pnl'] / 50.0 * 100, 2, signed=True)}%)"
    )
    json.dumps(sv.chart_position(view), allow_nan=False)

    state["engine"]["broker"]["position"] = None
    path.write_text(json.dumps(state) + " ", encoding="utf-8")
    view = sv.load_view(folder)
    assert view["lines"] == [] and view["account"]["unrealized"] is None
    money = sv.display_fields(view)["account"]
    assert (money["position"], money["entry"], money["stop"], money["unrealized"]) == ("Tidak ada", "-", "-", "-")
    assert view["position_box"] is None and sv.chart_position(view) is None


def test_position_box_rules():
    """Hitungan tangan: LONG 2 unit dari 100, stop 95, target 110, harga terakhir 103."""
    held = {"side": 1, "qty": 2.0, "entry_price": 100.0, "stop": 95.0, "take_profit": 110.0, "entry_time": 600_123}
    box = sv._position_box(held, 103.0, None, {300_000, 600_000}, 300_000)
    assert box == {
        "side": "LONG",
        "time_ms": 600_000,  # dibulatkan ke awal candle chart
        "entry": 100.0,
        "stop": 95.0,
        "take_profit": 110.0,
        "qty": 2.0,
        "pnl": pytest.approx(6.0),  # tanpa angka akun: (103 - 100) x 2
        "pnl_text": "PnL +6,00 USDT (+3,00%)",
        "stop_text": "Stop -10,00 USDT (-5,00%)",
        "target_text": "Target +20,00 USDT (+10,00%)",
    }
    # Angka akun didahulukan, dan persennya mengikuti angka itu.
    assert sv._position_box(held, 103.0, -4.0, set(), 300_000)["pnl_text"] == "PnL -4,00 USDT (-2,00%)"
    # Candle masuk sudah di luar rentang chart, atau waktunya tidak tercatat: kotak dari tepi kiri.
    assert sv._position_box(held, 103.0, None, {900_000}, 300_000)["time_ms"] is None
    assert sv._position_box({**held, "entry_time": None}, 103.0, None, {600_000}, 300_000)["time_ms"] is None
    # Tanpa harga terakhir dan tanpa angka akun: tidak ada label PnL, area tetap ada.
    quiet = sv._position_box(held, None, None, {600_000}, 300_000)
    assert quiet["pnl"] is None and quiet["pnl_text"] == "" and quiet["stop"] == 95.0
    # Tanpa stop atau take profit: areanya tidak ada.
    bare = sv._position_box({**held, "stop": None, "take_profit": float("nan")}, 100.0, None, set(), 300_000)
    assert (bare["stop"], bare["take_profit"], bare["stop_text"], bare["target_text"]) == (None, None, "", "")
    assert bare["pnl_text"] == "PnL +0,00 USDT (+0,00%)"
    # Tidak ada posisi, atau harga masuk dan qty tidak sah: tidak digambar.
    assert sv._position_box(None, 103.0, None, set(), 300_000) is None
    for bad in ({"entry_price": 0.0}, {"entry_price": None}, {"qty": 0.0}, {"qty": "2"}, {"qty": True}):
        assert sv._position_box({**held, **bad}, 103.0, None, set(), 300_000) is None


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
    [(7, "belum menyimpannya"), (1, "belum menyimpannya"), (0, "minimal 1 menit"), (-5, "minimal 1 menit")],
)
def test_bad_chart_timeframe_is_refused_with_a_reason(folder, minutes, message):
    (folder / "base.jsonl").unlink()  # sesi lama tanpa candle dasar: hanya kelipatan timeframe sesi
    with pytest.raises(sv.ViewError, match=message):
        sv.load_view(folder, chart_minutes=minutes)
    for odd in (True, 1.5, "5", 43_201):  # tidak dibulatkan diam-diam menjadi angka lain
        with pytest.raises(sv.ViewError, match="minimal 1 menit|paling besar"):
            sv.load_view(folder, chart_minutes=odd)
    view = sv.load_view(folder, chart_minutes=15)
    assert view["chart_source"] == "bars" and view["has_base"] is False and len(view["candles"]) > 100


# ---------------------------------------------------------------------- timeframe dari candle dasar
def expected_equity(bars, close_ms):
    """Ekuitas candle strategi terakhir yang sudah tutup pada `close_ms`, dihitung dengan cara lugas."""
    done = [b for b in bars if b["open_time"] + FIVE <= close_ms]
    return done[-1]["equity"] if done else None


def without_equity(folder):
    """Jadikan base.jsonl seperti tulisan kode lama atau isi mundur REST: tanpa catatan ekuitas per candle."""
    path = folder / "base.jsonl"
    rows = [{k: v for k, v in b.items() if k != "equity"} for b in lines_of(path)]
    path.write_text("".join(json.dumps(b) + "\n" for b in rows), encoding="utf-8")
    return rows


def test_one_minute_chart_on_a_five_minute_session_shows_the_base_candles(folder):
    base, bars = lines_of(folder / "base.jsonl"), lines_of(folder / "bars.jsonl")
    view = sv.load_view(folder, chart_minutes=1, max_bars=120)
    assert view["chart_source"] == "base" and view["has_base"] is True and view["chart_minutes"] == 1
    assert view["forming"] is None and view["dropped_candles"] == 0 and view["chart_note"] == ""
    tail = base[-120:]
    assert len(view["candles"]) == 120
    # Tiap candle = baris base.jsonl apa adanya, termasuk ekuitas yang dicatat engine saat menit itu tutup.
    assert view["candles"] == tail and all(b["equity"] is not None for b in tail)
    equities = [c["equity"] for c in view["candles"]]
    assert equities[-1] == bars[-1]["equity"]
    # Ekuitas bergerak tiap menit selama ada posisi, bukan hanya saat candle strategi 5 menit tutup.
    changes = [
        c["open_time"] for c, before in zip(view["candles"][1:], equities, strict=False) if c["equity"] != before
    ]
    assert any((t + MINUTE) % FIVE for t in changes)
    # Di menit yang menutup candle strategi, nilainya sama dengan catatan candle strategi itu.
    closing = [c for c in view["candles"] if (c["open_time"] + MINUTE) % FIVE == 0]
    assert len(closing) == 24
    assert all(c["equity"] == expected_equity(bars, c["open_time"] + MINUTE) for c in closing)

    rows = sv.chart_rows(view)
    assert [r["time"] for r in rows] == [b["open_time"] // 1000 for b in tail]
    assert [r["delta"] for r in rows] == [pytest.approx(2 * b["taker_buy_base"] - b["volume"]) for b in tail]
    # Penanda tetap di dalam rentang chart dan jatuh di menit kejadiannya.
    times = {c["open_time"] for c in view["candles"]}
    assert view["markers"] and all(m["time_ms"] in times for m in view["markers"])
    json.dumps(rows, allow_nan=False)


def test_base_rows_without_recorded_equity_fall_back_to_the_last_closed_strategy_candle(folder):
    # Sesi lama: base.jsonl diisi mundur lewat REST atau ditulis sebelum ekuitas per menit dicatat.
    base, bars = without_equity(folder), lines_of(folder / "bars.jsonl")
    view = sv.load_view(folder, chart_minutes=1, max_bars=120)
    for candle, source in zip(view["candles"], base[-120:], strict=True):
        assert candle == {**source, "equity": expected_equity(bars, source["open_time"] + MINUTE)}
    # Bentuknya tangga: berubah hanya saat candle strategi 5 menit tutup, dan tidak pernah mendahuluinya.
    equities = [c["equity"] for c in view["candles"]]
    assert equities[-1] == bars[-1]["equity"] and None not in equities
    changes = [
        c["open_time"] for c, before in zip(view["candles"][1:], equities, strict=False) if c["equity"] != before
    ]
    assert changes and all((t + MINUTE) % FIVE == 0 for t in changes)
    # Campuran: baris yang punya catatan memakainya, yang tidak punya memakai tangga.
    mixed = [dict(b) for b in base]
    mixed[-1]["equity"] = 123.0
    (folder / "base.jsonl").write_text("".join(json.dumps(b) + "\n" for b in mixed), encoding="utf-8")
    view = sv.load_view(folder, chart_minutes=1, max_bars=20)
    assert view["candles"][-1]["equity"] == 123.0 and view["candles"][-2]["equity"] == equities[-2]
    three = sv.load_view(folder, chart_minutes=3, max_bars=20)
    last = three["forming"] or three["candles"][-1]
    assert last["equity"] == 123.0  # candle chart memakai catatan candle dasar TERAKHIR di dalamnya


def test_strategy_multiples_still_come_from_the_strategy_candles(folder):
    bars = lines_of(folder / "bars.jsonl")
    for minutes in (5, 15, 60):
        assert sv.load_view(folder, chart_minutes=minutes)["chart_source"] == "bars"
    view = sv.load_view(folder)
    assert view["chart_source"] == "bars" and len(view["candles"]) == len(bars)  # riwayat sepanjang sesi
    assert [c["equity"] for c in view["candles"]] == [b["equity"] for b in bars]


@pytest.mark.parametrize("minutes", [2, 3, 7, 12])
def test_any_other_timeframe_is_grouped_from_base_candles_on_utc_boundaries(folder, minutes):
    base, bars = lines_of(folder / "base.jsonl"), lines_of(folder / "bars.jsonl")
    width = minutes * MINUTE
    view = sv.load_view(folder, chart_minutes=minutes, max_bars=5000)
    assert view["chart_source"] == "base"
    groups = {}
    for b in base:
        groups.setdefault(b["open_time"] // width * width, []).append(b)
    order = sorted(groups)
    whole = [start for start in order if len(groups[start]) == minutes]
    assert [c["open_time"] for c in view["candles"]] == whole
    for candle in view["candles"][:: max(len(whole) // 25, 1)]:
        members = groups[candle["open_time"]]
        assert candle["open"] == members[0]["open"] and candle["close"] == members[-1]["close"]
        assert candle["high"] == max(b["high"] for b in members) and candle["low"] == min(b["low"] for b in members)
        assert candle["volume"] == pytest.approx(sum(b["volume"] for b in members))
        assert candle["taker_buy_base"] == pytest.approx(sum(b["taker_buy_base"] for b in members))
        recorded = members[-1]["equity"]  # pemanasan tidak punya catatan: pakai candle strategi terakhir
        tangga = expected_equity(bars, candle["open_time"] + width)
        assert candle["equity"] == (tangga if recorded is None else recorded)
    # Kelompok terakhir yang belum penuh menjadi candle berjalan; kelompok lain yang tidak penuh dibuang.
    last = order[-1]
    broken = [start for start in order[:-1] if len(groups[start]) != minutes]
    if len(groups[last]) == minutes:
        assert view["forming"] is None
    else:
        assert view["forming"]["open_time"] == last and view["forming"]["close"] == base[-1]["close"]
        assert view["forming"]["equity"] == base[-1]["equity"] and base[-1]["equity"] is not None
    assert view["dropped_candles"] == len(broken)
    note = f"{len(broken)} candle chart dibuang karena candle dasar di dalamnya tidak lengkap."
    assert view["chart_note"] == (note if broken else "")
    assert all(m["time_ms"] % width == 0 for m in view["markers"])


def test_running_candle_of_a_base_timeframe_uses_the_running_base_candle(folder):
    base = lines_of(folder / "base.jsonl")
    last = base[-1]["open_time"]  # menit 699; menit 700 sedang berjalan
    minute = {"open_time": last + MINUTE, "open": 5.0, "high": 9e7, "low": 1.0, "close": 7.0, "volume": 2.0}
    minute["taker_buy_base"] = 1.5
    # `forming` (candle strategi berjalan) sengaja diisi angka lain: timeframe ini tidak boleh memakainya.
    wrong = {"open_time": last + MINUTE, "open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5, "volume": 99.0}
    set_live(folder, running=True, forming=wrong, forming_base=minute, price=7.0, equity_mark=4321.0)

    view = sv.load_view(folder, chart_minutes=1, max_bars=20)
    assert view["forming"] == {**minute, "equity": 4321.0} and view["chart_note"] == ""
    assert view["candles"][-1]["open_time"] == last
    rows = sv.chart_rows(view)
    assert rows[-1]["time"] == (last + MINUTE) // 1000 and rows[-1]["delta"] == pytest.approx(1.0)

    # 3 menit: menit 699 sudah tutup (kelompok 699..701), digabung dengan menit 700 yang berjalan.
    view = sv.load_view(folder, chart_minutes=3)
    start = (last + MINUTE) // (3 * MINUTE) * (3 * MINUTE)
    assert start == last
    assert view["forming"] == {
        "open_time": start,
        "open": base[-1]["open"],
        "high": 9e7,
        "low": 1.0,
        "close": 7.0,
        "volume": pytest.approx(base[-1]["volume"] + 2.0),
        "taker_buy_base": pytest.approx(base[-1]["taker_buy_base"] + 1.5),
        "equity": 4321.0,
    }

    # Candle dasar berjalan yang basi (menit yang sudah tutup) diabaikan, sama seperti candle strategi.
    set_live(folder, forming_base={**minute, "open_time": last})
    view = sv.load_view(folder, chart_minutes=1, max_bars=20)
    assert view["forming"] is None and view["candles"][-1]["open_time"] == last


def test_old_engine_without_the_running_base_candle_is_explained(folder):
    live = set_live(folder, running=True)
    assert live["forming_base"] is None
    assert sv.load_view(folder, chart_minutes=1)["chart_note"] == ""  # kunci ada, isinya kosong: bukan kode lama
    del live["forming_base"]
    (folder / "live.json").write_text(json.dumps(live), encoding="utf-8")
    note = sv.load_view(folder, chart_minutes=1)["chart_note"]
    assert note.startswith("Proses sesi masih memakai kode lama") and "--resume" in note and "demo baru" in note
    # Digabung dengan catatan candle dibuang; timeframe dari candle strategi tidak terpengaruh.
    both = sv.load_view(folder, chart_minutes=7, max_bars=5000)["chart_note"]
    assert both.startswith("1 candle chart dibuang karena candle dasar") and both.endswith("demo baru).")
    assert "kode lama" not in sv.load_view(folder, chart_minutes=15)["chart_note"]
    # Sesi yang sudah berhenti tidak perlu catatan itu.
    live["running"] = False
    (folder / "live.json").write_text(json.dumps(live), encoding="utf-8")
    assert sv.load_view(folder, chart_minutes=1)["chart_note"] == ""
    (folder / "live.json").unlink()
    assert sv.load_view(folder, chart_minutes=1)["chart_note"] == ""


def test_running_candle_without_a_live_minute_never_takes_equity_from_a_later_strategy_candle(folder):
    # base.jsonl tertinggal (gagal ditulis) di menit 692, padahal candle strategi 690 (tutup menit 695) sudah
    # tercatat. Candle chart 7 menit yang berjalan (mulai menit 686) belum sampai menit 695: ekuitasnya harus
    # catatan sampai candle dasar terakhir yang ada (menit 692 tutup di 693 -> candle strategi 685), bukan
    # catatan candle strategi yang tutup setelahnya.
    path = folder / "base.jsonl"
    base, bars = without_equity(folder), lines_of(folder / "bars.jsonl")
    cut = T0 + 692 * MINUTE
    path.write_text("".join(json.dumps(b) + "\n" for b in base if b["open_time"] <= cut), encoding="utf-8")
    view = sv.load_view(folder, chart_minutes=7)
    seven = 7 * MINUTE
    assert (
        view["forming"]["open_time"] == cut // seven * seven and view["forming"]["close"] == base[692 + 1400]["close"]
    )
    by_open = {b["open_time"]: b["equity"] for b in bars}
    assert view["forming"]["equity"] == by_open[T0 + 685 * MINUTE]
    assert by_open[T0 + 690 * MINUTE] != by_open[T0 + 685 * MINUTE]  # tes ini memang membedakan keduanya
    # 12 menit: candle berjalan (menit 684..695) BERAKHIR setelah candle strategi 690 tutup, tetapi candle dasar
    # terakhir yang ada baru sampai menit 693. Ekuitasnya tetap catatan candle strategi 685.
    twelve = sv.load_view(folder, chart_minutes=12)
    assert twelve["forming"]["open_time"] == cut // (12 * MINUTE) * (12 * MINUTE)
    assert twelve["forming"]["open_time"] + 12 * MINUTE >= T0 + 695 * MINUTE
    assert twelve["forming"]["equity"] == by_open[T0 + 685 * MINUTE]
    # Sama untuk 1 menit: candle terakhir = menit 692.
    one = sv.load_view(folder, chart_minutes=1, max_bars=10)
    assert one["candles"][-1]["open_time"] == cut and one["candles"][-1]["equity"] == by_open[T0 + 685 * MINUTE]


def test_a_missing_base_candle_drops_only_its_chart_candle(folder):
    path = folder / "base.jsonl"
    base = lines_of(path)
    gone = base[-10]["open_time"]  # menit 690
    path.write_text("".join(json.dumps(b) + "\n" for b in base if b["open_time"] != gone), encoding="utf-8")
    view = sv.load_view(folder, chart_minutes=3, max_bars=30)
    times = [c["open_time"] for c in view["candles"]]
    hole = gone // (3 * MINUTE) * (3 * MINUTE)
    assert hole not in times and hole - 3 * MINUTE in times and hole + 3 * MINUTE in times
    assert view["dropped_candles"] == 1
    assert view["chart_note"] == "1 candle chart dibuang karena candle dasar di dalamnya tidak lengkap."
    # Di timeframe 1 menit tidak ada yang dibuang: menit itu memang tidak ada.
    one = sv.load_view(folder, chart_minutes=1, max_bars=30)
    assert one["dropped_candles"] == 0 and gone not in [c["open_time"] for c in one["candles"]]


def test_repeated_and_broken_base_rows_do_not_reach_the_chart(folder):
    path = folder / "base.jsonl"
    base = lines_of(path)
    again = {**base[-3], "close": base[-3]["high"]}  # menit yang diproses ulang: tulisan terakhir yang dipakai
    broken = {**base[-2], "high": base[-2]["low"] - 1}  # high di bawah low: dibuang
    text = path.read_text(encoding="utf-8") + json.dumps(again) + "\n" + json.dumps(broken) + "\n"
    path.write_text(text, encoding="utf-8")
    view = sv.load_view(folder, chart_minutes=1, max_bars=10)
    times = [c["open_time"] for c in view["candles"]]
    assert times == sorted(set(times)) and times[-3:] == [b["open_time"] for b in base[-3:]]
    assert view["candles"][-3]["close"] == base[-3]["high"] and view["candles"][-2]["high"] == base[-2]["high"]


def test_profiles_follow_a_base_timeframe_chart(folder):
    view = sv.load_view(folder, chart_minutes=1, max_bars=5000, profile_ticks=100)
    times = [c["open_time"] for c in view["candles"]]
    assert [d["day_ms"] for d in view["profiles"]] == sorted({t // DAY * DAY for t in times})
    for day in view["profiles"]:
        inside = [t for t in times if day["day_ms"] <= t < day["end_ms"]]
        assert (day["from_ms"], day["to_ms"]) == (inside[0], inside[-1])
    # Profil sama dengan yang tampil di timeframe sesi: sumbernya candle dasar yang sama.
    coarse = sv.load_view(folder, profile_ticks=100)["profiles"]
    assert view["profiles"][-1]["vp"] == coarse[-1]["vp"] and view["profiles"][-1]["tpo"] == coarse[-1]["tpo"]


def test_empty_base_file_gives_an_empty_base_chart(folder):
    (folder / "base.jsonl").write_text("", encoding="utf-8")
    view = sv.load_view(folder, chart_minutes=1)
    assert view["has_base"] is True and view["candles"] == [] and view["forming"] is None
    assert view["markers"] == [] and sv.chart_rows(view) == []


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
    assert len(calls) == 3  # bars, trades, journal; candle dasar tidak dibaca bila tidak dipakai
    sv.load_view(folder, chart_minutes=15)
    assert len(calls) == 3
    with (folder / "trades.jsonl").open("a", encoding="utf-8") as handle:
        handle.write("\n")
    sv.load_view(folder)
    assert len(calls) == 4
    # Timeframe dari candle dasar: base.jsonl dibaca sekali, lalu dipakai ulang selama filenya tidak berubah.
    sv.load_view(folder, chart_minutes=1)
    assert len(calls) == 5
    sv.load_view(folder, chart_minutes=3, profile_ticks=100)
    assert len(calls) == 5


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


# ---------------------------------------------------------------------- flow.jsonl (Footprint)
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import trade_flow  # noqa: E402


@pytest.fixture(autouse=True)
def _fresh_flow_cache():
    trade_flow.clear_cache()
    yield
    trade_flow.clear_cache()


def flow_line(k, buy=1.0, sell=0.5, *, prices=(100,), last_id=None, partial=False):
    """Satu baris flow.jsonl untuk menit ke-k dari T0 (teks dengan baris baru)."""
    row = {
        "open_time": T0 + k * MINUTE,
        "step": 1,
        "prices": list(prices),
        "buy": [buy] * len(prices),
        "sell": [sell] * len(prices),
        "trades": 2,
        "first_id": k,
        "last_id": k if last_id is None else last_id,
        "partial": partial,
    }
    return json.dumps(row) + "\n"


def write_flow(path, *lines, mode="w"):
    with path.open(mode, encoding="utf-8") as handle:
        handle.write("".join(lines))


def bump(path, seconds=1):
    """Majukan mtime supaya perubahan dengan ukuran sama tetap terlihat."""
    info = path.stat()
    os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns + seconds * 1_000_000_000))


def counting(monkeypatch):
    seen = []
    real = sv.clean_minute

    def spy(row):
        seen.append(row.get("open_time"))
        return real(row)

    monkeypatch.setattr(sv, "clean_minute", spy)
    return seen


def test_flow_rows_missing_file(tmp_path):
    path = tmp_path / "flow.jsonl"
    assert sv._flow_rows(path) is None
    write_flow(path, flow_line(0))
    assert len(sv._flow_rows(path)) == 1
    path.unlink()
    assert sv._flow_rows(path) is None and str(path) not in sv._TAILS


def test_flow_rows_parse_only_new_bytes_and_return_the_same_list_when_unchanged(tmp_path, monkeypatch):
    path = tmp_path / "flow.jsonl"
    seen = counting(monkeypatch)
    write_flow(path, flow_line(0), flow_line(1))
    first = sv._flow_rows(path)
    assert [r["open_time"] for r in first] == [T0, T0 + MINUTE] and seen == [T0, T0 + MINUTE]
    assert sv._flow_rows(path) is first and len(seen) == 2  # tidak berubah: objek yang sama, tidak diurai
    write_flow(path, flow_line(2), mode="a")
    bump(path)
    rows = sv._flow_rows(path)
    assert [r["open_time"] for r in rows] == [T0 + k * MINUTE for k in range(3)]
    assert seen == [T0, T0 + MINUTE, T0 + 2 * MINUTE]  # hanya baris baru yang diurai
    assert rows[0] is first[0]


def test_flow_rows_leave_an_unfinished_last_line_for_later(tmp_path, monkeypatch):
    path = tmp_path / "flow.jsonl"
    seen = counting(monkeypatch)
    whole = flow_line(1)
    write_flow(path, flow_line(0), whole[:25])  # baris kedua baru separuh tertulis
    assert [r["open_time"] for r in sv._flow_rows(path)] == [T0]
    write_flow(path, whole[25:], mode="a")
    rows = sv._flow_rows(path)
    assert [r["open_time"] for r in rows] == [T0, T0 + MINUTE]
    assert seen == [T0, T0 + MINUTE]  # baris kedua diurai sekali, setelah utuh
    write_flow(path, flow_line(2)[:-1], mode="a")  # tanpa baris baru di akhir
    assert len(sv._flow_rows(path)) == 2


def test_flow_rows_read_again_when_the_file_shrinks_or_is_replaced(tmp_path):
    path = tmp_path / "flow.jsonl"
    write_flow(path, flow_line(0), flow_line(1), flow_line(2))
    assert len(sv._flow_rows(path)) == 3
    write_flow(path, flow_line(5))  # lebih kecil: dibaca ulang dari awal
    assert [r["open_time"] for r in sv._flow_rows(path)] == [T0 + 5 * MINUTE]

    other = tmp_path / "baru.jsonl"
    write_flow(other, flow_line(7), flow_line(8), flow_line(9))  # lebih besar dan file lain
    os.replace(other, path)
    assert [r["open_time"] for r in sv._flow_rows(path)] == [T0 + k * MINUTE for k in (7, 8, 9)]


def test_flow_rows_last_written_row_of_a_minute_wins_and_bad_lines_are_skipped(tmp_path):
    path = tmp_path / "flow.jsonl"
    write_flow(path, flow_line(0), flow_line(2), "rusak\n", "[1]\n", "\n", '{"open_time": "x"}\n')
    assert [r["open_time"] for r in sv._flow_rows(path)] == [T0, T0 + 2 * MINUTE]
    write_flow(path, flow_line(1, buy=7.0), flow_line(2, buy=9.0), mode="a")
    bump(path)
    rows = sv._flow_rows(path)
    assert [r["open_time"] for r in rows] == [T0, T0 + MINUTE, T0 + 2 * MINUTE]
    assert rows[1]["buy"] == [7.0] and rows[2]["buy"] == [9.0]


def test_flow_rows_read_only_the_tail_of_a_big_file_and_keep_a_bounded_number_of_minutes(tmp_path, monkeypatch):
    path = tmp_path / "flow.jsonl"
    lines = [flow_line(k) for k in range(50)]
    write_flow(path, *lines)
    size = len(lines[-1].encode())  # 10 baris terakhir sama panjang
    monkeypatch.setattr(sv, "FLOW_TAIL_BYTES", size * 10 + 5)  # ekor memotong satu baris di depannya
    rows = sv._flow_rows(path)
    assert [r["open_time"] for r in rows] == [T0 + k * MINUTE for k in range(40, 50)]

    sv.clear_cache()
    assert sv._TAILS == {}
    monkeypatch.setattr(sv, "FLOW_TAIL_BYTES", 10**9)
    monkeypatch.setattr(sv, "FLOW_KEEP_MINUTES", 7)
    assert [r["open_time"] for r in sv._flow_rows(path)] == [T0 + k * MINUTE for k in range(43, 50)]
    write_flow(path, flow_line(50), mode="a")
    assert [r["open_time"] for r in sv._flow_rows(path)] == [T0 + k * MINUTE for k in range(44, 51)]


def test_flow_rows_keep_the_last_reading_when_the_file_cannot_be_opened(tmp_path, monkeypatch):
    path = tmp_path / "flow.jsonl"
    write_flow(path, flow_line(0))
    first = sv._flow_rows(path)
    write_flow(path, flow_line(1), mode="a")
    real = type(path).open

    def refuse(self, *args, **kwargs):
        if self == path:
            raise PermissionError("terkunci")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(type(path), "open", refuse)
    assert sv._flow_rows(path) is first
    sv.clear_cache()
    assert sv._flow_rows(path) is None  # belum pernah terbaca: dianggap tidak ada
    monkeypatch.undo()
    assert len(sv._flow_rows(path)) == 2


def footprint_view(folder, ticks=100, **kwargs):
    return sv.load_view(folder, footprint_ticks=ticks, **kwargs)


def test_footprints_are_off_unless_asked_for(folder):
    view = sv.load_view(folder)
    assert view["footprints"] == [] and view["footprint_note"] == "" and view["footprint_error"] == ""


def test_footprints_of_a_demo_session_cover_its_live_candles(folder):
    base = {r["open_time"]: r for r in lines_of(folder / "base.jsonl")}
    view = footprint_view(folder)
    prints = view["footprints"]
    times = [c["open_time"] for c in view["candles"]]
    assert prints and view["footprint_error"] == ""
    assert {p["open_time"] for p in prints} <= set(times)
    assert prints[0]["open_time"] == T0 + 100 * MINUTE  # candle live pertama; candle pemanasan tanpa transaksi
    assert prints[0]["partial"] is True  # stream baru tersambung di tengah menit pertama
    assert view["footprint_note"].startswith(f"Footprint terisi di {len(prints)} dari ")
    assert "ditandai 'sebagian'" in view["footprint_note"]
    for item in prints[1:-1]:
        volume = sum(base[item["open_time"] + k * MINUTE]["volume"] for k in range(5))
        taker = sum(base[item["open_time"] + k * MINUTE]["taker_buy_base"] for k in range(5))
        assert item["partial"] is False and item["coverage"] == pytest.approx(1.0, abs=1e-4)
        assert item["buy_total"] + item["sell_total"] == pytest.approx(volume, abs=1e-4)
        assert item["buy_total"] == pytest.approx(taker, abs=1e-4)
        assert item["row_size"] == 10 and item["minutes"] == 5


def test_footprints_follow_ticks_and_ratio(folder):
    fine = footprint_view(folder, 100)["footprints"]
    coarse = footprint_view(folder, 1000)["footprints"]
    assert [p["open_time"] for p in fine] == [p["open_time"] for p in coarse]
    assert coarse[-1]["row_size"] == 100 and all(p % 100 == 0 for p in coarse[-1]["prices"])
    assert coarse[-1]["buy_total"] == pytest.approx(fine[-1]["buy_total"], abs=1e-5)
    loose = footprint_view(folder, 100, footprint_ratio=1.0)["footprints"]
    assert sum(len(p["buy_marks"]) for p in loose) >= sum(len(p["buy_marks"]) for p in fine)


@pytest.mark.parametrize(
    ("ticks", "ratio", "needle"),
    [(5, 3.0, "terlalu kecil untuk BTCUSDT"), (0, 3.0, "minimal 1"), (10, 0.5, "Perbandingan imbalance")],
)
def test_bad_footprint_settings_give_a_message_not_an_exception(folder, ticks, ratio, needle):
    view = footprint_view(folder, ticks, footprint_ratio=ratio)
    assert view["footprints"] == [] and needle in view["footprint_error"] and view["footprint_note"] == ""
    assert view["candles"]  # sisa tampilan tetap ada


def test_a_candle_with_too_many_rows_is_skipped_and_the_others_stay(folder):
    before = footprint_view(folder, 100)["footprints"]
    wide = flow_line(100, prices=(90_000, 90_000 + 10 * trade_flow.MAX_ROWS_PER_CANDLE))  # menggantikan menit 100
    write_flow(folder / "flow.jsonl", wide, mode="a")
    view = footprint_view(folder, 100)
    times = [item["open_time"] for item in view["footprints"]]
    assert view["footprint_error"] == ""
    assert T0 + 100 * MINUTE not in times and times == [item["open_time"] for item in before[1:]]
    assert view["footprint_note"].startswith(
        f"1 candle dilewati karena menjadi lebih dari {trade_flow.MAX_ROWS_PER_CANDLE} baris harga"
    )
    assert "Footprint terisi di " in view["footprint_note"]


def test_all_candles_with_too_many_rows_give_a_message(folder):
    wide = flow_line(100, prices=(90_000, 90_000 + 10 * trade_flow.MAX_ROWS_PER_CANDLE))
    write_flow(folder / "flow.jsonl", wide, flow_line(105, prices=(80_000, 80_000 + 10 * 500)))
    view = footprint_view(folder, 100)
    assert view["footprints"] == [] and view["footprint_note"] == ""
    assert view["footprint_error"].startswith("Baris footprint terlalu kecil: 2 candle menjadi lebih dari ")
    assert "Perbesar tick per baris footprint" in view["footprint_error"]
    assert view["candles"]


def test_session_without_flow_file_explains_why(folder):
    (folder / "flow.jsonl").unlink()
    view = footprint_view(folder)
    assert view["footprints"] == [] and view["footprint_note"] == sv.NO_FLOW_NOTE
    assert view["footprint_error"] == ""
    (folder / "flow.jsonl").write_text("", encoding="utf-8")
    assert footprint_view(folder)["footprint_note"] == "Belum ada candle di chart yang punya transaksi tersimpan."


def _next_minute(folder):
    return max(r["open_time"] for r in lines_of(folder / "base.jsonl")) + MINUTE


def _running_minute(open_time, price=90_000.0, volume=2.0):
    return {
        "open_time": open_time,
        "open": price,
        "high": price + 5,
        "low": price - 5,
        "close": price,
        "volume": volume,
        "taker_buy_base": 1.5,
    }


def test_forming_flow_from_the_heartbeat_fills_the_running_candle(folder):
    start = _next_minute(folder)
    status = {"connected": True, "error": "", "late": 0}
    forming_flow = json.loads(flow_line(0, buy=1.5, sell=0.3, prices=(90_001,)))
    forming_flow["open_time"] = start
    set_live(folder, running=True, forming_base=_running_minute(start), flow=status, forming_flow=forming_flow)
    view = footprint_view(folder, chart_minutes=1)
    assert view["forming"]["open_time"] == start
    last = view["footprints"][-1]
    assert last["open_time"] == start and last["buy_total"] == 1.5 and last["sell_total"] == 0.3
    assert last["coverage"] == 0.9 and last["partial"] is False  # candle berjalan: batas 0,9
    assert "tidak tersambung" not in view["footprint_note"] and "berhenti" not in view["footprint_note"]


def test_forming_flow_of_a_minute_already_in_the_file_is_not_counted_twice(folder):
    rows = lines_of(folder / "flow.jsonl")
    before = footprint_view(folder)["footprints"][-1]
    sv.clear_cache()
    trade_flow.clear_cache()
    set_live(folder, running=True, forming_flow=rows[-1], flow={"connected": True, "error": ""})
    after = footprint_view(folder)["footprints"][-1]
    assert after["buy_total"] == before["buy_total"] and after["sell_total"] == before["sell_total"]
    set_live(folder, forming_flow={"open_time": "rusak"})
    assert footprint_view(folder)["footprints"][-1]["buy_total"] == before["buy_total"]


@pytest.mark.parametrize(
    ("live", "needle"),
    [
        (
            {"running": True, "flow": {"connected": False, "error": "StreamBlockedError: HTTP 451"}},
            "Stream transaksi berhenti (StreamBlockedError: HTTP 451)",
        ),
        ({"running": True, "flow": {"connected": False, "error": ""}}, "Stream transaksi sedang tidak tersambung."),
        ({"running": True, "flow": None}, "Proses sesi berjalan tanpa stream transaksi"),
        ({"running": False, "flow": {"connected": False, "error": "x"}}, None),
    ],
)
def test_footprint_note_reports_the_trade_stream_status(folder, live, needle):
    set_live(folder, **live)
    note = footprint_view(folder)["footprint_note"]
    assert note.startswith("Footprint terisi di ")
    if needle is None:
        assert "Stream transaksi" not in note and "Proses sesi" not in note
    else:
        assert needle in note


def test_chart_footprints_and_footprint_marks(folder):
    view = footprint_view(folder, chart_minutes=1)
    items = sv.chart_footprints(view)
    assert len(items) == len(view["footprints"])
    first, source = items[0], view["footprints"][0]
    assert first["time"] == source["open_time"] // 1000
    assert set(first) == {"time", *sv._FOOTPRINT_KEYS}
    assert first["buy"] == source["buy"] and first["coverage"] == source["coverage"]
    assert sv.chart_footprints({"footprints": []}) == []
    assert not hasattr(sv, "footprint_key")
    marks = sv.footprint_marks(view)
    assert list(marks) == [item["time"] for item in items]
    assert sv.footprint_marks(footprint_view(folder, chart_minutes=1)) == marks  # isi sama, sidik sama
    assert sv.footprint_marks({"footprints": []}) == {}

    # Belum ada yang terkirim: semuanya baru. Tidak ada perubahan: kosong.
    assert sv.footprint_changes(view, {}, marks) == (items, [])
    assert sv.footprint_changes(view, marks, marks) == ([], [])

    start = _next_minute(folder)
    extra = json.loads(flow_line(0, buy=4.0))
    extra["open_time"] = start
    set_live(folder, running=True, forming_base=_running_minute(start), forming_flow=extra)
    grown = footprint_view(folder, chart_minutes=1)
    now = sv.footprint_marks(grown)
    changed, removed = sv.footprint_changes(grown, marks, now)
    assert [row["time"] for row in changed] == [start // 1000]
    # Candle berjalan menggeser jendela MAX_CANDLES: footprint tertua keluar dan masuk daftar hapus.
    assert len(items) == trade_flow.MAX_CANDLES and removed == [items[0]["time"]]


def test_footprint_changes_catch_an_old_candle_whose_content_changed(folder):
    view = footprint_view(folder, chart_minutes=1)
    sent = sv.footprint_marks(view)
    rows = lines_of(folder / "flow.jsonl")
    old = rows[len(rows) // 2]  # candle lama di tengah chart
    smaller = {**old, "buy": [value * 0.5 for value in old["buy"]], "partial": False}
    write_flow(folder / "flow.jsonl", json.dumps(smaller) + "\n", mode="a")
    again = footprint_view(folder, chart_minutes=1)
    marks = sv.footprint_marks(again)
    changed, removed = sv.footprint_changes(again, sent, marks)
    assert [row["time"] for row in changed] == [old["open_time"] // 1000] and removed == []
    assert changed[0]["coverage"] < 1.0


def _drawn(**overrides):
    item = {key: 0 for key in sv._FOOTPRINT_KEYS}
    item.update(
        open_time=T0,
        row_size=10,
        prices=[100, 110],
        buy=[1.0, 2.0],
        sell=[0.5, 0.0],
        buy_marks=[1],
        sell_marks=[],
        poc=110,
        coverage=1.0,
        partial=False,
    )
    item.update(overrides)
    return item


def test_footprint_changes_with_only_the_coverage_changed_and_a_removed_footprint():
    before = {"footprints": [_drawn(), _drawn(open_time=T0 + MINUTE)]}
    sent = sv.footprint_marks(before)
    after = {"footprints": [_drawn(coverage=0.9091)]}
    marks = sv.footprint_marks(after)
    changed, removed = sv.footprint_changes(after, sent, marks)
    assert [row["time"] for row in changed] == [T0 // 1000] and changed[0]["coverage"] == 0.9091
    assert removed == [(T0 + MINUTE) // 1000]


@pytest.mark.parametrize(
    "overrides",
    [
        {"row_size": 20},
        {"prices": [90, 100]},
        {"buy": [1.0, 2.5]},
        {"sell": [0.5, 0.1]},
        {"buy_marks": []},
        {"sell_marks": [0]},
        {"poc": 100},
        {"coverage": 0.99},
        {"coverage": None},
        {"partial": True},
    ],
)
def test_footprint_marks_follow_what_is_drawn(overrides):
    assert sv.footprint_marks({"footprints": [_drawn(**overrides)]}) != sv.footprint_marks({"footprints": [_drawn()]})


def test_footprint_changes_list_removed_times_sorted():
    sent = {300: 1, 100: 2, 200: 3}
    assert sv.footprint_changes({"footprints": []}, sent, {}) == ([], [100, 200, 300])


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("7", 7),
        ("007", 7),
        (" 42 ", 42),
        ("0", 0),
        ("999999999", 999_999_999),
        ("0000000000123", 123),
        ("", None),
        ("   ", None),
        ("²", None),
        ("1²", None),
        ("١٢", None),
        ("1.5", None),
        ("-1", None),
        ("+1", None),
        ("1e3", None),
        ("1_000", None),
        ("1000000000", None),
        ("9" * 5000, None),
    ],
)
def test_whole_number(text, number):
    assert sv.whole_number(text) == number


def test_whole_number_max_digits():
    assert sv.whole_number("12345", max_digits=4) is None
    assert sv.whole_number("1234", max_digits=4) == 1234


def test_signature_changes_when_the_flow_file_changes(folder):
    before = sv.signature(folder)
    write_flow(folder / "flow.jsonl", "\n", mode="a")
    assert sv.signature(folder) != before


def test_flow_journal_rows_are_described(folder):
    extra = [
        {"type": "flow_connected", "time_ms": T0, "url": "wss://x"},
        {"type": "flow_reconnect", "time_ms": T0, "reason": "putus"},
        {"type": "flow_backfill", "time_ms": T0, "count": 12, "complete": True},
        {"type": "flow_backfill", "time_ms": T0, "count": 3, "complete": False},
        {"type": "flow_gap", "time_ms": T0, "start_ms": T0, "end_ms": T0 + 61_500},
        {"type": "flow_stopped", "time_ms": T0, "error": "StreamError: habis"},
    ]
    with (folder / "journal.jsonl").open("a", encoding="utf-8") as handle:
        handle.writelines(json.dumps(item) + "\n" for item in extra)
    texts = [r["text"] for r in sv.load_view(folder)["journal_rows"][: len(extra)]][::-1]
    assert texts == [
        "Stream transaksi (Footprint) tersambung.",
        "Stream transaksi (Footprint) putus, menyambung ulang (putus).",
        "Transaksi yang terlewat ditambal dari REST: 12 transaksi, lengkap.",
        "Transaksi yang terlewat ditambal dari REST: 3 transaksi, TIDAK lengkap.",
        f"Footprint berlubang: transaksi dari {sv.wita(T0, seconds=True)} sampai {sv.wita(T0 + 61_500, seconds=True)} "
        "WITA tidak didapat. Candle di rentang itu ditandai sebagian.",
        "Stream transaksi (Footprint) berhenti: StreamError: habis. Sesi tetap jalan.",
    ]


def test_diagonal_imbalance_moved_but_both_names_are_the_same_function():
    from numora_quant._quant_core_calculation._1_data_n_research.features.footprint import diagonal_imbalance
    from numora_quant._quant_core_visual._1_data_n_research.figures import tpo_figures

    assert tpo_figures.diagonal_imbalance is diagonal_imbalance
    assert trade_flow.diagonal_imbalance is diagonal_imbalance


# ---------------------------------------------------------------------- putaran perbaikan: flow.jsonl dan footprint
def test_flow_rows_see_a_same_size_rewrite_in_place(tmp_path):
    path = tmp_path / "flow.jsonl"
    write_flow(path, flow_line(0, prices=(100,)))
    assert sv._flow_rows(path)[0]["prices"] == [100]
    info = path.stat()
    write_flow(path, flow_line(0, prices=(123,)))  # ukuran sama, inode sama
    os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))  # cap file pun sama
    assert path.stat().st_size == info.st_size and path.stat().st_ino == info.st_ino
    assert [row["prices"] for row in sv._flow_rows(path)] == [[123]]


def test_flow_rows_see_a_bigger_rewrite_on_the_same_inode(tmp_path):
    path = tmp_path / "flow.jsonl"
    write_flow(path, flow_line(0), flow_line(1))
    assert len(sv._flow_rows(path)) == 2
    inode = path.stat().st_ino
    write_flow(path, flow_line(5), flow_line(6), flow_line(7))
    assert path.stat().st_ino == inode
    assert [row["open_time"] for row in sv._flow_rows(path)] == [T0 + k * MINUTE for k in (5, 6, 7)]


def test_flow_rows_read_again_when_a_bigger_file_replaces_the_old_one_with_the_same_ending(tmp_path):
    path = tmp_path / "flow.jsonl"
    write_flow(path, *[flow_line(k) for k in range(6)])
    assert sv._flow_rows(path)[0]["prices"] == [100]
    inode = path.stat().st_ino
    other = tmp_path / "baru.jsonl"  # menit 0 lain, menit 1 sampai 5 sama persis (penjaga cocok), tambah menit 6
    write_flow(other, flow_line(0, prices=(123,)), *[flow_line(k) for k in range(1, 7)])
    os.replace(other, path)
    assert path.stat().st_ino != inode
    rows = sv._flow_rows(path)
    assert len(rows) == 7 and rows[0]["prices"] == [123]  # file lain: dibaca dari awal, bukan disambung


def test_flow_rows_read_again_when_the_file_changes_without_growing(tmp_path):
    path = tmp_path / "flow.jsonl"
    write_flow(path, *[flow_line(k) for k in range(6)])
    assert sv._flow_rows(path)[0]["prices"] == [100]
    size = path.stat().st_size
    with path.open("r+b") as handle:  # menit 0 ditulis ulang di tempat, jauh di depan byte penjaga
        handle.write(flow_line(0, prices=(123,)).encode())
    bump(path)
    assert path.stat().st_size == size
    assert sv._flow_rows(path)[0]["prices"] == [123]


def test_flow_rows_never_parse_the_cut_first_line_of_the_tail(tmp_path, monkeypatch):
    path = tmp_path / "flow.jsonl"
    glued = "x" * 40 + flow_line(0)  # baris rusak yang ekornya kebetulan berupa ringkasan menit yang sah
    rest = "".join(flow_line(k) for k in range(1, 4))
    write_flow(path, glued, rest)
    monkeypatch.setattr(sv, "FLOW_TAIL_BYTES", len(flow_line(0).encode()) + len(rest.encode()) - 1)
    assert [row["open_time"] for row in sv._flow_rows(path)] == [T0 + k * MINUTE for k in (1, 2, 3)]


def test_flow_rows_tail_cut_exactly_at_a_line_start_keeps_that_line(tmp_path, monkeypatch):
    path = tmp_path / "flow.jsonl"
    lines = [flow_line(k) for k in range(50)]
    write_flow(path, *lines)
    size = len(lines[-1].encode())
    assert all(len(line.encode()) == size for line in lines[-11:])
    monkeypatch.setattr(sv, "FLOW_TAIL_BYTES", size * 10)  # ekor mulai tepat di awal baris ke-40
    assert [row["open_time"] for row in sv._flow_rows(path)] == [T0 + k * MINUTE for k in range(40, 50)]


def test_flow_rows_remember_a_bounded_number_of_files(tmp_path):
    paths = [tmp_path / f"s{k}" / "flow.jsonl" for k in range(sv._TAILS_MAX + 3)]
    for path in paths:
        path.parent.mkdir()
        write_flow(path, flow_line(0))
        assert len(sv._flow_rows(path)) == 1
    assert len(sv._TAILS) == sv._TAILS_MAX
    assert list(sv._TAILS) == [str(path) for path in paths[-sv._TAILS_MAX :]]
    assert [row["open_time"] for row in sv._flow_rows(paths[0])] == [T0]  # dilepas tadi: dibaca ulang dari awal
    assert len(sv._TAILS) == sv._TAILS_MAX and list(sv._TAILS)[-1] == str(paths[0])


@pytest.mark.parametrize("junk", ["[" * 100_000 + "]" * 100_000, '{"a":' * 100_000 + "1" + "}" * 100_000])
def test_flow_rows_skip_very_deep_json_lines(tmp_path, junk):
    path = tmp_path / "flow.jsonl"
    write_flow(path, flow_line(0), junk + "\n", flow_line(1))
    assert [row["open_time"] for row in sv._flow_rows(path)] == [T0, T0 + MINUTE]


def test_flow_rows_treat_an_open_row_as_partial(tmp_path):
    path = tmp_path / "flow.jsonl"
    row = json.loads(flow_line(0))
    row["open"] = True
    write_flow(path, json.dumps(row) + "\n")
    assert sv._flow_rows(path)[0]["partial"] is True


def test_running_session_without_flow_file_uses_the_forming_minute(folder):
    (folder / "flow.jsonl").unlink()
    start = _next_minute(folder)
    forming_flow = json.loads(flow_line(0, buy=1.5, sell=0.3, prices=(90_001,)))
    forming_flow["open_time"] = start
    set_live(
        folder,
        running=True,
        forming_base=_running_minute(start),
        flow={"connected": True, "error": "", "late": 0, "unsaved": 0},
        forming_flow=forming_flow,
    )
    view = footprint_view(folder, chart_minutes=1)
    assert view["footprint_note"] != sv.NO_FLOW_NOTE and view["footprint_error"] == ""
    (only,) = view["footprints"]
    assert only["open_time"] == start and only["buy_total"] == 1.5
    assert view["footprint_note"].startswith("Footprint terisi di 1 dari ")
    # Tanpa status `flow` (proses lama) atau proses sudah berhenti: catatan lama tetap dipakai.
    set_live(folder, flow=None)
    assert footprint_view(folder, chart_minutes=1)["footprint_note"] == sv.NO_FLOW_NOTE
    set_live(folder, running=False, flow={"connected": False, "error": ""})
    assert footprint_view(folder, chart_minutes=1)["footprint_note"] == sv.NO_FLOW_NOTE


@pytest.mark.parametrize(("unsaved", "shown"), [(3, True), (0, False), (True, False), ("3", False), (None, False)])
def test_footprint_note_reports_unsaved_minutes(folder, unsaved, shown):
    set_live(folder, running=True, flow={"connected": True, "error": "", "unsaved": unsaved})
    note = footprint_view(folder)["footprint_note"]
    assert ("3 menit ringkasan transaksi gagal ditulis ke flow.jsonl dan tidak punya footprint." in note) is shown
    assert ("gagal ditulis" in note) is shown


@pytest.mark.parametrize(("forming_id", "expected"), [(2, 1000.0), (1, 999.0), (None, 999.0)])
def test_forming_minute_of_the_last_stored_minute_replaces_it_only_when_newer(folder, forming_id, expected):
    start = _next_minute(folder)
    stored = json.loads(flow_line(0, buy=999.0, sell=0.0, prices=(90_001,), last_id=1))
    stored.update(open_time=start, open=True)
    write_flow(folder / "flow.jsonl", json.dumps(stored) + "\n", mode="a")
    forming = {**stored, "buy": [1000.0], "last_id": forming_id}
    forming.pop("open")
    set_live(
        folder,
        running=True,
        forming_base=_running_minute(start, volume=1000.0),
        flow={"connected": True, "error": ""},
        forming_flow=forming,
    )
    last = footprint_view(folder, chart_minutes=1)["footprints"][-1]
    assert last["open_time"] == start and last["buy_total"] == expected


# ---------------------------------------------------------------------- bagian "Order testnet" (M6 bagian 2)
def block(**changes):
    base = {
        "state": "ok",
        "reason": "",
        "held": "0.010",
        "exchange": "0.010",
        "checked_ms": T0,
        "check_error": "",
        "sent": 3,
        "filled": 2,
        "rejected": 1,
        "unknown": 0,
        "skipped": 4,
        "slip_bps_mean": 1.25,
        "delay_ms_mean": 1500.0,
    }
    return {**base, **changes}


def test_exchange_fields_paper_biasa_tidak_menampilkan_bagian_testnet():
    fields = sv.exchange_fields(None)
    assert fields["testnet"] == ""
    assert {key: value for key, value in fields.items() if key != "testnet"} == {
        "exchange_state": "-",
        "exchange_position": "-",
        "exchange_orders": "-",
        "exchange_slip": "-",
        "exchange_stop": "-",
    }
    assert sv.exchange_fields("bukan blok")["testnet"] == ""


def test_exchange_fields_testnet_tanpa_blok_menjelaskan_sebabnya():
    fields = sv.exchange_fields(None, testnet=True)
    assert fields["testnet"] == "1"
    assert "--heartbeat-seconds 0" in fields["exchange_state"] and "orders.jsonl" in fields["exchange_state"]
    assert fields["exchange_position"] == "-" and fields["exchange_orders"] == "-"


def test_exchange_fields_blok_sehat():
    fields = sv.exchange_fields(block())
    assert fields["testnet"] == "1"  # blok exchange saja sudah cukup menandai sesi testnet
    assert fields["exchange_state"].startswith("Aktif")
    assert fields["exchange_position"] == (
        f"Catatan sesi 0,010; akun testnet 0,010 (cocok), dicek {sv.wita(float(T0))}"
    )
    assert fields["exchange_orders"] == "3 dikirim, 2 terisi, 1 ditolak, 0 tidak diketahui, 4 tidak dikirim"
    assert fields["exchange_slip"].startswith("+1,2") and "bps per order; jeda kirim" in fields["exchange_slip"]


def test_exchange_fields_berhenti_membuka_posisi_menampilkan_alasan():
    fields = sv.exchange_fields(block(state="halted", reason="Order tidak jelas nasibnya"))
    assert fields["exchange_state"] == "BERHENTI membuka posisi. Order tidak jelas nasibnya"
    assert sv.exchange_fields(block(state="halted", reason=""))["exchange_state"].endswith("tidak tercatat")


@pytest.mark.parametrize(
    ("held", "venue", "word"),
    [("0", "0.000", "(cocok)"), ("-0.109", "-0.1090", "(cocok)"), ("0.010", "0.011", "(TIDAK COCOK)")],
)
def test_exchange_fields_posisi_dibandingkan_sebagai_desimal_persis(held, venue, word):
    assert word in sv.exchange_fields(block(held=held, exchange=venue))["exchange_position"]


def test_exchange_fields_akun_belum_dicek_dan_pengecekan_gagal():
    unchecked = sv.exchange_fields(block(exchange=None))["exchange_position"]
    assert unchecked == "Catatan sesi 0,010; akun testnet belum dicek"
    failed = sv.exchange_fields(block(check_error="BinanceNetworkError"))["exchange_position"]
    assert failed.endswith("Pengecekan terakhir gagal: bursa tidak bisa dihubungi")
    assert "BinanceNetworkError" not in failed


def test_exchange_fields_biaya_kosong_dan_tanpa_jeda():
    assert sv.exchange_fields(block(slip_bps_mean=None))["exchange_slip"] == "-"
    no_delay = sv.exchange_fields(block(delay_ms_mean=None))["exchange_slip"]
    assert no_delay.endswith("bps per order") and "jeda" not in no_delay


def test_exchange_fields_hitungan_rusak_menjadi_nol():
    fields = sv.exchange_fields(block(sent="x", filled=None, rejected=True))
    assert fields["exchange_orders"].startswith("0 dikirim, 0 terisi")


def test_exchange_fields_sesi_tidak_berjalan_menyebut_keadaan_terakhir():
    ok = sv.exchange_fields(block(), running=False)["exchange_state"]
    assert ok.startswith("Sesi tidak berjalan") and "Keadaan terakhir" in ok and not ok.startswith("Aktif")
    halted = sv.exchange_fields(block(state="halted", reason="KILL"), running=False)["exchange_state"]
    assert halted == "Sesi tidak berjalan. Keadaan terakhir: BERHENTI membuka posisi. KILL"


def test_blok_exchange_dari_live_json_sampai_ke_kartu_akun(folder):
    set_live(folder, running=True, exchange=block())
    view = sv.load_view(folder, now=beat_time(folder) + 1)
    assert view["exchange"]["held"] == "0.010"
    account = sv.display_fields(view)["account"]
    assert account["testnet"] == "1" and account["exchange_state"].startswith("Aktif")
    assert "(cocok)" in account["exchange_position"]


def test_blok_exchange_bukan_dict_diabaikan_dan_sesi_paper_tetap_paper(folder):
    set_live(folder, running=True, exchange="rusak")
    view = sv.load_view(folder, now=beat_time(folder) + 1)
    assert view["exchange"] is None and view["info"]["mode"] == "demo"
    assert sv.display_fields(view)["account"]["testnet"] == ""


def test_mode_testnet_dari_catatan_mulai_menandai_sesi_testnet(folder):
    rows = lines_of(folder / "journal.jsonl")
    for row in rows:
        if row.get("type") == "start":
            row["mode"] = "testnet"
    (folder / "journal.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    live = json.loads((folder / "live.json").read_text(encoding="utf-8"))
    live.pop("exchange", None)
    (folder / "live.json").write_text(json.dumps(live), encoding="utf-8")
    view = sv.load_view(folder, now=beat_time(folder) + 1)
    assert view["info"]["mode"] == "testnet"
    account = sv.display_fields(view)["account"]
    assert account["testnet"] == "1" and "--heartbeat-seconds 0" in account["exchange_state"]


def test_sesi_berhenti_menampilkan_keadaan_terakhir(folder):
    set_live(folder, running=False, exchange=block())
    view = sv.load_view(folder, now=beat_time(folder) + 10_000)
    assert sv.display_fields(view)["account"]["exchange_state"].startswith("Sesi tidak berjalan")


# ---------------------------------------------------------------------- order stop di bursa
def guard(status="NEW", side="SELL", trigger="95.0"):
    return {"client_id": "nq-ab-1-s", "side": side, "trigger": trigger, "status": status}


def stop_text(**changes):
    return sv.exchange_fields(block(**changes))["exchange_stop"]


@pytest.mark.parametrize(("side", "way"), [("SELL", "jual"), ("BUY", "beli")])
def test_exchange_stop_terpasang_menyebut_arah_dan_harga(side, way):
    text = stop_text(use_stop=True, stop=guard(side=side))
    assert text == f"Terpasang: {way} seluruh posisi bila harga menyentuh {sv._amount('95.0')}"


def test_exchange_stop_terpasang_dan_dipastikan_menyebut_waktu_wita():
    text = stop_text(use_stop=True, stop=guard(), stop_checked_ms=T0 + MINUTE)
    assert text.endswith(f", dipastikan {sv.wita(T0 + MINUTE)}")
    assert text.startswith("Terpasang: jual")


def test_exchange_stop_pengecekan_terakhir_gagal_tidak_pasti():
    text = stop_text(use_stop=True, stop=guard(), stop_checked_ms=T0, stop_check_error="bursa tidak bisa ditanya")
    assert text == (
        f"TIDAK PASTI: terpasang: jual seluruh posisi bila harga menyentuh {sv._amount('95.0')} menurut catatan, "
        "tetapi pengecekan terakhir gagal"
    )
    assert "dipastikan" not in text


@pytest.mark.parametrize("status", ["UNKNOWN", "MISMATCH", "TRIGGERING", "TRIGGERED"])
def test_exchange_stop_berstatus_lain_tidak_pasti(status):
    assert stop_text(use_stop=True, stop=guard(status=status)) == (
        f"TIDAK PASTI: order stop berstatus {status}; periksa akun testnet"
    )


@pytest.mark.parametrize("status", [None, ""])
def test_exchange_stop_tanpa_status_tidak_diketahui(status):
    assert stop_text(use_stop=True, stop=guard(status=status)) == (
        "TIDAK PASTI: order stop berstatus tidak diketahui; periksa akun testnet"
    )


def test_exchange_stop_sesi_lama_tanpa_kunci_use_stop():
    assert stop_text() == "Tidak dipakai: sesi ini dibuat sebelum order stop di bursa ada"
    # Sesi lama tidak punya hitungan order stop: akhiran hitungan tidak ditambahkan walau ada angka aneh.
    assert stop_text(stops_placed=2) == "Tidak dipakai: sesi ini dibuat sebelum order stop di bursa ada"


def test_exchange_stop_dimatikan():
    assert stop_text(use_stop=False, stop=None) == (
        "Dimatikan (--no-exchange-stop): posisi testnet tanpa pelindung bila program mati"
    )


def test_exchange_stop_tidak_ada_padahal_posisi_dipegang():
    assert stop_text(use_stop=True, stop=None, held="-0.010") == (
        "TIDAK ADA padahal posisi masih dipegang; periksa akun testnet"
    )


@pytest.mark.parametrize("held", ["0", "0.000", "-0", None])
def test_exchange_stop_tanpa_posisi(held):
    assert stop_text(use_stop=True, stop=None, held=held) == "Tidak ada posisi, jadi tidak ada order stop"


@pytest.mark.parametrize(
    ("placed", "fired", "suffix"),
    [
        (2, 1, ". Sesi jalan ini: 2 dipasang, 1 terpicu"),
        (0, 1, ". Sesi jalan ini: 0 dipasang, 1 terpicu"),
        (3, 0, ". Sesi jalan ini: 3 dipasang, 0 terpicu"),
        (0, 0, ""),
        ("rusak", None, ""),
    ],
)
def test_exchange_stop_hitungan_sesi_jalan_ini(placed, fired, suffix):
    text = stop_text(use_stop=True, stop=None, held="0", stops_placed=placed, stops_fired=fired)
    assert text == "Tidak ada posisi, jadi tidak ada order stop" + suffix


def test_exchange_stop_hitungan_ditambahkan_ke_teks_terpasang():
    text = stop_text(use_stop=True, stop=guard(), stop_checked_ms=T0, stops_placed=1)
    assert text.endswith(f", dipastikan {sv.wita(T0)}. Sesi jalan ini: 1 dipasang, 0 terpicu")


def test_exchange_stop_testnet_tanpa_blok_dan_paper_biasa_kosong():
    assert sv.exchange_fields(None, testnet=True)["exchange_stop"] == "-"
    assert sv.exchange_fields(None)["exchange_stop"] == "-"


def test_exchange_stop_bukan_dict_diperlakukan_tidak_ada():
    assert stop_text(use_stop=True, stop="NEW", held="0.010").startswith("TIDAK ADA padahal posisi")
