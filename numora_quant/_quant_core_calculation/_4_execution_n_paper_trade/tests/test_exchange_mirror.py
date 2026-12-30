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


def make(
    tmp_path, ex=None, *, clock=None, start=True, resume=False, adopt=False, paper_side=0, paper_qty=None, **kwargs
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
        mirror.start(resume=resume, adopt=adopt, paper_side=paper_side, paper_qty=paper_qty)
    return mirror, ex


def entry(time_ms=T0, side="LONG", qty=0.0105, price=100.0):
    return {"type": "entry", "time_ms": time_ms, "side": side, "qty": qty, "ref_price": price, "fill_price": price}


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


@pytest.mark.parametrize("method", ["hedge_mode", "position_amount", "open_order_count", "available_balance"])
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
def test_resume_menutup_posisi_yang_tidak_dipegang_akun_paper(tmp_path, paper_side):
    mirror, ex = make(tmp_path)
    mirror.handle([entry(qty=0.01)])
    finish(mirror)
    again, _ = make(tmp_path, ex, resume=True, paper_side=paper_side)
    close = ex.sent[-1]
    assert close["side"] == "SELL" and close["quantity"] == "0.010" and close["reduce_only"] is True
    assert close["client_id"].endswith("-o") and CLIENT_ID.match(close["client_id"])
    assert again.held == 0 and ex.position == 0


def test_resume_gagal_menutup_posisi_yatim_adalah_error(tmp_path):
    mirror, ex = make(tmp_path)
    mirror.handle([entry(qty=0.01)])
    finish(mirror)

    def refuse(ex, call):
        raise OrderRejected("ReduceOnly Order is rejected.", code=-2022, status=400)

    ex.reply = refuse
    with pytest.raises(MirrorError):
        make(tmp_path, ex, resume=True, paper_side=0)
    assert ex.position == Decimal("0.010")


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
