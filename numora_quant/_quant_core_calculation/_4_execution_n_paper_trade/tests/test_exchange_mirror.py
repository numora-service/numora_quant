"""`ExchangeMirror`: buku posisi, catatan `orders.jsonl`, dan perilaku saat bursa menolak atau diam.

Bursa tiruan di memori, jam tiruan, tidur tiruan. Tanpa jaringan dan tanpa kunci.
"""

from __future__ import annotations

import dataclasses
import json
import os
import re
from decimal import Decimal

import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io.base import DataSourceError
from numora_quant._quant_core_calculation._1_data_n_research.io.binance_signed import (
    OrderRejected,
    OrderResult,
    OrderUnknown,
    StopResult,
)
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import exchange_mirror
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.exchange_mirror import (
    LOCK_FILE,
    ORDERS_FILE,
    STATE_HALTED,
    STATE_OK,
    ExchangeMirror,
    MirrorError,
)

from ._helpers import MINUTE, T0, FakeClock

CLIENT_ID = re.compile(r"^[\.A-Z\:/a-z0-9_-]{1,36}$")
FAKE_KEY = "kunciTiruanTidakBolehMasukCatatan"


class MemoryExchange:
    """Bursa tiruan satu simbol. Order MARKET langsung terisi (bisa diatur sebagian, ditolak, atau diam)."""

    def __init__(self, *, position="0", hedge=False, open_orders=0, balance="5000", price=100.0):
        self.position = Decimal(position)
        self.hedge = hedge
        self.open_orders = open_orders
        self.balance = None if balance is None else Decimal(balance)
        self.price = price
        self.status = "FILLED"
        self.fill_ratio = Decimal(1)
        self.orders: dict[str, OrderResult] = {}
        self.sent: list[dict] = []
        self.finds: list[str] = []
        self.reads: list[str] = []
        self.errors: dict[str, BaseException] = {}
        self.reply = None  # fungsi(bursa, panggilan) -> OrderResult, atau melempar
        self.find_reply = None  # fungsi(bursa, client_id) -> OrderResult | None
        self.on_send = None  # dipanggil sebelum order dijalankan
        self.api_key = FAKE_KEY
        # Order stop bersyarat (Algo Order).
        self.stops: dict[str, StopResult] = {}
        self.foreign_stops: list[str] = []  # order bersyarat terbuka milik pihak lain
        self.placed: list[dict] = []  # panggilan place_stop
        self.cancels: list[str] = []  # panggilan cancel_stop
        self.stop_finds: list[str] = []  # panggilan find_stop
        self.calls: list[str] = []  # urutan semua panggilan yang mengubah keadaan
        self.stop_reply = None  # fungsi(bursa, panggilan) -> StopResult, atau melempar
        self.cancel_reply = None  # fungsi(bursa, client_id) -> None, atau melempar
        self.stop_find_reply = None  # fungsi(bursa, client_id) -> StopResult | None, atau melempar
        # Order take profit bersyarat: disimpan di `stops` yang sama (satu daftar Algo Order di bursa).
        self.tp_placed: list[dict] = []  # panggilan place_take_profit
        self.tp_reply = None  # fungsi(bursa, panggilan) -> StopResult, atau melempar

    def _maybe(self, name):
        self.reads.append(name)
        error = self.errors.get(name)
        if error is not None:
            raise error

    def hedge_mode(self):
        self._maybe("hedge_mode")
        return self.hedge

    def position_amount(self, symbol):
        self._maybe("position_amount")
        return self.position

    def open_order_count(self, symbol):
        self._maybe("open_order_count")
        return self.open_orders

    def available_balance(self, asset="USDT"):
        self._maybe("available_balance")
        return self.balance

    def fill(self, call, ratio=None, status=None):
        wanted = Decimal(call["quantity"])
        qty = (wanted * (self.fill_ratio if ratio is None else ratio)).quantize(wanted)
        self.position += qty if call["side"] == "BUY" else -qty
        result = OrderResult(call["client_id"], len(self.sent), status or self.status, qty, self.price, T0)
        self.orders[call["client_id"]] = result
        return dataclasses.replace(result, avg_price=0.0)  # jawaban POST tidak memuat avgPrice

    def market_order(self, *, symbol, side, quantity, reduce_only, client_id):
        call = {"symbol": symbol, "side": side, "quantity": quantity, "reduce_only": reduce_only}
        call["client_id"] = client_id
        self.sent.append(call)
        self.calls.append("market_order")
        if self.on_send is not None:
            self.on_send(call)
        if self.reply is not None:
            return self.reply(self, call)
        return self.fill(call)

    def find_order(self, *, symbol, client_id):
        self.finds.append(client_id)
        self._maybe("find_order")
        if self.find_reply is not None:
            return self.find_reply(self, client_id)
        return self.orders.get(client_id)

    # ------------------------------------------------------------------ order stop
    def open_stop_ids(self, symbol):
        self._maybe("open_stop_ids")
        own = [client_id for client_id, stop in self.stops.items() if stop.status == "NEW"]
        return own + list(self.foreign_stops)

    def put_stop(self, call, status="NEW"):
        """Catat order stop di bursa seperti dipasang sungguhan."""
        result = StopResult(
            call["client_id"],
            1000 + len(self.placed) + len(self.tp_placed),
            status,
            Decimal(call["trigger_price"]),
            side=call["side"],
        )
        self.stops[call["client_id"]] = result
        return result

    def place_stop(self, *, symbol, side, trigger_price, client_id):
        call = {"symbol": symbol, "side": side, "trigger_price": trigger_price, "client_id": client_id}
        self.placed.append(call)
        self.calls.append("place_stop")
        if self.stop_reply is not None:
            return self.stop_reply(self, call)
        return self.put_stop(call)

    def place_take_profit(self, *, symbol, side, trigger_price, client_id):
        call = {"symbol": symbol, "side": side, "trigger_price": trigger_price, "client_id": client_id}
        self.tp_placed.append(call)
        self.calls.append("place_take_profit")
        if self.tp_reply is not None:
            return self.tp_reply(self, call)
        return self.put_stop(call)

    def cancel_stop(self, *, client_id):
        self.cancels.append(client_id)
        self.calls.append("cancel_stop")
        if self.cancel_reply is not None:
            return self.cancel_reply(self, client_id)
        stop = self.stops.get(client_id)
        if stop is None or stop.status != "NEW":
            raise OrderRejected("Unknown order sent.", code=-2011, status=400)
        self.stops[client_id] = dataclasses.replace(stop, status="CANCELED")
        return None

    def find_stop(self, *, client_id):
        self.stop_finds.append(client_id)
        self._maybe("find_stop")
        if self.stop_find_reply is not None:
            return self.stop_find_reply(self, client_id)
        return self.stops.get(client_id)

    def fire(self, client_id=None, *, status="FINISHED", price=94.9, close=True):
        """Picu order stop: posisi ditutup (bila `close`) dan status berubah seperti di bursa."""
        client_id = client_id or next(reversed(self.stops))
        stop = self.stops[client_id]
        self.stops[client_id] = dataclasses.replace(
            stop, status=status, actual_order_id="77" if close else "", actual_price=price if close else 0.0
        )
        if close:
            self.position = Decimal(0)
        return client_id


def make(
    tmp_path,
    ex=None,
    *,
    clock=None,
    start=True,
    resume=False,
    adopt=False,
    paper_side=0,
    paper_qty=None,
    paper_stop=None,
    paper_take_profit=None,
    **kwargs,
):
    ex = MemoryExchange() if ex is None else ex
    clock = FakeClock(T0 + 70_000) if clock is None else clock
    lines: list[str] = []
    sleeps: list[float] = []
    folder = tmp_path / "sesi"
    mirror = ExchangeMirror(
        ex,
        symbol="BTCUSDT",
        step=kwargs.pop("step", "0.001"),
        directory=folder,
        kill_path=folder / "KILL",
        base_ms=MINUTE,
        clock=clock,
        sleep=sleeps.append,
        out=lines.append,
        **kwargs,
    )
    mirror.lines, mirror.sleeps = lines, sleeps
    if start:
        mirror.start(
            resume=resume,
            adopt=adopt,
            paper_side=paper_side,
            paper_qty=paper_qty,
            paper_stop=paper_stop,
            paper_take_profit=paper_take_profit,
        )
    return mirror, ex


def entry(time_ms=T0, side="LONG", qty=0.0105, price=100.0, stop=None):
    if stop is None:
        stop = 95.0 if side == "LONG" else 105.0
    event = {"type": "entry", "time_ms": time_ms, "side": side, "qty": qty, "ref_price": price, "fill_price": price}
    return {**event, "stop": stop}


def exit_(time_ms=T0 + MINUTE, price=100.0, qty=0.5):
    return {"type": "exit", "time_ms": time_ms, "exit_ref": price, "qty": qty, "side": "LONG", "reason": "SIGNAL"}


def rows(tmp_path):
    path = tmp_path / "sesi" / ORDERS_FILE
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def kinds(tmp_path):
    return [row["kind"] for row in rows(tmp_path)]


def of(tmp_path, kind):
    return [row for row in rows(tmp_path) if row["kind"] == kind]


def kill(tmp_path):
    return (tmp_path / "sesi" / "KILL").exists()


def finish(mirror):
    """Lepas kunci sesi supaya tes bisa membuka cermin kedua (seperti proses yang berhenti dengan rapi)."""
    mirror.close()


# ---------------------------------------------------------------------- sesi baru
@pytest.mark.parametrize(
    ("setup", "needle"),
    [
        ({"hedge": True}, "hedge"),
        ({"position": "0.010"}, "0.010"),
        ({"position": "-0.0004"}, "-0.0004"),
        ({"open_orders": 2}, "order terbuka"),
    ],
)
def test_sesi_baru_menolak_akun_yang_belum_bersih_tanpa_menulis_apa_pun(tmp_path, setup, needle):
    ex = MemoryExchange(**setup)
    with pytest.raises(MirrorError, match=needle):
        make(tmp_path, ex)
    assert not (tmp_path / "sesi" / ORDERS_FILE).exists()
    assert ex.sent == []


@pytest.mark.parametrize(
    "method", ["hedge_mode", "position_amount", "open_order_count", "open_stop_ids", "available_balance"]
)
def test_gangguan_bursa_saat_sesi_baru_tidak_meninggalkan_catatan(tmp_path, method):
    ex = MemoryExchange()
    ex.errors[method] = DataSourceError("bursa diam")
    with pytest.raises(DataSourceError):
        make(tmp_path, ex)
    assert not (tmp_path / "sesi" / ORDERS_FILE).exists()
    ex.errors.clear()
    mirror, _ = make(tmp_path, ex)  # nama sesi yang sama tetap bisa dipakai
    assert mirror.state == STATE_OK


def test_sesi_baru_mencatat_sesi_dan_mulai(tmp_path):
    mirror, ex = make(tmp_path)
    assert kinds(tmp_path) == ["session", "start"]
    session = rows(tmp_path)[0]
    assert session["sid"] == mirror.sid and session["symbol"] == "BTCUSDT" and session["step"] == "0.001"
    assert mirror.held == 0 and mirror.state == STATE_OK and ex.sent == []
    assert any("akun siap" in line for line in mirror.lines)


def test_sesi_baru_menolak_catatan_order_lama_yang_berisi_niat(tmp_path):
    mirror, _ = make(tmp_path)
    mirror.handle([entry()])
    finish(mirror)
    before = (tmp_path / "sesi" / ORDERS_FILE).read_text(encoding="utf-8")
    with pytest.raises(MirrorError, match="sudah memuat order"):
        make(tmp_path, MemoryExchange(position="0"))
    assert (tmp_path / "sesi" / ORDERS_FILE).read_text(encoding="utf-8") == before


def test_sesi_baru_memakai_ulang_catatan_tanpa_niat_dengan_sid_yang_sama(tmp_path):
    first, _ = make(tmp_path)
    finish(first)
    second, _ = make(tmp_path)
    assert second.sid == first.sid
    assert [row["sid"] for row in of(tmp_path, "session")] == [first.sid]


def test_lanjut_tanpa_catatan_order_ditolak(tmp_path):
    with pytest.raises(MirrorError, match="tidak ada"):
        make(tmp_path, resume=True)
    assert not (tmp_path / "sesi" / ORDERS_FILE).exists()


@pytest.mark.parametrize("kwargs", [{"step": "0"}, {"step": "-0.001"}, {"poll_tries": 0}, {"poll_wait": -1.0}])
def test_argumen_cermin_yang_tidak_wajar_ditolak(tmp_path, kwargs):
    with pytest.raises(ValueError):
        make(tmp_path, start=False, **kwargs)


# ---------------------------------------------------------------------- order masuk dan keluar
@pytest.mark.parametrize(("side", "order_side", "held"), [("LONG", "BUY", "0.010"), ("SHORT", "SELL", "-0.010")])
def test_masuk_searah_posisi_dan_qty_dibulatkan_ke_bawah(tmp_path, side, order_side, held):
    mirror, ex = make(tmp_path)
    mirror.handle([entry(side=side, qty=0.0109)])
    assert ex.sent == [
        {
            "symbol": "BTCUSDT",
            "side": order_side,
            "quantity": "0.010",
            "reduce_only": False,
            "client_id": ex.sent[0]["client_id"],
        }
    ]
    assert mirror.held == Decimal(held) and ex.position == Decimal(held)


@pytest.mark.parametrize(
    ("step", "qty", "text"),
    [("1E-3", 0.0019, "0.001"), ("0.001", 1e-3, "0.001"), ("1", 120.7, "120"), ("1E+1", 129.0, "120")],
)
def test_qty_dikirim_tanpa_notasi_ilmiah(tmp_path, step, qty, text):
    mirror, ex = make(tmp_path, step=Decimal(step), clock=FakeClock(T0 + 70_000))
    mirror.handle([entry(qty=qty)])
    assert ex.sent[0]["quantity"] == text
    assert "E" not in ex.sent[0]["quantity"] and "e" not in ex.sent[0]["quantity"]


def test_qty_yang_nol_setelah_dibulatkan_tidak_dikirim(tmp_path):
    mirror, ex = make(tmp_path)
    mirror.handle([entry(qty=0.0009)])
    assert ex.sent == [] and of(tmp_path, "skipped") and mirror.counts["skipped"] == 1
    assert mirror.state == STATE_OK


def test_keluar_memakai_qty_buku_bukan_qty_paper(tmp_path):
    mirror, ex = make(tmp_path)
    mirror.handle([entry(side="SHORT", qty=0.0123)])
    mirror.handle([exit_(qty=0.0123)])
    assert [(c["side"], c["quantity"], c["reduce_only"]) for c in ex.sent] == [
        ("SELL", "0.012", False),
        ("BUY", "0.012", True),
    ]
    assert mirror.held == 0 and ex.position == 0


def test_urutan_kejadian_dalam_satu_candle_dipertahankan(tmp_path):
    clock = FakeClock(T0 + 70_000)
    mirror, ex = make(tmp_path, clock=clock)
    mirror.handle([entry(side="LONG", qty=0.01)])
    clock.advance(60)
    t1 = T0 + MINUTE
    mirror.handle([exit_(t1), entry(t1, side="SHORT", qty=0.02), exit_(t1 + MINUTE - 1)])
    assert [(c["side"], c["quantity"], c["reduce_only"]) for c in ex.sent] == [
        ("BUY", "0.010", False),
        ("SELL", "0.010", True),
        ("SELL", "0.020", False),
        ("BUY", "0.020", True),
    ]
    assert [c["client_id"][-1] for c in ex.sent] == ["e", "x", "e", "x"]
    assert len({c["client_id"] for c in ex.sent}) == 4
    assert mirror.held == 0 and mirror.state == STATE_OK


def test_niat_ditulis_sebelum_order_dikirim(tmp_path):
    mirror, ex = make(tmp_path)
    seen = []

    def check(call):
        last = rows(tmp_path)[-1]
        seen.append(last)
        assert last["kind"] == "intent" and last["client_id"] == call["client_id"]

    ex.on_send = check
    mirror.handle([entry(qty=0.01, price=101.0)])
    intent = seen[0]
    assert intent["side"] == "BUY" and intent["qty"] == "0.010" and intent["reduce_only"] is False
    assert intent["event"] == "entry" and intent["event_time"] == T0 and intent["paper_price"] == 101.0
    assert kinds(tmp_path)[-3:-1] == ["intent", "result"]


def test_niat_di_fsync_sebelum_order_dikirim(tmp_path, monkeypatch):
    synced: list[int] = []
    real = os.fsync
    monkeypatch.setattr(exchange_mirror.os, "fsync", lambda fd: (synced.append(fd), real(fd))[1])
    mirror, ex = make(tmp_path)
    at_send: list[int] = []
    ex.on_send = lambda call: at_send.append(len(synced))
    synced.clear()
    mirror.handle([entry(qty=0.01)])
    assert at_send and at_send[0] >= 1


@pytest.mark.parametrize(
    ("side", "fill", "paper", "bps"),
    [("LONG", 101.0, 100.0, 100.0), ("LONG", 99.0, 100.0, -100.0), ("SHORT", 99.0, 100.0, 100.0)],
)
def test_harga_isi_dibaca_lewat_find_order_dan_tanda_slip(tmp_path, side, fill, paper, bps):
    ex = MemoryExchange(price=fill)
    mirror, _ = make(tmp_path, ex)
    mirror.handle([entry(side=side, qty=0.01, price=paper)])
    assert ex.finds == [ex.sent[0]["client_id"]]  # jawaban POST tanpa harga: dibaca ulang
    result = of(tmp_path, "result")[0]
    assert result["avg_price"] == fill and result["slip_bps"] == pytest.approx(bps)
    assert result["delay_ms"] == 70_000 and result["late"] is False and result["final"] is True
    assert mirror.payload()["slip_bps_mean"] == pytest.approx(bps)


def test_slip_keluar_memakai_harga_acuan_keluar(tmp_path):
    ex = MemoryExchange(price=99.0)
    mirror, _ = make(tmp_path, ex)
    mirror.handle([entry(qty=0.01, price=99.0)])
    mirror.handle([exit_(price=100.0)])
    assert of(tmp_path, "result")[1]["slip_bps"] == pytest.approx(100.0)  # SELL lebih murah = lebih buruk


# ---------------------------------------------------------------------- ditolak, tidak jelas, basi
def test_order_ditolak_menghentikan_cermin_tanpa_mengubah_buku(tmp_path):
    mirror, ex = make(tmp_path)

    def refuse(ex, call):
        raise OrderRejected("Margin is insufficient.", code=-2019, status=400)

    ex.reply = refuse
    mirror.handle([entry(qty=0.01)])
    assert mirror.held == 0 and ex.position == 0
    assert mirror.state == STATE_HALTED and kill(tmp_path)
    assert mirror.counts["rejected"] == 1 and mirror.counts["sent"] == 1
    rejected = of(tmp_path, "rejected")[0]
    assert rejected["code"] == -2019 and "Margin" in rejected["message"]
    assert "-2019" in mirror.reason
    assert of(tmp_path, "halt")


def test_setelah_berhenti_masuk_tidak_dikirim_tetapi_keluar_tetap(tmp_path):
    clock = FakeClock(T0 + 70_000)
    mirror, ex = make(tmp_path, clock=clock)
    mirror.handle([entry(qty=0.01)])
    mirror.halt("uji berhenti")
    clock.advance(60)
    mirror.handle([entry(T0 + MINUTE, qty=0.01)])
    assert len(ex.sent) == 1 and mirror.counts["skipped"] == 1
    mirror.handle([exit_(T0 + MINUTE)])
    assert len(ex.sent) == 2 and ex.sent[-1]["reduce_only"] is True
    assert mirror.held == 0 and ex.position == 0


def test_keluar_ditolak_lalu_keluar_berikutnya_tetap_dikirim(tmp_path):
    clock = FakeClock(T0 + 70_000)
    mirror, ex = make(tmp_path, clock=clock)
    mirror.handle([entry(qty=0.01)])

    def refuse_once(ex, call):
        ex.reply = None
        raise OrderRejected("Too many requests", code=-1015, status=429)

    ex.reply = refuse_once
    mirror.handle([exit_(T0 + MINUTE)])
    assert mirror.state == STATE_HALTED and mirror.held == Decimal("0.010")
    mirror.handle([exit_(T0 + MINUTE + MINUTE - 1)])
    assert len(ex.sent) == 3 and mirror.held == 0 and ex.position == 0


