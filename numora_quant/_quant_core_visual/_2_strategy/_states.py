"""State halaman Strategy (M8, M9): daftar, detail, perbandingan strategi, dan Method Library.

Halaman ini PENAMPIL. Ia tidak menjalankan pengujian, tidak membaca candle, dan tidak menambah catatan tracker.
Perhitungan berasal dari `strategy_view` dan `risk_view`; tidak ada rumus di sini. Catatan dibaca
satu kali saat halaman dibuka dan saat tombol Muat ulang ditekan.
"""

from __future__ import annotations

import asyncio
from typing import Any

import plotly.graph_objects as go
import reflex as rx

from numora_quant._quant_core_calculation._2_strategy.methods import catalog as mcat
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import risk_view as rv
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import strategy_view as stv
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.portfolio import METHODS
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.portfolio_view import portfolio_view

from ._risk_charts import equity_figure, fan_figure, portfolio_figure

SUB_TABS = ["Daftar", "Detail", "Simulasi", "Bandingkan", "Metode", "Portofolio"]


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
    Equity_Note: str = ""
    Has_Equity: bool = False
    _equity_data: dict[str, Any] = {}
    Risk_Names: list[str] = []
    Risk_Name: str = ""
    Risk_Method: str = "block"
    Risk_Paths: str = "1000"
    Risk_Block: str = "1"
    Risk_Seed: str = "0"
    Risk_Busy: bool = False
    Risk_Error: str = ""
    Risk_Settings: str = ""
    Risk_Source: str = ""
    Risk_Warnings: list[str] = []
    Risk_Rows: list[dict[str, str]] = []
    Risk_Probabilities: list[dict[str, str]] = []
    Risk_Headline: str = ""
    Risk_Conclusion: list[dict[str, str]] = []
    Risk_Analysis: list[dict[str, str]] = []
    _fan_data: dict[str, list[float]] = {}
    _spread_data: dict[str, Any] = {}
    _path_data: dict[str, Any] = {}
    _revision: int = 0

    Portfolio_Method: str = "equal"
    Portfolio_Choices: bool = False
    Portfolio_Ready: bool = False
    Portfolio_Message: str = ""
    Portfolio_Excluded: list[dict[str, str]] = []
    Portfolio_Rows: list[dict[str, str]] = []
    Portfolio_Summary: dict[str, str] = {}
    Portfolio_Warnings: list[str] = []
    _portfolio_curve: dict[str, list[Any]] = {}

    @rx.var
    def Portfolio_Figure(self) -> go.Figure:
        """Indeks modal gabungan. Grafik kosong tidak dipasang di layar."""
        return portfolio_figure(self._portfolio_curve)

    def _show_portfolio(self) -> None:
        """Hanya baca arsip bila sub-tab aktif. Hapus hasil lama bila pilihan tidak lagi sah."""
        view: dict[str, Any] = {}
        if self.Sub_Tab == "Portofolio" and self._catalog:
            view = portfolio_view(self._catalog, self.Portfolio_Method)
        self.Portfolio_Choices = view.get("can_choose", False)
        self.Portfolio_Ready = view.get("available", False)
        self.Portfolio_Message = view.get("message", "")
        self.Portfolio_Excluded = view.get("excluded", [])
        self.Portfolio_Rows = view.get("rows", [])
        self.Portfolio_Summary = view.get("summary", {})
        self.Portfolio_Warnings = view.get("warnings", [])
        self._portfolio_curve = view.get("curve", {})

    @rx.event
    def set_portfolio_method(self, method: str) -> None:
        """Ubah bobot tanpa memilih ulang strategi berdasarkan hasilnya."""
        if self.Sub_Tab == "Portofolio" and self.Portfolio_Choices and method in METHODS:
            self.Portfolio_Method = method
            self._show_portfolio()

    @rx.var
    def Equity_Figure(self) -> go.Figure:
        """Gambar hanya dari titik catatan Detail saat ini."""
        return equity_figure(self._equity_data)

    @rx.var
    def Risk_Figure(self) -> go.Figure:
        """Gambar dari pita hasil tombol simulasi, bukan pemicu hitung ulang."""
        return fan_figure(self._fan_data, self._spread_data, self._path_data)

    def _show_equity(self) -> None:
        """Baca Parquet hanya ketika Detail dibuka atau pilihan Detail berubah."""
        view = rv.equity_chart(self._catalog, self.Selected) if self.Sub_Tab == "Detail" and self.Has_Result else {}
        self.Has_Equity = bool(view.get("available"))
        self._equity_data = view if self.Has_Equity else {}
        self.Equity_Note = view.get("note", view.get("message", ""))

    def _set_simulation(self, view: dict[str, Any]) -> None:
        """Ganti semua hasil bersama agar tidak ada angka lama setelah gagal atau berganti masukan."""
        self.Risk_Error = view.get("message", "")
        self.Risk_Settings = view.get("settings", "")
        self.Risk_Source = view.get("source", "")
        self.Risk_Warnings = view.get("warnings", [])
        self.Risk_Rows = view.get("rows", [])
        self.Risk_Probabilities = view.get("probabilities", [])
        self.Risk_Headline = view.get("headline", "")
        self.Risk_Conclusion = view.get("conclusion", [])
        self.Risk_Analysis = view.get("analysis", [])
        self._fan_data = view.get("fan", {})
        self._spread_data = view.get("distribution", {})
        self._path_data = view.get("paths", {})

    def _reset_risk(self) -> None:
        """Muat ulang membatalkan tampilan hasil dari katalog lama, termasuk yang masih dihitung."""
        self._revision += 1
        self._set_simulation({})
        self.Risk_Names = rv.archived_names(self._catalog)
        if self.Risk_Name not in self.Risk_Names:
            self.Risk_Name = self.Risk_Names[0] if self.Risk_Names else ""
        self.Risk_Block = rv.block_text(self._catalog, self.Risk_Name)

    @rx.event
    def set_risk(self, key: str, value: str) -> None:
        """Pilih hanya strategi yang punya arsip. Angka diperiksa lagi saat simulasi."""
        if self.Risk_Busy:
            return
        if key == "name" and value in self.Risk_Names:
            self.Risk_Name = value
            self.Risk_Block = rv.block_text(self._catalog, value)
        elif key == "method" and value in ("iid", "block"):
            self.Risk_Method = value
        elif key == "paths":
            self.Risk_Paths = value
        elif key == "block":
            self.Risk_Block = value
        elif key == "seed":
            self.Risk_Seed = value
        else:
            return
        self._set_simulation({})

    @rx.event(background=True)
    async def simulate(self) -> None:
        """Hitung di luar kunci state, sekali per klik, dan tolak hasil usang sesudah Muat ulang."""
        async with self:
            if self.Risk_Busy or self.Risk_Name not in self.Risk_Names:
                return
            self.Risk_Busy = True
            self._set_simulation({})
            revision, catalog, name = self._revision, self._catalog.copy(), self.Risk_Name
            paths, method, block, seed = self.Risk_Paths, self.Risk_Method, self.Risk_Block, self.Risk_Seed
        try:
            view = await asyncio.to_thread(
                rv.monte_carlo_view,
                catalog,
                name,
                n_paths=paths,
                method=method,
                block=block if method == "block" else "1",
                seed=seed,
            )
        except Exception:
            view = {"message": "Simulasi tidak selesai. Periksa arsip atau kurangi jumlah jalur."}
        async with self:
            self.Risk_Busy = False
            if self._revision == revision:
                self._set_simulation(view)

    # ------------------------------------------------------------------ pembantu
    def _clear(self, message: str) -> None:
        """Kosongkan semua tampilan. Hitungan parsial atau angka lama tidak pernah dibiarkan di layar."""
        self.Error = message
        self._catalog = {}
        self._show_portfolio()
        self.Names, self.Rows, self.Summary = [], [], {}
        self.Selected = self.Left = self.Right = ""
        empty = stv.detail({}, "")
        self.Has_Result = False
        self._show_equity()
        self._reset_risk()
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
        self._show_portfolio()
        self._reset_risk()
        self.Names, self.Summary, self.Rows = found, summary, rows
        if self.Selected not in self.Names:
            self.Selected = self.Names[0] if self.Names else ""
        if self.Left not in self.Names:
            self.Left = self.Names[0] if self.Names else ""
        if self.Right not in self.Names or self.Right == self.Left:
            others = [name for name in self.Names if name != self.Left]
            self.Right = others[0] if others else ""
        self._show()
        self._show_equity()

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
            self._show_equity()
            self._show_portfolio()

    @rx.event
    def select(self, name: str):
        """Pilih strategi untuk sub-tab Detail. Nama dari browser yang tidak terdaftar diabaikan."""
        if name in self.Names:
            self.Selected = name
            self._show()
            self._show_equity()

    @rx.event
    def open_detail(self, name: str):
        """Klik nama di Daftar: pilih strategi itu dan pindah ke Detail."""
        if name in self.Names:
            self.Selected = name
            self.Sub_Tab = SUB_TABS[1]
            self._show()
            self._show_equity()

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
