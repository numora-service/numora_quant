"""Risk engine dasar (M3): ukuran posisi, batas rugi harian, batas posisi, dan kill switch.

Logika murni: tidak mengirim order, tidak membuka koneksi, tanpa Reflex dan Plotly.

Pemakaian singkat:

    engine = RiskEngine(RiskConfig(), {"BTCUSDT": filters})
    stop = atr_stop_price("LONG", entry_price, atr, multiplier=2.0)
    decision = engine.evaluate(OrderIntent(time_ms, "BTCUSDT", "LONG", entry_price, stop), account)
    if decision.approved:
        ...  # kirim decision.qty_text lewat adapter (M6); di M3 tidak ada pengiriman order

Penjelasan lengkap: `docs/RISK_ENGINE.md`.
"""

from .engine import RiskEngine, RiskState, RiskStatus, RiskTimeError
from .filters import fetch_symbol_filters, load_symbol_filters, save_symbol_filters
from .models import (
    REASON_TEXT,
    AccountState,
    OrderIntent,
    Position,
    RiskConfig,
    RiskDecision,
    SymbolFilters,
)
from .sizing import (
    atr_stop_price,
    cost_share,
    floor_to_step,
    loss_per_unit,
    qty_for_risk,
    round_price,
    stop_fraction,
    tighten_stop_to_tick,
)

__all__ = [
    "REASON_TEXT",
    "AccountState",
    "OrderIntent",
    "Position",
    "RiskConfig",
    "RiskDecision",
    "RiskEngine",
    "RiskState",
    "RiskStatus",
    "RiskTimeError",
    "SymbolFilters",
    "atr_stop_price",
    "cost_share",
    "fetch_symbol_filters",
    "floor_to_step",
    "load_symbol_filters",
    "loss_per_unit",
    "qty_for_risk",
    "round_price",
    "save_symbol_filters",
    "stop_fraction",
    "tighten_stop_to_tick",
]