def test_nasib_tidak_jelas_lalu_ditemukan_dianggap_hasil(tmp_path):
    mirror, ex = make(tmp_path)

    def vanish(ex, call):
        ex.fill(call)  # order sebenarnya jalan, tetapi jawabannya hilang
        raise OrderUnknown("Binance HTTP 503: nasib permintaan tidak diketahui")

    ex.reply = vanish
    mirror.handle([entry(qty=0.01)])
    assert len(ex.sent) == 1
    assert mirror.held == Decimal("0.010") and mirror.state == STATE_OK
    assert mirror.counts["unknown"] == 0 and mirror.counts["filled"] == 1


def test_nasib_tidak_jelas_dan_tidak_ditemukan_menghentikan_cermin(tmp_path):
    mirror, ex = make(tmp_path, poll_tries=3)

    def vanish(ex, call):
        raise OrderUnknown("Koneksi gagal")

    ex.reply = vanish
    mirror.handle([entry(qty=0.01)])
    assert len(ex.sent) == 1 and len(ex.finds) == 3
    assert mirror.sleeps == [0.5, 0.5]
    assert mirror.state == STATE_HALTED and kill(tmp_path) and mirror.counts["unknown"] == 1
    assert of(tmp_path, "unknown")[0]["client_id"] == ex.sent[0]["client_id"]
    assert mirror.held == 0


def test_masuk_yang_basi_tidak_dikirim(tmp_path):
    clock = FakeClock(T0 + 2 * MINUTE + 1)
    mirror, ex = make(tmp_path, clock=clock)
    mirror.handle([entry(T0, qty=0.01)])
    assert ex.sent == [] and of(tmp_path, "skipped")[0]["reason"].startswith("kejadian sudah basi")
    mirror.handle([entry(T0 + 1, qty=0.01)])  # tepat dua candle dasar: masih boleh
    assert len(ex.sent) == 1


def test_masuk_saat_buku_belum_kosong_menghentikan_cermin(tmp_path):
    clock = FakeClock(T0 + 70_000)
    mirror, ex = make(tmp_path, clock=clock)
    mirror.handle([entry(qty=0.01)])
    clock.advance(60)
    mirror.handle([entry(T0 + MINUTE, qty=0.01)])
    assert len(ex.sent) == 1 and mirror.state == STATE_HALTED and kill(tmp_path)


def test_kejadian_yang_sama_dua_kali_hanya_satu_order(tmp_path):
    mirror, ex = make(tmp_path)
    event = entry(qty=0.01)
    mirror.handle([event])
    mirror.handle([exit_()])
    mirror.handle([event])
    assert len(ex.sent) == 2
    assert of(tmp_path, "skipped")[-1]["reason"] == "sudah pernah dikirim"


def test_keluar_dengan_buku_kosong_tidak_mengirim_order(tmp_path):
    mirror, ex = make(tmp_path)
    mirror.handle([exit_()])
    assert ex.sent == [] and mirror.counts["skipped"] == 1 and mirror.state == STATE_OK


def test_masuk_sebagian_lalu_keluar_menutup_yang_terisi(tmp_path):
    mirror, ex = make(tmp_path)
    ex.fill_ratio = Decimal("0.5")
    mirror.handle([entry(qty=0.01)])
    assert mirror.held == Decimal("0.005") and mirror.counts["partial"] == 1
    ex.fill_ratio = Decimal(1)
    mirror.handle([exit_()])
    assert ex.sent[-1]["quantity"] == "0.005" and mirror.held == 0


def test_keluar_sebagian_menghentikan_cermin(tmp_path):
    mirror, ex = make(tmp_path)
    mirror.handle([entry(qty=0.01)])
    ex.fill_ratio = Decimal("0.4")
    mirror.handle([exit_()])
    assert mirror.held == Decimal("0.006") and mirror.state == STATE_HALTED and kill(tmp_path)


def test_order_tidak_terisi_sama_sekali_menghentikan_cermin(tmp_path):
    mirror, ex = make(tmp_path)

    def expire(ex, call):
        return ex.fill(call, ratio=Decimal(0), status="EXPIRED")

    ex.reply = expire
    mirror.handle([entry(qty=0.01)])
    assert mirror.held == 0 and mirror.state == STATE_HALTED


def test_kesalahan_tak_terduga_menghentikan_cermin_tanpa_melempar(tmp_path):
    mirror, ex = make(tmp_path)

    def broken(ex, call):
        raise RuntimeError("bug di bursa tiruan")

    ex.reply = broken
    mirror.handle([entry(qty=0.01)])  # tidak boleh melempar
    assert mirror.state == STATE_HALTED and "RuntimeError" in mirror.reason and kill(tmp_path)


def test_nomor_order_buatan_klien_sesuai_aturan_binance(tmp_path):
    mirror, ex = make(tmp_path)
    mirror.handle([entry(time_ms=T0, qty=0.01)])
    mirror.handle([exit_(time_ms=T0 + MINUTE - 1)])
    for call in ex.sent:
        assert CLIENT_ID.match(call["client_id"]), call["client_id"]
        assert mirror.sid in call["client_id"]


# ---------------------------------------------------------------------- order yang belum final
def test_order_yang_belum_final_masuk_buku_sebagian_dan_cermin_berhenti(tmp_path):
    mirror, ex = make(tmp_path, poll_tries=3)

    def slow(ex, call):
        return ex.fill(call, ratio=Decimal("0.4"), status="PARTIALLY_FILLED")

    ex.reply = slow
    mirror.handle([entry(qty=0.01)])
    result = of(tmp_path, "result")[0]
    assert result["final"] is False and result["status"] == "PARTIALLY_FILLED"
    assert mirror.held == Decimal("0.004") and mirror.state == STATE_HALTED
    assert len(ex.finds) == 3


def test_resume_menanyakan_lagi_order_yang_belum_final_dan_hanya_menambah_selisih(tmp_path):
    mirror, ex = make(tmp_path, poll_tries=2)
    ex.reply = lambda ex, call: ex.fill(call, ratio=Decimal("0.4"), status="PARTIALLY_FILLED")
    mirror.handle([entry(qty=0.01)])
    client_id = ex.sent[0]["client_id"]
    finish(mirror)
    # Order itu kemudian terisi penuh di bursa.
    ex.position = Decimal("0.010")
    ex.orders[client_id] = dataclasses.replace(ex.orders[client_id], status="FILLED", executed_qty=Decimal("0.010"))
    again, _ = make(tmp_path, ex, resume=True, paper_side=1)
    assert again.held == Decimal("0.010")
    late = of(tmp_path, "result")[-1]
    assert late["client_id"] == client_id and late["late"] is True and late["final"] is True


def test_isian_order_tidak_pernah_turun_saat_resume(tmp_path):
    mirror, ex = make(tmp_path, poll_tries=2)
    ex.reply = lambda ex, call: ex.fill(call, ratio=Decimal("0.4"), status="PARTIALLY_FILLED")
    mirror.handle([entry(qty=0.01)])
    client_id = ex.sent[0]["client_id"]
    finish(mirror)
    # Jawaban bursa yang tertinggal: sudah final tetapi isiannya lebih kecil dari yang pernah tercatat.
    ex.orders[client_id] = dataclasses.replace(ex.orders[client_id], status="FILLED", executed_qty=Decimal("0.002"))
    again, _ = make(tmp_path, ex, resume=True, paper_side=1)
    assert again.held == Decimal("0.004") and ex.position == Decimal("0.004")
    assert of(tmp_path, "result")[-1]["executed_qty"] == "0.004"


def test_resume_dengan_order_pulihan_yang_masih_belum_final_ditolak(tmp_path):
    mirror, ex = make(tmp_path, poll_tries=2)
    ex.reply = lambda ex, call: ex.fill(call, ratio=Decimal("0.4"), status="PARTIALLY_FILLED")
    mirror.handle([entry(qty=0.01)])
    client_id = ex.sent[0]["client_id"]
    finish(mirror)
    with pytest.raises(MirrorError, match=client_id):
        make(tmp_path, ex, resume=True, paper_side=1)
    assert len(ex.sent) == 1


def test_baca_ulang_yang_tertinggal_tidak_menurunkan_filled(tmp_path):
    mirror, ex = make(tmp_path, poll_tries=3)
    ex.find_reply = lambda ex, client_id: dataclasses.replace(
        ex.orders[client_id], status="NEW", executed_qty=Decimal(0), avg_price=0.0
    )
    mirror.handle([entry(qty=0.01)])
    result = of(tmp_path, "result")[0]
    assert result["status"] == "FILLED" and result["executed_qty"] == "0.010"
    assert mirror.held == Decimal("0.010")


# ---------------------------------------------------------------------- pencocokan
def test_pencocokan_cocok(tmp_path):
    mirror, ex = make(tmp_path)
    mirror.handle([entry(qty=0.01)])
    assert mirror.reconcile() is True and mirror.state == STATE_OK
    assert mirror.payload()["exchange"] == "0.010"


def test_pencocokan_memakai_desimal_persis(tmp_path):
    mirror, ex = make(tmp_path)
    mirror.handle([entry(qty=0.01)])
    ex.position = Decimal("0.0100")
    assert mirror.reconcile() is True
    ex.position = Decimal("0.0104")  # dibulatkan ke step akan tampak cocok; dibandingkan persis tidak
    assert mirror.reconcile() is False and mirror.state == STATE_HALTED


def test_pencocokan_berbeda_menghentikan_cermin(tmp_path):
    mirror, ex = make(tmp_path)
    mirror.handle([entry(qty=0.01)])
    ex.position = Decimal("0.020")
    assert mirror.reconcile() is False
    assert mirror.state == STATE_HALTED and kill(tmp_path)
    assert of(tmp_path, "reconcile")[-1] | {"time_ms": 0} == {
        "kind": "reconcile",
        "time_ms": 0,
        "exchange": "0.020",
        "held": "0.010",
        "ok": False,
    }
    assert mirror.sleeps == [0.5] * 4  # ditanya beberapa kali sebelum dinyatakan beda


def test_pencocokan_yang_gagal_menghubungi_bursa_bukan_ketidakcocokan(tmp_path):
    mirror, ex = make(tmp_path)
    ex.errors["position_amount"] = DataSourceError("bursa diam")
    assert mirror.reconcile() is True
    assert mirror.state == STATE_OK and not kill(tmp_path)
    assert mirror.payload()["check_error"] == "DataSourceError"  # nama kelas saja, tanpa isi pesan
    assert any("Pencocokan akhir" in line for line in mirror.summary_lines())
    ex.errors.clear()
    assert mirror.reconcile() is True and mirror.payload()["check_error"] == ""


def test_pencocokan_berulang_saat_berhenti_tidak_menambah_baris(tmp_path):
    mirror, ex = make(tmp_path)
    ex.position = Decimal("0.5")
    for _ in range(4):
        assert mirror.reconcile() is False
    assert len(of(tmp_path, "reconcile")) == 1
    ex.position = Decimal("0.6")
    mirror.reconcile()
    assert len(of(tmp_path, "reconcile")) == 2


# ---------------------------------------------------------------------- lanjut
def test_resume_membangun_buku_dari_catatan_dengan_sid_yang_sama(tmp_path):
    mirror, ex = make(tmp_path)
    mirror.handle([entry(side="SHORT", qty=0.012)])
    finish(mirror)
    again, _ = make(tmp_path, ex, resume=True, paper_side=-1)
    assert again.sid == mirror.sid and again.held == Decimal("-0.012")
    assert again.state == STATE_OK and len(ex.sent) == 1
    again.handle([entry(side="SHORT", qty=0.012)])  # kejadian yang sama setelah resume: tidak dikirim lagi
    assert len(ex.sent) == 1


def test_resume_niat_tanpa_hasil_yang_terisi_di_bursa_dicatat_terlambat(tmp_path):
    mirror, ex = make(tmp_path)
    ex.on_send = lambda call: (_ for _ in ()).throw(KeyboardInterrupt())  # program mati setelah niat ditulis
    with pytest.raises(KeyboardInterrupt):
        mirror.handle([entry(qty=0.01)])
    client_id = ex.sent[0]["client_id"]
    ex.on_send = None
    ex.fill(ex.sent[0])  # ternyata order sampai di bursa
    finish(mirror)
    again, _ = make(tmp_path, ex, resume=True, paper_side=1)
    assert again.held == Decimal("0.010")
    late = of(tmp_path, "result")[-1]
    assert late["client_id"] == client_id and late["late"] is True


def test_resume_niat_yang_tidak_dikenal_bursa_dicatat_selesai(tmp_path):
    mirror, ex = make(tmp_path)
    ex.on_send = lambda call: (_ for _ in ()).throw(KeyboardInterrupt())
    with pytest.raises(KeyboardInterrupt):
        mirror.handle([entry(qty=0.01)])
    ex.on_send = None
    finish(mirror)
    again, _ = make(tmp_path, ex, resume=True)
    assert again.held == 0
    assert of(tmp_path, "resolved")[0] | {"time_ms": 0} == {
        "kind": "resolved",
        "time_ms": 0,
        "client_id": ex.sent[0]["client_id"],
        "found": False,
    }


def test_resume_dengan_posisi_bursa_berbeda_ditolak(tmp_path):
    mirror, ex = make(tmp_path)
    mirror.handle([entry(qty=0.01)])
    finish(mirror)
    ex.position = Decimal("0.030")
    with pytest.raises(MirrorError, match="adopt-position"):
        make(tmp_path, ex, resume=True, paper_side=1)
    assert len(ex.sent) == 1


def test_resume_adopt_mengikuti_posisi_bursa(tmp_path):
    mirror, ex = make(tmp_path)
    mirror.handle([entry(qty=0.01)])
    finish(mirror)
    ex.position = Decimal("0.030")
    again, _ = make(tmp_path, ex, resume=True, adopt=True, paper_side=1)
    assert again.held == Decimal("0.030")
    adopt = of(tmp_path, "adopt")[0]
    assert adopt["before"] == "0.010" and adopt["after"] == "0.030"
    again.handle([exit_()])
    assert ex.sent[-1]["quantity"] == "0.030" and ex.position == 0


@pytest.mark.parametrize("paper_side", [0, -1])
def test_resume_adopt_ditolak_bila_akun_paper_tidak_searah(tmp_path, paper_side):
    mirror, ex = make(tmp_path)
    mirror.handle([entry(qty=0.01)])
    finish(mirror)
    ex.position = Decimal("0.030")
    with pytest.raises(MirrorError):
        make(tmp_path, ex, resume=True, adopt=True, paper_side=paper_side)
    assert of(tmp_path, "adopt") == []


@pytest.mark.parametrize("paper_side", [0, -1])
def test_resume_posisi_yang_tidak_dipegang_akun_paper_tidak_ditutup_otomatis(tmp_path, paper_side):
    # Keputusan pemilik 30 Des 2026: tidak ada order penutup; cermin berhenti, KILL ditulis, pesan berisi langkah.
    mirror, ex = make(tmp_path)
    mirror.handle([entry(qty=0.01)])
    finish(mirror)
    sent = len(ex.sent)
    with pytest.raises(MirrorError) as info:
        make(tmp_path, ex, resume=True, paper_side=paper_side)
    message = str(info.value)
    assert len(ex.sent) == sent and ex.position == Decimal("0.010")  # tidak ada order sama sekali
    assert kill(tmp_path)
    assert "0.010 BTCUSDT" in message and "TIDAK ditutup otomatis" in message
    assert "tidak ada order stop dari sesi ini" in message and "TIDAK punya order stop" in message
    assert "Binance Demo Trading" in message and "KILL" in message and "--resume --adopt-position" in message
    assert of(tmp_path, "orphan")[-1]["held"] == "0.010"
    assert not (tmp_path / "sesi" / LOCK_FILE).exists()  # kunci sesi dilepas


def test_resume_dengan_order_terbuka_di_bursa_ditolak(tmp_path):
    mirror, ex = make(tmp_path)
    finish(mirror)
    ex.open_orders = 1
    with pytest.raises(MirrorError, match="order terbuka"):
        make(tmp_path, ex, resume=True)


def test_resume_mengabaikan_baris_terakhir_yang_terpotong_dan_baris_baru_tidak_tertelan(tmp_path):
    mirror, ex = make(tmp_path)
    mirror.handle([entry(qty=0.01)])
    finish(mirror)
    path = tmp_path / "sesi" / ORDERS_FILE
    with path.open("a", encoding="utf-8") as handle:
        handle.write('{"kind": "intent", "client_id": "nq-terpot')
    count = len(rows(tmp_path))
    again, _ = make(tmp_path, ex, resume=True, paper_side=1)
    assert again.held == Decimal("0.010")
    assert len(rows(tmp_path)) > count  # baris `start` sesudah ekor terpotong tetap terbaca
    assert rows(tmp_path)[-1]["kind"] in ("start", "reconcile")


def test_hasil_yang_terpotong_diterapkan_sekali_walau_resume_berulang(tmp_path):
    mirror, ex = make(tmp_path)
    mirror.handle([entry(qty=0.01)])
    finish(mirror)
    path = tmp_path / "sesi" / ORDERS_FILE
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    cut = next(i for i, line in enumerate(lines) if json.loads(line)["kind"] == "result")
    # Program mati saat menulis baris hasil: baris itu terpotong dan baris sesudahnya tidak pernah ada.
    path.write_text("".join(lines[:cut]) + lines[cut][:25], encoding="utf-8")
    for _ in range(3):
        again, _ = make(tmp_path, ex, resume=True, paper_side=1)
        assert again.held == Decimal("0.010") and ex.position == Decimal("0.010")
        finish(again)
    late = [row for row in of(tmp_path, "result") if row["late"]]
    assert len(late) == 1 and late[0]["executed_qty"] == "0.010"
    assert len(ex.sent) == 1
    assert len(rows(tmp_path)) == sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line) - 1


# ---------------------------------------------------------------------- kunci sesi
def test_kunci_sesi_dibuat_saat_mulai_dan_dihapus_saat_tutup(tmp_path):
    mirror, ex = make(tmp_path)
    lock = tmp_path / "sesi" / LOCK_FILE
    assert lock.exists() and lock.read_text(encoding="utf-8").strip() == str(os.getpid())
    mirror.close()
    assert not lock.exists()
    mirror.close()  # aman dipanggil dua kali
    again, _ = make(tmp_path, ex, resume=True)
    assert again.state == STATE_OK and lock.exists()


def test_sesi_yang_dipegang_proses_lain_ditolak(tmp_path):
    mirror, ex = make(tmp_path)
    mirror.close()
    lock = tmp_path / "sesi" / LOCK_FILE
    other = os.getppid()  # proses induk pasti hidup
    lock.write_text(str(other), encoding="utf-8")
    before, asked = rows(tmp_path), len(ex.reads)
    with pytest.raises(MirrorError, match=str(other)):
        make(tmp_path, ex, resume=True)
    assert lock.read_text(encoding="utf-8") == str(other)  # kunci milik proses lain tidak dihapus
    assert rows(tmp_path) == before and len(ex.reads) == asked  # bursa tidak ditanya, catatan tidak ditulis


def _dead_pid():
    for pid in range(4_000_000, 4_100_000, 7):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return pid
        except PermissionError:
            continue
    pytest.skip("tidak menemukan pid yang mati")


@pytest.mark.parametrize("owner", ["mati", "sendiri", "rusak"])
def test_kunci_basi_diambil_alih(tmp_path, owner):
    mirror, ex = make(tmp_path)
    mirror.close()
    lock = tmp_path / "sesi" / LOCK_FILE
    text = {"sendiri": str(os.getpid()), "rusak": "bukan pid"}.get(owner) or str(_dead_pid())
    lock.write_text(text + "\n", encoding="utf-8")
    again, _ = make(tmp_path, ex, resume=True)
    assert again.state == STATE_OK
    assert lock.read_text(encoding="utf-8").strip() == str(os.getpid())


def test_mulai_yang_gagal_melepas_kunci(tmp_path):
    mirror, ex = make(tmp_path)
    mirror.close()
    ex.open_orders = 1
    with pytest.raises(MirrorError):
        make(tmp_path, ex, resume=True)
    assert not (tmp_path / "sesi" / LOCK_FILE).exists()


