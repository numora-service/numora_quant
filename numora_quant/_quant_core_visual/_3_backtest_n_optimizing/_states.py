"""State halaman Backtesting & Optimization.

Halaman ini MENJALANKAN pengujian, berbeda dengan halaman Strategy yang hanya menampilkan. Karena itu:

- hitungan ada di `run_form` (yang memanggil `cli.main`, perintah yang sama dengan `scripts/run_backtest.py`);
  tidak ada rumus di sini;
- tombol Jalankan baru aktif sesudah isian diperiksa DAN kotak "saya paham ini dicatat" dicentang, dan
  keduanya dibatalkan begitu ada isian yang berubah;
- holdout tidak bisa dibuka dari sini; `run_form` menolak rentangnya;
- pengujian berjalan di luar kunci state (`asyncio.to_thread`), jadi halaman tetap bisa dipakai.
"""

from __future__ import annotations

import asyncio
from typing import Any

import plotly.graph_objects as go
import reflex as rx

from numora_quant._quant_core_calculation._3_backtest_n_optimizing import risk_view as rv
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import run_form as rf
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import strategy_view as stv
from numora_quant._quant_core_visual._2_strategy._risk_charts import equity_figure

SETTING_TABS = ["Parameter", "Risiko", "Funding", "Bursa"]
WALK_TAB = "Lipatan"
FLAGS = ("anchored", "grid_returns")
CHOICES = {
    "market": rf.MARKETS,
    "funding": rf.FUNDING_MODES,
    "objective": tuple(rf.OBJECTIVE_LABEL),
}
NO_RECORDS = "Catatan pengujian tidak bisa dibaca; pengujian baru tidak bisa dijalankan sampai berkasnya diperbaiki."


def _param_rows(name: str, values: dict[str, str] | None = None, grid: dict[str, str] | None = None) -> list[dict]:
    rows = rf.param_rows(name)
    for row in rows:
        row["value"] = (values or {}).get(row["name"], "")
        row["grid"] = (grid or {}).get(row["name"], "")
    return rows


