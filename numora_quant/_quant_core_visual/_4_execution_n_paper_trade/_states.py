"""State halaman Execution: penampil sesi paper yang sedang (atau pernah) dijalankan `scripts/run_live.py`.

Halaman ini TIDAK mengirim order. Ia membaca folder `runtime/live/<sesi>/` sekali per detik dan mengirim
selisihnya ke chart (TradingView Lightweight Charts lewat `assets/numora_live_chart.js`). Yang ditulis dari sini
hanya file `KILL` (tombol darurat): selama file itu ada, engine menolak order pembuka posisi. Semua angka berasal
dari `session_view` di `_quant_core_calculation`; tidak ada rumus di sini.

Satu-satunya sesi yang bisa dimulai dari halaman ini adalah "pantau pasar" (tombol "Pantau pasar live"): proses
`run_live.py --mode watch` yang hanya menampilkan pasar saat ini, tanpa strategi, tanpa posisi, tanpa order, dan
tidak dihitung sebagai pengujian. Sesi paper dan testnet tetap dimulai dari terminal.
"""

from __future__ import annotations

import json
import time
from typing import Any

import reflex as rx

from numora_quant._quant_core_calculation._2_strategy import chart_indicators as ci
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import sim_view as sim
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import live_indicators as li
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import live_profile as lp
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import ml_view as mv
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import session_view as sv
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import trade_flow as tf
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import watch as wt
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.cli import WATCH_SESSION
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.journal import DEFAULT_RUNTIME_DIR