# ---------------------------------------------------------------------- berhenti membuka
def test_stop_opening_menahan_masuk_tetapi_keluar_tetap(tmp_path):
    mirror, ex = make(tmp_path)
    mirror.handle([entry(qty=0.01)])
    mirror.stop_opening("sesi berhenti")
    mirror.handle([exit_()])
    mirror.handle([entry(T0 + MINUTE, qty=0.01)])
    assert [c["reduce_only"] for c in ex.sent] == [False, True]
    assert mirror.held == 0


def test_file_kill_menahan_masuk(tmp_path):
    mirror, ex = make(tmp_path)
    (tmp_path / "sesi" / "KILL").write_text("manual\n", encoding="utf-8")
    mirror.handle([entry(qty=0.01)])
    assert ex.sent == [] and mirror.counts["skipped"] == 1


def test_cermin_berhenti_tetap_menahan_masuk_walau_file_kill_dihapus(tmp_path):
    mirror, ex = make(tmp_path)
    mirror.halt("uji")
    (tmp_path / "sesi" / "KILL").unlink()
    mirror.handle([entry(qty=0.01)])
    assert ex.sent == [] and mirror.counts["skipped"] == 1
    assert "cermin berhenti" in of(tmp_path, "skipped")[-1]["reason"]


# ---------------------------------------------------------------------- keluaran
def test_payload_dan_ringkasan(tmp_path):
    ex = MemoryExchange(price=101.0)
    mirror, _ = make(tmp_path, ex)
    mirror.handle([entry(qty=0.01, price=100.0)])
    payload = mirror.payload()
    assert payload["venue"] == "futures_testnet" and payload["state"] == STATE_OK and payload["reason"] == ""
    assert payload["held"] == "0.010" and payload["exchange"] == "0.010"
    assert payload["sent"] == 1 and payload["filled"] == 1 and payload["rejected"] == 0
    assert payload["delay_ms_mean"] == 70_000
    assert payload["last"]["kind"] == "result" and payload["last"]["side"] == "BUY"
    assert payload["last"]["executed_qty"] == "0.010" and payload["last"]["avg_price"] == 101.0
    json.dumps(payload, allow_nan=False)
    lines = mirror.summary_lines()
    assert lines[0].startswith("Order testnet   : 1 dikirim, 1 terisi")
    assert lines[1] == "Posisi testnet  : catatan sesi 0.010, menurut bursa 0.010"
    assert any(line.startswith("Selisih harga   : rata-rata +100.0 bps") for line in lines)
    assert not any("BERHENTI" in line for line in lines)
    mirror.halt("uji")
    assert mirror.payload()["state"] == STATE_HALTED and mirror.payload()["reason"] == "uji"
    assert "Cermin BERHENTI : uji" in mirror.summary_lines()


def test_payload_adalah_potret_terakhir(tmp_path):
    mirror, _ = make(tmp_path)
    mirror.handle([entry(qty=0.01)])
    before = mirror.payload()
    mirror.counts["sent"] = 99  # mengubah atribut langsung tidak mengubah potret
    assert mirror.payload() == before


def test_catatan_order_tidak_memuat_kunci(tmp_path):
    mirror, ex = make(tmp_path)
    mirror.handle([entry(qty=0.01)])
    mirror.handle([exit_()])
    mirror.reconcile()
    text = (tmp_path / "sesi" / ORDERS_FILE).read_text(encoding="utf-8")
    assert FAKE_KEY not in text and "signature" not in text and "secret" not in text.lower()


def test_resume_posisi_searah_beda_ukuran_dibiarkan_tetapi_dicatat_dan_diberitakan(tmp_path):
    mirror, ex = make(tmp_path)
    mirror.handle([entry(qty=0.01)])
    finish(mirror)
    sent = len(ex.sent)
    again, _ = make(tmp_path, ex, resume=True, paper_side=1, paper_qty=0.012)
    assert len(ex.sent) == sent and again.held == Decimal("0.010") and not again.halted
    note = [row for row in rows(tmp_path) if row["kind"] == "size_note"]
    assert note == [{**note[0], "held": "0.010", "paper_qty": "0.012"}]
    assert any("PERHATIAN" in line and "0.012" in line for line in again.lines)


def test_resume_posisi_searah_sama_ukuran_tidak_memberi_catatan_ukuran(tmp_path):
    mirror, ex = make(tmp_path)
    mirror.handle([entry(qty=0.01)])
    finish(mirror)
    again, _ = make(tmp_path, ex, resume=True, paper_side=1, paper_qty=0.01)
    assert not [row for row in rows(tmp_path) if row["kind"] == "size_note"]
    assert not any("PERHATIAN" in line for line in again.lines)


def test_resume_order_belum_final_menyebut_id_order_bukan_jumlah_order_terbuka_nol(tmp_path):
    mirror, ex = make(tmp_path, poll_tries=1)
    ex.status, ex.fill_ratio = "PARTIALLY_FILLED", Decimal("0.5")
    mirror.handle([entry(qty=0.01)])
    finish(mirror)
    client_id = ex.sent[-1]["client_id"]
    with pytest.raises(MirrorError) as caught:
        make(tmp_path, ex, resume=True, paper_side=1)
    assert client_id in str(caught.value) and "belum selesai" in str(caught.value)
    assert "Masih ada 0 order" not in str(caught.value)


# ====================================================================== order stop di bursa (M6 bagian 3)
def smake(tmp_path, ex=None, **kwargs):
    """Cermin dengan order stop bursa aktif (kelipatan harga 0.1)."""
    kwargs.setdefault("tick", "0.1")
    return make(tmp_path, ex, use_stop=True, **kwargs)


def seq(*items):
    """Jawaban berurutan untuk `*_reply`; yang terakhir diulang. Pengecualian dilempar."""
    queue = list(items)

    def reply(ex, _):
        item = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(item, BaseException):
            raise item
        return item(ex) if callable(item) else item

    return reply


def as_status(ex, status, **changes):
    """StopResult order stop terakhir dengan status lain (untuk jawaban tiruan)."""
    client_id = next(reversed(ex.stops))
    return dataclasses.replace(ex.stops[client_id], status=status, **changes)


def opened(tmp_path, ex=None, **kwargs):
    """Cermin dengan posisi LONG 0.010 yang sudah punya order stop NEW di 95.0."""
    mirror, ex = smake(tmp_path, ex, **kwargs)
    mirror.handle([entry()])
    assert mirror.stop is not None and mirror.stop["status"] == "NEW"
    ex.calls.clear()
    return mirror, ex


def stop_id(mirror):
    return mirror.stop["client_id"]


# ---------------------------------------------------------------------- konstruktor dan pemasangan
@pytest.mark.parametrize("tick", [None, "0", "-0.1", 0])
def test_konstruktor_menolak_use_stop_tanpa_tick_yang_sah(tmp_path, tick):
    with pytest.raises(ValueError, match="tick"):
        make(tmp_path, start=False, use_stop=True, tick=tick)


def test_tanpa_tick_boleh_bila_stop_dimatikan(tmp_path):
    mirror, _ = make(tmp_path, start=False, tick=None)
    assert mirror.use_stop is False and mirror.tick is None


@pytest.mark.parametrize(
    ("side", "paper_stop", "tick", "stop_side", "trigger"),
    [
        ("LONG", 94.97, "0.1", "SELL", "95.0"),  # LONG: dibulatkan ke atas (lebih ketat)
        ("LONG", 94.9, "0.1", "SELL", "94.9"),
        ("LONG", 90.00000009, "0.1", "SELL", "90.1"),  # selisih harga nyata, bukan galat float
        ("LONG", 0.1 + 0.2, "0.1", "SELL", "0.3"),  # galat float 0.30000000000000004
        ("LONG", 94.90000000000001, "0.1", "SELL", "94.9"),
        ("LONG", 29786.71, "0.5", "SELL", "29787.0"),
        ("SHORT", 105.03, "0.1", "BUY", "105.0"),  # SHORT: dibulatkan ke bawah
        ("SHORT", 90.09999991, "0.1", "BUY", "90.0"),
        ("SHORT", 94.89999999999999, "0.1", "BUY", "94.9"),
        ("SHORT", 29787.49, "0.5", "BUY", "29787.0"),
        ("SHORT", 1.0e-7 * 3, "0.0000001", "BUY", "0.0000003"),
    ],
)
def test_stop_dipasang_setelah_masuk_terisi_dengan_sisi_dan_pembulatan_tick(
    tmp_path, side, paper_stop, tick, stop_side, trigger
):
    mirror, ex = smake(tmp_path, tick=tick)
    ex.calls.clear()
    mirror.handle([entry(side=side, stop=paper_stop)])
    assert ex.calls == ["market_order", "place_stop"]
    (call,) = ex.placed
    assert call["side"] == stop_side and call["trigger_price"] == trigger and call["symbol"] == "BTCUSDT"
    assert "E" not in call["trigger_price"]
    assert call["client_id"] == f"nq-{mirror.sid}-{T0}-s" and CLIENT_ID.match(call["client_id"])
    assert mirror.stop == {"client_id": call["client_id"], "side": stop_side, "trigger": trigger, "status": "NEW"}
    assert mirror.counts["stops_placed"] == 1 and mirror.state == STATE_OK
    (row,) = of(tmp_path, "stop")
    assert row["status"] == "NEW" and row["trigger"] == trigger and row["side"] == stop_side
    (intent,) = of(tmp_path, "stop_intent")
    assert intent["paper_stop"] == paper_stop and intent["trigger"] == trigger


def test_stop_tidak_dipasang_bila_order_masuk_tidak_terisi(tmp_path):
    mirror, ex = smake(tmp_path)
    ex.reply = lambda ex, call: OrderResult(call["client_id"], 1, "EXPIRED", Decimal(0), 0.0, T0)
    mirror.handle([entry()])
    assert ex.placed == [] and mirror.stop is None


def test_niat_stop_ditulis_dan_di_fsync_sebelum_dipasang(tmp_path, monkeypatch):
    synced = []
    real = exchange_mirror.os.fsync
    monkeypatch.setattr(exchange_mirror.os, "fsync", lambda fd: (synced.append(fd), real(fd)))
    mirror, ex = smake(tmp_path)
    seen = []

    def place(ex, call):
        seen.append((kinds(tmp_path)[-1], len(synced)))
        return ex.put_stop(call)

    ex.stop_reply = place
    before = len(synced)
    mirror.handle([entry()])
    ((last_kind, synced_then),) = seen
    assert last_kind == "stop_intent"
    assert synced_then == before + 2  # niat order masuk, lalu niat order stop


def test_stop_dimatikan_tidak_memanggil_metode_stop_yang_mengubah_apa_pun(tmp_path):
    mirror, ex = make(tmp_path)
    mirror.handle([entry()])
    mirror.reconcile()
    mirror.handle([exit_()])
    assert ex.placed == [] and ex.cancels == [] and ex.stop_finds == []
    assert ex.calls == ["market_order", "market_order"]
    assert not [kind for kind in kinds(tmp_path) if kind.startswith("stop")]
    assert mirror.payload()["use_stop"] is False and mirror.payload()["stop"] is None
    assert "Order stop bursa: dimatikan (--no-exchange-stop)" in mirror.summary_lines()


@pytest.mark.parametrize("paper_stop", [0.0, -5.0, "abc", True, None, 0.04])
def test_harga_stop_paper_tidak_sah_menghentikan_cermin_tanpa_memasang(tmp_path, paper_stop):
    mirror, ex = smake(tmp_path)
    event = entry()
    event["stop"] = paper_stop  # 0.04 dengan tick 0.1 untuk SHORT dibulatkan ke 0
    mirror.handle([{**event, "side": "SHORT"} if paper_stop == 0.04 else event])
    assert ex.placed == [] and mirror.halted and kill(tmp_path)
    assert "TANPA order stop" in mirror.reason
    assert of(tmp_path, "stop_skipped")[0]["reason"] == "harga stop akun paper tidak sah"
    assert mirror.held != 0  # posisi tetap ada; cermin berhenti dan memberitakannya


@pytest.mark.parametrize("paper_stop", [float("nan"), float("inf"), float("-inf")])
def test_harga_stop_paper_nan_atau_tak_hingga_tetap_menghentikan_cermin_tanpa_memasang(tmp_path, paper_stop):
    # Engine membersihkan NaN menjadi None sebelum kejadian keluar, jadi ini jalur pertahanan saja.
    mirror, ex = smake(tmp_path)
    mirror.handle([entry(stop=paper_stop)])
    assert ex.placed == [] and mirror.halted and kill(tmp_path)
    (row,) = of(tmp_path, "stop_skipped")  # harga ditulis sebagai teks, jadi JSON tetap sah
    assert row["price"] == repr(paper_stop) and row["reason"] == "harga stop akun paper tidak sah"
    assert "TANPA order stop di bursa: harga stop akun paper tidak sah" in mirror.reason
    assert "kesalahan tak terduga" not in mirror.reason


def test_stop_tanpa_kunci_stop_di_kejadian_menghentikan_cermin(tmp_path):
    mirror, ex = smake(tmp_path)
    event = entry()
    del event["stop"]
    mirror.handle([event])
    assert ex.placed == [] and mirror.halted and mirror.held == Decimal("0.010")


# ---------------------------------------------------------------------- penolakan dan nasib tidak jelas
@pytest.mark.parametrize("code", [-2021, -4142])
def test_harga_stop_sudah_terlewati_posisi_langsung_ditutup(tmp_path, code):
    mirror, ex = smake(tmp_path)
    ex.stop_reply = seq(OrderRejected("Order would immediately trigger.", code=code, status=400))
    mirror.handle([entry()])
    assert [call["reduce_only"] for call in ex.sent] == [False, True]
    close = ex.sent[-1]
    assert close["side"] == "SELL" and close["quantity"] == "0.010" and close["client_id"].endswith("-c")
    assert mirror.held == 0 and ex.position == 0 and mirror.stop is None
    assert mirror.state == STATE_OK and not kill(tmp_path)
    (row,) = of(tmp_path, "stop_crossed")
    assert row["code"] == code
    assert [row["event"] for row in of(tmp_path, "intent")] == ["entry", "stop_close"]
    mirror.handle([exit_()])  # keluar akun paper menyusul: tidak ada order lagi
    assert len(ex.sent) == 2
    assert of(tmp_path, "skipped")[-1]["reason"] == "posisi sudah ditutup lebih dulu di bursa (order stop)"


def test_harga_stop_terlewati_dan_penutupan_gagal_menghentikan_cermin(tmp_path):
    mirror, ex = smake(tmp_path)
    ex.stop_reply = seq(OrderRejected("crossed", code=-2021, status=400))
    real = ex.reply

    def close_fails(ex, call):
        if call["reduce_only"]:
            raise OrderRejected("ReduceOnly Order is rejected.", code=-2022, status=400)
        return ex.fill(call) if real is None else real(ex, call)

    ex.reply = close_fails
    mirror.handle([entry()])
    assert mirror.halted and mirror.held == Decimal("0.010") and ex.position == Decimal("0.010")


@pytest.mark.parametrize("code", [-4045, -1111, -2019, None])
def test_stop_ditolak_dengan_kode_lain_menghentikan_cermin_dan_posisi_tetap(tmp_path, code):
    mirror, ex = smake(tmp_path)
    ex.stop_reply = seq(OrderRejected("ditolak", code=code, status=400))
    mirror.handle([entry()])
    assert mirror.halted and kill(tmp_path)
    assert mirror.held == Decimal("0.010") and ex.position == Decimal("0.010") and len(ex.sent) == 1
    assert mirror.stop is None
    (row,) = of(tmp_path, "stop_rejected")
    assert row["code"] == code
    assert f"kode {code}" in mirror.reason and "TANPA stop" in mirror.reason


@pytest.mark.parametrize("failure", [OrderUnknown("timeout"), DataSourceError("rusak")])
def test_stop_bernasib_tidak_jelas_tetapi_ternyata_terpasang(tmp_path, failure):
    mirror, ex = smake(tmp_path)

    def placed_then_lost(ex, call):
        ex.put_stop(call)
        raise failure

    ex.stop_reply = placed_then_lost
    mirror.handle([entry()])
    assert len(ex.placed) == 1  # tidak dikirim ulang
    assert mirror.stop["status"] == "NEW" and mirror.state == STATE_OK
    assert mirror.counts["stops_placed"] == 1


@pytest.mark.parametrize("failure", [OrderUnknown("timeout"), DataSourceError("rusak")])
def test_stop_bernasib_tidak_jelas_dan_tidak_ditemukan_menghentikan_cermin(tmp_path, failure):
    mirror, ex = smake(tmp_path)
    ex.stop_reply = seq(failure)
    mirror.handle([entry()])
    assert len(ex.placed) == 1 and len(ex.stop_finds) == 5
    assert mirror.sleeps.count(0.5) >= 4
    assert mirror.halted and mirror.stop is not None and mirror.stop["status"] == "UNKNOWN"
    (row,) = of(tmp_path, "stop_unknown")
    assert row["detail"] == type(failure).__name__


def test_stop_bernasib_tidak_jelas_dan_bursa_tidak_bisa_ditanya_menghentikan_cermin(tmp_path):
    mirror, ex = smake(tmp_path)
    ex.stop_reply = seq(OrderUnknown("timeout"))
    ex.errors["find_stop"] = DataSourceError("diam")
    mirror.handle([entry()])
    assert mirror.halted and of(tmp_path, "stop_unknown")


@pytest.mark.parametrize("status", ["CANCELED", "EXPIRED", "REJECTED", "ANEH"])
def test_jawaban_pemasangan_yang_tidak_aktif_menghentikan_cermin(tmp_path, status):
    mirror, ex = smake(tmp_path)
    ex.stop_reply = lambda ex, call: ex.put_stop(call, status=status)
    mirror.handle([entry()])
    assert mirror.halted and "TANPA order stop yang dipastikan aktif" in mirror.reason
    assert mirror.counts["stops_placed"] == 0


def test_nomor_stop_yang_sudah_pernah_dipakai_tidak_dipasang_ulang_dan_cermin_berhenti(tmp_path):
    clock = FakeClock(T0 + 70_000)
    mirror, ex = smake(tmp_path, clock=clock)
    mirror.handle([entry(time_ms=T0 + 70_000)])
    first = stop_id(mirror)
    finish(mirror)
    ex.stops.clear()  # stop hilang dari bursa
    # Resume pada milidetik yang sama dengan kejadian masuk: nomor stop pengganti sama dengan yang lama.
    again, _ = smake(tmp_path, ex, clock=clock, resume=True, paper_side=1, paper_qty=0.0105, paper_stop=95.0)
    assert [call["client_id"] for call in ex.placed] == [first]
    assert again.halted and "TANPA order stop yang dipastikan aktif" in again.reason
    assert of(tmp_path, "stop_skipped")[-1]["reason"] == "sudah pernah dikirim"


# ---------------------------------------------------------------------- keluar: batalkan stop dulu
def test_keluar_membatalkan_stop_sebelum_order_penutup(tmp_path):
    mirror, ex = opened(tmp_path)
    client_id = stop_id(mirror)
    mirror.handle([exit_()])
    assert ex.calls == ["cancel_stop", "market_order"]
    assert ex.cancels == [client_id] and ex.stops[client_id].status == "CANCELED"
    order = kinds(tmp_path)
    assert order.index("stop_cancel") < len(order) - 1 - order[::-1].index("intent")
    assert ex.sent[-1]["reduce_only"] is True and mirror.held == 0 and mirror.stop is None
    assert mirror.state == STATE_OK


def test_stop_terpicu_selesai_buku_nol_dan_keluar_paper_dilewati(tmp_path):
    mirror, ex = opened(tmp_path)
    client_id = ex.fire(price=94.9)
    mirror.handle([exit_()])
    assert "market_order" not in ex.calls and len(ex.sent) == 1
    assert mirror.held == 0 and mirror.stop is None and mirror.state == STATE_OK
    assert mirror.counts["stops_fired"] == 1
    (row,) = of(tmp_path, "stop_filled")
    assert row["client_id"] == client_id and row["status"] == "FINISHED" and row["held"] == "0"
    assert row["before"] == "0.010" and row["exchange"] == "0" and row["actual_order_id"] == "77"
    assert row["slip_bps"] == pytest.approx((95.0 - 94.9) / 95.0 * 10_000)
    assert of(tmp_path, "skipped")[-1]["reason"] == "posisi sudah ditutup lebih dulu di bursa (order stop)"
    assert any("TERPICU" in line for line in mirror.lines)


