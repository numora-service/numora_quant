"""Pemuat trade: sesi engine dan berkas riwayat trade akun asli. Tanpa jaringan; semua berkas sementara."""

import json

import pytest

from numora_quant._quant_core_calculation._4_execution_n_paper_trade import session_view as sv
from numora_quant._quant_core_calculation._5_evaluation import trade_log as tl

from ._helpers import HOUR, T0, WEB_CSV, make_session, trade, xlsx


def fill(k, side, price, qty, *, pnl=0.0, fee=0.0, asset="USDT", symbol="BTCUSDT", maker=None, ps="BOTH", fid=""):
    return {
        "time_ms": T0 + k * HOUR,
        "symbol": symbol,
        "side": side,
        "price": price,
        "qty": qty,
        "quote": price * qty,
        "fee": fee,
        "fee_asset": asset,
        "pnl": pnl,
        "maker": maker,
        "position_side": ps,
        "id": fid,
        "order_id": "",
    }


# ---------------------------------------------------------------------- membaca berkas
def test_web_export_csv_is_read_with_fee_asset_taken_from_the_fee_text():
    fills, notes = tl.parse_fills(WEB_CSV.encode(), "riwayat.csv")
    assert notes["fills"] == 5 and notes["skipped"] == 0 and notes["has_pnl"] and not notes["has_maker"]
    first = fills[0]
    assert first["time_ms"] == T0 + HOUR  # teks tanpa zona dibaca sebagai UTC
    assert (first["symbol"], first["side"], first["price"], first["qty"]) == ("BTCUSDT", "BUY", 80000.0, 0.01)
    assert (first["fee"], first["fee_asset"], first["pnl"], first["maker"]) == (0.32, "USDT", 0.0, None)
    assert fills[3]["fee_asset"] == "BNB"


def test_api_json_is_read_with_official_field_names():
    rows = [
        {
            "symbol": "BTCUSDT",
            "id": 7,
            "orderId": 70,
            "side": "SELL",
            "price": "81000",
            "qty": "0.010",
            "quoteQty": "810",
            "realizedPnl": "10.5",
            "commission": "0.324",
            "commissionAsset": "USDT",
            "time": T0 + 2 * HOUR,
            "positionSide": "BOTH",
            "buyer": False,
            "maker": True,
        },
        {
            "symbol": "BTCUSDT",
            "id": 3,
            "orderId": 30,
            "side": "BUY",
            "price": "80000",
            "qty": "0.010",
            "quoteQty": "800",
            "realizedPnl": "0",
            "commission": "0.32",
            "commissionAsset": "USDT",
            "time": T0 + HOUR,
            "positionSide": "BOTH",
            "buyer": True,
            "maker": False,
        },
    ]
    fills, notes = tl.parse_fills(json.dumps(rows).encode(), "userTrades.json")
    assert [f["id"] for f in fills] == ["3", "7"]  # diurutkan menurut waktu
    assert fills[1]["maker"] is True and fills[0]["maker"] is False and notes["has_maker"]
    assert fills[1]["pnl"] == 10.5 and fills[1]["order_id"] == "70"


def test_xlsx_is_read_without_extra_dependencies_and_excel_day_numbers_become_times():
    data = xlsx(
        [
            ["Date(UTC)", "Symbol", "Side", "Price", "Quantity", "Fee", "Realized Profit"],
            ["2026-11-02 01:00:00", "BTCUSDT", "BUY", 80000, 0.01, "0.32 USDT", 0],
            [46328.125, "BTCUSDT", "SELL", 81000, 0.01, "0.324 USDT", 10],
        ]
    )
    fills, _ = tl.parse_fills(data, "riwayat.xlsx")
    assert [f["side"] for f in fills] == ["BUY", "SELL"]
    assert fills[1]["time_ms"] == T0 + 3 * HOUR  # 46328,125 = 2 Nov 2026 03.00
    assert fills[1]["fee"] == 0.324 and fills[1]["pnl"] == 10.0


def test_lines_above_the_header_short_years_semicolons_and_thousand_commas_are_tolerated():
    text = (
        "Riwayat trade akun\n\nTime;Pair;Direction;Price;Size;Fee\n26-11-02 01:00:00;btcusdt;buy;80,000.5;0.01;0.32\n"
    )
    fills, _ = tl.parse_fills(text.encode(), "x.csv")
    assert fills[0]["time_ms"] == T0 + HOUR and fills[0]["price"] == 80000.5 and fills[0]["symbol"] == "BTCUSDT"
    assert fills[0]["pnl"] is None and fills[0]["fee_asset"] == ""


