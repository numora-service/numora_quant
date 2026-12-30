"""Mesin backtest candle demi candle.

Aturan waktunya, supaya tidak ada yang melihat masa depan:

1. Sinyal baris t diputuskan saat candle t tutup.
2. Order dari sinyal itu terisi di harga BUKA candle berikutnya, digeser slippage ke arah yang merugikan.
3. Stop dan take profit diperiksa terhadap high dan low candle. Bila keduanya tersentuh di candle yang sama,
   dianggap stop yang kena lebih dulu (pilihan yang merugikan). Bila harga buka sudah melewati stop, stop
   terisi di harga buka itu, bukan di harga stop.
4. Setiap order, termasuk penutup posisi, lewat `RiskEngine.evaluate` yang sama dengan yang nanti dipakai
   live engine. Biaya dan slippage diambil dari `RiskConfig`, jadi angkanya satu sumber.

Yang tidak dimodelkan: pengisian sebagian, antrean order limit, dan likuidasi.
Funding historis memakai waktu dan tarif asli, tetapi harga nominalnya pendekatan dari candle.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from .._2_strategy.risk import AccountState, OrderIntent, Position, RiskConfig, RiskEngine, SymbolFilters
from .._2_strategy.strategies.base import validate_signals
from .bars import BarError, infer_bar_ms
from .holdout import PROJECT_HOLDOUT, HoldoutPermit, HoldoutPolicy, check_range

FUNDING_INTERVAL_MS = 8 * 3_600_000

EXIT_STOP = "STOP"
EXIT_STOP_GAP = "STOP_GAP"
EXIT_TAKE_PROFIT = "TAKE_PROFIT"
EXIT_SIGNAL = "SIGNAL"
EXIT_TIME = "TIME"
EXIT_END = "END"

TRADE_COLUMNS = (
    "signal_time",
    "entry_time",
    "exit_time",
    "side",
    "qty",
    "entry_ref",
    "entry_price",
    "exit_ref",
    "exit_price",
    "stop",
    "take_profit",
    "exit_reason",
    "bars_held",
    "gross_pnl",
    "slippage_cost",
    "fees",
    "funding",
    "net_pnl",
    "equity_before",
    "return_pct",
    "risk_amount",
    "r_multiple",
    "bound_by",
)


@dataclass(frozen=True)
class BacktestConfig:
    """Pengaturan satu backtest.

    Args:
        filters: Aturan ukuran order bursa untuk simbol itu (dari `exchangeInfo`). Wajib.
        symbol: Nama simbol.
        initial_equity: Ekuitas awal (mata uang kuotasi, mis. USDT).
        risk: Aturan risiko, termasuk biaya dan slippage per sisi.
        bar_ms: Panjang satu candle (milidetik). Kosong = ditebak dari selisih waktu buka terkecil.
        max_hold_bars: Posisi ditutup di harga buka setelah dipegang sebanyak ini candle. Kosong = tanpa batas.
        funding_rate_8h: Tarif funding tetap per 8 jam (0,0001 = 0,01%). Positif = LONG membayar. Bawaan 0:
            funding TIDAK dihitung bila tidak ada riwayat.
        close_at_end: Posisi yang masih terbuka di candle terakhir ditutup di harga tutupnya, dengan biaya.
        holdout: Rentang holdout yang dijaga.
        permit: Izin memakai holdout dari `TestTracker.open_holdout`.
        strategy_id: Nama strategi untuk jurnal.
        funding_events: Pasangan (ms UTC, tarif desimal) terurut, menggantikan tarif tetap.
            Hanya kejadian pada (masuk, keluar] yang dihitung, sebelum order pada waktu yang sama.
        funding_sha256: Sidik berkas sumber dari read_funding, untuk reproduksi. Kosong bila deret dibuat sendiri.
    """

    filters: SymbolFilters
    symbol: str = "BTCUSDT"
    initial_equity: float = 10_000.0
    risk: RiskConfig = field(default_factory=RiskConfig)
    bar_ms: int | None = None
    max_hold_bars: int | None = None
    funding_rate_8h: float = 0.0
    close_at_end: bool = True
    holdout: HoldoutPolicy | None = PROJECT_HOLDOUT
    permit: HoldoutPermit | None = None
    strategy_id: str = ""
    funding_events: tuple[tuple[int, float], ...] | None = None
    funding_sha256: str | None = None

    def __post_init__(self) -> None:
        if not math.isfinite(self.initial_equity) or self.initial_equity <= 0:
            raise ValueError(f"initial_equity harus lebih dari 0, dapat {self.initial_equity!r}")
        if self.max_hold_bars is not None and self.max_hold_bars < 1:
            raise ValueError("max_hold_bars minimal 1")
        if self.bar_ms is not None and self.bar_ms <= 0:
            raise ValueError("bar_ms harus lebih dari 0")
        if not math.isfinite(self.funding_rate_8h):
            raise ValueError("funding_rate_8h harus angka")
        previous = -1
        for stamp, rate in self.funding_events or ():
            if not isinstance(stamp, int) or stamp <= previous or not math.isfinite(rate):
                raise ValueError("Waktu funding harus naik dalam ms tanpa ganda dan tarif harus terhingga.")
            previous = stamp


@dataclass
class BacktestResult:
    """Hasil satu backtest.

    Attributes:
        trades: Satu baris per trade yang sudah tertutup (kolom di `TRADE_COLUMNS`). Waktu dalam milidetik UTC.
        equity: Ekuitas di tiap tutup candle: kolom `time_ms` dan `equity`.
        rejections: Berapa kali sinyal masuk ditolak risk engine, per kode alasan.
        entry_signals: Jumlah sinyal masuk yang sampai ke risk engine.
        ignored_in_position: Sinyal masuk yang diabaikan karena masih ada posisi.
        kill_switch_ms: Waktu kill switch aktif; kosong bila tidak pernah.
        touches_holdout: True bila rentang datanya menyentuh holdout (dengan izin).
    """

    trades: pd.DataFrame
    equity: pd.DataFrame
    rejections: dict[str, int]
    entry_signals: int
    ignored_in_position: int
    kill_switch_ms: int | None
    initial_equity: float
    final_equity: float
    start_ms: int
    end_ms: int
    bar_ms: int
    n_bars: int
    fee_rate: float
    slippage_rate: float
    touches_holdout: bool = False

    @property
    def n_trades(self) -> int:
        """Jumlah trade tertutup."""
        return len(self.trades)

    @classmethod
    def empty(cls, config: BacktestConfig, start_ms: int, end_ms: int, bar_ms: int) -> BacktestResult:
        """Hasil kosong (tidak ada candle yang dijalankan dan tidak ada trade)."""
        return cls(
            trades=pd.DataFrame(columns=list(TRADE_COLUMNS)),
            equity=pd.DataFrame({"time_ms": pd.Series(dtype="int64"), "equity": pd.Series(dtype=float)}),
            rejections={},
            entry_signals=0,
            ignored_in_position=0,
            kill_switch_ms=None,
            initial_equity=float(config.initial_equity),
            final_equity=float(config.initial_equity),
            start_ms=start_ms,
            end_ms=end_ms,
            bar_ms=bar_ms,
            n_bars=0,
            fee_rate=config.risk.fee_rate,
            slippage_rate=config.risk.slippage_rate,
        )


@dataclass
class _Open:
    side: int
    qty: float
    entry_ref: float
    entry_price: float
    stop: float
    take_profit: float
    entry_index: int
    entry_time: int
    signal_time: int
    fee_in: float
    equity_before: float
    risk_amount: float
    bound_by: str
    funding: float = 0.0


def _funding_events(after_ms: int, until_ms: int) -> int:
    """Jumlah waktu funding (kelipatan 8 jam UTC) pada selang `(after_ms, until_ms]`."""
    return until_ms // FUNDING_INTERVAL_MS - after_ms // FUNDING_INTERVAL_MS


def run_backtest(bars: pd.DataFrame, signals: pd.DataFrame, config: BacktestConfig) -> BacktestResult:
    """Jalankan satu backtest pada `bars` dengan tabel sinyal `signals` (kontrak di `_2_strategy/strategies`).

    Fungsi ini tidak mencatat ke test tracker; pakai `run_strategy` atau `walk_forward` di `runner.py` untuk
    pengujian sungguhan supaya hitungan pengujian bertambah.
    """
    for column in ("open_time", "open", "high", "low", "close"):
        if column not in bars.columns:
            raise BarError(f"Kolom '{column}' tidak ada di tabel candle.")
    n = len(bars)
    if n == 0:
        raise BarError("Tabel candle kosong.")
    sig = validate_signals(signals, bars)
    times = [int(v) for v in bars["open_time"].to_numpy(dtype="int64")]
    if any(b <= a for a, b in zip(times, times[1:], strict=False)):
        raise BarError("Waktu buka candle harus naik dan tidak boleh ganda.")
    bar_ms = config.bar_ms if config.bar_ms is not None else infer_bar_ms(bars)
    if n > 1 and bar_ms > min(b - a for a, b in zip(times, times[1:], strict=False)):
        raise BarError("bar_ms lebih panjang dari jarak antar candle: candle akan saling tumpang tindih.")
    touches = check_range(times[0], times[-1] + bar_ms, config.holdout, config.permit)

    opens = bars["open"].to_numpy(dtype=float).tolist()
    highs = bars["high"].to_numpy(dtype=float).tolist()
    lows = bars["low"].to_numpy(dtype=float).tolist()
    closes = bars["close"].to_numpy(dtype=float).tolist()
    sides = sig["side"].to_numpy().tolist()
    stops = sig["stop"].to_numpy(dtype=float).tolist()
    targets = sig["take_profit"].to_numpy(dtype=float).tolist()
    exit_long = sig["exit_long"].to_numpy().tolist()
    exit_short = sig["exit_short"].to_numpy().tolist()

    symbol = config.symbol
    risk = RiskEngine(config.risk, {symbol: config.filters})
    fee_rate, slip = config.risk.fee_rate, config.risk.slippage_rate
    cash = float(config.initial_equity)  # ekuitas terealisasi; biaya masuk dan funding langsung dipotong
    pos: _Open | None = None
    trades: list[dict[str, Any]] = []
    equity_curve: list[float] = []
    rejections: Counter[str] = Counter()
    entry_signals = 0
    ignored = 0
    history = config.funding_events
    cursor = 0

    def settle(until: int, price: float) -> None:
        """Proses sekali tiap kejadian sampai batas inklusif, tanpa memakai harga setelah kejadian."""
        nonlocal cursor, cash
        assert history is not None
        while cursor < len(history) and history[cursor][0] <= until:
            if pos is not None:
                paid = pos.side * pos.qty * price * history[cursor][1]
                pos.funding += paid
                cash -= paid
            cursor += 1

    def close_position(i: int, time_ms: int, ref: float, reason: str) -> None:
        nonlocal cash, pos
        assert pos is not None
        held = pos
        mark_equity = cash + held.qty * held.side * (ref - held.entry_price)
        account = AccountState(
            time_ms, mark_equity, (Position(symbol, held.side * held.qty, held.entry_price, mark_price=ref),)
        )
        intent = OrderIntent(
            time_ms=time_ms,
            symbol=symbol,
            side="SHORT" if held.side == 1 else "LONG",
            entry_price=ref,
            reduce_only=True,
            strategy_id=config.strategy_id,
        )
        decision = risk.evaluate(intent, account)
        if not decision.approved:  # tidak boleh terjadi: order pengurang posisi selalu diizinkan
            raise RuntimeError(f"Order penutup posisi ditolak risk engine: {decision.reasons}")
        fill = ref * (1 - slip) if held.side == 1 else ref * (1 + slip)
        fee_out = fee_rate * fill * held.qty
        cash += held.qty * held.side * (fill - held.entry_price) - fee_out
        gross = held.qty * held.side * (ref - held.entry_ref)
        slippage_cost = held.qty * (abs(held.entry_price - held.entry_ref) + abs(fill - ref))
        fees = held.fee_in + fee_out
        net = gross - slippage_cost - fees - held.funding
        risk.record_exit(time_ms, net)
        trades.append(
            {
                "signal_time": held.signal_time,
                "entry_time": held.entry_time,
                "exit_time": time_ms,
                "side": "LONG" if held.side == 1 else "SHORT",
                "qty": held.qty,
                "entry_ref": held.entry_ref,
                "entry_price": held.entry_price,
                "exit_ref": ref,
                "exit_price": fill,
                "stop": held.stop,
                "take_profit": held.take_profit,
                "exit_reason": reason,
                "bars_held": i - held.entry_index,
                "gross_pnl": gross,
                "slippage_cost": slippage_cost,
                "fees": fees,
                "funding": held.funding,
                "net_pnl": net,
                "equity_before": held.equity_before,
                "return_pct": net / held.equity_before * 100.0,
                "risk_amount": held.risk_amount,
                "r_multiple": net / held.risk_amount if held.risk_amount > 0 else math.nan,
                "bound_by": held.bound_by,
            }
        )
        pos = None

    for i in range(n):
        t_open = times[i]
        t_close = t_open + bar_ms - 1
        price_open = opens[i]

        # Funding untuk posisi yang dibawa dari candle sebelumnya.
        if history is not None:
            if i and t_open > times[i - 1] + bar_ms:
                settle(t_open - 1, closes[i - 1])  # sela tanpa candle: hanya harga tutup lalu yang diketahui
            settle(t_open, price_open)
        elif pos is not None and config.funding_rate_8h != 0.0 and i > 0:
            events = _funding_events(times[i - 1], t_open)
            if events > 0:
                paid = events * config.funding_rate_8h * pos.qty * price_open * pos.side
                pos.funding += paid
                cash -= paid

        # 1. Eksekusi keputusan candle sebelumnya di harga buka candle ini.
        if i > 0:
            j = i - 1
            if pos is not None:
                wants_exit = exit_long[j] if pos.side == 1 else exit_short[j]
                if wants_exit:
                    close_position(i, t_open, price_open, EXIT_SIGNAL)
                elif config.max_hold_bars is not None and i - pos.entry_index >= config.max_hold_bars:
                    close_position(i, t_open, price_open, EXIT_TIME)
            if sides[j] != 0:
                if pos is not None:
                    ignored += 1
                else:
                    entry_signals += 1
                    side = sides[j]
                    intent = OrderIntent(
                        time_ms=t_open,
                        symbol=symbol,
                        side="LONG" if side == 1 else "SHORT",
                        entry_price=price_open,
                        stop_price=stops[j],
                        strategy_id=config.strategy_id,
                    )
                    decision = risk.evaluate(intent, AccountState(t_open, cash))
                    if decision.approved and decision.qty > 0:
                        fill = price_open * (1 + slip) if side == 1 else price_open * (1 - slip)
                        fee_in = fee_rate * fill * decision.qty
                        pos = _Open(
                            side=side,
                            qty=decision.qty,
                            entry_ref=price_open,
                            entry_price=fill,
                            stop=stops[j],
                            take_profit=targets[j],
                            entry_index=i,
                            entry_time=t_open,
                            signal_time=times[j] + bar_ms,
                            fee_in=fee_in,
                            equity_before=cash,
                            risk_amount=decision.risk_amount,
                            bound_by=decision.bound_by,
                        )
                        cash -= fee_in
                        risk.record_entry(t_open)
                    else:
                        for reason in decision.reasons or ("UNKNOWN",):
                            rejections[reason] += 1

        # Stop/target dicatat pada t_close. Bila sudah melewati stop atau target saat buka, posisi efektif
        # keluar saat buka, jadi tidak menanggung funding sesudahnya.
        if history is not None:
            gap_exit = (
                pos is not None
                and i > pos.entry_index
                and (pos.side * (price_open - pos.stop) <= 0 or pos.side * (price_open - pos.take_profit) >= 0)
            )
            if not gap_exit:
                settle(t_close, price_open)

        # 2. Stop dan take profit di dalam candle ini. Stop didahulukan.
        if pos is not None:
            high, low = highs[i], lows[i]
            if pos.side == 1:
                if low <= pos.stop:
                    gapped = price_open <= pos.stop and i > pos.entry_index
                    close_position(
                        i, t_close, price_open if gapped else pos.stop, EXIT_STOP_GAP if gapped else EXIT_STOP
                    )
                elif not math.isnan(pos.take_profit) and high >= pos.take_profit:
                    close_position(i, t_close, pos.take_profit, EXIT_TAKE_PROFIT)
            else:
                if high >= pos.stop:
                    gapped = price_open >= pos.stop and i > pos.entry_index
                    close_position(
                        i, t_close, price_open if gapped else pos.stop, EXIT_STOP_GAP if gapped else EXIT_STOP
                    )
                elif not math.isnan(pos.take_profit) and low <= pos.take_profit:
                    close_position(i, t_close, pos.take_profit, EXIT_TAKE_PROFIT)

        # 3. Tutup candle: posisi terakhir ditutup bila data habis, lalu ekuitas dinilai dan diamati.
        if pos is not None and i == n - 1 and config.close_at_end:
            close_position(i, t_close, closes[i], EXIT_END)
        equity = cash if pos is None else cash + pos.qty * pos.side * (closes[i] - pos.entry_price)
        risk.observe(AccountState(t_close, equity))
        equity_curve.append(equity)

    kill = risk.state.kill_time_ms if risk.state.kill_active else None
    return BacktestResult(
        trades=pd.DataFrame(trades, columns=list(TRADE_COLUMNS)),
        equity=pd.DataFrame({"time_ms": [t + bar_ms - 1 for t in times], "equity": equity_curve}),
        rejections=dict(rejections),
        entry_signals=entry_signals,
        ignored_in_position=ignored,
        kill_switch_ms=kill,
        initial_equity=float(config.initial_equity),
        final_equity=equity_curve[-1],
        start_ms=times[0],
        end_ms=times[-1] + bar_ms,
        bar_ms=bar_ms,
        n_bars=n,
        fee_rate=fee_rate,
        slippage_rate=slip,
        touches_holdout=touches,
    )