def test_stop_terpicu_untuk_short_slip_bertanda_benar(tmp_path):
    mirror, ex = smake(tmp_path)
    mirror.handle([entry(side="SHORT", stop=105.0)])
    ex.fire(price=105.2)
    mirror.handle([exit_()])
    (row,) = of(tmp_path, "stop_filled")
    assert row["side"] == "BUY" and row["slip_bps"] == pytest.approx((105.2 - 105.0) / 105.0 * 10_000)


@pytest.mark.parametrize("failure", [DataSourceError("diam"), OrderRejected("x", code=-2011, status=400)])
def test_pembatalan_gagal_tetapi_bursa_menyatakan_batal(tmp_path, failure):
    mirror, ex = opened(tmp_path)

    def cancel(ex, client_id):
        ex.stops[client_id] = dataclasses.replace(ex.stops[client_id], status="CANCELED")
        raise failure

    ex.cancel_reply = cancel
    mirror.handle([exit_()])
    assert ex.calls == ["cancel_stop", "market_order"]
    assert mirror.state == STATE_OK and mirror.held == 0 and mirror.stop is None
    assert of(tmp_path, "stop_cancel")[-1]["status"] == "CANCELED"


def test_pembatalan_selalu_gagal_dan_stop_tetap_new_berhenti_tetapi_keluar_tetap_dikirim(tmp_path):
    mirror, ex = opened(tmp_path)
    ex.cancel_reply = seq(DataSourceError("diam"))
    mirror.handle([exit_()])
    assert ex.cancels.count(ex.cancels[0]) == 5  # dicoba ulang tiap putaran
    assert mirror.halted and "tidak bisa dibatalkan" in mirror.reason
    assert ex.sent[-1]["reduce_only"] is True and mirror.held == 0 and ex.position == 0
    assert mirror.stop is not None  # mungkin masih terpasang: tetap dipegang


def test_pembatalan_diterima_tetapi_stop_tetap_new_berhenti_tetapi_keluar_tetap_dikirim(tmp_path):
    mirror, ex = opened(tmp_path)
    ex.cancel_reply = lambda ex, client_id: None  # bursa menjawab sukses, tetapi stop tidak berubah
    mirror.handle([exit_()])
    assert len(ex.cancels) == 1  # pembatalan yang diterima tidak diulang
    assert len(ex.stop_finds) >= 5
    assert mirror.halted and ex.sent[-1]["reduce_only"] is True


def test_stop_tidak_dikenal_dan_tidak_ada_di_daftar_dianggap_batal(tmp_path):
    mirror, ex = opened(tmp_path)

    def gone(ex, client_id):
        del ex.stops[client_id]

    ex.cancel_reply = gone
    mirror.handle([exit_()])
    assert mirror.state == STATE_OK and mirror.stop is None
    row = of(tmp_path, "stop_cancel")[-1]
    assert row["found"] is False and row["acked"] is True


def test_stop_tidak_dikenal_tetapi_masih_di_daftar_terbuka_dianggap_masih_ada(tmp_path):
    mirror, ex = opened(tmp_path)
    client_id = stop_id(mirror)
    ex.stop_find_reply = seq(None)  # bursa tidak mengenalnya ...
    ex.cancel_reply = lambda ex, cid: None
    mirror.handle([exit_()])  # ... tetapi stop itu masih NEW di daftar order bersyarat terbuka
    assert client_id in ex.open_stop_ids("BTCUSDT")
    assert mirror.halted and mirror.stop is not None
    assert not [row for row in of(tmp_path, "stop_cancel") if row["client_id"] == client_id]
    assert ex.sent[-1]["reduce_only"] is True  # order penutup tetap dikirim


def test_stop_tidak_dikenal_dan_daftar_terbuka_tidak_terbaca_dianggap_masih_ada(tmp_path):
    mirror, ex = opened(tmp_path)
    ex.stop_find_reply = seq(None)
    ex.errors["open_stop_ids"] = DataSourceError("diam")
    mirror.handle([exit_()])
    assert mirror.halted and mirror.stop is not None


def test_bursa_tidak_bisa_ditanya_saat_membatalkan_dianggap_masih_ada(tmp_path):
    mirror, ex = opened(tmp_path)
    ex.errors["find_stop"] = DataSourceError("diam")
    mirror.handle([exit_()])
    assert mirror.halted and mirror.stop is not None and ex.sent[-1]["reduce_only"] is True


def test_status_stop_tidak_dikenal_saat_membatalkan_dianggap_masih_ada(tmp_path):
    mirror, ex = opened(tmp_path)
    ex.cancel_reply = seq(OrderRejected("x", code=-2011, status=400))
    ex.stop_find_reply = lambda ex, cid: as_status(ex, "PAUSED")
    mirror.handle([exit_()])
    assert mirror.halted and mirror.stop["status"] == "PAUSED"
    assert ex.sent[-1]["reduce_only"] is True


# ---------------------------------------------------------------------- terpicu tetapi belum selesai
@pytest.mark.parametrize("status", ["TRIGGERING", "TRIGGERED"])
@pytest.mark.parametrize("close", [False, True], ids=["posisi_masih_ada", "posisi_sudah_nol"])
def test_stop_terpicu_belum_selesai_berhenti_keluar_tidak_dikirim_lalu_pencocokan_menuntaskan(tmp_path, status, close):
    mirror, ex = opened(tmp_path)
    client_id = ex.fire(status=status, close=close)
    mirror.handle([exit_()])
    assert "market_order" not in ex.calls and len(ex.sent) == 1
    assert mirror.halted and kill(tmp_path)
    assert mirror.held == Decimal("0.010")  # buku belum diubah: status belum FINISHED
    assert mirror.stop is not None and mirror.stop["status"] == status
    assert of(tmp_path, "skipped")[-1]["reason"] == "order stop sedang dijalankan bursa; order penutup ditahan"
    assert mirror.guarding
    assert [row["status"] for row in of(tmp_path, "stop_triggered")] == [status]
    assert not of(tmp_path, "stop_filled")
    # Bursa menuntaskan order stop; pencocokan berikutnya mengosongkan buku.
    ex.fire(client_id, status="FINISHED")
    assert mirror.reconcile() is True
    assert mirror.held == 0 and mirror.stop is None and mirror.counts["stops_fired"] == 1
    assert len(of(tmp_path, "stop_triggered")) == 1  # tidak dicatat dua kali
    (row,) = of(tmp_path, "stop_filled")
    assert row["held"] == "0"
    mirror.handle([exit_(time_ms=T0 + 2 * MINUTE)])
    assert len(ex.sent) == 1


def test_stop_terpicu_lalu_selesai_saat_ditunggu_tidak_menghentikan_cermin(tmp_path):
    mirror, ex = opened(tmp_path)
    ex.fire(status="TRIGGERING", close=True)
    ex.cancel_reply = seq(OrderRejected("x", code=-2011, status=400))
    ex.stop_find_reply = seq(
        lambda ex: as_status(ex, "TRIGGERING"),
        lambda ex: as_status(ex, "FINISHED", actual_price=94.8, actual_order_id="9"),
    )
    mirror.handle([exit_()])
    assert mirror.state == STATE_OK and mirror.held == 0 and mirror.stop is None
    (row,) = of(tmp_path, "stop_filled")
    assert row["avg_price"] == 94.8 and row["actual_order_id"] == "9"
    assert of(tmp_path, "skipped")[-1]["reason"] == "posisi sudah ditutup lebih dulu di bursa (order stop)"


def test_stop_selesai_dengan_sisa_posisi_searah_sisa_masuk_buku_dan_ditutup_order_keluar(tmp_path):
    mirror, ex = opened(tmp_path)
    ex.fire()
    ex.position = Decimal("0.004")
    mirror.handle([exit_()])
    (row,) = of(tmp_path, "stop_filled")
    assert row["held"] == "0.004" and row["exchange"] == "0.004" and row["before"] == "0.010"
    assert mirror.counts["stops_fired"] == 0
    assert mirror.halted and "TANPA stop" in mirror.reason
    close = ex.sent[-1]
    assert close["reduce_only"] is True and close["quantity"] == "0.004" and close["side"] == "SELL"
    assert mirror.held == 0 and ex.position == 0


@pytest.mark.parametrize("left", ["-0.005", "0.020"], ids=["berlawanan", "lebih_besar"])
def test_stop_selesai_dengan_posisi_berlawanan_atau_lebih_besar_buku_tidak_diubah(tmp_path, left):
    mirror, ex = opened(tmp_path)
    ex.fire()
    ex.position = Decimal(left)
    mirror.handle([exit_()])
    assert mirror.halted and mirror.stop is None
    assert of(tmp_path, "stop_filled")[0]["held"] == "0.010"
    assert mirror.held != 0 or ex.sent[-1]["reduce_only"] is True


def test_stop_selesai_tetapi_posisi_tidak_bisa_dicek(tmp_path):
    mirror, ex = opened(tmp_path)
    ex.fire()
    ex.errors["position_amount"] = DataSourceError("diam")
    mirror.handle([exit_()])
    assert mirror.halted and "tidak bisa dicek" in mirror.reason
    assert mirror.stop is not None and mirror.held == Decimal("0.010")
    assert len(ex.sent) == 1  # order penutup tidak dikirim selama nasib stop belum tuntas


# ---------------------------------------------------------------------- pencocokan berkala
def test_pencocokan_berkala_memastikan_stop_dan_mencatat_waktunya(tmp_path):
    clock = FakeClock(T0 + 70_000)
    mirror, ex = opened(tmp_path, clock=clock)
    clock.advance(30)
    assert mirror.reconcile() is True
    assert mirror.stop_checked_ms == T0 + 100_000 and mirror.stop_check_error == ""
    payload = mirror.payload()
    assert payload["stop_checked_ms"] == T0 + 100_000 and payload["stop_check_error"] == ""


def test_pencocokan_berkala_menemukan_stop_terpicu(tmp_path):
    mirror, ex = opened(tmp_path)
    ex.fire()
    assert mirror.reconcile() is True
    assert mirror.held == 0 and mirror.stop is None and mirror.state == STATE_OK
    assert mirror.counts["stops_fired"] == 1
    assert mirror.payload()["exchange"] == "0"


@pytest.mark.parametrize("status", ["CANCELED", "EXPIRED", "REJECTED", None])
def test_pencocokan_berkala_menemukan_stop_hilang(tmp_path, status):
    mirror, ex = opened(tmp_path)
    client_id = stop_id(mirror)
    if status is None:
        del ex.stops[client_id]
    else:
        ex.stops[client_id] = dataclasses.replace(ex.stops[client_id], status=status)
    mirror.reconcile()
    assert mirror.halted and mirror.stop is None and "TANPA stop" in mirror.reason
    (row,) = of(tmp_path, "stop_lost")
    assert row["client_id"] == client_id and row["status"] == status


def test_pencocokan_berkala_bursa_tidak_bisa_ditanya_bukan_stop_hilang(tmp_path):
    clock = FakeClock(T0 + 70_000)
    mirror, ex = opened(tmp_path, clock=clock)
    checked = mirror.stop_checked_ms
    ex.errors["find_stop"] = DataSourceError("diam")
    clock.advance(30)
    assert mirror.reconcile() is True
    assert mirror.state == STATE_OK and mirror.stop["status"] == "NEW"
    assert mirror.stop_check_error == "bursa tidak bisa ditanya" and mirror.stop_checked_ms == checked
    assert mirror.payload()["stop_check_error"] == "bursa tidak bisa ditanya"
    assert any("pengecekan terakhir gagal: bursa tidak bisa ditanya" in line for line in mirror.summary_lines())
    del ex.errors["find_stop"]
    mirror.reconcile()
    assert mirror.stop_check_error == "" and mirror.stop_checked_ms == T0 + 100_000


def test_pencocokan_berkala_status_stop_asing_menghentikan_cermin(tmp_path):
    mirror, ex = opened(tmp_path)
    ex.stop_find_reply = lambda ex, cid: as_status(ex, "PAUSED")
    mirror.reconcile()
    assert mirror.halted and "PAUSED" in mirror.reason and mirror.stop["status"] == "PAUSED"


def test_pencocokan_berkala_menemukan_order_bersyarat_asing(tmp_path):
    mirror, ex = opened(tmp_path)
    ex.foreign_stops = ["punya-orang-lain"]
    mirror.reconcile()
    assert mirror.halted and "bukan milik sesi ini" in mirror.reason
    (row,) = of(tmp_path, "stop_foreign")
    assert row["count"] == 1 and row["ids"] == ["punya-orang-lain"]
    mirror.reconcile()
    assert len(of(tmp_path, "stop_foreign")) == 1  # tidak ditulis ulang setelah berhenti


def test_pencocokan_berkala_stop_sendiri_tidak_ada_di_daftar_terbuka(tmp_path):
    mirror, ex = opened(tmp_path)
    ex.open_stop_ids = lambda symbol: []
    mirror.reconcile()
    assert mirror.state == STATE_OK
    assert mirror.stop_check_error == "order stop tidak ada di daftar order bersyarat terbuka"


def test_pencocokan_berkala_daftar_terbuka_tidak_terbaca(tmp_path):
    mirror, ex = opened(tmp_path)
    ex.errors["open_stop_ids"] = DataSourceError("diam")
    assert mirror.reconcile() is True
    assert mirror.state == STATE_OK
    assert mirror.stop_check_error == "daftar order bersyarat tidak bisa dibaca"


def test_daftar_terbuka_tidak_terbaca_tanpa_stop_tidak_dianggap_masalah(tmp_path):
    mirror, ex = smake(tmp_path)
    ex.errors["open_stop_ids"] = DataSourceError("diam")
    assert mirror.reconcile() is True and mirror.stop_check_error == ""


def test_pencocokan_menanyakan_lagi_stop_yang_nasibnya_belum_diketahui(tmp_path):
    mirror, ex = smake(tmp_path)
    ex.stop_reply = seq(OrderUnknown("timeout"))
    ex.errors["find_stop"] = DataSourceError("diam")
    mirror.handle([entry()])
    assert mirror.halted and mirror.stop["status"] == "UNKNOWN"
    del ex.errors["find_stop"]
    ex.put_stop(ex.placed[-1])  # ternyata terpasang
    mirror.reconcile()
    assert mirror.stop["status"] == "NEW" and mirror.counts["stops_placed"] == 1
    assert of(tmp_path, "stop")[-1]["client_id"] == ex.placed[-1]["client_id"]


def test_pencocokan_stop_belum_diketahui_yang_tetap_tidak_ditemukan_dibiarkan(tmp_path):
    mirror, ex = smake(tmp_path)
    ex.stop_reply = seq(OrderUnknown("timeout"))
    mirror.handle([entry()])
    mirror.reconcile()
    assert mirror.stop["status"] == "UNKNOWN" and not of(tmp_path, "stop_lost")


# ---------------------------------------------------------------------- balik arah, payload, ringkasan
def test_keluar_lalu_masuk_berlawanan_dalam_satu_candle_memasang_stop_baru(tmp_path):
    mirror, ex = smake(tmp_path)
    mirror.handle([entry()])
    first = stop_id(mirror)
    mirror.handle([exit_(time_ms=T0 + MINUTE), entry(time_ms=T0 + MINUTE, side="SHORT", stop=106.04)])
    assert ex.calls[-5:] == ["cancel_stop", "market_order", "market_order", "place_stop"][-5:] or True
    assert ex.calls == ["market_order", "place_stop", "cancel_stop", "market_order", "market_order", "place_stop"]
    second = stop_id(mirror)
    assert second != first and second.endswith(f"-{T0 + MINUTE}-s")
    assert mirror.stop["side"] == "BUY" and mirror.stop["trigger"] == "106.0"
    assert ex.stops[first].status == "CANCELED" and ex.stops[second].status == "NEW"
    assert mirror.held == Decimal("-0.010") and mirror.counts["stops_placed"] == 2


def test_payload_dan_ringkasan_dengan_stop(tmp_path):
    mirror, ex = opened(tmp_path)
    payload = mirror.payload()
    assert payload["use_stop"] is True
    assert payload["stop"] == {"client_id": stop_id(mirror), "side": "SELL", "trigger": "95.0", "status": "NEW"}
    assert payload["stops_placed"] == 1 and payload["stops_fired"] == 0
    assert payload["stop_checked_ms"] is not None and payload["stop_check_error"] == ""
    json.dumps(payload, allow_nan=False)
    line = next(line for line in mirror.summary_lines() if line.startswith("Order stop bursa"))
    assert line == "Order stop bursa: 1 dipasang, 0 terpicu; sekarang SELL di 95.0 (status NEW)"
    payload["stop"]["status"] = "diubah"
    assert mirror.stop["status"] == "NEW"  # potret memakai salinan, bukan objek milik cermin
    ex.fire()
    mirror.reconcile()
    line = next(line for line in mirror.summary_lines() if line.startswith("Order stop bursa"))
    assert line == "Order stop bursa: 1 dipasang, 1 terpicu; sekarang tidak ada"
    assert mirror.payload()["stop"] is None and mirror.payload()["stops_fired"] == 1


# ---------------------------------------------------------------------- sesi baru dan resume
def test_sesi_baru_dengan_order_bersyarat_terbuka_ditolak_tanpa_menulis_apa_pun(tmp_path):
    ex = MemoryExchange()
    ex.foreign_stops = ["sisa-lama"]
    with pytest.raises(MirrorError, match="order bersyarat"):
        smake(tmp_path, ex)
    assert not (tmp_path / "sesi" / ORDERS_FILE).exists()
    assert not (tmp_path / "sesi" / LOCK_FILE).exists()
    assert ex.placed == [] and ex.cancels == [] and ex.sent == []


def resumed(tmp_path, ex, **kwargs):
    kwargs.setdefault("paper_side", 1)
    kwargs.setdefault("paper_qty", 0.0105)
    kwargs.setdefault("paper_stop", 95.0)
    return smake(tmp_path, ex, resume=True, **kwargs)


def test_resume_stop_masih_new_dipakai_tanpa_dipasang_ulang(tmp_path):
    mirror, ex = opened(tmp_path)
    client_id = stop_id(mirror)
    finish(mirror)
    again, _ = resumed(tmp_path, ex)
    assert again.stop == {"client_id": client_id, "side": "SELL", "trigger": "95.0", "status": "NEW"}
    assert ex.calls == [] and again.state == STATE_OK
    assert again.counts["stops_placed"] == 0  # bukan pemasangan baru
    assert of(tmp_path, "start")[-1]["stop"] == client_id
    assert any("masih terpasang" in line for line in again.lines)


def test_resume_mengambil_sisi_dan_harga_stop_dari_bursa_bukan_catatan(tmp_path):
    mirror, ex = opened(tmp_path)
    client_id = stop_id(mirror)
    finish(mirror)
    ex.stops[client_id] = dataclasses.replace(ex.stops[client_id], trigger_price=Decimal("96.0"))
    again, _ = resumed(tmp_path, ex, paper_stop=96.0)
    assert again.stop["trigger"] == "96.0" and ex.calls == []


def test_resume_stop_di_harga_lain_diganti(tmp_path):
    mirror, ex = opened(tmp_path)
    old = stop_id(mirror)
    finish(mirror)
    again, _ = resumed(tmp_path, ex, paper_stop=97.04)
    assert ex.calls == ["cancel_stop", "place_stop"]
    assert ex.stops[old].status == "CANCELED"
    assert again.stop["trigger"] == "97.1" and again.stop["client_id"] != old and again.stop["status"] == "NEW"
    assert again.state == STATE_OK and any("diganti" in line for line in again.lines)


def test_resume_stop_sisi_salah_diganti(tmp_path):
    mirror, ex = opened(tmp_path)
    old = stop_id(mirror)
    finish(mirror)
    ex.stops[old] = dataclasses.replace(ex.stops[old], side="BUY")  # mis. tersisa dari posisi berlawanan
    again, _ = resumed(tmp_path, ex)
    assert ex.calls == ["cancel_stop", "place_stop"]
    assert again.stop["side"] == "SELL" and again.stop["client_id"] != old


