"""Hitungan ukuran posisi (M3). Fungsi murni: tanpa keadaan, tanpa jaringan, tanpa order.

Gagasan dasarnya: tentukan dulu berapa uang yang rela hilang bila stop kena, lalu ukuran posisi mengikuti.

    qty = uang yang rela hilang / rugi per 1 unit bila stop kena

Rugi per unit sudah memuat jarak ke stop, biaya masuk dan keluar, serta slippage.
"""

from __future__ import annotations

import math
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

from .models import SIDES, Side


def _check_side(side: str) -> None:
    if side not in SIDES:
        raise ValueError(f"side harus LONG atau SHORT, dapat {side!r}")


def _check_positive(value: float, name: str) -> None:
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} harus angka lebih dari 0, dapat {value!r}")


def atr_stop_price(side: Side, entry_price: float, atr: float, multiplier: float = 2.0) -> float:
    """Harga stop sejauh `multiplier` x ATR dari harga masuk. LONG di bawah, SHORT di atas.

    ATR yang belum terisi (NaN saat pemanasan) ditolak dengan ValueError supaya tidak ada order tanpa stop.
    """
    _check_side(side)
    _check_positive(entry_price, "entry_price")
    _check_positive(atr, "atr")
    _check_positive(multiplier, "multiplier")
    distance = atr * multiplier
    stop = entry_price - distance if side == "LONG" else entry_price + distance
    if stop <= 0:
        raise ValueError("Jarak stop lebih besar dari harga masuk")
    return stop


def stop_fraction(entry_price: float, stop_price: float) -> float:
    """Jarak stop sebagai pecahan harga masuk (0.01 = 1%)."""
    _check_positive(entry_price, "entry_price")
    _check_positive(stop_price, "stop_price")
    return abs(entry_price - stop_price) / entry_price


def loss_per_unit(
    side: Side, entry_price: float, stop_price: float, *, fee_rate: float = 0.0, slippage_rate: float = 0.0
) -> float:
    """Rugi per 1 unit aset dasar bila stop kena, dalam mata uang kuotasi.

    Harga masuk dan keluar digeser ke arah yang merugikan sebesar `slippage_rate`, lalu ditambah biaya
    `fee_rate` di kedua sisi. Stop di sisi yang salah ditolak dengan ValueError.
    """
    _check_side(side)
    _check_positive(entry_price, "entry_price")
    _check_positive(stop_price, "stop_price")
    if fee_rate < 0 or slippage_rate < 0:
        raise ValueError("fee_rate dan slippage_rate tidak boleh negatif")
    if side == "LONG":
        if stop_price >= entry_price:
            raise ValueError("Stop LONG harus di bawah harga masuk")
        fill_in = entry_price * (1 + slippage_rate)
        fill_out = stop_price * (1 - slippage_rate)
        move = fill_in - fill_out
    else:
        if stop_price <= entry_price:
            raise ValueError("Stop SHORT harus di atas harga masuk")
        fill_in = entry_price * (1 - slippage_rate)
        fill_out = stop_price * (1 + slippage_rate)
        move = fill_out - fill_in
    return move + fee_rate * (fill_in + fill_out)


def cost_share(side: Side, entry_price: float, stop_price: float, *, fee_rate: float, slippage_rate: float) -> float:
    """Bagian rugi per unit yang berasal dari biaya dan slippage (0-1). Makin dekat stop, makin besar."""
    total = loss_per_unit(side, entry_price, stop_price, fee_rate=fee_rate, slippage_rate=slippage_rate)
    return 1.0 - abs(entry_price - stop_price) / total


def qty_for_risk(risk_amount: float, unit_loss: float) -> float:
    """Jumlah unit sehingga rugi saat stop kena sama dengan `risk_amount`. Belum dibulatkan."""
    _check_positive(unit_loss, "unit_loss")
    if not math.isfinite(risk_amount) or risk_amount <= 0:
        return 0.0
    return risk_amount / unit_loss


def floor_to_step(value: float | Decimal, step: Decimal, *, offset: Decimal = Decimal(0)) -> Decimal:
    """Bulatkan ke bawah ke kelipatan `step` dihitung dari `offset`. Tidak pernah membulatkan ke atas.

    Aturan Binance: `(qty - minQty) % stepSize == 0`, jadi `offset` diisi `minQty`. Nilai di bawah `offset`
    dibulatkan ke kelipatan `step` dari nol.
    """
    if step <= 0:
        raise ValueError("step harus lebih dari 0")
    number = value if isinstance(value, Decimal) else Decimal(repr(float(value)))
    if not number.is_finite() or number <= 0:
        return Decimal(0)
    base = offset if number >= offset else Decimal(0)
    steps = ((number - base) / step).to_integral_value(rounding=ROUND_FLOOR)
    return base + steps * step


def round_price(price: float, tick: Decimal, *, up: bool) -> Decimal:
    """Bulatkan harga ke kelipatan `tick`: ke atas bila `up`, selain itu ke bawah."""
    if tick <= 0:
        raise ValueError("tick harus lebih dari 0")
    _check_positive(price, "price")
    ticks = (Decimal(repr(float(price))) / tick).to_integral_value(rounding=ROUND_CEILING if up else ROUND_FLOOR)
    return ticks * tick


def tighten_stop_to_tick(side: Side, stop_price: float, tick: Decimal) -> Decimal:
    """Bulatkan stop ke kelipatan `tick` ke arah harga masuk, supaya rugi tidak membesar karena pembulatan."""
    _check_side(side)
    return round_price(stop_price, tick, up=side == "LONG")


__all__ = [
    "atr_stop_price",
    "cost_share",
    "floor_to_step",
    "loss_per_unit",
    "qty_for_risk",
    "round_price",
    "stop_fraction",
    "tighten_stop_to_tick",
]
