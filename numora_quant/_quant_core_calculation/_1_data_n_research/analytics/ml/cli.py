"""Perintah penilaian model volatilitas pada candle tersimpan. Dijalankan lewat `scripts/ml_evaluate.py`.

Setiap kali dijalankan, lima catatan (satu per kandidat) ditambahkan ke test tracker. Tidak ada pilihan untuk
menjalankan tanpa mencatat, karena penilaian yang tidak tercatat membuat koreksi pengujian berganda salah.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path

from ...._3_backtest_n_optimizing.bars import DEFAULT_DATA_DIR, BarError, load_bars
from ...._3_backtest_n_optimizing.holdout import HoldoutError, HoldoutPermit
from ...._3_backtest_n_optimizing.tracker import DEFAULT_TRACKER_PATH, TestTracker, TrackerError
from .evaluate import FAMILY, EvalSettings, evaluate_volatility, record_evaluation
from .report import format_eval_report
from .sessions import daily_sessions


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="ml_evaluate",
        description=(
            "Nilai model volatilitas (pembanding sederhana, HAR-X, LightGBM, HMM, conformal) pada candle tersimpan. "
            "Hasilnya dicatat ke test tracker."
        ),
    )
    p.add_argument("--symbol", default="BTCUSDT")
    p.add_argument("--market", default="futures", choices=("futures", "spot"))
    p.add_argument("--start", required=True, help="Tanggal awal data UTC (YYYY-MM-DD)")
    p.add_argument("--end", required=True, help="Tanggal akhir data UTC, termasuk (YYYY-MM-DD)")
    p.add_argument("--eval-from", default="2024-01-01", help="Session pertama yang dinilai (YYYY-MM-DD)")
    p.add_argument(
        "--calib-year-from", type=int, default=2021, help="Tahun pertama tebakan dihitung (bahan kalibrasi conformal)"
    )
    p.add_argument("--train-days", type=int, default=730, help="Panjang jendela latih HAR-X, hari")
    p.add_argument("--weeks", type=int, default=52, help="Jumlah minggu untuk rata-rata nama hari")
    p.add_argument("--inner", type=float, default=50.0, help="Isi area dalam yang dijanjikan, persen")
    p.add_argument("--outer", type=float, default=90.0, help="Isi area luar yang dijanjikan, persen")
    p.add_argument("--hmm-states", type=int, default=2, help="Jumlah keadaan HMM")
    p.add_argument("--conformal-window", type=int, default=250, help="Jumlah session terakhir untuk kalibrasi")
    p.add_argument("--engine", default="", choices=("", "LightGBM", "scikit-learn"), help="Kosong = pilih otomatis")
    p.add_argument("--tracker", type=Path, default=DEFAULT_TRACKER_PATH, help="File test tracker")
    p.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR, help="Folder akar parquet store")
    p.add_argument("--out", type=Path, default=None, help="Folder untuk menyimpan forecasts.parquet")
    p.add_argument("--note", default="")
    p.add_argument(
        "--open-holdout", action="store_true", help="Izinkan rentang yang menyentuh holdout (evaluasi final saja)"
    )
    p.add_argument("--holdout-reason", default="", help="Alasan membuka holdout; wajib bersama --open-holdout")
    return p


def main(
    argv: Sequence[str] | None = None,
    *,
    out: Callable[[str], None] = print,
    now: datetime | None = None,
) -> int:
    """Kode keluar: 0 selesai (apa pun hasilnya), 2 masukan salah atau penilaian tidak bisa dijalankan."""
    args = build_parser().parse_args(argv)
    try:
        settings = EvalSettings(
            eval_from=args.eval_from,
            calib_year_from=args.calib_year_from,
            train_days=args.train_days,
            weeks=args.weeks,
            inner=args.inner / 100.0,
            outer=args.outer / 100.0,
            hmm_states=args.hmm_states,
            conformal_window=args.conformal_window,
            engine=args.engine,
        )
        tracker = TestTracker(args.tracker)
        before = tracker.total_tests(FAMILY)  # file tracker yang rusak ketahuan di sini, sebelum penilaian
        permit: HoldoutPermit | None = None
        if args.open_holdout:
            what = f"penilaian model volatilitas {args.symbol} {args.start} sampai {args.end}"
            permit = tracker.open_holdout(args.holdout_reason, what, family=FAMILY, now=now)
            out(f"HOLDOUT DIBUKA dan dicatat sebagai {permit.record_id}. Salin hasilnya ke docs/PROGRESS.md.")
        bars, info = load_bars(
            args.symbol, 1, args.start, args.end, market=args.market, data_dir=args.data_dir, permit=permit
        )
        days = daily_sessions(bars)
        report = evaluate_volatility(days, settings, family_tests_before=before, permit=permit)
        note = args.note
        if info["source_gaps"]:
            gap_note = f"lubang data 1m: {info['source_gaps']}"
            note = f"{note} | {gap_note}" if note else gap_note
        records = record_evaluation(
            report, tracker, symbol=args.symbol, market=args.market, note=note, permit=permit, now=now
        )
    except (ValueError, KeyError, BarError, HoldoutError, TrackerError) as exc:
        message = exc.args[0] if isinstance(exc, KeyError) and exc.args else exc
        out(f"Tidak bisa dijalankan: {message}")
        return 2

    out(format_eval_report(report, [str(r["id"]) for r in records]))
    complete = int(days["lr"].notna().sum())
    out(
        f"Data: {info['source_rows']:,} candle 1m, {info['source_gaps']} lubang, "
        f"{complete} session lengkap dari {len(days)} tanggal."
    )
    if args.out is not None:
        args.out.mkdir(parents=True, exist_ok=True)
        report.table.to_parquet(args.out / "forecasts.parquet", index=False)
        out(f"Tersimpan di {args.out}: forecasts.parquet")
    return 0