CHART_ID = "numora-live-chart"
INDICATOR_TABS = ["Profil harian", "Volatilitas ML"]
TABLE_TABS = ["Trade", "Order ditolak", "Jurnal"]
TAIL_BARS = 3  # candle tutup terakhir yang ikut dikirim tiap detik (menutup celah bila satu detik terlewat)
VISIBLE_BARS = 150  # candle yang terlihat saat chart dibuka
FOOTPRINT_VISIBLE_BARS = 12  # saat Footprint menyala: candle harus lebar supaya selnya terbaca
MAX_FOOTPRINT_RATIO = 100.0
FLAGS = (
    "Show_Volume",
    "Show_Equity",
    "Show_Markers",
    "Show_Lines",
    "Show_VP",
    "Show_TPO",
    "Show_Levels",
    "Show_Delta",
    "Show_Footprint",
    "Show_ML_Bounds",
    "Wheel_Zoom",
    "Show_Countdown",
)
# Sesudah sekian candle baru, chart dibangun ulang sekali (posisi gulir dipertahankan): chart membuang candle lama
# saat melewati "Jumlah candle", sedangkan garis indikator hanya bisa dipotong lewat kiriman penuh.
INDICATOR_REBUILD_BARS = 40
CHART_HEIGHT = 520  # tinggi chart dalam piksel; Footprint butuh ruang tegak supaya angka tiap baris harga terbaca
FOOTPRINT_CHART_HEIGHT = 860
INDICATOR_PANE_HEIGHT = 90  # tambahan tinggi untuk tiap indikator berpanel sendiri, supaya panel harga tidak terjepit
INDICATOR_NOTE = (
    "Indikator dihitung dari candle yang dimuat chart (Jumlah candle) dan ikut bergerak bersama candle berjalan. "
    "Ini hanya tampilan: tidak ada order dan bukan pengujian."
)
VALUES = ("Chart_Minutes", "Max_Bars", "Profile_Ticks", "VA_Percent", "FP_Ticks", "FP_Ratio")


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
    Show_VP: bool = True  # Volume Profile harian
    Show_TPO: bool = True  # TPO harian
    Show_Levels: bool = True  # garis POC, VAH, VAL
    Show_Delta: bool = True  # panel volume delta
    Show_Footprint: bool = False  # footprint per candle (mengubah tampilan candle, jadi bawaan mati)
    Show_ML_Bounds: bool = False  # garis batas besar gerak ML (bawaan mati; bukan target harga)
    # Roda mouse di atas chart melebarkan dan menyempitkan candle seperti TradingView (permintaan pemilik 30 Des
    # 2026). Dimatikan: roda mouse menggulir halaman walau kursor di atas chart.
    Wheel_Zoom: bool = True
    # Sisa waktu sampai candle berjalan tutup, di bawah label harga terakhir seperti TradingView (permintaan pemilik
    # 2 Jan 2027). Hanya tampil selama proses sesi berjalan.
    Show_Countdown: bool = True
    Indicator_Tab: str = INDICATOR_TABS[0]
    FP_Ticks: str = str(tf.DEFAULT_TICKS_PER_ROW)
    FP_Ratio: str = f"{tf.DEFAULT_RATIO:g}"
    Profile_Ticks: str = str(lp.DEFAULT_TICKS_PER_ROW)
    VA_Percent: str = str(lp.DEFAULT_VA_PERCENT)
    Table_Tab: str = TABLE_TABS[0]

    # Indikator chart (tombol Indikator): katalog dan mesin yang sama dengan chart Simulasi, lihat `live_indicators`.
    Legend: list[dict[str, str]] = []
    Legend_Open: bool = True
    Picker_Open: bool = False
    Search: str = ""
    Listing: list[dict[str, str]] = []
    Edit_Id: str = ""
    Edit: dict[str, str] = {}
    Edit_Fields: list[dict[str, str]] = []
    Edit_Error: str = ""
    Indicator_Error: str = ""
    Chart_Height: str = f"{CHART_HEIGHT}px"
    Saved_Indicators: str = rx.LocalStorage("", name="numora_live_indicators_v1")

    Watch_Running: bool = False  # proses "pantau pasar" sedang berjalan
    Watch_Starting: bool = False  # tombol sudah ditekan, candle pertama belum sampai
    Watch_Note: str = ""

    Error: str = ""
    Has_View: bool = False
    Health: str = sv.HEALTH_UNKNOWN
    Synthetic: bool = False
    Kill_File: bool = False
    Chart_Note: str = ""
    Profile_Note: str = ""
    Footprint_Note: str = ""
    Head: dict[str, str] = {}
    Account: dict[str, str] = {}
    Risk: dict[str, str] = {}
    ML: dict[str, str] = {}
    Trade_Rows: list[dict[str, str]] = []
    Rejection_Rows: list[dict[str, str]] = []
    Journal_Rows: list[dict[str, str]] = []

    _chart_key: str = ""  # kunci data yang terakhir dikirim penuh ke chart
    _minutes: int = 0  # timeframe chart yang terakhir sah
    _bars: int = sv.DEFAULT_MAX_BARS
    _ticks: int = lp.DEFAULT_TICKS_PER_ROW  # tick per baris yang terakhir sah
    _va: int = lp.DEFAULT_VA_PERCENT
    _profile_key: str = ""  # sidik profil yang terakhir dikirim ke chart
    _fp_ticks: int = tf.DEFAULT_TICKS_PER_ROW  # tick per baris footprint yang terakhir sah
    _fp_ratio: float = tf.DEFAULT_RATIO
    _fp_setting: str = ""  # pengaturan footprint yang terakhir dikirim (ganti = kirim semua footprint)
    _fp_marks: dict[int, int] = {}  # sidik tiap footprint yang sudah dikirim ke chart (waktu candle -> sidik)
    _sent_last: int = -1  # waktu candle terakhir yang dikirim ke chart (-1 = kiriman terakhir kosong)
    _sent_dropped: int = 0  # jumlah candle dibuang pada kiriman terakhir
    _active: list[dict[str, Any]] = []  # indikator terpasang (`sim.new_item`)
    _restored: bool = False  # simpanan browser sudah dibaca di sesi halaman ini
    _ind_stamp: str = ""  # sidik candle saat profil session dan skrip terakhir dikirim
    _ind_full_time: int = -1  # waktu candle terakhir saat chart terakhir dibangun penuh
    _watch_since: float = 0.0  # jam tombol Pantau ditekan; denyut sesi yang lebih baru dari ini = sesi baru

    # ------------------------------------------------------------------ pembantu
    def _scan(self) -> None:
        self.Sessions = [row["name"] for row in sv.list_sessions(DEFAULT_RUNTIME_DIR)]
        if self.Session not in self.Sessions:
            self.Session = self.Sessions[0] if self.Sessions else ""
            self._minutes = 0
            self.Chart_Minutes = ""

    def _watch_poll(self) -> bool:
        """Perbarui keadaan proses pantau. True = sesi pantau baru siap dan baru saja dipilih."""
        try:
            state = wt.status(DEFAULT_RUNTIME_DIR, WATCH_SESSION)
        except wt.WatchError:
            return False
        self.Watch_Running = bool(state["running"])
        if not self.Watch_Starting:
            return False
        if not state["running"]:  # proses mati sebelum candle pertama: tampilkan keluarannya
            self.Watch_Starting = False
            self.Watch_Note = "Pantau pasar berhenti sebelum mulai. " + (state["log"] or "Tidak ada keterangan.")
            return False
        beat = DEFAULT_RUNTIME_DIR / WATCH_SESSION / "live.json"
        try:
            ready = beat.stat().st_mtime >= self._watch_since
        except OSError:
            ready = False
        if not ready:
            return False
        self.Watch_Starting = False
        self.Watch_Note = ""
        self.Sessions = [row["name"] for row in sv.list_sessions(DEFAULT_RUNTIME_DIR)]
        if WATCH_SESSION not in self.Sessions:
            return False
        self.Session = WATCH_SESSION
        self.Chart_Minutes = ""
        self._minutes = 0
        return True

    def _clear(self, message: str) -> None:
        self.Has_View = False
        self.Error = message
        self.Head, self.Account, self.Risk, self.ML = {}, {}, {}, {}
        self.Trade_Rows, self.Rejection_Rows, self.Journal_Rows = [], [], []
        self._chart_key = ""
        self.Profile_Note = ""
        self.Footprint_Note = ""

    def _indicators(self, view: dict, first_pane: int, *, light_only: bool) -> dict[str, Any]:
        """Hitung indikator terpasang. Kegagalan apa pun ditulis sebagai pesan; chart candle tetap jalan."""
        empty: dict[str, Any] = {"legend": [], "overlays": [], "drawings": [], "ranges": [], "notes": []}
        if not self._active:
            self.Indicator_Error = ""
            return empty
        try:
            drawn = li.draw(view, self._active, first_pane=first_pane, light_only=light_only)
        except Exception as exc:  # skrip pemilik dan data sesi bisa gagal dengan cara apa pun
            self.Indicator_Error = f"Indikator tidak bisa dihitung ({type(exc).__name__}: {exc})."
            return empty
        self.Indicator_Error = ""
        return drawn

    def _set_legend(self, legend: list[dict[str, Any]]) -> None:
        rows = [
            {
                "id": str(row["id"]),
                "title": str(row["title"]),
                "detail": str(row["detail"]),
                "color": str(row["color"]),
                "visible": "1" if row["visible"] else "0",
                "settings": "1" if row["settings"] else "0",
                "problem": "1" if row["problem"] else "0",
            }
            for row in legend
        ]
        if rows != self.Legend:
            self.Legend = rows

    def _list(self) -> None:
        """Daftar indikator untuk kotak pilih. Indikator sekali-pasang yang sudah terpasang ditandai."""
        used = {item["key"] for item in self._active}
        rows, group = [], ""
        for row in li.listing(self.Search):
            taken = ci.get(row["key"]).single and row["key"] in used
            rows.append({**row, "first": "1" if row["group"] != group else "0", "taken": "1" if taken else "0"})
            group = row["group"]
        self.Listing = rows

    def _edit(self, item_id: str) -> None:
        """Buka panel setting untuk indikator `item_id`; tutup bila indikatornya sudah tidak ada."""
        item = next((row for row in self._active if row["id"] == item_id), None)
        if item is None:
            self.Edit_Id, self.Edit, self.Edit_Fields, self.Edit_Error = "", {}, [], ""
            return
        self.Edit_Id = item_id
        self.Edit = {**sim.about(item["key"]), "title": ci.get(item["key"]).label(item["params"])}
        self.Edit_Fields = sim.edit_fields(item)
        self.Edit_Error = ""

    def _changed(self):
        """Daftar indikator berubah: simpan di browser lalu gambar ulang (posisi gulir dipertahankan)."""
        self.Saved_Indicators = json.dumps(
            [
                {"key": item["key"], "params": item["params"], "visible": item.get("visible", True)}
                for item in self._active
            ]
        )
        if not self._active:
            self.Legend = []
        return self._refresh(full=True, keep_view=True)

    def _restore(self) -> None:
        """Baca indikator yang disimpan browser (sekali per halaman dibuka)."""
        if self._restored:
            return
        self._restored = True
        if self._active or not self.Saved_Indicators:
            return
        try:
            self._active = li.clean_items(json.loads(self.Saved_Indicators))
        except (ValueError, TypeError):
            self._active = []

    def _numbers(self, identity: dict, has_base: bool) -> str:
        """Baca input angka bebas. Yang tidak sah tidak dipakai: chart tetap di nilai sah terakhir."""
        problems = []
        symbol = str(identity["symbol"])
        self._minutes, problem = sv.pick_chart_minutes(
            self.Chart_Minutes,
            self._minutes,
            tf_minutes=int(identity["timeframe_minutes"]),
            base_minutes=int(identity["base_minutes"]),
            has_base=has_base,
        )
        if problem:
            problems.append(problem)
        number = sv.whole_number(self.Max_Bars)
        if number is not None and 10 <= number <= sv.MAX_BARS_LIMIT:
            self._bars = number
        else:
            problems.append(f"Jumlah candle harus angka 10 sampai {sv.MAX_BARS_LIMIT}.")
        number = sv.whole_number(self.Profile_Ticks)
        try:
            if number is None:
                raise lp.ProfileError("Tick per baris harus angka bulat (paling banyak 9 digit).")
            lp.row_size(symbol, number)
            self._ticks = number
        except lp.ProfileError as exc:
            problems.append(str(exc))
        number = sv.whole_number(self.VA_Percent)
        if number is not None and 1 <= number <= 100:
            self._va = number
        else:
            problems.append("Value area harus angka 1 sampai 100 (persen).")
        number = sv.whole_number(self.FP_Ticks)
        try:
            if number is None:
                raise lp.ProfileError("Tick per baris footprint harus angka bulat (paling banyak 9 digit).")
            lp.row_size(symbol, number)
            self._fp_ticks = number
        except lp.ProfileError as exc:
            problems.append(f"Footprint: {exc}")
        try:
            ratio = float(self.FP_Ratio.strip().replace(",", "."))
            tf.check_settings(tf.STORE_STEP, ratio)
            if ratio > MAX_FOOTPRINT_RATIO:
                raise ValueError
            self._fp_ratio = ratio
        except (ValueError, OverflowError, tf.FlowError):
            problems.append(f"Perbandingan imbalance harus angka 1 sampai {MAX_FOOTPRINT_RATIO:g}, mis. 3 atau 2,5.")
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
            head = sv.load_view(folder, max_bars=10)
            problems = self._numbers(head["identity"], head["has_base"])
            want_profile = self.Show_VP or self.Show_TPO
            view = sv.load_view(
                folder,
                chart_minutes=self._minutes,
                max_bars=self._bars,
                profile_ticks=self._ticks if want_profile else None,
                va_percent=self._va,
                footprint_ticks=self._fp_ticks if self.Show_Footprint else None,
                footprint_ratio=self._fp_ratio,
            )
        except (sv.ViewError, OSError) as exc:
            self._clear(str(exc))
            return None

        fields = sv.display_fields(view)
        self.Head, self.Account, self.Risk = fields["head"], fields["account"], fields["risk"]
        ml_snap = mv.load_ml_for_view(view)
        self.ML = mv.display_ml_fields(ml_snap)
        self.Trade_Rows = view["trade_rows"]
        self.Rejection_Rows = view["rejection_rows"]
        self.Journal_Rows = view["journal_rows"]
        self.Health, self.Synthetic, self.Kill_File = view["health"], view["synthetic"], view["kill_file"]
        errors = (problems, view["profile_error"], view["footprint_error"])
        self.Has_View, self.Error = True, " ".join(part for part in errors if part)
        self.Profile_Note = view["profile_note"]
        self.Footprint_Note = view["footprint_note"]
        self.Chart_Note = view["chart_note"]
        dropped = view["dropped_candles"]

        flags = "".join("1" if getattr(self, name) else "0" for name in FLAGS)
        view_key = f"{self.Session}|{self._minutes}"
        rows = sv.chart_rows(view)
        # Indikator: garis ringan dihitung tiap detik; profil session dan skrip hanya saat candle bertambah.
        first_pane = int(self.Show_Equity) + int(self.Show_Delta)
        stamp = li.stamp(view) if self._active else ""
        heavy_due = stamp != self._ind_stamp
        drawn = self._indicators(view, first_pane, light_only=not (full or heavy_due))
        scripts = any(ci.get(item["key"]).kind == ci.KIND_SCRIPT and item.get("visible", True) for item in self._active)
        profiles_on = any(
            ci.get(item["key"]).kind == ci.KIND_SESSION and item.get("visible", True) for item in self._active
        )
        settings = json.dumps(self._active, sort_keys=True)
        # Susunan garis dari hitungan ringan tidak memuat skrip, jadi kunci memakai daftar terpasang + panel awal.
        key = f"{view_key}|{self._bars}|{flags}|{first_pane}|{settings}"
        last_time = rows[-1]["time"] if rows else -1
        grown = (
            self._ind_full_time >= 0
            and self._minutes > 0
            and bool(self._active)
            and ((last_time - self._ind_full_time) // (self._minutes * 60) >= INDICATOR_REBUILD_BARS)
        )
        rebuild = key == self._chart_key and not full and (grown or (scripts and heavy_due))
        profile_key = f"{self._ticks}|{self._va}|{sv.profile_key(view)}"
        fp_setting = f"{self._fp_ticks}|{self._fp_ratio}"
        fp_marks = sv.footprint_marks(view)
        base_lines = list(view["lines"]) if self.Show_Lines else []
        ml_lines = list(ml_snap["lines"]) if self.Show_ML_Bounds else []
        payload = {
            "key": key,
            "view_key": view_key,
            "tz_offset_seconds": sv.WITA_OFFSET_SECONDS,
            "markers": sv.chart_markers(view),
            "lines": base_lines + ml_lines,
            # Kotak posisi ikut saklar "Garis posisi". None menghapus kotak yang lama.
            "position": sv.chart_position(view) if self.Show_Lines else None,
            "max_bars": self._bars,
            # Hitung mundur hanya untuk sesi yang prosesnya hidup; sesi berhenti tidak punya candle berjalan.
            "countdown": self.Show_Countdown and view["health"] == sv.HEALTH_RUNNING,
        }
        # Kiriman ekor hanya menambah dan menimpa. Bila yang berubah lebih dari ekornya (tab tertidur, candle
        # terlewat baru terisi, kelompok dibuang), kirim data penuh sambil mempertahankan posisi gulir.
        stale = not sv.tail_is_enough(
            rows, None if self._sent_last < 0 else self._sent_last, self._sent_dropped, dropped, TAIL_BARS
        )
        self._sent_last, self._sent_dropped = (rows[-1]["time"] if rows else -1), dropped
        if full or key != self._chart_key or stale or rebuild:
            keep_view = keep_view or ((stale or rebuild) and not full and key == self._chart_key)
            if not (full or heavy_due):  # kiriman penuh selalu membawa profil session dan skrip
                drawn = self._indicators(view, first_pane, light_only=False)
            self._set_legend(drawn["legend"])
            self._ind_stamp, self._ind_full_time = stamp, last_time
            own_panes = max((int(row["pane"]) for row in drawn["overlays"]), default=0) - first_pane
            height = FOOTPRINT_CHART_HEIGHT if self.Show_Footprint else CHART_HEIGHT
            height = f"{height + INDICATOR_PANE_HEIGHT * max(own_panes, 0)}px"
            if height != self.Chart_Height:
                self.Chart_Height = height
            self._chart_key = key
            self._profile_key = profile_key
            self._fp_setting, self._fp_marks = fp_setting, fp_marks
            payload.update(
                candles=rows,
                profiles=sv.chart_profiles(view),
                footprints=sv.chart_footprints(view),
                chart_seconds=self._minutes * 60,
                overlays=drawn["overlays"],
                drawings=drawn["drawings"],
                ranges=drawn["ranges"],
                keep_view=keep_view,
                visible_bars=FOOTPRINT_VISIBLE_BARS if self.Show_Footprint else VISIBLE_BARS,
                options={
                    "volume": self.Show_Volume,
                    "equity": self.Show_Equity,
                    "markers": self.Show_Markers,
                    "lines": self.Show_Lines or self.Show_ML_Bounds,
                    "vp": self.Show_VP,
                    "tpo": self.Show_TPO,
                    "levels": self.Show_Levels,
                    "delta": self.Show_Delta,
                    "footprint": self.Show_Footprint,
                    "footprint_ticks": self._fp_ticks,
                    "wheel": self.Wheel_Zoom,
                    "ranges": profiles_on,  # profil session (indikator) digambar lapis profil rentang
                },
            )
            call = "setData"
        else:
            payload.update(candles=rows[-(TAIL_BARS + 1) :], last_time=rows[-1]["time"] if rows else None)
            if profile_key != self._profile_key:  # profil hanya berubah sekali per candle dasar
                self._profile_key = profile_key
                payload.update(profiles=sv.chart_profiles(view))
            if fp_setting != self._fp_setting:  # tinggi baris atau perbandingan berganti: semua footprint berubah
                payload.update(footprints=sv.chart_footprints(view), footprint_ticks=self._fp_ticks)
            else:  # biasanya hanya candle yang sedang berjalan; tambalan dan penghapusan ikut terkirim
                changed, gone = sv.footprint_changes(view, self._fp_marks, fp_marks)
                if changed:
                    payload.update(footprint_tail=changed)
                if gone:
                    payload.update(footprint_drop=gone)
            self._fp_setting, self._fp_marks = fp_setting, fp_marks
            if self._active:
                payload.update(overlay_tail=li.tails(drawn, TAIL_BARS + 1))
                if heavy_due:  # candle dasar bertambah: profil session ikut diperbarui, legenda ikut keterangannya
                    self._ind_stamp = stamp
                    self._set_legend(drawn["legend"])
                    if profiles_on:
                        payload.update(ranges=drawn["ranges"])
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
        self._watch_poll()
        self._restored = False
        self._restore()
        return self._refresh(full=True)

    @rx.event
    def tick(self, _value: str = ""):
        """Dipanggil sekali per detik oleh halaman."""
        if not self.Session:
            self._scan()
        return self._refresh(full=True) if self._watch_poll() else self._refresh()

    @rx.event
    def start_watch(self):
        """Tombol "Pantau pasar live": mulai proses yang hanya menampilkan pasar saat ini (tanpa order)."""
        self.Watch_Note = ""
        self._watch_since = time.time()
        try:
            state = wt.start(DEFAULT_RUNTIME_DIR, WATCH_SESSION)
        except wt.WatchError as exc:
            self.Watch_Note = str(exc)
            return None
        self.Watch_Running = True
        if state.get("started"):
            self.Watch_Starting = True
            self.Watch_Note = "Mengunduh candle 3 hari terakhir lalu menyambung ke Binance. Biasanya di bawah 30 detik."
            return None
        self._watch_since = 0.0  # sudah berjalan sejak tadi: langsung tampilkan
        self.Watch_Starting = True
        return self._refresh(full=True) if self._watch_poll() else None

    @rx.event
    def stop_watch(self):
        """Tombol "Hentikan pantau": hentikan proses pantau pasar. Sesi lain tidak disentuh."""
        try:
            wt.stop(DEFAULT_RUNTIME_DIR, WATCH_SESSION)
        except wt.WatchError as exc:
            self.Watch_Note = str(exc)
            return None
        self.Watch_Starting = False
        self.Watch_Running = False
        self.Watch_Note = "Pantau pasar dihentikan. Chart tetap menampilkan candle terakhir yang tersimpan."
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
        """Input angka bebas (timeframe chart, jumlah candle, tick per baris, value area, footprint)."""
        if name in VALUES:
            setattr(self, name, str(value))
            return self._refresh()
        return None

    @rx.event
    def set_flag(self, name: str, value: bool):
        if name in FLAGS:
            setattr(self, name, bool(value))
            # Footprint butuh candle lebar: saat dinyalakan atau dimatikan, jumlah candle terlihat ikut diatur
            # ulang. Pilihan lain mempertahankan posisi gulir.
            return self._refresh(full=True, keep_view=name != "Show_Footprint")
        return None

    # ------------------------------------------------------------------ kejadian: indikator chart
    @rx.event
    def set_picker(self, value: bool):
        self.Picker_Open = bool(value)
        if value:
            self.Search = ""
            self._list()

    @rx.event
    def set_search(self, value: str):
        self.Search = value
        self._list()

    @rx.event
    def add(self, key: str):
        """Pilih satu indikator dari daftar: langsung terpasang dengan angka bawaan."""
        self.Picker_Open = False
        if not li.available(key):
            self.Indicator_Error = "Indikator itu tidak tersedia di chart live."
            return None
        if len(self._active) >= li.MAX_ITEMS:
            self.Indicator_Error = f"Paling banyak {li.MAX_ITEMS} indikator di chart live. Hapus satu dulu."
            return None
        try:
            item = sim.new_item(key, self._active)
        except ci.IndicatorError as exc:
            self.Indicator_Error = str(exc)
            return None
        self._active = [*self._active, item]
        self._list()
        if ci.get(key).params:
            self._edit(item["id"])
        return self._changed()

    @rx.event
    def toggle(self, item_id: str):
        """Ikon mata: sembunyikan atau tampilkan lagi tanpa menghapus setting."""
        self._active = [
            {**item, "visible": not item.get("visible", True)} if item["id"] == item_id else item
            for item in self._active
        ]
        return self._changed()

    @rx.event
    def toggle_legend(self):
        """Panah di bawah legenda: lipat atau buka daftar indikator."""
        self.Legend_Open = not self.Legend_Open

    @rx.event
    def remove(self, item_id: str):
        self._active = [item for item in self._active if item["id"] != item_id]
        if self.Edit_Id == item_id:
            self._edit("")
        self._list()
        return self._changed()

    @rx.event
    def edit(self, item_id: str):
        """Ikon gerigi: buka atau tutup panel setting indikator itu."""
        self._edit("" if self.Edit_Id == item_id else item_id)

    @rx.event
    def close_edit(self):
        self._edit("")

    @rx.event
    def set_field(self, key: str, value: str):
        self.Edit_Fields = [{**row, "value": value} if row["key"] == key else row for row in self.Edit_Fields]

    @rx.event
    def set_switch(self, key: str, value: bool):
        self.Edit_Fields = [
            {**row, "value": "1" if value else "0"} if row["key"] == key else row for row in self.Edit_Fields
        ]

    def _apply(self, values: dict[str, Any]):
        try:
            self._active = sim.with_params(self._active, self.Edit_Id, values)
        except ci.IndicatorError as exc:
            self.Edit_Error = str(exc)
            return None
        self._edit(self.Edit_Id)
        return self._changed()

    @rx.event
    def apply_edit(self):
        """Tombol Terapkan: angka diperiksa dulu; yang di luar batas ditolak dengan pesan."""
        return self._apply({row["key"]: row["value"] for row in self.Edit_Fields})

    @rx.event
    def reset_edit(self):
        """Tombol Bawaan: kembalikan semua angka indikator ini ke nilai bawaan."""
        return self._apply({})

    @rx.event
    def set_indicator_tab(self, value: str):
        if value in INDICATOR_TABS:
            self.Indicator_Tab = value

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
