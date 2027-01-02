"""Panel tiket order manual di halaman Execution: state dan susunan, tanpa server, tanpa jaringan, tanpa kunci."""

import asyncio
from decimal import Decimal

import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io.base import DataSourceError
from numora_quant._quant_core_calculation._1_data_n_research.io.binance_real import ENV_REAL_ENABLE
from numora_quant._quant_core_calculation._1_data_n_research.io.binance_signed import (
    ENV_KEY,
    ENV_SECRET,
    CredentialsError,
    OrderResult,
    StopResult,
)
from numora_quant._quant_core_calculation._2_strategy.risk.models import SymbolFilters
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import manual_orders as mo
from numora_quant._quant_core_visual._4_execution_n_paper_trade import _order_states as os_
from numora_quant._quant_core_visual._4_execution_n_paper_trade import _order_ticket as panel
from numora_quant._quant_core_visual._4_execution_n_paper_trade import index as page
from numora_quant._quant_core_visual._4_execution_n_paper_trade._order_states import Order_Ticket_State

RULES = SymbolFilters.from_dict(
    {
        "symbol": "BTCUSDT",
        "tick_size": "0.1",
        "step_size": "0.001",
        "min_qty": "0.001",
        "min_notional": "100",
        "max_qty": None,
    }
)
NOW = 1_798_850_000.0


class FakeClient:
    def __init__(self):
        self.sent: list[tuple[str, dict]] = []
        self.amount = "0"
        self.stops: list[dict] = []

    def hedge_mode(self):
        return False

    def mark_price(self, symbol):
        return Decimal("95000")

    def available_balance(self, asset="USDT"):
        return Decimal("1000")

    def positions(self, symbol):
        if self.amount == "0":
            return []
        return [{"symbol": symbol, "positionAmt": self.amount, "entryPrice": "94000", "markPrice": "95000"}]

    def open_orders(self, symbol):
        return [{"orderId": 9, "side": "BUY", "type": "LIMIT", "price": "90000", "origQty": "0.002"}]

    def find_order(self, *, symbol, client_id):
        return None

    def market_order(self, **params):
        self.sent.append(("market", params))
        self.amount = params["quantity"] if not params["reduce_only"] else "0"
        return OrderResult(params["client_id"], 1, "FILLED", Decimal(params["quantity"]), 0.0, 1)

    def limit_order(self, **params):
        self.sent.append(("limit", params))
        return OrderResult(params["client_id"], 2, "NEW", Decimal(0), 0.0, 1)

    def cancel_order(self, *, symbol, order_id):
        self.sent.append(("cancel", {"order_id": order_id}))
        return OrderResult("x", order_id, "CANCELED", Decimal(0), 0.0, 1)

    def open_stops(self, symbol):
        return [dict(row) for row in self.stops]

    def find_stop(self, *, client_id):
        return None

    def _stop(self, kind, params):
        self.sent.append((kind, params))
        name = "STOP_MARKET" if kind == "stop" else "TAKE_PROFIT_MARKET"
        row = {"clientAlgoId": params["client_id"], "orderType": name, "side": params["side"], "closePosition": True}
        self.stops.append({**row, "triggerPrice": params["trigger_price"], "createTime": 1_798_850_000_000})
        return StopResult(params["client_id"], 7, "NEW", Decimal(params["trigger_price"]), "", 0.0, 1, params["side"])

    def place_stop(self, **params):
        return self._stop("stop", params)

    def place_take_profit(self, **params):
        return self._stop("take", params)

    def cancel_stop(self, *, client_id):
        self.sent.append(("cancel_stop", {"client_id": client_id}))
        self.stops = [row for row in self.stops if row["clientAlgoId"] != client_id]


@pytest.fixture
def desk(tmp_path, monkeypatch):
    client = FakeClient()
    opened: list[str] = []
    monkeypatch.setattr(mo, "DEFAULT_DESK_DIR", tmp_path)

    def factory(account):
        opened.append(account)
        return mo.ManualDesk(account, client, folder=tmp_path, filters=lambda s, k: RULES, now=lambda: NOW)

    monkeypatch.setattr(os_, "open_desk", factory)
    for name in (ENV_KEY, ENV_SECRET, ENV_REAL_ENABLE, mo.ENV_MAX_NOTIONAL):
        monkeypatch.delenv(name, raising=False)
    return client, opened, tmp_path


