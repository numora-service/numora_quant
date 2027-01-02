"""Tiket order manual: pemeriksaan isian, urutan catat lalu kirim, dan pagar uang asli. Tanpa jaringan."""

from __future__ import annotations

import json
from decimal import Decimal
from urllib.parse import parse_qsl, urlsplit

import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io.base import DataSourceError
from numora_quant._quant_core_calculation._1_data_n_research.io.binance_client import RegionBlockedError
from numora_quant._quant_core_calculation._1_data_n_research.io.binance_real import (
    ENV_REAL_ENABLE,
    ENV_REAL_KEY,
    ENV_REAL_SECRET,
    REAL_REST_BASE,
    RealMoneyClient,
)
from numora_quant._quant_core_calculation._1_data_n_research.io.binance_signed import (
    ENV_KEY,
    ENV_SECRET,
    Credentials,
    CredentialsError,
    LiveTradingBlocked,
    OrderRejected,
    OrderResult,
    OrderUnknown,
    SignedClient,
    StopResult,
)
from numora_quant._quant_core_calculation._1_data_n_research.tests._binance_fakes import FakeResponse
from numora_quant._quant_core_calculation._1_data_n_research.tests.test_binance_signed import SignedFakeSession
from numora_quant._quant_core_calculation._2_strategy.risk.models import SymbolFilters
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import manual_orders as mo

RULES = SymbolFilters.from_dict(
    {
        "symbol": "BTCUSDT",
        "tick_size": "0.1",
        "step_size": "0.001",
        "min_qty": "0.001",
        "min_notional": "100",
        "max_qty": "1000",
    }
)
MARK = Decimal("95000")
NOW = 1_798_850_000.0
FORM = {
    "symbol": "btcusdt",
    "side": "BUY",
    "kind": "MARKET",
    "size": "0.002",
    "unit": "base",
    "price": "",
    "post_only": False,
    "reduce_only": False,
    "max_notional": "500",
}


def ticket(**changes):
    return mo.build_ticket({**FORM, **changes}, account="demo", filters=RULES, mark_price=MARK, now_s=NOW)


class FakeClient:
    """Bursa tiruan: mencatat tiap panggilan dan menjawab sesuai isian."""

    def __init__(self, journal=None):
        self.calls: list[tuple[str, dict]] = []
        self.hedge = False
        self.amount = "0"
        self.send_error: Exception | None = None
        self.find: OrderResult | None | Exception = None
        self.cancel_error: Exception | None = None
        self.journal = journal
        self.journal_at_send: list[dict] = []
        self.stops: list[dict] = []
        self.stop_error: dict[str, Exception] = {}  # per jenis: "STOP_MARKET" / "TAKE_PROFIT_MARKET" / "cancel"
        self.stop_found: StopResult | None = None
        self.fills = True  # order market mengubah posisi

    def hedge_mode(self):
        self.calls.append(("hedge_mode", {}))
        return self.hedge

    def mark_price(self, symbol):
        self.calls.append(("mark_price", {"symbol": symbol}))
        return MARK

    def available_balance(self, asset="USDT"):
        return Decimal("1234.567")

    def positions(self, symbol):
        if Decimal(self.amount) == 0:
            return []
        return [
            {
                "symbol": symbol,
                "positionSide": "BOTH",
                "positionAmt": self.amount,
                "entryPrice": "94000.0",
                "markPrice": "95000.00000000",
                "unRealizedProfit": "2.00000000",
                "liquidationPrice": "0",
                "notional": "190.00000000",
            }
        ]

    def open_orders(self, symbol):
        return [
            {
                "orderId": 9,
                "side": "SELL",
                "type": "LIMIT",
                "timeInForce": "GTX",
                "reduceOnly": True,
                "price": "99000.0",
                "origQty": "0.002",
                "executedQty": "0",
                "status": "NEW",
                "time": 1_798_850_000_000,
            }
        ]

    def find_order(self, *, symbol, client_id):
        self.calls.append(("find_order", {"client_id": client_id}))
        if isinstance(self.find, Exception):
            raise self.find
        return self.find

    def _order(self, name, params):
        self.calls.append((name, params))
        if self.journal is not None and self.journal.exists():
            self.journal_at_send = [json.loads(line) for line in self.journal.read_text().splitlines()]
        if self.send_error is not None:
            raise self.send_error
        filled = params["quantity"] if name == "market_order" else "0"
        status = "FILLED" if name == "market_order" else "NEW"
        if name == "market_order" and self.fills:
            signed = Decimal(params["quantity"]) * (1 if params["side"] == "BUY" else -1)
            self.amount = str(Decimal(self.amount) + signed)
        return OrderResult(params["client_id"], 501, status, Decimal(filled), 0.0, 1)

    def market_order(self, **params):
        return self._order("market_order", params)

    def limit_order(self, **params):
        return self._order("limit_order", params)

    def cancel_order(self, *, symbol, order_id):
        self.calls.append(("cancel_order", {"order_id": order_id}))
        if self.cancel_error is not None:
            raise self.cancel_error
        return OrderResult("x", order_id, "CANCELED", Decimal(0), 0.0, 1)

    def open_stops(self, symbol):
        self.calls.append(("open_stops", {"symbol": symbol}))
        if "read" in self.stop_error:
            raise self.stop_error["read"]
        return [dict(row) for row in self.stops]

    def find_stop(self, *, client_id):
        self.calls.append(("find_stop", {"client_id": client_id}))
        return self.stop_found

    def _stop(self, kind, params):
        self.calls.append((kind, params))
        if self.journal is not None and self.journal.exists():
            self.journal_at_send = [json.loads(line) for line in self.journal.read_text().splitlines()]
        if kind in self.stop_error:
            raise self.stop_error[kind]
        row = {
            "clientAlgoId": params["client_id"],
            "orderType": kind,
            "side": params["side"],
            "triggerPrice": params["trigger_price"],
            "closePosition": True,
            "quantity": "0",
            "algoStatus": "NEW",
            "createTime": 1_798_850_000_000,
        }
        self.stops.append(row)
        return StopResult(params["client_id"], 7, "NEW", Decimal(params["trigger_price"]), "", 0.0, 1, params["side"])

    def place_stop(self, **params):
        return self._stop("STOP_MARKET", params)

    def place_take_profit(self, **params):
        return self._stop("TAKE_PROFIT_MARKET", params)

    def cancel_stop(self, *, client_id):
        self.calls.append(("cancel_stop", {"client_id": client_id}))
        if "cancel" in self.stop_error:
            raise self.stop_error["cancel"]
        self.stops = [row for row in self.stops if row["clientAlgoId"] != client_id]

    def names(self):
        return [name for name, _ in self.calls]

    def sent(self, name):
        return [params for called, params in self.calls if called == name]


