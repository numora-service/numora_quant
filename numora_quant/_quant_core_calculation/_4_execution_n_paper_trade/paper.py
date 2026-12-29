"""Akun paper: posisi dan saldo tiruan dengan aturan pengisian yang sama dengan mesin backtest.

Tidak ada order yang dikirim ke bursa. Setiap pengisian digeser slippage ke arah yang merugikan dan dipotong
biaya, dengan rumus yang sama persis dengan `_3_backtest_n_optimizing/engine.py`, supaya hasil replay dan paper
bisa dibandingkan langsung dengan backtest.

Yang tidak dimodelkan: pengisian sebagian, antrean order limit, likuidasi, dan funding.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any

from .._1_data_n_research.features.incremental.bar import Bar
from .._3_backtest_n_optimizing.engine import EXIT_STOP, EXIT_STOP_GAP, EXIT_TAKE_PROFIT

STATE_VERSION = 1


@dataclass
class PaperPosition:
    """Posisi paper yang sedang terbuka.

    Attributes:
        side: 1 = LONG, -1 = SHORT.
        qty: Jumlah aset dasar (selalu positif).
        entry_ref: Harga acuan saat masuk (harga buka candle), sebelum slippage.
        entry_price: Harga terisi setelah slippage.
        stop, take_profit: Harga stop dan ambil untung (take_profit boleh NaN).
        entry_index: Nomor candle strategi saat masuk.
        entry_time: Waktu masuk (milidetik UTC).
        entry_base_time: Waktu buka candle dasar saat masuk; dipakai aturan "stop terlewati di harga buka".
        signal_time: Waktu sinyal diputuskan (tutup candle strategi).
        fee_in: Biaya masuk yang sudah dipotong dari saldo.
        equity_before: Saldo sebelum masuk.
        risk_amount: Rugi yang direncanakan bila stop kena.
        bound_by: Batas yang menentukan ukuran posisi (dari risk engine).
        funding: Funding yang sudah dibayar (selalu 0 di M6).
    """

    side: int
    qty: float
    entry_ref: float
    entry_price: float
    stop: float
    take_profit: float
    entry_index: int
    entry_time: int
    entry_base_time: int
    signal_time: int
    fee_in: float
    equity_before: float
    risk_amount: float
    bound_by: str
    funding: float = 0.0


class PaperBroker:
    """Saldo dan satu posisi tiruan.

    Args:
        initial_equity: Saldo awal (mata uang kuotasi, mis. USDT).
        fee_rate: Biaya per sisi sebagai pecahan (0.0005 = 0,05%).
        slippage_rate: Slippage per sisi sebagai pecahan.
    """

    def __init__(self, initial_equity: float, fee_rate: float, slippage_rate: float) -> None:
        if not math.isfinite(initial_equity) or initial_equity <= 0:
            raise ValueError(f"initial_equity harus lebih dari 0, dapat {initial_equity!r}")
        self.initial_equity = float(initial_equity)
        self.fee_rate = float(fee_rate)
        self.slippage_rate = float(slippage_rate)
        self.cash = float(initial_equity)  # saldo terealisasi; biaya masuk langsung dipotong
        self.position: PaperPosition | None = None

    def equity(self, mark_price: float) -> float:
        """Saldo ditambah untung rugi posisi terbuka bila dinilai di `mark_price`."""
        pos = self.position
        if pos is None:
            return self.cash
        return self.cash + pos.qty * pos.side * (mark_price - pos.entry_price)

    def open(
        self,
        *,
        side: int,
        qty: float,
        ref_price: float,
        time_ms: int,
        base_time: int,
        bar_index: int,
        signal_time: int,
        stop: float,
        take_profit: float,
        risk_amount: float,
        bound_by: str,
    ) -> PaperPosition:
        """Buka posisi di `ref_price` yang digeser slippage, lalu potong biaya masuk."""
        if self.position is not None:
            raise RuntimeError("Masih ada posisi terbuka; akun paper hanya memegang satu posisi.")
        if side not in (1, -1) or not qty > 0:
            raise ValueError("side harus 1 atau -1 dan qty harus lebih dari 0")
        slip = self.slippage_rate
        fill = ref_price * (1 + slip) if side == 1 else ref_price * (1 - slip)
        fee_in = self.fee_rate * fill * qty
        self.position = PaperPosition(
            side=side,
            qty=qty,
            entry_ref=ref_price,
            entry_price=fill,
            stop=stop,
            take_profit=take_profit,
            entry_index=bar_index,
            entry_time=time_ms,
            entry_base_time=base_time,
            signal_time=signal_time,
            fee_in=fee_in,
            equity_before=self.cash,
            risk_amount=risk_amount,
            bound_by=bound_by,
        )
        self.cash -= fee_in
        return self.position

    def close(self, *, ref_price: float, time_ms: int, reason: str, bar_index: int) -> dict[str, Any]:
        """Tutup seluruh posisi di `ref_price` yang digeser slippage. Mengembalikan satu baris trade."""
        held = self.position
        if held is None:
            raise RuntimeError("Tidak ada posisi untuk ditutup.")
        slip = self.slippage_rate
        fill = ref_price * (1 - slip) if held.side == 1 else ref_price * (1 + slip)
        fee_out = self.fee_rate * fill * held.qty
        self.cash += held.qty * held.side * (fill - held.entry_price) - fee_out
        gross = held.qty * held.side * (ref_price - held.entry_ref)
        slippage_cost = held.qty * (abs(held.entry_price - held.entry_ref) + abs(fill - ref_price))
        fees = held.fee_in + fee_out
        net = gross - slippage_cost - fees - held.funding
        self.position = None
        return {
            "signal_time": held.signal_time,
            "entry_time": held.entry_time,
            "exit_time": time_ms,
            "side": "LONG" if held.side == 1 else "SHORT",
            "qty": held.qty,
            "entry_ref": held.entry_ref,
            "entry_price": held.entry_price,
            "exit_ref": ref_price,
            "exit_price": fill,
            "stop": held.stop,
            "take_profit": held.take_profit,
            "exit_reason": reason,
            "bars_held": bar_index - held.entry_index,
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

    def protective_exit(self, bar: Bar) -> tuple[float, str] | None:
        """Apakah stop atau take profit tersentuh di candle dasar ini. Mengembalikan (harga acuan, alasan).

        Stop didahulukan bila keduanya tersentuh di candle yang sama (pilihan yang merugikan). Bila harga buka
        candle sudah melewati stop (dan ini bukan candle saat masuk), stop terisi di harga buka itu.
        """
        pos = self.position
        if pos is None:
            return None
        after_entry = bar.open_time > pos.entry_base_time
        if pos.side == 1:
            if bar.low <= pos.stop:
                gapped = bar.open <= pos.stop and after_entry
                return (bar.open, EXIT_STOP_GAP) if gapped else (pos.stop, EXIT_STOP)
            if not math.isnan(pos.take_profit) and bar.high >= pos.take_profit:
                return pos.take_profit, EXIT_TAKE_PROFIT
            return None
        if bar.high >= pos.stop:
            gapped = bar.open >= pos.stop and after_entry
            return (bar.open, EXIT_STOP_GAP) if gapped else (pos.stop, EXIT_STOP)
        if not math.isnan(pos.take_profit) and bar.low <= pos.take_profit:
            return pos.take_profit, EXIT_TAKE_PROFIT
        return None

    def state_dict(self) -> dict[str, Any]:
        """Keadaan akun, bisa disimpan sebagai JSON (NaN ditulis sebagai null)."""
        position = None
        if self.position is not None:
            position = asdict(self.position)
            if math.isnan(position["take_profit"]):
                position["take_profit"] = None
        return {
            "version": STATE_VERSION,
            "initial_equity": self.initial_equity,
            "fee_rate": self.fee_rate,
            "slippage_rate": self.slippage_rate,
            "cash": self.cash,
            "position": position,
        }

    def load_state_dict(self, payload: dict[str, Any]) -> None:
        """Pulihkan keadaan dari `state_dict`."""
        if payload.get("version") != STATE_VERSION:
            raise ValueError(f"Versi keadaan akun paper {payload.get('version')} tidak didukung.")
        self.cash = float(payload["cash"])
        saved = payload.get("position")
        if saved is None:
            self.position = None
            return
        fields = dict(saved)
        if fields.get("take_profit") is None:
            fields["take_profit"] = math.nan
        self.position = PaperPosition(**fields)


__all__ = ["PaperBroker", "PaperPosition"]
