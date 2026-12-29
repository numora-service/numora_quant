"""State halaman Execution: penampil sesi paper yang sedang (atau pernah) dijalankan `scripts/run_live.py`.

Halaman ini TIDAK memulai sesi dan TIDAK mengirim order. Ia hanya membaca folder `runtime/live/<sesi>/` sekali
per detik dan mengirim selisihnya ke chart (TradingView Lightweight Charts lewat `assets/numora_live_chart.js`).
Satu-satunya hal yang ditulis dari sini adalah file `KILL` (tombol darurat): selama file itu ada, engine menolak
order pembuka posisi. Semua angka berasal dari `session_view` di `_quant_core_calculation`; tidak ada rumus di sini.
"""

from __future__ import annotations

import json

import reflex as rx

from numora_quant._quant_core_calculation._4_execution_n_paper_trade import session_view as sv
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.journal import DEFAULT_RUNTIME_DIR

CHART_ID = "numora-live-chart"
TABLE_TABS = ["Trade", "Order ditolak", "Jurnal"]
TAIL_BARS = 3  # candle tutup terakhir yang ikut dikirim tiap detik (menutup celah bila satu detik terlewat)
FLAGS = ("Show_Volume", "Show_Equity", "Show_Markers", "Show_Lines")


class Execution_State(rx.State):
    """Pilihan tampilan dan teks status halaman Execution."""

    Sessions: list[str] = []
    Session: str = ""
    Chart_Minutes: str = ""  # kosong = timeframe sesi
    Max_Bars: str = str(sv.DEFAULT_MAX_BARS)
    Show_Volume: bool = True
    Show_Equity: bool = True
    Show_Markers: bool = True
    Show_Lines: bool = True
    Table_Tab: str = TABLE_TABS[0]

    Error: str = ""
    Has_View: bool = False
    Health: str = sv.HEALTH_UNKNOWN
    Synthetic: bool = False
    Kill_File: bool = False
    Chart_Note: str = ""
    Head: dict[str, str] = {}
    Account: dict[str, str] = {}
    Risk: dict[str, str] = {}
    Trade_Rows: list[dict[str, str]] = []
    Rejection_Rows: list[dict[str, str]] = []
    Journal_Rows: list[dict[str, str]] = []

    _chart_key: str = ""  # kunci data yang terakhir dikirim penuh ke chart
    _minutes: int = 0  # timeframe chart yang terakhir sah
    _bars: int = sv.DEFAULT_MAX_BARS

    # ------------------------------------------------------------------ pembantu
    def _scan(self) -> None:
        self.Sessions = [row["name"] for row in sv.list_sessions(DEFAULT_RUNTIME_DIR)]
        if self.Session not in self.Sessions:
            self.Session = self.Sessions[0] if self.Sessions else ""
            self._minutes = 0
            self.Chart_Minutes = ""

    def _clear(self, message: str) -> None:
        self.Has_View = False
        self.Error = message
        self.Head, self.Account, self.Risk = {}, {}, {}
        self.Trade_Rows, self.Rejection_Rows, self.Journal_Rows = [], [], []
        self._chart_key = ""

    def _numbers(self, tf_minutes: int) -> str:
        """Baca input angka bebas. Yang tidak sah tidak dipakai: chart tetap di nilai sah terakhir."""
        problems = []
        text = self.Chart_Minutes.strip()
        if not text:
            self._minutes = tf_minutes
        elif text.isdigit() and int(text) >= tf_minutes and int(text) % tf_minutes == 0:
            self._minutes = int(text)
        else:
            problems.append(
                f"Timeframe chart harus kelipatan {tf_minutes} menit (timeframe sesi), mis. {tf_minutes}, "
                f"{tf_minutes * 3}, {tf_minutes * 12}. Candle yang lebih kecil tidak disimpan sesi."
            )
        if self._minutes < tf_minutes or self._minutes % tf_minutes:
            self._minutes = tf_minutes
        text = self.Max_Bars.strip()
        if text.isdigit() and 10 <= int(text) <= sv.MAX_BARS_LIMIT:
            self._bars = int(text)
        else:
            problems.append(f"Jumlah candle harus angka 10 sampai {sv.MAX_BARS_LIMIT}.")
        return " ".join(problems)

    def _refresh(self, *, full: bool = False, keep_view: bool = False):
        """Baca folder sesi, perbarui teks status, lalu kirim data ke chart (penuh atau selisih)."""
        if not self.Session:
            self._clear(
                "Belum ada sesi di runtime/live. Jalankan `python scripts/run_live.py --mode demo ...` atau "
                "`--mode paper ...` di terminal; perintah lengkapnya ada di kartu penjelasan di bawah."
            )
            return None
        try:
            folder = sv.session_dir(DEFAULT_RUNTIME_DIR, self.Session)  # nama sesi datang dari browser
            tf_minutes = int(sv.load_view(folder, max_bars=10)["identity"]["timeframe_minutes"])
            problems = self._numbers(tf_minutes)
            view = sv.load_view(folder, chart_minutes=self._minutes, max_bars=self._bars)
        except (sv.ViewError, OSError) as exc:
            self._clear(str(exc))
            return None

        fields = sv.display_fields(view)
        self.Head, self.Account, self.Risk = fields["head"], fields["account"], fields["risk"]
        self.Trade_Rows = view["trade_rows"]
        self.Rejection_Rows = view["rejection_rows"]
        self.Journal_Rows = view["journal_rows"]
        self.Health, self.Synthetic, self.Kill_File = view["health"], view["synthetic"], view["kill_file"]
        self.Has_View, self.Error = True, problems
        dropped = view["dropped_candles"]
        self.Chart_Note = (
            f"{dropped} candle chart dibuang karena candle sesi di dalamnya tidak lengkap." if dropped else ""
        )

        flags = "".join("1" if getattr(self, name) else "0" for name in FLAGS)
        view_key = f"{self.Session}|{self._minutes}"
        key = f"{view_key}|{self._bars}|{flags}"
        rows = sv.chart_rows(view)
        payload = {
            "key": key,
            "view_key": view_key,
            "tz_offset_seconds": sv.WITA_OFFSET_SECONDS,
            "markers": sv.chart_markers(view),
            "lines": view["lines"],
            "max_bars": self._bars,
        }
        if full or key != self._chart_key:
            self._chart_key = key
            payload.update(
                candles=rows,
                keep_view=keep_view,
                visible_bars=150,
                options={
                    "volume": self.Show_Volume,
                    "equity": self.Show_Equity,
                    "markers": self.Show_Markers,
                    "lines": self.Show_Lines,
                },
            )
            call = "setData"
        else:
            payload.update(candles=rows[-(TAIL_BARS + 1) :], last_time=rows[-1]["time"] if rows else None)
            call = "update"
        script = (
            f"(window.NumoraLive ? window.NumoraLive.{call}({json.dumps(CHART_ID)}, "
            f"{json.dumps(payload, allow_nan=False)}) : 'need_full')"
        )
        return rx.call_script(script, callback=Execution_State.chart_ack)

    # ------------------------------------------------------------------ kejadian
    @rx.event
    def on_load(self):
        """Halaman dibuka: cari sesi dan kirim data penuh."""
        self._scan()
        return self._refresh(full=True)

    @rx.event
    def tick(self, _value: str = ""):
        """Dipanggil sekali per detik oleh halaman."""
        if not self.Session:
            self._scan()
        return self._refresh()

    @rx.event
    def chart_ack(self, result: str = ""):
        """Jawaban chart. 'need_full' = chart belum memegang data (mis. pustaka baru selesai dimuat)."""
        if result == "need_full":
            self._chart_key = ""

    @rx.event
    def rescan(self):
        """Tombol muat ulang daftar sesi."""
        self._scan()
        return self._refresh(full=True)

    @rx.event
    def set_session(self, name: str):
        self._scan()
        if name not in self.Sessions:
            return self._refresh(full=True)  # nama dari browser yang bukan sesi diabaikan
        self.Session = name
        self.Chart_Minutes = ""
        self._minutes = 0
        return self._refresh(full=True)

    @rx.event
    def set_value(self, name: str, value: str):
        """Input angka bebas (timeframe chart, jumlah candle)."""
        if name in ("Chart_Minutes", "Max_Bars"):
            setattr(self, name, str(value))
            return self._refresh()
        return None

    @rx.event
    def set_flag(self, name: str, value: bool):
        if name in FLAGS:
            setattr(self, name, bool(value))
            return self._refresh(full=True, keep_view=True)
        return None

    @rx.event
    def set_table_tab(self, value: str):
        if value in TABLE_TABS:
            self.Table_Tab = value

    @rx.event
    def toggle_kill(self):
        """Tombol darurat: buat atau hapus file KILL di folder sesi. Tidak menutup posisi yang terbuka."""
        if not self.Session:
            return None
        try:
            path = sv.session_dir(DEFAULT_RUNTIME_DIR, self.Session) / "KILL"
        except sv.ViewError as exc:
            self.Error = str(exc)
            return None
        try:
            if path.exists():
                path.unlink()
            else:
                path.touch()
        except OSError as exc:
            self.Error = f"File KILL tidak bisa diubah: {exc}"
            return None
        return self._refresh()
