"""Perintah sekali jalan: hitung ukuran posisi untuk satu rencana order dan tampilkan keputusan risk engine.

Dipanggil lewat `python scripts/risk_check.py ...`. Tidak mengirim order dan tidak memakai API key.

Kode keluar: 0 = disetujui, 1 = ditolak risk engine, 2 = masukan salah atau aturan bursa tidak bisa diambil.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..._1_data_n_research.io.base import DataSourceError
from .engine import RiskEngine
from .filters import fetch_symbol_filters, load_symbol_filters, save_symbol_filters
from .models import AccountState, OrderIntent, RiskConfig, SymbolFilters
from .sizing import atr_stop_price, cost_share, stop_fraction

_DEFAULTS = RiskConfig()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="risk_check",
        description="Hitung ukuran posisi dan periksa batas risiko untuk satu rencana order. Tidak mengirim order.",
    )
    p.add_argument("--symbol", default="BTCUSDT")
    p.add_argument("--side", required=True, type=str.upper, choices=("LONG", "SHORT"))
    p.add_argument("--equity", required=True, type=float, help="Ekuitas akun (USDT)")
    p.add_argument("--entry", required=True, type=float, help="Perkiraan harga masuk")
    p.add_argument("--stop", type=float, help="Harga stop loss. Kosong = dihitung dari --atr")
    p.add_argument("--atr", type=float, help="Nilai ATR saat ini (satuan harga)")
    p.add_argument("--atr-mult", type=float, default=2.0, help="Stop = harga masuk -/+ ATR x angka ini (bawaan 2)")

    g = p.add_argument_group("aturan risiko (persen)")
    g.add_argument("--risk-pct", type=float, default=_DEFAULTS.risk_per_trade * 100, help="Risiko per trade")
    g.add_argument("--daily-loss-pct", type=float, default=_DEFAULTS.daily_loss_limit * 100, help="Batas rugi harian")
    g.add_argument("--max-dd-pct", type=float, default=_DEFAULTS.max_drawdown * 100, help="Drawdown kill switch")
    g.add_argument("--max-leverage", type=float, default=_DEFAULTS.max_leverage, help="Batas leverage total")
    g.add_argument("--fee-pct", type=float, default=_DEFAULTS.fee_rate * 100, help="Biaya per sisi")
    g.add_argument("--slippage-pct", type=float, default=_DEFAULTS.slippage_rate * 100, help="Slippage per sisi")
    g.add_argument("--min-stop-pct", type=float, default=_DEFAULTS.min_stop_fraction * 100, help="Jarak stop minimum")

    f = p.add_argument_group("aturan bursa (isi ketiganya, atau biarkan kosong untuk mengambil dari Binance)")
    f.add_argument("--step", help="Kelipatan qty (stepSize)")
    f.add_argument("--min-qty", help="Qty minimum (minQty)")
    f.add_argument("--min-notional", help="Nilai order minimum (notional)")
    f.add_argument("--tick", default="0.01", help="Kelipatan harga (tickSize); hanya dicatat")
    f.add_argument(
        "--filters-file", type=Path, help="File JSON aturan bursa: dibaca bila ada, ditulis bila baru diambil"
    )
    f.add_argument("--market", default="futures", choices=("futures", "spot", "futures_testnet", "spot_testnet"))
    return p


def _resolve_filters(args: argparse.Namespace, fetch: Callable[..., SymbolFilters]) -> tuple[SymbolFilters, str]:
    manual = (args.step, args.min_qty, args.min_notional)
    if all(value is not None for value in manual):
        rules = SymbolFilters(
            symbol=args.symbol,
            tick_size=args.tick,
            step_size=args.step,
            min_qty=args.min_qty,
            min_notional=args.min_notional,
        )
        return rules, "argumen perintah"
    if any(value is not None for value in manual):
        raise ValueError("Isi --step, --min-qty, dan --min-notional sekaligus, atau kosongkan ketiganya.")
    if args.filters_file is not None and args.filters_file.exists():
        stored = load_symbol_filters(args.filters_file)
        if args.symbol in stored:
            return stored[args.symbol], f"file {args.filters_file}"
    rules = fetch(args.symbol, market=args.market)
    if args.filters_file is not None:
        existing = load_symbol_filters(args.filters_file) if args.filters_file.exists() else {}
        existing[args.symbol] = rules
        save_symbol_filters(
            args.filters_file,
            existing,
            source=f"Binance exchangeInfo ({args.market})",
            fetched_at=datetime.now(UTC).isoformat(timespec="seconds"),
        )
    return rules, f"Binance exchangeInfo ({args.market})"


def main(
    argv: Sequence[str] | None = None,
    *,
    out: Callable[[str], None] = print,
    fetch: Callable[..., SymbolFilters] = fetch_symbol_filters,
    now_ms: int | None = None,
) -> int:
    """Jalankan perintah. `fetch` dan `now_ms` diganti di tes supaya tidak memakai jaringan dan jam."""
    args = build_parser().parse_args(argv)
    args.symbol = args.symbol.upper()
    try:
        config = RiskConfig(
            risk_per_trade=args.risk_pct / 100,
            daily_loss_limit=args.daily_loss_pct / 100,
            max_drawdown=args.max_dd_pct / 100,
            max_leverage=args.max_leverage,
            fee_rate=args.fee_pct / 100,
            slippage_rate=args.slippage_pct / 100,
            min_stop_fraction=args.min_stop_pct / 100,
        )
        if args.stop is None and args.atr is None:
            raise ValueError("Isi --stop atau --atr.")
        stop = args.stop if args.stop is not None else atr_stop_price(args.side, args.entry, args.atr, args.atr_mult)
        distance = stop_fraction(args.entry, stop)
        rules, origin = _resolve_filters(args, fetch)
    except DataSourceError as exc:
        out(f"GAGAL mengambil aturan bursa: {exc}")
        out("Isi manual dengan --step, --min-qty, --min-notional, atau jalankan di mesin yang bisa mengakses Binance.")
        return 2
    except (ValueError, KeyError) as exc:
        out(f"GAGAL: {exc}")
        return 2

    time_ms = now_ms if now_ms is not None else int(datetime.now(UTC).timestamp() * 1000)
    engine = RiskEngine(config, {args.symbol: rules})
    account = AccountState(time_ms=time_ms, equity=args.equity)
    intent = OrderIntent(time_ms=time_ms, symbol=args.symbol, side=args.side, entry_price=args.entry, stop_price=stop)
    decision = engine.evaluate(intent, account)

    out(f"Rencana : {args.side} {args.symbol}, masuk {args.entry:,.2f}, stop {stop:,.2f} ({distance:.2%} dari harga)")
    out(f"Akun    : ekuitas {args.equity:,.2f}, risiko per trade {config.risk_per_trade:.2%}")
    out(
        f"Bursa   : step {rules.step_size}, min qty {rules.min_qty}, min notional {rules.min_notional} "
        f"(sumber: {origin})"
    )
    if not decision.approved:
        out("DITOLAK")
        for code, message in zip(decision.reasons, decision.messages, strict=True):
            out(f"  {code}: {message}")
        return 1
    share = cost_share(args.side, args.entry, stop, fee_rate=config.fee_rate, slippage_rate=config.slippage_rate)
    out(f"DISETUJUI: qty {decision.qty_text}, nilai order {decision.notional:,.2f}")
    out(f"  Leverage sesudah order : {decision.leverage_after:.2f}x (batas {config.max_leverage:g}x)")
    out(
        f"  Rugi bila stop kena    : {decision.risk_amount:,.2f} ({decision.risk_fraction:.2%} ekuitas), "
        f"{share:.0%} di antaranya biaya dan slippage"
    )
    out(f"  Pembatas ukuran        : {decision.bound_by}")
    return 0


def describe(decision: Any) -> str:
    """Satu baris ringkas sebuah keputusan, untuk log."""
    if decision.approved:
        return f"DISETUJUI {decision.side} {decision.symbol} qty {decision.qty_text} ({decision.bound_by})"
    return f"DITOLAK {decision.side} {decision.symbol}: {', '.join(decision.reasons)}"


__all__ = ["build_parser", "describe", "main"]
