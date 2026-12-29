"""Bentuk data risk engine (M3): aturan risiko, aturan bursa, akun, niat order, dan keputusan.

Semua waktu memakai milidetik epoch UTC. Semua pecahan ditulis sebagai angka 0-1 (0.005 = 0,5%).
Harga dan ekuitas dalam mata uang kuotasi (USDT), jumlah (qty) dalam aset dasar (BTC).
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field, fields
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

Side = Literal["LONG", "SHORT"]
SIDES: tuple[str, ...] = ("LONG", "SHORT")
OrderKind = Literal["MARKET", "LIMIT"]

# Kode alasan penolakan. Dipakai tes, jurnal, dan nanti UI; jangan diganti sembarangan.
KILL_SWITCH = "KILL_SWITCH"
DAILY_LOSS_LIMIT = "DAILY_LOSS_LIMIT"
MAX_CONSECUTIVE_LOSSES = "MAX_CONSECUTIVE_LOSSES"
MAX_TRADES_PER_SESSION = "MAX_TRADES_PER_SESSION"
MAX_OPEN_POSITIONS = "MAX_OPEN_POSITIONS"
OPPOSITE_POSITION = "OPPOSITE_POSITION"
INVALID_INPUT = "INVALID_INPUT"
INVALID_STOP = "INVALID_STOP"
STOP_TOO_TIGHT = "STOP_TOO_TIGHT"
NO_EQUITY = "NO_EQUITY"
NO_SYMBOL_FILTERS = "NO_SYMBOL_FILTERS"
NO_RISK_BUDGET = "NO_RISK_BUDGET"
LEVERAGE_FULL = "LEVERAGE_FULL"
BELOW_MIN_QTY = "BELOW_MIN_QTY"
BELOW_MIN_NOTIONAL = "BELOW_MIN_NOTIONAL"
NO_POSITION_TO_REDUCE = "NO_POSITION_TO_REDUCE"

REASON_TEXT: dict[str, str] = {
    KILL_SWITCH: "Kill switch aktif. Order baru ditolak sampai direset manual.",
    DAILY_LOSS_LIMIT: "Batas rugi harian tercapai. Order baru ditolak sampai session berikutnya.",
    MAX_CONSECUTIVE_LOSSES: "Rugi beruntun mencapai batas. Order baru ditolak sampai session berikutnya.",
    MAX_TRADES_PER_SESSION: "Jumlah trade di session ini sudah mencapai batas.",
    MAX_OPEN_POSITIONS: "Jumlah posisi terbuka sudah mencapai batas.",
    OPPOSITE_POSITION: "Masih ada posisi berlawanan di simbol ini. Tutup dulu lewat order reduce-only.",
    INVALID_INPUT: "Masukan tidak lengkap atau bukan angka yang sah (harga, ekuitas, atau stop).",
    INVALID_STOP: "Stop berada di sisi yang salah: LONG harus di bawah harga masuk, SHORT di atasnya.",
    STOP_TOO_TIGHT: "Jarak stop terlalu dekat sehingga biaya menghabiskan sebagian besar risiko.",
    NO_EQUITY: "Ekuitas nol atau negatif.",
    NO_SYMBOL_FILTERS: "Aturan bursa untuk simbol ini belum dimuat (step, minimum qty, minimum notional).",
    NO_RISK_BUDGET: "Sisa jatah rugi session ini sudah habis.",
    LEVERAGE_FULL: "Batas leverage sudah terpakai penuh oleh posisi yang ada.",
    BELOW_MIN_QTY: "Ukuran yang aman lebih kecil dari minimum qty bursa. Tidak dibulatkan ke atas.",
    BELOW_MIN_NOTIONAL: "Nilai order yang aman lebih kecil dari minimum notional bursa. Tidak dibulatkan ke atas.",
    NO_POSITION_TO_REDUCE: "Order reduce-only tetapi tidak ada posisi yang bisa dikurangi di sisi itu.",
}

# Pembatas yang menentukan ukuran akhir sebuah order yang disetujui.
BOUND_RISK = "RISK"
BOUND_DAILY_BUDGET = "DAILY_BUDGET"
BOUND_LEVERAGE = "LEVERAGE"
BOUND_SYMBOL_LEVERAGE = "SYMBOL_LEVERAGE"
BOUND_MAX_QTY = "MAX_QTY"
BOUND_REDUCE_ONLY = "REDUCE_ONLY"


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _decimal(value: object, name: str) -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{name} bukan angka: {value!r}") from exc
    if not number.is_finite():
        raise ValueError(f"{name} bukan angka terhingga: {value!r}")
    return number


@dataclass(frozen=True)
class RiskConfig:
    """Aturan risiko. Semua pecahan 0-1 terhadap ekuitas.

    Args:
        risk_per_trade: Bagian ekuitas yang boleh hilang bila satu trade kena stop (termasuk biaya).
        daily_loss_limit: Turun sebesar ini dari ekuitas awal session = berhenti sampai session berikutnya.
        max_drawdown: Turun sebesar ini dari puncak ekuitas = kill switch aktif (harus direset manual).
        max_leverage: Batas total nilai semua posisi dibagi ekuitas.
        max_symbol_leverage: Batas nilai posisi satu simbol dibagi ekuitas. Kosong = sama dengan `max_leverage`.
        max_open_positions: Jumlah simbol yang boleh punya posisi sekaligus.
        max_trades_per_session: Jumlah posisi baru per session.
        max_consecutive_losses: Rugi beruntun sebanyak ini = berhenti sampai session berikutnya.
        min_stop_fraction: Jarak stop minimum sebagai pecahan harga masuk.
        fee_rate: Biaya per sisi (masuk atau keluar) sebagai pecahan nilai order. Bawaan 0,05% per sisi,
            yaitu 0,1% pulang pergi sesuai `AGENTS.md`.
        slippage_rate: Selisih harga eksekusi per sisi sebagai pecahan harga.
        session_start_utc_hour: Jam UTC awal session. 0 = 08.00 WITA.
    """

    risk_per_trade: float = 0.005
    daily_loss_limit: float = 0.02
    max_drawdown: float = 0.10
    max_leverage: float = 3.0
    max_symbol_leverage: float | None = None
    max_open_positions: int = 1
    max_trades_per_session: int = 10
    max_consecutive_losses: int = 3
    min_stop_fraction: float = 0.001
    fee_rate: float = 0.0005
    slippage_rate: float = 0.0002
    session_start_utc_hour: int = 0

    def __post_init__(self) -> None:
        for name in ("risk_per_trade", "daily_loss_limit", "max_drawdown"):
            value = getattr(self, name)
            if not _is_number(value) or not 0 < value < 1:
                raise ValueError(f"{name} harus di antara 0 dan 1 (pecahan), dapat {value!r}")
        for name in ("max_leverage",):
            value = getattr(self, name)
            if not _is_number(value) or value <= 0:
                raise ValueError(f"{name} harus lebih dari 0, dapat {value!r}")
        if self.max_symbol_leverage is not None and (
            not _is_number(self.max_symbol_leverage) or self.max_symbol_leverage <= 0
        ):
            raise ValueError(f"max_symbol_leverage harus lebih dari 0, dapat {self.max_symbol_leverage!r}")
        for name in ("max_open_positions", "max_trades_per_session", "max_consecutive_losses"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} harus bilangan bulat minimal 1, dapat {value!r}")
        for name in ("min_stop_fraction", "fee_rate", "slippage_rate"):
            value = getattr(self, name)
            if not _is_number(value) or not 0 <= value < 1:
                raise ValueError(f"{name} harus di antara 0 dan 1 (pecahan), dapat {value!r}")
        hour = self.session_start_utc_hour
        if isinstance(hour, bool) or not isinstance(hour, int) or not 0 <= hour <= 23:
            raise ValueError(f"session_start_utc_hour harus 0-23, dapat {hour!r}")
        if self.risk_per_trade > self.daily_loss_limit:
            raise ValueError("risk_per_trade tidak boleh lebih besar dari daily_loss_limit")
        if self.daily_loss_limit > self.max_drawdown:
            raise ValueError("daily_loss_limit tidak boleh lebih besar dari max_drawdown")

    @property
    def symbol_leverage(self) -> float:
        """Batas leverage per simbol yang berlaku."""
        if self.max_symbol_leverage is None:
            return self.max_leverage
        return min(self.max_symbol_leverage, self.max_leverage)

    def to_dict(self) -> dict[str, Any]:
        """Aturan sebagai dict biasa (bisa disimpan sebagai JSON)."""
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> RiskConfig:
        """Bangun dari dict. Nama yang tidak dikenal ditolak supaya salah ketik tidak diam-diam diabaikan."""
        known = {item.name for item in fields(cls)}
        unknown = sorted(set(payload) - known)
        if unknown:
            raise ValueError(f"Nama aturan tidak dikenal: {', '.join(unknown)}")
        return cls(**dict(payload))


@dataclass(frozen=True)
class SymbolFilters:
    """Aturan ukuran order dari bursa untuk satu simbol (Binance `exchangeInfo`).

    Args:
        symbol: Nama simbol, mis. "BTCUSDT".
        tick_size: Kelipatan harga terkecil.
        step_size: Kelipatan qty terkecil.
        min_qty: Qty terkecil per order.
        max_qty: Qty terbesar per order; kosong = tidak dibatasi.
        min_notional: Nilai order terkecil (harga x qty).
    """

    symbol: str
    tick_size: Decimal
    step_size: Decimal
    min_qty: Decimal
    min_notional: Decimal
    max_qty: Decimal | None = None

    def __post_init__(self) -> None:
        for name in ("tick_size", "step_size", "min_qty", "min_notional", "max_qty"):
            value = getattr(self, name)
            if value is None and name == "max_qty":
                continue
            object.__setattr__(self, name, _decimal(value, name))
        if self.tick_size <= 0 or self.step_size <= 0:
            raise ValueError("tick_size dan step_size harus lebih dari 0")
        if self.min_qty < 0 or self.min_notional < 0:
            raise ValueError("min_qty dan min_notional tidak boleh negatif")
        if self.max_qty is not None and self.max_qty <= 0:
            raise ValueError("max_qty harus lebih dari 0")

    def to_dict(self) -> dict[str, Any]:
        """Aturan sebagai dict berisi teks angka (aman untuk JSON, tanpa galat pembulatan)."""
        return {
            "symbol": self.symbol,
            "tick_size": str(self.tick_size),
            "step_size": str(self.step_size),
            "min_qty": str(self.min_qty),
            "min_notional": str(self.min_notional),
            "max_qty": None if self.max_qty is None else str(self.max_qty),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> SymbolFilters:
        """Bangun dari dict hasil `to_dict`."""
        return cls(
            symbol=str(payload["symbol"]),
            tick_size=payload["tick_size"],
            step_size=payload["step_size"],
            min_qty=payload["min_qty"],
            min_notional=payload["min_notional"],
            max_qty=payload.get("max_qty"),
        )

    @classmethod
    def from_exchange_info(
        cls, payload: Mapping[str, Any], symbol: str, *, order_kind: OrderKind = "MARKET"
    ) -> SymbolFilters:
        """Ambil aturan satu simbol dari jawaban `exchangeInfo` Binance.

        Order `MARKET` memakai `MARKET_LOT_SIZE` bila ada, selain itu `LOT_SIZE`. Minimum notional dibaca dari
        `MIN_NOTIONAL.notional` (USD-M Futures) atau `NOTIONAL.minNotional` / `MIN_NOTIONAL.minNotional` (Spot).
        """
        wanted = symbol.upper()
        entry = next((item for item in payload.get("symbols", []) if item.get("symbol") == wanted), None)
        if entry is None:
            raise KeyError(f"Simbol {wanted} tidak ada di exchangeInfo")
        by_type: dict[str, Mapping[str, Any]] = {item.get("filterType", ""): item for item in entry.get("filters", [])}
        price = by_type.get("PRICE_FILTER")
        lot = by_type.get("LOT_SIZE")
        if order_kind == "MARKET" and _positive(by_type.get("MARKET_LOT_SIZE", {}).get("stepSize")):
            lot = by_type["MARKET_LOT_SIZE"]
        if price is None or lot is None:
            raise ValueError(f"exchangeInfo {wanted} tidak memuat PRICE_FILTER atau LOT_SIZE")
        notional_rule = by_type.get("MIN_NOTIONAL") or by_type.get("NOTIONAL")
        if notional_rule is None:
            raise ValueError(f"exchangeInfo {wanted} tidak memuat MIN_NOTIONAL")
        min_notional = notional_rule.get("notional", notional_rule.get("minNotional"))
        if min_notional is None:
            raise ValueError(f"MIN_NOTIONAL {wanted} tidak memuat nilai notional")
        max_qty = lot.get("maxQty")
        return cls(
            symbol=wanted,
            tick_size=price["tickSize"],
            step_size=lot["stepSize"],
            min_qty=lot["minQty"],
            min_notional=min_notional,
            max_qty=max_qty if _positive(max_qty) else None,
        )


def _positive(value: object) -> bool:
    try:
        return value is not None and Decimal(str(value)) > 0
    except (InvalidOperation, ValueError):
        return False


@dataclass(frozen=True)
class Position:
    """Posisi terbuka di satu simbol.

    Args:
        symbol: Nama simbol.
        qty: Jumlah bertanda: positif = LONG, negatif = SHORT (aset dasar).
        entry_price: Harga masuk rata-rata.
        mark_price: Harga terakhir untuk menilai posisi. Kosong = pakai `entry_price`.
    """

    symbol: str
    qty: float
    entry_price: float
    mark_price: float | None = None

    @property
    def side(self) -> Side:
        """Sisi posisi."""
        return "LONG" if self.qty > 0 else "SHORT"

    @property
    def notional(self) -> float:
        """Nilai posisi (selalu positif) dalam mata uang kuotasi."""
        price = self.entry_price if self.mark_price is None else self.mark_price
        return abs(self.qty) * price


@dataclass(frozen=True)
class AccountState:
    """Keadaan akun pada satu saat.

    Args:
        time_ms: Waktu pengamatan (milidetik epoch UTC).
        equity: Saldo ditambah untung rugi posisi yang masih terbuka.
        positions: Posisi terbuka. Posisi dengan qty 0 diabaikan.
    """

    time_ms: int
    equity: float
    positions: tuple[Position, ...] = ()

    def open_positions(self) -> tuple[Position, ...]:
        """Posisi yang qty-nya bukan nol."""
        return tuple(item for item in self.positions if item.qty != 0)

    def position(self, symbol: str) -> Position | None:
        """Posisi terbuka di `symbol`, atau None."""
        return next((item for item in self.open_positions() if item.symbol == symbol), None)


@dataclass(frozen=True)
class OrderIntent:
    """Niat order dari strategi, sebelum diberi ukuran.

    Args:
        time_ms: Waktu keputusan strategi (milidetik epoch UTC).
        symbol: Nama simbol.
        side: Arah order. "LONG" = beli, "SHORT" = jual.
        entry_price: Perkiraan harga masuk.
        stop_price: Harga stop loss. Wajib untuk order pembuka posisi.
        reduce_only: True = hanya mengurangi atau menutup posisi yang ada.
        qty: Hanya untuk reduce-only: jumlah yang ingin dikurangi. Kosong = tutup seluruh posisi.
        strategy_id: Nama strategi pengirim, untuk jurnal.
    """

    time_ms: int
    symbol: str
    side: Side
    entry_price: float
    stop_price: float | None = None
    reduce_only: bool = False
    qty: float | None = None
    strategy_id: str = ""


@dataclass(frozen=True)
class RiskDecision:
    """Keputusan risk engine untuk satu niat order.

    Args:
        approved: True = boleh dikirim dengan `qty`.
        qty: Jumlah yang disetujui (aset dasar). 0 bila ditolak.
        qty_text: `qty` sebagai teks persis sesuai kelipatan bursa, untuk dikirim ke API.
        notional: Nilai order (harga masuk x qty).
        risk_amount: Perkiraan rugi bila kena stop, sudah termasuk biaya dan slippage.
        risk_fraction: `risk_amount` dibagi ekuitas.
        leverage_after: Total nilai posisi dibagi ekuitas sesudah order ini.
        bound_by: Pembatas yang menentukan ukuran (RISK, DAILY_BUDGET, LEVERAGE, SYMBOL_LEVERAGE, MAX_QTY).
        reasons: Kode alasan penolakan. Kosong bila disetujui.
        messages: Penjelasan tiap alasan dalam kalimat biasa.
    """

    approved: bool
    time_ms: int
    symbol: str
    side: Side
    qty: float = 0.0
    qty_text: str = "0"
    notional: float = 0.0
    risk_amount: float = 0.0
    risk_fraction: float = 0.0
    leverage_after: float = 0.0
    bound_by: str = ""
    reduce_only: bool = False
    strategy_id: str = ""
    reasons: tuple[str, ...] = ()
    messages: tuple[str, ...] = field(default=())

    def to_dict(self) -> dict[str, Any]:
        """Keputusan sebagai dict biasa untuk jurnal."""
        out = asdict(self)
        out["reasons"] = list(self.reasons)
        out["messages"] = list(self.messages)
        return out


__all__ = [
    "BELOW_MIN_NOTIONAL",
    "BELOW_MIN_QTY",
    "BOUND_DAILY_BUDGET",
    "BOUND_LEVERAGE",
    "BOUND_MAX_QTY",
    "BOUND_REDUCE_ONLY",
    "BOUND_RISK",
    "BOUND_SYMBOL_LEVERAGE",
    "DAILY_LOSS_LIMIT",
    "INVALID_INPUT",
    "INVALID_STOP",
    "KILL_SWITCH",
    "LEVERAGE_FULL",
    "MAX_CONSECUTIVE_LOSSES",
    "MAX_OPEN_POSITIONS",
    "MAX_TRADES_PER_SESSION",
    "NO_EQUITY",
    "NO_POSITION_TO_REDUCE",
    "NO_RISK_BUDGET",
    "NO_SYMBOL_FILTERS",
    "OPPOSITE_POSITION",
    "REASON_TEXT",
    "SIDES",
    "STOP_TOO_TIGHT",
    "AccountState",
    "OrderIntent",
    "OrderKind",
    "Position",
    "RiskConfig",
    "RiskDecision",
    "Side",
    "SymbolFilters",
]