class Backtest_State(rx.State):
    """Isian, hasil pemeriksaan, dan hasil pengujian yang sedang ditampilkan."""

    Error: str = ""
    Loaded: bool = False
    Rev: int = 0  # naik saat isian diganti dari kode, supaya kotak isian menggambar ulang nilainya
    Names: list[str] = rf.strategy_names()
    Form: dict[str, str] = rf.default_form()
    About: dict[str, str] = rf.strategy_about(rf.default_form()["strategy"])
    Params: list[dict[str, str]] = _param_rows(rf.default_form()["strategy"])
    Setting_Tab: str = SETTING_TABS[0]
    Summary: dict[str, str] = rf.tracker_summary([])

    Check_Ok: bool = False
    Check_Mode: str = ""
    Check_Error: str = ""
    Check_Rows: list[dict[str, str]] = []
    Check_Warnings: list[str] = []
    Command: str = ""
    Agree: bool = False

    Busy: bool = False
    Busy_Text: str = ""
    Run_Error: str = ""
    Run_Note: str = ""
    Run_Text: str = ""
    Run_Id: str = ""
    Show_Report: bool = False

    Shown_Id: str = ""
    Has_Result: bool = False
    Result: dict[str, str] = dict(stv.record_view(None)["result"])
    Checklist: list[dict[str, str]] = []
    Folds: list[dict[str, str]] = []
    Has_Equity: bool = False
    Equity_Note: str = ""
    _equity_data: dict[str, Any] = {}
    History: list[dict[str, str]] = []

    @rx.var
    def Equity_Figure(self) -> go.Figure:
        """Kurva modal catatan yang sedang ditampilkan. Grafik kosong tidak dipasang di layar."""
        return equity_figure(self._equity_data)

    # ------------------------------------------------------------------ pembantu
    def _values(self) -> dict[str, str]:
        return {row["name"]: row["value"] for row in self.Params}

    def _grid(self) -> dict[str, str]:
        return {row["name"]: row["grid"] for row in self.Params}

    def _stale(self) -> None:
        """Isian berubah: pemeriksaan dan persetujuan lama tidak berlaku lagi."""
        self.Check_Ok = False
        self.Check_Mode = ""
        self.Check_Error = ""
        self.Check_Rows, self.Check_Warnings, self.Command = [], [], ""
        self.Agree = False

    def _records(self) -> list[dict[str, Any]]:
        """Baca tracker. Gagal = pesan di layar dan daftar kosong; angka parsial tidak pernah ditampilkan."""
        try:
            records = stv.read_records()
        except stv.StrategyViewError as exc:
            self.Error = f"{exc} {NO_RECORDS}"
            return []
        except Exception as exc:
            self.Error = f"Catatan pengujian tidak bisa ditampilkan ({type(exc).__name__}). {NO_RECORDS}"
            return []
        self.Error = ""
        return records

    def _refresh(self, records: list[dict[str, Any]]) -> None:
        self.Summary = rf.tracker_summary(records)
        try:
            self.History = stv.run_rows(records)
        except Exception:
            self.History = []

    def _show(self, records: list[dict[str, Any]], record_id: str) -> None:
        """Pasang hasil satu catatan. Catatan yang tidak ada mengosongkan tampilan, bukan menyisakan angka lama."""
        record = rf.find_record(records, record_id)
        try:
            view = stv.record_view(record)
        except Exception:
            view = stv.record_view(None)
        self.Shown_Id = record_id if record is not None else ""
        self.Has_Result = bool(view["has_result"])
        self.Result = dict(view["result"])
        self.Checklist = list(view["checklist"])
        self.Folds = list(view["folds"])
        chart = rv.record_equity_chart(dict(record)) if record is not None and self.Has_Result else {}
        self.Has_Equity = bool(chart.get("available"))
        self._equity_data = chart if self.Has_Equity else {}
        self.Equity_Note = chart.get("note", chart.get("message", ""))

    def _fill(self, form: dict[str, str], values: dict[str, str], grid: dict[str, str]) -> None:
        self.Form = form
        self.About = rf.strategy_about(form["strategy"])
        self.Params = _param_rows(form["strategy"], values, grid)
        self.Rev += 1
        self._stale()

    # ------------------------------------------------------------------ kejadian
    @rx.event
    def on_load(self) -> None:
        """Buka halaman: baca catatan. Isian yang sudah diketik tidak ditimpa saat halaman dibuka lagi."""
        records = self._records()
        self._refresh(records)
        if not self.Loaded:
            self._fill(rf.default_form(records), {}, {})
            self.Loaded = True
        if self.Shown_Id:
            self._show(records, self.Shown_Id)
        if self.Run_Id and rf.find_record(records, self.Run_Id) is None:
            # Catatan pengujian terakhir sudah tidak ada di tracker (mis. berkasnya dikembalikan lewat git).
            self.Run_Id, self.Run_Note, self.Run_Text = "", "", ""

    @rx.event
    def reset_form(self) -> None:
        """Kembalikan semua isian ke awal. Hasil yang sedang ditampilkan tidak dihapus."""
        self._fill(rf.default_form(self._records()), {}, {})

    @rx.event
    def set_field(self, key: str, value: str) -> None:
        if key not in self.Form or key in ("strategy", "filters_source") or key in FLAGS:
            return
        if key in CHOICES and value not in CHOICES[key]:
            return
        value = str(value).strip()
        if self.Form[key] == value:
            return
        self.Form[key] = value
        if key in ("tick", "step", "min_qty", "min_notional"):
            self.Form["filters_source"] = "diisi sendiri"
        if key == "market" and value == "spot" and self.Form["funding"] == "historical":
            self.Form["funding"] = "none"  # funding hanya ada di futures
        self._stale()

    @rx.event
    def set_flag(self, key: str, value: bool) -> None:
        if key in FLAGS:
            self.Form[key] = "1" if value else "0"
            self._stale()

    @rx.event
    def set_strategy(self, name: str) -> None:
        """Ganti strategi: parameter kembali ke bawaan strategi baru."""
        if name in self.Names and name != self.Form["strategy"]:
            form = dict(self.Form)
            form["strategy"] = name
            self._fill(form, {}, {})

    @rx.event
    def set_param(self, name: str, value: str) -> None:
        for row in self.Params:
            if row["name"] == name and row["value"] != str(value).strip():
                row["value"] = str(value).strip()
                self._stale()

    @rx.event
    def set_grid(self, name: str, value: str) -> None:
        for row in self.Params:
            if row["name"] == name and row["grid"] != str(value).strip():
                row["grid"] = str(value).strip()
                self._stale()

    @rx.event
    def set_setting_tab(self, value: str | list[str]) -> None:
        tab = value if isinstance(value, str) else (value[0] if value else "")
        if tab in SETTING_TABS or tab == WALK_TAB:
            self.Setting_Tab = tab

    @rx.event
    def check(self, mode: str) -> None:
        """Periksa isian tanpa membaca candle dan tanpa mencatat apa pun."""
        if self.Busy:
            return
        result = rf.preview(self.Form, self._values(), self._grid(), mode)
        self.Check_Ok = bool(result["ok"]) and not self.Error
        self.Check_Mode = mode if self.Check_Ok else ""
        self.Check_Error = str(result["error"]) or (self.Error if not self.Check_Ok else "")
        self.Check_Rows = list(result["rows"])
        self.Check_Warnings = list(result["warnings"])
        self.Command = str(result["command"])
        self.Agree = False

    @rx.event
    def set_agree(self, value: bool) -> None:
        self.Agree = bool(value) and self.Check_Ok

    @rx.event
    def toggle_report(self) -> None:
        self.Show_Report = not self.Show_Report

    @rx.event(background=True)
    async def run(self, mode: str) -> None:
        """Jalankan satu pengujian. Sekali per klik; isian yang dipakai adalah yang sudah diperiksa."""
        async with self:
            if self.Busy or not self.Check_Ok or not self.Agree or self.Check_Mode != mode or self.Error:
                return
            self.Busy = True
            kind = "Optimasi (walk-forward)" if mode == rf.MODE_OPTIMIZE else "Backtest"
            self.Busy_Text = f"{kind} {self.Form['strategy']} berjalan sejak {rf.started_text()}."
            self.Run_Error, self.Run_Note, self.Run_Text, self.Run_Id = "", "", "", ""
            form, values, grid = dict(self.Form), self._values(), self._grid()
        try:
            out = await asyncio.to_thread(rf.run, form, values, grid, mode)
        except Exception as exc:
            out = {
                "ok": False,
                "code": 2,
                "text": "",
                "record": None,
                "error": f"Pengujian berhenti karena kesalahan ({type(exc).__name__}). Periksa apakah ada catatan "
                "baru di Riwayat sebelum mengulang.",
            }
        async with self:
            self.Busy = False
            self.Busy_Text = ""
            self._stale()
            self.Run_Text = str(out["text"])
            self.Run_Error = str(out["error"])
            records = self._records()
            self._refresh(records)
            record = out["record"]
            if record is not None:
                self.Run_Id = str(record.get("id", ""))
                self.Run_Note = (
                    f"Selesai dan dicatat sebagai {self.Run_Id}. Hitungan pengujian sekarang {self.Summary['tests']}."
                )
                self._show(records, self.Run_Id)

    @rx.event
    def show_record(self, record_id: str) -> None:
        """Tampilkan hasil catatan lama dari Riwayat. Tidak menjalankan apa pun."""
        records = self._records()
        self._refresh(records)
        self._show(records, record_id)

    @rx.event
    def use_record(self, record_id: str) -> None:
        """Salin susunan sebuah catatan ke isian (hipotesis dikosongkan). Tidak menjalankan apa pun."""
        record = rf.find_record(self._records(), record_id)
        if record is not None:
            form, values, grid = rf.form_from_record(record, self.Form)
            self._fill(form, values, grid)
