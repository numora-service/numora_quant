"""Checklist kelayakan metode (AGENTS.md bagian 7).

Sebuah metode baru boleh disebut layak bila: tanpa look-ahead, biaya realistis, trade cukup, signifikan
setelah koreksi pengujian berganda, stabil lintas periode, dan punya tes serta dokumentasi. Modul ini
mengubah daftar itu menjadi pemeriksaan yang sama untuk semua metode, supaya penilaiannya tidak berubah-ubah.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from .stats import bonferroni

PASS = "LULUS"
FAIL = "GAGAL"
WARN = "PERINGATAN"
MANUAL = "PERIKSA MANUAL"

VERDICT_OK = "LAYAK"
VERDICT_NO = "BELUM LAYAK"


@dataclass(frozen=True)
class ChecklistRules:
    """Ambang checklist. Angka-angkanya asumsi awal dan bisa diubah pemilik.

    Args:
        min_fee_rate: Biaya per sisi terkecil yang dianggap realistis (0,05% = 0,1% pulang pergi).
        min_trades: Di bawah ini jumlah trade dianggap belum cukup.
        comfortable_trades: Di bawah ini jumlah trade diberi peringatan.
        alpha: Batas p terkoreksi untuk disebut signifikan.
        min_periods: Jumlah periode terkecil untuk menilai kestabilan.
        min_positive_share: Bagian periode yang hasil bersihnya harus positif.
        max_top_share: Bagian untung dari satu periode terbaik; di atas ini diberi peringatan.
    """

    min_fee_rate: float = 0.0005
    min_trades: int = 30
    comfortable_trades: int = 100
    alpha: float = 0.05
    min_periods: int = 3
    min_positive_share: float = 2.0 / 3.0
    max_top_share: float = 0.5


@dataclass(frozen=True)
class ChecklistItem:
    """Satu butir checklist: nama, status, dan penjelasan."""

    name: str
    status: str
    detail: str


@dataclass(frozen=True)
class Checklist:
    """Hasil checklist lengkap."""

    items: tuple[ChecklistItem, ...]

    @property
    def verdict(self) -> str:
        """`LAYAK` hanya bila tidak ada butir yang gagal atau belum diperiksa. Peringatan tidak menggagalkan."""
        return VERDICT_OK if all(item.status in (PASS, WARN) for item in self.items) else VERDICT_NO

    def to_dict(self) -> dict[str, Any]:
        """Checklist sebagai dict untuk test tracker."""
        return {"verdict": self.verdict, "items": [vars(item) for item in self.items]}


def evaluate_checklist(
    *,
    lookahead_ok: bool | None,
    fee_rate: float,
    slippage_rate: float,
    n_trades: int,
    mean_trade_return_pct: float,
    p_value: float,
    n_tests: int,
    n_periods: int,
    positive_share: float,
    top_share: float,
    has_tests: bool | None = None,
    has_docs: bool | None = None,
    rules: ChecklistRules | None = None,
) -> Checklist:
    """Nilai satu hasil pengujian terhadap checklist kelayakan.

    Args:
        lookahead_ok: Hasil uji potong data; None = tidak dijalankan.
        n_tests: Jumlah pengujian di keluarga hipotesis ini, termasuk yang sekarang (untuk koreksi Bonferroni).
        p_value: p satu sisi untuk "rata-rata return bersih per trade di atas nol".
        has_tests, has_docs: Diisi manusia; None = belum diperiksa.
    """
    rule = rules or ChecklistRules()
    items: list[ChecklistItem] = []

    if lookahead_ok is None:
        items.append(ChecklistItem("Tanpa look-ahead", MANUAL, "Uji potong data tidak dijalankan."))
    elif lookahead_ok:
        items.append(
            ChecklistItem(
                "Tanpa look-ahead",
                PASS,
                "Sinyal tidak berubah saat data sesudahnya dipotong; order terisi di candle berikutnya.",
            )
        )
    else:
        items.append(ChecklistItem("Tanpa look-ahead", FAIL, "Sinyal berubah saat data sesudahnya dipotong."))

    cost_text = f"Biaya {fee_rate:.4%} dan slippage {slippage_rate:.4%} per sisi."
    if fee_rate >= rule.min_fee_rate and slippage_rate > 0:
        items.append(ChecklistItem("Biaya realistis", PASS, cost_text))
    else:
        items.append(
            ChecklistItem(
                "Biaya realistis",
                FAIL,
                f"{cost_text} Minimal biaya {rule.min_fee_rate:.4%} per sisi dan slippage di atas nol.",
            )
        )

    if n_trades < rule.min_trades:
        items.append(ChecklistItem("Trade cukup", FAIL, f"{n_trades} trade, di bawah {rule.min_trades}."))
    elif n_trades < rule.comfortable_trades:
        items.append(
            ChecklistItem("Trade cukup", WARN, f"{n_trades} trade: cukup untuk dihitung, tetapi masih sedikit.")
        )
    else:
        items.append(ChecklistItem("Trade cukup", PASS, f"{n_trades} trade."))

    adjusted = bonferroni(p_value, max(1, n_tests))
    stat_text = f"p = {p_value:.4f}, dikali {max(1, n_tests)} pengujian menjadi {adjusted:.4f} (batas {rule.alpha})."
    if not math.isfinite(mean_trade_return_pct) or mean_trade_return_pct <= 0:
        items.append(
            ChecklistItem(
                "Signifikan setelah koreksi", FAIL, f"Rata-rata return bersih per trade tidak positif. {stat_text}"
            )
        )
    elif adjusted < rule.alpha:
        items.append(ChecklistItem("Signifikan setelah koreksi", PASS, stat_text))
    else:
        items.append(ChecklistItem("Signifikan setelah koreksi", FAIL, stat_text))

    if n_periods < rule.min_periods:
        items.append(
            ChecklistItem(
                "Stabil lintas periode", FAIL, f"Hanya {n_periods} periode; butuh minimal {rule.min_periods}."
            )
        )
    else:
        share_text = f"{positive_share:.0%} dari {n_periods} periode hasil bersihnya positif"
        if not math.isfinite(positive_share) or positive_share < rule.min_positive_share:
            items.append(
                ChecklistItem(
                    "Stabil lintas periode", FAIL, f"{share_text}; butuh minimal {rule.min_positive_share:.0%}."
                )
            )
        elif math.isfinite(top_share) and top_share > rule.max_top_share:
            items.append(
                ChecklistItem(
                    "Stabil lintas periode",
                    WARN,
                    f"{share_text}, tetapi {top_share:.0%} untung datang dari satu periode saja.",
                )
            )
        else:
            items.append(ChecklistItem("Stabil lintas periode", PASS, f"{share_text}."))

    for name, flag in (("Ada tes", has_tests), ("Ada dokumentasi", has_docs)):
        if flag is None:
            items.append(ChecklistItem(name, MANUAL, "Belum dikonfirmasi."))
        else:
            items.append(ChecklistItem(name, PASS if flag else FAIL, "Dikonfirmasi." if flag else "Belum ada."))
    return Checklist(tuple(items))
