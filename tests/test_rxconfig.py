"""Hot reload tidak boleh terpicu oleh file data yang ditulis aplikasi sendiri.

Pengunduh candle menulis ke `<nama>.tmp` lalu menggantinya. Bila pola `.tmp` hilang dari rxconfig,
backend `reflex run` restart di tengah unduhan dan unduhannya terputus (terbukti 29 Des 2026).
"""

from __future__ import annotations

import re

import pytest
from reflex.utils import exec as reflex_exec

import rxconfig  # noqa: F401  (mengisi HOTRELOAD_IGNORE_PATTERNS saat diimpor)


def _ignored(name: str) -> bool:
    return any(re.search(pattern, name) for pattern in reflex_exec.HOTRELOAD_IGNORE_PATTERNS)


@pytest.mark.parametrize(
    "name",
    [
        "2026-02-01.parquet",
        "2026-02-01.parquet.tmp",
        "futures_1m.json",
        "futures_1m.json.tmp",
        "test_tracker.jsonl",
        # Folder sesi live engine (runtime/live/<sesi>/): ditulis ulang tiap candle.
        "state.json",
        "state.json.tmp",
        "bars.jsonl",
        "bars.jsonl.tmp",
        "base.jsonl",
        "base.jsonl.tmp",
        "trades.jsonl",
        "journal.jsonl",
        "KILL",
        # Denyut chart live ditulis tiap detik; sesi demo punya tracker sendiri.
        "live.json",
        "live.json.tmp",
        "demo_tracker.jsonl",
    ],
)
def test_data_files_do_not_trigger_hot_reload(name):
    assert _ignored(name)


def test_python_files_still_trigger_hot_reload():
    assert not _ignored("numora_quant.py")
