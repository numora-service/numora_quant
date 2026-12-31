"""Live engine: menjalankan satu strategi candle demi candle, dengan aturan yang sama dengan mesin backtest.

Bedanya dengan backtest: di sini candle datang satu per satu (dari replay file, atau dari WebSocket), dan engine
tidak pernah melihat candle yang belum datang. Urutan kerja untuk tiap candle dasar yang sudah tutup:

1. Keputusan yang diambil saat candle strategi sebelumnya tutup dieksekusi di harga BUKA candle ini.
2. Stop dan take profit diperiksa terhadap high dan low candle ini. Stop didahulukan.
3. Ekuitas dinilai di harga tutup dan dilaporkan ke risk engine.
4. Candle ini digabung ke timeframe strategi. Bila candle strategi lengkap, sinyal dihitung dan disimpan sebagai
   keputusan untuk candle berikutnya.

Langkah 1 hanya butuh harga buka, dan harga buka sudah pasti begitu candle mulai. Karena itu sesi live boleh
memanggil `on_open` saat candle baru mulai: keputusan dieksekusi saat itu juga, di harga yang sama, tanpa menunggu
candle itu tutup. `on_bar` untuk candle yang sama lalu hanya mengerjakan langkah 2 sampai 4. Hasil akun paper
sama persis dengan memanggil `on_bar` saja; yang berubah hanya KAPAN kejadiannya keluar.

Semua order lewat `RiskEngine.evaluate`. Order hanya masuk ke akun paper (`PaperBroker`); tidak ada yang dikirim
ke bursa. Engine ini murni: tidak membuka koneksi dan tidak menulis file. Penyimpanan ada di `journal.py`.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .._1_data_n_research.features.incremental.bar import Bar
from .._2_strategy.risk import AccountState, OrderIntent, Position, RiskConfig, RiskEngine, SymbolFilters
from .._2_strategy.strategies.base import StrategySpec
from .._3_backtest_n_optimizing.engine import EXIT_END, EXIT_SIGNAL, EXIT_TIME, TRADE_COLUMNS, BacktestResult
from .aggregator import MINUTE_MS, BarAggregator
from .paper import PaperBroker

STATE_VERSION = 1
HISTORY_COLUMNS = ("open_time", "open", "high", "low", "close", "volume", "taker_buy_base")

EVENT_BAR = "bar"
EVENT_SIGNAL = "signal"
EVENT_ENTRY = "entry"
EVENT_EXIT = "exit"
EVENT_REJECTED = "order_rejected"
EVENT_KILL = "kill_switch"
EVENT_OPEN_MISMATCH = "open_mismatch"


class EngineGapError(RuntimeError):
    """Ada candle dasar yang terlewat. Engine berhenti, karena stop dan sinyal tidak bisa dipercaya lagi."""


class EngineStateError(ValueError):
    """Keadaan tersimpan tidak cocok dengan engine ini (strategi, simbol, atau timeframe berbeda)."""


@dataclass(frozen=True)
class EngineConfig:
    """Pengaturan live engine.

    Args:
        filters: Aturan ukuran order bursa untuk simbol itu (dari `exchangeInfo`). Wajib.
        symbol: Nama simbol.
        timeframe_minutes: Timeframe strategi dalam menit (angka bebas, kelipatan `base_minutes`).
        base_minutes: Panjang candle yang masuk ke engine, dalam menit. Stop dan take profit diperiksa di
            candle ini, jadi makin kecil makin teliti.
        initial_equity: Saldo awal akun paper (mata uang kuotasi, mis. USDT).
        risk: Aturan risiko, termasuk biaya dan slippage per sisi.
        max_hold_bars: Posisi ditutup setelah dipegang sebanyak ini candle strategi. Kosong = tanpa batas.
        max_history: Berapa candle strategi terakhir yang disimpan untuk menghitung sinyal. Kosong = semua.
        strategy_id: Nama strategi untuk jurnal.
    """

    filters: SymbolFilters
    symbol: str = "BTCUSDT"
    timeframe_minutes: int = 60
    base_minutes: int = 1
    initial_equity: float = 10_000.0
    risk: RiskConfig = field(default_factory=RiskConfig)
    max_hold_bars: int | None = None
    max_history: int | None = 5000
    strategy_id: str = ""

    def __post_init__(self) -> None:
        if not math.isfinite(self.initial_equity) or self.initial_equity <= 0:
            raise ValueError(f"initial_equity harus lebih dari 0, dapat {self.initial_equity!r}")
        if self.max_hold_bars is not None and self.max_hold_bars < 1:
            raise ValueError("max_hold_bars minimal 1")
        if self.max_history is not None and self.max_history < 2:
            raise ValueError("max_history minimal 2")
        BarAggregator(self.timeframe_minutes, self.base_minutes)  # menolak timeframe yang tidak sah

    @property
    def bar_ms(self) -> int:
        """Panjang candle strategi dalam milidetik."""
        return self.timeframe_minutes * MINUTE_MS

    @property
    def base_ms(self) -> int:
        """Panjang candle dasar dalam milidetik."""
        return self.base_minutes * MINUTE_MS


class _History:
    """Candle strategi terakhir dalam array numpy yang bisa tumbuh, supaya membuat DataFrame tetap murah."""

    def __init__(self, limit: int | None) -> None:
        self.limit = limit
        self._capacity = 1024 if limit is None else max(2 * limit, 16)
        self._data = np.empty((self._capacity, len(HISTORY_COLUMNS)), dtype=float)
        self._start = 0
        self._end = 0

    def __len__(self) -> int:
        return self._end - self._start

    def append(self, bar: Bar) -> None:
        if self._end == self._capacity:
            if self.limit is None:
                self._capacity *= 2
                grown = np.empty((self._capacity, len(HISTORY_COLUMNS)), dtype=float)
                grown[: self._end] = self._data[: self._end]
                self._data = grown
            else:
                size = len(self)
                self._data[:size] = self._data[self._start : self._end]
                self._start, self._end = 0, size
        self._data[self._end] = (
            bar.open_time,
            bar.open,
            bar.high,
            bar.low,
            bar.close,
            bar.volume,
            bar.taker_buy_base,
        )
        self._end += 1
        if self.limit is not None and len(self) > self.limit:
            self._start = self._end - self.limit

    def frame(self) -> pd.DataFrame:
        """Tabel candle (salinan) dengan kolom yang sama dengan tabel candle backtest."""
        block = self._data[self._start : self._end]
        columns: dict[str, Any] = {"open_time": block[:, 0].astype("int64")}
        for position, name in enumerate(HISTORY_COLUMNS[1:], start=1):
            columns[name] = block[:, position].copy()
        return pd.DataFrame(columns)

    def last_open_time(self) -> int | None:
        return int(self._data[self._end - 1, 0]) if len(self) else None


def _nan_to_none(value: float) -> float | None:
    return None if isinstance(value, float) and math.isnan(value) else value


def _clean_event(event: dict[str, Any]) -> dict[str, Any]:
    """NaN diganti None supaya kejadian bisa ditulis sebagai JSON yang sah."""
    return {key: _nan_to_none(value) for key, value in event.items()}


class LiveEngine:
    """Satu strategi, satu simbol, satu akun paper.

    Args:
        spec: Strategi terdaftar (fungsi `(candle, parameter) -> tabel sinyal` yang sama dengan backtest).
        params: Parameter strategi yang menimpa bawaan.
        config: Pengaturan engine.
        kill_file: Bila file ini ada, order pembuka posisi ditolak (tombol darurat dari luar proses).

    Sinyal dihitung dengan fungsi strategi yang sama dengan backtest, pada candle strategi yang sudah tutup
    (paling banyak `max_history` terakhir). Baris terakhir tabel sinyal itulah keputusannya.
    """

    def __init__(
        self,
        spec: StrategySpec,
        params: Mapping[str, Any] | None,
        config: EngineConfig,
        *,
        kill_file: str | Path | None = None,
    ) -> None:
        self.spec = spec
        self.params = spec.params(params)
        self.config = config
        needed = spec.history_needed(self.params)
        if config.max_history is not None and config.max_history < needed:
            raise ValueError(
                f"Strategi '{spec.name}' dengan parameter ini butuh paling sedikit {needed} candle riwayat, "
                f"tetapi max_history hanya {config.max_history}. Naikkan max_history atau pakai 0 (semua)."
            )
        self.aggregator = BarAggregator(config.timeframe_minutes, config.base_minutes)
        self.broker = PaperBroker(config.initial_equity, config.risk.fee_rate, config.risk.slippage_rate)
        self.risk = RiskEngine(config.risk, {config.symbol: config.filters}, kill_file=kill_file)
        self.trades: list[dict[str, Any]] = []
        self.equity_curve: list[tuple[int, float]] = []
        self.rejections: Counter[str] = Counter()
        self.entry_signals = 0
        self.ignored_in_position = 0
        self.duplicates = 0
        self.warmup_bars = 0
        self.live_bars = 0
        self._history = _History(config.max_history)
        self._pending: dict[str, Any] | None = None
        self._bar_index = 0  # nomor candle strategi yang sedang berjalan
        self._last_base_time: int | None = None
        self._start_ms: int | None = None
        self._last_equity = float(config.initial_equity)
        self._kill_seen = False
        self._kill_time_ms: int | None = None
        self._finished = False
        self._open_seen: tuple[int, float] | None = None  # (waktu buka, harga buka) yang dipakai `on_open`

    # ------------------------------------------------------------------ masukan
    def _check_order(self, bar: Bar) -> bool:
        """True = candle baru yang bersambung. False = candle lama (diabaikan). Lubang = error."""
        last = self._last_base_time
        if last is None:
            return True
        if bar.open_time <= last:
            self.duplicates += 1
            return False
        expected = last + self.config.base_ms
        if bar.open_time != expected:
            missing = (bar.open_time - expected) // self.config.base_ms
            raise EngineGapError(
                f"Candle dasar terlewat: menunggu waktu buka {expected}, dapat {bar.open_time} "
                f"(sekitar {missing} candle hilang). Engine berhenti."
            )
        return True

    @staticmethod
    def _check_prices(bar: Bar) -> None:
        prices = (bar.open, bar.high, bar.low, bar.close)
        if not all(math.isfinite(p) and p > 0 for p in prices):
            raise ValueError(f"Candle {bar.open_time} memuat harga kosong, nol, atau negatif.")
        if bar.high < max(bar.open, bar.close) or bar.low > min(bar.open, bar.close):
            raise ValueError(f"Candle {bar.open_time} tidak konsisten: high atau low di dalam badan candle.")

    def warmup(self, bars: Iterable[Bar]) -> int:
        """Isi riwayat candle tanpa trading. Dipanggil sebelum candle live pertama.

        Sinyal dari candle pemanasan terakhir TIDAK dieksekusi, karena saat engine mulai sinyal itu sudah basi.
        Mengembalikan jumlah candle strategi yang masuk riwayat.
        """
        if self._start_ms is not None:
            raise RuntimeError("warmup hanya boleh dipanggil sebelum candle live pertama.")
        added = 0
        for bar in bars:
            if not self._check_order(bar):
                continue
            self._check_prices(bar)
            self._last_base_time = bar.open_time
            done = self.aggregator.push(bar)
            if done is not None:
                self._history.append(done)
                self._bar_index += 1
                added += 1
        self.warmup_bars += added
        return added

    def on_open(self, open_time: int, open_price: float) -> list[dict[str, Any]]:
        """Candle dasar baru saja mulai: eksekusi keputusan yang menunggu di harga bukanya, sekarang juga.

        Ini langkah 1 dari `on_bar`, dimajukan dari saat candle tutup ke saat candle mulai. Harga yang dipakai
        sama (harga buka), jadi hasil akun paper tidak berubah; kejadiannya saja yang keluar lebih awal, sehingga
        order ke bursa tidak lagi telat satu candle dasar. Tidak ada angka lain dari candle itu yang dibaca.

        Diabaikan (daftar kosong) bila tidak ada keputusan yang menunggu, atau bila `open_time` bukan candle
        tepat sesudah candle terakhir yang diproses. `on_bar` untuk candle yang sama tetap wajib dipanggil saat
        candle itu tutup.

        Args:
            open_time: Waktu buka candle dasar yang baru mulai (milidetik UTC).
            open_price: Harga bukanya.
        """
        if self._finished:
            raise RuntimeError("Engine sudah ditutup dengan final=True.")
        last = self._last_base_time
        if self._pending is None or last is None or open_time != last + self.config.base_ms:
            return []
        if not (math.isfinite(open_price) and open_price > 0):
            raise ValueError(f"Harga buka candle {open_time} kosong, nol, atau negatif.")
        if self._start_ms is None:
            self._start_ms = open_time
        events: list[dict[str, Any]] = []
        self._execute_pending(open_time, float(open_price), events)
        self._open_seen = (open_time, float(open_price))
        return events

    def _execute_pending(self, t_open: int, open_price: float, events: list[dict[str, Any]]) -> None:
        """Langkah 1: eksekusi keputusan candle strategi sebelumnya di harga buka candle dasar ini."""
        pending, self._pending = self._pending, None
        if pending is None:
            return
        config = self.config
        held = self.broker.position
        if held is not None:
            wants_exit = pending["exit_long"] if held.side == 1 else pending["exit_short"]
            if wants_exit:
                self._close(t_open, open_price, EXIT_SIGNAL, events)
            elif config.max_hold_bars is not None and self._bar_index - held.entry_index >= config.max_hold_bars:
                self._close(t_open, open_price, EXIT_TIME, events)
        if pending["side"] != 0:
            if self.broker.position is not None:
                self.ignored_in_position += 1
            else:
                self._enter(pending, t_open, open_price, events)

    def on_bar(self, bar: Bar, *, final: bool = False) -> list[dict[str, Any]]:
        """Proses satu candle dasar yang sudah tutup. Mengembalikan daftar kejadian (untuk jurnal).

        Args:
            bar: Candle dasar. Candle yang sudah pernah diproses diabaikan; candle yang melompat memicu
                `EngineGapError`.
            final: True = ini candle terakhir; posisi yang masih terbuka ditutup di harga tutupnya.
        """
        if self._finished:
            raise RuntimeError("Engine sudah ditutup dengan final=True.")
        if not self._check_order(bar):
            return []
        self._check_prices(bar)
        events: list[dict[str, Any]] = []
        config = self.config
        t_open = bar.open_time
        t_close = t_open + config.base_ms - 1
        if self._start_ms is None:
            self._start_ms = t_open

        # 1. Eksekusi keputusan candle strategi sebelumnya di harga buka candle ini. Bila `on_open` sudah
        #    mengerjakannya saat candle ini mulai, tidak ada lagi yang menunggu dan langkah ini kosong.
        seen, self._open_seen = self._open_seen, None
        if seen is not None and seen[0] == t_open and seen[1] != bar.open:
            # Tidak diharapkan: harga buka candle tidak berubah setelah candle mulai. Dicatat, tidak dikoreksi,
            # karena harga yang dipakai `on_open` adalah harga yang benar-benar terlihat saat eksekusi.
            events.append(
                {
                    "type": EVENT_OPEN_MISMATCH,
                    "time_ms": t_open,
                    "open_used": seen[1],
                    "open_final": bar.open,
                }
            )
        self._execute_pending(t_open, bar.open, events)

        # 2. Stop dan take profit di dalam candle ini. Stop didahulukan.
        hit = self.broker.protective_exit(bar)
        if hit is not None:
            self._close(t_close, hit[0], hit[1], events)

        # 3. Tutup candle: posisi terakhir ditutup bila ini candle penutup, lalu ekuitas dinilai dan diamati.
        if final and self.broker.position is not None:
            self._close(t_close, bar.close, EXIT_END, events)
        equity = self.broker.equity(bar.close)
        self.risk.observe(AccountState(t_close, equity))
        self._last_equity = equity
        self._last_base_time = t_open
        if self.risk.kill_active and not self._kill_seen:
            self._kill_seen = True
            status = self.risk.status()
            self._kill_time_ms = self.risk.state.kill_time_ms if self.risk.state.kill_active else t_close
            events.append(
                {
                    "type": EVENT_KILL,
                    "time_ms": t_close,
                    "reason": status.kill_reason,
                    "detail": status.kill_detail,
                }
            )
        elif self._kill_seen and not self.risk.kill_active:
            self._kill_seen = False
            self._kill_time_ms = None

        # 4. Gabung ke timeframe strategi; bila lengkap, hitung sinyal untuk candle berikutnya.
        done = self.aggregator.push(bar)
        if done is not None:
            self._history.append(done)
            self._bar_index += 1
            self.live_bars += 1
            self.equity_curve.append((t_close, equity))
            events.append(
                {
                    "type": EVENT_BAR,
                    "time_ms": t_close,
                    "open_time": done.open_time,
                    "open": done.open,
                    "high": done.high,
                    "low": done.low,
                    "close": done.close,
                    "volume": done.volume,
                    "taker_buy_base": _nan_to_none(done.taker_buy_base),
                    "equity": equity,
                }
            )
            self._pending = self._decide(done)
            decided = self._pending
            if decided["side"] != 0 or decided["exit_long"] or decided["exit_short"]:
                events.append(_clean_event({"type": EVENT_SIGNAL, "time_ms": t_close, **decided}))
        elif final:
            self.equity_curve.append((t_close, equity))
        if final:
            self._finished = True
            self._pending = None
        return events

    # ------------------------------------------------------------------ keputusan dan order
    def _decide(self, bar: Bar) -> dict[str, Any]:
        """Hitung sinyal pada riwayat candle strategi dan ambil baris terakhirnya."""
        frame = self._history.frame()
        signals = self.spec.signals(frame, self.params)
        last = len(frame) - 1
        return {
            "side": int(signals["side"].iloc[last]),
            "stop": float(signals["stop"].iloc[last]),
            "take_profit": float(signals["take_profit"].iloc[last]),
            "exit_long": bool(signals["exit_long"].iloc[last]),
            "exit_short": bool(signals["exit_short"].iloc[last]),
            "signal_time": bar.open_time + self.config.bar_ms,
        }

    def _enter(self, pending: Mapping[str, Any], t_open: int, open_price: float, events: list[dict[str, Any]]) -> None:
        config = self.config
        self.entry_signals += 1
        side = int(pending["side"])
        intent = OrderIntent(
            time_ms=t_open,
            symbol=config.symbol,
            side="LONG" if side == 1 else "SHORT",
            entry_price=open_price,
            stop_price=pending["stop"],
            strategy_id=config.strategy_id,
        )
        decision = self.risk.evaluate(intent, AccountState(t_open, self.broker.cash))
        if not (decision.approved and decision.qty > 0):
            reasons = tuple(decision.reasons or ("UNKNOWN",))
            for reason in reasons:
                self.rejections[reason] += 1
            events.append(
                {
                    "type": EVENT_REJECTED,
                    "time_ms": t_open,
                    "side": intent.side,
                    "price": open_price,
                    "stop": pending["stop"],
                    "reasons": list(reasons),
                }
            )
            return
        opened = self.broker.open(
            side=side,
            qty=decision.qty,
            ref_price=open_price,
            time_ms=t_open,
            base_time=t_open,
            bar_index=self._bar_index,
            signal_time=int(pending["signal_time"]),
            stop=float(pending["stop"]),
            take_profit=float(pending["take_profit"]),
            risk_amount=decision.risk_amount,
            bound_by=decision.bound_by,
        )
        self.risk.record_entry(t_open)
        events.append(
            _clean_event(
                {
                    "type": EVENT_ENTRY,
                    "time_ms": t_open,
                    "side": intent.side,
                    "qty": opened.qty,
                    "ref_price": opened.entry_ref,
                    "fill_price": opened.entry_price,
                    "stop": opened.stop,
                    "take_profit": opened.take_profit,
                    "fee": opened.fee_in,
                    "risk_amount": opened.risk_amount,
                    "bound_by": opened.bound_by,
                    "signal_time": opened.signal_time,
                }
            )
        )

    def _close(self, time_ms: int, ref: float, reason: str, events: list[dict[str, Any]]) -> None:
        """Tutup posisi lewat risk engine (order pengurang posisi) lalu catat hasilnya."""
        held = self.broker.position
        assert held is not None
        config = self.config
        account = AccountState(
            time_ms,
            self.broker.equity(ref),
            (Position(config.symbol, held.side * held.qty, held.entry_price, mark_price=ref),),
        )
        intent = OrderIntent(
            time_ms=time_ms,
            symbol=config.symbol,
            side="SHORT" if held.side == 1 else "LONG",
            entry_price=ref,
            reduce_only=True,
            strategy_id=config.strategy_id,
        )
        decision = self.risk.evaluate(intent, account)
        if not decision.approved:  # tidak boleh terjadi: order pengurang posisi selalu diizinkan
            raise RuntimeError(f"Order penutup posisi ditolak risk engine: {decision.reasons}")
        trade = self.broker.close(ref_price=ref, time_ms=time_ms, reason=reason, bar_index=self._bar_index)
        self.risk.record_exit(time_ms, trade["net_pnl"])
        self.trades.append(trade)
        events.append(_clean_event({"type": EVENT_EXIT, "time_ms": time_ms, **trade}))

    # ------------------------------------------------------------------ keluaran
    @property
    def last_base_time(self) -> int | None:
        """Waktu buka candle dasar terakhir yang sudah diproses (termasuk pemanasan)."""
        return self._last_base_time

    @property
    def history_length(self) -> int:
        """Jumlah candle strategi di riwayat."""
        return len(self._history)

    def history(self) -> pd.DataFrame:
        """Salinan riwayat candle strategi yang dipakai menghitung sinyal."""
        return self._history.frame()

    def result(self) -> BacktestResult:
        """Hasil sejauh ini dalam bentuk yang sama dengan hasil backtest, supaya bisa diringkas alat yang sama."""
        config = self.config
        start = self._start_ms if self._start_ms is not None else 0
        last = self._last_base_time if self._start_ms is not None else None
        return BacktestResult(
            trades=pd.DataFrame(self.trades, columns=list(TRADE_COLUMNS)),
            equity=pd.DataFrame(
                {
                    "time_ms": pd.Series([t for t, _ in self.equity_curve], dtype="int64"),
                    "equity": pd.Series([e for _, e in self.equity_curve], dtype=float),
                }
            ),
            rejections=dict(self.rejections),
            entry_signals=self.entry_signals,
            ignored_in_position=self.ignored_in_position,
            kill_switch_ms=self._kill_time_ms if self._kill_seen else None,
            initial_equity=float(config.initial_equity),
            final_equity=self._last_equity,
            start_ms=start,
            end_ms=start if last is None else last + config.base_ms,
            bar_ms=config.bar_ms,
            n_bars=self.live_bars,
            fee_rate=config.risk.fee_rate,
            slippage_rate=config.risk.slippage_rate,
        )

    def status(self) -> dict[str, Any]:
        """Ringkasan keadaan saat ini untuk layar atau jurnal."""
        held = self.broker.position
        position = None
        if held is not None:
            position = {
                "side": "LONG" if held.side == 1 else "SHORT",
                "qty": held.qty,
                "entry_price": held.entry_price,
                "stop": held.stop,
                "take_profit": _nan_to_none(held.take_profit),
                "entry_time": held.entry_time,
            }
        return {
            "strategy": self.spec.name,
            "symbol": self.config.symbol,
            "timeframe_minutes": self.config.timeframe_minutes,
            "last_base_time": self._last_base_time,
            "equity": self._last_equity,
            "cash": self.broker.cash,
            "position": position,
            "n_trades": len(self.trades),
            "live_bars": self.live_bars,
            "history_bars": len(self._history),
            "entry_signals": self.entry_signals,
            "rejections": dict(self.rejections),
            "duplicates": self.duplicates,
            "pending_signal": self._pending is not None and self._pending["side"] != 0,
            "risk": self.risk.status().to_dict(),
        }

    # ------------------------------------------------------------------ simpan dan muat
    def _identity(self) -> dict[str, Any]:
        config = self.config
        return {
            "strategy": self.spec.name,
            "params": dict(self.params),
            "symbol": config.symbol,
            "timeframe_minutes": config.timeframe_minutes,
            "base_minutes": config.base_minutes,
            "max_hold_bars": config.max_hold_bars,
            "initial_equity": config.initial_equity,
            "fee_rate": config.risk.fee_rate,
            "slippage_rate": config.risk.slippage_rate,
        }

    def state_dict(self) -> dict[str, Any]:
        """Keadaan kecil yang cukup untuk melanjutkan, sebagai JSON. Riwayat candle, trade, dan kurva ekuitas
        TIDAK ikut (disimpan terpisah sebagai file yang hanya ditambah)."""
        pending = None if self._pending is None else _clean_event(dict(self._pending))
        return {
            "version": STATE_VERSION,
            "identity": self._identity(),
            "broker": self.broker.state_dict(),
            "risk": self.risk.state_dict(),
            "aggregator": self.aggregator.state_dict(),
            "pending": pending,
            "bar_index": self._bar_index,
            "last_base_time": self._last_base_time,
            "start_ms": self._start_ms,
            "last_equity": self._last_equity,
            "kill_seen": self._kill_seen,
            "kill_time_ms": self._kill_time_ms,
            "finished": self._finished,
            "open_seen": None if self._open_seen is None else list(self._open_seen),
            "counters": {
                "entry_signals": self.entry_signals,
                "ignored_in_position": self.ignored_in_position,
                "duplicates": self.duplicates,
                "warmup_bars": self.warmup_bars,
                "live_bars": self.live_bars,
                "n_trades": len(self.trades),
                "rejections": dict(self.rejections),
            },
        }

    def load_state_dict(
        self,
        payload: Mapping[str, Any],
        *,
        history: Iterable[Bar] = (),
        trades: Sequence[Mapping[str, Any]] = (),
        equity: Sequence[tuple[int, float]] = (),
    ) -> None:
        """Pulihkan keadaan dari `state_dict` ditambah riwayat candle strategi, trade, dan kurva ekuitas.

        Keadaan yang dibuat untuk strategi, parameter, simbol, atau timeframe lain ditolak.
        """
        if payload.get("version") != STATE_VERSION:
            raise EngineStateError(f"Versi keadaan engine {payload.get('version')} tidak didukung.")
        if payload.get("identity") != self._identity():
            raise EngineStateError(
                "Keadaan tersimpan dibuat dengan strategi, parameter, simbol, timeframe, saldo awal, atau biaya yang "
                f"berbeda: {payload.get('identity')} vs {self._identity()}"
            )
        counters = payload["counters"]
        if len(trades) != int(counters["n_trades"]):
            raise EngineStateError(
                f"Jumlah trade tersimpan ({len(trades)}) tidak cocok dengan keadaan engine ({counters['n_trades']})."
            )
        self.broker.load_state_dict(payload["broker"])
        self.risk.load_state_dict(payload["risk"])
        self.aggregator.load_state_dict(payload["aggregator"])
        pending = payload.get("pending")
        if pending is not None:
            pending = dict(pending)
            for name in ("stop", "take_profit"):
                if pending.get(name) is None:
                    pending[name] = math.nan
        self._pending = pending
        self._bar_index = int(payload["bar_index"])
        self._last_base_time = payload["last_base_time"]
        self._start_ms = payload["start_ms"]
        self._last_equity = float(payload["last_equity"])
        self._kill_seen = bool(payload["kill_seen"])
        self._kill_time_ms = payload["kill_time_ms"]
        self._finished = bool(payload["finished"])
        seen = payload.get("open_seen")  # tidak ada di keadaan yang disimpan versi lama
        self._open_seen = None if seen is None else (int(seen[0]), float(seen[1]))
        self.entry_signals = int(counters["entry_signals"])
        self.ignored_in_position = int(counters["ignored_in_position"])
        self.duplicates = int(counters["duplicates"])
        self.warmup_bars = int(counters["warmup_bars"])
        self.live_bars = int(counters["live_bars"])
        self.rejections = Counter({str(k): int(v) for k, v in counters["rejections"].items()})
        self._history = _History(self.config.max_history)
        for bar in history:
            self._history.append(bar)
        self.trades = [{**trade} for trade in trades]
        for trade in self.trades:
            for name in ("take_profit", "r_multiple"):
                if trade.get(name) is None:
                    trade[name] = math.nan
        self.equity_curve = [(int(t), float(e)) for t, e in equity]


__all__ = [
    "EVENT_BAR",
    "EVENT_ENTRY",
    "EVENT_EXIT",
    "EVENT_KILL",
    "EVENT_OPEN_MISMATCH",
    "EVENT_REJECTED",
    "EVENT_SIGNAL",
    "EngineConfig",
    "EngineGapError",
    "EngineStateError",
    "LiveEngine",
]