@pytest.fixture
def desk(tmp_path):
    clock = {"now": NOW}
    client = FakeClient(tmp_path / "demo" / mo.JOURNAL_NAME)
    made = mo.ManualDesk("demo", client, folder=tmp_path, filters=lambda s, k: RULES, now=lambda: clock["now"])
    return made, client, clock


def journal(desk):
    path = desk.journal_path
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


# ---------------------------------------------------------------------- pemeriksaan isian
def test_order_market_dalam_koin_dibulatkan_ke_bawah_dan_nilainya_ditaksir_dari_mark_price():
    made = ticket(size="0.0029")
    assert (made.symbol, made.side, made.kind, made.quantity) == ("BTCUSDT", "BUY", "MARKET", Decimal("0.002"))
    assert made.price is None and made.time_in_force == "" and made.notional == Decimal("190.000")
    assert any("dibulatkan ke bawah" in note for note in made.notes)
    assert made.summary() == "Long (beli) 0.002 BTCUSDT MARKET, nilai sekitar 190.00 USDT"
    assert made.client_id.startswith("nm-d-") and len(made.client_id) <= 36


def test_ukuran_dalam_usdt_diubah_ke_koin_dan_tidak_pernah_dibulatkan_ke_atas():
    made = ticket(size="300", unit="quote")
    assert made.quantity == Decimal("0.003") and made.notional <= Decimal("300")
    made = ticket(size="300", unit="quote", kind="LIMIT", price="80000", side="BUY")
    assert made.quantity == Decimal("0.003") and made.notional == Decimal("240.000")  # 300/80000 = 0.00375


def test_harga_limit_dibulatkan_ke_arah_yang_tidak_merugikan_dan_post_only_jadi_gtx():
    buy = ticket(kind="LIMIT", price="94000.19", side="BUY")
    sell = ticket(kind="LIMIT", price="96000.11", side="SELL", post_only=True)
    assert buy.price == Decimal("94000.1") and buy.time_in_force == "GTC"
    assert sell.price == Decimal("96000.2") and sell.time_in_force == "GTX"
    assert "LIMIT @ 96000.2 (post only)" in sell.summary()
    assert ticket(kind="MARKET", post_only=True).time_in_force == ""


def test_order_limit_yang_melewati_harga_pasar_diberi_peringatan():
    assert any("LANGSUNG terisi" in note for note in ticket(kind="LIMIT", price="95000", side="BUY").notes)
    assert any("LANGSUNG terisi" in note for note in ticket(kind="LIMIT", price="94999.9", side="SELL").notes)
    assert any("ditolak bursa" in n for n in ticket(kind="LIMIT", price="96000", side="BUY", post_only=True).notes)
    assert not any("LANGSUNG" in note for note in ticket(kind="LIMIT", price="94000", side="BUY").notes)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"size": ""}, "Ukuran belum diisi"),
        ({"size": "0,002"}, "pakai titik"),
        ({"size": "1,000"}, "pakai titik"),
        ({"size": "-1"}, "angka positif"),
        ({"size": "1e3"}, "angka positif"),
        ({"size": "0"}, "lebih dari 0"),
        ({"size": "0.0009"}, "terlalu kecil"),
        ({"size": "0.001"}, "di bawah minimum bursa"),
        ({"size": "0.006"}, "melebihi batas per order"),
        ({"size": "2000", "max_notional": "999999999"}, "batas bursa per order"),
        ({"max_notional": ""}, "Batas nilai per order belum diisi"),
        ({"kind": "LIMIT"}, "Harga limit belum diisi"),
        ({"kind": "LIMIT", "price": "95,000"}, "pakai titik"),
        ({"kind": "LIMIT", "price": "0.01", "side": "BUY"}, "kelipatan harga terkecil"),
        ({"kind": "STOP"}, "Market atau Limit"),
        ({"side": "LONG"}, "Long atau Short"),
        ({"symbol": "BTC/USDT"}, "Simbol"),
        ({"symbol": "ETHUSDT"}, "Aturan bursa"),
        ({"unit": "lot"}, "Satuan"),
    ],
)
def test_isian_yang_tidak_sah_ditolak_dengan_alasan(changes, message):
    with pytest.raises(mo.TicketError, match=message):
        ticket(**changes)


