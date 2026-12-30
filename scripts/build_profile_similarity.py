"""Bangun tabel Parquet analisis Kemiripan Profil Sesi (Wasserstein-1) dari candle 1 menit.

Contoh:
    python scripts/build_profile_similarity.py --start 2020-01-01 --end 2026-04-30

Alat deskriptif murni: tidak menghitung return/edge strategi dan tidak menulis ke test tracker.
Rentang tanggal yang menyentuh holdout (1 Mei - 25 Des 2026) ditolak secara otomatis.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from numora_quant._quant_core_calculation._1_data_n_research.analytics.ml.profile_similarity import (  # noqa: E402
    DEFAULT_BINS,
    DEFAULT_END_DATE,
    DEFAULT_K,
    DEFAULT_SAME_DAY_WINDOW,
    DEFAULT_WINDOW,
    build_from_store,
    weekday_novelty_summary,
)
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.bars import DEFAULT_DATA_DIR  # noqa: E402
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.holdout import HoldoutError  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Bangun Parquet kemiripan Volume Profile sesi (Wasserstein-1) secara kausal."
    )
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR, help="Folder _offline_data sumber candle.")
    parser.add_argument("--out-dir", type=Path, default=None, help="Folder keluaran (opsional).")
    parser.add_argument("--symbol", default="BTCUSDT", help="Simbol futures (bawaan BTCUSDT).")
    parser.add_argument("--start", default=None, help="Tanggal mulai UTC YYYY-MM-DD (opsional).")
    parser.add_argument("--end", default=DEFAULT_END_DATE, help=f"Tanggal akhir UTC (bawaan {DEFAULT_END_DATE}).")
    parser.add_argument("--bins", type=int, default=DEFAULT_BINS, help=f"Jumlah bin profil (bawaan {DEFAULT_BINS}).")
    parser.add_argument(
        "--window", type=int, default=DEFAULT_WINDOW, help=f"Jendela novelty umum (bawaan {DEFAULT_WINDOW})."
    )
    parser.add_argument(
        "--same-day-window",
        type=int,
        default=DEFAULT_SAME_DAY_WINDOW,
        help=f"Jendela novelty sesama nama hari (bawaan {DEFAULT_SAME_DAY_WINDOW}).",
    )
    parser.add_argument("--k", type=int, default=DEFAULT_K, help=f"Jumlah sesi mirip disimpan (bawaan {DEFAULT_K}).")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        store, paths = build_from_store(
            args.data_dir,
            out_dir=args.out_dir,
            symbol=args.symbol,
            start_date=args.start,
            end_date=args.end,
            bins=args.bins,
            window=args.window,
            same_day_window=args.same_day_window,
            k=args.k,
        )
    except (HoldoutError, FileNotFoundError, ValueError) as exc:
        print(f"Gagal membangun kemiripan profil: {exc}", file=sys.stderr)
        return 2

    meta = store.meta
    total_bytes = sum(p.stat().st_size for p in paths.values())
    print(f"Selesai membangun kemiripan profil {meta['symbol']}:")
    print(f"  Rentang sesi : {meta['start_date']} s.d. {meta['end_date']} ({meta['n_sessions']} sesi lengkap)")
    print(
        f"  Pengaturan   : bins={meta['bins']}, window={meta['window']}, "
        f"same_day_window={meta['same_day_window']}, k={meta['k']}"
    )
    print("  Berkas keluaran:")
    for name, path in paths.items():
        print(f"    - {name:8s}: {path} ({path.stat().st_size:,} byte)")
    print(f"  Total ukuran : {total_bytes:,} byte ({total_bytes / 1024:.1f} KiB)")

    summary = weekday_novelty_summary(store.sessions)
    print("\nSebaran novelty per nama hari (rata-rata):")
    print("  Hari    | Sesi | Novelty dist | Persentil umum | Persentil hari sama | Dist hari sama")
    for _, r in summary.iterrows():
        print(
            f"  {r['day_name']:<7s} | {int(r['n_sessions']):>4d} | "
            f"{r['mean_novelty_dist']:>12.4f} | {r['mean_novelty_pct']:>14.3f} | "
            f"{r['mean_novelty_pct_same_day']:>19.3f} | {r['mean_same_day_novelty_dist']:>14.4f}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
