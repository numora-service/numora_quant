"""Tombol "Pantau pasar live" di halaman Execution: state dan susunan, tanpa server dan tanpa jaringan."""

import json
import os
import time

import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io import coin_store
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import watch as wt
from numora_quant._quant_core_visual._4_execution_n_paper_trade import _states as states
from numora_quant._quant_core_visual._4_execution_n_paper_trade import index as page
from numora_quant._quant_core_visual._4_execution_n_paper_trade._states import WATCH_SESSION, Execution_State


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setattr(states, "DEFAULT_RUNTIME_DIR", tmp_path / "live")
    calls: list[str] = []
    box = {"running": False, "log": "", "started": True, "symbol": ""}

    def status(runtime_dir, session):
        assert session == WATCH_SESSION
        return {
            "running": box["running"],
            "pid": 7 if box["running"] else None,
            "log": box["log"],
            "symbol": box["symbol"] if box["running"] else "",
        }

    def start(runtime_dir, session, *, symbol="BTCUSDT"):
        calls.append("start")
        was = box["running"]
        box["running"] = True
        if not was:
            box["symbol"] = symbol
        return {"running": True, "pid": 7, "log": "", "started": box["started"] and not was}

    def stop(runtime_dir, session):
        calls.append("stop")
        box["running"] = False
        return True

    monkeypatch.setattr(wt, "status", status)
    monkeypatch.setattr(wt, "start", start)
    monkeypatch.setattr(wt, "stop", stop)
    obj = Execution_State(_reflex_internal_init=True)
    monkeypatch.setattr(Execution_State, "_refresh", lambda self, **kwargs: ("refresh", kwargs.get("full", False)))
    return obj, box, calls, tmp_path / "live"


def make_session(root, name, *, age=0.0):
    folder = root / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "state.json").write_text("{}")
    (folder / "live.json").write_text(json.dumps({"running": True}))
    stamp = time.time() - age
    os.utime(folder / "live.json", (stamp, stamp))
    return folder


def test_button_starts_the_watch_and_the_new_session_is_selected_when_its_first_beat_arrives(state):
    obj, box, calls, root = state
    make_session(root, "tn2", age=3600)
    make_session(root, WATCH_SESSION, age=3600)  # sisa pantau lama: tidak boleh langsung dipilih
    obj.Session = "tn2"
    assert obj.start_watch() is None
    assert calls == ["start"] and obj.Watch_Running and obj.Watch_Starting and "Mengunduh candle" in obj.Watch_Note
    assert obj.tick() == ("refresh", False) and obj.Session == "tn2"  # denyut baru belum ada
    make_session(root, WATCH_SESSION)  # proses menulis denyut pertamanya
    assert obj.tick() == ("refresh", True)
    assert obj.Session == WATCH_SESSION and not obj.Watch_Starting and obj.Watch_Note == ""
    assert obj.Chart_Minutes == "" and WATCH_SESSION in obj.Sessions
    assert obj.tick() == ("refresh", False)  # sesudah itu detik biasa


def test_a_watch_that_dies_before_its_first_candle_shows_why(state):
    obj, box, calls, root = state
    obj.start_watch()
    box.update(running=False, log="Tidak bisa dijalankan: Binance menolak akses (HTTP 451)")
    obj.tick()
    assert not obj.Watch_Running and not obj.Watch_Starting
    assert obj.Watch_Note.startswith("Pantau pasar berhenti sebelum mulai.") and "HTTP 451" in obj.Watch_Note
    assert obj.Session == ""


def test_pressing_start_while_it_already_runs_just_shows_the_running_session(state):
    obj, box, calls, root = state
    make_session(root, "tn2", age=60)
    make_session(root, WATCH_SESSION, age=1)
    box["running"] = True
    obj.Session = "tn2"
    assert obj.start_watch() == ("refresh", True)
    assert obj.Session == WATCH_SESSION and not obj.Watch_Starting


def test_stop_button_stops_only_the_watch_process(state):
    obj, box, calls, root = state
    obj.start_watch()
    assert obj.stop_watch() == ("refresh", False)
    assert calls == ["start", "stop"] and not obj.Watch_Running and not obj.Watch_Starting
    assert "dihentikan" in obj.Watch_Note


def test_start_failure_is_shown_and_page_load_reads_the_process_state(state, monkeypatch):
    obj, box, calls, root = state

    def broken(runtime_dir, session, *, symbol="BTCUSDT"):
        raise wt.WatchError("Proses pantau pasar tidak bisa dimulai: python tidak ada")

    monkeypatch.setattr(wt, "start", broken)
    assert obj.start_watch() is None and "tidak bisa dimulai" in obj.Watch_Note and not obj.Watch_Running
    box["running"] = True
    obj.on_load()
    assert obj.Watch_Running


def test_watch_follows_the_active_coin_and_restarts_when_the_coin_changes(state):
    obj, box, calls, _ = state
    obj.start_watch()
    assert calls == ["start"] and box["symbol"] == "BTCUSDT"
    obj.start_watch()  # coin sama: proses yang sudah jalan dibiarkan
    assert calls == ["start", "start"] and box["symbol"] == "BTCUSDT"
    coin_store.add("ETHUSDT")
    coin_store.set_active("ETHUSDT")
    obj.start_watch()  # coin diganti: pantauan BTCUSDT dihentikan, lalu ETHUSDT dimulai
    assert calls == ["start", "start", "stop", "start"] and box["symbol"] == "ETHUSDT"


def test_page_builds_with_the_watch_button_and_its_explanation():
    text = str(page._toolbar()) + str(page._watch_note()) + str(page._usage())
    for needle in ("Pantau pasar live", "Hentikan pantau", "tanpa strategi, tanpa order", "bukan pengujian"):
        assert needle in text
    assert "API key" in text  # keterangan: data publik, tanpa API key