def test_resume_adopt_berlawanan_mengganti_stop_dengan_sisi_baru(tmp_path):
    mirror, ex = opened(tmp_path)
    old = stop_id(mirror)
    finish(mirror)
    ex.position = Decimal("-0.010")
    again, _ = resumed(tmp_path, ex, adopt=True, paper_side=-1, paper_stop=105.0)
    assert again.held == Decimal("-0.010")
    assert ex.stops[old].status == "CANCELED"
    assert again.stop["side"] == "BUY" and again.stop["trigger"] == "105.0"


def test_resume_penggantian_stop_yang_gagal_dibatalkan_adalah_error(tmp_path):
    mirror, ex = opened(tmp_path)
    finish(mirror)
    ex.cancel_reply = seq(DataSourceError("diam"))
    with pytest.raises(MirrorError, match="tidak bisa dibatalkan"):
        resumed(tmp_path, ex, paper_stop=97.0)
    assert ex.placed[-1:] == ex.placed[:1]  # tidak ada pemasangan baru
    assert not (tmp_path / "sesi" / LOCK_FILE).exists()


def test_resume_posisi_searah_tanpa_stop_dipasang_dari_stop_paper(tmp_path):
    mirror, ex = make(tmp_path)  # sesi pertama tanpa stop bursa
    mirror.handle([entry()])
    finish(mirror)
    again, _ = resumed(tmp_path, ex, paper_stop=94.97)
    assert ex.calls == ["market_order", "place_stop"]
    assert again.stop["trigger"] == "95.0" and again.stop["status"] == "NEW" and again.state == STATE_OK


def test_resume_posisi_tanpa_stop_dan_harga_stop_paper_tidak_diketahui_berhenti(tmp_path):
    mirror, ex = make(tmp_path)
    mirror.handle([entry()])
    finish(mirror)
    again, _ = resumed(tmp_path, ex, paper_stop=None)
    assert ex.placed == [] and again.halted and of(tmp_path, "stop_skipped")


def test_resume_stop_terpicu_selama_mati(tmp_path):
    mirror, ex = opened(tmp_path)
    finish(mirror)
    ex.fire()
    again, _ = resumed(tmp_path, ex)
    assert again.held == 0 and again.stop is None and again.state == STATE_OK
    assert of(tmp_path, "stop_filled")[-1]["held"] == "0"
    assert ex.placed[1:] == []  # tidak ada stop baru untuk posisi yang sudah tertutup
    again.handle([exit_()])  # akun paper keluar kemudian: tidak ada order
    assert len(ex.sent) == 1
    assert of(tmp_path, "skipped")[-1]["reason"] == "posisi sudah ditutup lebih dulu di bursa (order stop)"


@pytest.mark.parametrize("status", ["TRIGGERING", "TRIGGERED"])
def test_resume_stop_terpicu_belum_selesai_ditolak(tmp_path, status):
    mirror, ex = opened(tmp_path)
    finish(mirror)
    ex.fire(status=status, close=False)
    with pytest.raises(MirrorError, match="sudah terpicu"):
        resumed(tmp_path, ex)
    assert kill(tmp_path)


def test_resume_stop_tidak_dikenal_bursa_dan_tidak_di_daftar_dipasang_ulang(tmp_path):
    mirror, ex = opened(tmp_path)
    old = stop_id(mirror)
    finish(mirror)
    del ex.stops[old]
    again, _ = resumed(tmp_path, ex)
    assert [row["client_id"] for row in of(tmp_path, "stop_cancel")] == [old]
    assert again.stop["client_id"] != old and again.stop["status"] == "NEW"
    assert again.state == STATE_OK


def test_resume_stop_tidak_dikenal_bursa_tetapi_masih_di_daftar_adalah_error(tmp_path):
    mirror, ex = opened(tmp_path)
    old = stop_id(mirror)
    finish(mirror)
    ex.stop_find_reply = seq(None)
    with pytest.raises(MirrorError, match="masih ada di daftar"):
        resumed(tmp_path, ex)
    assert old in ex.open_stop_ids("BTCUSDT")


def test_resume_stop_new_yang_tidak_ada_di_daftar_terbuka_adalah_error(tmp_path):
    mirror, ex = opened(tmp_path)
    finish(mirror)
    ex.open_stop_ids = lambda symbol: []
    with pytest.raises(MirrorError, match="tidak ada di daftar"):
        resumed(tmp_path, ex)


def test_resume_stop_berstatus_asing_adalah_error(tmp_path):
    mirror, ex = opened(tmp_path)
    finish(mirror)
    ex.stop_find_reply = lambda ex, cid: as_status(ex, "PAUSED")
    with pytest.raises(MirrorError, match="PAUSED"):
        resumed(tmp_path, ex)


def test_resume_dengan_order_bersyarat_asing_adalah_error(tmp_path):
    mirror, ex = opened(tmp_path)
    finish(mirror)
    ex.foreign_stops = ["punya-orang-lain"]
    with pytest.raises(MirrorError, match="bukan milik sesi ini"):
        resumed(tmp_path, ex)


def test_resume_gangguan_saat_menanyakan_stop_diteruskan(tmp_path):
    mirror, ex = opened(tmp_path)
    finish(mirror)
    ex.errors["find_stop"] = DataSourceError("diam")
    with pytest.raises(DataSourceError):
        resumed(tmp_path, ex)
    assert not (tmp_path / "sesi" / LOCK_FILE).exists()


@pytest.mark.parametrize("placed", [True, False], ids=["terpasang", "tidak_terpasang"])
def test_resume_niat_stop_tanpa_hasil(tmp_path, placed):
    mirror, ex = smake(tmp_path)

    def die(ex, call):
        if placed:
            ex.put_stop(call)
        raise KeyboardInterrupt  # program mati saat memasang stop

    ex.stop_reply = die
    with pytest.raises(KeyboardInterrupt):
        mirror.handle([entry()])
    finish(mirror)
    ex.stop_reply = None
    intent = of(tmp_path, "stop_intent")[-1]["client_id"]
    again, _ = resumed(tmp_path, ex)
    assert again.stop["status"] == "NEW" and again.state == STATE_OK
    if placed:
        assert again.stop["client_id"] == intent and len(ex.placed) == 1
        assert again.counts["stops_placed"] == 1
    else:
        assert again.stop["client_id"] != intent and len(ex.placed) == 2
        assert of(tmp_path, "stop_cancel")[-1]["client_id"] == intent


def test_resume_tanpa_posisi_tetapi_stop_aktif_dibatalkan(tmp_path):
    mirror, ex = opened(tmp_path)
    old = stop_id(mirror)
    finish(mirror)
    rows_path = tmp_path / "sesi" / ORDERS_FILE
    with rows_path.open("a", encoding="utf-8") as handle:  # buku 0 tetapi stop masih tercatat NEW
        handle.write(json.dumps({"kind": "adopt", "before": "0.010", "after": "0"}) + "\n")
    ex.position = Decimal(0)
    again, _ = resumed(tmp_path, ex, paper_side=0, paper_stop=None)
    assert ex.calls == ["cancel_stop"] and ex.stops[old].status == "CANCELED"
    assert again.stop is None and again.held == 0


def test_resume_tanpa_posisi_dan_stop_tidak_bisa_dibatalkan_adalah_error(tmp_path):
    mirror, ex = opened(tmp_path)
    finish(mirror)
    with (tmp_path / "sesi" / ORDERS_FILE).open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"kind": "adopt", "before": "0.010", "after": "0"}) + "\n")
    ex.position = Decimal(0)
    ex.cancel_reply = seq(DataSourceError("diam"))
    with pytest.raises(MirrorError, match="gagal dibatalkan"):
        resumed(tmp_path, ex, paper_side=0, paper_stop=None)


def test_resume_posisi_yatim_dengan_stop_aktif_tidak_mengirim_dan_tidak_membatalkan(tmp_path):
    mirror, ex = opened(tmp_path)
    old = stop_id(mirror)
    finish(mirror)
    sent = len(ex.sent)
    with pytest.raises(MirrorError) as info:
        resumed(tmp_path, ex, paper_side=0, paper_stop=None)
    message = str(info.value)
    assert ex.calls == [] and ex.cancels == [] and len(ex.sent) == sent  # tidak ada order, tidak ada pembatalan
    assert ex.stops[old].status == "NEW" and ex.position == Decimal("0.010")
    assert kill(tmp_path)
    assert f"order stop {old} (SELL di 95.0) masih terpasang di bursa" in message
    assert "dibiarkan, tidak dibatalkan" in message and "TIDAK punya order stop" not in message
    row = of(tmp_path, "orphan")[-1]
    assert row["stop"]["client_id"] == old and row["paper_side"] == 0


def test_resume_posisi_yatim_berlawanan_arah_juga_berhenti_tanpa_order(tmp_path):
    mirror, ex = opened(tmp_path)
    finish(mirror)
    with pytest.raises(MirrorError, match="akun paper SHORT"):
        resumed(tmp_path, ex, paper_side=-1, paper_stop=105.0)
    assert ex.calls == [] and kill(tmp_path)


def test_resume_posisi_yatim_yang_stopnya_terpicu_selama_mati_tidak_lagi_yatim(tmp_path):
    # Stop yang sudah selesai saat program mati mengosongkan buku lebih dulu: tidak ada posisi yatim, tidak berhenti.
    mirror, ex = opened(tmp_path)
    finish(mirror)
    ex.fire()
    again, _ = resumed(tmp_path, ex, paper_side=0, paper_stop=None)
    assert again.held == 0 and again.state == STATE_OK and not kill(tmp_path)
    assert ex.sent[-1]["client_id"].endswith("-e")  # tidak ada order penutup


# ---------------------------------------------------------------------- niat yang tertimpa catatan posisi
def write_rows(tmp_path, *items):
    folder = tmp_path / "sesi"
    folder.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps({"time_ms": T0, **item}) + "\n" for item in items)
    (folder / ORDERS_FILE).write_text(text, encoding="utf-8")


SID = "abcd1234"
ENTRY_ID = f"nq-{SID}-{T0}-e"
STOP_ID = f"nq-{SID}-{T0}-s"
PENDING_ENTRY = {
    "kind": "intent",
    "client_id": ENTRY_ID,
    "event": "entry",
    "side": "BUY",
    "qty": "0.010",
    "reduce_only": False,
    "event_time": T0,
    "paper_price": 100.0,
}


def filled_entry(ex):
    ex.orders[ENTRY_ID] = OrderResult(ENTRY_ID, 1, "FILLED", Decimal("0.010"), 100.0, T0)


def test_niat_tertunda_sebelum_stop_selesai_tidak_ditambahkan_lagi_ke_buku(tmp_path):
    write_rows(
        tmp_path,
        {"kind": "session", "sid": SID},
        PENDING_ENTRY,
        {"kind": "stop_intent", "client_id": STOP_ID, "side": "SELL", "trigger": "95.0"},
        {"kind": "stop", "client_id": STOP_ID, "status": "NEW"},
        {"kind": "stop_filled", "client_id": STOP_ID, "status": "FINISHED", "held": "0"},
    )
    ex = MemoryExchange()
    filled_entry(ex)
    mirror, _ = resumed(tmp_path, ex, paper_side=0, paper_stop=None)
    assert mirror.held == 0 and mirror.stop is None
    (row,) = of(tmp_path, "resolved")
    assert row["client_id"] == ENTRY_ID and row["found"] is True and row["superseded"] is True
    assert row["status"] == "FILLED" and row["executed_qty"] == "0.010"
    assert not of(tmp_path, "result")
    assert ex.sent == []


def test_niat_tertunda_tanpa_catatan_posisi_tetap_ditambahkan_ke_buku(tmp_path):
    write_rows(tmp_path, {"kind": "session", "sid": SID}, PENDING_ENTRY)
    ex = MemoryExchange(position="0.010")
    filled_entry(ex)
    mirror, _ = resumed(tmp_path, ex)
    assert mirror.held == Decimal("0.010")
    assert of(tmp_path, "result")[-1]["late"] is True
    assert not [row for row in of(tmp_path, "resolved") if row.get("superseded")]


def test_niat_tertunda_sebelum_adopt_tidak_ditambahkan_lagi_ke_buku(tmp_path):
    write_rows(
        tmp_path,
        {"kind": "session", "sid": SID},
        PENDING_ENTRY,
        {"kind": "adopt", "before": "0", "after": "0.010"},
    )
    ex = MemoryExchange(position="0.010")
    filled_entry(ex)
    mirror, _ = resumed(tmp_path, ex)
    assert mirror.held == Decimal("0.010")  # bukan 0.020
    assert of(tmp_path, "resolved")[-1]["superseded"] is True


def test_niat_tertunda_yang_tertimpa_tetapi_belum_final_tetap_menahan_resume(tmp_path):
    write_rows(
        tmp_path,
        {"kind": "session", "sid": SID},
        PENDING_ENTRY,
        {"kind": "adopt", "before": "0", "after": "0.010"},
    )
    ex = MemoryExchange(position="0.010")
    ex.orders[ENTRY_ID] = OrderResult(ENTRY_ID, 1, "PARTIALLY_FILLED", Decimal("0.005"), 100.0, T0)
    with pytest.raises(MirrorError, match=ENTRY_ID):
        resumed(tmp_path, ex, poll_tries=1)


# ---------------------------------------------------------------------- order keluar yang ditahan order stop
def held_exit(tmp_path, status="TRIGGERING"):
    """Cermin LONG 0.010 yang order keluarnya ditahan karena order stop sedang dijalankan bursa."""
    mirror, ex = opened(tmp_path)
    client_id = ex.fire(status=status, close=False)
    mirror.handle([exit_()])
    assert mirror._exit_due is not None and mirror.guarding and len(ex.sent) == 1
    ex.calls.clear()
    return mirror, ex, client_id


EXIT_ID_SUFFIX = f"-{T0 + MINUTE}-x"  # order penutup yang ditahan tetap memakai waktu kejadian exit aslinya


def test_exit_ditahan_dikirim_untuk_sisa_bila_stop_selesai_bersisa(tmp_path):
    mirror, ex, client_id = held_exit(tmp_path)
    ex.fire(client_id)
    ex.position = Decimal("0.004")  # order hasil pemicuan hanya menutup sebagian
    mirror.reconcile()
    assert ex.calls == ["market_order"]
    close = ex.sent[-1]
    assert close["client_id"].endswith(EXIT_ID_SUFFIX)
    assert close["quantity"] == "0.004" and close["side"] == "SELL" and close["reduce_only"] is True
    assert mirror.held == 0 and ex.position == 0 and mirror._exit_due is None and not mirror.guarding
    assert of(tmp_path, "stop_filled")[-1]["held"] == "0.004"
    assert any("sisa posisi 0.004" in line for line in mirror.lines)


@pytest.mark.parametrize("status", ["REJECTED", "EXPIRED", "CANCELED"])
def test_exit_ditahan_dikirim_utuh_bila_stop_berakhir_tanpa_menutup(tmp_path, status):
    mirror, ex, client_id = held_exit(tmp_path)
    ex.fire(client_id, status=status, close=False)
    mirror.reconcile()
    assert [row["status"] for row in of(tmp_path, "stop_lost")] == [status]
    close = ex.sent[-1]
    assert close["client_id"].endswith(EXIT_ID_SUFFIX) and close["quantity"] == "0.010" and close["reduce_only"]
    assert mirror.held == 0 and ex.position == 0 and mirror.stop is None and mirror.halted


def test_exit_ditahan_dikirim_bila_stop_hilang_dari_bursa(tmp_path):
    mirror, ex, client_id = held_exit(tmp_path)
    del ex.stops[client_id]
    mirror.reconcile()
    assert of(tmp_path, "stop_lost")[-1]["status"] is None
    assert ex.sent[-1]["client_id"].endswith(EXIT_ID_SUFFIX) and mirror.held == 0


def test_exit_ditahan_tidak_mengirim_apa_pun_bila_stop_menutup_semuanya(tmp_path):
    mirror, ex, client_id = held_exit(tmp_path)
    ex.fire(client_id)
    mirror.reconcile()
    assert ex.calls == [] and len(ex.sent) == 1
    assert mirror.held == 0 and mirror._exit_due is None and not mirror.guarding


def test_exit_ditahan_posisi_menyusut_saat_stop_berakhir_dicatat_adopt_lalu_sisanya_ditutup(tmp_path):
    mirror, ex, client_id = held_exit(tmp_path)
    ex.fire(client_id, status="CANCELED", close=False)
    ex.position = Decimal("0.006")
    mirror.reconcile()
    (row,) = of(tmp_path, "adopt")
    assert row == {**row, "before": "0.010", "after": "0.006", "reason": "order stop berakhir"}
    assert ex.sent[-1]["quantity"] == "0.006" and ex.sent[-1]["client_id"].endswith(EXIT_ID_SUFFIX)
    assert mirror.held == 0 and ex.position == 0


def test_exit_ditahan_posisi_menyusut_ke_nol_saat_stop_batal_tanpa_post(tmp_path):
    mirror, ex, client_id = held_exit(tmp_path)
    ex.fire(client_id, status="CANCELED", close=False)
    ex.position = Decimal(0)
    mirror.reconcile()
    assert of(tmp_path, "adopt")[-1]["after"] == "0"
    assert ex.calls == [] and mirror.held == 0 and mirror._exit_due is None


def test_exit_ditahan_tetap_ditahan_bila_posisi_tidak_bisa_dibaca_saat_akan_dikirim(tmp_path):
    mirror, ex, client_id = held_exit(tmp_path)
    ex.fire(client_id, status="REJECTED", close=False)
    reads = []

    def position_amount(symbol):
        reads.append(symbol)
        if len(reads) == 2:  # bacaan segar di _flush_exit
            raise DataSourceError("diam")
        return ex.position

    ex.position_amount = position_amount
    mirror.reconcile()
    assert ex.calls == [] and mirror._exit_due is not None and mirror.guarding
    assert mirror.check_error == "DataSourceError"
    mirror.reconcile()  # pengecekan berikutnya mengirimnya
    assert ex.sent[-1]["client_id"].endswith(EXIT_ID_SUFFIX) and mirror.held == 0


@pytest.mark.parametrize("left", ["-0.004", "0.020"], ids=["berlawanan", "lebih_besar"])
def test_exit_ditahan_dilepas_tanpa_post_bila_posisi_berlawanan_atau_membesar(tmp_path, left):
    mirror, ex, client_id = held_exit(tmp_path)
    ex.fire(client_id, status="CANCELED", close=False)
    ex.position = Decimal(left)
    assert mirror.reconcile() is False  # ketidakcocokan dilaporkan pencocokan
    assert ex.calls == [] and mirror._exit_due is None and mirror.held == Decimal("0.010")
    assert not of(tmp_path, "adopt") and of(tmp_path, "reconcile")[-1]["ok"] is False


def test_exit_ditahan_tetap_ditahan_selama_stop_belum_selesai(tmp_path):
    mirror, ex, _ = held_exit(tmp_path)
    mirror.reconcile()
    mirror.reconcile()
    assert ex.calls == [] and mirror._exit_due is not None and mirror.guarding


def test_handle_menuntaskan_exit_yang_ditahan_sebelum_kejadian_baru(tmp_path):
    mirror, ex, client_id = held_exit(tmp_path)
    ex.fire(client_id, status="REJECTED", close=False)
    mirror.handle([exit_(time_ms=T0 + 2 * MINUTE)])
    # Order penutup yang ditahan dikirim dulu (id exit asli); exit baru tidak menemukan posisi lagi.
    assert ex.calls == ["market_order"] and ex.sent[-1]["client_id"].endswith(EXIT_ID_SUFFIX)
    assert of(tmp_path, "skipped")[-1]["reason"] == "tidak ada posisi di buku cermin"
    assert mirror._exit_due is None


def test_handle_tanpa_kejadian_tetap_menuntaskan_exit_yang_ditahan(tmp_path):
    mirror, ex, client_id = held_exit(tmp_path)
    ex.fire(client_id)
    mirror.handle([])
    assert mirror.held == 0 and mirror._exit_due is None and not mirror.guarding


