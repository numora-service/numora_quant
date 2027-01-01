"""Keadaan halaman Trade Evaluation: pilih sumber, saring, impor berkas, dan snapshot satu trade.

Hitungan ada di `_5_evaluation.view`; snapshot disusun `_5_evaluation.snapshot` lalu dikirim ke chart lightweight
yang sama dengan chart Simulasi (`assets/numora_live_chart.js`).
"""

from typing import Any

import plotly.graph_objects as go
import reflex as rx

from numora_quant._quant_core_calculation._4_execution_n_paper_trade.journal import DEFAULT_RUNTIME_DIR
from numora_quant._quant_core_calculation._5_evaluation import snapshot as snap
from numora_quant._quant_core_calculation._5_evaluation import trade_log as tl
from numora_quant._quant_core_calculation._5_evaluation import view as ev
from numora_quant._quant_core_visual._2_strategy._sim_states import chart_script

from ._charts import curve_figure

ALL = "ALL"  # pilihan "semua" pada kotak pilih; Radix tidak menerima nilai kosong
SIDE_CHOICES = {ALL: "Semua sisi", "LONG": "LONG", "SHORT": "SHORT"}
BREAK_TABS = list(ev.BREAK_TABS)
UPLOAD_ID = "evaluation_upload"
RUNTIME_DIR = DEFAULT_RUNTIME_DIR
REAL_DIR = tl.REAL_DIR
DATA_DIR: str | None = None  # None = store candle bawaan; tes menggantinya dengan folder sementara
CHART_ID = "numora-eval-chart"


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

    # Snapshot satu trade (chart lightweight)
    Snap_Ready: bool = False
    Snap_Error: str = ""
    Snap_No: int = 0
    Snap_Total: int = 0
    Snap_Text: str = ""
    Snap_TF: str = ""
    Snap_Head: list[dict[str, str]] = []
    Snap_Notes: list[str] = []
    Wheel: bool = False
    _snap_tf: str = ""  # timeframe yang diminta pemilik; kosong = otomatis

    @rx.var
    def Snap_Pick(self) -> str:
        """Nomor trade yang sedang digambar, sebagai teks, untuk menandai barisnya di tabel."""
        return str(self.Snap_No) if self.Snap_Ready else ""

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

    def _refresh(self, *, keep_trade: bool = False):
        """Baca ulang daftar sumber lalu isi layar untuk pilihan sekarang. Mengembalikan kejadian gambar chart."""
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
        # Sumber atau saringan berganti: nomor trade lama tidak lagi menunjuk trade yang sama, jadi kembali ke
        # trade terbaru.
        return self._draw(self.Snap_No if keep_trade and self.Snap_No else None)

    def _draw(self, number: int | None):
        """Susun snapshot trade `number` (None = terbaru) dan kirim ke chart. Galat ditulis ke `Snap_Error`."""
        view = snap.build(
            self.Source,
            self._name(),
            self.Form,
            trade_no=number,
            timeframe=self._snap_tf,
            wheel=self.Wheel,
            runtime_dir=RUNTIME_DIR,
            real_dir=REAL_DIR,
            data_dir=DATA_DIR,
        )
        self.Snap_Ready, self.Snap_Error = view["ready"], view["error"]
        self.Snap_No, self.Snap_Total = view["trade_no"], view["total"]
        self.Snap_Text = str(self.Snap_No) if self.Snap_No else ""
        self.Snap_TF = view["timeframe"]
        self.Snap_Head, self.Snap_Notes = view["head"], view["notes"]
        if view["payload"] is None:
            return None
        return rx.call_script(chart_script(view["payload"], "", CHART_ID), callback=Evaluation_State.chart_ack)

    @rx.event
    def on_load(self):
        return self._refresh(keep_trade=True)

    @rx.event
    def chart_ack(self, result: str = "") -> None:
        """Jawaban chart. 'need_full' = pustaka chart tidak kunjung siap."""
        if result == "need_full":
            self.Snap_Error = "Chart belum siap menerima data. Tekan tombol Tampilkan di kartu snapshot."

    # ------------------------------------------------------------------ snapshot
    @rx.event
    def snap_step(self, by: int):
        """Trade sebelumnya (-1) atau berikutnya (+1)."""
        if not self.Snap_Total:
            return None
        return self._draw(max(1, min(self.Snap_No + int(by), self.Snap_Total)))

    @rx.event
    def snap_pick(self, number: str):
        """Klik baris tabel: gambar trade itu dan gulung layar ke chart."""
        if not str(number).isdigit():
            return None
        draw = self._draw(int(number))
        scroll = rx.call_script(
            f"(() => {{ const el = document.getElementById('{CHART_ID}-top'); "
            "if (el) el.scrollIntoView({block: 'nearest', behavior: 'smooth'}); })()"
        )
        return [scroll] if draw is None else [draw, scroll]

    @rx.event
    def set_snap_text(self, name: str, value: str) -> None:
        if name in ("Snap_Text", "Snap_TF"):
            setattr(self, name, str(value))

    @rx.event
    def snap_go(self):
        """Pakai isian nomor trade dan timeframe. Isian yang salah ditolak dengan pesan, chart lama tetap."""
        text = self.Snap_Text.strip()
        if text and not (text.isascii() and text.isdigit() and len(text) <= 9):
            self.Snap_Error = "Nomor trade diisi angka bulat."
            return None
        try:
            snap.parse_minutes(self.Snap_TF)
        except snap.SnapshotError as exc:
            self.Snap_Error = str(exc)
            return None
        self._snap_tf = self.Snap_TF.strip()
        return self._draw(int(text) if text else None)

    @rx.event
    def snap_auto(self):
        """Kembali ke timeframe otomatis."""
        self._snap_tf = ""
        return self._draw(self.Snap_No or None)

    @rx.event
    def set_wheel(self, value: bool):
        self.Wheel = bool(value)
        return self._draw(self.Snap_No or None)

    @rx.event
    def set_source(self, source: str | list[str]):
        value = source if isinstance(source, str) else (source[0] if source else "")
        if value in ev.SOURCES and value != self.Source:
            self.Source = value
            self.Form = {**self.Form, "symbol": ""}
            return self._refresh()
        return None

    @rx.event
    def pick(self, name: str):
        """Pilih sesi (sumber sesi) atau berkas impor (sumber akun asli)."""
        if self.Source == ev.SOURCE_REAL:
            self.Import = name
        else:
            self.Session = name
        self.Form = {**self.Form, "symbol": ""}
        return self._refresh()

    @rx.event
    def set_field(self, key: str, value: str):
        if key not in ev.DEFAULT_FORM:
            return None
        value = str(value).strip()
        if key in ("side", "symbol") and value == ALL:
            value = ""
        if self.Form.get(key, "") == value:
            return None
        self.Form = {**self.Form, key: value}
        # Modal awal hanya mengubah angka persen; trade yang sedang digambar tetap.
        return self._refresh(keep_trade=key == "capital")

    @rx.event
    def reset_filter(self):
        """Hapus saringan tanggal, sisi, dan simbol. Modal awal tidak dihapus."""
        self.Form = {**ev.DEFAULT_FORM, "capital": self.Form.get("capital", "")}
        self.Rev += 1
        return self._refresh()

    @rx.event
    def set_break_tab(self, tab: str | list[str]) -> None:
        value = tab if isinstance(tab, str) else (tab[0] if tab else "")
        if value in BREAK_TABS:
            self.Break_Tab = value

    # ------------------------------------------------------------------ impor akun asli
    @rx.event
    async def import_upload(self, files: list[rx.UploadFile]):
        """Baca berkas riwayat trade yang diunggah dan simpan isiannya di `runtime/real/`."""
        self.Import_Note, self.Import_Error = "", ""
        if not files:
            return None
        upload = files[0]
        try:
            data = await upload.read()
            name, note = ev.import_file(data, upload.name or "riwayat_trade", real_dir=REAL_DIR)
        except tl.ImportFailed as exc:
            self.Import_Error = str(exc)
            return None
        self.Import, self.Import_Note = name, note
        self.Source = ev.SOURCE_REAL
        self.Form = {**self.Form, "symbol": ""}
        return self._refresh()

    @rx.event
    def delete_import(self):
        """Hapus berkas impor yang sedang dipilih dari `runtime/real/`."""
        if not self.Import:
            return None
        try:
            tl.delete_import(REAL_DIR, self.Import)
        except tl.ImportFailed as exc:
            self.Import_Error = str(exc)
            return None
        self.Import_Note, self.Import_Error = f"Berkas impor '{self.Import}' dihapus.", ""
        self.Import = ""
        return self._refresh()
