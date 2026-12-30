"""Perintah backtest dan walk-forward pada candle tersimpan. Dijalankan lewat `scripts/run_backtest.py`.

Setiap kali dijalankan, satu catatan ditambahkan ke test tracker. Tidak ada pilihan untuk menjalankan tanpa
mencatat, karena pengujian yang tidak tercatat membuat koreksi pengujian berganda menjadi salah. Sesudah catatan
ditulis, daftar trade dan kurva modal harian diarsipkan ke `research/runs/<ID>/` (lewati dengan `--no-archive`).

`--rearchive ID` membuat arsip untuk catatan LAMA: pengujiannya dijalankan ulang dengan isian catatan, hasilnya
dicocokkan dengan catatan, dan arsip hanya disimpan bila cocok. Itu reproduksi, bukan pengujian baru: tidak ada
catatan baru dan hitungan pengujian tidak bertambah.
"""

from __future__ import annotations

import argparse
import json
import subprocess
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from .._1_data_n_research.io.funding_store import read_funding
from .._2_strategy.risk import RiskConfig, SymbolFilters, load_symbol_filters
from .._2_strategy.strategies import STRATEGY_REGISTRY, get_strategy
from .archive import DEFAULT_RUNS_ROOT, ArchiveError, check_against_record, parse_record_time, save_run, validate_id
from .bars import DAY_MS, DEFAULT_DATA_DIR, BarError, load_bars
from .engine import BacktestConfig
from .holdout import HoldoutError, HoldoutPermit, format_ms
from .metrics import summarize
from .report import format_report
from .runner import LookaheadError, RunReport, reproduce_record, run_strategy, run_walk_forward
from .tracker import DEFAULT_TRACKER_PATH, KIND_BACKTEST, KIND_WALK_FORWARD, TestTracker, TrackerError
from .walkforward import OBJECTIVES, WalkForwardResult, make_folds


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="run_backtest",
        description="Backtest atau walk-forward satu strategi pada candle tersimpan. Hasilnya dicatat ke test tracker.",
    )
    p.add_argument("--strategy", help=f"Nama strategi: {', '.join(sorted(STRATEGY_REGISTRY))}. Wajib")
    p.add_argument("--hypothesis", help="Apa yang diharapkan dan kriteria lulusnya. Ditulis sebelum diuji. Wajib")
    p.add_argument(
        "--family", default=None, help="Keluarga hipotesis untuk koreksi pengujian berganda. Kosong = nama strategi"
    )
    p.add_argument("--symbol", default="BTCUSDT")
    p.add_argument("--market", default="futures", choices=("futures", "spot"))
    p.add_argument("--tf", type=int, help="Timeframe dalam menit, angka bebas (mis. 15, 45, 60, 240). Wajib")
    p.add_argument("--start", help="Tanggal awal UTC (YYYY-MM-DD). Wajib")
    p.add_argument("--end", help="Tanggal akhir UTC, termasuk (YYYY-MM-DD). Wajib")
    p.add_argument(
        "--param", action="append", default=[], metavar="NAMA=NILAI", help="Parameter strategi; boleh diulang"
    )
    p.add_argument("--equity", type=float, default=10_000.0, help="Ekuitas awal (USDT)")
    p.add_argument("--max-hold-bars", type=int, default=None, help="Tutup posisi setelah sekian candle")
    p.add_argument(
        "--funding",
        choices=("none", "fixed", "historical"),
        help="Tanpa funding, tarif tetap (--funding-pct), atau riwayat dari Parquet USD-M",
    )
    p.add_argument(
        "--funding-pct",
        type=float,
        default=None,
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
    o.add_argument("--runs-dir", type=Path, default=DEFAULT_RUNS_ROOT, help="Folder akar arsip (research/runs)")
    o.add_argument("--no-archive", action="store_true", help="Jangan simpan arsip trade dan kurva modal")
    o.add_argument(
        "--no-grid-returns",
        action="store_true",
        help="Walk-forward: jangan jalankan kombinasi yang tidak terpilih di jendela uji (tanpa matriks grid dan PBO)",
    )

    a = p.add_argument_group(
        "arsip catatan lama (reproduksi, BUKAN pengujian baru; tracker tidak ditambah)",
        "Strategi, parameter, lipatan, risiko, biaya, ekuitas, dan timeframe diambil dari catatan. Aturan bursa dan "
        "--max-hold-bars diisi seperti jalur biasa bila catatan tidak menyimpannya. --start/--end menimpa rentang "
        "muat yang diturunkan dari catatan.",
    )
    a.add_argument("--rearchive", metavar="ID", default=None, help="Nomor catatan, mis. T000016")
    a.add_argument("--overwrite-archive", action="store_true", help="Ganti arsip yang sudah ada")
    return p


_REQUIRED = ("strategy", "hypothesis", "tf", "start", "end")
# Isian yang di jalur --rearchive diambil dari catatan; mengisinya di baris perintah ditolak supaya tidak
# disangka dipakai. (--equity punya nilai bawaan, jadi tidak bisa diperiksa; diabaikan.)
_FROM_RECORD = (
    "strategy", "hypothesis", "family", "tf", "risk_pct", "daily_loss_pct", "max_dd_pct", "max_leverage",
    "fee_pct", "slippage_pct", "out", "funding", "funding_pct",
)  # fmt: skip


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


REPO_ROOT = Path(__file__).resolve().parents[3]


def git_state(root: Path = REPO_ROOT) -> dict[str, Any]:
    """Hash commit dan apakah working tree kotor, untuk dicatat bersama pengujian.

    Tanpa git (atau bukan repo), isinya kosong (`git_commit` "" dan `git_dirty` None); pengujian tidak gagal
    karena itu.
    """
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=True, timeout=10
        ).stdout.strip()
        status = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=no"],
            cwd=root,
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return {"git_commit": "", "git_dirty": None}
    return {"git_commit": commit, "git_dirty": bool(status.strip())}


