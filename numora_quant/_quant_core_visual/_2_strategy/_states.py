"""State halaman Strategy (M8, M9): daftar, detail, perbandingan strategi, dan Method Library.

Halaman ini PENAMPIL. Ia tidak menjalankan pengujian, tidak membaca candle, dan tidak menambah catatan tracker.
Semua teks berasal dari `strategy_view` di `_quant_core_calculation`; tidak ada rumus di sini. Catatan dibaca
satu kali saat halaman dibuka dan saat tombol Muat ulang ditekan.
"""

from __future__ import annotations

from typing import Any

import reflex as rx

from numora_quant._quant_core_calculation._2_strategy.methods import catalog as mcat
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import strategy_view as stv

SUB_TABS = ["Daftar", "Detail", "Bandingkan", "Metode"]


class Strategy_State(rx.State):
    """Pilihan dan teks siap tampil halaman Strategy."""

    Sub_Tab: str = SUB_TABS[0]
    Error: str = ""
    Names: list[str] = []
    Summary: dict[str, str] = {}
    Rows: list[dict[str, str]] = []

    Selected: str = ""
    Has_Result: bool = False
    About: dict[str, str] = {}
    Result: dict[str, str] = {}
    Checklist: list[dict[str, str]] = []
    Folds: list[dict[str, str]] = []
    History: list[dict[str, str]] = []

    Left: str = ""
    Right: str = ""
    Compare_Error: str = ""
    Compare_Rows: list[dict[str, str]] = []
    Compare_Warnings: list[str] = []

    # Method Library (M9). Teksnya dari katalog metode; putusan uji dari catatan yang sama dengan Daftar.
    Method_Summary: dict[str, str] = {}
    Method_Tiers: list[dict[str, str]] = []
    Method_Rows: list[dict[str, str]] = []
    Method_Key: str = ""
    Method_Found: bool = False
    Method: dict[str, str] = {}
    Method_Modules: list[str] = []
    Method_Tests: list[str] = []
    Method_Refs: list[dict[str, str]] = []

    _catalog: dict[str, Any] = {}  # katalog terakhir yang berhasil dibaca

    # ------------------------------------------------------------------ pembantu
    def _clear(self, message: str) -> None:
        """Kosongkan semua tampilan. Hitungan parsial atau angka lama tidak pernah dibiarkan di layar."""
        self.Error = message
        self._catalog = {}
        self.Names, self.Rows, self.Summary = [], [], {}
        self.Selected = self.Left = self.Right = ""
        empty = stv.detail({}, "")
        self.Has_Result = False
        self.About, self.Result = {}, dict(empty["result"])
        self.Checklist, self.Folds, self.History = [], [], []
        self.Compare_Error, self.Compare_Rows, self.Compare_Warnings = "", [], []
        self._show_methods()  # katalog metode tidak bergantung pada tracker; putusan ujinya "Tidak diketahui"

    def _verdicts(self) -> dict[str, str] | None:
        """Putusan checklist per strategi yang punya hasil historis, dari baris Daftar yang sedang tampil.

        `None` saat tracker tidak terbaca: putusan uji ditulis "Tidak diketahui", bukan "Belum pernah diuji".
        """
        if self.Error:
            return None
        return {row["name"]: row["verdict"] for row in self.Rows if row["verdict"] != stv.NO_RESULT}

    def _show_methods(self) -> None:
        """Isi sub-tab Metode. Katalognya tetap; yang bisa berubah hanya putusan uji strategi."""
        verdicts = self._verdicts()
        self.Method_Summary = mcat.summary_fields()
        self.Method_Tiers = mcat.tier_rows()
        self.Method_Rows = mcat.method_rows(verdicts)
        keys = mcat.method_keys()
        if self.Method_Key not in keys:
            self.Method_Key = keys[0] if keys else ""
        shown = mcat.method_detail(self.Method_Key, verdicts)
        self.Method_Found = bool(shown["found"])
        self.Method = dict(shown["fields"])
        self.Method_Modules = list(shown["modules"])
        self.Method_Tests = list(shown["tests"])
        self.Method_Refs = list(shown["references"])

    def _show(self) -> None:
        """Isi Detail dan Bandingkan dari katalog yang sedang dipegang. Keduanya disiapkan dulu, baru dipasang."""
        try:
            shown = stv.detail(self._catalog, self.Selected)
            pair = stv.compare(self._catalog, self.Left, self.Right)
        except Exception as exc:
            # Catatan berbentuk aneh yang lolos pemeriksaan: lebih baik kosong daripada setengah terisi.
            self._clear(f"Catatan pengujian tidak bisa ditampilkan ({type(exc).__name__}).")
            return
        self.Has_Result = bool(shown["has_result"])
        self.About = dict(shown["about"])
        self.Result = dict(shown["result"])
        self.Checklist = list(shown["checklist"])
        self.Folds = list(shown["folds"])
        self.History = list(shown["history"])
        self.Compare_Error = str(pair["error"])
        self.Compare_Rows = list(pair["rows"])
        self.Compare_Warnings = list(pair["warnings"])
        self._show_methods()

    def _load(self) -> None:
        try:
            catalog = stv.build_catalog()
            found = stv.names(catalog)
            summary = stv.summary_fields(catalog)
            rows = stv.list_rows(catalog)
        except stv.StrategyViewError as exc:
            self._clear(str(exc))
            return
        except Exception as exc:
            self._clear(f"Catatan pengujian tidak bisa ditampilkan ({type(exc).__name__}).")
            return
        self.Error = ""
        self._catalog = catalog
        self.Names, self.Summary, self.Rows = found, summary, rows
        if self.Selected not in self.Names:
            self.Selected = self.Names[0] if self.Names else ""
        if self.Left not in self.Names:
            self.Left = self.Names[0] if self.Names else ""
        if self.Right not in self.Names or self.Right == self.Left:
            others = [name for name in self.Names if name != self.Left]
            self.Right = others[0] if others else ""
        self._show()

    # ------------------------------------------------------------------ kejadian
    @rx.event
    def on_load(self):
        """Halaman dibuka: baca registry strategi dan catatan pengujian."""
        self._load()

    @rx.event
    def reload(self):
        """Tombol Muat ulang."""
        self._load()

    @rx.event
    def set_sub_tab(self, value: str):
        if value in SUB_TABS:
            self.Sub_Tab = value

    @rx.event
    def select(self, name: str):
        """Pilih strategi untuk sub-tab Detail. Nama dari browser yang tidak terdaftar diabaikan."""
        if name in self.Names:
            self.Selected = name
            self._show()

    @rx.event
    def open_detail(self, name: str):
        """Klik nama di Daftar: pilih strategi itu dan pindah ke Detail."""
        if name in self.Names:
            self.Selected = name
            self.Sub_Tab = SUB_TABS[1]
            self._show()

    @rx.event
    def set_left(self, name: str):
        if name in self.Names:
            self.Left = name
            self._show()

    @rx.event
    def set_right(self, name: str):
        if name in self.Names:
            self.Right = name
            self._show()

    @rx.event
    def select_method(self, key: str):
        """Pilih metode di sub-tab Metode. Key dari browser yang tidak ada di katalog diabaikan."""
        if key in mcat.method_keys():
            self.Method_Key = key
            self._show_methods()