def test_angka_yang_dikirim_tidak_pernah_berbentuk_notasi_ilmiah(desk):
    made, client, _ = desk
    assert mo.plain(Decimal("9.4E+4")) == "94000" and mo.plain(Decimal("1E+3")) == "1000"
    assert mo.plain(Decimal("1E-7")) == "0.0000001"  # `str` akan menulis 1E-7
    big = made.review({**FORM, "kind": "LIMIT", "price": "90000", "size": "1000", "reduce_only": True})
    assert made.submit(big).ok
    sent = client.calls[-1][1]
    assert "E" not in sent["price"] + sent["quantity"]
    assert (float(sent["price"]), float(sent["quantity"])) == (90000.0, 1000.0)
    assert "E+" not in json.dumps(journal(made)[0])


def test_reduce_only_melewati_batas_nilai_tetapi_tetap_tunduk_aturan_jumlah():
    made = ticket(size="0.001", reduce_only=True, max_notional="")  # 95 USDT: di bawah minimum, tanpa batas
    assert made.reduce_only and made.quantity == Decimal("0.001") and "reduce only" in made.summary()
    assert ticket(size="0.5", reduce_only=True).notional == Decimal("47500.0")  # di atas batas 500: boleh
    with pytest.raises(mo.TicketError, match="terlalu kecil"):
        ticket(size="0.0001", reduce_only=True)


def test_batas_bawaan_dari_environment_dan_akun_tidak_dikenal():
    assert mo.default_max_notional({}) == Decimal("500")
    assert mo.default_max_notional({mo.ENV_MAX_NOTIONAL: "150"}) == Decimal("150")
    assert mo.default_max_notional({mo.ENV_MAX_NOTIONAL: "banyak"}) == Decimal("500")
    with pytest.raises(mo.TicketError):
        mo.build_ticket(FORM, account="spot", filters=RULES, mark_price=MARK, now_s=NOW)
    with pytest.raises(mo.TicketError, match="Mark price"):
        mo.build_ticket(FORM, account="demo", filters=RULES, mark_price=Decimal(0), now_s=NOW)


# ---------------------------------------------------------------------- kirim
def test_niat_order_ditulis_ke_jurnal_sebelum_order_dikirim_lalu_hasilnya_dicatat(desk):
    made, client, _ = desk
    reviewed = made.review(FORM)
    assert client.names() == ["mark_price"] and journal(made) == []  # tinjau: belum ada yang dikirim atau dicatat
    client.find = OrderResult(reviewed.client_id, 501, "FILLED", Decimal("0.002"), 95010.5, 2)
    out = made.submit(reviewed)
    assert out.ok and "status FILLED, terisi 0.002 di harga rata-rata 95,010.50" in out.text
    assert [row["event"] for row in client.journal_at_send] == ["order_intent"]
    assert client.journal_at_send[0]["client_id"] == reviewed.client_id
    assert client.names() == ["mark_price", "hedge_mode", "market_order", "find_order"]
    sent = client.calls[2][1]
    assert sent == {
        "symbol": "BTCUSDT",
        "side": "BUY",
        "quantity": "0.002",
        "reduce_only": False,
        "client_id": reviewed.client_id,
    }
    rows = journal(made)
    assert [row["event"] for row in rows] == ["order_intent", "order_result"]
    assert rows[1]["status"] == "FILLED" and rows[1]["avg_price"] == 95010.5


def test_order_limit_dikirim_dengan_harga_dan_masa_berlaku(desk):
    made, client, _ = desk
    out = made.submit(made.review({**FORM, "kind": "LIMIT", "price": "94000", "side": "SELL", "post_only": True}))
    assert out.ok and "status NEW" in out.text
    name, sent = client.calls[-1]
    assert name == "limit_order" and (sent["price"], sent["time_in_force"], sent["side"]) == ("94000", "GTX", "SELL")
    assert "find_order" not in client.names()  # belum terisi: harga rata-rata tidak perlu ditanyakan