def test_bad_rows_are_counted_with_reasons_and_twins_are_dropped():
    text = (
        "time,symbol,side,price,qty,id\n"
        f"{T0},BTCUSDT,BUY,80000,0.01,1\n"
        f"{T0},BTCUSDT,BUY,80000,0.01,1\n"
        "kapan,BTCUSDT,BUY,80000,0.01,2\n"
        f"{T0},BTCUSDT,HOLD,80000,0.01,3\n"
        f"{T0},BTCUSDT,SELL,0,0.01,4\n"
    )
    fills, notes = tl.parse_fills(text.encode(), "x.csv")
    assert len(fills) == 1 and notes["duplicates"] == 1 and notes["skipped"] == 3
    assert notes["skip_reasons"] == {
        "waktu tidak terbaca": 1,
        "sisi bukan BUY/SELL": 1,
        "harga atau jumlah tidak sah": 1,
    }


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"tanggal,harga\n2026-11-02,1\n", "Kolom wajib tidak ditemukan"),
        (b"", "tidak memuat baris"),
        (b"time,symbol,side,price,qty\nx,BTCUSDT,BUY,1,1\n", "Tidak ada isian yang terbaca"),
        (b"PK\x03\x04rusak", "tidak bisa dibuka"),
        (b"x" * (tl.MAX_IMPORT_BYTES + 1), "lebih besar"),
    ],
)
def test_unreadable_files_are_refused_with_a_plain_message(data, message):
    with pytest.raises(tl.ImportFailed, match=message):
        tl.parse_fills(data, "x.csv")


# ---------------------------------------------------------------------- isian -> trade
def test_scaling_in_and_a_reversing_fill_are_split_into_two_trades():
    fills, _ = tl.parse_fills(WEB_CSV.encode())
    trades, notes = tl.build_trades(fills)
    long, short = trades
    assert (long["side"], long["fills"], long["qty"]) == ("LONG", 3, pytest.approx(0.02))
    assert long["entry_price"] == pytest.approx(80250.0) and long["exit_price"] == pytest.approx(81000.0)
    assert long["gross_pnl"] == pytest.approx(15.0)
    assert long["fees"] == pytest.approx(0.32 + 0.322 + 0.972 * 2 / 3)  # fee isian pembalik dibagi menurut jumlah
    assert long["net_pnl"] == pytest.approx(long["gross_pnl"] - long["fees"])
    assert (long["entry_time"], long["exit_time"]) == (T0 + HOUR, T0 + 5 * HOUR)
    assert (short["side"], short["qty"]) == ("SHORT", pytest.approx(0.01))
    assert short["entry_price"] == pytest.approx(81000.0) and short["exit_price"] == pytest.approx(80000.0)
    assert short["fees"] == pytest.approx(0.972 / 3)  # fee BNB penutupnya tidak dikurangkan
    assert short["funding"] is None and short["r_multiple"] is None and short["exit_reason"] == "-"
    assert notes["other_fees"] == {"BNB": pytest.approx(0.0004)}
    assert notes["open_positions"] == [{"symbol": "ETHUSDT", "qty": -1.0, "since_ms": T0 + 50 * HOUR}]
    assert notes["orphans"] == 0


def test_a_closing_fill_without_an_opening_fill_is_counted_not_evaluated():
    trades, notes = tl.build_trades([fill(1, "SELL", 81000, 0.01, pnl=10.0), fill(2, "BUY", 80000, 0.01)])
    assert trades == [] and notes["orphans"] == 1
    assert notes["open_positions"][0]["qty"] == 0.01


def test_profit_is_computed_from_the_average_entry_when_the_file_has_no_profit_column():
    book = [
        fill(1, "SELL", 100.0, 2.0, pnl=None, fee=0.1),
        fill(2, "SELL", 110.0, 2.0, pnl=None, fee=0.1),
        fill(3, "BUY", 95.0, 4.0, pnl=None, fee=0.2),
    ]
    (short,), _ = tl.build_trades(book)
    assert short["side"] == "SHORT" and short["gross_pnl"] == pytest.approx((105.0 - 95.0) * 4.0)
    assert short["net_pnl"] == pytest.approx(40.0 - 0.4) and short["notional"] == pytest.approx(200 + 220 + 380)


