"""Penyimpanan satu sesi live engine di disk, supaya sesi bisa dilanjutkan dan dilihat ulang.

Satu sesi = satu folder (bawaan `runtime/live/<nama_sesi>/` di root repo, tidak ikut di-commit):

- `state.json`   keadaan kecil engine (saldo, posisi, keadaan risk engine, keputusan tertunda). Ditulis ulang
                 tiap candle dasar secara atomik (tulis ke file sementara lalu ganti nama).
- `bars.jsonl`   candle strategi yang sudah tutup, satu baris per candle, ditambah ekuitas di tutup candle itu.
- `base.jsonl`   candle dasar (bawaan 1 menit) yang sudah tutup, satu baris per candle. Hanya untuk layar:
                 bahan Volume Profile dan TPO di chart live. Tidak pernah dibaca kembali oleh engine, jadi
                 baris ganda (candle yang diproses ulang setelah proses mati) boleh ada; pembaca membuangnya.
- `flow.jsonl`   ringkasan transaksi (aggTrade) per candle dasar: harga -> volume beli agresif dan jual agresif.
                 Hanya untuk layar: bahan Footprint di chart live. Tidak pernah dibaca kembali oleh engine.
- `trades.jsonl` trade yang sudah tertutup, satu baris per trade.
- `journal.jsonl` buku harian kejadian: mulai, sinyal, order ditolak, masuk, keluar, kill switch, berhenti.
- `live.json`    denyut tiap detik untuk layar: candle yang sedang berjalan, harga terakhir, status
                 koneksi. Hanya untuk ditampilkan; tidak pernah dibaca kembali oleh engine.
- `KILL`         file kosong buatan pemilik. Selama file ini ada, order pembuka posisi ditolak.

Semua nama file di atas tidak memicu hot reload Reflex (lihat `rxconfig.py`).
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

import pandas as pd

from .._1_data_n_research.features.incremental.bar import Bar
from .engine import EVENT_BAR, EVENT_EXIT, LiveEngine

DEFAULT_RUNTIME_DIR = Path(__file__).resolve().parents[3] / "runtime" / "live"
STORE_VERSION = 1
_FLOW_TAIL_BYTES = 262_144  # ekor `flow.jsonl` yang dibaca untuk mencari id transaksi terakhir


class SessionError(RuntimeError):
    """Folder sesi tidak bisa dipakai (sudah ada, belum ada, atau isinya rusak)."""


def _dumps(payload: Mapping[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, allow_nan=False)


def _read_lines(path: Path) -> list[dict[str, Any]]:
    """Baca file JSON Lines. Baris terakhir yang terpotong (proses mati saat menulis) dibuang; baris rusak di
    tengah file menghentikan pembacaan."""
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    lines = path.read_text(encoding="utf-8").splitlines()
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            if number == len(lines):
                break
            raise SessionError(f"{path}: baris {number} bukan JSON yang sah") from exc
        rows.append(row)
    return rows


def _write_atomic(path: Path, text: str) -> None:
    temp = path.with_name(path.name + ".tmp")
    with temp.open("w", encoding="utf-8") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)


def _base_row(bar: Bar, equity: float | None = None) -> dict[str, Any]:
    taker = bar.taker_buy_base
    return {
        "open_time": int(bar.open_time),
        "open": float(bar.open),
        "high": float(bar.high),
        "low": float(bar.low),
        "close": float(bar.close),
        "volume": float(bar.volume),
        "taker_buy_base": None if taker != taker else float(taker),
        # Ekuitas akun saat candle dasar ini tutup. None untuk candle pemanasan dan isi mundur (belum ada akun).
        "equity": None if equity is None or equity != equity else float(equity),
    }


class SessionStore:
    """Folder satu sesi.

    Args:
        directory: Alamat folder sesi.
    """

    def __init__(self, directory: str | Path) -> None:
        self.directory = Path(directory)
        self.state_path = self.directory / "state.json"
        self.bars_path = self.directory / "bars.jsonl"
        self.trades_path = self.directory / "trades.jsonl"
        self.journal_path = self.directory / "journal.jsonl"
        self.kill_path = self.directory / "KILL"
        self.live_path = self.directory / "live.json"
        self.base_path = self.directory / "base.jsonl"
        self.flow_path = self.directory / "flow.jsonl"

    def exists(self) -> bool:
        """True bila sesi ini sudah pernah disimpan."""
        return self.state_path.exists()

    def _append(self, path: Path, rows: Iterable[Mapping[str, Any]]) -> None:
        text = "".join(_dumps(row) + "\n" for row in rows)
        if not text:
            return
        self.directory.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()

    # ------------------------------------------------------------------ tulis
    def log(self, kind: str, time_ms: int | None, **fields: Any) -> None:
        """Tambah satu baris ke buku harian (kejadian di luar engine: mulai, sambung ulang, berhenti)."""
        self._append(self.journal_path, [{"type": kind, "time_ms": time_ms, **fields}])

    def write_warmup(self, history: pd.DataFrame) -> None:
        """Simpan candle pemanasan ke `bars.jsonl` supaya riwayat bisa dipulihkan saat sesi dilanjutkan.

        Dipanggil sekali saat sesi baru dimulai dan MENGGANTI isi `bars.jsonl`: bila percobaan mulai sebelumnya
        mati sebelum `state.json` tertulis, sisa candle pemanasannya tidak boleh bercampur dengan yang baru.
        """
        rows = []
        for row in history.itertuples(index=False):
            taker = float(row.taker_buy_base)
            rows.append(
                {
                    "open_time": int(row.open_time),
                    "open": float(row.open),
                    "high": float(row.high),
                    "low": float(row.low),
                    "close": float(row.close),
                    "volume": float(row.volume),
                    "taker_buy_base": None if taker != taker else taker,
                    "equity": None,
                    "time_ms": None,
                }
            )
        self.directory.mkdir(parents=True, exist_ok=True)
        _write_atomic(self.bars_path, "".join(_dumps(row) + "\n" for row in rows))

    def write_base(self, bars: Iterable[Bar]) -> int:
        """Tulis candle dasar ke `base.jsonl`, MENGGANTI isinya. Mengembalikan jumlah baris yang ditulis.

        Dipakai saat sesi baru dimulai (candle pemanasan) dan saat sesi lama yang belum punya file ini
        dilanjutkan (isi mundur dari REST).
        """
        rows = [_base_row(bar) for bar in bars]
        self.directory.mkdir(parents=True, exist_ok=True)
        _write_atomic(self.base_path, "".join(_dumps(row) + "\n" for row in rows))
        return len(rows)

    def append_base(self, bar: Bar, equity: float | None = None) -> None:
        """Tambah satu candle dasar yang baru tutup ke `base.jsonl`, beserta ekuitas akun saat candle itu tutup
        (dipakai garis ekuitas pada chart timeframe kecil)."""
        self._append(self.base_path, [_base_row(bar, equity)])

    def append_flow(self, rows: Iterable[Mapping[str, Any]]) -> None:
        """Tambah ringkasan transaksi per candle dasar ke `flow.jsonl` (bahan Footprint di chart live; lihat
        `trade_flow.FlowBuilder`). Hanya untuk layar, tidak pernah dibaca engine."""
        text = "".join(_dumps(row) + "\n" for row in rows)
        if not text:
            return
        self.directory.mkdir(parents=True, exist_ok=True)
        with self.flow_path.open("a+b") as handle:
            # Proses yang mati di tengah menulis meninggalkan baris tanpa akhir. Tanpa pemisah, baris baru
            # menempel ke sisa itu dan ikut tidak terbaca.
            size = handle.seek(0, os.SEEK_END)
            if size:
                handle.seek(size - 1)
                if handle.read(1) != b"\n":
                    text = "\n" + text
            handle.seek(0, os.SEEK_END)
            handle.write(text.encode("utf-8"))
            handle.flush()

    def last_flow_row(self) -> dict[str, Any] | None:
        """Baris utuh terakhir di `flow.jsonl` yang punya `last_id` (id aggTrade terakhir), atau None.

        Dipakai saat sesi dilanjutkan: stream transaksi meneruskan dari `last_id` itu dan `FlowBuilder.restore`
        melanjutkan menitnya. Hanya ekor file yang dibaca. Baris rusak (terpotong, bukan JSON, angka raksasa,
        susunan terlalu dalam) dilewati; fungsi ini tidak pernah melempar exception karena isi file.
        """
        try:
            with self.flow_path.open("rb") as handle:
                size = handle.seek(0, os.SEEK_END)
                handle.seek(max(size - _FLOW_TAIL_BYTES, 0))
                tail = handle.read().decode("utf-8", errors="replace")
        except OSError:
            return None
        for line in reversed(tail.splitlines()):
            try:
                row = json.loads(line)
            except (ValueError, RecursionError):  # JSONDecodeError turunan ValueError
                continue  # baris terpotong (awal ekor, atau proses mati di tengah menulis) atau rusak
            value = row.get("last_id") if isinstance(row, dict) else None
            if isinstance(value, int) and not isinstance(value, bool):
                return dict(row)
        return None

    def last_flow_id(self) -> int | None:
        """Id aggTrade terakhir yang tersimpan di `flow.jsonl`, atau None bila belum ada."""
        row = self.last_flow_row()
        return None if row is None else int(row["last_id"])

    def save(self, engine: LiveEngine, events: Iterable[Mapping[str, Any]] = ()) -> None:
        """Tulis kejadian satu candle dasar ke file yang sesuai, lalu simpan keadaan engine.

        Urutannya sengaja: file yang hanya ditambah dulu, `state.json` terakhir. Bila proses mati di tengah,
        `state.json` masih keadaan sebelum candle itu dan baris yang berlebih dibuang saat `restore`.
        """
        bars, trades, journal = [], [], []
        for event in events:
            kind = event.get("type")
            if kind == EVENT_BAR:
                bars.append({key: value for key, value in event.items() if key != "type"})
                continue
            if kind == EVENT_EXIT:
                trades.append({key: value for key, value in event.items() if key not in ("type", "time_ms")})
            journal.append(event)
        self._append(self.bars_path, bars)
        self._append(self.trades_path, trades)
        self._append(self.journal_path, journal)
        self.directory.mkdir(parents=True, exist_ok=True)
        payload = {"store_version": STORE_VERSION, "engine": engine.state_dict()}
        _write_atomic(self.state_path, json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=1))

    def write_live(self, payload: Mapping[str, Any]) -> None:
        """Tulis denyut layar ke `live.json` (ganti nama atomik, tanpa fsync karena ditulis tiap detik dan
        boleh hilang). Nilai NaN ditolak supaya pembaca di browser tidak tersandung."""
        self.directory.mkdir(parents=True, exist_ok=True)
        temp = self.live_path.with_name(self.live_path.name + ".tmp")
        temp.write_text(_dumps(payload), encoding="utf-8")
        os.replace(temp, self.live_path)

    def read_live(self) -> dict[str, Any] | None:
        """Isi `live.json`, atau None bila belum ada atau tidak terbaca."""
        try:
            payload = json.loads(self.live_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return payload if isinstance(payload, dict) else None

    # ------------------------------------------------------------------ baca
    def restore(self, engine: LiveEngine) -> dict[str, int]:
        """Pulihkan `engine` dari folder sesi. Mengembalikan jumlah baris yang dimuat dan yang dibuang.

        Baris di `bars.jsonl` dan `trades.jsonl` yang lebih baru dari `state.json` (sisa proses yang mati di
        tengah candle) dibuang dan filenya dirapikan, supaya candle itu bisa diproses ulang tanpa baris ganda.
        """
        if not self.exists():
            raise SessionError(f"Sesi belum ada di {self.directory}")
        try:
            payload = json.loads(self.state_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise SessionError(f"{self.state_path} bukan JSON yang sah") from exc
        if payload.get("store_version") != STORE_VERSION:
            raise SessionError(f"Versi folder sesi {payload.get('store_version')} tidak didukung.")
        state = payload["engine"]
        last_base = state["last_base_time"]
        config = engine.config
        horizon = -1 if last_base is None else int(last_base) + config.base_ms  # akhir candle dasar terakhir

        all_bars = _read_lines(self.bars_path)
        seen: set[int] = set()
        bars = []
        for row in all_bars:
            open_time = int(row["open_time"])
            if open_time + config.bar_ms <= horizon and open_time not in seen:
                seen.add(open_time)
                bars.append(row)
        all_trades = _read_lines(self.trades_path)
        # Jumlah trade dicocokkan dengan `state.json` oleh `load_state_dict`; bila tidak cocok, sesi ditolak.
        # Trade yang ditutup `on_open` keluar tepat di waktu buka candle berikutnya (= `horizon`); ia sah hanya
        # bila `state.json` sudah mencatat bahwa awal candle itu sudah dieksekusi.
        seen = state.get("open_seen")
        limit = horizon + 1 if seen is not None and int(seen[0]) == horizon else horizon
        trades = [row for row in all_trades if int(row["exit_time"]) < limit]

        history = [
            Bar(
                int(row["open_time"]),
                float(row["open"]),
                float(row["high"]),
                float(row["low"]),
                float(row["close"]),
                float(row["volume"]),
                float("nan") if row.get("taker_buy_base") is None else float(row["taker_buy_base"]),
            )
            for row in bars  # engine sendiri yang memotong ke `max_history` candle terakhir
        ]
        equity = [(int(row["time_ms"]), float(row["equity"])) for row in bars if row.get("equity") is not None]
        engine.load_state_dict(state, history=history, trades=trades, equity=equity)

        dropped = (len(all_bars) - len(bars)) + (len(all_trades) - len(trades))
        if len(all_bars) != len(bars):
            _write_atomic(self.bars_path, "".join(_dumps(row) + "\n" for row in bars))
        if len(all_trades) != len(trades):
            _write_atomic(self.trades_path, "".join(_dumps(row) + "\n" for row in trades))
        return {"bars": len(bars), "trades": len(trades), "dropped_lines": dropped}

    def read_journal(self) -> list[dict[str, Any]]:
        """Isi buku harian, urut dari yang paling lama."""
        return _read_lines(self.journal_path)


__all__ = ["DEFAULT_RUNTIME_DIR", "SessionError", "SessionStore"]
