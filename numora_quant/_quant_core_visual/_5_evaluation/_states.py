"""Keadaan halaman Trade Evaluation: pilih sumber, saring, impor berkas. Hitungan ada di `_5_evaluation.view`."""

from typing import Any

import plotly.graph_objects as go
import reflex as rx

from numora_quant._quant_core_calculation._4_execution_n_paper_trade.journal import DEFAULT_RUNTIME_DIR
from numora_quant._quant_core_calculation._5_evaluation import trade_log as tl
from numora_quant._quant_core_calculation._5_evaluation import view as ev

from ._charts import curve_figure

ALL = "ALL"  # pilihan "semua" pada kotak pilih; Radix tidak menerima nilai kosong
SIDE_CHOICES = {ALL: "Semua sisi", "LONG": "LONG", "SHORT": "SHORT"}
BREAK_TABS = list(ev.BREAK_TABS)
UPLOAD_ID = "evaluation_upload"
RUNTIME_DIR = DEFAULT_RUNTIME_DIR
REAL_DIR = tl.REAL_DIR


class Evaluation_State(rx.State):
    Source: str = ev.SOURCE_SESSION
    Sessions: list[str] = []
    Imports: list[str] = []
    Session: str = ""
    Import: str = ""
    Form: dict[str, str] = dict(ev.DEFAULT_FORM)
    Rev: int = 0
    Break_Tab: str = BREAK_TABS[0]
    Import_Note: str = ""
    Import_Error: str = ""

    Ready: bool = False
    Error: str = ""
    About: list[dict[str, str]] = []
    Warnings: list[str] = []
    Lines: list[str] = []
    Summary: list[dict[str, str]] = []
    Costs: list[dict[str, str]] = []
    Breakdowns: dict[str, list[dict[str, str]]] = {}
    Execution: list[dict[str, str]] = []
    Execution_Note: str = ""
    Execution_Rows: list[dict[str, str]] = []
    Trades: list[dict[str, str]] = []
    Trades_Note: str = ""
    Symbols: list[str] = []
    Has_R: bool = False
    _curve: dict[str, list[Any]] = {}

    @rx.var
    def Is_Real(self) -> bool:
        return self.Source == ev.SOURCE_REAL

    @rx.var
    def Side_Value(self) -> str:
        return self.Form.get("side") or ALL

    @rx.var
    def Symbol_Value(self) -> str:
        symbol = self.Form.get("symbol", "")
        return symbol if symbol in self.Symbols else ALL

    @rx.var
    def Break_Rows(self) -> list[dict[str, str]]:
        return self.Breakdowns.get(self.Break_Tab, [])

    @rx.var
    def Break_Guide(self) -> str:
        return ev.BREAK_GUIDE.get(self.Break_Tab, "")

    @rx.var
    def Has_Curve(self) -> bool:
        return len(self._curve.get("time", [])) > 1

    @rx.var
    def Figure(self) -> go.Figure:
        """Kurva hasil kumulatif dari titik yang sudah dihitung; bukan pemicu hitung ulang."""
        return curve_figure(self._curve)

    # ------------------------------------------------------------------ hitung ulang
    def _name(self) -> str:
        return self.Import if self.Source == ev.SOURCE_REAL else self.Session

    def _refresh(self) -> None:
        """Baca ulang daftar sumber lalu isi layar untuk pilihan sekarang."""
        found = ev.sources(RUNTIME_DIR, REAL_DIR)
        self.Sessions, self.Imports = found["sessions"], found["imports"]
        if self.Session not in self.Sessions:
            self.Session = self.Sessions[0] if self.Sessions else ""
        if self.Import not in self.Imports:
            self.Import = self.Imports[0] if self.Imports else ""
        view = ev.build(self.Source, self._name(), self.Form, runtime_dir=RUNTIME_DIR, real_dir=REAL_DIR)
        self.Ready, self.Error = view["ready"], view["error"]
        self.About, self.Warnings, self.Lines = view["about"], view["warnings"], view["lines"]
        self.Summary, self.Costs = view["summary"], view["costs"]
        self.Breakdowns = view["breakdowns"]
        self.Execution, self.Execution_Note = view["execution"], view["execution_note"]
        self.Execution_Rows = view["execution_rows"]
        self.Trades, self.Trades_Note = view["trades"], view["trades_note"]
        self.Symbols, self.Has_R = view["symbols"], view["has_r"]
        self._curve = view["curve"]

    @rx.event
    def on_load(self) -> None:
        self._refresh()

    @rx.event
    def set_source(self, source: str | list[str]) -> None:
        value = source if isinstance(source, str) else (source[0] if source else "")
        if value in ev.SOURCES and value != self.Source:
            self.Source = value
            self.Form = {**self.Form, "symbol": ""}
            self._refresh()

    @rx.event
    def pick(self, name: str) -> None:
        """Pilih sesi (sumber sesi) atau berkas impor (sumber akun asli)."""
        if self.Source == ev.SOURCE_REAL:
            self.Import = name
        else:
            self.Session = name
        self.Form = {**self.Form, "symbol": ""}
        self._refresh()

    @rx.event
    def set_field(self, key: str, value: str) -> None:
        if key not in ev.DEFAULT_FORM:
            return
        value = str(value).strip()
        if key in ("side", "symbol") and value == ALL:
            value = ""
        if self.Form.get(key, "") == value:
            return
        self.Form = {**self.Form, key: value}
        self._refresh()

    @rx.event
    def reset_filter(self) -> None:
        """Hapus saringan tanggal, sisi, dan simbol. Modal awal tidak dihapus."""
        self.Form = {**ev.DEFAULT_FORM, "capital": self.Form.get("capital", "")}
        self.Rev += 1
        self._refresh()

    @rx.event
    def set_break_tab(self, tab: str | list[str]) -> None:
        value = tab if isinstance(tab, str) else (tab[0] if tab else "")
        if value in BREAK_TABS:
            self.Break_Tab = value

    # ------------------------------------------------------------------ impor akun asli
    @rx.event
    async def import_upload(self, files: list[rx.UploadFile]) -> None:
        """Baca berkas riwayat trade yang diunggah dan simpan isiannya di `runtime/real/`."""
        self.Import_Note, self.Import_Error = "", ""
        if not files:
            return
        upload = files[0]
        try:
            data = await upload.read()
            name, note = ev.import_file(data, upload.name or "riwayat_trade", real_dir=REAL_DIR)
        except tl.ImportFailed as exc:
            self.Import_Error = str(exc)
            return
        self.Import, self.Import_Note = name, note
        self.Source = ev.SOURCE_REAL
        self.Form = {**self.Form, "symbol": ""}
        self._refresh()

    @rx.event
    def delete_import(self) -> None:
        """Hapus berkas impor yang sedang dipilih dari `runtime/real/`."""
        if not self.Import:
            return
        try:
            tl.delete_import(REAL_DIR, self.Import)
        except tl.ImportFailed as exc:
            self.Import_Error = str(exc)
            return
        self.Import_Note, self.Import_Error = f"Berkas impor '{self.Import}' dihapus.", ""
        self.Import = ""
        self._refresh()
