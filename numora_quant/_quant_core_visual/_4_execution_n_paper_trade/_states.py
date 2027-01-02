"""State halaman Execution: penampil sesi paper yang sedang (atau pernah) dijalankan `scripts/run_live.py`.

State ini TIDAK mengirim order (tiket order manual punya state sendiri di `_order_states.py`). Ia membaca
folder `runtime/live/<sesi>/` sekali per detik dan mengirim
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

from numora_quant._quant_core_calculation._1_data_n_research.io import coin_store
from numora_quant._quant_core_calculation._2_strategy import chart_indicators as ci
from numora_quant._quant_core_calculation._3_backtest_n_optimizing import sim_view as sim
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import live_indicators as li
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import live_presets as presets
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import live_profile as lp
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import ml_view as mv
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import session_view as sv
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import trade_flow as tf
from numora_quant._quant_core_calculation._4_execution_n_paper_trade import watch as wt
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.cli import WATCH_SESSION
from numora_quant._quant_core_calculation._4_execution_n_paper_trade.journal import DEFAULT_RUNTIME_DIR
from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.research_chart_opt import Chart_State
from numora_quant._quant_core_visual._2_strategy._sim_states import chart_script

CHART_ID = "numora-live-chart"
RANGE_EVENT_ID = f"{CHART_ID}-range-event"  # tombol tersembunyi yang diklik chart saat profil rentang selesai diseret
RANGE_KEY = "range"
TOOL_RANGE = "range"
GENERAL_TABS = ["Level", "Simpan"]  # sub-tab kartu Umum di dock Setting
SESSION_KEY = "session"
CVD_KEY = "cvd"
# Lencana di samping tombol Setting: (teks, saklar profil session yang menyalakannya).
BADGES = (
    ("FP session", ("fp_session",)),
    ("TPO", ("tpo",)),
    ("VP", ("vp",)),
    ("Delta", ("delta",)),
    ("Open", ("open_line",)),
)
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
# Profil harian bawaan halaman ini (saklar Volume Profile, TPO, garis level, tick per baris, value area) dihapus
# 3 Jan 2027 atas permintaan pemilik: profil sekarang hanya dari Indikator profil. Simpanan lama yang masih memuat
# kunci itu tetap terbaca; kuncinya diabaikan.
VALUES = ("Chart_Minutes", "Max_Bars", "FP_Ticks", "FP_Ratio")
# Mode Riwayat: saklar halaman Volume dan Volume Delta dipasang sebagai indikator chart bebas dengan id ini, dan
# tidak ikut ditulis di legenda (saklarnya tetap di bar Setting chart).
HISTORY_OWN = "live-"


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
    Show_Delta: bool = True  # panel volume delta
    Show_Footprint: bool = False  # footprint per candle (mengubah tampilan candle, jadi bawaan mati)
    Show_ML_Bounds: bool = False  # garis batas besar gerak ML (bawaan mati; bukan target harga)
    # Roda mouse di atas chart melebarkan dan menyempitkan candle seperti TradingView (permintaan pemilik 30 Des
    # 2026). Dimatikan: roda mouse menggulir halaman walau kursor di atas chart.
    Wheel_Zoom: bool = True
    # Sisa waktu sampai candle berjalan tutup, di bawah label harga terakhir seperti TradingView (permintaan pemilik
    # 2 Jan 2027). Hanya tampil selama proses sesi berjalan.
    Show_Countdown: bool = True
    # Dock Setting (tata letak sama dengan Setting chart Simulasi): enam kartu di tepi bawah layar.
    Dock_Open: bool = False
    ML_Open: bool = False  # panel Indikator ML (tombol di bar atas chart)
    General_Tab: str = GENERAL_TABS[0]
    Profile: dict[str, str] = {}  # setting profil session (indikator `session`) sebagai teks, untuk saklar dan kotak
    Profile_Rev: int = 0  # dinaikkan agar kotak angka dibuat ulang setelah isian ditolak
    Profile_Error: str = ""
    Badges: list[str] = []
    Cvd_On: bool = False
    Cvd_Reset: bool = True
    FP_Ticks: str = str(tf.DEFAULT_TICKS_PER_ROW)
    FP_Ratio: str = f"{tf.DEFAULT_RATIO:g}"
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
    # Pilihan tampilan chart (saklar dan angka) diingat browser, supaya tidak kembali ke bawaan tiap halaman dibuka.
    Saved_Chart: str = rx.LocalStorage("", name="numora_live_chart_v1")
    # Pola Simpan tab Research: Simpan otomatis (bawaan menyala, karena indikator live memang selalu diingat
    # browser sejak pertama ada), tombol Simpan, dan Reset.
    Auto_Save: str = rx.LocalStorage("True", name="numora_live_autosave")
    Save_Notice: str = ""
    # Setting BERNAMA (permintaan pemilik 2 Jan 2027): seluruh isi dock + indikator, lihat `live_presets`.
    Sets: list[str] = []
    Set_Name: str = ""
    Set_Error: str = ""
    Set_Notice: str = ""

    Watch_Running: bool = False  # proses "pantau pasar" sedang berjalan
    Watch_Starting: bool = False  # tombol sudah ditekan, candle pertama belum sampai
    Watch_Note: str = ""

    Error: str = ""
    Has_View: bool = False
    Health: str = sv.HEALTH_UNKNOWN
    Synthetic: bool = False
    Kill_File: bool = False
    Chart_Note: str = ""
    # Profil rentang (alat seret di chart) dan mode Riwayat (tanggal pilihan navigator, bukan candle live).
    Tool: str = ""
    History: str = ""  # keterangan tanggal yang sedang dilihat; kosong = chart mengikuti live
    History_Error: str = ""
    History_Notes: list[str] = []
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
    _history: list[int] = []  # jendela mode Riwayat [awal, akhir) milidetik; kosong = chart mengikuti live
    _history_sig: str = ""  # sidik pilihan saat chart Riwayat terakhir digambar
    _symbol: str = ""  # simbol sesi yang sedang tampil (untuk mode Riwayat)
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
        self.Footprint_Note = ""

    def _indicators(self, view: dict, first_pane: int, *, light_only: bool) -> dict[str, Any]:
        """Hitung indikator terpasang. Kegagalan apa pun ditulis sebagai pesan; chart candle tetap jalan."""
        empty: dict[str, Any] = {
            "legend": [], "overlays": [], "drawings": [], "ranges": [], "opens": [], "notes": [], "session_gap": 0,
            "session_gap_start": 0, "session_gap_end": 0,
        }  # fmt: skip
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

    def _item(self, key: str) -> dict[str, Any] | None:
        """Indikator terpasang pertama dengan kunci `key`."""
        return next((item for item in self._active if item["key"] == key), None)

    def _session_params(self) -> dict[str, Any]:
        """Setting profil session yang berlaku. Belum terpasang = angka bawaan dengan semua bagian mati, supaya
        saklar di dock menunjukkan apa yang benar-benar digambar."""
        session = self._item(SESSION_KEY)
        if session is not None:
            return dict(session["params"])
        return {**ci.get(SESSION_KEY).defaults(), **dict.fromkeys(sim.SESSION_PARTS, False), "open_line": False}

    def _sync_dock(self) -> None:
        """Isi dock Setting dari indikator terpasang, supaya dock, legenda, dan chart menunjukkan hal yang sama."""
        session = self._item(SESSION_KEY)
        fields = sim.edit_fields({"key": SESSION_KEY, "params": self._session_params()})
        self.Profile = {row["key"]: row["value"] for row in fields}
        shown = session is not None and bool(session.get("visible", True))
        badges = [text for text, names in BADGES if shown and any(self.Profile.get(name) == "1" for name in names)]
        cvd = self._item(CVD_KEY)
        self.Cvd_On = cvd is not None and bool(cvd.get("visible", True))
        self.Cvd_Reset = bool(cvd["params"].get("reset", True)) if cvd is not None else True
        if self.Show_Footprint:
            badges = ["Footprint", *badges]
        self.Badges = [*badges, "CVD"] if self.Cvd_On else badges

    def _set_profile(self, key: str, value: Any):
        """Ganti satu setting profil session lalu gambar ulang. Profil yang belum terpasang dipasang sekalian."""
        session = self._item(SESSION_KEY)
        try:
            params = ci.get(SESSION_KEY).clean({**self._session_params(), key: value})
            if session is None:
                self._active = [*self._active, sim.new_item(SESSION_KEY, self._active, params)]
            else:
                self._active = [
                    {**item, "params": params, "visible": True} if item["id"] == session["id"] else item
                    for item in self._active
                ]
        except ci.IndicatorError as exc:
            self.Profile_Error = str(exc)
            self.Profile_Rev += 1
            return None
        self.Profile_Error = ""
        self._list()
        return self._changed()

    def _set_cvd(self, visible: bool, reset: bool):
        cvd = self._item(CVD_KEY)
        try:
            if cvd is None:
                item = sim.new_item(CVD_KEY, self._active, {"reset": reset})
                self._active = [*self._active, {**item, "visible": visible}]
            else:
                self._active = [{**row, "visible": visible} if row["id"] == cvd["id"] else row for row in self._active]
                self._active = sim.with_params(self._active, cvd["id"], {"reset": reset})
        except ci.IndicatorError as exc:
            self.Profile_Error = str(exc)
            return None
        self.Profile_Error = ""
        self._list()
        return self._changed()

    def _store_items(self, force: bool = False) -> None:
        """Dock disamakan dengan indikator terpasang; disimpan di browser bila Simpan otomatis menyala atau `force`."""
        self._sync_dock()
        if force or self.Auto_Save == "True":
            self.Saved_Indicators = json.dumps(presets.pack_items(self._kept()))
        if not self._active:
            self.Legend = []

    def _kept(self) -> list[dict[str, Any]]:
        """Indikator yang ikut disimpan. Profil rentang tidak: letaknya terikat tanggal yang sedang tampil."""
        return [item for item in self._active if item["key"] != RANGE_KEY]

    def _changed(self):
        """Daftar indikator berubah: simpan di browser lalu gambar ulang (posisi gulir dipertahankan)."""
        self._store_items()
        return self._refresh(full=True, keep_view=True)

    def _snapshot(self) -> dict[str, bool | str]:
        """Pilihan tampilan chart saat ini: saklar (`FLAGS`) dan isian angka (`VALUES`)."""
        out: dict[str, bool | str] = {name: bool(getattr(self, name)) for name in FLAGS}
        out.update({name: str(getattr(self, name)) for name in VALUES})
        return out

    def _apply_snapshot(self, data: Any) -> None:
        """Pasang pilihan tampilan dari simpanan. Nama yang tidak dikenal atau bentuknya salah diabaikan."""
        if not isinstance(data, dict):
            return
        for name in FLAGS:
            if isinstance(data.get(name), bool):
                setattr(self, name, data[name])
        for name in VALUES:
            if isinstance(data.get(name), str):
                setattr(self, name, data[name])

    def _remember(self, force: bool = False) -> None:
        """Pilihan tampilan diingat browser bila Simpan otomatis menyala atau `force` (ditulis hanya bila berubah)."""
        if not force and self.Auto_Save != "True":
            return
        text = json.dumps(self._snapshot())
        if text != self.Saved_Chart:
            self.Saved_Chart = text

    def _restore(self) -> None:
        """Baca pilihan tampilan dan indikator yang disimpan browser (sekali per halaman dibuka)."""
        if self._restored:
            return
        self._restored = True
        if self.Saved_Chart:
            try:
                self._apply_snapshot(json.loads(self.Saved_Chart))
            except (ValueError, TypeError):
                pass
        try:
            self.Sets, self.Set_Error = presets.names(), ""
        except presets.PresetError as exc:
            self.Sets, self.Set_Error = [], str(exc)
        if self._active or not self.Saved_Indicators:
            return
        try:
            self._active = li.clean_items(json.loads(self.Saved_Indicators))
        except (ValueError, TypeError):
            self._active = []
        self._sync_dock()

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
            self._symbol = ""
            return self._history_event(full)  # mode Riwayat tetap bisa dipakai tanpa sesi
        try:
            folder = sv.session_dir(DEFAULT_RUNTIME_DIR, self.Session)  # nama sesi datang dari browser
            head = sv.load_view(folder, max_bars=10)
            problems = self._numbers(head["identity"], head["has_base"])
            view = sv.load_view(
                folder,
                chart_minutes=self._minutes,
                max_bars=self._bars,
                profile_ticks=None,  # profil harian bawaan dihapus: profil hanya dari Indikator profil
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
        self.Footprint_Note = view["footprint_note"]
        self.Chart_Note = view["chart_note"]
        self._symbol = str(view["identity"]["symbol"])
        if self._history:  # mode Riwayat: kartu status tetap diperbarui, chart tidak mengikuti candle live
            return self._history_event(full)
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
            ci.get(item["key"]).kind in (ci.KIND_SESSION, ci.KIND_RANGE) and item.get("visible", True)
            for item in self._active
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
            self._fp_setting, self._fp_marks = fp_setting, fp_marks
            payload.update(
                candles=rows,
                profiles=[],
                footprints=sv.chart_footprints(view),
                chart_seconds=self._minutes * 60,
                overlays=drawn["overlays"],
                drawings=drawn["drawings"],
                ranges=drawn["ranges"],
                opens=drawn["opens"],
                keep_view=keep_view,
                visible_bars=FOOTPRINT_VISIBLE_BARS if self.Show_Footprint else VISIBLE_BARS,
                options={
                    "volume": self.Show_Volume,
                    "equity": self.Show_Equity,
                    "markers": self.Show_Markers,
                    "lines": self.Show_Lines or self.Show_ML_Bounds,
                    "vp": False,
                    "tpo": False,
                    "levels": False,
                    "delta": self.Show_Delta,
                    "footprint": self.Show_Footprint,
                    "footprint_ticks": self._fp_ticks,
                    "wheel": self.Wheel_Zoom,
                    # Lapis profil rentang selalu terpasang (seperti chart Simulasi): profil session digambar di
                    # sana, dan alat seret "Profil rentang" butuh lapis ini sebelum rentang pertama dibuat.
                    "ranges": True,
                    # Mode Berjarak profil session: slot kosong sesudah tiap session (0 = menyatu dengan candle).
                    "session_gap": int(drawn.get("session_gap", 0)),
                    "session_gap_start": int(drawn.get("session_gap_start", 0)),
                    "session_gap_end": int(drawn.get("session_gap_end", 0)),
                    # Gaya footprint (Statis atau Dinamis) satu saklar untuk footprint per candle dan session.
                    "footprint_dynamic": bool(self._session_params().get("fp_dynamic")),
                },
            )
            call = "setData"
        else:
            payload.update(candles=rows[-(TAIL_BARS + 1) :], last_time=rows[-1]["time"] if rows else None)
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
                        payload.update(ranges=drawn["ranges"], opens=drawn["opens"])
            call = "update"
        script = (
            f"(window.NumoraLive ? window.NumoraLive.{call}({json.dumps(CHART_ID)}, "
            f"{json.dumps(payload, allow_nan=False)}) : 'need_full')"
        )
        return rx.call_script(script, callback=Execution_State.chart_ack)

    # ------------------------------------------------------------------ mode Riwayat (tanggal pilihan navigator)
    def _history_items(self) -> list[dict[str, Any]]:
        """Indikator untuk chart Riwayat: yang terpasang, ditambah saklar halaman Volume dan Volume Delta."""
        items = [dict(item) for item in self._active]
        for key, on in (("volume", self.Show_Volume), ("delta", self.Show_Delta)):
            if on:
                items.append(
                    {"id": f"{HISTORY_OWN}{key}", "key": key, "params": ci.get(key).clean(None), "visible": True}
                )
        return items

    def _history_event(self, full: bool):
        """Gambar chart Riwayat bila diminta penuh atau pilihannya berubah; selain itu chart dibiarkan."""
        if not self._history:
            return None
        if not full and self._history_signature() == self._history_sig:
            return None
        return self._draw_history()

    def _history_signature(self) -> str:
        flags = [getattr(self, name) for name in ("Show_Volume", "Show_Delta", "Wheel_Zoom")]
        return json.dumps([self._history, self._minutes, self._symbol, flags, self._active], sort_keys=True)

    def _draw_history(self):
        """Chart tanggal pilihan dari candle 1 menit unduhan, digambar mesin chart Bebas Simulasi (`sim.build`).

        Hanya tampilan: bukan pengujian dan tidak ada order. Tanggal di rentang holdout ditolak oleh `sim.build`.
        """
        symbol = self._symbol or coin_store.active()
        self._history_sig = self._history_signature()  # gagal pun tidak dicoba lagi tiap detik
        try:
            view = sim.build(
                [],
                sim.FREE_ID,
                bars=sim.MIN_BARS,
                active=self._history_items(),
                wheel=self.Wheel_Zoom,
                window=(self._history[0], self._history[1]),
                timeframe=self._minutes or None,
                free_symbol=symbol,
            )
            payload = view["payload"]
            script = chart_script(payload, self.Tool, CHART_ID)
        except (sim.SimError, ci.IndicatorError) as exc:
            self.History_Error = str(exc)
            return None
        except Exception as exc:
            self.History_Error = f"Chart tanggal itu tidak bisa disusun ({type(exc).__name__})."
            return None
        self.History_Error = ""
        self.History_Notes = [str(note) for note in view["notes"]]
        last_day = self._history[1] - sim.DAY_MS
        days = sim.day_text(self._history[0])[:10]
        if last_day > self._history[0]:
            days = f"{days} s.d. {sim.day_text(last_day)[:10]}"
        self.History = f"{symbol} {days}, timeframe {view['timeframe']} menit"
        self._set_legend([row for row in view["legend"] if not str(row["id"]).startswith(HISTORY_OWN)])
        panes = max((int(row["pane"]) for row in payload["overlays"]), default=0)
        height = f"{CHART_HEIGHT + INDICATOR_PANE_HEIGHT * max(panes - int(self.Show_Delta), 0)}px"
        if height != self.Chart_Height:
            self.Chart_Height = height
        self._chart_key = ""  # saat kembali ke live, chart dikirimi data penuh
        return rx.call_script(script)

    def _leave_history(self) -> None:
        self._history, self._history_sig = [], ""
        self.History, self.History_Error, self.History_Notes = "", "", []
        self._chart_key = ""

    # ------------------------------------------------------------------ kejadian
    @rx.event
    def on_load(self):
        """Halaman dibuka: cari sesi dan kirim data penuh."""
        self._scan()
        self._watch_poll()
        self._leave_history()  # halaman dibuka ulang: chart kembali mengikuti live
        self.Tool = ""
        self._restored = False
        self._restore()
        self._sync_dock()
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
        symbol = coin_store.active()
        try:
            watched = str(wt.status(DEFAULT_RUNTIME_DIR, WATCH_SESSION).get("symbol") or "")
            if watched and watched != symbol:  # coin diganti: pantauan coin lama dihentikan dulu
                wt.stop(DEFAULT_RUNTIME_DIR, WATCH_SESSION)
            state = wt.start(DEFAULT_RUNTIME_DIR, WATCH_SESSION, symbol=symbol)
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
        self._leave_history()
        return self._refresh(full=True)

    # ------------------------------------------------------------------ kejadian: mode Riwayat
    @rx.event
    async def open_days(self):
        """Navigator tanggal (drawer kaca dari Research): chart menampilkan tanggal yang dipilih, bukan candle live.

        Pilihan tanggalnya milik `Chart_State` halaman Research, jadi tanggal yang sama juga terpilih di sana.
        """
        chart = await self.get_state(Chart_State)
        days = list(chart.Selected_Days)
        if not days:  # semua tanggal dilepas: chart yang sedang tampil dibiarkan
            return None
        try:
            window = sim.days_window(days)
        except sim.SimError as exc:
            self.History_Error = str(exc)
            return None
        before, label = list(self._history), self.History
        self._history = [int(window[0]), int(window[1])]
        event = self._draw_history()
        if self.History_Error:  # tanggal ditolak (belum diunduh atau holdout): chart yang sedang tampil dibiarkan
            self._history, self.History = before, label
            self._history_sig = self._history_signature() if before else ""
            return None
        return event

    @rx.event
    def back_to_live(self):
        """Tombol "Kembali ke live": chart mengikuti candle sesi lagi."""
        self._leave_history()
        return self._refresh(full=True)

    # ------------------------------------------------------------------ kejadian: profil rentang
    def _tool(self, name: str):
        self.Tool = name
        script = f"window.NumoraLive && window.NumoraLive.setTool({json.dumps(CHART_ID)}, {json.dumps(name)})"
        return rx.call_script(script)

    @rx.event
    def toggle_range(self):
        """Tombol Profil rentang: nyalakan alat seret, atau batalkan bila sedang menyala."""
        return self._tool("" if self.Tool == TOOL_RANGE else TOOL_RANGE)

    @rx.event
    def range_event(self):
        """Chart selesai menyeret (tombol tersembunyi diklik): ambil rentangnya."""
        script = f"(window.NumoraLive ? window.NumoraLive.takeRange({json.dumps(CHART_ID)}) : '')"
        return rx.call_script(script, callback=Execution_State.range_taken)

    @rx.event
    def range_taken(self, text: str = ""):
        """Rentang dari chart (teks JSON, waktu UTC dalam detik). Isinya diperiksa karena datang dari browser."""
        self.Tool = ""
        try:
            data = json.loads(text) if text else {}
        except ValueError:
            data = {}
        if not isinstance(data, dict) or data.get("cancel") or "from" not in data or "to" not in data:
            return self._refresh(full=True, keep_view=True)  # alat dibatalkan: kotak sementara dihapus
        try:
            start, end = int(data["from"]) * 1000, int(data["to"]) * 1000
            item_id = data.get("id")
            self._active = sim.place_range(self._active, item_id if isinstance(item_id, str) else None, start, end)
        except (ci.IndicatorError, TypeError, ValueError) as exc:
            event = self._refresh(full=True, keep_view=True)
            self.Indicator_Error = (
                str(exc) if isinstance(exc, ci.IndicatorError) else "Rentang dari chart tidak terbaca."
            )
            return event
        self._list()
        return self._changed()

    @rx.event
    def set_value(self, name: str, value: str):
        """Input angka bebas (timeframe chart, jumlah candle, tick per baris, value area, footprint)."""
        if name in VALUES:
            setattr(self, name, str(value))
            self._remember()
            return self._refresh()
        return None

    @rx.event
    def set_flag(self, name: str, value: bool):
        if name in FLAGS:
            setattr(self, name, bool(value))
            self._sync_dock()
            self._remember()
            # Footprint butuh candle lebar: saat dinyalakan atau dimatikan, jumlah candle terlihat ikut diatur
            # ulang. Pilihan lain mempertahankan posisi gulir.
            return self._refresh(full=True, keep_view=name != "Show_Footprint")
        return None

    # ------------------------------------------------------------------ kejadian: simpan (pola tab Research)
    @rx.event
    def set_auto_save(self, value: bool):
        """Simpan otomatis: tiap perubahan isi dock dan indikator langsung disimpan di browser."""
        self.Auto_Save = "True" if value else "False"
        self.Save_Notice = ""
        if value:
            self._remember(force=True)
            self._store_items(force=True)
            self.Save_Notice = "Simpan otomatis menyala: tersimpan di browser."

    @rx.event
    def save_chart(self):
        """Tombol Simpan: isi dock dan indikator terpasang disimpan di browser, dipakai lagi saat halaman dibuka."""
        self._remember(force=True)
        self._store_items(force=True)
        self.Save_Notice = "Tersimpan di browser."

    @rx.event
    def reset_chart(self):
        """Tombol Reset: isi dock kembali ke bawaan dan simpanan browser dihapus.

        Profil session dan CVD dilepas (bawaan: mati); indikator lain dari tombol Indikator dibiarkan.
        """
        fields = type(self).get_fields()
        for name in (*FLAGS, *VALUES):
            setattr(self, name, fields[name].default)
        self._active = [item for item in self._active if item["key"] not in (SESSION_KEY, CVD_KEY)]
        self.Saved_Chart = ""
        self.Edit_Id, self.Profile_Error = "", ""
        self.Profile_Rev += 1
        self._list()
        self._store_items(force=True)
        self.Save_Notice = "Dikembalikan ke bawaan."
        return self._refresh(full=True)

    # ------------------------------------------------------------------ kejadian: simpanan bernama
    @rx.event
    def set_set_name(self, value: str):
        self.Set_Name = str(value)

    @rx.event
    def save_set(self):
        """Tombol Simpan: seluruh isi dock dan indikator terpasang disimpan dengan nama yang diketik."""
        self.Set_Notice = ""
        try:
            self.Sets = presets.save_set(self.Set_Name, self._snapshot(), self._kept())
        except presets.PresetError as exc:
            self.Set_Error = str(exc)
            return
        self.Set_Error = ""
        self.Set_Notice = f"Simpanan '{presets.clean_name(self.Set_Name)}' tersimpan."

    @rx.event
    def load_set(self, name: str):
        """Klik nama setting: pilihan tampilan dan indikator diganti isi setting itu, lalu chart digambar ulang."""
        self.Set_Notice = ""
        try:
            data = presets.load_set(name)
        except presets.PresetError as exc:
            self.Set_Error = str(exc)
            return None
        self._apply_snapshot(data["settings"])
        self._active = li.clean_items(data["items"])
        skipped = len(data["items"]) - len(self._active)
        self.Edit_Id, self.Profile_Error, self.Set_Error = "", "", ""
        self.Set_Name = str(name)
        self.Set_Notice = f"Simpanan '{name}' dimuat." + (
            f" {skipped} indikator dilewati karena sudah tidak tersedia." if skipped else ""
        )
        self._list()
        self._remember()
        self._store_items()
        self.Profile_Rev += 1
        return self._refresh(full=True)

    @rx.event
    def delete_set(self, name: str):
        self.Set_Notice = ""
        try:
            self.Sets = presets.delete_set(name)
        except presets.PresetError as exc:
            self.Set_Error = str(exc)
            return
        self.Set_Error = ""
        self.Set_Notice = f"Simpanan '{name}' dihapus."

    # ------------------------------------------------------------------ kejadian: dock Setting
    @rx.event
    def toggle_dock(self):
        """Tombol Setting: buka atau tutup dock setting di tepi bawah layar."""
        self.Dock_Open = not self.Dock_Open
        if self.Dock_Open:
            self._sync_dock()

    @rx.event
    def toggle_ml(self):
        """Tombol Indikator ML: buka atau tutup panel hasil penelitian ML di atas chart."""
        self.ML_Open = not self.ML_Open

    @rx.event
    def set_general_tab(self, value: str):
        if value in GENERAL_TABS:
            self.General_Tab = value

    @rx.event
    def set_profile_switch(self, key: str, value: bool):
        """Saklar profil session di dock (Show Session, Developing, garis level, garis open session)."""
        return self._set_profile(key, bool(value))

    @rx.event
    def set_profile_choice(self, key: str, value: str):
        """Pilihan dua keadaan di dock (gaya footprint Statis atau Dinamis, profil Menyatu atau Berjarak)."""
        labels = ci.SESSION_CHOICES.get(key)
        if labels is None or value not in labels:
            return None
        return self._set_profile(key, value == labels[1])

    @rx.event
    def set_profile_number(self, key: str, value: str):
        """Angka di dock, diterapkan saat kotaknya ditinggalkan. Yang di luar batas ditolak dengan pesan."""
        if str(value).strip() == self.Profile.get(key, "") and self._item(SESSION_KEY) is not None:
            return None  # tidak berubah: chart tidak perlu disusun ulang
        return self._set_profile(key, str(value))

    @rx.event
    def set_cvd(self, value: bool):
        """Saklar Tampilkan CVD: pasang (atau tampilkan lagi) candle CVD di panel bawah; mati = disembunyikan."""
        if not value and self._item(CVD_KEY) is None:
            return None
        return self._set_cvd(bool(value), self.Cvd_Reset)

    @rx.event
    def set_cvd_reset(self, value: bool):
        """Saklar Reset per session. CVD yang belum terpasang dipasang sekalian."""
        return self._set_cvd(True, bool(value))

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
        if key == RANGE_KEY:  # profil rentang dipasang dengan menyeret di chart
            return self._tool(TOOL_RANGE)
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