def test_order_yang_ditolak_bursa_dilaporkan_tidak_dijalankan_dan_tidak_diulang(desk):
    made, client, _ = desk
    client.send_error = OrderRejected("Binance HTTP 400: Margin is insufficient.", code=-2019, status=400)
    out = made.submit(made.review(FORM))
    assert out.state == "rejected" and "TIDAK dijalankan" in out.text and "Margin is insufficient" in out.text
    assert client.names().count("market_order") == 1 and "find_order" not in client.names()
    assert [row["event"] for row in journal(made)] == ["order_intent", "order_rejected"]
    client.send_error = RegionBlockedError("HTTP 451")
    assert made.submit(made.review(FORM)).state == "rejected"


@pytest.mark.parametrize(
    ("find", "state", "phrase"),
    [
        (DataSourceError("putus"), "unknown", "JANGAN kirim ulang"),
        (None, "unknown", "belum mengenal order ini"),
        (OrderResult("x", 501, "FILLED", Decimal("0.002"), 95000.0, 1), "sent", "bursa mengenal order ini"),
    ],
    ids=["bursa_tak_bisa_ditanya", "bursa_tidak_kenal", "ternyata_masuk"],
)
def test_nasib_tidak_jelas_ditanyakan_sekali_dan_order_tidak_pernah_dikirim_ulang(desk, find, state, phrase):
    made, client, _ = desk
    client.send_error = OrderUnknown("Koneksi gagal saat mengirim POST /fapi/v1/order")
    client.find = find
    out = made.submit(made.review(FORM))
    assert out.state == state and phrase in out.text
    assert client.names().count("market_order") == 1 and client.names().count("find_order") == 1
    events = [row["event"] for row in journal(made)]
    assert events == ["order_intent", "order_result" if state == "sent" else "order_unknown"]


def test_tinjauan_basi_akun_lain_dan_mode_hedge_ditahan_sebelum_kirim(desk):
    made, client, clock = desk
    reviewed = made.review(FORM)
    clock["now"] = NOW + mo.REVIEW_TTL_S + 1
    assert made.submit(reviewed).state == "blocked"
    clock["now"] = NOW
    other = mo.build_ticket(FORM, account="real", filters=RULES, mark_price=MARK, now_s=NOW)
    assert "akun lain" in made.submit(other).text
    client.hedge = True
    assert "Hedge Mode" in made.submit(reviewed).text
    assert "market_order" not in client.names() and journal(made) == []


def test_file_kill_menahan_order_pembuka_tetapi_bukan_order_pengurang_posisi(desk):
    made, client, _ = desk
    made.set_kill(True)
    assert made.killed() and made.kill_path.name == "KILL"
    out = made.submit(made.review(FORM))
    assert out.state == "blocked" and "KILL" in out.text and "market_order" not in client.names()
    assert made.submit(made.review({**FORM, "reduce_only": True})).ok
    assert [params for name, params in client.calls if name == "market_order"][-1]["reduce_only"] is True
    made.set_kill(False)
    assert not made.killed() and made.submit(made.review(FORM)).ok


def test_jurnal_yang_tidak_bisa_ditulis_membatalkan_pengiriman(desk, monkeypatch):
    made, client, _ = desk

    def broken(*args, **kwargs):
        raise OSError("disk penuh")

    monkeypatch.setattr(made, "_journal", broken)
    out = made.submit(made.review(FORM))
    assert out.state == "blocked" and "order tidak dikirim" in out.text and "market_order" not in client.names()


def test_hanya_satu_order_yang_bisa_sedang_dikirim(desk):
    made, client, _ = desk
    assert mo._SEND_LOCK.acquire(blocking=False)
    try:
        assert "sedang dikirim" in made.submit(made.review(FORM)).text
        client.amount = "0.002"
        assert "sedang dikirim" in made.close_position("BTCUSDT").text
    finally:
        mo._SEND_LOCK.release()
    assert "market_order" not in client.names()


# ---------------------------------------------------------------------- tutup posisi, batal, baca
@pytest.mark.parametrize(("amount", "side", "qty"), [("0.002", "SELL", "0.002"), ("-0.015", "BUY", "0.015")])
def test_tutup_posisi_mengirim_market_reduce_only_sebesar_posisi_walau_kill_aktif(desk, amount, side, qty):
    made, client, _ = desk
    made.set_kill(True)
    client.amount = amount
    out = made.close_position("btcusdt")
    assert out.ok
    (sent,) = client.sent("market_order")
    assert (sent["side"], sent["quantity"], sent["reduce_only"]) == (side, qty, True)
    assert [row["event"] for row in journal(made)] == ["close_intent", "close_result"]


def test_tutup_posisi_tanpa_posisi_tidak_mengirim_apa_pun_dan_tolakan_reduce_only_dijelaskan(desk):
    made, client, _ = desk
    assert "Tidak ada posisi" in made.close_position("BTCUSDT").text and "market_order" not in client.names()
    client.amount = "0.002"
    client.send_error = OrderRejected("ReduceOnly Order is rejected.", code=-2022, status=400)
    out = made.close_position("BTCUSDT")
    assert out.state == "rejected" and "bertabrakan order lain" in out.text


