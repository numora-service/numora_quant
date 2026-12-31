"""Kumpulkan potret opsi Binance SAAT INI dan hitung gamma exposure-nya. Tanpa API key.

Binance tidak menerbitkan riwayat opsi sesudah 23 Oktober 2023, jadi riwayat hanya bisa dikumpulkan maju: tiap
potret yang diambil skrip ini ditambahkan ke store yang sama dengan arsip 2023 dan langsung muncul di indikator
"Gamma exposure" dan "Option walls" pada chart Simulasi.

Tanpa pilihan: ambil satu potret lalu selesai. Dengan `--every 60`: ambil satu potret tiap 60 menit sampai
dihentikan dengan Ctrl+C. Komputer harus menyala dan terhubung internet selama itu; jam yang terlewat tetap kosong.
"""

from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Sequence
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from numora_quant._quant_core_calculation._1_data_n_research.io.base import DataSourceError  # noqa: E402
from numora_quant._quant_core_calculation._1_data_n_research.io.binance_client import (  # noqa: E402
    RegionBlockedError,
)
from numora_quant._quant_core_calculation._1_data_n_research.io.option_store import (  # noqa: E402
    CALL_WALL,
    NET,
    PUT_WALL,
    TOTAL,
    collect_snapshot,
)
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.bars import DEFAULT_DATA_DIR  # noqa: E402
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.holdout import HoldoutError  # noqa: E402

MIN_EVERY = 5  # menit; open interest opsi hanya diperbarui Binance tiap 5 menit


def line(row: pd.DataFrame) -> str:
    """Satu baris ringkas untuk satu potret (waktu WITA)."""
    if row.empty:
        return "potret tersimpan, tetapi tidak ada kontrak dengan open interest: GEX tidak dihitung"
    item = row.iloc[0]
    stamp = pd.Timestamp(int(item["time"]), unit="ms", tz="UTC").tz_convert("Asia/Makassar")
    return (
        f"{stamp:%Y-%m-%d %H.%M} WITA | {int(item['contracts'])} kontrak | "
        f"net GEX {item[NET] / 1e6:+.2f} juta | total GEX {item[TOTAL] / 1e6:.2f} juta USDT per 1% | "
        f"call wall {item[CALL_WALL]:,.0f} | put wall {item[PUT_WALL]:,.0f}"
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Ambil satu potret, atau terus tiap `--every` menit. Mengembalikan 0 bila potret terakhir tersimpan."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--symbol", default="BTCUSDT")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--every", type=float, default=0.0, help="Menit antarpotret. 0 = satu potret lalu selesai.")
    args = parser.parse_args(argv)
    if args.every and args.every < MIN_EVERY:
        parser.error(f"Jarak antarpotret paling pendek {MIN_EVERY} menit.")
    status = 1
    try:
        while True:
            try:
                print(line(collect_snapshot(args.data_dir, args.symbol)), flush=True)
                status = 0
            except RegionBlockedError as exc:
                print(f"Gagal: {exc} Jalankan dari jaringan yang diizinkan Binance.", file=sys.stderr)
                return 1
            except HoldoutError as exc:
                print(f"Gagal: {exc}", file=sys.stderr)
                return 1
            except (DataSourceError, OSError) as exc:
                status = 1
                print(f"Potret ini gagal dan dilewati: {exc}", file=sys.stderr, flush=True)
            if not args.every:
                return status
            time.sleep(args.every * 60.0)
    except KeyboardInterrupt:
        print("Dihentikan.", file=sys.stderr)
        return status


if __name__ == "__main__":
    raise SystemExit(main())
