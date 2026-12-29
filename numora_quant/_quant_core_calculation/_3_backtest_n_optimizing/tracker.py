"""Test tracker: buku catatan semua pengujian yang pernah dijalankan.

Kenapa perlu: makin banyak aturan dan parameter yang dicoba, makin besar peluang salah satunya tampak bagus
hanya karena kebetulan. Supaya bisa dikoreksi, jumlah percobaannya harus diketahui. Tracker menulis satu baris
JSON per pengujian ke sebuah file yang hanya ditambah, tidak pernah diubah. File itu ikut di-commit, karena
repo adalah satu-satunya memori antar sesi.

Pembukaan holdout juga dicatat di sini: `open_holdout` menulis catatannya dulu, baru memberi izin.
"""

from __future__ import annotations

import json
import math
import os
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .holdout import HoldoutPermit

KIND_BACKTEST = "backtest"
KIND_WALK_FORWARD = "walk_forward"
KIND_LEGACY = "legacy"
KIND_HOLDOUT_OPEN = "holdout_open"
KIND_MODEL_EVAL = "model_eval"  # penilaian model ML (ketepatan tebakan), bukan backtest strategi
KIND_REPLAY = "replay"  # strategi dijalankan live engine pada candle tersimpan (M6)
KIND_PAPER = "paper"  # sesi paper pada data pasar langsung; dicatat saat sesi dimulai (M6)
KIND_PARITY = "parity"  # pemeriksaan mesin: backtest vs live engine; bukan pengujian strategi (n_tests 0)
KINDS = (
    KIND_BACKTEST,
    KIND_WALK_FORWARD,
    KIND_LEGACY,
    KIND_HOLDOUT_OPEN,
    KIND_MODEL_EVAL,
    KIND_REPLAY,
    KIND_PAPER,
    KIND_PARITY,
)

DEFAULT_TRACKER_PATH = Path(__file__).resolve().parents[3] / "research" / "test_tracker.jsonl"


class TrackerError(RuntimeError):
    """File tracker rusak atau catatan tidak sah."""


def _clean(value: Any) -> Any:
    """Ubah nilai menjadi bentuk yang sah untuk JSON (NaN dan tak hingga menjadi null)."""
    if isinstance(value, Mapping):
        return {str(key): _clean(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(item) for item in value]
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return value
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if hasattr(value, "item"):  # skalar numpy
        return _clean(value.item())
    return str(value)


class TestTracker:
    """Catatan pengujian dalam file JSON Lines yang hanya ditambah.

    Args:
        path: Alamat file. Kosong = `research/test_tracker.jsonl` di root repo.
    """

    __test__ = False  # supaya pytest tidak mengira class ini berisi tes

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else DEFAULT_TRACKER_PATH

    def records(self) -> list[dict[str, Any]]:
        """Semua catatan, urut dari yang paling lama. Baris rusak menghentikan pembacaan dengan `TrackerError`,
        karena melewatinya berarti jumlah pengujian terhitung kurang."""
        if not self.path.exists():
            return []
        out: list[dict[str, Any]] = []
        with self.path.open(encoding="utf-8") as handle:
            for number, line in enumerate(handle, start=1):
                text = line.strip()
                if not text:
                    continue
                try:
                    record = json.loads(text)
                except json.JSONDecodeError as exc:
                    raise TrackerError(f"{self.path}: baris {number} bukan JSON yang sah") from exc
                if not isinstance(record, dict) or "id" not in record or "n_tests" not in record:
                    raise TrackerError(f"{self.path}: baris {number} bukan catatan pengujian")
                out.append(record)
        return out

    def append(
        self,
        *,
        kind: str,
        family: str,
        n_tests: int,
        strategy: str = "",
        hypothesis: str = "",
        note: str = "",
        now: datetime | None = None,
        **fields: Any,
    ) -> dict[str, Any]:
        """Tambah satu catatan dan kembalikan isinya (dengan `id` dan `recorded_at`).

        Args:
            kind: Jenis catatan (`backtest`, `walk_forward`, `legacy`, `holdout_open`, `model_eval`, `replay`,
                `paper`, `parity`).
            family: Keluarga hipotesis. Koreksi pengujian berganda dihitung per keluarga.
            n_tests: Berapa pengujian yang diwakili catatan ini (1 untuk satu backtest; jumlah kombinasi untuk
                pencarian parameter; 0 untuk catatan yang bukan pengujian).
            fields: Isi lain: parameter, rentang data, jumlah trade, biaya, metrik, p-value.
        """
        if kind not in KINDS:
            raise TrackerError(f"kind tidak dikenal: {kind!r}")
        if not family.strip():
            raise TrackerError("family wajib diisi")
        if isinstance(n_tests, bool) or not isinstance(n_tests, int) or n_tests < 0:
            raise TrackerError("n_tests harus bilangan bulat tidak negatif")
        existing = self.records()
        moment = now or datetime.now(UTC)
        record: dict[str, Any] = {
            "id": f"T{len(existing) + 1:06d}",
            "recorded_at": moment.astimezone(UTC).isoformat(timespec="seconds"),
            "kind": kind,
            "family": family.strip(),
            "strategy": strategy,
            "hypothesis": hypothesis,
            "n_tests": n_tests,
            "note": note,
        }
        record.update(_clean(fields))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=False, allow_nan=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        return record

    def total_tests(self, family: str | None = None) -> int:
        """Jumlah pengujian tercatat. Dengan `family`: hanya keluarga itu."""
        return sum(int(r["n_tests"]) for r in self.records() if family is None or r.get("family") == family)

    def families(self) -> dict[str, int]:
        """Jumlah pengujian per keluarga hipotesis."""
        out: dict[str, int] = {}
        for record in self.records():
            name = str(record.get("family", ""))
            out[name] = out.get(name, 0) + int(record["n_tests"])
        return out

    def holdout_openings(self) -> list[dict[str, Any]]:
        """Semua catatan pembukaan holdout dan pengujian yang menyentuh holdout."""
        return [r for r in self.records() if r.get("kind") == KIND_HOLDOUT_OPEN or r.get("touches_holdout")]

    def open_holdout(self, reason: str, what: str, *, family: str, now: datetime | None = None) -> HoldoutPermit:
        """Catat pembukaan holdout, lalu kembalikan izinnya.

        Args:
            reason: Kenapa holdout dibuka (mis. "evaluasi final strategi X setelah lolos validasi").
            what: Apa yang akan diuji, selengkap mungkin.
            family: Keluarga hipotesis yang diuji.

        Catatannya ditulis SEBELUM izin diberikan, jadi pembukaan tercatat walau pengujiannya gagal di tengah.
        Hasil pengujiannya ditulis sebagai catatan terpisah, dan wajib disalin juga ke `docs/PROGRESS.md`.
        """
        if not reason.strip() or not what.strip():
            raise TrackerError("Pembukaan holdout wajib menyebut alasan dan apa yang diuji")
        record = self.append(
            kind=KIND_HOLDOUT_OPEN,
            family=family,
            n_tests=0,
            note=f"PEMBUKAAN HOLDOUT. Alasan: {reason.strip()} | Diuji: {what.strip()}",
            now=now,
            touches_holdout=True,
        )
        return HoldoutPermit(record_id=str(record["id"]), reason=reason.strip())