def test_batal_order(desk):
    made, client, _ = desk
    out = made.cancel("BTCUSDT", "9")
    assert out.ok and client.calls[-1] == ("cancel_order", {"order_id": 9})
    assert journal(made)[-1]["event"] == "cancel_result"
    assert made.cancel("BTCUSDT", "sembilan").state == "blocked"
    client.cancel_error = OrderRejected("Unknown order sent.", code=-2011, status=400)
    assert "sudah terisi atau sudah batal" in made.cancel("BTCUSDT", 9).text
    client.cancel_error = OrderUnknown("timeout")
    assert made.cancel("BTCUSDT", 9).state == "unknown"


def test_potret_akun_menyalin_angka_bursa_sebagai_teks(desk):
    made, client, _ = desk
    empty = made.snapshot("BTCUSDT")
    assert empty.summary["position"] == "Tidak ada posisi" and empty.summary["has_position"] == ""
    assert empty.summary["balance"] == "1,234.57 USDT" and empty.summary["mode"].startswith("One-way")
    assert (empty.summary["stop"], empty.summary["take"], empty.summary["stale_stops"], empty.stops) == (
        "-",
        "-",
        "",
        [],
    )
    client.amount = "-0.002"
    snap = made.snapshot("btcusdt")
    assert snap.summary["position"] == "SHORT 0.002 BTCUSDT" and snap.summary["has_position"] == "1"
    assert snap.summary["entry"] == "94,000.00" and snap.summary["unrealized"] == "2.00 USDT"
    assert snap.summary["liquidation"] == "-" and snap.read_at and not snap.kill
    assert snap.orders == [
        {
            "id": "9",
            "time": snap.orders[0]["time"],
            "side": "Short (jual)",
            "kind": "LIMIT (post only, reduce only)",
            "price": "99000",
            "quantity": "0.002",
            "filled": "0",
            "status": "NEW",
        }
    ]
    client.hedge = True
    assert made.snapshot("BTCUSDT").hedge and "Hedge" in made.snapshot("BTCUSDT").summary["mode"]


def test_riwayat_tiket_terbaru_di_atas_dan_baris_rusak_dilewati(desk, tmp_path):
    made, client, _ = desk
    assert mo.recent_events(tmp_path, "demo") == []
    made.submit(made.review(FORM))
    with made.journal_path.open("a") as handle:
        handle.write("bukan json\n[1]\n")
    rows = mo.recent_events(tmp_path, "demo")
    assert [row["event"] for row in rows] == ["Order diterima bursa", "Niat order dicatat"]
    assert "BUY 0.002 BTCUSDT MARKET" in rows[1]["detail"] and "status FILLED" in rows[0]["detail"]
    assert len(mo.recent_events(tmp_path, "demo", limit=1)) == 1
    assert mo.recent_events(tmp_path, "real") == []  # jurnal dua akun terpisah


# ---------------------------------------------------------------------- akun dan pagar uang asli
# ---------------------------------------------------------------------- stop loss dan take profit
def test_pemicu_di_sisi_yang_salah_ditolak_dan_harga_dibulatkan_ke_tick():
    check = mo.check_protection
    stop, take, notes = check(
        long=True, stop_text="94000.04", take_text=" 96500 ", ref_price=MARK, tick=RULES.tick_size
    )
    assert (stop, take) == (Decimal("94000.0"), Decimal("96500")) and "dibulatkan" in notes[0] and len(notes) == 1
    assert check(long=False, stop_text="", take_text="", ref_price=MARK, tick=RULES.tick_size) == (None, None, [])
    cases = [(True, "95000", ""), (True, "96000", ""), (True, "", "94000"), (False, "94000", ""), (False, "", "96000")]
    for long, stop_text, take_text in cases:
        with pytest.raises(mo.TicketError, match="langsung terpicu"):
            check(long=long, stop_text=stop_text, take_text=take_text, ref_price=MARK, tick=RULES.tick_size)
    with pytest.raises(mo.TicketError):
        check(long=True, stop_text="94,000", take_text="", ref_price=MARK, tick=RULES.tick_size)
    with pytest.raises(mo.TicketError, match="kelipatan harga terkecil"):
        check(long=True, stop_text="0.01", take_text="", ref_price=MARK, tick=RULES.tick_size)


def test_tiket_market_membawa_stop_dan_take_serta_taksiran_rugi_dan_limit_menolaknya():
    made = ticket(stop_price="94000", take_price="97000")
    assert (made.stop_price, made.take_price) == (Decimal("94000"), Decimal("97000"))
    assert "stop loss 94,000.00, take profit 97,000.00" in made.summary()
    text = " ".join(made.notes)
    assert "rugi bila stop loss kena: 2.00 USDT" in text and "untung bila take profit kena: 4.00 USDT" in text
    assert "SELURUH posisi BTCUSDT" in text
    assert (made.to_record()["stop_price"], made.to_record()["take_price"]) == ("94000", "97000")
    assert ticket().stop_price is None and ticket().to_record()["stop_price"] is None
    for changes in ({"kind": "LIMIT", "price": "94000"}, {"reduce_only": True}):
        with pytest.raises(mo.TicketError, match="hanya untuk order Market pembuka"):
            ticket(stop_price="94000", **changes)
    with pytest.raises(mo.TicketError, match="DI ATAS"):
        ticket(side="SELL", stop_price="94000")


