"""Pengaman holdout: data holdout tidak boleh terbaca atau diuji tanpa pembukaan yang tercatat.

Holdout adalah potongan data yang sengaja tidak dilihat selama riset, supaya ada satu ujian terakhir yang
jujur. Sekali dipakai untuk memilih sesuatu, ia bukan holdout lagi. Karena itu mesin backtest menolak rentang
waktu yang menyentuh holdout, kecuali diberi izin dari `TestTracker.open_holdout`, yang lebih dulu menulis
catatan pembukaannya.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime


def utc_ms(year: int, month: int, day: int) -> int:
    """Milidetik epoch untuk pukul 00.00 UTC pada tanggal itu (= 08.00 WITA)."""
    return int(datetime(year, month, day, tzinfo=UTC).timestamp() * 1000)


def format_ms(time_ms: int) -> str:
    """Waktu epoch milidetik sebagai teks UTC, mis. `2026-05-01 00:00`."""
    return datetime.fromtimestamp(time_ms / 1000, tz=UTC).strftime("%Y-%m-%d %H:%M")


class HoldoutError(RuntimeError):
    """Rentang waktu menyentuh holdout tanpa izin yang tercatat."""


@dataclass(frozen=True)
class HoldoutPolicy:
    """Rentang holdout `[start_ms, end_ms)` dalam milidetik epoch UTC.

    Args:
        start_ms: Awal holdout (termasuk).
        end_ms: Akhir holdout (tidak termasuk).
        label: Nama rentang untuk pesan dan catatan.
    """

    start_ms: int
    end_ms: int
    label: str = ""

    def __post_init__(self) -> None:
        if self.end_ms <= self.start_ms:
            raise ValueError("end_ms holdout harus sesudah start_ms")

    def overlaps(self, start_ms: int, end_ms: int) -> bool:
        """True bila rentang `[start_ms, end_ms)` bersinggungan dengan holdout."""
        return start_ms < self.end_ms and end_ms > self.start_ms


# Pembagian data di AGENTS.md bagian 7: holdout 1 Mei sampai 25 Des 2026 (hari dihitung dari 00.00 UTC).
PROJECT_HOLDOUT = HoldoutPolicy(utc_ms(2026, 5, 1), utc_ms(2026, 12, 26), "1 Mei-25 Des 2026")


@dataclass(frozen=True)
class HoldoutPermit:
    """Izin memakai holdout. Hanya dibuat oleh `TestTracker.open_holdout`, yang mencatat pembukaannya.

    Args:
        record_id: Nomor catatan pembukaan di test tracker.
        reason: Alasan pembukaan.
    """

    record_id: str
    reason: str


def check_range(start_ms: int, end_ms: int, policy: HoldoutPolicy | None, permit: HoldoutPermit | None) -> bool:
    """Periksa rentang `[start_ms, end_ms)` terhadap holdout.

    Mengembalikan True bila rentang menyentuh holdout dan izinnya ada. Tanpa izin: `HoldoutError`.
    """
    if policy is None or not policy.overlaps(start_ms, end_ms):
        return False
    if permit is None or not permit.record_id or not permit.reason.strip():
        raise HoldoutError(
            f"Rentang {format_ms(start_ms)} sampai {format_ms(end_ms)} UTC menyentuh holdout "
            f"({policy.label or 'tanpa nama'}: {format_ms(policy.start_ms)} sampai {format_ms(policy.end_ms)}). "
            "Holdout hanya dibuka di evaluasi final lewat TestTracker.open_holdout, dan pembukaannya dicatat."
        )
    return True
