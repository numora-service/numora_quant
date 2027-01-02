"""Kendali proses pantau pasar: mulai, keadaan, dan berhenti. Tanpa jaringan; prosesnya skrip Python kecil."""

import signal
import sys
import time

import pytest

from numora_quant._quant_core_calculation._4_execution_n_paper_trade import watch as wt


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    monkeypatch.setattr(wt, "_CHILDREN", {})
    return tmp_path / "live"


def sleeper(monkeypatch, code="import time\nprint('hidup', flush=True)\ntime.sleep(60)"):
    monkeypatch.setattr(wt, "command", lambda *args: [sys.executable, "-u", "-c", code])


def wait_until(check, seconds=10.0):
    end = time.time() + seconds
    while time.time() < end:
        if check():
            return True
        time.sleep(0.05)
    return False


def test_command_is_the_terminal_command_without_strategy_or_keys(runtime):
    argv = wt.command(runtime, "pasar", "btcusdt", "futures")
    assert argv[:3] == [sys.executable, "-u", str(wt.SCRIPT)] and wt.SCRIPT.name == "run_live.py"
    assert argv[3:] == ["--mode", "watch", "--session", "pasar", "--symbol", "BTCUSDT", "--market", "futures"] + [
        "--runtime-dir",
        str(runtime),
    ]
    assert "--strategy" not in argv and not any("KEY" in part.upper() for part in argv)


def test_start_status_stop_of_a_real_process(runtime, monkeypatch):
    sleeper(monkeypatch)
    assert wt.status(runtime) == {"running": False, "pid": None, "log": "", "symbol": ""}
    first = wt.start(runtime, symbol="ethusdt")
    assert first["running"] and first["started"] and first["pid"] > 0 and first["symbol"] == "ETHUSDT"
    assert wt.status(runtime)["symbol"] == "ETHUSDT"  # coin yang dipantau diingat selama prosesnya hidup
    assert wt.control_dir(runtime) == runtime.parent / "watch"
    assert wait_until(lambda: wt.status(runtime)["log"] == "hidup")
    again = wt.start(runtime)  # tombol ditekan dua kali: tidak ada proses kedua
    assert again["running"] and not again["started"] and again["pid"] == first["pid"]
    assert wt.stop(runtime) is True
    assert wt.status(runtime)["running"] is False and wt.status(runtime)["symbol"] == ""
    assert not (wt.control_dir(runtime) / "pasar.pid").exists()
    assert wt.stop(runtime) is False  # sudah berhenti


def test_a_process_that_dies_is_reported_with_its_last_lines(runtime, monkeypatch):
    sleeper(monkeypatch, "print('Tidak bisa dijalankan: Binance menolak akses (HTTP 451)')\nraise SystemExit(2)")
    wt.start(runtime)
    assert wait_until(lambda: not wt.status(runtime)["running"])
    assert "HTTP 451" in wt.status(runtime)["log"]


def test_stop_falls_back_to_sigterm_when_sigint_is_ignored(runtime, monkeypatch):
    code = (
        "import signal, time\nsignal.signal(signal.SIGINT, signal.SIG_IGN)\nprint('siap', flush=True)\ntime.sleep(60)"
    )
    sleeper(monkeypatch, code)
    wt.start(runtime)
    assert wait_until(lambda: wt.status(runtime)["log"] == "siap")
    sent: list[int] = []
    import os

    def kill(pid, sign):
        sent.append(sign)
        os.kill(pid, sign)

    assert wt.stop(runtime, kill=kill, wait_seconds=0.5) is True
    assert sent == [signal.SIGINT, signal.SIGTERM]
    assert wait_until(lambda: not wt.status(runtime)["running"])


def test_stale_pid_file_and_bad_names(runtime):
    folder = wt.control_dir(runtime)
    folder.mkdir(parents=True)
    (folder / "pasar.pid").write_text("bukan angka")
    assert wt.status(runtime)["running"] is False and wt.stop(runtime) is False
    for name in ("../x", ".rahasia", "a/b"):
        with pytest.raises(wt.WatchError):
            wt.status(runtime, name)


def test_start_reports_a_process_that_cannot_be_created(runtime):
    def spawn(*args, **kwargs):
        raise FileNotFoundError("python tidak ada")

    with pytest.raises(wt.WatchError, match="tidak bisa dimulai"):
        wt.start(runtime, spawn=spawn)
    assert wt.status(runtime)["running"] is False