def test_stop_dan_take_dipasang_setelah_order_market_terisi_dan_niatnya_dijurnal_dulu(desk):
    made, client, _ = desk
    out = made.submit(ticket(stop_price="94000", take_price="97000"))
    assert (
        out.state == "sent" and "Stop loss terpasang di 94,000.00" in out.text and "Take profit terpasang" in out.text
    )
    names = client.names()
    assert names.index("market_order") < names.index("STOP_MARKET") < names.index("TAKE_PROFIT_MARKET")
    (stop,), (take,) = client.sent("STOP_MARKET"), client.sent("TAKE_PROFIT_MARKET")
    assert (stop["symbol"], stop["side"], stop["trigger_price"]) == ("BTCUSDT", "SELL", "94000")
    assert (take["side"], take["trigger_price"]) == ("SELL", "97000")
    assert stop["client_id"].endswith("-s") and take["client_id"].endswith("-t") and len(stop["client_id"]) <= 36
    events = [row["event"] for row in journal(made)]
    assert events == ["order_intent", "order_result", "protect_intent", "protect_result"] * 1 + [
        "protect_intent",
        "protect_result",
    ]
    assert client.journal_at_send[-1]["event"] == "protect_intent"  # niat sudah tertulis saat order dikirim
    short = made.submit(ticket(side="SELL", size="0.004", stop_price="96000"))
    assert short.state == "sent" and client.sent("STOP_MARKET")[-1]["side"] == "BUY"


def test_tanpa_isian_stop_tidak_ada_order_bersyarat_yang_dikirim(desk):
    made, client, _ = desk
    assert made.submit(ticket()).state == "sent"
    assert not {"STOP_MARKET", "TAKE_PROFIT_MARKET", "open_stops"} & set(client.names())


@pytest.mark.parametrize(
    ("error", "phrase", "event"),
    [
        (
            OrderRejected("Order would immediately trigger.", code=-2021, status=400),
            "DITOLAK bursa",
            "protect_rejected",
        ),
        (OrderUnknown("timeout"), "JANGAN pasang lagi", "protect_unknown"),
    ],
)
def test_stop_yang_gagal_dilaporkan_keras_dan_tidak_dikirim_ulang(desk, error, phrase, event):
    made, client, _ = desk
    client.stop_error["STOP_MARKET"] = error
    out = made.submit(ticket(stop_price="94000", take_price="97000"))
    assert out.state == "partial" and not out.ok and phrase in out.text and "tanpa pelindung" in out.text
    assert "Take profit terpasang" in out.text  # yang satu gagal, yang lain tetap dipasang
    assert len(client.sent("STOP_MARKET")) == 1 and len(client.sent("market_order")) == 1
    assert event in [row["event"] for row in journal(made)]


def test_nasib_stop_tidak_jelas_tetapi_ternyata_terpasang_dianggap_terpasang(desk):
    made, client, _ = desk
    client.stop_error["STOP_MARKET"] = OrderUnknown("timeout")
    client.stop_found = StopResult("x", 7, "NEW", Decimal("94000"), "", 0.0, 1, "SELL")
    out = made.submit(ticket(stop_price="94000"))
    assert out.state == "sent" and len(client.sent("find_stop")) == 1 and len(client.sent("STOP_MARKET")) == 1
    client.stop_found = StopResult("x", 7, "EXPIRED", Decimal("94000"), "", 0.0, 1, "SELL")
    assert made.submit(ticket(stop_price="94000")).state == "partial"


def test_order_yang_tidak_terisi_atau_membalik_posisi_lama_tidak_dipasangi_stop(desk):
    made, client, _ = desk
    client.send_error = OrderRejected("Margin is insufficient.", code=-2019, status=400)
    assert made.submit(ticket(stop_price="94000")).state == "rejected" and "STOP_MARKET" not in client.names()
    client.send_error = OrderUnknown("timeout")
    out = made.submit(ticket(stop_price="94000"))
    assert out.state == "unknown" and "TIDAK dipasang" in out.text and "STOP_MARKET" not in client.names()
    client.send_error, client.amount = None, "-0.010"  # sudah Short 0.010; beli 0.002 hanya mengurangi
    out = made.submit(ticket(stop_price="94000"))
    assert out.state == "partial" and "tidak searah" in out.text and "STOP_MARKET" not in client.names()


def test_memasang_stop_baru_membatalkan_yang_lama_dan_hanya_yang_sejenis(desk):
    made, client, _ = desk
    client.amount = "0.002"
    assert made.protect("btcusdt", "94000", "97000").state == "sent"
    old_stop, old_take = (row["clientAlgoId"] for row in client.stops)
    out = made.protect("BTCUSDT", "94500.04", "")
    assert out.state == "sent" and "menggantikan yang lama" in out.text and "dibulatkan" in out.text
    assert client.sent("cancel_stop") == [{"client_id": old_stop}]
    assert sorted(row["triggerPrice"] for row in client.stops) == ["94500.0", "97000"]
    assert old_take in [row["clientAlgoId"] for row in client.stops]
    client.stop_error["cancel"] = OrderUnknown("timeout")
    out = made.protect("BTCUSDT", "94600", "")
    assert out.state == "partial" and "TIDAK dipasang" in out.text and len(client.sent("STOP_MARKET")) == 2


