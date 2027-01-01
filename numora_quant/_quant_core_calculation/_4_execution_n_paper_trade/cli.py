"""Perintah live engine. Dijalankan lewat `scripts/run_live.py`.

Tiga mode, semuanya TANPA order sungguhan:

- `replay`: strategi dijalankan live engine pada candle tersimpan. Dicatat ke test tracker sebagai 1 pengujian.
- `paper`:  strategi dijalankan pada data pasar langsung (WebSocket publik, tanpa API key) dengan akun tiruan.
            Dicatat ke test tracker saat sesi dimulai. Dijalankan di mesin pemilik, bukan di sandbox.
- `parity`: pemeriksaan mesin: backtest dan live engine diberi candle yang sama lalu hasilnya dibandingkan.
            Hanya mencetak sama atau tidak. Dicatat ke tracker dengan hitungan pengujian 0.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import math
import shutil
import signal
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .._1_data_n_research.features.incremental.bar import Bar
from .._1_data_n_research.io.binance_client import BinanceRestClient, DataSourceError
from .._1_data_n_research.io.binance_endpoints import INTERVAL_MS
from .._1_data_n_research.io.binance_signed import (
    CredentialsError,
    LiveTradingBlocked,
    SignedClient,
    load_credentials,
)
from .._2_strategy.risk.filters import fetch_symbol_filters
from .._2_strategy.risk.models import SymbolFilters
from .._2_strategy.strategies import STRATEGY_REGISTRY, get_strategy
from .._2_strategy.strategies.base import StrategySpec, empty_signals
from .._3_backtest_n_optimizing.bars import DEFAULT_DATA_DIR, BarError, load_bars, resample_minutes
from .._3_backtest_n_optimizing.cli import _filters, _pairs, _risk_config, parse_value
from .._3_backtest_n_optimizing.engine import BacktestConfig, BacktestResult, run_backtest
from .._3_backtest_n_optimizing.holdout import HoldoutError, format_ms
from .._3_backtest_n_optimizing.report import format_report
from .._3_backtest_n_optimizing.runner import LookaheadError, guard_lookahead, record_result
from .._3_backtest_n_optimizing.tracker import (
    DEFAULT_TRACKER_PATH,
    KIND_PAPER,
    KIND_PARITY,
    KIND_REPLAY,
    TestTracker,
    TrackerError,
)
from .demo import DemoFinished, SyntheticFeed
from .engine import (
    EVENT_BAR,
    EVENT_ENTRY,
    EVENT_EXIT,
    EVENT_KILL,
    EVENT_OPEN_MISMATCH,
    EVENT_REJECTED,
    EngineConfig,
    EngineGapError,
    EngineStateError,
    LiveEngine,
)
from .exchange_mirror import ON_REJECT_CHOICES, ON_REJECT_CLOSE, ORDERS_FILE, Exchange, ExchangeMirror, MirrorError
from .journal import DEFAULT_RUNTIME_DIR, SessionError, SessionStore
from .replay import RecordingConnection, ReplayFinished, replay_bars
from .stream import (
    UPDATE_OPENED,
    Connect,
    Connection,
    FetchBars,
    KlineStream,
    StreamError,
    rest_fetcher,
    websockets_connect,
)
from .trade_flow import DEFAULT_GRACE_MS, FlowBuilder
from .trade_stream import FetchTrades, TradeGap, TradeStream

MODES = ("replay", "paper", "parity", "demo", "testnet", "watch")
# Mode watch ("pantau pasar"): stream candle dan transaksi yang sama dengan sesi paper, tetapi TANPA strategi.
# Tidak pernah ada sinyal, jadi tidak ada posisi dan tidak ada order. Bukan pengujian: catatannya ditulis ke
# file di dalam folder sesi, bukan ke test tracker proyek.
WATCH_STRATEGY = "pantau_pasar"
WATCH_SESSION = "pasar"
WATCH_TRACKER = "watch_tracker.jsonl"
WATCH_DAYS = 3  # riwayat candle 1 menit yang diunduh saat mulai (untuk profil harian di chart)
WATCH_FRESH_SECONDS = 15.0  # live.json lebih muda dari ini = sesi pantau itu masih berjalan
_DEFAULT_WARMUP_BARS = 300
TESTNET_MARKET = "futures_testnet"
LIVE_VERSION = 1
DEMO_FILTERS = {"step": "0.001", "min_qty": "0.001", "min_notional": "50"}
DEMO_MAX_MINUTES = 10.0
_GUARD_SECONDS = 60.0  # jeda pencocokan saat --reconcile-seconds 0 tetapi masih ada order stop yang dijaga
_DRAIN_TURNS = 1_000  # putaran event loop paling banyak saat menunggu transaksi buatan habis dibaca
BASE_BACKFILL_LIMIT = 10_080  # candle dasar yang diisi mundur untuk sesi lama (7 hari candle 1 menit)
PAPER_MARKETS = ("futures", "futures_testnet", "spot", "spot_testnet")
EXIT_OK, EXIT_INPUT, EXIT_STREAM = 0, 2, 3


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="run_live",
        description="Live engine Numora: replay candle tersimpan, sesi paper di data langsung, cek paritas, atau "
        "demo dengan candle buatan (untuk melihat halaman Execution tanpa Binance), atau sesi testnet (order "
        "uang mainan ke Binance Demo Trading). Tidak ada order sungguhan di mode mana pun.",
    )
    p.add_argument("--mode", required=True, choices=MODES)
    p.add_argument(
        "--strategy",
        default=None,
        help=f"Nama strategi: {', '.join(sorted(STRATEGY_REGISTRY))}. Wajib kecuali --mode watch",
    )
    p.add_argument("--hypothesis", default="", help="Wajib untuk replay dan sesi paper baru. Ditulis sebelum diuji")
    p.add_argument("--family", default=None, help="Keluarga hipotesis. Kosong = nama strategi")
    p.add_argument("--symbol", default="BTCUSDT")
    p.add_argument(
        "--market", default=None, choices=PAPER_MARKETS, help="Bawaan futures; mode testnet selalu futures_testnet"
    )
    p.add_argument(
        "--tf", type=int, default=None, help="Timeframe strategi dalam menit, angka bebas. Wajib kecuali --mode watch"
    )
    p.add_argument(
        "--base-minutes",
        type=int,
        default=1,
        help="Panjang candle yang masuk ke engine (menit). Stop diperiksa di candle ini. Bawaan 1",
    )
    p.add_argument("--param", action="append", default=[], metavar="NAMA=NILAI", help="Parameter strategi")
    p.add_argument("--equity", type=float, default=10_000.0, help="Saldo awal akun paper (USDT)")
    p.add_argument("--max-hold-bars", type=int, default=None, help="Tutup posisi setelah sekian candle strategi")
    p.add_argument(
        "--max-history",
        type=int,
        default=5000,
        help="Jumlah candle strategi terakhir untuk menghitung sinyal. 0 = semua (lambat di rentang panjang)",
    )

    d = p.add_argument_group("replay dan parity: rentang candle tersimpan")
    d.add_argument("--start", help="Tanggal awal UTC (YYYY-MM-DD)")
    d.add_argument("--end", help="Tanggal akhir UTC, termasuk (YYYY-MM-DD)")
    d.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR, help="Folder akar parquet store")
    d.add_argument("--out", type=Path, default=None, help="Folder untuk trades.parquet dan equity.parquet (replay)")

    s = p.add_argument_group("paper: sesi di data pasar langsung")
    s.add_argument("--session", help="Nama sesi; menjadi nama folder di runtime/live/")
    s.add_argument("--resume", action="store_true", help="Lanjutkan sesi yang sudah ada")
    s.add_argument("--max-minutes", type=float, default=None, help="Berhenti sendiri setelah sekian menit")
    s.add_argument(
        "--warmup-bars", type=int, default=_DEFAULT_WARMUP_BARS, help="Candle strategi yang diunduh sebelum mulai"
    )
    s.add_argument("--runtime-dir", type=Path, default=DEFAULT_RUNTIME_DIR, help="Folder akar sesi")
    s.add_argument("--record-ws", type=Path, default=None, help="Rekam pesan WebSocket mentah ke file ini")
    s.add_argument(
        "--no-footprint",
        action="store_true",
        help="Jangan buka stream transaksi (aggTrade). Footprint di chart live tidak terisi; sesi tetap jalan",
    )
    s.add_argument(
        "--heartbeat-seconds",
        type=float,
        default=1.0,
        help="Jeda penulisan live.json (candle yang sedang berjalan, untuk chart live). 0 = tidak ditulis",
    )

    t = p.add_argument_group(
        "testnet: sesi paper yang tiap masuk dan keluarnya juga dikirim sebagai order MARKET ke Binance Demo "
        "Trading (uang mainan). Kunci dibaca dari BINANCE_TESTNET_API_KEY dan BINANCE_TESTNET_API_SECRET"
    )
    t.add_argument(
        "--adopt-position",
        action="store_true",
        help="Saat --resume: pakai posisi di akun testnet sebagai catatan bila berbeda dari catatan sesi",
    )
    t.add_argument(
        "--no-exchange-stop",
        action="store_true",
        help=(
            "Jangan pasang order stop pelindung di bursa. Bawaan: setelah order masuk terisi, satu order "
            "STOP_MARKET dipasang di harga stop akun paper supaya posisi tetap terlindungi saat program mati"
        ),
    )
    t.add_argument(
        "--no-exchange-take-profit",
        action="store_true",
        help=(
            "Jangan pasang order take profit di bursa. Bawaan: bila trade punya take profit, satu order "
            "TAKE_PROFIT_MARKET dipasang di harga take profit akun paper setelah order stop aktif. Take profit yang "
            "gagal dipasang hanya peringatan; order stop tetap terpasang. Mati bersama --no-exchange-stop"
        ),
    )
    t.add_argument(
        "--on-reject",
        default=None,
        choices=ON_REJECT_CHOICES,
        help=(
            "Sikap saat bursa menolak order atau perlindungan gagal selama sesi berjalan. Bawaan close: catat, tutup "
            "posisi testnet sesi ini dengan order MARKET reduceOnly (dicoba tiap pengecekan sampai nol), bereskan "
            "order stop dan take profit, lalu cermin berhenti. halt: langsung berhenti dan biarkan posisi untuk "
            "diperiksa. Posisi yatim saat mulai atau --resume tidak pernah ditutup otomatis"
        ),
    )
    t.add_argument(
        "--reconcile-seconds",
        type=float,
        default=60.0,
        help=(
            "Jeda pencocokan posisi dan order stop akun testnet dengan catatan sesi. 0 = hanya sesudah tiap order "
            "(hanya boleh bersama --no-exchange-stop). Bawaan 60"
        ),
    )

    m = p.add_argument_group("demo: candle buatan, bukan data pasar dan bukan pengujian strategi")
    m.add_argument("--speed", type=float, default=30.0, help="Detik pasar buatan per detik nyata. Bawaan 30")
    m.add_argument("--seed", type=int, default=7, help="Biji pengacak candle buatan")
    m.add_argument("--demo-bars", type=int, default=None, help="Berhenti setelah sekian candle dasar buatan")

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

    o = p.add_argument_group("catatan")
    o.add_argument("--tracker", type=Path, default=DEFAULT_TRACKER_PATH, help="File test tracker")
    o.add_argument("--note", default="")
    return p


def base_interval(base_minutes: int) -> str:
    """Nama interval Binance untuk candle `base_minutes` menit. Hanya interval resmi yang bisa di-stream."""
    for name, length in INTERVAL_MS.items():
        if length == base_minutes * 60_000:
            return name
    choices = ", ".join(str(v // 60_000) for v in INTERVAL_MS.values())
    raise ValueError(f"--base-minutes {base_minutes} bukan interval Binance. Pilihan (menit): {choices}")


def _engine_config(args: argparse.Namespace, spec: StrategySpec, *, max_history: int | None) -> EngineConfig:
    return EngineConfig(
        filters=_filters(args),
        symbol=args.symbol,
        timeframe_minutes=args.tf,
        base_minutes=args.base_minutes,
        initial_equity=args.equity,
        risk=_risk_config(args),
        max_hold_bars=args.max_hold_bars,
        max_history=max_history,
        strategy_id=spec.name,
    )


def _backtest_config(config: EngineConfig) -> BacktestConfig:
    return BacktestConfig(
        filters=config.filters,
        symbol=config.symbol,
        initial_equity=config.initial_equity,
        risk=config.risk,
        bar_ms=config.bar_ms,
        max_hold_bars=config.max_hold_bars,
        strategy_id=config.strategy_id,
    )


def _max_history(args: argparse.Namespace) -> int | None:
    if args.max_history < 0:
        raise ValueError("--max-history tidak boleh negatif")
    return None if args.max_history == 0 else args.max_history


def _params(args: argparse.Namespace) -> dict[str, Any]:
    return {name: parse_value(value) for name, value in _pairs(args.param, "--param").items()}


def _need_range(args: argparse.Namespace) -> None:
    if not args.start or not args.end:
        raise ValueError(f"--mode {args.mode} butuh --start dan --end")


# ---------------------------------------------------------------------- replay
def _run_replay(args: argparse.Namespace, out: Callable[[str], None], now: datetime | None) -> int:
    _need_range(args)
    if not args.hypothesis.strip():
        raise ValueError("--hypothesis wajib diisi untuk replay (ditulis sebelum melihat hasil)")
    spec = get_strategy(args.strategy)
    params = spec.params(_params(args))
    config = _engine_config(args, spec, max_history=_max_history(args))
    family = args.family or spec.name
    tracker = TestTracker(args.tracker)
    tracker.records()  # file tracker yang rusak harus ketahuan sebelum pengujian
    bars, info = load_bars(
        args.symbol, args.base_minutes, args.start, args.end, market=args.market, data_dir=args.data_dir
    )
    if info["source_gaps"]:
        raise BarError(
            f"Ada {info['source_gaps']} lubang di candle tersimpan pada rentang itu. Live engine berhenti di "
            "lubang; lengkapi datanya dulu (scripts/sync_binance.py) atau pilih rentang lain."
        )
    strategy_bars, _ = resample_minutes(bars, args.tf, base_minutes=args.base_minutes)
    lookahead = guard_lookahead(spec, strategy_bars, params)
    engine = LiveEngine(spec, params, config)
    result = replay_bars(engine, bars)
    note = args.note
    report = record_result(
        kind=KIND_REPLAY,
        result=result,
        lookahead=lookahead,
        spec=spec,
        params=params,
        config=_backtest_config(config),
        tracker=tracker,
        family=family,
        hypothesis=args.hypothesis,
        minutes=args.tf,
        market=args.market,
        now=now,
        note=note,
        extra={"engine": "live_replay", "base_minutes": args.base_minutes, "max_history": config.max_history},
    )
    title = f"REPLAY live engine | {spec.name} | {args.symbol} {args.market} | {args.tf} menit"
    out(format_report(report, title=title))
    out(
        f"Candle masuk: {len(bars):,} candle {args.base_minutes} menit; stop dan take profit diperiksa di candle itu. "
        f"Riwayat untuk sinyal: {'semua' if config.max_history is None else config.max_history} candle strategi."
    )
    if args.out is not None:
        args.out.mkdir(parents=True, exist_ok=True)
        report.result.trades.to_parquet(args.out / "trades.parquet", index=False)
        report.result.equity.to_parquet(args.out / "equity.parquet", index=False)
        (args.out / "record.json").write_text(json.dumps(report.record, ensure_ascii=False, indent=2), encoding="utf-8")
        out(f"Tersimpan di {args.out}: trades.parquet, equity.parquet, record.json")
    return EXIT_OK


# ---------------------------------------------------------------------- parity
def compare_results(live: BacktestResult, backtest: BacktestResult) -> list[str]:
    """Daftar perbedaan antara hasil live engine dan hasil backtest. Kosong = identik sampai angka terakhir."""
    diffs: list[str] = []
    if len(live.trades) != len(backtest.trades):
        diffs.append(f"jumlah trade: live {len(live.trades)}, backtest {len(backtest.trades)}")
    else:
        for column in backtest.trades.columns:
            a, b = live.trades[column].to_numpy(), backtest.trades[column].to_numpy()
            if a.dtype.kind in "fiu" and b.dtype.kind in "fiu":
                same = np.array_equal(a.astype(float), b.astype(float), equal_nan=True)
            else:
                same = bool((a == b).all())
            if not same:
                diffs.append(f"kolom trade '{column}' berbeda")
    if len(live.equity) != len(backtest.equity):
        diffs.append(f"panjang kurva ekuitas: live {len(live.equity)}, backtest {len(backtest.equity)}")
    else:
        for column in ("time_ms", "equity"):
            if not np.array_equal(live.equity[column].to_numpy(), backtest.equity[column].to_numpy()):
                diffs.append(f"kurva ekuitas '{column}' berbeda")
    for name in ("rejections", "entry_signals", "ignored_in_position", "kill_switch_ms", "final_equity", "n_bars"):
        if getattr(live, name) != getattr(backtest, name):
            diffs.append(f"{name} berbeda")
    return diffs


def _run_parity(args: argparse.Namespace, out: Callable[[str], None], now: datetime | None) -> int:
    _need_range(args)
    spec = get_strategy(args.strategy)
    params = spec.params(_params(args))
    config = _engine_config(args, spec, max_history=None)
    config = EngineConfig(
        filters=config.filters,
        symbol=config.symbol,
        timeframe_minutes=args.tf,
        base_minutes=args.tf,
        initial_equity=config.initial_equity,
        risk=config.risk,
        max_hold_bars=config.max_hold_bars,
        max_history=None,
        strategy_id=spec.name,
    )
    tracker = TestTracker(args.tracker)
    tracker.records()
    bars, info = load_bars(args.symbol, args.tf, args.start, args.end, market=args.market, data_dir=args.data_dir)
    steps = np.diff(bars["open_time"].to_numpy(dtype="int64"))
    if info["source_gaps"] or (steps != config.bar_ms).any():
        raise BarError("Ada lubang di candle tersimpan pada rentang itu; paritas butuh candle yang bersambung.")
    backtest = run_backtest(bars, spec.signals(bars, params), _backtest_config(config))
    live = replay_bars(LiveEngine(spec, params, config), bars)
    diffs = compare_results(live, backtest)
    record = tracker.append(
        kind=KIND_PARITY,
        family=args.family or spec.name,
        n_tests=0,
        strategy=spec.name,
        note=args.note or "pemeriksaan mesin: live engine vs backtest; bukan pengujian strategi",
        now=now,
        params=params,
        symbol=args.symbol,
        market=args.market,
        timeframe_minutes=args.tf,
        data_start=format_ms(backtest.start_ms),
        data_end=format_ms(backtest.end_ms),
        identical=not diffs,
        n_trades=backtest.n_trades,
        differences=diffs,
    )
    out(f"PARITAS live engine vs backtest | {spec.name} | {args.symbol} {args.market} | {args.tf} menit")
    out(f"Catatan tracker : {record['id']} (hitungan pengujian tidak bertambah)")
    out(f"Rentang (UTC)   : {format_ms(backtest.start_ms)} sampai {format_ms(backtest.end_ms)}, {len(bars):,} candle")
    out(f"Jumlah trade    : backtest {backtest.n_trades}, live engine {live.n_trades}")
    if diffs:
        out("Hasil           : BERBEDA")
        for diff in diffs:
            out(f"  - {diff}")
    else:
        out("Hasil           : IDENTIK (setiap trade, kurva ekuitas, dan penolakan order sama persis)")
    out("Mode ini sengaja tidak mencetak untung rugi. Untuk hasil strategi pakai --mode replay atau run_backtest.py.")
    return EXIT_OK


# ---------------------------------------------------------------------- paper
def _describe(event: dict[str, Any]) -> str | None:
    """Satu baris layar untuk kejadian penting; None untuk kejadian yang tidak perlu dicetak."""
    kind = event.get("type")
    stamp = format_ms(int(event["time_ms"]))
    if kind == EVENT_ENTRY:
        return (
            f"{stamp} MASUK {event['side']} qty {event['qty']} di {event['fill_price']:.2f} "
            f"(stop {event['stop']:.2f}, biaya {event['fee']:.4f})"
        )
    if kind == EVENT_EXIT:
        return (
            f"{stamp} KELUAR {event['side']} karena {event['exit_reason']} di {event['exit_price']:.2f}; "
            f"bersih {event['net_pnl']:+.4f} (biaya {event['fees'] + event['slippage_cost']:.4f})"
        )
    if kind == EVENT_REJECTED:
        return f"{stamp} ORDER DITOLAK risk engine: {', '.join(event['reasons'])}"
    if kind == EVENT_KILL:
        return f"{stamp} KILL SWITCH AKTIF: {event['reason']} {event['detail']}"
    if kind == EVENT_OPEN_MISMATCH:
        return (
            f"{stamp} PERINGATAN: harga buka candle berubah setelah dieksekusi "
            f"(dipakai {event['open_used']}, akhirnya {event['open_final']})."
        )
    if kind == EVENT_BAR:
        # `time_ms` candle adalah milidetik terakhirnya; +1 supaya jam yang tercetak adalah jam tutupnya.
        closed_at = format_ms(int(event["time_ms"]) + 1)
        return f"{closed_at} candle tutup di {event['close']:.2f}; ekuitas {event['equity']:.2f}"
    return None


def _summary_lines(engine: LiveEngine, *, testnet: bool = False) -> list[str]:
    result = engine.result()
    trades = result.trades
    costs = float((trades["fees"] + trades["slippage_cost"] + trades["funding"]).sum()) if len(trades) else 0.0
    net = float(trades["net_pnl"].sum()) if len(trades) else 0.0
    status = engine.status()
    position = status["position"]
    held = (
        "tidak ada"
        if position is None
        else f"{position['side']} qty {position['qty']} dari {position['entry_price']:.2f}"
    )
    return [
        f"Candle strategi diproses : {engine.live_bars:,} (pemanasan {engine.warmup_bars:,})",
        f"Trade tertutup           : {len(trades)}",
        f"Biaya (fee + slippage)   : {costs:.4f}",
        f"Hasil bersih trade       : {net:+.4f}",
        f"Ekuitas terakhir         : {status['equity']:.4f} (awal {engine.config.initial_equity:.2f})",
        f"Posisi terbuka           : {held}",
        f"Order ditolak            : {sum(engine.rejections.values())} {dict(engine.rejections) or ''}".rstrip(),
        "Angka di atas milik akun paper. Order uang mainan dikirim ke Binance Demo Trading; tidak ada order sungguhan."
        if testnet
        else "Ini akun tiruan: tidak ada order yang dikirim ke bursa. Angka di atas belum tentu sama dengan hasil "
        "nyata.",
    ]


class TradeFlow:
    """Jalur Footprint: stream transaksi -> `FlowBuilder` -> `flow.jsonl`. HANYA UNTUK LAYAR.

    Jalur ini sengaja terpisah dari engine dan dari stream kline. Apa pun yang gagal di sini (koneksi ditolak,
    file tidak bisa ditulis, pesan aneh) hanya membuat Footprint berhenti terisi; sesi dan strategi jalan terus.

    `pending` (hanya sumber buatan seperti demo) mengembalikan jumlah transaksi yang sudah dibuat tetapi belum
    dibaca, supaya `drain` bisa menunggunya sebelum sesi ditutup.
    """

    def __init__(
        self,
        stream: TradeStream,
        builder: FlowBuilder,
        store: SessionStore,
        out: Callable[[str], None],
        clock: Callable[[], float],
        *,
        pending: Callable[[], int] | None = None,
    ) -> None:
        self.stream = stream
        self.builder = builder
        self.store = store
        self.out = out
        self.clock = clock
        self.pending = pending
        self.error = ""  # terisi bila jalur ini berhenti
        self.written = 0  # menit yang berhasil ditulis ke flow.jsonl
        self.unsaved = 0  # menit yang gagal ditulis (hilang dari Footprint)
        self._closed = False

    def _write(self, rows: list[dict[str, Any]]) -> None:
        if not rows:
            return
        try:
            self.store.append_flow(rows)
        except (OSError, ValueError) as exc:
            if not self.unsaved:  # cukup sekali; kegagalan berikutnya hanya dihitung
                self.out(f"[footprint] flow.jsonl tidak bisa ditulis ({type(exc).__name__}: {exc}). Sesi tetap jalan.")
                with contextlib.suppress(OSError, ValueError):
                    self.store.log("flow_write_failed", int(self.clock() * 1000), error=f"{type(exc).__name__}: {exc}")
            self.unsaved += len(rows)
            return
        self.written += len(rows)

    def tick(self) -> None:
        """Tutup menit yang sudah lewat walau belum ada transaksi baru (dipanggil tiap denyut).

        Hanya saat stream utuh (`settled`). Selama koneksi putus atau transaksi yang terlewat belum selesai
        ditambal, menit itu dibiarkan terbuka: transaksi tambalan untuk menit yang sudah ditutup akan terbuang
        dan menitnya tertulis seolah-olah lengkap.
        """
        if self.error or self._closed or not (self.stream.connected and self.stream.settled):
            return
        self._write(self.builder.flush(int(self.clock() * 1000)))

    def forming(self) -> dict[str, Any] | None:
        """Ringkasan menit yang sedang berjalan untuk `live.json`; diberi `open` bila stream sedang tidak utuh."""
        row = self.builder.forming()
        if row is not None and not (self.stream.connected and self.stream.settled):
            row["open"] = True
        return row

    async def drain(self) -> None:
        """Beri kesempatan pembaca menghabiskan transaksi buatan yang sudah dibuat (tidak berlaku di stream asli)."""
        if self.pending is None:
            return
        for _ in range(_DRAIN_TURNS):
            if self.error or self.pending() <= 0:
                break
            await asyncio.sleep(0)
        await asyncio.sleep(0)

    def close(self) -> None:
        """Sesi berhenti: tulis menit yang sedang ditumpuk supaya tidak hilang. Dipanggil sekali setelah pembaca
        dihentikan. Menit yang belum berakhir (atau stream sedang tidak utuh) ditulis dengan `open: true` dan
        dilanjutkan `FlowBuilder.restore` saat --resume."""
        if self._closed:
            return
        self._closed = True
        with contextlib.suppress(Exception):  # jalur layar: tidak boleh mengganggu penutupan sesi
            # Sumber buatan sudah dihabiskan `drain`, jadi tidak ada transaksi yang masih di jalan.
            grace = 0 if self.pending is not None else None
            self._write(
                self.builder.finish(int(self.clock() * 1000), complete=bool(self.stream.settled), grace_ms=grace)
            )

    def payload(self) -> dict[str, Any]:
        """Status jalur ini untuk `live.json`."""
        return {
            "connected": bool(self.stream.connected) and not self.error,
            "reconnects": self.stream.reconnects,
            "backfilled": self.stream.backfilled,
            "gaps": self.stream.gaps,
            "late": self.builder.late,
            "minutes": self.written,
            "unsaved": self.unsaved,
            "last_trade_ms": self.builder.last_trade_time,
            "error": self.error,
        }

    async def run(self) -> None:
        """Baca stream sampai dibatalkan. Tidak pernah melempar exception selain pembatalan."""
        try:
            async for item in self.stream.events():
                if isinstance(item, TradeGap):
                    self.builder.mark_gap(item.end_ms)
                    with contextlib.suppress(OSError, ValueError):
                        self.store.log(
                            "flow_gap",
                            int(self.clock() * 1000),
                            after_id=item.after_id,
                            before_id=item.before_id,
                            start_ms=item.start_ms,
                            end_ms=item.end_ms,
                        )
                else:
                    self._write(self.builder.add(item))
            self.error = "stream transaksi selesai"
        except Exception as exc:  # jalur layar: apa pun yang gagal tidak boleh menghentikan sesi
            self.error = f"{type(exc).__name__}: {exc}"
        with contextlib.suppress(Exception):  # stream berhenti di tengah menit: menit itu tidak lengkap
            self._write(self.builder.finish(int(self.clock() * 1000), complete=False))
        with contextlib.suppress(OSError, ValueError):
            self.store.log("flow_stopped", int(self.clock() * 1000), error=self.error)
        self.out(f"[footprint] stream transaksi berhenti ({self.error}). Sesi tetap jalan; Footprint tidak terisi.")


def live_payload(
    engine: LiveEngine,
    stream: KlineStream,
    now_ms: int,
    *,
    running: bool = True,
    reason: str = "",
    flow: TradeFlow | None = None,
    mirror: ExchangeMirror | None = None,
) -> dict[str, Any]:
    """Isi `live.json`: denyut untuk chart live dan panel status. Hanya untuk ditampilkan.

    `forming` adalah candle timeframe strategi yang sedang berjalan (candle dasar yang sudah terkumpul digabung
    dengan candle dasar yang belum tutup dari stream). `forming_base` adalah candle dasar yang belum tutup itu
    sendiri, dipakai layar saat chart memakai timeframe yang disusun dari candle dasar (mis. 1 menit di sesi 15
    menit). `equity_mark` adalah ekuitas akun paper bila posisi dinilai di harga terakhir. Semuanya masih berubah
    dan tidak pernah dipakai engine mengambil keputusan.

    Bila jalur Footprint aktif, `flow` berisi status stream transaksinya dan `forming_flow` berisi ringkasan
    transaksi menit yang sedang berjalan (belum ditulis ke `flow.jsonl`). Di sesi testnet, `exchange` berisi
    keadaan cermin order (posisi menurut catatan dan menurut bursa, jumlah order, alasan berhenti).
    """
    base = stream.forming
    last = engine.last_base_time
    if base is not None and last is not None and base.open_time <= last:
        base = None  # sisa candle yang sudah diproses (mis. setelah sambung ulang)
    bar = engine.aggregator.preview(base)
    price = None if bar is None else bar.close

    def shown(candle: Bar | None) -> dict[str, Any] | None:
        if candle is None:
            return None
        return {
            "open_time": candle.open_time,
            "open": candle.open,
            "high": candle.high,
            "low": candle.low,
            "close": candle.close,
            "volume": candle.volume,
            "taker_buy_base": None if candle.taker_buy_base != candle.taker_buy_base else candle.taker_buy_base,
        }

    heard = stream.last_message_at
    extra: dict[str, Any] = {}
    if flow is not None:
        extra = {"flow": flow.payload(), "forming_flow": flow.forming() if running else None}
    if mirror is not None:
        extra["exchange"] = mirror.payload()
    return {
        "version": LIVE_VERSION,
        "running": running,
        "reason": reason,
        "written_ms": now_ms,
        "connected": bool(stream.connected) and running,
        "last_message_ms": None if heard is None else int(heard * 1000),
        "reconnects": stream.reconnects,
        "backfilled": stream.backfilled,
        "price": price,
        "equity_mark": engine.status()["equity"] if price is None else engine.broker.equity(price),
        "forming": shown(bar),
        "forming_base": shown(base),
        **extra,
    }


def _beat(
    engine: LiveEngine,
    store: SessionStore,
    stream: KlineStream,
    clock: Callable[[], float],
    *,
    running: bool = True,
    reason: str = "",
    flow: TradeFlow | None = None,
    mirror: ExchangeMirror | None = None,
) -> None:
    """Tulis `live.json`. Gagal menulis tidak boleh menghentikan sesi: file ini hanya untuk layar."""
    with contextlib.suppress(OSError, ValueError):
        store.write_live(
            live_payload(engine, stream, int(clock() * 1000), running=running, reason=reason, flow=flow, mirror=mirror)
        )


def _keep_base(store: SessionStore, bar: Bar, equity: float | None = None) -> None:
    """Simpan satu candle dasar untuk layar, beserta ekuitas saat candle itu tutup. Gagal menulis tidak boleh
    menghentikan sesi."""
    with contextlib.suppress(OSError, ValueError):
        store.append_base(bar, equity)


def _backfill_base(store: SessionStore, engine: LiveEngine, fetch: FetchBars) -> tuple[int, str]:
    """Isi `base.jsonl` untuk sesi lama yang belum punya file itu (dibuat sebelum candle dasar disimpan).

    Mengunduh ulang candle dasar lewat REST untuk rentang candle strategi yang tersimpan, paling banyak
    `BASE_BACKFILL_LIMIT` candle terakhir. Hanya untuk layar (Volume Profile dan TPO): gagal mengunduh tidak
    menghentikan sesi. Mengembalikan `(jumlah_candle, pesan_gagal)`; pesan kosong berarti berhasil.
    """
    last = engine.last_base_time
    history = engine.history()
    if last is None or history.empty:
        return 0, ""
    config = engine.config
    first = int(history["open_time"].iloc[0])
    start = max(first, int(last) - (BASE_BACKFILL_LIMIT - 1) * config.base_ms)
    try:
        fetched = fetch(start, int(last))
        unique = {bar.open_time: bar for bar in fetched if start <= bar.open_time <= int(last)}
        count = store.write_base(unique[key] for key in sorted(unique))
    except (OSError, RuntimeError, ValueError) as exc:  # DataSourceError turunan RuntimeError
        return 0, f"{type(exc).__name__}: {exc}"
    return count, ""


async def _paper_loop(
    engine: LiveEngine,
    store: SessionStore,
    stream: KlineStream,
    out: Callable[[str], None],
    max_seconds: float | None,
    *,
    clock: Callable[[], float] = time.time,
    heartbeat_seconds: float = 0.0,
    flow: TradeFlow | None = None,
    mirror: ExchangeMirror | None = None,
    reconcile_seconds: float = 0.0,
) -> str:
    """Putaran sesi paper. Mengembalikan alasan berhenti.

    Bila `heartbeat_seconds` lebih dari 0, `live.json` ditulis tiap candle dasar tutup dan tiap sekian detik
    di antaranya, supaya chart live bisa menggambar candle yang sedang berjalan.

    `flow` adalah jalur Footprint (stream transaksi). Ia berjalan sebagai tugas terpisah; berhentinya jalur itu
    tidak menghentikan putaran ini.

    `mirror` adalah cermin order testnet. Kejadian tiap candle diserahkan kepadanya SETELAH keadaan engine
    disimpan, di thread terpisah supaya permintaan ke bursa tidak membekukan stream. Posisi akun testnet
    dicocokkan dengan catatan tiap `reconcile_seconds`. Bila nilainya 0 tetapi cermin masih memegang order stop
    (warisan sesi sebelumnya) atau order keluar yang ditahan, pencocokan tetap jalan tiap `_GUARD_SECONDS`.
    """
    beating = heartbeat_seconds > 0

    async def checker() -> None:
        assert mirror is not None
        while True:
            await asyncio.sleep(reconcile_seconds if reconcile_seconds > 0 else _GUARD_SECONDS)
            if reconcile_seconds <= 0 and not mirror.guarding:
                continue  # pencocokan berkala dimatikan dan tidak ada order stop yang harus dijaga
            try:
                await asyncio.to_thread(mirror.reconcile)
            except Exception as exc:  # pencocokan gagal tidak boleh menghentikan sesi
                out(f"[testnet] pencocokan posisi gagal ({type(exc).__name__}: {exc}).")

    async def ticker() -> None:
        while True:
            if flow is not None:
                flow.tick()
            _beat(engine, store, stream, clock, flow=flow, mirror=mirror)
            await asyncio.sleep(heartbeat_seconds)

    async def publish(events: list[dict[str, Any]]) -> None:
        """Simpan keadaan engine, tulis kejadian ke layar, lalu teruskan order masuk dan keluar ke cermin."""
        store.save(engine, events)
        if beating:
            _beat(engine, store, stream, clock, flow=flow, mirror=mirror)
        for event in events:
            line = _describe(event)
            if line is None:
                continue
            if event.get("type") == EVENT_BAR:
                held = engine.status()["position"]
                line += "; posisi " + ("tidak ada" if held is None else f"{held['side']} qty {held['qty']}")
            out(line)
        if mirror is not None and any(event.get("type") in (EVENT_ENTRY, EVENT_EXIT) for event in events):
            # Keadaan engine sudah tersimpan di atas. Order dikirim di thread lain supaya stream tidak beku.
            await asyncio.to_thread(mirror.handle, events)
            if beating:
                _beat(engine, store, stream, clock, flow=flow, mirror=mirror)

    async def closed(bar: Bar) -> None:
        events = engine.on_bar(bar)
        _keep_base(store, bar, engine.status()["equity"])  # ekuitas setelah candle ini diproses
        await publish(events)

    async def opened(bar: Bar) -> None:
        # Candle baru mulai: keputusan yang menunggu dieksekusi di harga bukanya sekarang juga, supaya order ke
        # bursa tidak menunggu candle ini tutup. Hanya harga buka yang dibaca dari candle yang belum tutup ini.
        events = engine.on_open(bar.open_time, bar.open)
        if events:
            await publish(events)

    async def pump() -> None:
        updates = getattr(stream, "updates", None)
        if updates is None:  # sumber candle tanpa kabar awal candle: semuanya diproses saat candle tutup
            async for bar in stream.bars():
                await closed(bar)
            return
        async with contextlib.aclosing(updates()) as feed:
            async for kind, bar in feed:
                if kind == UPDATE_OPENED:
                    await opened(bar)
                else:
                    await closed(bar)

    task = asyncio.create_task(ticker()) if beating else None
    reader = asyncio.create_task(flow.run()) if flow is not None else None
    watcher = asyncio.create_task(checker()) if mirror is not None else None
    try:
        async with asyncio.timeout(max_seconds):
            await pump()
    except TimeoutError:
        return "batas waktu --max-minutes tercapai"
    except DemoFinished:
        return "candle demo habis (--demo-bars)"
    except ReplayFinished:
        return "rekaman pesan habis"
    finally:
        if mirror is not None:
            # Thread order yang masih berjalan tidak bisa dibatalkan; ia diselesaikan `asyncio.run` sebelum
            # kembali. Tanda ini memastikan thread itu tidak membuka posisi baru setelah sesi berhenti.
            mirror.stop_opening("sesi berhenti")
        if flow is not None:
            await flow.drain()
        for job in (task, reader, watcher):
            if job is not None:
                job.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await job
        if flow is not None:
            flow.close()
    return "stream selesai"


def _testnet_filters(symbol: str) -> SymbolFilters:
    """Aturan ukuran order MARKET simbol ini di bursa testnet (`exchangeInfo`, tanpa kunci)."""
    return fetch_symbol_filters(symbol, market=TESTNET_MARKET, order_kind="MARKET")


def _apply_exchange_filters(args: argparse.Namespace, rules: SymbolFilters) -> None:
    """Pakai aturan ukuran order dari bursa testnet; argumen yang diisi tangan harus sama dengannya.

    Order yang ukurannya dihitung dengan aturan yang salah akan ditolak bursa, jadi perbedaan dihentikan di sini.
    """
    official = {"step": rules.step_size, "min_qty": rules.min_qty, "min_notional": rules.min_notional}
    if args.filters_file is not None:
        given = _filters(args)
        mine = {"step": given.step_size, "min_qty": given.min_qty, "min_notional": given.min_notional}
    else:
        mine = {}
        for name, value in official.items():
            raw = getattr(args, name)
            if raw is None:
                setattr(args, name, format(value, "f"))
            else:
                try:
                    mine[name] = Decimal(raw)
                except InvalidOperation:
                    raise ValueError(f"--{name.replace('_', '-')} harus angka, bukan {raw!r}") from None
    wrong = [
        f"--{name.replace('_', '-')} {format(value, 'f')} (bursa: {format(official[name], 'f')})"
        for name, value in mine.items()
        if value != official[name]
    ]
    if wrong:
        raise ValueError(
            "Aturan ukuran order tidak sama dengan bursa testnet: " + ", ".join(wrong) + ". Hapus argumen itu "
            "supaya diisi otomatis dari bursa, atau samakan angkanya."
        )


def _warmup_bars(fetch: FetchBars, config: EngineConfig, warmup_bars: int, now_ms: int) -> list[Bar]:
    """Unduh candle dasar untuk pemanasan: cukup untuk `warmup_bars` candle strategi, hanya yang sudah tutup."""
    bucket = now_ms // config.bar_ms * config.bar_ms
    start = bucket - warmup_bars * config.bar_ms
    fetched = sorted(fetch(start, now_ms), key=lambda bar: bar.open_time)
    closed = [bar for bar in fetched if bar.open_time + config.base_ms <= now_ms - 2_000]
    for before, after in zip(closed, closed[1:], strict=False):
        if after.open_time != before.open_time + config.base_ms:
            raise BarError(
                f"Candle pemanasan dari REST berlubang di sekitar {format_ms(before.open_time)}; sesi tidak dimulai."
            )
    return closed


def _run_paper(*positional: Any, **named: Any) -> int:
    """Jalankan sesi paper, demo, atau testnet, lalu lepas kunci sesi cermin testnet apa pun hasilnya."""
    mirrors: list[ExchangeMirror] = []
    try:
        return _paper_session(*positional, mirrors=mirrors, **named)
    finally:
        for mirror in mirrors:
            mirror.close()


def _paper_session(
    args: argparse.Namespace,
    out: Callable[[str], None],
    now: datetime | None,
    connect: Connect | None,
    fetch_bars: FetchBars | None,
    clock: Callable[[], float],
    *,
    mirrors: list[ExchangeMirror],
    data_source: str = "binance",
    connect_trades: Connect | None = None,
    fetch_trades: FetchTrades | None = None,
    flow_grace_ms: int = DEFAULT_GRACE_MS,
    trades_pending: Callable[[], int] | None = None,
    exchange: Exchange | None = None,
    exchange_filters: Callable[[str], SymbolFilters] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    strategy: StrategySpec | None = None,
) -> int:
    testnet = args.mode == "testnet"
    if args.adopt_position and not (testnet and args.resume):
        raise ValueError("--adopt-position hanya untuk --mode testnet bersama --resume")
    if args.no_exchange_stop and not testnet:
        raise ValueError("--no-exchange-stop hanya untuk --mode testnet")
    if args.no_exchange_take_profit and not testnet:
        raise ValueError("--no-exchange-take-profit hanya untuk --mode testnet")
    if args.on_reject is not None and not testnet:
        raise ValueError("--on-reject hanya untuk --mode testnet")
    if not args.session or not args.session.strip():
        raise ValueError(f"--mode {args.mode} butuh --session NAMA")
    if args.heartbeat_seconds < 0:
        raise ValueError("--heartbeat-seconds tidak boleh negatif")
    if any(ch in args.session for ch in "/\\") or args.session.startswith("."):
        raise ValueError("--session hanya nama folder, tanpa garis miring dan tidak diawali titik")
    if args.warmup_bars < 1:
        raise ValueError("--warmup-bars minimal 1")
    spec = strategy if strategy is not None else get_strategy(args.strategy)
    params = spec.params(_params(args))
    venue: Exchange | None = None
    if testnet:
        if not math.isfinite(args.reconcile_seconds) or args.reconcile_seconds < 0:
            raise ValueError("--reconcile-seconds harus angka biasa dan tidak boleh negatif")
        if args.reconcile_seconds == 0 and not args.no_exchange_stop:
            raise ValueError(
                "--reconcile-seconds 0 tidak bisa dipakai bersama order stop di bursa: order stop yang terpicu "
                "hanya dikenali lewat pencocokan berkala. Pakai angka di atas 0, atau tambahkan --no-exchange-stop"
            )
        # Kunci diperiksa paling awal: tanpa kunci tidak ada permintaan jaringan dan tidak ada catatan yang dibuat.
        venue = exchange if exchange is not None else SignedClient(load_credentials(), TESTNET_MARKET)
        rules = (exchange_filters or _testnet_filters)(args.symbol)
        _apply_exchange_filters(args, rules)
    config = _engine_config(args, spec, max_history=_max_history(args))
    if testnet:
        # Aturan bursa dipakai UTUH (termasuk qty terbesar per order dan kelipatan harga), bukan disusun ulang
        # dari tiga argumen di atas; kalau tidak, batas qty terbesar hilang dari RiskEngine.
        config = replace(config, filters=rules)
    interval = base_interval(args.base_minutes)
    store = SessionStore(args.runtime_dir / args.session)
    if store.exists() and not args.resume:
        raise SessionError(f"Sesi '{args.session}' sudah ada di {store.directory}. Pakai --resume atau nama lain.")
    if args.resume and not store.exists():
        raise SessionError(f"Sesi '{args.session}' belum ada di {store.directory}; jalankan tanpa --resume.")
    if not testnet and (store.directory / ORDERS_FILE).exists():
        raise SessionError(
            f"Sesi '{args.session}' adalah sesi testnet (ada {ORDERS_FILE}). Lanjutkan dengan --mode testnet supaya "
            "posisi di akun testnet tetap diurus."
        )
    engine = LiveEngine(spec, params, config, kill_file=store.kill_path)
    fetch = fetch_bars or rest_fetcher(args.symbol, interval, BinanceRestClient(args.market))
    mirror: ExchangeMirror | None = None
    if venue is not None:
        mirror = ExchangeMirror(
            venue,
            symbol=args.symbol,
            step=config.filters.step_size,
            directory=store.directory,
            kill_path=store.kill_path,
            base_ms=config.base_ms,
            clock=clock,
            sleep=sleep,
            out=out,
            tick=config.filters.tick_size,
            use_stop=not args.no_exchange_stop,
            use_take_profit=not args.no_exchange_stop and not args.no_exchange_take_profit,
            on_reject=args.on_reject or ON_REJECT_CLOSE,
        )
        mirrors.append(mirror)
    label = "DEMO (candle buatan)" if data_source == "synthetic" else "PAPER"
    if testnet:
        label = "TESTNET (akun paper + order uang mainan ke Binance Demo Trading)"
    if args.mode == "watch":
        label = "PANTAU PASAR (tanpa strategi, tanpa order)"
    out(f"{label} | {spec.name} | {args.symbol} {args.market} | {args.tf} menit | sesi '{args.session}'")

    if args.resume:
        loaded = store.restore(engine)
        if mirror is not None:  # sebelum catatan "resume": sesi yang ditolak cermin tidak tercatat dilanjutkan
            held = engine.status()["position"]
            paper_side = 0 if held is None else (1 if held["side"] == "LONG" else -1)
            paper_qty = None if held is None else held["qty"]
            mirror.start(
                resume=True,
                adopt=args.adopt_position,
                paper_side=paper_side,
                paper_qty=paper_qty,
                paper_stop=None if held is None else held["stop"],
                paper_take_profit=None if held is None else held.get("take_profit"),
            )
        store.log("resume", int(clock() * 1000), **loaded)
        out(
            f"Sesi dilanjutkan: {loaded['bars']} candle strategi dan {loaded['trades']} trade dimuat. Candle yang "
            "terlewat selama mati diproses dulu seolah engine tetap hidup."
        )
        if not store.base_path.exists():
            count, problem = _backfill_base(store, engine, fetch)
            store.log("base_backfill", int(clock() * 1000), count=count, error=problem)
            if problem:
                out(f"Candle dasar untuk Volume Profile dan TPO gagal diunduh ({problem}). Sesi tetap jalan.")
            else:
                out(f"Candle dasar untuk Volume Profile dan TPO diisi mundur: {count:,} candle.")
    else:
        if not args.hypothesis.strip():
            raise ValueError("--hypothesis wajib diisi untuk sesi paper baru (ditulis sebelum melihat hasil)")
        tracker = TestTracker(args.tracker)
        tracker.records()
        now_ms = int(clock() * 1000)
        warm = _warmup_bars(fetch, config, args.warmup_bars, now_ms)
        added = engine.warmup(warm)
        if added < 2:
            raise BarError(f"Pemanasan hanya menghasilkan {added} candle strategi; butuh minimal 2.")
        if mirror is not None:  # sebelum catatan tracker: akun yang belum siap tidak menghabiskan satu pengujian
            mirror.start(resume=False)
        note = "sesi testnet: order uang mainan ke Binance Demo Trading; " if testnet else "sesi paper: "
        record = tracker.append(
            kind=KIND_PAPER,
            family=args.family or spec.name,
            n_tests=1,
            strategy=spec.name,
            hypothesis=args.hypothesis,
            note=args.note or note + "dicatat saat dimulai; hasilnya ada di folder sesi (tidak di-commit)",
            now=now,
            params=params,
            symbol=args.symbol,
            market=args.market,
            timeframe_minutes=args.tf,
            base_minutes=args.base_minutes,
            session=args.session,
            initial_equity=config.initial_equity,
            fee_rate=config.risk.fee_rate,
            slippage_rate=config.risk.slippage_rate,
            risk=config.risk.to_dict(),
        )
        store.write_warmup(engine.history())
        store.write_base(warm)
        store.save(engine)
        store.log(
            "start",
            now_ms,
            tracker_id=record["id"],
            warmup_bars=added,
            hypothesis=args.hypothesis,
            data_source=data_source,
            market=args.market,
            mode=args.mode,
        )
        out(f"Catatan tracker : {record['id']} (1 pengujian). Pemanasan: {added} candle strategi.")
    out(f"Folder sesi     : {store.directory}")
    out(f"Tombol darurat  : buat file kosong {store.kill_path} untuk menolak order pembuka. Ctrl+C untuk berhenti.")

    def on_status(kind: str, fields: dict[str, Any]) -> None:
        store.log(f"stream_{kind}", int(clock() * 1000), **fields)
        if kind == "connected":
            out(
                f"[stream] tersambung ke {fields.get('url')}. Satu baris muncul tiap candle {args.tf} menit tutup "
                "(waktu UTC); kalau sepi di antaranya, itu wajar."
            )
        else:
            out(f"[stream] {kind}: {fields}")

    opener: Connect = connect or websockets_connect
    if args.record_ws is not None:
        inner, record_path = opener, args.record_ws

        async def recording(url: str) -> Connection:
            return RecordingConnection(await inner(url), record_path)

        opener = recording
    stream = KlineStream(
        args.symbol,
        interval,
        market=args.market,
        last_open_time=engine.last_base_time,
        connect=opener,
        fetch_bars=fetch,
        on_status=on_status,
        now=clock,
    )
    # Jalur Footprint butuh denyut (menit berjalan dikirim lewat live.json). Bila koneksi kline disuntikkan (tes,
    # demo) tanpa koneksi transaksi, jalur ini tidak dibuka supaya tidak ada sambungan jaringan sungguhan.
    flow: TradeFlow | None = None
    if not args.no_footprint and args.heartbeat_seconds > 0 and (connect is None or connect_trades is not None):

        def on_flow(kind: str, fields: dict[str, Any]) -> None:
            with contextlib.suppress(OSError, ValueError):
                store.log(f"flow_{kind}", int(clock() * 1000), **fields)
            if kind == "connected":
                out(f"[footprint] stream transaksi tersambung ke {fields.get('url')}.")

        try:
            builder = FlowBuilder(config.base_ms, grace_ms=flow_grace_ms, first_partial=True)
            last_trade_id: int | None = None
            last_row = store.last_flow_row() if args.resume else None
            if last_row is not None and builder.restore(last_row):  # menit terakhir dilanjutkan, bukan ditimpa
                last_trade_id = int(last_row["last_id"])
            flow = TradeFlow(
                TradeStream(
                    args.symbol,
                    market=args.market,
                    last_trade_id=last_trade_id,
                    connect=connect_trades,
                    fetch_trades=fetch_trades,
                    on_status=on_flow,
                    now=clock,
                ),
                builder,
                store,
                out,
                clock,
                pending=trades_pending,
            )
        except Exception as exc:  # jalur layar: gagal menyiapkannya tidak boleh membatalkan sesi
            flow = None
            out(
                f"[footprint] jalur Footprint tidak bisa disiapkan ({type(exc).__name__}: {exc}). Sesi jalan tanpa itu."
            )
    code = EXIT_OK
    max_seconds = None if args.max_minutes is None else args.max_minutes * 60.0
    try:
        reason = asyncio.run(
            _paper_loop(
                engine,
                store,
                stream,
                out,
                max_seconds,
                clock=clock,
                heartbeat_seconds=args.heartbeat_seconds,
                flow=flow,
                mirror=mirror,
                reconcile_seconds=args.reconcile_seconds if testnet else 0.0,
            )
        )
    except KeyboardInterrupt:
        reason = "dihentikan pemilik (Ctrl+C)"
    except (StreamError, EngineGapError) as exc:
        reason = f"{type(exc).__name__}: {exc}"
        code = EXIT_STREAM
    if mirror is not None:
        try:
            mirror.reconcile()  # keadaan akun testnet saat berhenti
        except Exception as exc:
            out(f"[testnet] pencocokan posisi terakhir gagal ({type(exc).__name__}: {exc}).")
    store.log("stop", int(clock() * 1000), reason=reason, status=engine.status())
    if args.heartbeat_seconds > 0:
        _beat(engine, store, stream, clock, running=False, reason=reason, flow=flow, mirror=mirror)
    out(f"Berhenti: {reason}")
    for line in _summary_lines(engine, testnet=mirror is not None):
        out(line)
    if mirror is not None:
        for line in mirror.summary_lines():
            out(line)
    if data_source == "synthetic":
        out("Sesi demo tidak bisa dilanjutkan. Jalankan lagi dengan nama sesi baru atau hapus foldernya.")
    else:
        out("Lanjutkan dengan argumen yang sama ditambah --resume. Posisi terbuka TIDAK ditutup saat berhenti.")
    if mirror is not None and mirror.held != 0:
        guard = mirror.stop
        if guard is not None and guard["status"] == "NEW" and not mirror.stop_check_error:
            out(
                f"PERHATIAN: posisi {mirror.held} {args.symbol} masih terbuka di akun testnet. Order stop di "
                f"{guard['trigger']} (aktif pada pengecekan terakhir) tetap hidup di bursa selama program mati; "
                + (
                    f"take profit di {mirror.tp['trigger']} juga tetap hidup; sinyal keluar strategi TIDAK jalan. "
                    if mirror.tp is not None and mirror.tp["status"] == "NEW"
                    else "take profit dan sinyal keluar strategi TIDAK jalan. "
                )
                + "Lanjutkan sesi dengan --resume, atau tutup sendiri di Binance Demo Trading."
            )
        else:
            out(
                f"PERHATIAN: posisi {mirror.held} {args.symbol} masih terbuka di akun testnet dan TIDAK punya "
                "order stop yang dipastikan aktif di bursa. Lanjutkan sesi dengan --resume, atau tutup sendiri di "
                "Binance Demo Trading."
            )
    elif mirror is not None and (mirror.stop is not None or mirror.tp is not None):
        guard = mirror.stop if mirror.stop is not None else mirror.tp
        assert guard is not None
        kind = "stop" if guard is mirror.stop else "take profit"
        out(
            f"PERHATIAN: catatan sesi tidak memegang posisi, tetapi order {kind} {guard['client_id']} belum "
            "dipastikan batal dan mungkin masih ada di akun testnet. Lanjutkan sesi dengan --resume (order itu "
            "dibatalkan saat mulai), atau batalkan sendiri di Binance Demo Trading."
        )
    return code


def _run_demo(
    args: argparse.Namespace, out: Callable[[str], None], now: datetime | None, clock: Callable[[], float] = time.time
) -> int:
    """Sesi paper di atas candle buatan, untuk melihat halaman Execution dan chart live tanpa Binance.

    Bukan pengujian strategi: harganya jalan acak, jadi hasilnya tidak berarti apa pun. Catatan tracker-nya
    ditulis ke file di dalam folder sesi, bukan ke `research/test_tracker.jsonl`, supaya hitungan pengujian
    pada data asli tidak ikut bertambah. Berhenti sendiri setelah `--max-minutes` (bawaan 10 menit).
    """
    if not args.session or not args.session.strip():
        raise ValueError("--mode demo butuh --session NAMA")
    if args.resume:
        raise ValueError("Sesi demo tidak bisa dilanjutkan; pakai nama sesi baru.")
    if args.speed <= 0:
        raise ValueError("--speed harus lebih dari 0")
    if args.demo_bars is not None and args.demo_bars < 1:
        raise ValueError("--demo-bars minimal 1")
    for name, value in DEMO_FILTERS.items():
        if args.filters_file is None and getattr(args, name) is None:
            setattr(args, name, value)
    if args.max_minutes is None:
        args.max_minutes = DEMO_MAX_MINUTES
    args.hypothesis = args.hypothesis.strip() or "Demo candle buatan; bukan pengujian strategi."
    args.note = args.note or "sesi demo: candle buatan (jalan acak), tidak dihitung sebagai pengujian"
    args.tracker = args.runtime_dir / args.session / "demo_tracker.jsonl"
    feed = SyntheticFeed(
        symbol=args.symbol,
        interval=base_interval(args.base_minutes),
        history_bars=(args.warmup_bars + 2) * max(args.tf // args.base_minutes, 1),
        speed=args.speed,
        seed=args.seed,
        max_live_bars=args.demo_bars,
        anchor_ms=int(clock() * 1000),
    )
    out("Candle di sesi ini BUATAN (jalan acak). Hasilnya tidak berarti apa pun dan tidak masuk test tracker.")
    return _run_paper(
        args,
        out,
        now,
        feed.connect,
        feed.fetch,
        feed.now,
        data_source="synthetic",
        connect_trades=feed.connect_trades,
        fetch_trades=feed.fetch_trades,
        flow_grace_ms=feed.step // 2,  # jam demo dipercepat; menit ditutup oleh transaksi menit berikutnya
        trades_pending=feed.pending_trades,
    )


def _no_signals(bars: pd.DataFrame, params: Mapping[str, Any]) -> pd.DataFrame:
    """Strategi kosong untuk mode watch: tidak pernah memberi sinyal masuk atau keluar."""
    return empty_signals(bars.index)


WATCH_SPEC = StrategySpec(
    name=WATCH_STRATEGY,
    function=_no_signals,
    description="Pantau pasar: hanya menampilkan candle dan transaksi yang sedang berjalan.",
    note="Bukan strategi. Tidak pernah membuka posisi, tidak dihitung sebagai pengujian.",
)


def _watch_is_running(directory: Path, clock: Callable[[], float]) -> bool:
    """Sesi pantau dianggap masih jalan bila denyutnya (`live.json`) baru saja ditulis dan belum berhenti."""
    path = directory / "live.json"
    try:
        age = clock() - path.stat().st_mtime
        beat = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return bool(isinstance(beat, dict) and beat.get("running")) and age < WATCH_FRESH_SECONDS


def _run_watch(
    args: argparse.Namespace,
    out: Callable[[str], None],
    now: datetime | None,
    connect: Connect | None,
    fetch_bars: FetchBars | None,
    clock: Callable[[], float],
    *,
    connect_trades: Connect | None = None,
    fetch_trades: FetchTrades | None = None,
    wall: Callable[[], float] = time.time,
) -> int:
    """Pantau pasar: candle dan transaksi langsung dari Binance (data publik), tanpa strategi dan tanpa order.

    Dipakai tombol "Pantau pasar live" di halaman Execution. Setiap mulai, sesi pantau lama dengan nama yang
    sama dibuang dan riwayat `WATCH_DAYS` hari terakhir diunduh ulang, jadi chart selalu mulai dari keadaan
    pasar sekarang. Folder sesi lain (paper, testnet, demo) tidak pernah disentuh.
    """
    if args.strategy not in (None, WATCH_STRATEGY):
        raise ValueError("--mode watch tidak memakai strategi; hapus --strategy. Untuk menguji strategi pakai paper")
    if args.resume:
        raise ValueError("Sesi pantau tidak dilanjutkan; tiap mulai riwayatnya diunduh ulang. Hapus --resume")
    if args.market not in ("futures", "spot"):
        raise ValueError("--mode watch hanya untuk --market futures atau spot (data publik)")
    args.session = (args.session or "").strip() or WATCH_SESSION
    if any(ch in args.session for ch in "/\\") or args.session.startswith("."):
        raise ValueError("--session hanya nama folder, tanpa garis miring dan tidak diawali titik")
    args.strategy = WATCH_STRATEGY
    args.tf = args.base_minutes if args.tf is None else args.tf
    if args.warmup_bars == _DEFAULT_WARMUP_BARS:
        args.warmup_bars = max(WATCH_DAYS * 1440 // max(args.tf, 1), 2)
    for name, value in DEMO_FILTERS.items():
        if args.filters_file is None and getattr(args, name) is None:
            setattr(args, name, value)
    directory = args.runtime_dir / args.session
    if directory.exists():
        if not (directory / WATCH_TRACKER).exists():
            raise SessionError(
                f"Nama sesi '{args.session}' sudah dipakai sesi lain (bukan sesi pantau). Pakai --session lain."
            )
        if _watch_is_running(directory, wall):
            raise SessionError(f"Sesi pantau '{args.session}' masih berjalan. Hentikan dulu, baru mulai lagi.")
        shutil.rmtree(directory)
    args.hypothesis = "Pantau pasar; tanpa strategi, bukan pengujian."
    args.note = args.note or "sesi pantau: hanya menampilkan pasar, tidak dihitung sebagai pengujian"
    args.tracker = directory / WATCH_TRACKER
    out("Sesi ini hanya MENAMPILKAN pasar. Tidak ada strategi, tidak ada posisi, tidak ada order, bukan pengujian.")
    if connect is None:  # proses sungguhan (bukan tes): tombol Hentikan mengirim SIGINT, cadangannya SIGTERM
        with contextlib.suppress(ValueError, OSError):  # ValueError: bukan thread utama
            signal.signal(signal.SIGINT, signal.default_int_handler)
            signal.signal(signal.SIGTERM, signal.default_int_handler)
    return _run_paper(
        args,
        out,
        now,
        connect,
        fetch_bars,
        clock,
        connect_trades=connect_trades,
        fetch_trades=fetch_trades,
        strategy=WATCH_SPEC,
    )


def main(
    argv: Sequence[str] | None = None,
    *,
    out: Callable[[str], None] = print,
    now: datetime | None = None,
    connect: Connect | None = None,
    fetch_bars: FetchBars | None = None,
    clock: Callable[[], float] = time.time,
    connect_trades: Connect | None = None,
    fetch_trades: FetchTrades | None = None,
    exchange: Exchange | None = None,
    exchange_filters: Callable[[str], SymbolFilters] | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Kode keluar: 0 selesai, 2 masukan salah atau tidak bisa dijalankan, 3 stream berhenti karena error.

    `exchange` dan `exchange_filters` hanya diisi tes (bursa tiruan). Di pemakaian biasa keduanya dibuat dari
    kunci testnet di environment variable dan `exchangeInfo` bursa testnet.
    """
    args = build_parser().parse_args(argv)
    try:
        if args.mode == "testnet":
            if args.market not in (None, TESTNET_MARKET):
                raise ValueError(
                    f"--mode testnet selalu memakai --market {TESTNET_MARKET} (candle dan order dari tempat yang "
                    f"sama); '{args.market}' ditolak."
                )
            args.market = TESTNET_MARKET
        elif args.market is None:
            args.market = "futures"
        if args.mode == "watch":
            return _run_watch(
                args, out, now, connect, fetch_bars, clock, connect_trades=connect_trades, fetch_trades=fetch_trades
            )
        if not args.strategy:
            raise ValueError(f"--mode {args.mode} butuh --strategy NAMA")
        if args.tf is None:
            raise ValueError(f"--mode {args.mode} butuh --tf MENIT")
        if args.mode == "replay":
            return _run_replay(args, out, now)
        if args.mode == "parity":
            return _run_parity(args, out, now)
        if args.mode == "demo":
            return _run_demo(args, out, now, clock)
        return _run_paper(
            args,
            out,
            now,
            connect,
            fetch_bars,
            clock,
            connect_trades=connect_trades,
            fetch_trades=fetch_trades,
            exchange=exchange,
            exchange_filters=exchange_filters,
            sleep=sleep,
        )
    except (
        ValueError,
        KeyError,
        BarError,
        HoldoutError,
        TrackerError,
        LookaheadError,
        SessionError,
        EngineStateError,
        DataSourceError,
        CredentialsError,
        LiveTradingBlocked,
        MirrorError,
    ) as exc:
        message = exc.args[0] if isinstance(exc, KeyError) and exc.args else exc
        out(f"Tidak bisa dijalankan: {message}")
        return EXIT_INPUT


__all__ = ["LIVE_VERSION", "TradeFlow", "base_interval", "build_parser", "compare_results", "live_payload", "main"]
