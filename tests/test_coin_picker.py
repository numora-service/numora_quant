"""Pemilih coin di kepala halaman: state dan sambungannya ke tiap halaman, tanpa server dan tanpa jaringan."""

import asyncio

import pandas as pd
import pytest

from numora_quant._components.coin import coin_picker as cp
from numora_quant._components.coin.coin_picker import Coin_State
from numora_quant._components.template.terminal_template import terminal_template
from numora_quant._quant_core_calculation._1_data_n_research.io import coin_store
from numora_quant._quant_core_calculation._2_strategy.risk.models import SymbolFilters
from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp import research_chart_opt as rco
from numora_quant._quant_core_visual._4_execution_n_paper_trade import index as execution_page

RULES = SymbolFilters(symbol="ETHUSDT", tick_size="0.01", step_size="0.001", min_qty="0.001", min_notional="20")


class FakeClient:
    """Pengganti `httpx.AsyncClient`: mencatat permintaan dan menjawab dari antrean."""

    posts: list[dict] = []
    answers: list[dict] = []
    statuses: list[dict] = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def post(self, url, json, timeout):
        assert url.endswith("/fast_api/download_vision")
        FakeClient.posts.append(json)
        return Reply(FakeClient.answers.pop(0))

    async def get(self, url, params, timeout):
        assert url.endswith("/fast_api/download_status")
        return Reply(FakeClient.statuses.pop(0))


class Reply:
    status_code = 200

    def __init__(self, body):
        self._body = body

    def json(self):
        return self._body