@pytest.fixture
def state(desk, monkeypatch):
    monkeypatch.setenv(ENV_KEY, "kunciDemoTiruan")
    monkeypatch.setenv(ENV_SECRET, "rahasiaDemoTiruan")
    obj = Order_Ticket_State(_reflex_internal_init=True)
    obj._set_account(mo.ACCOUNT_DEMO)
    obj.Size = "0.002"
    return obj


def run(handler, obj, *args):
    return asyncio.run(handler.fn(obj, *args))


# ---------------------------------------------------------------------- fungsi pembantu
def test_tinjau_lalu_kirim_lewat_fungsi_pembantu_dan_galat_menjadi_teks(desk, monkeypatch):
    client, opened, _ = desk
    form = {
        "symbol": "BTCUSDT",
        "side": "SELL",
        "kind": "MARKET",
        "size": "0.002",
        "unit": "base",
        "max_notional": "500",
    }
    out = os_.review_order("demo", form)
    assert out["error"] == "" and out["review"]["summary"].startswith("Short (jual) 0.002 BTCUSDT MARKET")
    assert out["review"]["real"] == "" and out["review"]["account"] == mo.ACCOUNT_LABELS["demo"] and client.sent == []
    assert os_._ticket(out["pending"]).quantity == Decimal("0.002")
    result = os_.send_order(out["pending"])
    assert result["state"] == "sent" and client.sent[0][0] == "market" and client.sent[0][1]["side"] == "SELL"
    bad = os_.review_order("demo", {**form, "size": "0,002"})
    assert "pakai titik" in bad["error"] and bad["pending"] == {} and bad["review"] == {}

    def missing(account):
        raise CredentialsError("Environment variable X belum diisi.")

    monkeypatch.setattr(os_, "open_desk", missing)
    assert "belum diisi" in os_.review_order("demo", form)["error"]
    assert os_.send_order(out["pending"]) == {
        "state": "blocked",
        "text": "Order tidak dikirim. Environment variable X belum diisi.",
    }
    assert "belum diisi" in os_.read_account("demo", "BTCUSDT")["error"]
    assert os_.cancel_order("demo", "BTCUSDT", "9")["state"] == "blocked"
    assert os_.close_position("demo", "BTCUSDT")["state"] == "blocked"

    def broken(account):
        raise KeyError("rahasia")

    monkeypatch.setattr(os_, "open_desk", broken)
    assert os_.review_order("demo", form)["error"] == "Gagal karena kesalahan program (KeyError)."


def test_akun_asli_tidak_ditawarkan_tanpa_saklar_pemilik(desk, monkeypatch):
    view = os_.accounts_view()
    assert view["choices"] == ["demo"] and not view["real_enabled"] and ENV_REAL_ENABLE in view["real_hint"]
    assert view["max_notional"] == "500"
    monkeypatch.setenv(ENV_REAL_ENABLE, "1")
    monkeypatch.setenv(mo.ENV_MAX_NOTIONAL, "150")
    view = os_.accounts_view()
    assert view["choices"] == ["demo", "real"] and view["real_enabled"] and view["real_hint"] == ""
    assert view["max_notional"] == "150"


# ---------------------------------------------------------------------- state
def test_kunci_tidak_pernah_masuk_state(state):
    assert state.Account_Ready and ENV_KEY in state.Account_Note
    text = repr(state.dict())
    assert "kunciDemoTiruan" not in text and "rahasiaDemoTiruan" not in text


def test_memilih_akun_asli_ditolak_bila_saklar_mati_dan_diterima_bila_menyala(state, monkeypatch):
    state.set_account("real")
    assert state.Account == "demo"
    monkeypatch.setenv(ENV_REAL_ENABLE, "1")
    state.set_account("real")
    assert state.Account == "real" and not state.Account_Ready and "BINANCE_API_KEY" in state.Account_Note
    state.set_account("spot")
    assert state.Account == "real"