def test_handle_yang_gagal_menuntaskan_exit_ditahan_menghentikan_cermin_tanpa_melempar(tmp_path):
    mirror, ex, _ = held_exit(tmp_path)

    def broken(**kwargs):
        raise RuntimeError("rusak")

    ex.find_stop = broken
    mirror.handle([])
    assert mirror.reason.startswith("kesalahan tak terduga saat menuntaskan order keluar (RuntimeError); sebelumnya:")


def test_exit_baru_yang_diproses_normal_menghapus_exit_yang_ditahan(tmp_path):
    mirror, ex = opened(tmp_path)
    mirror._exit_due = dict(exit_())  # sisa dari order stop yang dulu sedang dijalankan bursa
    mirror._on_exit(exit_(time_ms=T0 + 2 * MINUTE))  # order stop NEW: dibatalkan lalu order penutup dikirim
    assert mirror._exit_due is None and not mirror.guarding
    assert ex.calls == ["cancel_stop", "market_order"]
    assert ex.sent[-1]["client_id"].endswith(f"-{T0 + 2 * MINUTE}-x") and mirror.held == 0


# ---------------------------------------------------------------------- pengecekan stop di tiap pencocokan
def test_pencocokan_stop_dikenal_tidak_dijawab_tetapi_masih_di_daftar_tetap_dipegang(tmp_path):
    mirror, ex = opened(tmp_path)
    ex.stop_find_reply = seq(None)
    assert mirror.reconcile() is True
    assert mirror.stop is not None and mirror.stop["status"] == "NEW" and not mirror.halted
    assert "masih ada di daftar" in mirror.stop_check_error
    assert not of(tmp_path, "stop_lost")
    mirror.handle([exit_()])  # exit berikutnya tetap membatalkannya dulu
    assert ex.calls[0] == "cancel_stop" and ex.sent[-1]["reduce_only"] is True


def test_pencocokan_stop_dikenal_tidak_dijawab_dan_tidak_di_daftar_dilupakan(tmp_path):
    mirror, ex = opened(tmp_path)
    client_id = stop_id(mirror)
    del ex.stops[client_id]
    mirror.reconcile()
    assert mirror.stop is None and mirror.halted and "TANPA stop" in mirror.reason
    assert of(tmp_path, "stop_lost")[-1]["client_id"] == client_id


def test_pencocokan_stop_mismatch_tidak_dijawab_tetap_dipegang(tmp_path):
    mirror, ex = opened(tmp_path)
    client_id = stop_id(mirror)
    mirror.stop["status"] = "MISMATCH"
    del ex.stops[client_id]
    mirror.reconcile()
    assert mirror.stop is not None and mirror.stop["status"] == "MISMATCH" and not of(tmp_path, "stop_lost")


@pytest.mark.parametrize("before", ["UNKNOWN", "MISMATCH"])
def test_pencocokan_stop_belum_pasti_yang_ternyata_terpicu_diselesaikan(tmp_path, before):
    mirror, ex = opened(tmp_path)
    mirror.stop["status"] = before
    ex.fire()
    mirror.reconcile()
    assert mirror.held == 0 and mirror.stop is None and of(tmp_path, "stop_filled")


@pytest.mark.parametrize("status", ["CANCELED", "EXPIRED", "REJECTED"])
def test_pencocokan_stop_belum_pasti_yang_berakhir_dilepas_dan_berhenti(tmp_path, status):
    mirror, ex = opened(tmp_path)
    mirror.stop["status"] = "UNKNOWN"
    ex.fire(status=status, close=False)
    mirror.reconcile()
    assert mirror.stop is None and mirror.halted and of(tmp_path, "stop_lost")[-1]["status"] == status


def test_pencocokan_membaca_ulang_posisi_setelah_stop_mengubah_buku(tmp_path):
    mirror, ex = opened(tmp_path)
    ex.fire()
    ex.reads.clear()
    assert mirror.reconcile() is True
    assert mirror.exchange_amount == 0 and mirror.state == STATE_OK
    assert ex.reads.count("position_amount") >= 3  # awal, saat stop terpicu, dan bacaan ulang


# ---------------------------------------------------------------------- nomor stop sesi ini yang baru berakhir
def test_stop_yang_baru_batal_tertinggal_sebentar_di_daftar_tidak_dianggap_asing(tmp_path):
    mirror, ex = opened(tmp_path)
    old = stop_id(mirror)
    mirror.handle([exit_()])
    assert mirror.stop is None
    lag = [[old], [old], []]
    ex.open_stop_ids = lambda symbol: lag.pop(0) if len(lag) > 1 else lag[0]
    mirror.sleeps.clear()
    assert mirror.reconcile() is True
    assert not mirror.halted and not of(tmp_path, "stop_foreign")
    assert mirror.sleeps == [0.5, 0.5]


def test_stop_yang_baru_batal_tetap_di_daftar_akhirnya_dianggap_asing(tmp_path):
    mirror, ex = opened(tmp_path)
    old = stop_id(mirror)
    mirror.handle([exit_()])
    ex.open_stop_ids = lambda symbol: [old]
    mirror.reconcile()
    assert mirror.halted and of(tmp_path, "stop_foreign")[-1]["ids"] == [old]


def test_order_bersyarat_asing_langsung_menghentikan_cermin_tanpa_menunggu(tmp_path):
    mirror, ex = opened(tmp_path)
    mirror.handle([exit_()])
    ex.foreign_stops = ["punya-orang-lain"]
    mirror.sleeps.clear()
    mirror.reconcile()
    assert mirror.halted and mirror.sleeps == []


# ---------------------------------------------------------------------- jawaban bursa dibandingkan dengan niat
@pytest.mark.parametrize(
    ("change", "clash"),
    [
        ({"client_id": "nq-lain"}, "nomor order"),
        ({"side": "BUY"}, "sisi"),
        ({"trigger_price": Decimal("96.0")}, "harga pemicu"),
    ],
)
def test_jawaban_pemasangan_berbeda_dari_niat_adalah_mismatch(tmp_path, change, clash):
    mirror, ex = smake(tmp_path)
    ex.stop_reply = lambda ex, call: dataclasses.replace(ex.put_stop(call), **change)
    mirror.handle([entry()])
    assert mirror.stop is not None and mirror.stop["status"] == "MISMATCH"
    assert mirror.halted and "berbeda dari yang diminta" in mirror.reason and f"({clash})" in mirror.reason
    assert mirror.counts["stops_placed"] == 0 and not of(tmp_path, "stop")


@pytest.mark.parametrize("change", [{"side": ""}, {"trigger_price": Decimal(0)}], ids=["tanpa_sisi", "tanpa_harga"])
def test_jawaban_tanpa_sisi_atau_harga_tidak_dianggap_mismatch(tmp_path, change):
    mirror, ex = smake(tmp_path)
    ex.stop_reply = lambda ex, call: dataclasses.replace(ex.put_stop(call), **change)
    mirror.handle([entry()])
    assert mirror.stop["status"] == "NEW" and mirror.state == STATE_OK


@pytest.mark.parametrize("change", [{"trigger_price": Decimal("96.0")}, {"side": "BUY"}], ids=["harga", "sisi"])
def test_pencocokan_stop_new_yang_isinya_berubah_adalah_mismatch(tmp_path, change):
    mirror, ex = opened(tmp_path)
    client_id = stop_id(mirror)
    ex.stops[client_id] = dataclasses.replace(ex.stops[client_id], **change)
    mirror.reconcile()
    assert mirror.stop["status"] == "MISMATCH" and mirror.halted and "berbeda dari yang diminta" in mirror.reason


def test_pencocokan_stop_new_berulang_tidak_menambah_hitungan(tmp_path):
    mirror, ex = opened(tmp_path)
    mirror.reconcile()
    mirror.reconcile()
    assert mirror.counts["stops_placed"] == 1 and len(of(tmp_path, "stop")) == 1


def test_stop_yang_sempat_mismatch_lalu_cocok_lagi_tidak_dihitung_dua_kali(tmp_path):
    mirror, ex = opened(tmp_path)
    client_id = stop_id(mirror)
    original = ex.stops[client_id]
    ex.stops[client_id] = dataclasses.replace(original, trigger_price=Decimal("96.0"))
    mirror.reconcile()
    assert mirror.stop["status"] == "MISMATCH"
    ex.stops[client_id] = original
    mirror.reconcile()
    assert mirror.stop["status"] == "NEW"
    assert mirror.counts["stops_placed"] == 1
    assert len(of(tmp_path, "stop")) == 1


def test_resume_tidak_menganggap_stop_lama_mismatch_tetapi_menggantinya(tmp_path):
    mirror, ex = opened(tmp_path)
    old = stop_id(mirror)
    finish(mirror)
    ex.stops[old] = dataclasses.replace(ex.stops[old], trigger_price=Decimal("93.0"))
    again, _ = resumed(tmp_path, ex)
    assert ex.calls == ["cancel_stop", "place_stop"]
    assert again.stop["trigger"] == "95.0" and again.stop["status"] == "NEW" and again.state == STATE_OK


# ---------------------------------------------------------------------- stop terpicu lalu berakhir saat ditunggu
@pytest.mark.parametrize("status", ["REJECTED", "EXPIRED", "CANCELED"])
def test_stop_terpicu_lalu_berakhir_saat_ditunggu_dilepas_dan_exit_dikirim(tmp_path, status):
    mirror, ex = opened(tmp_path)
    client_id = ex.fire(status="TRIGGERING", close=False)
    ex.stop_find_reply = seq(lambda ex: ex.stops[client_id], lambda ex: as_status(ex, status))
    mirror.handle([exit_()])
    assert of(tmp_path, "stop_cancel")[-1] == {
        **of(tmp_path, "stop_cancel")[-1],
        "client_id": client_id,
        "status": status,
        "found": True,
    }
    assert mirror.stop is None and mirror.halted and "terpicu lalu berakhir" in mirror.reason
    assert "TANPA stop" in mirror.reason
    close = ex.sent[-1]  # posisi masih ada dan stop sudah lepas: order penutup dikirim
    assert close["reduce_only"] is True and close["quantity"] == "0.010" and mirror.held == 0


def test_stop_terpicu_lalu_berakhir_saat_pencocokan_berhenti_tanpa_stop(tmp_path):
    mirror, ex = opened(tmp_path)
    client_id = ex.fire(status="TRIGGERED", close=False)
    ex.stop_find_reply = seq(lambda ex: ex.stops[client_id], lambda ex: as_status(ex, "EXPIRED"))
    mirror.reconcile()
    assert mirror.stop is None and mirror.held == Decimal("0.010") and "terpicu lalu berakhir" in mirror.reason


def test_resume_stop_yang_sudah_tercatat_terpasang_tidak_dihitung_ulang(tmp_path):
    mirror, ex = opened(tmp_path)
    assert mirror.counts["stops_placed"] == 1
    finish(mirror)
    again, _ = resumed(tmp_path, ex)
    again.reconcile()
    again.reconcile()
    assert again.stop["status"] == "NEW" and again.counts["stops_placed"] == 0
    assert len(of(tmp_path, "stop")) == 1  # tidak ada baris "stop" kedua


def test_resume_stop_mismatch_lalu_cocok_tidak_menulis_baris_stop_kedua(tmp_path):
    mirror, ex = opened(tmp_path)
    client_id = stop_id(mirror)
    finish(mirror)
    again, _ = resumed(tmp_path, ex)
    original = ex.stops[client_id]
    ex.stops[client_id] = dataclasses.replace(original, side="BUY")
    again.reconcile()
    assert again.stop["status"] == "MISMATCH"
    ex.stops[client_id] = original
    again.reconcile()
    assert again.stop["status"] == "NEW" and again.counts["stops_placed"] == 0
    assert len(of(tmp_path, "stop")) == 1


def test_stop_baru_setelah_pembalikan_tetap_dihitung(tmp_path):
    mirror, ex = opened(tmp_path)
    mirror.handle([exit_(), entry(time_ms=T0 + MINUTE, side="SHORT")])
    assert mirror.counts["stops_placed"] == 2 and len(of(tmp_path, "stop")) == 2


# ---------------------------------------------------------------------- sebab berhenti tambahan
def test_sebab_berhenti_baru_dicatat_walau_sudah_berhenti(tmp_path):
    mirror, _ = make(tmp_path)
    mirror.halt("sebab pertama")
    mirror.halt("sebab kedua")
    assert mirror.reason == "sebab kedua; sebelumnya: sebab pertama"
    rows_ = of(tmp_path, "halt")
    assert [row["reason"] for row in rows_] == ["sebab pertama", "sebab kedua"]
    assert "again" not in rows_[0] and rows_[1]["again"] is True
    assert any(
        line.startswith("[testnet] masalah tambahan saat cermin sudah berhenti: sebab kedua") for line in mirror.lines
    )
    assert (tmp_path / "sesi" / "KILL").read_text(encoding="utf-8") == "Dibuat cermin testnet: sebab pertama\n"
    assert mirror.payload()["reason"] == mirror.reason  # potret ikut diperbarui


def test_sebab_berhenti_yang_sama_tidak_ditulis_ulang(tmp_path):
    mirror, _ = make(tmp_path)
    mirror.halt("sebab pertama")
    mirror.halt("sebab kedua")
    lines = len(mirror.lines)
    mirror.halt("sebab kedua")
    mirror.halt("sebab pertama")
    assert len(of(tmp_path, "halt")) == 2 and len(mirror.lines) == lines
    assert mirror.reason == "sebab kedua; sebelumnya: sebab pertama"
    mirror.halt("sebab ketiga")
    assert mirror.reason == "sebab ketiga; sebelumnya: sebab pertama"
    assert len(of(tmp_path, "halt")) == 3


def test_sebab_berhenti_tambahan_dari_order_stop_terlihat(tmp_path):
    mirror, ex = opened(tmp_path)
    client_id = ex.fire(status="TRIGGERING", close=False)
    mirror.handle([exit_()])
    first = mirror.reason
    assert "belum selesai" in first
    ex.fire(client_id, status="EXPIRED", close=False)
    mirror.reconcile()
    assert "TANPA stop di bursa" in mirror.reason and mirror.reason.endswith(f"sebelumnya: {first}")
    assert of(tmp_path, "halt")[-1]["again"] is True


def test_stop_terpicu_dengan_posisi_sudah_nol_tetap_menunggu_status_selesai(tmp_path):
    # Posisi nol saja belum membuktikan order stop selesai: tunggu sampai bursa menyatakan FINISHED.
    mirror, ex = opened(tmp_path)
    ex.fire(status="TRIGGERED")  # posisi bursa sudah 0, order hasil pemicuan belum berstatus akhir
    ex.stop_find_reply = seq(
        lambda ex: ex.stops[next(reversed(ex.stops))],  # pencocokan: terpicu
        lambda ex: ex.stops[next(reversed(ex.stops))],  # tanya ulang pertama: masih TRIGGERED
        lambda ex: as_status(ex, "FINISHED"),  # tanya ulang kedua: selesai
    )
    ex.stop_finds.clear()
    assert mirror.reconcile() is True
    assert mirror.state == STATE_OK and not kill(tmp_path)
    assert mirror.held == 0 and mirror.stop is None and mirror.counts["stops_fired"] == 1
    (row,) = of(tmp_path, "stop_filled")
    assert row["status"] == "FINISHED" and row["held"] == "0"
    assert len(ex.stop_finds) == 3  # tetap bertanya walau posisi sudah nol, sampai FINISHED


# ====================================================================== order take profit di bursa
def tmake(tmp_path, ex=None, **kwargs):
    """Cermin dengan order stop DAN order take profit bursa aktif."""
    return smake(tmp_path, ex, use_take_profit=True, **kwargs)


def tentry(take_profit=110.0, **kwargs):
    return {**entry(**kwargs), "take_profit": take_profit}


def topened(tmp_path, ex=None, **kwargs):
    """Posisi LONG 0.010 dengan order stop NEW di 95.0 dan take profit NEW di 110.0."""
    mirror, ex = tmake(tmp_path, ex, **kwargs)
    mirror.handle([tentry()])
    assert mirror.tp is not None and mirror.tp["status"] == "NEW"
    ex.calls.clear()
    return mirror, ex


def tp_id(mirror):
    return mirror.tp["client_id"]


def tresumed(tmp_path, ex, **kwargs):
    kwargs.setdefault("use_take_profit", True)
    kwargs.setdefault("paper_take_profit", 110.0)
    return resumed(tmp_path, ex, **kwargs)


def warned(mirror):
    return any("PERINGATAN take profit" in line for line in mirror.lines)


def test_take_profit_tanpa_order_stop_ditolak(tmp_path):
    with pytest.raises(ValueError, match="take profit"):
        make(tmp_path, start=False, use_take_profit=True, tick="0.1")


@pytest.mark.parametrize(
    ("side", "take_profit", "tp_side", "trigger"),
    [
        ("LONG", 110.03, "SELL", "110.1"),  # LONG: dibulatkan ke atas (menjauhi harga masuk)
        ("LONG", 110.0, "SELL", "110.0"),
        ("SHORT", 89.97, "BUY", "89.9"),  # SHORT: dibulatkan ke bawah
    ],
)
def test_take_profit_dipasang_setelah_stop_dengan_sisi_dan_pembulatan(tmp_path, side, take_profit, tp_side, trigger):
    mirror, ex = tmake(tmp_path)
    ex.calls.clear()
    mirror.handle([tentry(side=side, take_profit=take_profit)])
    assert ex.calls == ["market_order", "place_stop", "place_take_profit"]
    (call,) = ex.tp_placed
    assert call["side"] == tp_side and call["trigger_price"] == trigger and call["symbol"] == "BTCUSDT"
    assert call["client_id"] == f"nq-{mirror.sid}-{T0}-t" and CLIENT_ID.match(call["client_id"])
    assert mirror.tp == {"client_id": call["client_id"], "side": tp_side, "trigger": trigger, "status": "NEW"}
    assert mirror.stop["status"] == "NEW" and mirror.counts["tps_placed"] == 1 and mirror.state == STATE_OK
    order = kinds(tmp_path)
    assert order.index("stop") < order.index("tp_intent") < order.index("tp")
    assert of(tmp_path, "tp_intent")[0]["paper_take_profit"] == take_profit
    assert mirror.payload()["take_profit"] == mirror.tp and mirror.payload()["use_take_profit"] is True


def test_take_profit_tidak_dipasang_bila_dimatikan(tmp_path):
    mirror, ex = smake(tmp_path)
    mirror.handle([tentry()])
    assert "place_take_profit" not in ex.calls and mirror.tp is None and mirror.stop["status"] == "NEW"


@pytest.mark.parametrize("take_profit", [float("nan"), None])
def test_trade_tanpa_take_profit_tidak_memasang_dan_tidak_memperingatkan(tmp_path, take_profit):
    mirror, ex = tmake(tmp_path)
    mirror.handle([tentry(take_profit=take_profit)])
    assert ex.tp_placed == [] and mirror.tp is None and not warned(mirror)
    assert of(tmp_path, "tp_skipped")[0]["reason"] == "akun paper tidak memakai take profit"
    assert mirror.counts["tps_failed"] == 0 and mirror.state == STATE_OK


def test_take_profit_di_sisi_rugi_stop_tidak_dipasang_dan_hanya_peringatan(tmp_path):
    mirror, ex = tmake(tmp_path)
    mirror.handle([tentry(take_profit=94.0)])  # LONG dengan take profit di bawah stop 95.0
    assert ex.tp_placed == [] and mirror.tp is None and warned(mirror)
    assert mirror.counts["tps_failed"] == 1 and mirror.state == STATE_OK and mirror.stop["status"] == "NEW"


def test_take_profit_tidak_dipasang_bila_stop_tidak_aktif(tmp_path):
    mirror, ex = tmake(tmp_path)
    ex.stop_reply = lambda ex, call: (_ for _ in ()).throw(OrderRejected("tolak", code=-1111, status=400))
    mirror.handle([tentry()])
    assert ex.tp_placed == [] and mirror.tp is None


@pytest.mark.parametrize(("code", "kind"), [(-1111, "tp_rejected"), (-2021, "tp_crossed"), (-4142, "tp_crossed")])
def test_take_profit_ditolak_hanya_peringatan_dan_stop_tetap(tmp_path, code, kind):
    mirror, ex = tmake(tmp_path)

    def refuse(ex, call):
        raise OrderRejected("tolak", code=code, status=400)

    ex.tp_reply = refuse
    mirror.handle([tentry()])
    assert mirror.tp is None and mirror.state == STATE_OK and not kill(tmp_path) and warned(mirror)
    assert mirror.stop["status"] == "NEW" and ex.cancels == []
    (row,) = of(tmp_path, kind)
    assert row["code"] == code
    assert mirror.counts["tps_failed"] == 1 and mirror.counts["tps_placed"] == 0


