"""Memulai dan menghentikan proses "pantau pasar" (`run_live.py --mode watch`) dari halaman Execution.

Pantau pasar hanya MENAMPILKAN candle dan transaksi yang sedang berjalan (data publik Binance, tanpa API key).
Tidak ada strategi, tidak ada posisi, tidak ada order, dan tidak dihitung sebagai pengujian. Modul ini hanya
mengurus prosesnya: menjalankan perintah yang sama dengan yang bisa diketik di terminal, mencatat nomor
prosesnya, dan menghentikannya. Tanpa Reflex, supaya bisa dites sendiri.

File kendali ada di `runtime/watch/` (di samping `runtime/live/`): `<sesi>.pid` dan `<sesi>.log`.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .cli import WATCH_SESSION

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "scripts" / "run_live.py"
LOG_TAIL_LINES = 4
STOP_WAIT_SECONDS = 5.0
_CHILDREN: dict[int, Any] = {}  # proses yang dimulai proses ini (harus di-poll supaya tidak jadi zombie)


class WatchError(RuntimeError):
    """Proses pantau pasar tidak bisa dimulai."""


def control_dir(runtime_dir: str | Path) -> Path:
    return Path(runtime_dir).parent / "watch"


def _name(session: str) -> str:
    text = str(session).strip() or WATCH_SESSION
    if text in (".", "..") or text.startswith(".") or any(mark in text for mark in ("/", "\\", "\x00")):
        raise WatchError("Nama sesi pantau tidak sah.")
    return text


def _pid(path: Path) -> int | None:
    try:
        value = int(path.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None
    return value if value > 0 else None


def _alive(pid: int) -> bool:
    child = _CHILDREN.get(pid)
    if child is not None:
        if child.poll() is None:
            return True
        _CHILDREN.pop(pid, None)
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:  # prosesnya ada tetapi bukan milik kita: bukan proses pantau kita
        return False
    except OSError:
        return False
    return True


def _tail(path: Path) -> str:
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    return " | ".join(line.strip() for line in lines[-LOG_TAIL_LINES:] if line.strip())


def status(runtime_dir: str | Path, session: str = WATCH_SESSION) -> dict[str, Any]:
    """Keadaan proses pantau: `running`, `pid`, beberapa baris terakhir keluarannya (`log`), dan `symbol`."""
    name = _name(session)
    folder = control_dir(runtime_dir)
    pid = _pid(folder / f"{name}.pid")
    running = pid is not None and _alive(pid)
    try:
        symbol = (folder / f"{name}.symbol").read_text(encoding="utf-8").strip().upper()
    except OSError:
        symbol = ""
    return {
        "running": running,
        "pid": pid if running else None,
        "log": _tail(folder / f"{name}.log"),
        "symbol": symbol if running else "",
    }


def command(runtime_dir: str | Path, session: str, symbol: str, market: str) -> list[str]:
    """Perintah yang dijalankan tombol; sama dengan yang bisa diketik sendiri di terminal."""
    return [
        sys.executable,
        "-u",
        str(SCRIPT),
        "--mode",
        "watch",
        "--session",
        _name(session),
        "--symbol",
        symbol.upper(),
        "--market",
        market,
        "--runtime-dir",
        str(runtime_dir),
    ]


def start(
    runtime_dir: str | Path,
    session: str = WATCH_SESSION,
    *,
    symbol: str = "BTCUSDT",
    market: str = "futures",
    spawn: Callable[..., Any] = subprocess.Popen,
) -> dict[str, Any]:
    """Jalankan proses pantau di latar belakang. Bila sudah berjalan, tidak memulai yang kedua.

    Raises:
        WatchError: Proses tidak bisa dibuat (mis. Python atau skripnya tidak ditemukan).
    """
    name = _name(session)
    current = status(runtime_dir, name)
    if current["running"]:
        return {**current, "started": False}
    folder = control_dir(runtime_dir)
    folder.mkdir(parents=True, exist_ok=True)
    log_path = folder / f"{name}.log"
    try:
        with open(log_path, "w", encoding="utf-8") as log:
            child = spawn(
                command(runtime_dir, name, symbol, market),
                cwd=str(REPO_ROOT),
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,  # tetap hidup walau server aplikasi dimuat ulang
            )
    except OSError as exc:
        raise WatchError(f"Proses pantau pasar tidak bisa dimulai: {exc}") from exc
    _CHILDREN[int(child.pid)] = child
    (folder / f"{name}.pid").write_text(str(int(child.pid)), encoding="utf-8")
    (folder / f"{name}.symbol").write_text(symbol.upper(), encoding="utf-8")
    return {"running": True, "pid": int(child.pid), "log": "", "started": True, "symbol": symbol.upper()}


def stop(
    runtime_dir: str | Path,
    session: str = WATCH_SESSION,
    *,
    kill: Callable[[int, int], None] = os.kill,
    sleep: Callable[[float], None] = time.sleep,
    wait_seconds: float = STOP_WAIT_SECONDS,
) -> bool:
    """Hentikan proses pantau. Mengembalikan True bila ada proses yang dihentikan.

    Pertama SIGINT (sama dengan Ctrl+C: sesi menulis catatan berhenti), lalu SIGTERM bila belum berhenti.
    """
    name = _name(session)
    path = control_dir(runtime_dir) / f"{name}.pid"
    pid = _pid(path)
    if pid is None or not _alive(pid):
        path.unlink(missing_ok=True)
        return False
    for sign in (signal.SIGINT, signal.SIGTERM):
        try:
            kill(pid, sign)
        except OSError:
            break
        waited = 0.0
        while waited < wait_seconds and _alive(pid):
            sleep(0.1)
            waited += 0.1
        if not _alive(pid):
            break
    path.unlink(missing_ok=True)
    return True


__all__ = ["WatchError", "command", "control_dir", "start", "status", "stop"]