def test_satu_order_butuh_tinjau_lalu_kirim_dan_klik_kirim_kedua_tidak_mengirim_apa_pun(state, desk):
    client, opened, _ = desk
    run(Order_Ticket_State.send, state)  # belum ditinjau
    assert client.sent == []
    run(Order_Ticket_State.review, state, "BUY")
    assert state.Has_Review and state.Review["side"] == "BUY" and state.Error == "" and client.sent == []
    assert state._pending["client_id"] == state.Review["client_id"] and not state.Busy
    run(Order_Ticket_State.send, state)
    assert [name for name, _ in client.sent] == ["market"] and state.Result_State == "sent"
    assert not state.Has_Review and state._pending == {} and not state.Busy
    assert state.Summary["position"] == "LONG 0.002 BTCUSDT" and state.Read_At != "" and len(state.Orders) == 1
    assert state.Events[0]["event"] == "Order diterima bursa"
    run(Order_Ticket_State.send, state)
    assert len(client.sent) == 1


def test_mengubah_isian_atau_akun_membatalkan_tinjauan(state, desk):
    client, _, _ = desk
    for change in (
        lambda: state.set_field("Size", "0.003"),
        lambda: state.set_field("Symbol", "ethusdt"),
        lambda: state.set_flag("Reduce_Only", True),
        lambda: state.set_kind("Limit"),
        lambda: state.set_unit("USDT"),
        lambda: state.set_account("demo"),
        lambda: state.toggle_kill(),
        lambda: state.drop_review(),
    ):
        state.Symbol, state.Size, state.Kind, state.Unit, state.Reduce_Only = (
            "BTCUSDT",
            "0.002",
            "Market",
            "Koin",
            False,
        )
        run(Order_Ticket_State.review, state, "SELL")
        assert state.Has_Review
        change()
        assert not state.Has_Review and state._pending == {}
        run(Order_Ticket_State.send, state)
    assert client.sent == [] and state.Symbol == "BTCUSDT"
    state.set_field("Symbol", "ethusdt")
    assert state.Symbol == "ETHUSDT"
    state.set_field("Busy", "x")
    state.set_kind("Stop")
    state.set_unit(["USDT"])
    assert state.Kind == "Market" and state.Unit == "Koin" and state.Busy is False


def test_isian_salah_tampil_sebagai_pesan_dan_tidak_ada_yang_bisa_dikirim(state, desk):
    client, _, _ = desk
    state.Size = "5"  # 475.000 USDT, di atas batas 500
    run(Order_Ticket_State.review, state, "BUY")
    assert "melebihi batas per order" in state.Error and not state.Has_Review
    run(Order_Ticket_State.send, state)
    run(Order_Ticket_State.review, state, "LONG")
    assert client.sent == []


def test_selama_sibuk_semua_tombol_diabaikan(state, desk):
    client, opened, _ = desk
    run(Order_Ticket_State.review, state, "BUY")
    state.Busy = True
    state.Confirm_Close = True
    before = len(opened)
    for handler, args in (
        (Order_Ticket_State.send, ()),
        (Order_Ticket_State.review, ("SELL",)),
        (Order_Ticket_State.refresh, ()),
        (Order_Ticket_State.cancel, ("9",)),
        (Order_Ticket_State.close_all, ()),
    ):
        run(handler, state, *args)
    state.set_field("Size", "9")
    state.set_account("demo")
    assert client.sent == [] and len(opened) == before and state.Size == "0.002" and state.Has_Review


def test_file_kill_tiket_menahan_order_pembuka(state, desk):
    client, _, folder = desk
    state.toggle_kill()
    assert state.Kill and (folder / "KILL").exists()
    run(Order_Ticket_State.review, state, "BUY")
    run(Order_Ticket_State.send, state)
    assert client.sent == [] and state.Result_State == "blocked" and "KILL" in state.Result_Text and state.Kill
    state.toggle_kill()
    assert not state.Kill and not (folder / "KILL").exists()


def test_tutup_posisi_butuh_konfirmasi_dan_batal_order_memuat_ulang(state, desk):
    client, _, _ = desk
    client.amount = "0.004"
    run(Order_Ticket_State.close_all, state)  # belum dikonfirmasi
    assert client.sent == []
    state.ask_close()
    assert state.Confirm_Close
    run(Order_Ticket_State.close_all, state)
    name, sent = client.sent[-1]
    assert (name, sent["side"], sent["quantity"], sent["reduce_only"]) == ("market", "SELL", "0.004", True)
    assert not state.Confirm_Close and state.Summary["position"] == "Tidak ada posisi" and state.Result_State == "sent"
    run(Order_Ticket_State.cancel, state, "9")
    assert client.sent[-1] == ("cancel", {"order_id": 9}) and "dibatalkan" in state.Result_Text