@pytest.fixture
def state(tmp_path, monkeypatch):
    FakeClient.posts, FakeClient.answers, FakeClient.statuses = [], [], []
    monkeypatch.setattr(cp.httpx, "AsyncClient", FakeClient)
    monkeypatch.setattr(cp, "DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(cp, "POLL_SECONDS", 0.0)
    monkeypatch.setattr(cp, "fetch_symbol_filters", lambda symbol, market="futures": RULES)
    return Coin_State(_reflex_internal_init=True)


def run(event, obj, *args):
    return asyncio.run(event.fn(obj, *args))


def test_add_checks_the_symbol_and_keeps_its_exchange_rules(state, monkeypatch):
    state.set_open(True)
    assert [row["symbol"] for row in state.Rows] == ["BTCUSDT"] and state.Rows[0]["active"] == "1"
    state.set_new("eth/usdt")
    run(Coin_State.add, state)
    assert state.Coins == ["BTCUSDT", "ETHUSDT"] and state.Active == "BTCUSDT" and state.New == ""
    assert coin_store.filters("ETHUSDT")["tick_size"] == "0.01" and state.Error == ""
    assert state.Rows[1] == {
        "symbol": "ETHUSDT",
        "active": "0",
        "range": "belum ada candle lokal",
        "days": "",
        "tick": "0.01",
        "warn": "",
    }
    state.set_new("ETHUSDT")
    run(Coin_State.add, state)
    assert "sudah ada" in state.Error

    def missing(symbol, market="futures"):
        raise KeyError(symbol)

    monkeypatch.setattr(cp, "fetch_symbol_filters", missing)
    state.set_new("SALAHUSDT")
    run(Coin_State.add, state)
    assert "tidak ada di Binance" in state.Error and state.Coins == ["BTCUSDT", "ETHUSDT"]

    def offline(symbol, market="futures"):
        raise ConnectionError("HTTP 451")

    monkeypatch.setattr(cp, "fetch_symbol_filters", offline)
    state.set_new("SOLUSDT")
    run(Coin_State.add, state)  # Binance tidak terjangkau: tetap ditambahkan, dengan keterangan
    assert state.Coins[-1] == "SOLUSDT" and "belum bisa diperiksa" in state.Error
    state.remove("SOLUSDT")
    assert state.Coins == ["BTCUSDT", "ETHUSDT"]
    state.remove("BTCUSDT")
    assert "sedang aktif" in state.Error and state.Coins == ["BTCUSDT", "ETHUSDT"]


def test_picking_a_coin_saves_it_starts_the_download_and_reloads_the_page(state):
    coin_store.add("ETHUSDT")
    coin_store.set_since("2026-10")
    state.load()
    FakeClient.answers = [{"status": "success", "job": "ETHUSDT:futures:1m", "message": "Unduhan dimulai."}]
    event = run(Coin_State.pick, state, "ETHUSDT")
    assert coin_store.active() == "ETHUSDT" and state.Active == "ETHUSDT"
    (sent,) = FakeClient.posts
    assert (sent["symbol"], sent["interval"], sent["derivative"], sent["data_type"]) == (
        "ETHUSDT",
        "1m",
        "futures",
        "klines",
    )
    assert sent["start_date"] == "2026-10-01" and sent["download_type"] == "daily" and sent["DATA_DIR"] == cp.DATA_DIR
    assert state.Busy and state.Note_Kind == "run" and "ETHUSDT" in state.Note
    assert cp.RELOAD in str(event)
    assert state.load() is Coin_State.watch  # sesudah halaman dimuat ulang, unduhan dipantau lagi
    assert run(Coin_State.pick, state, "ETHUSDT") is None and len(FakeClient.posts) == 1  # coin sama: tidak ada apa-apa


def test_a_refused_download_is_reported_and_the_coin_still_changes(state):
    coin_store.add("ETHUSDT")
    FakeClient.answers = [{"status": "rejected", "message": "Tanggal tidak bisa dibaca."}]
    run(Coin_State.pick, state, "ETHUSDT")
    assert state.Active == "ETHUSDT" and not state.Busy
    assert state.Note_Kind == "bad" and "Tanggal tidak bisa dibaca" in state.Note
    assert state.load() is None


def test_watch_reports_progress_and_estimates_the_tick_when_rules_are_missing(state, tmp_path, monkeypatch):
    coin_store.add("XRPUSDT")
    folder = tmp_path / "data" / "XRPUSDT" / "futures" / "1m"
    folder.mkdir(parents=True)
    pd.DataFrame({"open": [2.1234], "high": [2.13], "low": [2.1], "close": [2.12]}).to_parquet(
        folder / "2026-12-31.parquet"
    )
    FakeClient.answers = [{"status": "success", "job": "XRPUSDT:futures:1m"}]
    FakeClient.statuses = [
        {"state": "running", "message": "Mengunduh 2026-12 (bagian 1 dari 1)"},
        {"state": "done", "ok": True, "message": "Selesai: XRPUSDT futures 1m, 1.440 candle disimpan."},
    ]
    seen: list[str] = []
    say = Coin_State._say

    def record(self, kind, text):
        seen.append(text)
        say(self, kind, text)

    monkeypatch.setattr(Coin_State, "_say", record)
    obj = state
    obj.load()
    assert run(Coin_State.download, obj, "XRPUSDT") is Coin_State.watch
    run(Coin_State.watch, obj)
    assert any("bagian 1 dari 1" in note for note in seen)
    assert not obj.Busy and obj.Note_Kind == "ok" and "1.440 candle" in obj.Note
    assert coin_store.known_tick("XRPUSDT") == 0.0001 and coin_store.tick_source("XRPUSDT") == "perkiraan"
    assert obj.load() is None  # unduhan selesai: tidak ada yang dipantau lagi
    assert obj.Note == "" and obj.Note_Kind == ""  # halaman berikutnya sudah memakai data baru: catatan dihapus
    rows = {row["symbol"]: row for row in cp.coin_rows(coin_store.load(), cp.DATA_DIR)}
    assert "perkiraan" in rows["XRPUSDT"]["tick"] and "profilnya kasar" in rows["XRPUSDT"]["warn"]


def test_since_must_be_a_month(state):
    state.set_since("kemarin")
    assert "Unduh sejak" in state.Error and state.Since == coin_store.DEFAULT_SINCE
    state.set_since("2022-03")
    assert state.Error == "" and state.Since == "2022-03" and coin_store.load()["since"] == "2022-03"


def test_research_chart_follows_the_active_coin(tmp_path, monkeypatch):
    chart = rco.Chart_State(_reflex_internal_init=True)
    chart.Monthly_Key = "lama"
    chart.Selected_Days = ["2026-12-05T08:00:00+08:00"]
    chart.sync_coin()
    assert chart.SYMBOL == "BTCUSDT" and chart.Monthly_Key == "lama"  # coin sama: data bulan tidak dimuat ulang
    assert chart.Selected_Days == ["2026-12-05T08:00:00+08:00"]
    coin_store.add("ETHUSDT")
    coin_store.set_active("ETHUSDT")
    chart.sync_coin()
    assert chart.SYMBOL == "ETHUSDT" and chart.Monthly_Key == ""
    # tanggal dan data bulan coin lama dibuang, supaya chart tidak menunjuk hari yang belum ada di coin baru
    assert chart.Selected_Days == [] and chart.Session_PointIndex == [] and chart.Monthly_Dataframe.empty
    monkeypatch.setattr(rco, "DATA_DIR_BASE", tmp_path)
    assert rco.month_data_key("2026-12-05", "1d", "ETHUSDT") != rco.month_data_key("2026-12-05", "1d", "BTCUSDT")
    assert rco.month_data_key("2026-12-05", "1d").startswith("BTCUSDT|2026-12|")


def test_the_picker_is_in_the_page_head_and_the_watch_button_names_the_coin():
    page = str(terminal_template(lambda: execution_page.rx.text("isi")))
    assert "coin-picker" in page and "Kelola coin" in page and "Unduh sejak" in page
    text = str(cp._dialog())
    for part in ("aggTrades", "Seasonal dan Machine Learning masih menghitung BTCUSDT", "hitungan pengujian"):
        assert part in text
    assert "coin__state.active" in str(execution_page._watch_button()).lower()


def test_built_in_ticks_match_the_row_size_dictionary_and_are_never_estimated(state, tmp_path):
    for symbol in sorted(cp.ROW_SIZE_BUILT_IN | {"XRPUSDT"}):
        if symbol != "BTCUSDT":
            coin_store.add(symbol)
        before = cp.get_row_size(symbol, 1)
        coin_store.set_tick(symbol, 0.5)  # tick tersimpan yang sengaja berbeda
        changed = cp.get_row_size(symbol, 1) != before
        assert changed == (symbol not in cp.ROW_SIZE_BUILT_IN), symbol  # kamus lama menang; coin lain ikut catatan
    rows = {row["symbol"]: row for row in cp.coin_rows(coin_store.load(), str(tmp_path / "data"))}
    assert rows["BTCUSDT"]["tick"] == "0.1" and rows["ETHUSDT"]["tick"] == "0.01"
    assert "perkiraan" in rows["XRPUSDT"]["tick"]


def test_downloading_a_built_in_coin_does_not_store_an_estimated_tick(state, tmp_path):
    coin_store.add("SOLUSDT")
    folder = tmp_path / "data" / "SOLUSDT" / "futures" / "1m"
    folder.mkdir(parents=True)
    pd.DataFrame({"open": [150.12], "high": [150.2], "low": [150.0], "close": [150.1]}).to_parquet(
        folder / "2026-12-31.parquet"
    )
    FakeClient.answers = [{"status": "success", "job": "SOLUSDT:futures:1m"}]
    FakeClient.statuses = [{"state": "done", "ok": True, "message": "Selesai: SOLUSDT futures 1m."}]
    state.load()
    assert run(Coin_State.download, state, "SOLUSDT") is Coin_State.watch
    run(Coin_State.watch, state)
    assert state.Note_Kind == "ok" and coin_store.tick_source("SOLUSDT") == ""
    rows = {row["symbol"]: row for row in cp.coin_rows(coin_store.load(), cp.DATA_DIR)}
    assert rows["SOLUSDT"]["tick"] == "0.01"