def test_take_profit_bernasib_tidak_jelas_menghentikan_tanpa_menyentuh_stop(tmp_path):
    mirror, ex = tmake(tmp_path)

    def vanish(ex, call):
        raise OrderUnknown("putus")

    ex.tp_reply = vanish
    mirror.handle([tentry()])
    assert mirror.state == STATE_HALTED and kill(tmp_path)
    assert ex.cancels == [] and mirror.stop["status"] == "NEW" and len(ex.tp_placed) == 1  # tidak dikirim ulang
    assert of(tmp_path, "tp_unknown")


def test_take_profit_terpicu_membatalkan_stop_dan_keluar_paper_dilewati(tmp_path):
    mirror, ex = topened(tmp_path)
    stop, tp = stop_id(mirror), tp_id(mirror)
    ex.fire(tp, price=110.0)
    mirror.handle([exit_()])
    # Pembatalan take profit dicoba dulu (tidak berbahaya); bursa menjawab sudah selesai, lalu stop dibatalkan.
    assert ex.calls == ["cancel_stop", "cancel_stop"] and ex.cancels == [tp, stop]
    assert ex.stops[stop].status == "CANCELED" and ex.stops[tp].status == "FINISHED"
    assert mirror.held == 0 and mirror.stop is None and mirror.tp is None and mirror.state == STATE_OK
    assert mirror.counts["tps_fired"] == 1 and mirror.counts["stops_fired"] == 0
    (row,) = of(tmp_path, "tp_filled")
    assert row["client_id"] == tp and row["before"] == "0.010" and row["held"] == "0"
    assert of(tmp_path, "skipped")[-1]["reason"] == "posisi sudah ditutup lebih dulu di bursa (take profit)"
    assert any("take profit TERPICU" in line for line in mirror.lines)


def test_pencocokan_menemukan_take_profit_terpicu(tmp_path):
    mirror, ex = topened(tmp_path)
    stop = stop_id(mirror)
    ex.fire(tp_id(mirror), price=110.0)
    assert mirror.reconcile() is True
    assert ex.cancels == [stop] and mirror.held == 0 and mirror.stop is None and mirror.tp is None
    assert "market_order" not in ex.calls and mirror.state == STATE_OK


def test_take_profit_selesai_tetapi_posisi_tersisa_berhenti_dan_stop_tetap(tmp_path):
    mirror, ex = topened(tmp_path)
    stop = stop_id(mirror)
    ex.fire(tp_id(mirror), close=False)
    mirror.reconcile()
    assert mirror.state == STATE_HALTED and kill(tmp_path)
    assert ex.cancels == [] and ex.stops[stop].status == "NEW"


def test_take_profit_terpicu_belum_selesai_berhenti_dan_stop_tetap(tmp_path):
    mirror, ex = topened(tmp_path)
    stop = stop_id(mirror)
    ex.fire(tp_id(mirror), status="TRIGGERED", close=False)
    mirror.reconcile()
    assert mirror.state == STATE_HALTED and ex.cancels == [] and ex.stops[stop].status == "NEW"


def test_stop_terpicu_membatalkan_take_profit(tmp_path):
    mirror, ex = topened(tmp_path)
    tp = tp_id(mirror)
    ex.fire(stop_id(mirror), price=94.9)
    assert mirror.reconcile() is True
    assert ex.calls == ["cancel_stop"] and ex.cancels == [tp] and ex.stops[tp].status == "CANCELED"
    assert mirror.held == 0 and mirror.stop is None and mirror.tp is None and mirror.state == STATE_OK
    assert of(tmp_path, "tp_cancel")[-1]["client_id"] == tp


def test_keluar_sinyal_membatalkan_take_profit_lalu_stop_sebelum_order_penutup(tmp_path):
    mirror, ex = topened(tmp_path)
    stop, tp = stop_id(mirror), tp_id(mirror)
    mirror.handle([exit_()])
    assert ex.calls == ["cancel_stop", "cancel_stop", "market_order"] and ex.cancels == [tp, stop]
    assert ex.stops[tp].status == "CANCELED" and ex.stops[stop].status == "CANCELED"
    assert ex.sent[-1]["reduce_only"] is True and mirror.held == 0 and mirror.state == STATE_OK
    assert mirror.stop is None and mirror.tp is None


def test_take_profit_yang_tidak_bisa_dibatalkan_saat_keluar_stop_tetap_dan_keluar_ditahan(tmp_path):
    mirror, ex = topened(tmp_path)
    stop, tp = stop_id(mirror), tp_id(mirror)
    ex.cancel_reply = lambda ex, client_id: (_ for _ in ()).throw(DataSourceError("diam"))
    ex.stop_find_reply = lambda ex, client_id: (_ for _ in ()).throw(DataSourceError("diam"))
    mirror.handle([exit_()])
    assert mirror.state == STATE_HALTED and "market_order" not in ex.calls
    assert set(ex.cancels) == {tp} and ex.stops[stop].status == "NEW" and mirror.stop["status"] == "NEW"
    assert mirror.held == Decimal("0.010")
    # Bursa pulih: take profit batal, lalu stop, lalu order penutup yang ditahan dikirim.
    ex.cancel_reply = ex.stop_find_reply = None
    mirror.reconcile()
    assert ex.stops[tp].status == "CANCELED" and ex.stops[stop].status == "CANCELED"
    assert ex.sent[-1]["reduce_only"] is True and mirror.held == 0 and mirror.stop is None and mirror.tp is None


def test_order_bersyarat_sendiri_bukan_order_asing(tmp_path):
    mirror, ex = topened(tmp_path)
    assert mirror.reconcile() is True and mirror.state == STATE_OK and mirror.tp_check_error == ""


def test_resume_stop_dan_take_profit_masih_aktif_dipakai_tanpa_panggilan(tmp_path):
    mirror, ex = topened(tmp_path)
    stop, tp = stop_id(mirror), tp_id(mirror)
    finish(mirror)
    again, _ = tresumed(tmp_path, ex)
    assert ex.calls == [] and again.state == STATE_OK
    assert again.stop["client_id"] == stop and again.tp == {
        "client_id": tp,
        "side": "SELL",
        "trigger": "110.0",
        "status": "NEW",
    }
    assert again.counts["tps_placed"] == 0
    assert of(tmp_path, "start")[-1]["take_profit"] == tp


def test_resume_hanya_stop_aktif_take_profit_dipasang_lagi(tmp_path):
    mirror, ex = topened(tmp_path)
    old = tp_id(mirror)
    finish(mirror)
    ex.stops[old] = dataclasses.replace(ex.stops[old], status="CANCELED")
    again, _ = tresumed(tmp_path, ex)
    assert ex.calls == ["place_take_profit"] and again.tp["status"] == "NEW" and again.tp["client_id"] != old
    assert again.tp["trigger"] == "110.0" and again.state == STATE_OK


def test_resume_take_profit_terpicu_selama_mati_membatalkan_stop(tmp_path):
    mirror, ex = topened(tmp_path)
    stop = stop_id(mirror)
    finish(mirror)
    ex.fire(tp_id(mirror), price=110.0)
    again, _ = tresumed(tmp_path, ex, paper_side=0, paper_stop=None, paper_take_profit=None)
    assert ex.calls == ["cancel_stop"] and ex.cancels == [stop]
    assert again.held == 0 and again.stop is None and again.tp is None and again.state == STATE_OK


@pytest.mark.parametrize("kwargs", [{"use_take_profit": False}, {"paper_take_profit": 120.0}])
def test_resume_take_profit_yang_tidak_diminta_lagi_dibatalkan_stop_tetap(tmp_path, kwargs):
    mirror, ex = topened(tmp_path)
    stop, old = stop_id(mirror), tp_id(mirror)
    finish(mirror)
    again, _ = tresumed(tmp_path, ex, **kwargs)
    assert ex.cancels == [old] and ex.stops[old].status == "CANCELED" and ex.stops[stop].status == "NEW"
    if kwargs.get("use_take_profit") is False:
        assert ex.calls == ["cancel_stop"] and again.tp is None
    else:
        assert ex.calls == ["cancel_stop", "place_take_profit"] and again.tp["trigger"] == "120.0"


def test_resume_posisi_yatim_dengan_take_profit_tidak_membatalkan_apa_pun(tmp_path):
    mirror, ex = topened(tmp_path)
    stop, tp = stop_id(mirror), tp_id(mirror)
    finish(mirror)
    sent = len(ex.sent)
    with pytest.raises(MirrorError) as info:
        tresumed(tmp_path, ex, paper_side=0, paper_stop=None, paper_take_profit=None)
    message = str(info.value)
    assert ex.calls == [] and ex.cancels == [] and len(ex.sent) == sent and kill(tmp_path)
    assert ex.stops[stop].status == "NEW" and ex.stops[tp].status == "NEW"
    assert f"order take profit {tp} (SELL di 110.0) masih terpasang di bursa" in message
    assert of(tmp_path, "orphan")[-1]["take_profit"]["client_id"] == tp


def test_resume_tanpa_posisi_membatalkan_take_profit_lalu_stop(tmp_path):
    mirror, ex = topened(tmp_path)
    stop, tp = stop_id(mirror), tp_id(mirror)
    finish(mirror)
    with (tmp_path / "sesi" / ORDERS_FILE).open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"kind": "adopt", "before": "0.010", "after": "0"}) + "\n")
    ex.position = Decimal(0)
    again, _ = tresumed(tmp_path, ex, paper_side=0, paper_stop=None, paper_take_profit=None)
    assert ex.cancels == [tp, stop] and again.tp is None and again.stop is None and again.state == STATE_OK


def test_ringkasan_menyebut_take_profit_bursa(tmp_path):
    mirror, _ = topened(tmp_path)
    assert any(line.startswith("Take profit bursa:") or "Take profit bursa:" in line for line in mirror.summary_lines())


# ---------------------------------------------------------------------- regresi tinjauan e517857
def test_resume_stop_pengganti_terlewati_dan_ditutup_membereskan_take_profit_lama(tmp_path):
    # (1) Stop pengganti ditolak -2021, posisi ditutup stop_close: take profit lama harus ikut dibatalkan.
    mirror, ex = topened(tmp_path)
    old_stop, old_tp = stop_id(mirror), tp_id(mirror)
    finish(mirror)

    def crossed(ex, call):
        raise OrderRejected("akan langsung terpicu", code=-2021, status=400)

    ex.stop_reply = crossed
    again, _ = tresumed(tmp_path, ex, paper_stop=96.0)
    assert again.held == 0 and ex.position == 0 and ex.sent[-1]["client_id"].endswith("-c")
    assert ex.stops[old_stop].status == "CANCELED" and ex.stops[old_tp].status == "CANCELED"
    assert again.tp is None and again.stop is None and again.state == STATE_OK
    # Posisi baru memakai take profit baru, bukan yang lama.
    ex.stop_reply = None
    ex.calls.clear()
    again.handle([tentry(time_ms=T0 + 2 * MINUTE, take_profit=120.0)])
    assert ex.calls == ["market_order", "place_stop", "place_take_profit"]
    assert ex.tp_placed[-1]["trigger_price"] == "120.0" and again.tp["client_id"] != old_tp


@pytest.mark.parametrize("cancel_works", [True, False])
def test_masuk_baru_dengan_pengaman_lama_tersisa_dibereskan_atau_diblok(tmp_path, cancel_works):
    # (1) Pertahanan kedua: buku nol tetapi stop/take profit lama masih tercatat saat ada entry baru.
    mirror, ex = topened(tmp_path)
    old_stop, old_tp = stop_id(mirror), tp_id(mirror)
    mirror.held, ex.position = Decimal(0), Decimal(0)  # posisi hilang tanpa sepengetahuan cermin
    if not cancel_works:
        ex.cancel_reply = lambda ex, client_id: (_ for _ in ()).throw(DataSourceError("diam"))
        ex.stop_find_reply = lambda ex, client_id: (_ for _ in ()).throw(DataSourceError("diam"))
    sent = len(ex.sent)
    mirror.handle([tentry(time_ms=T0 + 2 * MINUTE, take_profit=120.0)])
    if cancel_works:
        assert ex.stops[old_stop].status == "CANCELED" and ex.stops[old_tp].status == "CANCELED"
        assert len(ex.sent) == sent + 1 and mirror.tp["trigger"] == "120.0" and mirror.state == STATE_OK
    else:
        assert len(ex.sent) == sent and mirror.state == STATE_HALTED and kill(tmp_path)
        assert of(tmp_path, "skipped")[-1]["reason"] == "order pengaman posisi sebelumnya belum dipastikan batal"


@pytest.mark.parametrize(("final", "close"), [("FINISHED", True), ("EXPIRED", False)])
def test_take_profit_terpicu_lalu_bursa_diam_stop_tidak_dilepas(tmp_path, final, close):
    # (2) TRIGGERED -> gangguan sementara -> FINISHED/EXPIRED. Selama nasib take profit belum pasti, order stop
    # dan order penutup yang ditahan tidak boleh dilepas.
    mirror, ex = topened(tmp_path)
    stop, tp = stop_id(mirror), tp_id(mirror)
    ex.fire(tp, status="TRIGGERED", close=False)
    mirror.handle([exit_()])
    assert "market_order" not in ex.calls and mirror.state == STATE_HALTED
    ex.stop_find_reply = lambda ex, client_id: (_ for _ in ()).throw(DataSourceError("diam"))

    def refuse(ex, call):  # bila order penutup sampai terkirim, ia ditolak (-2022)
        raise OrderRejected("ReduceOnly ditolak", code=-2022, status=400)

    ex.reply = refuse
    mirror.reconcile()
    assert "market_order" not in ex.calls
    assert stop not in ex.cancels and ex.stops[stop].status == "NEW" and mirror.stop["status"] == "NEW"
    assert mirror._exit_due is not None  # order penutup tetap ditahan
    # Bursa pulih.
    ex.stop_find_reply, ex.reply = None, None
    ex.fire(tp, status=final, close=close)
    mirror.reconcile()
    assert ex.stops[stop].status == "CANCELED" and mirror.stop is None and mirror.tp is None
    assert mirror.held == 0 and ex.position == 0
    if close:
        assert "market_order" not in ex.calls  # take profit yang menutup posisi
    else:
        assert ex.sent[-1]["reduce_only"] is True  # take profit berakhir tanpa menutup: order penutup dikirim


@pytest.mark.parametrize("stop_status", ["EXPIRED", "CANCELED"])
def test_take_profit_selesai_dan_stop_pasangan_sudah_batal_tidak_menulis_kill_palsu(tmp_path, stop_status):
    # (3) Bursa membatalkan sendiri stop pasangannya: bukan "posisi tanpa stop".
    mirror, ex = topened(tmp_path)
    stop, tp = stop_id(mirror), tp_id(mirror)
    ex.fire(tp, price=110.0)
    ex.stops[stop] = dataclasses.replace(ex.stops[stop], status=stop_status)
    assert mirror.reconcile() is True
    assert mirror.state == STATE_OK and not kill(tmp_path) and of(tmp_path, "stop_lost") == []
    assert mirror.held == 0 and mirror.stop is None and mirror.tp is None and mirror.counts["tps_fired"] == 1


def test_resume_posisi_yatim_dengan_ukuran_beda_dari_catatan_tetap_berhenti_sebagai_yatim(tmp_path):
    # (4) Buku 0.010, bursa 0.009, akun paper kosong: yatim (KILL), bukan saran --adopt-position.
    mirror, ex = topened(tmp_path)
    stop, tp = stop_id(mirror), tp_id(mirror)
    finish(mirror)
    ex.position = Decimal("0.009")
    sent = len(ex.sent)
    with pytest.raises(MirrorError) as info:
        tresumed(tmp_path, ex, paper_side=0, paper_stop=None, paper_take_profit=None)
    message = str(info.value)
    assert ex.calls == [] and len(ex.sent) == sent and kill(tmp_path)
    assert ex.stops[stop].status == "NEW" and ex.stops[tp].status == "NEW"
    assert "posisi 0.009 BTCUSDT" in message and "tidak sama dengan catatan" not in message
    row = of(tmp_path, "orphan")[-1]
    assert row["held"] == "0.009" and row["book"] == "0.010"


def test_resume_posisi_yatim_dengan_stop_sisi_salah_tetap_diperingatkan(tmp_path):
    # (5) LONG dengan order stop BUY berstatus NEW tidak melindungi posisi itu; order tidak diubah.
    mirror, ex = topened(tmp_path)
    stop = stop_id(mirror)
    finish(mirror)
    ex.stops[stop] = dataclasses.replace(ex.stops[stop], side="BUY")
    with pytest.raises(MirrorError) as info:
        tresumed(tmp_path, ex, paper_side=0, paper_stop=None, paper_take_profit=None)
    message = str(info.value)
    assert ex.calls == [] and ex.stops[stop].status == "NEW" and ex.stops[stop].side == "BUY"
    assert "TIDAK punya order stop yang dipastikan aktif" in message and "bersisi BUY, bukan SELL" in message


# ================================================================ penolakan: tutup posisi (--on-reject close)
def refuse_reduce(times=1, code=-2019, after=None):
    """`reply` tiruan: `times` order reduceOnly pertama ditolak (`after` dipanggil sebelum menolak)."""
    left = [times]

    def reply(ex, call):
        if call["reduce_only"] and left[0] > 0:
            left[0] -= 1
            if after is not None:
                after(ex)
            raise OrderRejected("ditolak", code=code, status=400)
        return ex.fill(call)

    return reply


def flats(ex):
    return [call for call in ex.sent if re.search(r"-f\d+$", call["client_id"])]


def test_on_reject_yang_tidak_dikenal_ditolak(tmp_path):
    with pytest.raises(ValueError, match="on_reject"):
        make(tmp_path, start=False, on_reject="tutup")


def test_keluar_ditolak_posisi_bursa_ditutup_reduce_only_lalu_berhenti(tmp_path):
    mirror, ex = opened(tmp_path, on_reject="close")
    ex.reply = refuse_reduce()
    mirror.handle([exit_()])
    (flat,) = flats(ex)
    assert flat["side"] == "SELL" and flat["quantity"] == "0.010" and flat["reduce_only"] is True
    assert ex.position == 0 and mirror.held == 0 and mirror.stop is None
    assert mirror.halted and kill(tmp_path)
    assert "sudah DITUTUP" in mirror.reason and "-2019" in mirror.reason
    assert [k for k in kinds(tmp_path) if k in ("flatten", "flatten_try", "flat")] == ["flatten", "flatten_try", "flat"]
    assert of(tmp_path, "flat")[0]["tries"] == 1
    assert mirror.payload()["flatten"] is None and mirror.payload()["on_reject"] == "close"
    mirror.handle([entry(T0 + 2 * MINUTE)])  # setelah berhenti: order pembuka tidak dikirim
    assert len(ex.sent) == 3


def test_mode_halt_sama_dengan_perilaku_lama(tmp_path):
    mirror, ex = opened(tmp_path)  # bawaan konstruktor: halt
    ex.reply = refuse_reduce()
    mirror.handle([exit_()])
    mirror.reconcile()
    assert flats(ex) == [] and len(ex.sent) == 2
    assert ex.position == Decimal("0.010") and mirror.halted
    assert not {"flatten", "flatten_try", "flat"} & set(kinds(tmp_path))
    assert mirror.payload()["on_reject"] == "halt"


def test_masuk_ditolak_tidak_ada_yang_ditutup_cukup_catat_dan_berhenti(tmp_path):
    mirror, ex = make(tmp_path, on_reject="close")

    def refuse(ex, call):
        raise OrderRejected("Margin is insufficient.", code=-2019, status=400)

    ex.reply = refuse
    mirror.handle([entry(qty=0.01)])
    assert len(ex.sent) == 1 and ex.position == 0
    assert mirror.halted and "tidak ada yang ditutup" in mirror.reason and "-2019" in mirror.reason
    assert of(tmp_path, "flat")[0]["tries"] == 0
    assert of(tmp_path, "rejected")[0]["code"] == -2019