def test_stop_dan_take_dari_tiket_ikut_ditinjau_dikirim_dan_tampil_di_tabel(state, desk):
    client, _, _ = desk
    state.set_field("Stop_Price", "94000")
    state.set_field("Take_Price", "97000")
    run(Order_Ticket_State.review, state, "BUY")
    assert state.Has_Review and "stop loss 94,000.00, take profit 97,000.00" in state.Review["summary"]
    assert (state._pending["stop_price"], state._pending["take_price"]) == ("94000", "97000")
    run(Order_Ticket_State.send, state)
    assert [name for name, _ in client.sent] == ["market", "stop", "take"] and state.Result_State == "sent"
    assert (state.Summary["stop"], state.Summary["take"]) == ("94,000.00", "97,000.00")
    assert [row["kind"] for row in state.Stops] == ["Stop loss", "Take profit"]
    run(Order_Ticket_State.cancel_stop, state, state.Stops[0]["id"])
    assert [row["kind"] for row in state.Stops] == ["Take profit"] and state.Summary["stop"] == "-"
    run(Order_Ticket_State.cancel_stops, state)
    assert state.Stops == [] and "tanpa pelindung" in state.Result_Text


def test_stop_di_sisi_salah_menjadi_pesan_dan_isian_stop_diabaikan_untuk_limit(state, desk):
    client, _, _ = desk
    state.set_field("Stop_Price", "96000")
    run(Order_Ticket_State.review, state, "BUY")
    assert not state.Has_Review and "DI BAWAH" in state.Error
    state.set_kind("Limit")
    state.set_field("Price", "94000")
    run(Order_Ticket_State.review, state, "BUY")  # kolom stop tidak tampil untuk Limit, jadi isinya tidak dikirim
    assert state.Has_Review and state._pending["stop_price"] is None
    run(Order_Ticket_State.send, state)
    assert [name for name, _ in client.sent] == ["limit"]


def test_pasang_stop_untuk_posisi_yang_sudah_ada_dan_tanpa_posisi_ditolak(state, desk):
    client, _, _ = desk
    state.set_field("Pos_Stop", "94000")
    run(Order_Ticket_State.protect, state)
    assert state.Result_State == "blocked" and "Tidak ada posisi" in state.Result_Text and client.sent == []
    client.amount = "0.004"
    run(Order_Ticket_State.protect, state)
    assert state.Result_State == "sent" and client.sent[-1][0] == "stop" and state.Summary["stop"] == "94,000.00"
    state.Busy = True
    run(Order_Ticket_State.protect, state)
    run(Order_Ticket_State.cancel_stops, state)
    assert len(client.sent) == 1 and len(state.Stops) == 1


def test_muat_ulang_menampilkan_galat_bursa_tanpa_menghapus_riwayat(state, desk, monkeypatch):
    run(Order_Ticket_State.review, state, "BUY")
    run(Order_Ticket_State.send, state)

    def down(account):
        raise DataSourceError("Binance menolak akses dari lokasi atau jaringan ini (HTTP 451).")

    monkeypatch.setattr(os_, "open_desk", down)
    run(Order_Ticket_State.refresh, state)
    assert "HTTP 451" in state.Read_Error and state.Summary == {} and len(state.Events) == 2 and not state.Busy


# ---------------------------------------------------------------------- susunan
def test_panel_ada_di_halaman_dengan_penjelasan_kegunaan_dan_peringatan_akun_asli():
    text = str(page.index.render())
    for phrase in ("Tiket order manual", "Tinjau Long", "Tinjau Short", "Kirim order ke AKUN ASLI", "Reduce only"):
        assert phrase in text, phrase
    assert "Kegunaan:" in mo.USAGE_NOTE and "belum layak" in mo.USAGE_NOTE
    assert "uang sungguhan" in panel.REAL_WARNING
    shown = str(panel.order_ticket().render())
    assert "Tutup posisi (market)" in shown and "Batas nilai per order (USDT)" in shown
    for phrase in ("Stop loss (harga)", "Take profit (harga)", "Pasang / ganti SL", "Batalkan semua SL / TP"):
        assert phrase in shown, phrase
    assert "Kegunaan:" in panel.GUARD_NOTE and "Batasan:" in panel.GUARD_NOTE and "SL / TP" in os_.ORDER_TABS
