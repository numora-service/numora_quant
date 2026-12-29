"""Perintah backtest dan walk-forward pada candle tersimpan. Dijalankan lewat `scripts/run_backtest.py`.

Setiap kali dijalankan, satu catatan ditambahkan ke test tracker. Tidak ada pilihan untuk menjalankan tanpa
mencatat, karena pengujian yang tidak tercatat membuat koreksi pengujian berganda menjadi salah.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable, Sequence
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from .._2_strategy.risk import RiskConfig, SymbolFilters, load_symbol_filters
from .._2_strategy.strategies import STRATEGY_REGISTRY, get_strategy
from .bars import DEFAULT_DATA_DIR, BarError, load_bars
from .engine import BacktestConfig
from .holdout import HoldoutError, HoldoutPermit
from .report import format_report
from .runner import LookaheadError, RunReport, run_strategy, run_walk_forward
from .tracker import DEFAULT_TRACKER_PATH, TestTracker, TrackerError
from .walkforward import OBJECTIVES, make_folds


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="run_backtest",
        description="Backtest atau walk-forward satu strategi pada candle tersimpan. Hasilnya dicatat ke test tracker.",
    )
    p.add_argument("--strategy", required=True, help=f"Nama strategi: {', '.join(sorted(STRATEGY_REGISTRY))}")
    p.add_argument(
        "--hypothesis", required=True, help="Apa yang diharapkan dan kriteria lulusnya. Ditulis sebelum diuji"
    )
    p.add_argument(
        "--family", default=None, help="Keluarga hipotesis untuk koreksi pengujian berganda. Kosong = nama strategi"
    )
    p.add_argument("--symbol", default="BTCUSDT")
    p.add_argument("--market", default="futures", choices=("futures", "spot"))
    p.add_argument("--tf", type=int, required=True, help="Timeframe dalam menit, angka bebas (mis. 15, 45, 60, 240)")
    p.add_argument("--start", required=True, help="Tanggal awal UTC (YYYY-MM-DD)")
    p.add_argument("--end", required=True, help="Tanggal akhir UTC, termasuk (YYYY-MM-DD)")
    p.add_argument(
        "--param", action="append", default=[], metavar="NAMA=NILAI", help="Parameter strategi; boleh diulang"
    )
    p.add_argument("--equity", type=float, default=10_000.0, help="Ekuitas awal (USDT)")
    p.add_argument("--max-hold-bars", type=int, default=None, help="Tutup posisi setelah sekian candle")
    p.add_argument(
        "--funding-pct",
        type=float,
        default=0.0,
        help="Tarif funding tetap per 8 jam, persen. Bawaan 0 = tidak dihitung",
    )

    r = p.add_argument_group("aturan risiko (persen); kosong = bawaan RiskConfig")
    r.add_argument("--risk-pct", type=float)
    r.add_argument("--daily-loss-pct", type=float)
    r.add_argument("--max-dd-pct", type=float)
    r.add_argument("--max-leverage", type=float)
    r.add_argument("--fee-pct", type=float, help="Biaya per sisi")
    r.add_argument("--slippage-pct", type=float, help="Slippage per sisi")

    f = p.add_argument_group("aturan ukuran order bursa: isi --filters-file, atau --step, --min-qty, --min-notional")
    f.add_argument("--filters-file", type=Path, help="File JSON hasil `risk_check.py --filters-file`")
    f.add_argument("--step", type=str)
    f.add_argument("--min-qty", type=str)
    f.add_argument("--min-notional", type=str)
    f.add_argument("--tick", type=str, default="0.1")

    w = p.add_argument_group("walk-forward")
    w.add_argument(
        "--walk-forward", action="store_true", help="Pilih parameter di jendela latih, uji di jendela sesudahnya"
    )
    w.add_argument("--grid", action="append", default=[], metavar="NAMA=A,B,C", help="Nilai yang dicoba; boleh diulang")
    w.add_argument("--train-days", type=int, default=365)
    w.add_argument("--test-days", type=int, default=90)
    w.add_argument("--step-days", type=int, default=None)
    w.add_argument("--anchored", action="store_true", help="Jendela latih selalu mulai dari awal data")
    w.add_argument("--objective", default="net_return_pct", choices=tuple(OBJECTIVES))
    w.add_argument("--min-train-trades", type=int, default=30)

    o = p.add_argument_group("catatan dan keluaran")
    o.add_argument("--tracker", type=Path, default=DEFAULT_TRACKER_PATH, help="File test tracker")
    o.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR, help="Folder akar parquet store")
    o.add_argument("--out", type=Path, default=None, help="Folder untuk menyimpan trades.parquet dan equity.parquet")
    o.add_argument("--note", default="")
    o.add_argument(
        "--open-holdout", action="store_true", help="Izinkan rentang yang menyentuh holdout (evaluasi final saja)"
    )
    o.add_argument("--holdout-reason", default="", help="Alasan membuka holdout; wajib bersama --open-holdout")
    return p


def parse_value(text: str) -> Any:
    """Ubah teks argumen menjadi bool, int, float, atau biarkan teks."""
    lowered = text.strip().lower()
    if lowered in ("true", "false"):
        return lowered == "true"
    for cast in (int, float):
        try:
            return cast(text)
        except ValueError:
            continue
    return text.strip()


def _pairs(items: Sequence[str], what: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in items:
        name, sep, value = item.partition("=")
        if not sep or not name.strip() or not value.strip():
            raise ValueError(f"{what} harus berbentuk NAMA=NILAI, dapat {item!r}")
        out[name.strip()] = value.strip()
    return out


def _risk_config(args: argparse.Namespace) -> RiskConfig:
    names = {
        "risk_per_trade": args.risk_pct,
        "daily_loss_limit": args.daily_loss_pct,
        "max_drawdown": args.max_dd_pct,
        "fee_rate": args.fee_pct,
        "slippage_rate": args.slippage_pct,
    }
    values: dict[str, Any] = {name: value / 100.0 for name, value in names.items() if value is not None}
    if args.max_leverage is not None:
        values["max_leverage"] = args.max_leverage
    return RiskConfig(**values)


def _filters(args: argparse.Namespace) -> SymbolFilters:
    manual = (args.step, args.min_qty, args.min_notional)
    if all(value is not None for value in manual):
        return SymbolFilters(
            symbol=args.symbol,
            tick_size=Decimal(args.tick),
            step_size=Decimal(args.step),
            min_qty=Decimal(args.min_qty),
            min_notional=Decimal(args.min_notional),
        )
    if any(value is not None for value in manual):
        raise ValueError("Isi --step, --min-qty, dan --min-notional sekaligus, atau pakai --filters-file.")
    if args.filters_file is None:
        raise ValueError(
            "Aturan ukuran order bursa wajib diisi: --filters-file, atau --step, --min-qty, --min-notional. "
            "Angkanya tidak ditulis tetap di kode karena bisa berubah."
        )
    stored = load_symbol_filters(args.filters_file)
    if args.symbol not in stored:
        raise ValueError(f"{args.symbol} tidak ada di {args.filters_file}")
    return stored[args.symbol]


def main(
    argv: Sequence[str] | None = None,
    *,
    out: Callable[[str], None] = print,
    now: datetime | None = None,
) -> int:
    """Kode keluar: 0 selesai (apa pun hasilnya), 2 masukan salah atau pengujian tidak bisa dijalankan."""
    args = build_parser().parse_args(argv)
    try:
        spec = get_strategy(args.strategy)
        params = {name: parse_value(value) for name, value in _pairs(args.param, "--param").items()}
        grid = {
            name: [parse_value(v) for v in value.split(",") if v.strip()]
            for name, value in _pairs(args.grid, "--grid").items()
        }
        risk = _risk_config(args)
        filters = _filters(args)
        family = args.family or spec.name
        tracker = TestTracker(args.tracker)
        tracker.records()  # file tracker yang rusak harus ketahuan sebelum pengujian, bukan sesudahnya
        permit: HoldoutPermit | None = None
        if args.open_holdout:
            what = f"{spec.name} {args.symbol} {args.tf}m {args.start} sampai {args.end}; hipotesis: {args.hypothesis}"
            permit = tracker.open_holdout(args.holdout_reason, what, family=family, now=now)
            out(f"HOLDOUT DIBUKA dan dicatat sebagai {permit.record_id}. Salin hasilnya ke docs/PROGRESS.md.")
        bars, info = load_bars(
            args.symbol, args.tf, args.start, args.end, market=args.market, data_dir=args.data_dir, permit=permit
        )
        config = BacktestConfig(
            filters=filters,
            symbol=args.symbol,
            initial_equity=args.equity,
            risk=risk,
            bar_ms=args.tf * 60_000,
            max_hold_bars=args.max_hold_bars,
            funding_rate_8h=args.funding_pct / 100.0,
            permit=permit,
            strategy_id=spec.name,
        )
        note = args.note
        if info["source_gaps"] or info["incomplete_dropped"]:
            gap_note = (
                f"lubang data 1m: {info['source_gaps']}; candle tidak lengkap dibuang: {info['incomplete_dropped']}"
            )
            note = f"{note} | {gap_note}" if note else gap_note
        report: RunReport
        if args.walk_forward:
            if not grid:
                raise ValueError("--walk-forward butuh minimal satu --grid NAMA=A,B")
            fixed = {name: [value] for name, value in params.items() if name not in grid}
            folds = make_folds(
                info["start_ms"],
                info["end_ms"],
                train_days=args.train_days,
                test_days=args.test_days,
                step_days=args.step_days,
                anchored=args.anchored,
            )
            report = run_walk_forward(
                bars,
                spec,
                {**fixed, **grid},
                config,
                folds,
                tracker,
                family=family,
                hypothesis=args.hypothesis,
                objective=args.objective,
                min_train_trades=args.min_train_trades,
                minutes=args.tf,
                market=args.market,
                now=now,
                note=note,
            )
        else:
            if grid:
                raise ValueError("--grid hanya dipakai bersama --walk-forward")
            report = run_strategy(
                bars,
                spec,
                params,
                config,
                tracker,
                family=family,
                hypothesis=args.hypothesis,
                minutes=args.tf,
                market=args.market,
                now=now,
                note=note,
            )
    except (ValueError, KeyError, BarError, HoldoutError, TrackerError, LookaheadError) as exc:
        message = exc.args[0] if isinstance(exc, KeyError) and exc.args else exc
        out(f"Tidak bisa dijalankan: {message}")
        return 2

    title = f"{spec.name} | {args.symbol} {args.market} | {args.tf} menit"
    out(format_report(report, title=title))
    out(
        f"Data: {info['source_rows']:,} candle 1m, {info['source_gaps']} lubang, "
        f"{info['incomplete_dropped']} candle {args.tf}m tidak lengkap dibuang."
    )
    if args.out is not None:
        args.out.mkdir(parents=True, exist_ok=True)
        report.result.trades.to_parquet(args.out / "trades.parquet", index=False)
        report.result.equity.to_parquet(args.out / "equity.parquet", index=False)
        (args.out / "record.json").write_text(json.dumps(report.record, ensure_ascii=False, indent=2), encoding="utf-8")
        out(f"Tersimpan di {args.out}: trades.parquet, equity.parquet, record.json")
    return 0