def test_pasang_stop_posisi_butuh_posisi_isian_dan_sisi_yang_benar_walau_kill_aktif(desk):
    made, client, _ = desk
    assert "Isi harga" in made.protect("BTCUSDT", " ", "").text
    assert "Tidak ada posisi" in made.protect("BTCUSDT", "94000", "").text
    client.amount = "-0.002"
    assert "DI ATAS" in made.protect("BTCUSDT", "94000", "").text and "STOP_MARKET" not in client.names()
    made.set_kill(True)
    out = made.protect("BTCUSDT", "96000", "93000")
    assert out.state == "sent" and [row["side"] for row in client.stops] == ["BUY", "BUY"]
    client.hedge = True
    assert "Hedge" in made.protect("BTCUSDT", "96000", "").text
    client.hedge, client.stop_error["read"] = False, DataSourceError("putus")
    out = made.protect("BTCUSDT", "96000", "")
    assert out.state == "partial" and "tidak terbaca" in out.text and len(client.sent("STOP_MARKET")) == 1


def test_batal_satu_dan_batal_semua_order_bersyarat(desk):
    made, client, _ = desk
    client.amount = "0.002"
    made.protect("BTCUSDT", "94000", "97000")
    first = client.stops[0]["clientAlgoId"]
    assert made.cancel_protection(first).state == "sent" and len(client.stops) == 1
    assert made.cancel_protection(" ").state == "blocked"
    client.stop_error["cancel"] = OrderRejected("Unknown order sent.", code=-2011, status=400)
    assert "sudah terpicu atau sudah batal" in made.cancel_protection(first).text
    assert made.cancel_all_protection("BTCUSDT").state == "partial"
    client.stop_error["cancel"] = OrderUnknown("timeout")
    assert made.cancel_protection(first).state == "unknown"
    client.stop_error.clear()
    out = made.cancel_all_protection("btcusdt")
    assert out.state == "sent" and "tanpa pelindung" in out.text and client.stops == []
    assert made.cancel_all_protection("BTCUSDT").state == "blocked"
    client.stop_error["read"] = DataSourceError("putus")
    assert made.cancel_all_protection("BTCUSDT").state == "unknown"
    assert journal(made)[-1]["event"] == "protect_cancel"


def test_tutup_posisi_ikut_membatalkan_stop_dan_take_yang_tersisa(desk):
    made, client, _ = desk
    made.submit(ticket(stop_price="94000", take_price="97000"))
    assert len(client.stops) == 2
    out = made.close_position("BTCUSDT")
    assert out.state == "sent" and "2 order stop loss/take profit ikut dibatalkan" in out.text and client.stops == []
    made.submit(ticket(stop_price="94000"))
    client.stop_error["cancel"] = OrderUnknown("timeout")
    out = made.close_position("BTCUSDT")
    assert out.state == "partial" and "belum pasti batal" in out.text


def test_potret_akun_memuat_order_bersyarat_dan_peringatan_sisa_tanpa_posisi(desk):
    made, client, _ = desk
    made.submit(ticket(stop_price="94000.5", take_price="97000"))
    snap = made.snapshot("BTCUSDT")
    assert (snap.summary["stop"], snap.summary["take"], snap.summary["stale_stops"]) == ("94,000.50", "97,000.00", "")
    assert [(row["kind"], row["side"], row["trigger"], row["scope"]) for row in snap.stops] == [
        ("Stop loss", "Menutup Long", "94,000.50", "Seluruh posisi"),
        ("Take profit", "Menutup Long", "97,000.00", "Seluruh posisi"),
    ]
    assert snap.stops[0]["id"] == client.stops[0]["clientAlgoId"] and snap.stops[0]["time"] != "-"
    client.amount = "0"  # posisi tertutup oleh take profit; stop loss tertinggal
    client.stops.pop()
    assert made.snapshot("BTCUSDT").summary["stale_stops"] == "1"
    events = mo.recent_events(made.journal_path.parent.parent, "demo")
    assert (
        events[0]["event"] == "Stop loss/take profit terpasang"
        and "Take profit BTCUSDT pemicu 97000" in events[0]["detail"]
    )


def test_klien_membaca_order_bersyarat_terbuka_per_simbol():
    rows = [{"clientAlgoId": "nm-d-1-s", "orderType": "STOP_MARKET", "closePosition": True}, "rusak"]
    session = SignedFakeSession({("GET", "/fapi/v1/openAlgoOrders"): [FakeResponse(200, rows)]})
    client = SignedClient(Credentials("k", "s"), session=session, sleep=lambda _s: None, now=lambda: NOW)
    assert client.open_stops("BTCUSDT") == [rows[0]]
    _, url, _ = session.calls[-1]
    assert dict(parse_qsl(urlsplit(url).query))["symbol"] == "BTCUSDT"
    session.routes[("GET", "/fapi/v1/openAlgoOrders")] = [FakeResponse(200, {"code": 0})]
    with pytest.raises(DataSourceError):
        client.open_stops("BTCUSDT")