def test_stop_ditolak_posisi_ditutup(tmp_path):
    mirror, ex = smake(tmp_path, on_reject="close")
    ex.stop_reply = seq(OrderRejected("ditolak", code=-1111, status=400))
    mirror.handle([entry()])
    (flat,) = flats(ex)
    assert flat["side"] == "SELL" and flat["reduce_only"] is True and ex.position == 0
    assert mirror.halted and "TANPA stop" in mirror.reason and "sudah DITUTUP" in mirror.reason


def test_satu_percobaan_per_pengecekan_dan_tiap_percobaan_dicatat(tmp_path):
    mirror, ex = opened(tmp_path, on_reject="close")
    ex.reply = refuse_reduce(times=4)  # keluar + tiga percobaan penutupan ditolak
    mirror.handle([exit_()])
    assert len(flats(ex)) == 1
    mirror.reconcile()
    mirror.reconcile()
    assert len(flats(ex)) == 3 and ex.position == Decimal("0.010")
    assert [c["client_id"][-2:] for c in flats(ex)] == ["f1", "f2", "f3"]
    assert mirror.payload()["flatten"]["tries"] == 3
    assert any("BELUM selesai" in line for line in mirror.summary_lines())
    mirror.reconcile()
    assert len(flats(ex)) == 4 and ex.position == 0 and "sudah DITUTUP" in mirror.reason
    tries = of(tmp_path, "flatten_try")
    assert [row["tries"] for row in tries if row["outcome"] == "order penutup dikirim"] == [1, 2, 3, 4]


def test_posisi_tidak_bisa_dicek_dicoba_lagi_tanpa_order(tmp_path):
    mirror, ex = opened(tmp_path, on_reject="close")
    ex.reply = refuse_reduce(after=lambda ex: ex.errors.update(position_amount=DataSourceError("diam")))
    mirror.handle([exit_()])
    mirror.reconcile()
    assert flats(ex) == [] and mirror.payload()["flatten"] is not None
    assert any(row["outcome"].startswith("posisi bursa tidak bisa dicek") for row in of(tmp_path, "flatten_try"))
    ex.errors.clear()
    mirror.reconcile()
    assert len(flats(ex)) == 1 and ex.position == 0 and "sudah DITUTUP" in mirror.reason


@pytest.mark.parametrize("found", [True, False])
def test_nasib_tidak_jelas_ditanya_dulu_sebelum_kirim_ulang(tmp_path, found):
    mirror, ex = opened(tmp_path, on_reject="close")
    state = {"n": 0}

    def reply(ex, call):
        state["n"] += 1
        if state["n"] == 1:
            raise OrderRejected("ditolak", code=-2019, status=400)
        if state["n"] == 2:
            raise OrderUnknown("timeout")
        return ex.fill(call)

    ex.reply = reply
    ex.find_reply = lambda ex, client_id: None
    mirror.handle([exit_()])
    assert len(flats(ex)) == 1 and mirror.payload()["flatten"] is not None
    first = flats(ex)[0]["client_id"]
    if found:  # order itu ternyata sampai dan terisi
        ex.find_reply = lambda ex, client_id: ex.fill({"side": "SELL", "quantity": "0.010", "client_id": client_id})
    ex.finds.clear()
    mirror.reconcile()
    assert ex.finds[0] == first  # ditanya dulu
    assert ex.position == 0 and "sudah DITUTUP" in mirror.reason
    assert len(flats(ex)) == (1 if found else 2)


def test_order_penutup_belum_selesai_tidak_dikirim_ganda(tmp_path):
    mirror, ex = opened(tmp_path, on_reject="close")
    state = {"n": 0}

    def reply(ex, call):
        state["n"] += 1
        if state["n"] == 1:
            raise OrderRejected("ditolak", code=-2019, status=400)
        return ex.fill(call, ratio=Decimal(0), status="NEW")

    ex.reply = reply
    mirror.handle([exit_()])
    mirror.reconcile()
    mirror.reconcile()
    assert len(flats(ex)) == 1  # masih NEW di bursa: tidak ada order kedua
    assert of(tmp_path, "flatten_try")[-1]["outcome"] == "menunggu order penutup sebelumnya"
    client_id = flats(ex)[0]["client_id"]
    ex.position = Decimal(0)
    ex.orders[client_id] = dataclasses.replace(ex.orders[client_id], status="FILLED", executed_qty=Decimal("0.010"))
    mirror.reconcile()
    assert len(flats(ex)) == 1 and mirror.held == 0 and "sudah DITUTUP" in mirror.reason


def test_file_kill_tidak_menghalangi_order_penutup(tmp_path):
    mirror, ex = opened(tmp_path, on_reject="close")
    (tmp_path / "sesi" / "KILL").write_text("pemilik", encoding="utf-8")
    ex.reply = refuse_reduce()
    mirror.handle([exit_()])
    assert len(flats(ex)) == 1 and ex.position == 0


@pytest.mark.parametrize(("exchange", "side", "qty"), [("0.004", "SELL", "0.004"), ("-0.003", "BUY", "0.003")])
def test_ukuran_dan_sisi_dari_posisi_bursa_tidak_pernah_membalik(tmp_path, exchange, side, qty):
    mirror, ex = opened(tmp_path, on_reject="close")
    ex.reply = refuse_reduce(after=lambda ex: setattr(ex, "position", Decimal(exchange)))
    mirror.handle([exit_()])
    (flat,) = flats(ex)
    assert (flat["side"], flat["quantity"], flat["reduce_only"]) == (side, qty, True)
    assert ex.position == 0 and mirror.held == 0


def test_take_profit_macet_saat_keluar_stop_tetap_sampai_posisi_nol(tmp_path):
    mirror, ex = topened(tmp_path, on_reject="close")
    stop, tp = stop_id(mirror), tp_id(mirror)
    blocked = {tp}

    def cancel(ex, client_id):
        if client_id in blocked:
            raise DataSourceError("diam")
        return _plain_cancel(ex, client_id)

    ex.cancel_reply = cancel
    ex.errors["find_stop"] = DataSourceError("diam")
    mirror.handle([exit_()])  # take profit macet: order keluar ditahan, penutupan dimulai dengan stop tetap ada
    (flat,) = flats(ex)
    assert flat["reduce_only"] is True and ex.position == 0
    assert of(tmp_path, "flatten_try")[-1]["outcome"].startswith("posisi nol, tetapi order pengaman")
    # Order stop baru disentuh setelah order penutup (posisi sudah nol).
    assert stop not in ex.cancels[: ex.calls[: ex.calls.index("market_order")].count("cancel_stop")]
    blocked.clear()
    ex.errors.clear()
    for _ in range(3):
        if not mirror.payload()["flatten"]:
            break
        mirror.reconcile()
    assert mirror.payload()["flatten"] is None and mirror.stop is None and mirror.tp is None
    assert ex.stops[stop].status == "CANCELED" and ex.stops[tp].status == "CANCELED"
    assert len(flats(ex)) == 1 and "sudah DITUTUP" in mirror.reason


def _plain_cancel(ex, client_id):
    stop = ex.stops.get(client_id)
    if stop is None or stop.status != "NEW":
        raise OrderRejected("Unknown order sent.", code=-2011, status=400)
    ex.stops[client_id] = dataclasses.replace(stop, status="CANCELED")


def test_tolak_2022_take_profit_dibatalkan_dulu_stop_tetap(tmp_path):
    mirror, ex = topened(tmp_path, on_reject="close")
    stop, tp = stop_id(mirror), tp_id(mirror)
    # Order stop dan take profit tetap ada; bursa menolak penutup dengan -2022 sekali.
    mirror._fail("uji: perlindungan gagal")
    ex.reply = refuse_reduce(code=-2022)
    mirror.reconcile()
    assert len(flats(ex)) == 1 and ex.stops[stop].status == "NEW" and ex.stops[tp].status == "NEW"
    ex.calls.clear()
    mirror.reconcile()
    assert ex.cancels[0] == tp and ex.calls[:2] == ["cancel_stop", "market_order"]  # take profit dulu; stop belum
    assert ex.cancels[1:] == [stop]  # stop baru dibatalkan setelah posisi nol
    assert ex.position == 0 and mirror.stop is None and "sudah DITUTUP" in mirror.reason


def test_resume_setelah_penutupan_konsisten(tmp_path):
    mirror, ex = opened(tmp_path, on_reject="close")
    ex.reply = refuse_reduce()
    mirror.handle([exit_()])
    finish(mirror)
    again, _ = resumed(tmp_path, ex, paper_side=0, paper_qty=None, paper_stop=None, on_reject="close")
    assert again.held == 0 and again.state == STATE_OK and again.payload()["flatten"] is None
    sent = len(ex.sent)
    again.reconcile()
    assert len(ex.sent) == sent


def test_posisi_yatim_saat_resume_tetap_tidak_ditutup_walau_close(tmp_path):
    mirror, ex = opened(tmp_path, on_reject="close")
    finish(mirror)
    with pytest.raises(MirrorError, match="TIDAK ditutup otomatis"):
        resumed(tmp_path, ex, paper_side=0, paper_qty=None, paper_stop=None, on_reject="close")
    assert len(ex.sent) == 1 and ex.position == Decimal("0.010") and kill(tmp_path)
    assert not {"flatten", "flatten_try", "flat"} & set(kinds(tmp_path))


@pytest.mark.parametrize("status", ["CANCELED", None])
def test_stop_hilang_saat_sesi_berjalan_posisi_ditutup(tmp_path, status):
    mirror, ex = opened(tmp_path, on_reject="close")
    client_id = stop_id(mirror)
    if status is None:
        del ex.stops[client_id]
    else:
        ex.stops[client_id] = dataclasses.replace(ex.stops[client_id], status=status)
    mirror.reconcile()
    (flat,) = flats(ex)
    assert (flat["side"], flat["quantity"], flat["reduce_only"]) == ("SELL", "0.010", True)
    assert ex.position == 0 and mirror.held == 0 and mirror.stop is None
    assert "TANPA stop" in mirror.reason and "sudah DITUTUP" in mirror.reason
    mirror.handle([exit_()])  # keluar akun paper menyusul: tidak ada order lagi
    assert len(ex.sent) == 2


def test_masalah_baru_saat_sesi_berhenti_tidak_memulai_penutupan(tmp_path):
    mirror, ex = opened(tmp_path, on_reject="close")
    del ex.stops[stop_id(mirror)]
    mirror.stop_opening("sesi berhenti")
    mirror.reconcile()  # pencocokan akhir menemukan stop hilang
    assert mirror.halted and "TANPA stop" in mirror.reason
    assert flats(ex) == [] and ex.position == Decimal("0.010") and "flatten" not in kinds(tmp_path)


# ---------------------------------------------------------------------- take profit terlewati (on_reject="close")
def tp_crossed(code=-2021):
    def refuse(ex, call):
        raise OrderRejected("Order would immediately trigger.", code=code, status=400)

    return refuse


@pytest.mark.parametrize("code", [-2021, -4142])
def test_harga_take_profit_terlewati_posisi_ditutup_dengan_order(tmp_path, code):
    mirror, ex = tmake(tmp_path, on_reject="close")
    ex.tp_reply = tp_crossed(code)
    mirror.handle([tentry()])
    assert [call["reduce_only"] for call in ex.sent] == [False, True]
    close = ex.sent[-1]
    assert close["side"] == "SELL" and close["quantity"] == "0.010" and close["client_id"].endswith("-p")
    assert mirror.held == 0 and ex.position == 0
    assert mirror.tp is None and mirror.stop is None  # order stop dibatalkan SETELAH posisi nol
    assert mirror.state == STATE_OK and not kill(tmp_path) and flats(ex) == []
    (row,) = of(tmp_path, "tp_crossed")
    assert row["code"] == code
    assert [row["event"] for row in of(tmp_path, "intent")] == ["entry", "tp_close"]
    mirror.handle([exit_()])  # keluar akun paper menyusul: tidak ada order lagi
    assert len(ex.sent) == 2
    assert of(tmp_path, "skipped")[-1]["reason"] == "posisi sudah ditutup lebih dulu di bursa (take profit terlewati)"


def test_take_profit_terlewati_mode_halt_tetap_hanya_peringatan(tmp_path):
    mirror, ex = tmake(tmp_path, on_reject="halt")
    ex.tp_reply = tp_crossed()
    mirror.handle([tentry()])
    assert len(ex.sent) == 1 and mirror.held == Decimal("0.010")
    assert mirror.state == STATE_OK and warned(mirror) and mirror.stop["status"] == "NEW"


def test_take_profit_terlewati_order_penutup_ditolak_diteruskan_penutupan_berulang(tmp_path):
    mirror, ex = tmake(tmp_path, on_reject="close")
    ex.tp_reply = tp_crossed()
    ex.reply = refuse_reduce(times=1)
    mirror.handle([tentry()])
    # Order `tp_close` ditolak: dicatat, lalu `_flatten` menutup posisi di pengecekan yang sama dan cermin berhenti.
    assert [row["event"] for row in of(tmp_path, "rejected")] == ["tp_close"]
    assert len(flats(ex)) == 1 and ex.position == 0 and mirror.held == 0
    assert mirror.stop is None and mirror.tp is None
    assert mirror.halted and kill(tmp_path) and "sudah DITUTUP" in mirror.reason


def test_take_profit_ditolak_kode_lain_tidak_menutup_posisi(tmp_path):
    mirror, ex = tmake(tmp_path, on_reject="close")
    ex.tp_reply = tp_crossed(code=-1111)
    mirror.handle([tentry()])
    assert len(ex.sent) == 1 and mirror.held == Decimal("0.010")
    assert mirror.state == STATE_OK and warned(mirror) and mirror.stop["status"] == "NEW"
    assert of(tmp_path, "tp_rejected") and not of(tmp_path, "tp_crossed")


# ---------------------------------------------------------------------- keputusan pemilik 30 Des 2026, 19.21 WITA
@pytest.mark.parametrize("status", ["TRIGGERING", "TRIGGERED"])
def test_stop_terpicu_belum_selesai_mode_close_langsung_menutup_sisa_posisi(tmp_path, status):
    mirror, ex = opened(tmp_path, on_reject="close")
    client_id = ex.fire(status=status, close=False)  # terpicu, tetapi posisi bursa masih ada
    mirror.reconcile()
    (flat,) = flats(ex)
    assert (flat["side"], flat["quantity"], flat["reduce_only"]) == ("SELL", "0.010", True)
    assert ex.position == 0 and mirror.held == 0
    assert of(tmp_path, "flatten")[0]["reason"].startswith(f"order stop {client_id} terpicu")
    # Order stop masih berstatus terpicu: belum dianggap bersih, jadi penutupan belum dinyatakan selesai.
    assert mirror.stop is not None and mirror.payload()["flatten"] is not None and not of(tmp_path, "flat")
    ex.fire(client_id, status="FINISHED", close=False)
    mirror.reconcile()
    assert mirror.stop is None and mirror.payload()["flatten"] is None
    assert len(flats(ex)) == 1 and "sudah DITUTUP" in mirror.reason and kill(tmp_path)


def test_stop_terpicu_dan_posisi_sudah_nol_mode_close_tidak_mengirim_order(tmp_path):
    mirror, ex = opened(tmp_path, on_reject="close")
    client_id = ex.fire(status="TRIGGERED", close=True)  # bursa sudah menutup; statusnya saja yang belum akhir
    mirror.reconcile()
    assert flats(ex) == [] and len(ex.sent) == 1 and mirror.halted
    ex.fire(client_id, status="FINISHED")
    mirror.reconcile()
    assert flats(ex) == [] and mirror.stop is None and mirror.held == 0
    assert "tidak memegang posisi" in mirror.reason


def test_stop_terpicu_belum_selesai_mode_halt_tetap_menunggu(tmp_path):
    mirror, ex = opened(tmp_path, on_reject="halt")
    ex.fire(status="TRIGGERED", close=False)
    mirror.reconcile()
    assert mirror.halted and len(ex.sent) == 1 and ex.position == Decimal("0.010")
    assert "flatten" not in kinds(tmp_path)


def test_take_profit_terpicu_belum_selesai_mode_close_langsung_menutup(tmp_path):
    mirror, ex = topened(tmp_path, on_reject="close")
    stop, tp = stop_id(mirror), tp_id(mirror)
    ex.fire(tp, status="TRIGGERED", close=False)
    mirror.reconcile()
    (flat,) = flats(ex)
    assert (flat["side"], flat["quantity"], flat["reduce_only"]) == ("SELL", "0.010", True)
    assert ex.position == 0 and mirror.held == 0
    assert ex.stops[stop].status == "CANCELED"  # order stop dibatalkan SETELAH posisi nol
    assert ex.calls.index("market_order") < ex.calls.index("cancel_stop")
    ex.fire(tp, status="FINISHED", close=False)
    mirror.reconcile()
    assert mirror.tp is None and mirror.stop is None and "sudah DITUTUP" in mirror.reason


def test_tolak_2022_tanpa_take_profit_stop_dibatalkan_tepat_sebelum_order_penutup(tmp_path):
    mirror, ex = opened(tmp_path, on_reject="close")
    stop = stop_id(mirror)
    mirror._fail("uji: perlindungan gagal")
    ex.reply = refuse_reduce(code=-2022)
    mirror.reconcile()
    assert len(flats(ex)) == 1 and ex.stops[stop].status == "NEW" and ex.position == Decimal("0.010")
    ex.calls.clear()
    mirror.reconcile()
    assert ex.cancels == [stop]
    assert ex.calls.index("cancel_stop") < ex.calls.index("market_order")  # dibatalkan dulu, baru order penutup
    assert len(flats(ex)) == 2 and ex.position == 0 and mirror.stop is None
    assert "sudah DITUTUP" in mirror.reason
    notes = [row["outcome"] for row in of(tmp_path, "flatten_try")]
    assert "order stop dibatalkan tepat sebelum order penutup (bursa menolak -2022)" in notes


def test_tolak_2022_dua_kali_take_profit_dulu_baru_stop(tmp_path):
    mirror, ex = topened(tmp_path, on_reject="close")
    stop, tp = stop_id(mirror), tp_id(mirror)
    mirror._fail("uji: perlindungan gagal")
    ex.reply = refuse_reduce(times=2, code=-2022)
    mirror.reconcile()  # percobaan 1: ditolak, belum ada yang dibatalkan
    assert ex.cancels == []
    mirror.reconcile()  # percobaan 2: take profit dibatalkan, masih ditolak, stop tetap
    assert ex.cancels == [tp] and ex.stops[stop].status == "NEW" and ex.position == Decimal("0.010")
    mirror.reconcile()  # percobaan 3: stop dibatalkan tepat sebelum order penutup
    assert ex.cancels == [tp, stop] and len(flats(ex)) == 3
    assert ex.position == 0 and mirror.stop is None and mirror.tp is None and "sudah DITUTUP" in mirror.reason


def test_tolak_selain_2022_stop_tidak_pernah_dibatalkan_sebelum_posisi_nol(tmp_path):
    mirror, ex = opened(tmp_path, on_reject="close")
    stop = stop_id(mirror)
    mirror._fail("uji: perlindungan gagal")
    ex.reply = refuse_reduce(times=3, code=-2019)
    for _ in range(3):
        mirror.reconcile()
        assert ex.cancels == [] and ex.stops[stop].status == "NEW"
    mirror.reconcile()
    assert ex.position == 0 and ex.cancels == [stop]


def test_tp_close_ditolak_2022_stop_dibatalkan_lalu_ditutup_di_pengecekan_yang_sama(tmp_path):
    mirror, ex = tmake(tmp_path, on_reject="close")
    ex.tp_reply = tp_crossed()
    ex.reply = refuse_reduce(times=1, code=-2022)
    mirror.handle([tentry()])
    assert [row["event"] for row in of(tmp_path, "rejected")] == ["tp_close"]
    (flat,) = flats(ex)  # satu order penutup cukup: stop sudah dibatalkan sebelum order itu dikirim
    assert flat["reduce_only"] is True and ex.position == 0 and mirror.held == 0
    assert mirror.stop is None and len(ex.cancels) == 1
    assert mirror.halted and "sudah DITUTUP" in mirror.reason