def test_float_quantities_close_exactly_and_maker_share_is_tracked():
    book = [
        fill(1, "BUY", 100.0, 0.1, maker=True),
        fill(2, "BUY", 100.0, 0.2, maker=False),
        fill(3, "SELL", 101.0, 0.3, pnl=0.3, maker=True),  # 0,1 + 0,2 bukan tepat 0,3 dalam float
    ]
    (one,), notes = tl.build_trades(book)
    assert notes["open_positions"] == [] and one["qty"] == pytest.approx(0.3)
    assert one["maker_notional"] == pytest.approx(10.0 + 30.3)


def test_hedge_mode_keeps_long_and_short_books_apart_and_symbols_do_not_mix():
    book = [
        fill(1, "BUY", 100.0, 1.0, ps="LONG"),
        fill(2, "SELL", 100.0, 1.0, ps="SHORT"),  # membuka short, bukan menutup long
        fill(3, "SELL", 105.0, 1.0, pnl=5.0, ps="LONG"),
        fill(4, "BUY", 90.0, 1.0, pnl=10.0, ps="SHORT"),
        fill(5, "BUY", 10.0, 1.0, symbol="ETHUSDT"),
        fill(6, "SELL", 12.0, 1.0, pnl=2.0, symbol="ETHUSDT"),
    ]
    trades, _ = tl.build_trades(book)
    assert [(t["symbol"], t["side"], t["gross_pnl"]) for t in trades] == [
        ("BTCUSDT", "LONG", 5.0),
        ("BTCUSDT", "SHORT", 10.0),
        ("ETHUSDT", "LONG", 2.0),
    ]


# ---------------------------------------------------------------------- simpanan impor
def test_imports_are_saved_listed_loaded_and_deleted(tmp_path):
    fills, _ = tl.parse_fills(WEB_CSV.encode())
    name = tl.save_import(tmp_path / "real", "Riwayat Trade (1).csv", fills)
    assert name == "Riwayat_Trade_1" and tl.list_imports(tmp_path / "real") == [name]
    assert tl.load_import(tmp_path / "real", name) == fills
    assert not list((tmp_path / "real").glob("*.tmp"))
    tl.delete_import(tmp_path / "real", name)
    assert tl.list_imports(tmp_path / "real") == [] and tl.list_imports(tmp_path / "tidak_ada") == []
    assert tl.import_name("../../etc/passwd") == "passwd" and tl.import_name("???.csv") == "riwayat_trade"


@pytest.mark.parametrize("name", ["", "..", "a/b", "a\\b"])
def test_import_names_from_the_browser_cannot_leave_the_folder(tmp_path, name):
    with pytest.raises(tl.ImportFailed):
        tl.load_import(tmp_path, name)
    with pytest.raises(tl.ImportFailed):
        tl.delete_import(tmp_path, name)


# ---------------------------------------------------------------------- sesi engine
def test_session_trades_keep_engine_numbers_and_broken_rows_are_counted(tmp_path):
    rows = [trade(1, -10.0, r=-1.0), {"side": "LONG"}, trade(5, 25.0, r=2.5, side="SHORT", reason="TAKE_PROFIT")]
    make_session(tmp_path, "s1", rows, orders=[{"kind": "session"}], mode="testnet")
    loaded = tl.load_session(tmp_path, "s1")
    assert loaded["skipped"] == 1 and loaded["mirrored"] and loaded["info"]["mode"] == "testnet"
    assert loaded["identity"]["initial_equity"] == 10_000.0
    first, second = loaded["trades"]
    assert (first["symbol"], first["net_pnl"], first["r_multiple"], first["fees"]) == ("BTCUSDT", -10.0, -1.0, 1.0)
    assert first["notional"] == pytest.approx(0.01 * (80_000.0 + 80_100.0)) and first["maker_notional"] is None
    assert (second["side"], second["exit_reason"]) == ("SHORT", "TAKE_PROFIT")


def test_a_session_without_exchange_orders_is_not_mirrored_and_bad_names_are_refused(tmp_path):
    make_session(tmp_path, "s2", [])
    loaded = tl.load_session(tmp_path, "s2")
    assert loaded["trades"] == [] and loaded["orders"] == [] and not loaded["mirrored"]
    with pytest.raises(sv.ViewError):
        tl.load_session(tmp_path, "../s2")