def test_akun_asli_hanya_muncul_bila_saklar_pemilik_menyala():
    demo_env = {ENV_KEY: "k", ENV_SECRET: "s"}
    assert mo.account_choices({}) == ["demo"]
    assert mo.account_choices({ENV_REAL_ENABLE: "1"}) == ["demo", "real"]
    assert mo.account_status("demo", demo_env)[0] and not mo.account_status("demo", {})[0]
    ready, note = mo.account_status("real", {ENV_REAL_KEY: "k", ENV_REAL_SECRET: "s"})
    assert not ready and ENV_REAL_ENABLE in note
    ready, note = mo.account_status("real", {ENV_REAL_ENABLE: "1", ENV_REAL_KEY: "kunciX", ENV_REAL_SECRET: "s"})
    assert ready and "kunciX" not in note and ENV_REAL_KEY in note
    assert not mo.account_status("spot", {})[0] and ENV_REAL_ENABLE in mo.real_money_hint()


def test_meja_akun_asli_tidak_bisa_dibuka_tanpa_saklar_dan_tanpa_kunci(tmp_path):
    keys = {ENV_REAL_KEY: "kunciAsli", ENV_REAL_SECRET: "rahasiaAsli"}
    with pytest.raises(LiveTradingBlocked):
        mo.open_desk("real", env=keys, folder=tmp_path)
    with pytest.raises(CredentialsError):
        mo.open_desk("real", env={ENV_REAL_ENABLE: "1"}, folder=tmp_path)
    with pytest.raises(CredentialsError):
        mo.open_desk("demo", env={**keys, ENV_REAL_ENABLE: "1"}, folder=tmp_path)  # kunci asli bukan kunci demo
    with pytest.raises(mo.TicketError):
        mo.open_desk("spot", env={}, folder=tmp_path)
    real = mo.open_desk("real", env={**keys, ENV_REAL_ENABLE: "1"}, folder=tmp_path)
    assert isinstance(real.client, RealMoneyClient) and real.journal_path == tmp_path / "real" / "orders.jsonl"
    demo = mo.open_desk("demo", env={ENV_KEY: "k", ENV_SECRET: "s"}, folder=tmp_path)
    assert not isinstance(demo.client, RealMoneyClient) and demo.kill_path == real.kill_path


def test_satu_order_limit_akun_asli_dari_isian_sampai_permintaan_http(tmp_path):
    env = {ENV_REAL_ENABLE: "1"}
    done = {"clientOrderId": "x", "orderId": 31, "status": "NEW", "executedQty": "0", "updateTime": 7}
    session = SignedFakeSession(
        {
            ("GET", "/fapi/v1/premiumIndex"): [FakeResponse(200, {"markPrice": "95000.0"})],
            ("GET", "/fapi/v1/positionSide/dual"): [FakeResponse(200, {"dualSidePosition": False})],
            ("POST", "/fapi/v1/order"): [FakeResponse(200, done)],
        }
    )
    client = RealMoneyClient(
        Credentials("kunciAsli", "rahasiaAsli"), env=env, session=session, sleep=lambda _s: None, now=lambda: NOW
    )
    made = mo.ManualDesk("real", client, folder=tmp_path, filters=lambda s, k: RULES, now=lambda: NOW)
    reviewed = made.review({**FORM, "kind": "LIMIT", "price": "94000.05", "size": "200", "unit": "quote"})
    assert session.count("POST", "/fapi/v1/order") == 0
    out = made.submit(reviewed)
    assert out.ok and session.count("POST", "/fapi/v1/order") == 1
    method, url, headers = next(call for call in session.calls if call[0] == "POST")
    sent = dict(parse_qsl(urlsplit(url).query))
    assert url.startswith(REAL_REST_BASE) and headers == {"X-MBX-APIKEY": "kunciAsli"}
    assert (sent["type"], sent["side"], sent["price"], sent["quantity"], sent["timeInForce"]) == (
        "LIMIT",
        "BUY",
        "94000.0",
        "0.002",
        "GTC",
    )
    assert sent["newClientOrderId"] == reviewed.client_id and reviewed.client_id.startswith("nm-r-")
    text = (tmp_path / "real" / "orders.jsonl").read_text()
    assert "kunciAsli" not in text and "rahasiaAsli" not in text and "signature" not in text


def test_show_price_keeps_small_decimals_and_separates_thousands() -> None:
    assert mo.show_price(Decimal("95010.5")) == "95,010.50"
    assert mo.show_price(Decimal("95000.00000000")) == "95,000.00"
    assert mo.show_price(Decimal("0.00001234")) == "0.00001234"
    assert mo.show_price(None) == "-"