def _display(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return str(path)


def _grid(wf: WalkForwardResult | None) -> dict[str, Any]:
    """Isian `save_run` untuk matriks return grid; kosong bila walk-forward tidak membuatnya."""
    if wf is None or wf.grid_returns is None:
        return {}
    return {"grid_returns": wf.grid_returns, "grid_combos": wf.grid_combos}


def _archive(report: RunReport, args: argparse.Namespace, out: Callable[[str], None]) -> int:
    """Simpan arsip pengujian yang baru dicatat. Gagal = kode 1; catatannya sudah tertulis dan tetap berlaku."""
    record = report.record
    try:
        path = save_run(
            args.runs_dir,
            record,
            report.result.trades,
            report.result.equity,
            allow_holdout=record.get("touches_holdout") is True and record.get("holdout_permit") is not None,
            tracker_path=args.tracker,
            **_grid(report.walk_forward),
        )
    except (ArchiveError, OSError) as exc:
        out(
            f"Arsip GAGAL: {exc}. Catatan {record['id']} SUDAH tersimpan di tracker dan tetap berlaku "
            f"(jangan jalankan pengujiannya lagi). Ulangi arsipnya dengan: "
            f"python scripts/run_backtest.py --rearchive {record['id']} (ditambah aturan bursa yang sama)."
        )
        return 1
    out(f"Arsip: {_display(path)}")
    return 0


def _default_range(record: dict[str, Any]) -> tuple[str, str]:
    """Rentang muat (tanggal UTC, akhir termasuk) untuk catatan yang tidak menyimpan `load_start`/`load_end`.

    Backtest: `data_start` sampai `data_end` dikurangi satu hari (`data_end` tidak termasuk). Walk-forward:
    awal latih lipatan pertama sampai akhir uji lipatan terakhir. Batas yang bukan 00:00 UTC berarti ada candle
    tepi yang dibuang; rentang aslinya tidak bisa diketahui, jadi diminta lewat --start/--end.
    """
    if record.get("load_start") and record.get("load_end"):
        return str(record["load_start"]), str(record["load_end"])
    if record["kind"] == KIND_WALK_FORWARD:
        start_ms = parse_record_time(record["folds"][0]["train_start"])
        end_ms = parse_record_time(record["folds"][-1]["test_end"])
    else:
        start_ms = parse_record_time(record["data_start"])
        end_ms = parse_record_time(record["data_end"])
    if start_ms % DAY_MS or end_ms % DAY_MS:
        raise ValueError(
            f"Rentang catatan {record['id']} tidak mulai/berakhir pukul 00:00 UTC; isi --start dan --end sendiri."
        )
    day = datetime.fromtimestamp
    return (
        day(start_ms / 1000, tz=UTC).strftime("%Y-%m-%d"),
        day((end_ms - DAY_MS) / 1000, tz=UTC).strftime("%Y-%m-%d"),
    )


def _funding_rate(args: argparse.Namespace) -> float:
    """Pertahankan cara lama: --funding-pct saja tetap sah, kecuali digabung mode yang bertentangan."""
    if args.funding in ("historical", "none") and args.funding_pct is not None:
        raise ValueError(f"--funding {args.funding} tidak boleh digabung dengan --funding-pct.")
    if args.funding == "fixed" and not args.funding_pct:
        raise ValueError("--funding fixed memerlukan --funding-pct bukan nol.")
    if args.funding == "historical" and args.market != "futures":
        raise ValueError("Funding historis hanya untuk futures USD-M.")
    return (args.funding_pct or 0.0) / 100.0


def _history(
    data_dir: Path,
    symbol: str,
    info: dict[str, Any],
    *,
    permit: HoldoutPermit | None = None,
    expected_sha256: str | None = None,
) -> dict[str, Any]:
    """Jangan menganggap funding nol bila riwayat hilang atau berlubang."""
    try:
        frame = read_funding(
            data_dir, symbol, info["start_ms"], info["end_ms"], permit=permit, expected_sha256=expected_sha256
        )
    except (ValueError, KeyError, OSError) as exc:
        raise ValueError(f"Tidak bisa membaca funding {symbol}: {exc}") from exc
    if frame.empty or frame.attrs["gaps"]:
        raise ValueError(
            f"Riwayat funding {symbol} tidak ada atau tidak menutup rentang uji. Periksa scripts/sync_funding.py."
        )
    return {
        "funding_events": tuple(zip(frame["funding_time"].tolist(), frame["funding_rate"].tolist(), strict=True)),
        "funding_sha256": frame.attrs["funding_sha256"],
    }


def rearchive(args: argparse.Namespace, out: Callable[[str], None]) -> int:
    """Buat arsip catatan lama dengan menjalankannya ulang. Reproduksi, BUKAN pengujian baru.

    Tidak ada yang ditulis ke tracker. Hasil ulang harus cocok dengan catatan (`check_against_record`, penolakan
    risk engine, untuk walk-forward parameter terpilih serta trade per lipatan, dan cakupan data: awal sama,
    akhir sama dengan `data_end` untuk backtest atau minimal akhir uji lipatan terakhir untuk walk-forward);
    bila tidak, kode 2 dan tidak ada yang disimpan. Catatan yang menyentuh holdout ditolak.
    """
    record_id = validate_id(args.rearchive)
    given = [name for name in _FROM_RECORD if getattr(args, name) is not None]
    switches = (
        ("--param", args.param), ("--grid", args.grid), ("--walk-forward", args.walk_forward),
        ("--open-holdout", args.open_holdout), ("--no-archive", args.no_archive),
        ("--no-grid-returns", args.no_grid_returns),
    )  # fmt: skip
    if given or any(on for _, on in switches):
        flags = [f"--{name.replace('_', '-')}" for name in given]
        flags += [flag for flag, on in switches if on]
        raise ValueError(f"{', '.join(flags)} tidak dipakai bersama --rearchive; isiannya diambil dari catatan")
    records = {r["id"]: r for r in TestTracker(args.tracker).records()}
    if record_id not in records:
        raise ValueError(f"Catatan {record_id} tidak ada di {args.tracker}")
    record = records[record_id]
    if record.get("kind") not in (KIND_BACKTEST, KIND_WALK_FORWARD):
        raise ValueError(f"Catatan {record_id} berjenis {record.get('kind')!r}; hanya backtest/walk_forward")
    if record.get("touches_holdout"):
        raise ValueError(f"Catatan {record_id} menyentuh holdout; tidak dibuat ulang lewat --rearchive")
    spec = get_strategy(str(record["strategy"]))
    args.symbol = str(record["symbol"])
    if record.get("filters") and all(
        v is None for v in (args.step, args.min_qty, args.min_notional, args.filters_file)
    ):
        filters = SymbolFilters.from_dict(record["filters"])
    else:
        filters = _filters(args)
    start, end = (args.start, args.end) if args.start and args.end else _default_range(record)
    start, end = args.start or start, args.end or end
    max_hold = args.max_hold_bars if args.max_hold_bars is not None else record.get("max_hold_bars")
    minutes = int(record["timeframe_minutes"])
    bars, info = load_bars(args.symbol, minutes, start, end, market=str(record["market"]), data_dir=args.data_dir)
    rate = float(record.get("funding_rate_8h", 0.0))
    mode = record.get("funding_mode", "fixed" if rate else "none")
    history = {}
    if mode == "historical":
        if not record.get("funding_sha256"):
            raise ValueError("Catatan funding historis tidak memiliki SHA-256 berkas sumber.")
        history = _history(args.data_dir, args.symbol, info, expected_sha256=record["funding_sha256"])
    elif mode not in ("fixed", "none"):
        raise ValueError(f"Mode funding catatan tidak dikenal: {mode!r}.")
    config = BacktestConfig(
        filters=filters,
        symbol=args.symbol,
        initial_equity=float(record["initial_equity"]),
        risk=RiskConfig.from_dict(record["risk"]),
        bar_ms=minutes * 60_000,
        max_hold_bars=max_hold,
        funding_rate_8h=rate if mode == "fixed" else 0.0,
        strategy_id=spec.name,
        **history,
    )
    rerun = reproduce_record(bars, spec, record, config)
    result = rerun.result
    problems = list(rerun.problems)
    expected_start = (
        parse_record_time(record["folds"][0]["train_start"])
        if record["kind"] == KIND_WALK_FORWARD
        else parse_record_time(record["data_start"])
    )
    if info["start_ms"] != expected_start:
        problems.append(
            f"awal data {format_ms(info['start_ms'])} tidak sama dengan awal catatan {format_ms(expected_start)}"
        )
    if record["kind"] == KIND_WALK_FORWARD:
        needed_end = parse_record_time(record["folds"][-1]["test_end"])
        if info["end_ms"] < needed_end:
            problems.append(
                f"data hanya sampai {format_ms(info['end_ms'])}, kurang dari akhir uji lipatan terakhir "
                f"{format_ms(needed_end)}"
            )
    elif info["end_ms"] != parse_record_time(record["data_end"]):
        problems.append(f"akhir data {format_ms(info['end_ms'])} tidak sama dengan akhir catatan {record['data_end']}")
    numbers = summarize(result)
    summary = {
        "id": record_id,
        "strategy": spec.name,
        "kind": record["kind"],
        "n_trades": numbers["n_trades"],
        "initial_equity": result.initial_equity,
        "final_equity": numbers["final_equity"],
        "total_cost": numbers["total_cost"],
        "net_return_pct": numbers["net_return_pct"],
        "touches_holdout": result.touches_holdout,
    }
    problems += check_against_record(summary, record)
    if problems:
        out(f"Reproduksi {record_id} TIDAK cocok dengan catatannya; arsip tidak disimpan.")
        for problem in problems:
            out(f"- {problem}")
        return 2
    try:
        path = save_run(
            args.runs_dir,
            record,
            result.trades,
            result.equity,
            overwrite=args.overwrite_archive,
            tracker_path=args.tracker,
            **_grid(rerun.walk_forward),
        )
    except OSError as exc:
        out(f"Reproduksi {record_id} cocok, tetapi arsip GAGAL ditulis: {exc}. Tidak ada catatan baru; ulangi nanti.")
        return 1
    out(
        f"Reproduksi {record_id} cocok dengan catatan ({result.n_trades} trade). "
        "Bukan pengujian baru; tracker tidak ditambah."
    )
    out(f"Arsip: {_display(path)}")
    return 0


def main(
    argv: Sequence[str] | None = None,
    *,
    out: Callable[[str], None] = print,
    now: datetime | None = None,
) -> int:
    """Kode keluar: 0 selesai (apa pun hasilnya), 1 arsip gagal ditulis (catatan pengujiannya sudah tersimpan;
    untuk --rearchive: reproduksi cocok tetapi penulisan gagal), 2 masukan salah atau pengujian tidak bisa
    dijalankan (termasuk reproduksi yang tidak cocok)."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.rearchive is not None:
        try:
            return rearchive(args, out)
        except (ValueError, KeyError, BarError, HoldoutError, TrackerError, ArchiveError) as exc:
            message = exc.args[0] if isinstance(exc, KeyError) and exc.args else exc
            out(f"Tidak bisa dijalankan: {message}")
            return 2
    missing = [f"--{name}" for name in _REQUIRED if getattr(args, name) is None]
    if missing:
        parser.error(f"argumen wajib belum diisi: {', '.join(missing)}")
    try:
        spec = get_strategy(args.strategy)
        params = {name: parse_value(value) for name, value in _pairs(args.param, "--param").items()}
        grid = {
            name: [parse_value(v) for v in value.split(",") if v.strip()]
            for name, value in _pairs(args.grid, "--grid").items()
        }
        risk = _risk_config(args)
        funding_rate = _funding_rate(args)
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
        history = _history(args.data_dir, args.symbol, info, permit=permit) if args.funding == "historical" else {}
        config = BacktestConfig(
            filters=filters,
            symbol=args.symbol,
            initial_equity=args.equity,
            risk=risk,
            bar_ms=args.tf * 60_000,
            max_hold_bars=args.max_hold_bars,
            funding_rate_8h=funding_rate,
            permit=permit,
            strategy_id=spec.name,
            **history,
        )
        note = args.note
        extra: dict[str, Any] = {
            "filters": filters.to_dict(),
            "max_hold_bars": args.max_hold_bars,
            "load_start": args.start,
            "load_end": args.end,
            **git_state(),
        }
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
            extra.update(
                train_days=args.train_days, test_days=args.test_days, step_days=args.step_days, anchored=args.anchored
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
                extra=extra,
                # Saat holdout dibuka, hanya kombinasi terpilih yang boleh menyentuh data holdout.
                grid_returns=not args.no_grid_returns and permit is None,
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
                extra=extra,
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
    if args.no_archive:
        return 0
    return _archive(report, args, out)
