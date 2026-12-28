"""Tab Machine Learning: tipe hari dengan Gaussian Mixture.

Klik titik -> tanggalnya disimpan dan Deep Chart harian (yang sama dengan tab Research,
memakai setting chart yang sudah ada) tampil di bawah.
"""
from __future__ import annotations

import asyncio
import random

import pandas as pd
import plotly.graph_objects as go
import reflex as rx

from numora_quant._quant_core_calculation._1_data_n_research.analytics import day_types as dt
from numora_quant._quant_core_visual._1_data_n_research._components.data_cmp.data_cmp_helper import gmm_store as store
from numora_quant._quant_core_visual._1_data_n_research.figures import session_shapes
from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.chart_settings_panel import _DOCK_STYLE
from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.research_chart_opt import (
    DATA_DIR_BASE,
    TPO_VALUE_AREA_PERCENT,
    Chart_State,
    Session_Chart,
    drill_block_minutes,
)

BG = "#131722"
# warna mengikuti arah candle kelompok; kelompok searah dibedakan lewat tingkat warnanya
SHADES = {
    dt.BULLISH: ["#26A69A", "#9CCC65", "#00E676", "#00897B", "#C5E1A5"],
    dt.BEARISH: ["#EF5350", "#EC407A", "#C62828", "#FF8A80", "#AD1457"],
    dt.DOJI   : ["#FFA726", "#FFD54F", "#FB8C00", "#FFCC80", "#E65100"],
    dt.MIXED  : ["#B0BEC5", "#78909C", "#ECEFF1", "#546E7A", "#90A4AE"],
}
AXIS_PCA, AXIS_PAIR = "PCA (semua fitur)", "Dua fitur"
ALL = "Semua"
LIST_ROWS = 50          # tanggal per halaman di daftar samping grafik
PLOT_MAX = 4000         # titik maksimum di grafik; lebih dari ini diambil berjarak rata
# ditunda sedikit: saat tanggal pertama dipilih, wadah Deep Chart belum ter-render
SCROLL_JS = "setTimeout(()=>document.getElementById('gmm-deepchart')?.scrollIntoView({behavior:'smooth'}),400)"


def _rgba(color: str, alpha: float) -> str:
    return f"rgba({int(color[1:3], 16)},{int(color[3:5], 16)},{int(color[5:7], 16)},{alpha:.3f})"


def _prev_shares(pos: pd.Series) -> list[str]:
    kind = dt.prev_kind(pos.dropna())
    return [f"{(kind == k).mean():.0%}" if len(kind) else "-" for k in dt.PREV_KINDS]


def candle_target(picked: str, tf: int, block: int) -> tuple[str, list[int]]:
    """(tanggal sesi, blok chart per menit) untuk sebuah titik. Harian: tanpa blok.

    Sesi mulai 08.00 WITA, jadi candle jam 00.00-07.59 milik sesi tanggal sebelumnya.
    """
    if len(picked) <= 10:
        return picked, []
    shifted = pd.Timestamp(picked) - pd.Timedelta(hours=8)
    minute = shifted.hour * 60 + shifted.minute
    end = min(minute + max(tf, 1), 1440)
    return shifted.strftime("%Y-%m-%d"), list(range(minute // block, (end - 1) // block + 1))


class GMM_State(rx.State):
    # fitur yang dipakai
    Use_Shape   : bool = True
    Use_Return  : bool = False
    Use_Sign    : bool = False
    Use_Range   : bool = True
    Norm_Day    : bool = True     # range dan volume dibanding hari yang sama
    Use_Volume  : bool = True
    Use_Delta   : bool = True
    Use_CVD_Pos : bool = True
    Use_CVD_Sign: bool = False
    # hanya ditampilkan di tabel dan grafik; tidak pernah jadi fitur model (bocoran masa depan)
    Use_Next_Sign: bool = False
    Use_Next_Pct : bool = False
    Use_Next_Low : bool = False    # hasil saja: low berikutnya < low ini
    Use_Next_High: bool = False    # hasil saja: high berikutnya > high ini
    Entry_Side  : str = "Mati"     # simulasi entry di session berikutnya: "Long" / "Short"
    Entry_Cost  : str = "0.1"      # biaya bolak-balik, %
    Preset_Name_Fitur: str = ""
    Preset_Name_Chart: str = ""
    Presets_Fitur: list[str] = []
    Presets_Chart: list[str] = []
    Use_TPO     : bool = False
    Use_VP      : bool = False
    Use_Prev    : bool = False
    Use_Dev_TPO : bool = False
    Use_Dev_VP  : bool = False
    Use_Dev_Bull: bool = False
    Use_Dev_Bear: bool = False
    Use_Level   : bool = False
    Panel_Open  : bool = False
    # model (angka bebas, disimpan sebagai teks dari input)
    Clusters    : str = "0"        # 0 = otomatis (BIC)
    TPO_Period  : str = "30"       # menit
    Timeframe   : str = "1440"     # menit; 1440 = harian
    Result_TF   : int = 1440       # timeframe hasil yang sedang tampil
    Year_From   : str = "2020"
    Year_To     : str = "2023"
    Seed        : str = "42"
    # tampilan
    Axis_Mode   : str = AXIS_PCA
    Axis_X      : str = ""
    Axis_Y      : str = ""
    Show_Ellipse: bool = True
    Sigma       : str = "2"
    Fill        : str = "0.08"
    Max_Prob    : str = "100"      # tampilkan hanya titik dengan probabilitas <= ini (%)
    Pick_From   : str = ALL
    Pick_Prev   : str = ALL       # filter letak close terhadap candle kemarin
    Pick_Delta  : str = ALL       # filter level delta / kandidat absorpsi
    VA_Ref      : str = "TPO"     # value area acuan absorpsi
    Delta_Src   : str = "Arah candle"   # sama dengan sumber bawaan chart
    Min_Abs     : str = "0"       # delta di luar VA minimal sekian % volume
    Doji_Max    : str = "10"      # candle doji: body <= sekian % range
    Momentum_Min: str = "70"      # candle momentum: body >= sekian % range
    Pin_Ratio   : str = "2"       # pin bar: sumbu >= sekian x body
    Pick_Pattern: str = ALL

    # fitur yang dipakai hasil yang sedang tampil: tabel dan filter hanya mengikuti ini
    Has_Shape   : bool = False
    Has_Prev    : bool = False
    Has_Level   : bool = False
    Has_Return  : bool = False
    Shape_Size  : str = "10"       # candle per halaman di grafik bentuk kelompok
    Shape_Page  : int = 1          # 1 = candle paling baru
    Shape_Panel : bool = False
    # indikator sesi di grafik bentuk candle; tick "0" = ikut setting session chart Research
    Ind_TPO     : bool = False
    Ind_TPO_Shape : str = "Histogram"   # atau "Kotak TPO"
    Ind_Combine : bool = False     # delta (ke kiri) + VP di kiri candle, TPO di kanan
    Ind_TPO_Ticks : str = "0"
    Ind_TPO_Lines : bool = True
    Ind_TPO_Median: bool = False
    Ind_TPO_Dev : bool = False
    Ind_VP      : bool = False
    Ind_VP_Ticks : str = "0"
    Ind_VP_Mode : str = "Biasa"
    Ind_VP_Source : str = "Candle"
    Ind_VP_Lines : bool = True
    Ind_VP_Dev  : bool = False
    Ind_Delta   : bool = False
    Ind_Delta_Ticks : str = "0"
    Ind_Delta_Source : str = "Candle"
    Ind_Delta_Style : str = "Besar"
    Ind_CVD     : bool = False
    Ind_CVD_Style : str = "Candle"
    Ind_CVD_Unit : str = "% volume"
    Ind_Next    : bool = False     # gambar candle berikutnya di samping tiap candle
    Ind_Next_Pos : str = "Harga asli"
    Ind_Next_Fill : str = "0.1"    # opacity isi body candle berikutnya (0-1)
    _chart_ticks: dict = {}
    Has_Zero    : bool = False     # ada candle dengan close = open
    Pick_Return : str = ALL
    Use_CVD_Range: bool = False    # kolom + filter saja, bukan fitur model; lepas dari Letak CVD
    CVD_Step    : str = "25"       # lebar rentang letak CVD, %
    Pick_CVD    : str = ALL
    Use_POC_TPO : bool = False     # posisi POC: kolom + filter saja, bukan fitur model
    Use_POC_VP  : bool = False
    Pick_POC_TPO: str = ALL
    Pick_POC_VP : str = ALL
    Use_VAC_TPO : bool = False     # close vs value area session: kolom + filter saja
    Use_VAC_VP  : bool = False
    Pick_VAC_TPO: str = ALL
    Pick_VAC_VP : str = ALL
    Use_POCD_TPO : bool = False    # delta di baris POC: kolom + filter saja
    Use_POCD_VP  : bool = False
    Pick_POCD_TPO: str = ALL
    Pick_POCD_VP : str = ALL

    Running     : bool = False
    Status      : str = ""
    Info        : str = ""
    Saved       : list[str] = []
    Picked      : str = ""
    Feature_Options : list[str] = []
    Cluster_Chips : list[list[str]] = []      # [nilai, label, warna] tombol filter
    Guide_Rows  : list[list[str]] = []
    Table_Head  : list[str] = []
    Table_Rows  : list[list[list[str]]] = []      # sel = [teks, "1" bila terbesar di kolom]
    Mark_Alpha  : str = "0.35"                    # opacity tanda nilai terbesar (0-1)
    Version     : int = 0
    Search      : str = ""      # saring daftar tanggal, mis. 2024-03
    Page        : int = 1

    _result     : dict = {}
    _traces     : list = []        # tanggal per trace titik, sesuai urutan di figure
    _colors     : list = []        # warna tiap kelompok
    _kinds      : list = []        # Bullish / Bearish / Doji / Campuran tiap kelompok

    _SAVE_KEYS = ("Use_Shape", "Use_Return", "Use_Sign", "Use_Range", "Norm_Day", "Use_Volume", "Use_Delta", "Use_CVD_Pos", "Use_CVD_Sign", "Use_Next_Sign", "Use_Next_Pct", "Use_Next_Low", "Use_Next_High", "Use_CVD_Range", "Use_POC_TPO", "Use_POC_VP", "Use_POCD_TPO", "Use_POCD_VP", "Use_VAC_TPO", "Use_VAC_VP", "Use_TPO", "Use_VP", "Use_Prev", "Use_Dev_TPO", "Use_Dev_VP", "Use_Dev_Bull",
                  "Use_Dev_Bear", "Use_Level", "VA_Ref", "Delta_Src", "Min_Abs", "Doji_Max",
                  "Momentum_Min", "Pin_Ratio", "Timeframe", "Clusters",
                  "TPO_Period", "Year_From", "Year_To", "Seed", "Axis_Mode", "Axis_X", "Axis_Y",
                  "Show_Ellipse", "Sigma", "Fill", "Max_Prob", "Mark_Alpha", "Shape_Size",
                  "Ind_TPO", "Ind_TPO_Shape", "Ind_Combine", "Ind_TPO_Ticks", "Ind_TPO_Lines", "Ind_TPO_Median", "Ind_TPO_Dev",
                  "Ind_VP", "Ind_VP_Ticks", "Ind_VP_Mode", "Ind_VP_Source", "Ind_VP_Lines", "Ind_VP_Dev",
                  "Ind_Delta", "Ind_Delta_Ticks", "Ind_Delta_Source", "Ind_Delta_Style",
                  "Ind_CVD", "Ind_CVD_Style", "Ind_CVD_Unit",
                  "Ind_Next", "Ind_Next_Pos", "Ind_Next_Fill", "CVD_Step",
                  "Entry_Side", "Entry_Cost")

    def _features(self) -> list[str]:
        used = (self.Use_Shape, self.Use_Return, self.Use_Sign, self.Use_Range, self.Use_Volume, self.Use_Delta, self.Use_CVD_Pos, self.Use_CVD_Sign, self.Use_TPO, self.Use_VP,
                self.Use_Prev, self.Use_Dev_TPO, self.Use_Dev_VP, self.Use_Dev_Bull, self.Use_Dev_Bear,
                self.Use_Level)
        names = [f for on, group in zip(used, dt.GROUPS.values()) if on for f in group]
        return [dt.WEEKDAY.get(f, f) for f in names] if self.Norm_Day else names

    def _persist(self):
        try:
            store.write_json(DATA_DIR_BASE, "settings.json", {k: getattr(self, k) for k in self._SAVE_KEYS})
        except OSError as e:
            print(f"[gmm] gagal menyimpan setting: {e}")

    def _preset_keys(self, kind: str) -> list[str]:
        chart = [k for k in self._SAVE_KEYS if k.startswith("Ind_") or k == "Shape_Size"]
        return chart if kind == "chart" else [k for k in self._SAVE_KEYS if k not in chart]

    @rx.event
    def set_preset_name(self, kind: str, name: str):
        setattr(self, f"Preset_Name_{kind.title()}", name)

    @rx.event
    def save_preset(self, kind: str):
        """Nama sama = ditimpa."""
        name = getattr(self, f"Preset_Name_{kind.title()}").strip()
        if not name:
            return rx.toast.warning("Isi nama susunan dulu.")
        values = {k: getattr(self, k) for k in self._preset_keys(kind)}
        try:
            names = store.write_preset(DATA_DIR_BASE, kind, name, values)
        except OSError as e:
            return rx.toast.error(f"Gagal menyimpan: {e}")
        setattr(self, f"Presets_{kind.title()}", names)
        return rx.toast.success(f"Setting '{name}' tersimpan.")

    @rx.event
    def delete_preset(self, kind: str, name: str):
        setattr(self, f"Presets_{kind.title()}", store.write_preset(DATA_DIR_BASE, kind, name, None))

    @rx.event
    def load_preset(self, kind: str, name: str):
        values = store.read_presets(DATA_DIR_BASE, kind).get(name)
        if values is None:
            return rx.toast.error(f"Setting '{name}' tidak ditemukan.")
        for k in self._preset_keys(kind):
            if k in values and isinstance(values[k], type(getattr(self, k))):
                setattr(self, k, values[k])
        if kind == "fitur" and "Norm_Day" not in values:      # preset lama dibuat tanpa normalisasi
            self.Norm_Day = False
        setattr(self, f"Preset_Name_{kind.title()}", name)
        self._persist()
        self.Page = self.Shape_Page = 1
        if kind == "fitur":
            self.Pick_From = self.Pick_Prev = self.Pick_Delta = self.Pick_Pattern = ALL
            self.Pick_Return = self.Pick_CVD = ALL
            self.Pick_POC_TPO = self.Pick_POC_VP = self.Pick_POCD_TPO = self.Pick_POCD_VP = ALL
            self.Pick_VAC_TPO = self.Pick_VAC_VP = ALL
            if self._result:
                self._paint()
                self._build_table()
        self.Version += 1
        note = " Klik Jalankan bila fitur model atau timeframe berubah." if kind == "fitur" else ""
        return rx.toast.success(f"Setting '{name}' dimuat.{note}")

    @rx.event
    def load(self):
        data = store.read_json(DATA_DIR_BASE, "settings.json", {})
        for k in self._SAVE_KEYS:
            if k in data and isinstance(data[k], type(getattr(self, k))):
                setattr(self, k, data[k])
        if "Use_CVD_Pos" not in data:          # setting lama: saklar Delta juga memuat posisi CVD
            self.Use_CVD_Pos = self.Use_Delta
        self.Saved = store.read_json(DATA_DIR_BASE, "saved_days.json", [])
        self.Presets_Fitur = list(store.read_presets(DATA_DIR_BASE, "fitur"))
        self.Presets_Chart = list(store.read_presets(DATA_DIR_BASE, "chart"))
        if not self.Running:
            result = store.load_result(DATA_DIR_BASE)
            if result and all(f in dt.LABELS for f in result["features"]):   # buang hasil fitur lama
                self._apply(result)
        return [Chart_State.load_Settings, GMM_State.sync_chart]      # setting chart tersimpan (tick TPO dll)

    @rx.event
    async def sync_chart(self):
        """Tick session chart Research, dipakai indikator bila input tick = 0."""
        chart = await self.get_state(Chart_State)
        prefix = "Day" if self.Result_TF >= dt.DAY_MIN else "Hr"
        self._chart_ticks = {k: int(getattr(chart, f"{prefix}_{v}_Sub_Ticks"))
                             for k, v in (("tpo", "TPO"), ("vp", "VP"), ("delta", "Delta"))}
        self.Version += 1

    @rx.event
    def toggle_shape_panel(self):
        self.Shape_Panel = not self.Shape_Panel
        self.Panel_Open = False
        return GMM_State.sync_chart

    def _indicator_opts(self) -> dict:
        def ticks(name: str, text: str) -> int:
            return int(self._number(text, 0)) or self._chart_ticks.get(name, 1000)
        period = int(min(max(self._number(self.TPO_Period, 30), 1), 240))
        if self.Result_TF < dt.DAY_MIN:
            period = dt.tf_params(self.Result_TF, period)[0]
        return dict(
            period=period,
            tpo=self.Ind_TPO, tpo_ticks=ticks("tpo", self.Ind_TPO_Ticks), tpo_lines=self.Ind_TPO_Lines,
            tpo_median=self.Ind_TPO_Median, tpo_dev=self.Ind_TPO_Dev,
            vp=self.Ind_VP, vp_ticks=ticks("vp", self.Ind_VP_Ticks), vp_split=self.Ind_VP_Mode == "Bull/Bear",
            vp_source=self.Ind_VP_Source.lower(), vp_lines=self.Ind_VP_Lines, vp_dev=self.Ind_VP_Dev,
            delta=self.Ind_Delta, delta_ticks=ticks("delta", self.Ind_Delta_Ticks),
            delta_source=self.Ind_Delta_Source.lower(), delta_dev=False,
            delta_sign=self.Ind_Delta_Style == "+ / -",
            cvd=self.Ind_CVD, cvd_line=self.Ind_CVD_Style == "Garis", cvd_sign=self.Ind_CVD_Style == "+ / -", cvd_percent=self.Ind_CVD_Unit == "% volume",
        )

    @rx.event
    def set_value(self, name: str, value: str):
        if name in self._SAVE_KEYS or name in ("Pick_From", "Pick_Prev", "Pick_Delta", "Pick_Pattern", "Pick_Return", "Pick_CVD", "Pick_POC_TPO", "Pick_POC_VP", "Pick_POCD_TPO", "Pick_POCD_VP", "Pick_VAC_TPO", "Pick_VAC_VP", "Search"):
            setattr(self, name, value)
            self.Page = 1
            if not name.startswith("Ind_"):
                self.Shape_Page = 1          # ganti indikator tidak memindahkan halaman
            else:
                self.Version += 1
            self._persist()
            if name == "CVD_Step":
                self.Pick_CVD = ALL          # label rentang lama tidak berlaku lagi
            if name in ("CVD_Step", "VA_Ref", "Delta_Src", "Min_Abs", "Doji_Max", "Momentum_Min", "Pin_Ratio",
                        "Entry_Side", "Entry_Cost") and self._result:
                self._paint()
                self._build_table()
                self.Version += 1

    def _paint(self):
        """Arah tiap kelompok, warnanya, dan tombol filter."""
        days, k = self._result["days"], self._result["k"]
        doji_max = self._number(self.Doji_Max, 10) / 100
        kinds, colors, used = [], [], {name: 0 for name in SHADES}
        for i in range(k):
            body = days.loc[days["cluster"] == i, "body"]
            kind = dt.cluster_kind(body, doji_max) if len(body) else dt.MIXED
            kinds.append(kind)
            colors.append(SHADES[kind][used[kind] % len(SHADES[kind])])
            used[kind] += 1
        self._kinds, self._colors = kinds, colors
        self.Cluster_Chips = [[ALL, ALL, "#787b86"]] + [
            [str(i + 1), f"K{i + 1} {kinds[i]}", colors[i]] for i in range(k)]

    @staticmethod
    def _number(text: str, default: float) -> float:
        try:
            return max(float(text), 0.0)
        except ValueError:
            return default

    def _patterns(self, days: pd.DataFrame) -> dict:
        return dt.pattern_flags(days, self._number(self.Doji_Max, 10) / 100,
                                self._number(self.Momentum_Min, 70) / 100, self._number(self.Pin_Ratio, 2))

    def _ratio_text(self, row: pd.DataFrame) -> str:
        r = row.iloc[0]
        ratio = lambda name: "-" if pd.isna(r[name]) else f"{r[name]:.2f}x"
        hit = [name for name, f in self._patterns(row).items() if f.iloc[0]]
        return (f" Body {abs(r['body']):.0%} range, wick atas {ratio('upper_body')} body, wick bawah "
                f"{ratio('lower_body')} body, atas/bawah {ratio('wick_ratio')}, body vs sebelumnya "
                f"{ratio('body_prev')}, range vs sebelumnya {ratio('range_prev')}, volume/body {ratio('vol_body')}. "
                f"Pola: {', '.join(hit) if hit else 'tidak ada'}.")

    def _flags(self, days: pd.DataFrame) -> dict:
        """Tanda absorpsi; kosong bila hasil tersimpan belum punya kolomnya."""
        va, src = dt.VA_REFS.get(self.VA_Ref, "tpo"), dt.DELTA_SOURCES.get(self.Delta_Src, "candle")
        if f"above_{va}_{src}" not in days:
            return {}
        try:
            minimum = max(float(self.Min_Abs), 0.0) / 100
        except ValueError:
            minimum = 0.0
        return dt.delta_flags(days, va, src, minimum)

    def _delta_text(self, row: pd.DataFrame) -> str:
        flags = self._flags(row)
        if not flags:
            return ""
        va, src = dt.VA_REFS.get(self.VA_Ref, "tpo"), dt.DELTA_SOURCES.get(self.Delta_Src, "candle")
        r = row.iloc[0]
        hit = [name for name, f in flags.items() if f.iloc[0]]
        return (f" VAH {r[f'vah_{va}']:,.0f}, delta di atasnya {r[f'above_{va}_{src}']:+.2%} volume. "
                f"VAL {r[f'val_{va}']:,.0f}, delta di bawahnya {r[f'below_{va}_{src}']:+.2%}. "
                f"Close {r['close']:,.0f}. {', '.join(hit) if hit else 'Tidak ada absorpsi'}.")

    def _match(self, days: pd.DataFrame) -> pd.Series:
        """Hari yang lolos filter close-vs-kemarin dan level delta."""
        keep = pd.Series(True, index=days.index)
        if self.Pick_Prev != ALL:
            keep &= dt.prev_kind(days["prev_pos"]) == self.Pick_Prev
        flags = self._flags(days) if self.Pick_Delta != ALL else {}
        if flags:
            keep &= flags[self.Pick_Delta]
        if self.Pick_Pattern != ALL and self.Has_Shape:
            keep &= self._patterns(days)[self.Pick_Pattern]
        if self.Pick_Return != ALL and self.Has_Return:
            keep &= dt.return_flags(days)[self.Pick_Return]
        if self.Pick_CVD != ALL and self.Use_CVD_Range:
            keep &= dt.cvd_range(days["cvd_close"], self._cvd_step()) == self.Pick_CVD
        for kind, use, pick in self._poc_views():
            if use and pick != ALL:
                keep &= dt.poc_zone(days, kind) == pick
        for kind, use, pick in self._pocd_views():
            if use and pick != ALL:
                keep &= dt.poc_delta(days, kind, self._pocd_src()) == pick
        for kind, use, pick in self._vac_views():
            if use and pick != ALL:
                keep &= dt.close_va(days, kind) == pick
        return keep

    def _vac_views(self) -> tuple:
        return (("tpo", self.Use_VAC_TPO, self.Pick_VAC_TPO), ("vp", self.Use_VAC_VP, self.Pick_VAC_VP))

    def _poc_views(self) -> tuple:
        return (("tpo", self.Use_POC_TPO, self.Pick_POC_TPO), ("vp", self.Use_POC_VP, self.Pick_POC_VP))

    def _pocd_views(self) -> tuple:
        return (("tpo", self.Use_POCD_TPO, self.Pick_POCD_TPO), ("vp", self.Use_POCD_VP, self.Pick_POCD_VP))

    def _pocd_src(self) -> str:
        return dt.DELTA_SOURCES.get(self.Delta_Src, "taker")

    def _cvd_step(self) -> int:
        return int(min(max(self._number(self.CVD_Step, 25), 5), 50))

    @rx.var
    def CVD_Chips(self) -> list[str]:
        return [ALL, *dt.cvd_ranges(self._cvd_step())]

    def _listed(self) -> pd.DataFrame:
        """Hari di daftar samping: ikut pilihan kelompok, batas probabilitas, dan pencarian."""
        if not self._result:
            return pd.DataFrame(columns=["date", "cluster", "prob"])
        days = self._result["days"]
        try:
            max_prob = float(self.Max_Prob) / 100
        except ValueError:
            max_prob = 1.0
        keep = (days["prob"] <= max_prob + 1e-9) & days["date"].str.contains(self.Search.strip(), regex=False)
        if self.Pick_From != ALL:
            keep &= days["cluster"] == int(self.Pick_From) - 1
        keep &= self._match(days)
        return days.loc[keep, ["date", "cluster", "prob"]].sort_values("date", ascending=False)

    @rx.var
    def Mark_Level(self) -> float:
        try:
            return min(max(float(self.Mark_Alpha), 0.0), 1.0)
        except ValueError:
            return 0.35

    @rx.var
    def Day_Pages(self) -> int:
        _ = self.Version
        return max(1, -(-len(self._listed()) // LIST_ROWS))

    @rx.var
    def Day_Total(self) -> int:
        _ = self.Version
        return len(self._listed())

    @rx.var
    def Day_Rows(self) -> list[list[str]]:
        _ = self.Version
        days = self._listed()
        page = min(max(self.Page, 1), max(1, -(-len(days) // LIST_ROWS)))
        part = days.iloc[(page - 1) * LIST_ROWS: page * LIST_ROWS]
        return [[d, str(c + 1), f"{p:.0%}", self._colors[c]]
                for d, c, p in zip(part["date"], part["cluster"].astype(int), part["prob"])]

    def _shape_size(self) -> int:
        return int(min(max(self._number(self.Shape_Size, 10), 1), 500))

    @rx.var
    def Shape_Pages(self) -> int:
        _ = self.Version
        return max(1, -(-len(self._listed()) // self._shape_size()))

    @rx.var
    def Shape_Figure(self) -> go.Figure:
        _ = self.Version
        listed = self._listed()
        if listed.empty:
            return go.Figure(layout=dict(height=360, paper_bgcolor=BG, plot_bgcolor=BG))
        days = self._result["days"]
        candles = dt.from_open(days.loc[listed.index]).iloc[::-1]   # terbaru dulu, seperti daftar
        size = self._shape_size()
        page = min(max(self.Shape_Page, 1), max(1, -(-len(candles) // size)))
        start = (page - 1) * size
        part = candles.iloc[start:start + size]
        # skala sama di semua halaman; 1% candle paling ekstrem tidak ikut menentukan skala
        limit = float(max(candles["high"].quantile(0.99), -candles["low"].quantile(0.01), 0.1)) * 1.1
        if (self.Ind_TPO or self.Ind_VP or self.Ind_Delta) and size <= session_shapes.MAX_SLOTS:
            # profil butuh tinggi: skala mengikuti candle di halaman ini
            limit = float(max(part["high"].max(), -part["low"].min(), 0.1)) * 1.08
        opts = self._indicator_opts()
        opts["tpo_boxes"], opts["combine"] = self.Ind_TPO_Shape == "Kotak TPO", self.Ind_Combine
        side = self._entry_side()
        if side:
            opts["entry"] = side
            opts["entry_moves"] = self._entry_moves().loc[part.index].values.tolist()
        if self.Ind_Next or side:                    # entry digambar di candle berikutnya
            following = dict(zip(days.index, dt.next_candle(days, self.Result_TF)))
            opts["after"] = [following[i] for i in part.index]
            opts["after_real"] = self.Ind_Next_Pos == "Harga asli"
            opts["after_fill"] = min(max(self._number(self.Ind_Next_Fill, 0.1), 0.0), 1.0)
            # candle berikutnya juga harus muat di skala
            for k, row in zip(part.index, opts["after"]):
                if row is not None:
                    base = days.loc[k, "open"] if opts["after_real"] else row[1]
                    limit = float(max(limit, (row[2] / base - 1) * 105, (1 - row[3] / base) * 105))
        if self.Use_Next_Sign or self.Use_Next_Pct:
            opts["next"] = dt.next_return(days, self.Result_TF).loc[part.index].tolist()
            opts["next_sign"], opts["next_pct"] = self.Use_Next_Sign, self.Use_Next_Pct
        return session_shapes.figure(DATA_DIR_BASE, part, days.loc[part.index, "open"].tolist(),
                                     days.loc[part.index, "prob"].tolist(), start + 1, size, self.Result_TF,
                                     limit, opts)

    def _entry_side(self) -> str:
        return {"Long": "long", "Short": "short"}.get(self.Entry_Side, "")

    def _entry_cost(self) -> float:
        return max(self._number(self.Entry_Cost, 0.1), 0.0)

    def _entry_net(self) -> pd.Series:
        ret = dt.next_return(self._result["days"], self.Result_TF)
        return dt.entry_net(ret, self._entry_side(), self._entry_cost())

    def _entry_moves(self) -> pd.DataFrame:
        return dt.entry_moves(self._result["days"], self._entry_side(), self.Result_TF)

    @rx.var
    def Entry_Summary(self) -> str:
        """Hasil simulasi entry: candle terfilter, bagian uji-nya, dan semua candle."""
        _ = self.Version
        listed = self._listed()
        if not self._entry_side() or listed.empty:
            return ""
        days, net, moves = self._result["days"], self._entry_net(), self._entry_moves()
        unseen = listed.index[~days.loc[listed.index, "train"].astype(bool)]

        def text(index: pd.Index) -> str:
            count, win, mean, total = dt.entry_stats(net.loc[index])
            if not count:
                return "belum ada"
            move = moves.loc[index].mean()
            return (f"{count} entry, rata-rata ke close {move['close']:+.2%} / high {move['high']:+.2%} / "
                    f"low {move['low']:+.2%}, setelah biaya: untung {win:.1%}, rata-rata {mean:+.3%}, "
                    f"total {total:+.1%}")

        return (f"Entry {self.Entry_Side} di open session berikutnya, keluar di close, biaya {self._entry_cost():g}%. "
                f"Terfilter: {text(listed.index)}. Terfilter di luar tahun latih: {text(unseen)}. "
                f"Semua candle: {text(net.index)}.")

    @rx.var
    def Next_Summary(self) -> str:
        """Hitungan +/- candle berikutnya untuk seluruh candle terfilter, dibanding semua candle."""
        _ = self.Version
        listed = self._listed()
        if not self._wants_next() or listed.empty:
            return ""
        every = dt.next_return(self._result["days"], self.Result_TF)
        breaks = self._breaks()

        def share(values: pd.Series) -> str:
            values = values.dropna()
            if values.empty:
                return "belum ada"
            parts = []
            if self.Use_Next_Sign:
                parts += [f"+ {(values > 0).mean():.1%}", f"- {(values < 0).mean():.1%}"]
                if (values == 0).any():
                    parts.append(f"0 {(values == 0).mean():.1%}")
            if self.Use_Next_Pct:
                parts.append(f"rata-rata {values.mean():+.2%}")
            parts += [f"{label} {broke.loc[values.index].mean():.1%}" for _, label, broke in breaks]
            return f"{' / '.join(parts)} dari {len(values)} candle"

        return f"Session berikutnya, terfilter: {share(every.loc[listed.index])}. Semua data: {share(every)}."

    def _breaks(self) -> list[tuple[str, str, pd.Series]]:
        """(sisi, label, hasil) untuk low / high berikutnya yang dinyalakan."""
        wanted = (("low", "low < low ini", self.Use_Next_Low), ("high", "high > high ini", self.Use_Next_High))
        return [(side, label, dt.next_break(self._result["days"], side, self.Result_TF))
                for side, label, use in wanted if use]

    def _wants_next(self) -> bool:
        return self.Use_Next_Sign or self.Use_Next_Pct or self.Use_Next_Low or self.Use_Next_High

    def _conditions(self) -> list[tuple[str, pd.Series]]:
        """Baris tabel latih-uji: hanya fitur yang aktif, ditambah hasil filter di atas."""
        days = self._result["days"]
        every = pd.Series(True, index=days.index)
        out = [("Semua candle", every)]
        listed = self._listed()
        if len(listed) < len(days):
            out.append(("Sesuai filter di atas", pd.Series(days.index.isin(listed.index), index=days.index)))
        out += [(f"Kelompok {i + 1} {self._kinds[i]}", days["cluster"] == i) for i in range(self._result["k"])]
        if self.Has_Return:
            out += [(name, flag) for name, flag in dt.return_flags(days).items()
                    if name != dt.RETURN_ZERO or self.Has_Zero]
        if "cvd_sign" in self._result["features"]:
            out += [("CVD +", days["cvd_sign"] > 0), ("CVD -", days["cvd_sign"] < 0)]
        if self.Use_CVD_Range:
            ranged = dt.cvd_range(days["cvd_close"], self._cvd_step())
            out += [(f"CVD {label}", ranged == label) for label in dt.cvd_ranges(self._cvd_step())]
        for (kind, use, _), name in zip(self._poc_views(), ("TPO POC", "VPOC")):
            if use:
                zones = dt.poc_zone(days, kind)
                out += [(f"{name} {zone.lower()}", zones == zone) for zone in dt.POC_ZONES]
        for (kind, use, _), name in zip(self._pocd_views(), ("TPO POC", "VPOC")):
            if use:
                signs = dt.poc_delta(days, kind, self._pocd_src())
                out += [(f"{name} {sign.lower()}", signs == sign) for sign in dt.POC_DELTAS]
        for (kind, use, _), name in zip(self._vac_views(), ("TPO", "Volume")):
            if use:
                closes = dt.close_va(days, kind)
                out += [(f"Close {where[0].lower() + where[1:]} {name}", closes == where) for where in dt.VA_CLOSES]
        return out

    def _train_test(self) -> tuple[list, list]:
        if not self._result or not self._wants_next():
            return [], []
        days = self._result["days"]
        return dt.train_test(dt.next_return(days, self.Result_TF), days["train"], self._conditions(),
                             self.Use_Next_Sign, self.Use_Next_Pct,
                             [(label, broke) for _, label, broke in self._breaks()])

    @rx.var
    def Test_Head(self) -> list[str]:
        _ = self.Version
        return self._train_test()[0]

    @rx.var
    def Test_Rows(self) -> list[list[str]]:
        _ = self.Version
        return self._train_test()[1]

    @rx.event
    def view_group(self, label: str):
        """Ikon mata di tabel: saring ke kelompok itu (klik lagi = semua), lalu gulir ke bentuk candle."""
        number = label.split()[0]
        self.Pick_From = ALL if self.Pick_From == number else number
        self.Page = self.Shape_Page = 1
        return rx.call_script("setTimeout(() => document.getElementById('gmm-shapes')"
                              "?.scrollIntoView({behavior: 'smooth'}), 300)")

    @rx.event
    def turn_shape(self, step: int):
        pages = max(1, -(-len(self._listed()) // self._shape_size()))
        self.Shape_Page = min(max(self.Shape_Page + step, 1), pages)
        self.Version += 1

    @rx.event
    def turn_page(self, step: int):
        pages = max(1, -(-len(self._listed()) // LIST_ROWS))
        self.Page = min(max(self.Page + step, 1), pages)

    @rx.event
    def toggle_panel(self):
        self.Panel_Open = not self.Panel_Open
        self.Shape_Panel = False

    @rx.event
    def set_flag(self, name: str, value: bool):
        if name in self._SAVE_KEYS:
            setattr(self, name, bool(value))
            self._persist()
            views = ("Use_CVD_Range", "Use_POC_TPO", "Use_POC_VP", "Use_POCD_TPO", "Use_POCD_VP", "Use_VAC_TPO", "Use_VAC_VP")
            if name in views:
                setattr(self, name.replace("Use_CVD_Range", "Pick_CVD").replace("Use_", "Pick_"), ALL)
                self.Page = self.Shape_Page = 1
            if name.startswith(("Ind_", "Use_Next_")) or name in views:      # tanpa latih ulang
                if not name.startswith("Ind_") and self._result:
                    self._build_table()
                self.Version += 1

    @rx.event
    async def run(self):
        if self.Running:
            return
        try:
            k, period = int(float(self.Clusters or 0)), int(float(self.TPO_Period))
            y0, y1, seed = int(self.Year_From), int(self.Year_To), int(float(self.Seed or 0))
            tf = int(float(self.Timeframe))
            if not dt.MIN_TF <= tf <= dt.DAY_MIN:
                raise ValueError
            if not (k == 0 or 2 <= k <= 10) or not (1 <= period <= 240) or y0 > y1 or seed < 0:
                raise ValueError
        except ValueError:
            self.Status = ("Periksa angka: kelompok 0 atau 2-10, periode TPO 1-240 menit, tahun awal <= tahun akhir, "
                           f"timeframe {dt.MIN_TF}-{dt.DAY_MIN} menit.")
            return
        features = self._features()
        chart = await self.get_state(Chart_State)
        va, src = dt.VA_REFS.get(self.VA_Ref, "tpo"), dt.DELTA_SOURCES.get(self.Delta_Src, "candle")
        ticks = int(chart.Day_TPO_Ticks if tf >= dt.DAY_MIN else chart.Hr_TPO_Ticks)   # intraday: baris lebih halus
        self.Running, self.Status = True, "Menyiapkan fitur..."
        yield
        try:
            gen = store.build_features(DATA_DIR_BASE, ticks, period, TPO_VALUE_AREA_PERCENT, tf=tf,
                                       chunk=100 if tf >= dt.DAY_MIN else 25)
            days = None
            while days is None:
                done, total, days = await asyncio.to_thread(next, gen)
                if days is None:
                    self.Status = f"Menghitung fitur {done}/{total} file hari (hanya sekali per timeframe dan setting)..."
                    yield
            if not days.empty:
                days = dt.select_delta(days, va, src)
            if days.empty:
                self.Status = "Data 1 menit lokal belum ada."
            else:
                self.Status = f"Melatih model pada {len(days)} candle..."
                yield
                result = await asyncio.to_thread(dt.fit_day_types, days, features, y0, y1, k, seed)
                result["years"] = f"{y0}-{y1}"     # tahun latih hasil ini, bukan isi input sekarang
                result["tf"] = tf
                await asyncio.to_thread(store.save_result, DATA_DIR_BASE, result)
                self._apply(result)
                self.Status = ""
        except Exception as e:
            self.Status = f"Gagal: {e}"
        self.Running = False

    def _apply(self, result: dict):
        if "prev_pos" not in result["days"]:       # hasil tersimpan sebelum fitur ini ada
            result["days"] = dt.add_prev_candle(result["days"], result.get("tf", dt.DAY_MIN))
        if "cvd_sign" not in result["days"]:       # hasil tersimpan sebelum kolom ini ada
            result["days"] = dt.add_candle_ratios(result["days"], result.get("tf", dt.DAY_MIN))
        self._result = result
        self.Result_TF = result.get("tf", dt.DAY_MIN)
        self.Has_Return = bool({"return_pct", "return_sign"} & set(result["features"]))
        self.Has_Zero = bool(dt.return_flags(result["days"])[dt.RETURN_ZERO].any())
        used = set(result["features"])
        self.Has_Shape, self.Has_Prev, self.Has_Level = (
            bool(used & set(dt.GROUPS[g])) for g in ("Rasio candle", "Candle kemarin", "Level delta"))
        days, features, k = result["days"], result["features"], result["k"]
        self.Feature_Options = [dt.LABELS[f] for f in features]
        if self.Axis_X not in self.Feature_Options:
            self.Axis_X = self.Feature_Options[0]
        if self.Axis_Y not in self.Feature_Options:
            self.Axis_Y = self.Feature_Options[1]
        self._paint()
        self.Pick_From = self.Pick_Prev = self.Pick_Delta = self.Pick_Pattern = self.Pick_Return = self.Pick_CVD = ALL
        self.Pick_POC_TPO = self.Pick_POC_VP = self.Pick_POCD_TPO = self.Pick_POCD_VP = ALL
        self.Pick_VAC_TPO = self.Pick_VAC_VP = ALL
        self.Page = self.Shape_Page = 1

        self._build_table()
        auto = "otomatis, BIC terendah" if len(result["bic"]) > 1 else "manual"
        stab = result["stability"]
        verdict = "stabil" if stab >= 0.8 else "kurang stabil" if stab >= 0.5 else "tidak stabil, jangan dipakai dulu"
        unit = "hari" if self.Result_TF >= dt.DAY_MIN else f"candle {self.Result_TF} menit"
        note = f" Grafik menampilkan paling banyak {PLOT_MAX} titik." if len(days) > PLOT_MAX else ""
        self.Info = (f"{len(days)} {unit}, {int(days['train'].sum())} untuk latih ({result['years']}). "
                     f"{k} kelompok ({auto}). Kestabilan antar seed {stab:.2f} ({verdict}). "
                     f"Sumbu PCA mewakili {sum(result['explained']):.0%} sebaran data." + note)
        self.Version += 1

    def _build_table(self):
        result = self._result
        days, features, k = result["days"], result["features"], result["k"]
        features = [f for f in features if f not in ("return_sign", "cvd_sign")]   # diwakili kolom persen
        labels = [dt.RAW_LABELS.get(f, dt.LABELS[f]) for f in features]
        returns = dt.return_flags(days) if self.Has_Return else {}
        if not self.Has_Zero:
            returns.pop(dt.RETURN_ZERO, None)
        flags = self._flags(days) if self.Has_Level else {}
        kinds = dt.DELTA_KINDS if self.Has_Level else ()
        cvd = days["cvd_sign"] if "cvd_sign" in result["features"] else None
        ahead = dt.next_return(days, self.Result_TF) if self.Use_Next_Sign or self.Use_Next_Pct else None
        patterns = self._patterns(days) if self.Has_Shape else {}
        intraday = self.Result_TF < dt.DAY_MIN
        unit, before = ("Candle", "sebelumnya") if intraday else ("Hari", "kemarin")
        ranges = dt.cvd_ranges(self._cvd_step()) if self.Use_CVD_Range else []
        ranged = dt.cvd_range(days["cvd_close"], self._cvd_step()) if ranges else None
        pocs = {name: dt.poc_zone(days, kind) for (kind, use, _), name
                in zip(self._poc_views(), ("TPO POC", "VPOC")) if use}
        signs = {name: dt.poc_delta(days, kind, self._pocd_src()) for (kind, use, _), name
                 in zip(self._pocd_views(), ("TPO POC", "VPOC")) if use}
        closes = {name: dt.close_va(days, kind) for (kind, use, _), name
                  in zip(self._vac_views(), ("TPO", "Volume")) if use}
        head = ["Kelompok", f"{unit} (semua)", f"{unit} latih", "Probabilitas"]
        head += [f"% {name.lower()}" for name in returns]
        if cvd is not None:
            head += ["% CVD +", "% CVD -"]
        head += [f"% CVD {label}" for label in ranges]
        head += [f"% {name} {zone.lower()}" for name in pocs for zone in dt.POC_ZONES]
        head += [f"% {name} {kind.lower()}" for name in signs for kind in dt.POC_DELTAS]
        head += [f"% close {where.replace('Di ', 'di ').replace('Dalam', 'dalam')} {name}"
                 for name in closes for where in dt.VA_CLOSES]
        if self.Use_Next_Sign:
            head += ["% session berikutnya +", "% session berikutnya -"]
        if self.Use_Next_Pct:
            head += ["Return session berikutnya (rata-rata)"]
        breaks = self._breaks()
        for side, label, _ in breaks:
            head += [f"% {side} berikutnya {'<' if side == 'low' else '>'} {side} ini", f"% {side} berikutnya tidak"]
        entry = self._entry_net() if self._entry_side() else None
        moves = self._entry_moves() if entry is not None else None
        if entry is not None:
            head += [f"{self.Entry_Side} open ke close", f"{self.Entry_Side} open ke high",
                     f"{self.Entry_Side} open ke low", f"{self.Entry_Side} % untung", f"{self.Entry_Side} rata-rata bersih",
                     f"{self.Entry_Side} total bersih"]
        if self.Has_Shape:
            head += ([] if returns else ["% hijau"]) + [f"% {name.lower()}" for name in patterns]
        if self.Has_Prev:
            head += [f"% di atas high {before}", f"% dalam range {before}", f"% di bawah low {before}"]
        self.Table_Head = head + [f"% {name.lower()}" for name in kinds] + labels
        rows = []
        for i in range(k):
            g = days[days["cluster"] == i]
            name = f"{i + 1} {self._kinds[i]}"
            if g.empty:
                rows.append([name, "0", "0"] + ["-"] * (len(self.Table_Head) - 3))
                continue
            row = [name, str(len(g)), str(int(g["train"].sum())), f"{g['prob'].mean():.0%}"]
            row += [f"{f[g.index].mean():.1%}" if n == dt.RETURN_ZERO else f"{f[g.index].mean():.0%}"
                    for n, f in returns.items()]
            if cvd is not None:
                row += [f"{(cvd[g.index] > 0).mean():.0%}", f"{(cvd[g.index] < 0).mean():.0%}"]
            row += [f"{(ranged[g.index] == label).mean():.0%}" for label in ranges]
            row += [f"{(zones[g.index] == zone).mean():.0%}" for zones in pocs.values() for zone in dt.POC_ZONES]
            row += [f"{(sign[g.index] == kind).mean():.0%}" if sign[g.index].notna().any() else "-"
                    for sign in signs.values() for kind in dt.POC_DELTAS]
            row += [f"{(c[g.index] == where).mean():.0%}" for c in closes.values() for where in dt.VA_CLOSES]
            if ahead is not None:
                after = ahead[g.index].dropna()
                if self.Use_Next_Sign:
                    row += [f"{(after > 0).mean():.1%}", f"{(after < 0).mean():.1%}"] if len(after) else ["-", "-"]
                if self.Use_Next_Pct:
                    row.append(f"{after.mean():+.2%}" if len(after) else "-")
            for _, _, broke in breaks:
                share = broke[g.index].dropna()
                row += [f"{share.mean():.1%}", f"{1 - share.mean():.1%}"] if len(share) else ["-", "-"]
            if entry is not None:
                count, win, mean, total = dt.entry_stats(entry[g.index])
                move = moves.loc[g.index].mean()
                row += ([f"{move['close']:+.2%}", f"{move['high']:+.2%}", f"{move['low']:+.2%}",
                         f"{win:.1%}", f"{mean:+.3%}", f"{total:+.1%}"] if count else ["-"] * 6)
            if self.Has_Shape:
                if not returns:
                    row.append(f"{(g['close'] > g['open']).mean():.0%}")
                row += [f"{f[g.index].mean():.0%}" for f in patterns.values()]
            if self.Has_Prev:
                row += _prev_shares(g["prev_pos"])
            row += [f"{flags[n][g.index].mean():.0%}" if flags else "-" for n in kinds]
            row += [f"{g[f].mean():.2%}" if f in (*dt.GROUPS["Level delta"], "return_pct")
                    else f"{g[dt.RAW_RATIO[f]].median():.2f}" if f in dt.RAW_RATIO
                    else f"{g[f].mean():.2f}" for f in features]
            rows.append(row)
        self.Table_Rows = dt.mark_largest(rows)
        self.Guide_Rows = [
            ["Kelompok", "Nomor kelompok (kecil = porsi lebih besar di data latih) dan arah candle-nya: Bullish "
             "hijau, Bearish merah, Doji oranye (minimal separuh candle-nya doji), Campuran abu-abu."],
            ["Hari (semua)", "Jumlah hari di kelompok itu, seluruh data."],
            ["Hari latih", "Jumlah hari dari tahun latih."],
            ["Probabilitas", "Rata-rata keyakinan model soal keanggotaan. Bukan peluang harga naik."],
        ]
        if self.Has_Return:
            self.Guide_Rows.append(["% return + / - / 0",
                                    "Persen candle yang hijau (close > open), merah (close < open), atau close = open. "
                                    "Besar geraknya tidak dihitung. Kolom 0 hanya muncul bila ada."])
        if cvd is not None:
            self.Guide_Rows.append(["% CVD + / -", dt.GUIDE["cvd_sign"]])
        if ranges:
            self.Guide_Rows.append(["% CVD " + ", ".join(ranges),
                                    "Persen candle menurut letak CVD penutupan di rentang CVD session: 0% = di dasar, "
                                    "100% = di puncak. Kelipatannya diatur di kartu Volume & Delta, bagian CVD."])
        if pocs:
            self.Guide_Rows.append([f"% {' / '.join(pocs)} wick atas, body, wick bawah",
                                    "Persen candle yang POC-nya berada di bagian itu. TPO POC = harga paling lama "
                                    "ditransaksikan, VPOC = harga dengan volume terbesar. Dilihat dari pusat baris POC."])
        if signs:
            self.Guide_Rows.append([f"% {' / '.join(signs)} delta + / -",
                                    "Persen candle yang delta di baris POC-nya positif (beli lebih banyak) atau negatif. "
                                    f"Sumber delta: {self.Delta_Src}. Tanda - berarti belum dihitung: klik Jalankan."])
        if self.Use_Next_Sign:
            self.Guide_Rows.append(["% session berikutnya + / -",
                                    "Dari candle di kelompok ini, berapa persen candle SESUDAHNYA hijau / merah. "
                                    "Tidak dipakai untuk mengelompokkan."])
        if self.Use_Next_Pct:
            self.Guide_Rows.append(["Return session berikutnya",
                                    "Rata-rata (close - open) / open candle sesudahnya. Tidak dipakai untuk "
                                    "mengelompokkan."])
        if breaks:
            self.Guide_Rows.append(["% " + " / ".join(side for side, _, _ in breaks) + " berikutnya",
                                    "Persen candle yang candle SESUDAHNYA menembus low ke bawah / high ke atas. "
                                    "'Tidak' = tidak menembus. Baru diketahui setelah candle berikutnya, jadi tidak "
                                    "dipakai untuk mengelompokkan."])
        if entry is not None:
            self.Guide_Rows.append([f"{self.Entry_Side} open ke close / high / low",
                                    "Rata-rata gerak dari open candle SESUDAHNYA, sebelum biaya. + untung, - rugi untuk "
                                    f"posisi {self.Entry_Side}. High dan low = titik terjauh yang sempat dicapai, "
                                    "bukan harga keluar."])
            self.Guide_Rows.append([f"{self.Entry_Side} % untung / rata-rata / total bersih",
                                    f"{self.Entry_Side} di open candle SESUDAH candle kelompok ini, keluar di close-nya, "
                                    f"dikurangi biaya {self._entry_cost():g}% per entry. Total = hasil tiap entry "
                                    "dijumlah, tanpa compounding. Angka ini memakai seluruh data, termasuk tahun latih."])
        if self.Has_Shape:
            if not self.Has_Return:
                self.Guide_Rows.append(["% hijau", "Persen candle dengan close > open. Angka ini cenderung 0% atau "
                                        "100% karena rasio candle ikut dipakai, jadi bukan sinyal prediksi."])
            self.Guide_Rows += [
                ["% doji / momentum", "Persen candle dengan body <= batas doji / >= batas momentum terhadap range."],
                ["% pin bar bawah / atas", "Persen candle dengan satu sumbu minimal sekian x body dan x sumbu lawan."],
                ["% engulfing", "Body lebih besar, menelan body sebelumnya, dan warnanya berlawanan."],
                ["% inside bar", "High dan low berada di dalam range candle sebelumnya."]]
        if self.Has_Prev:
            self.Guide_Rows.append(["% di atas high / dalam range / di bawah low",
                                    "Persen hari yang close-nya berada di posisi itu terhadap candle harian kemarin."])
        if self.Has_Level:
            self.Guide_Rows += [
                ["% absorpsi bullish", "Persen candle dengan delta hijau di atas VAH tetapi close di bawah VAH."],
                ["% absorpsi sell", "Persen candle dengan delta merah di bawah VAL tetapi close di atas VAL."]]
        self.Guide_Rows += [[dt.RAW_LABELS.get(f, dt.LABELS[f]), dt.GUIDE[f]] for f in features]
        if intraday:
            period, ib_min = dt.tf_params(self.Result_TF, 0)
            self.Guide_Rows = [[f"Timeframe {self.Result_TF} menit",
                                "Di panduan ini 'hari' berarti satu candle dan 'kemarin' berarti candle sebelumnya. "
                                f"Volume relatif dibanding jam yang sama 20 hari sebelumnya. 'Jam pertama' = {ib_min} "
                                f"menit pertama candle. Bracket TPO {period} menit."]] + self.Guide_Rows

    @rx.var
    def Figure(self) -> go.Figure:
        _ = self.Version
        fig = go.Figure()
        fig.update_layout(height=560, margin=dict(l=40, r=10, t=10, b=40), paper_bgcolor=BG, plot_bgcolor=BG,
                          font=dict(color="#d1d4dc", size=12), legend=dict(orientation="h"), uirevision="gmm")
        fig.update_xaxes(showgrid=False, zeroline=False)
        fig.update_yaxes(showgrid=False, zeroline=False)
        result = self._result
        if not result:
            self._traces = []
            return fig
        days, features = result["days"], result["features"]
        colors = self._colors
        by_label = {dt.LABELS[f]: f for f in features}
        pair = self.Axis_Mode == AXIS_PAIR and self.Axis_X in by_label and self.Axis_Y in by_label
        x, y = (by_label[self.Axis_X], by_label[self.Axis_Y]) if pair else ("pc1", "pc2")
        fig.update_xaxes(title=self.Axis_X if pair else "PCA 1")
        fig.update_yaxes(title=self.Axis_Y if pair else "PCA 2")

        def number(text, default):
            try:
                return float(text)
            except ValueError:
                return default

        max_prob = number(self.Max_Prob, 100) / 100
        focus = -1 if self.Pick_From == ALL else int(self.Pick_From) - 1
        order = sorted(range(result["k"]), key=lambda i: i == focus)     # kelompok terpilih digambar di atas
        traces = []
        for i in order:
            g = days[(days["cluster"] == i) & (days["prob"] <= max_prob + 1e-9)]
            g = g[self._match(g)]
            share = days.shape[0] / PLOT_MAX
            if share > 1:
                g = g.iloc[::int(share) + 1]
            traces.append(g["date"].tolist())
            fig.add_trace(go.Scattergl(
                x=g[x].tolist(), y=g[y].tolist(), mode="markers", showlegend=False, legendgroup=str(i),
                marker=dict(size=8 if i == focus else 7,
                            color=[_rgba(colors[i], (0.7 + 0.3 * p) if i == focus
                                         else 0.2 + 0.8 * max(0, p - 0.5) * 2) for p in g["prob"]]),
                opacity=1.0 if focus in (-1, i) else 0.07,
                text=[f"{d}<br>Kelompok {i + 1} {self._kinds[i]} ({p:.0%})" for d, p in zip(g["date"], g["prob"])],
                hovertemplate="%{text}<extra></extra>",
            ))
        self._traces = traces
        # legenda warna penuh; ditaruh setelah trace titik agar nomor trace klik tidak bergeser
        for i in range(result["k"]):
            fig.add_trace(go.Scatter(x=[None], y=[None], mode="markers", name=f"Kelompok {i + 1} {self._kinds[i]}",
                                     legendgroup=str(i), marker=dict(size=9, color=colors[i])))

        sigma, fill = number(self.Sigma, 2), min(max(number(self.Fill, 0.08), 0), 1)
        if self.Show_Ellipse and sigma > 0:
            for i, (center, cov) in enumerate(dt.projected_gaussians(result, x if pair else "", y if pair else "")):
                ex, ey = dt.ellipse(center, cov, sigma)
                fade = 1.0 if focus in (-1, i) else 0.12
                fig.add_trace(go.Scatter(x=ex, y=ey, mode="lines", fill="toself", legendgroup=str(i), showlegend=False,
                                         line=dict(color=colors[i], width=3.5 if i == focus else 2),
                                         fillcolor=_rgba(colors[i], max(fill, 0.2) if i == focus else fill),
                                         opacity=fade, hoverinfo="skip"))
                fig.add_trace(go.Scatter(x=[float(center[0])], y=[float(center[1])], mode="markers", legendgroup=str(i),
                                         showlegend=False, hoverinfo="skip", opacity=fade,
                                         marker=dict(symbol="x", size=13, color=colors[i], line=dict(width=1, color="#fff"))))

        picked = days[days["date"] == self.Picked]
        if not picked.empty:
            fig.add_trace(go.Scatter(x=picked[x].tolist(), y=picked[y].tolist(), mode="markers", showlegend=False,
                                     hoverinfo="skip", marker=dict(symbol="circle-open", size=18, color="#fff",
                                                                   line=dict(width=3))))
        return fig

    @rx.var
    def Picked_Text(self) -> str:
        _ = self.Version
        if not self.Picked:
            return ""
        result = self._result
        row = result["days"][result["days"]["date"] == self.Picked] if result else pd.DataFrame()
        if row.empty:
            return self.Picked
        r = row.iloc[0]
        probs = ", ".join(f"K{i + 1} {r[f'p{i}']:.0%}" for i in range(result["k"]) if r[f"p{i}"] >= 0.005)
        kind = dt.prev_kind(row["prev_pos"]).iloc[0]
        against = f" Close {kind.lower()} {'kemarin' if len(self.Picked) <= 10 else 'candle sebelumnya'}." if kind and self.Has_Prev else ""
        ratios = self._ratio_text(row) if self.Has_Shape else ""
        when = "(mulai 08.00 WITA)" if len(self.Picked) <= 10 else "WITA (awal candle)"
        return f"{self.Picked} {when}. {probs}.{against}{ratios}{self._delta_text(row) if self.Has_Level else ''}"

    async def _show(self, day: str):
        self.Picked = day
        chart = await self.get_state(Chart_State)
        session, blocks = candle_target(day, self.Result_TF, drill_block_minutes(chart.Hr_TF_Min))
        chart.Selected_Days = [f"{session}T08:00:00+08:00"]
        chart.Drill_Hours = blocks
        chart.Drill_Hour = blocks[-1] if blocks else -1

    def _save_days(self):
        try:
            store.write_json(DATA_DIR_BASE, "saved_days.json", self.Saved)
        except OSError as e:
            print(f"[gmm] gagal menyimpan tanggal: {e}")

    async def _pick(self, day: str):
        if day not in self.Saved:
            self.Saved = self.Saved + [day]
            self._save_days()
        await self._show(day)

    @rx.event
    async def click_point(self, points: list[dict] = []):
        if not points:
            return
        curve, index = points[0].get("curveNumber"), points[0].get("pointIndex")
        if index is None:
            index = points[0].get("pointNumber")
        if curve is None or index is None or not (0 <= curve < len(self._traces)):
            return                                      # klik pada elips / pusat
        if 0 <= index < len(self._traces[curve]):
            await self._pick(self._traces[curve][index])
            return rx.call_script(SCROLL_JS)

    @rx.event
    async def random_day(self):
        pool = self._listed()["date"].tolist()      # sama dengan isi daftar di samping grafik
        if pool:
            await self._pick(random.choice(pool))

    @rx.event
    async def view_day(self, day: str):
        await self._show(day)
        return rx.call_script(SCROLL_JS)

    @rx.event
    async def open_day(self, day: str):
        """Tombol mata di daftar: sama dengan klik titik."""
        await self._pick(day)
        return rx.call_script(SCROLL_JS)

    @rx.event
    def remove_day(self, day: str):
        self.Saved = [d for d in self.Saved if d != day]
        self._save_days()

    @rx.event
    def clear_days(self):
        self.Saved = []
        self._save_days()


def _field(label: str, name: str, value, width: str = "80px") -> rx.Component:
    return rx.vstack(
        rx.text(label, size="1", color_scheme="gray"),
        rx.input(value=value, on_change=lambda v: GMM_State.set_value(name, v), width=width, size="2"),
        spacing="1",
    )


def _check(label: str, name: str, value) -> rx.Component:
    return rx.checkbox(label, checked=value, on_change=lambda v: GMM_State.set_flag(name, v))


def _select(label: str, name: str, options, value) -> rx.Component:
    return rx.vstack(
        rx.text(label, size="1", color_scheme="gray"),
        rx.select(options, value=value, on_change=lambda v: GMM_State.set_value(name, v), size="2"),
        spacing="1",
    )


# fitur -> nama state; dipakai badge ringkasan
_FEATURE_FLAGS = (("Rasio candle", "Use_Shape"), ("Return", "Use_Return"), ("Range", "Use_Range"),
                  ("Arah return", "Use_Sign"), ("Normalisasi hari", "Norm_Day"), ("Volume", "Use_Volume"), ("Delta", "Use_Delta"), ("Letak CVD", "Use_CVD_Pos"),
                  ("CVD + / -", "Use_CVD_Sign"), ("CVD rentang", "Use_CVD_Range"), ("Posisi TPO POC", "Use_POC_TPO"),
                  ("Posisi VPOC", "Use_POC_VP"), ("Delta TPO POC", "Use_POCD_TPO"),
                  ("Delta VPOC", "Use_POCD_VP"), ("Close vs VA TPO", "Use_VAC_TPO"),
                  ("Close vs VA Volume", "Use_VAC_VP"), ("Berikutnya + / -", "Use_Next_Sign"), ("Berikutnya %", "Use_Next_Pct"),
                  ("Low berikutnya", "Use_Next_Low"), ("High berikutnya", "Use_Next_High"),
                  ("TPO", "Use_TPO"),
                  ("Volume Profile", "Use_VP"), ("Candle kemarin", "Use_Prev"), ("Dev TPO", "Use_Dev_TPO"),
                  ("Dev Volume", "Use_Dev_VP"), ("Dev Bullish", "Use_Dev_Bull"), ("Dev Bearish", "Use_Dev_Bear"),
                  ("Level delta", "Use_Level"))


def _row(text: str, control, hint: str = "") -> rx.Component:
    return rx.flex(
        rx.vstack(rx.text(text, size="2", weight="medium"),
                  rx.text(hint, size="1", color_scheme="gray") if hint else rx.fragment(), spacing="0"),
        control, justify="between", align="center", width="100%", gap="3",
    )


def _switch(text: str, name: str, hint: str = "", state=GMM_State) -> rx.Component:
    return _row(text, rx.switch(checked=getattr(state, name), size="1",
                                on_change=lambda v: state.set_flag(name, v)), hint)


def _number_row(text: str, name: str, hint: str = "", state=GMM_State) -> rx.Component:
    return _row(text, rx.input(value=getattr(state, name), size="1", width="72px",
                               on_change=lambda v: state.set_value(name, v)), hint)


def _segmented(text: str, name: str, items: list) -> rx.Component:
    return rx.vstack(
        rx.text(text, size="1", color_scheme="gray"),
        rx.segmented_control.root(*[rx.segmented_control.item(v, value=v) for v in items],
                                  value=getattr(GMM_State, name), size="1", width="100%",
                                  on_change=lambda v: GMM_State.set_value(name, v)),
        spacing="1", width="100%",
    )


def usage_card(title: str, what: str, use: str, read: str, limit: str) -> rx.Component:
    """Penjelasan singkat sebuah model: apa, untuk apa, cara baca, batasannya."""
    line = lambda label, text: rx.box(rx.text(label, size="1", weight="bold", color_scheme="green"),
                                      rx.text(text, size="1", color_scheme="gray"))
    return rx.card(
        rx.vstack(rx.flex(rx.icon("info", size=14), rx.text(title, size="2", weight="bold"), align="center", spacing="2"),
                  line("Apa ini", what), line("Kegunaan", use), line("Cara baca", read), line("Batasan", limit),
                  spacing="2", width="100%"),
        flex="1 1 260px",
    )


def _section(title: str) -> rx.Component:
    return rx.flex(
        rx.text(title, size="1", weight="bold", color_scheme="green"),
        rx.box(height="1px", flex="1", background="rgba(255,255,255,0.15)"),
        align="center", gap="2", width="100%", padding_top="4px",
    )


def _card(title: str, icon: str, *children) -> rx.Component:
    """Kolom panel, sama rupanya dengan kolom di Setting chart tab Research."""
    return rx.box(
        rx.flex(rx.icon(icon, size=14), rx.text(title, size="2", weight="bold"), align="center", gap="2",
                padding="8px 10px", border_bottom="1px solid rgba(255,255,255,0.12)", flex_shrink="0"),
        rx.box(rx.vstack(*children, spacing="2", width="100%", align="stretch"),
               flex="1", min_height="0", overflow_y="auto", padding="8px 12px 12px 10px",
               overscroll_behavior="contain"),
        display="flex", flex_direction="column", height="100%", flex="1 0 214px", max_width="340px",
        background="rgba(19, 23, 34, 0.82)", border="1px solid rgba(255,255,255,0.12)", border_radius="10px",
    )


def _preset_bar(kind: str) -> rx.Component:
    """Simpan / muat susunan setting bernama."""
    s = GMM_State

    def chip(name):
        return rx.flex(
            rx.button(name, size="1", variant="soft", on_click=s.load_preset(kind, name)),
            rx.icon_button(rx.icon("x", size=12), size="1", variant="ghost", title="Hapus",
                           on_click=s.delete_preset(kind, name)),
            align="center", spacing="2",
        )

    return rx.flex(
        rx.input(value=getattr(s, f"Preset_Name_{kind.title()}"), placeholder="Nama setting", size="1",
                 width="160px", on_change=lambda v: GMM_State.set_preset_name(kind, v)),
        rx.button(rx.icon("save", size=13), "Simpan", size="1", on_click=s.save_preset(kind)),
        rx.foreach(getattr(s, f"Presets_{kind.title()}"), chip),
        align="center", spacing="3", wrap="wrap", width="100%", flex_shrink="0",
    )


def _panel() -> rx.Component:
    s = GMM_State
    candle = _card(
        "Candle", "chart-candlestick",
        _section("Rasio candle"),
        _switch("Rasio candle", "Use_Shape", "Body, wick, antar-candle, volume/body"),
        rx.cond(s.Use_Shape, rx.vstack(
            _number_row("Doji maks", "Doji_Max", "% range"),
            _number_row("Momentum min", "Momentum_Min", "% range"),
            _number_row("Pin bar min", "Pin_Ratio", "x body"),
            spacing="2", width="100%")),
        _section("Harga"),
        _switch("Range", "Use_Range", "High - low"),
        _switch("Candle kemarin", "Use_Prev", "Letak close"),
        _section("Session berikutnya"),
        _switch("Low berikutnya < low ini", "Use_Next_Low", "Hasil saja, bukan fitur model"),
        _switch("High berikutnya > high ini", "Use_Next_High", "Hasil saja, bukan fitur model"),
    )
    returns = _card(
        "Return", "percent",
        _section("Session ini"),
        _switch("Return rata-rata", "Use_Return", "Close - open, %"),
        _switch("Return + / -", "Use_Sign", "Hijau / merah / nol saja"),
        _section("Session berikutnya"),
        _switch("Berikutnya + / -", "Use_Next_Sign", "Hasil saja, bukan fitur model"),
        _switch("Berikutnya %", "Use_Next_Pct", "Hasil saja, bukan fitur model"),
        _segmented("Entry di session berikutnya", "Entry_Side", ["Mati", "Long", "Short"]),
        rx.cond(GMM_State.Entry_Side != "Mati",
                _number_row("Biaya bolak-balik", "Entry_Cost", "%, fee + slippage")),
    )
    delta = _card(
        "Volume & Delta", "diff",
        _section("Volume"),
        _switch("Volume", "Use_Volume", "Dibanding median 20 hari"),
        _switch("Delta", "Use_Delta", "Delta / volume"),
        _section("CVD"),
        _switch("Letak CVD", "Use_CVD_Pos", "0 - 1 di rentang CVD"),
        _switch("CVD + / -", "Use_CVD_Sign", "Tanpa melihat angka"),
        _switch("CVD rentang", "Use_CVD_Range", "Kolom dan filter, langsung berlaku"),
        rx.cond(s.Use_CVD_Range, rx.vstack(
            _number_row("Lebar rentang", "CVD_Step", "%, 5-50"),
            rx.flex(rx.foreach(s.CVD_Chips[1:], lambda label: rx.badge(label, color_scheme="gray")),
                    wrap="wrap", spacing="1"),
            spacing="2", width="100%")),
        _section("Absorpsi"),
        _switch("Level delta", "Use_Level", "Di luar VAH / VAL"),
        rx.cond(s.Use_Level, rx.vstack(
            _segmented("VA acuan", "VA_Ref", list(dt.VA_REFS)),
            _segmented("Sumber delta", "Delta_Src", list(dt.DELTA_SOURCES)),
            _number_row("Delta minimal", "Min_Abs", "% volume"),
            spacing="2", width="100%")),
    )
    tpo = _card(
        "TPO", "layers",
        _section("Fitur"),
        _switch("TPO", "Use_TPO", "POC, lebar VA, IB"),
        _switch("Developing TPO", "Use_Dev_TPO", "Geser dan gerak POC"),
        _section("Posisi POC (wick atas, body, wick bawah)"),
        _switch("Posisi TPO POC", "Use_POC_TPO", "Kolom dan filter, langsung berlaku"),
        _section("Delta di POC (+ / -)"),
        _switch("Delta TPO POC", "Use_POCD_TPO", "Kolom dan filter"),
        _section("Close session vs Value Area"),
        _switch("Close vs VA TPO", "Use_VAC_TPO", "Atas VAH, dalam VA, bawah VAL"),
        _section("Opsi"),
        _number_row("Periode TPO", "TPO_Period", "Menit, chart harian"),
    )
    volume = _card(
        "Volume Profile", "bar-chart-horizontal",
        _section("Fitur"),
        _switch("Volume Profile", "Use_VP", "VPOC, lebar VA"),
        _section("Posisi POC (wick atas, body, wick bawah)"),
        _switch("Posisi VPOC", "Use_POC_VP", "Kolom dan filter, langsung berlaku"),
        _section("Delta di POC (+ / -)"),
        _switch("Delta VPOC", "Use_POCD_VP", "Kolom dan filter"),
        _section("Close session vs Value Area"),
        _switch("Close vs VA Volume", "Use_VAC_VP", "Atas VAH, dalam VA, bawah VAL"),
        _section("Developing"),
        _switch("Developing Volume", "Use_Dev_VP"),
        _switch("Developing Bullish", "Use_Dev_Bull"),
        _switch("Developing Bearish", "Use_Dev_Bear"),
    )
    model = _card(
        "Model", "sliders-horizontal",
        _section("Candle"),
        _number_row("Timeframe", "Timeframe", f"{dt.MIN_TF}-{dt.DAY_MIN} menit"),
        _section("Kelompok"),
        _number_row("Jumlah", "Clusters", "0 = otomatis"),
        _number_row("Seed", "Seed"),
        _section("Pola hari"),
        _switch("Normalisasi hari", "Norm_Day", "Range dan volume dibanding hari yang sama"),
        _section("Data latih"),
        _number_row("Dari tahun", "Year_From"),
        _number_row("Sampai tahun", "Year_To"),
        rx.text("Tick TPO/VP mengikuti setting chart hari (intraday: chart per jam); value area 70%.",
                size="1", color_scheme="gray"),
    )
    return rx.box(
        rx.flex(
            rx.text("Setting fitur per candle", size="3", weight="bold"),
            rx.spacer(),
            rx.button("Jalankan", size="1", on_click=s.run, loading=s.Running),
            rx.icon_button(rx.icon("x", size=14), size="1", variant="ghost", on_click=s.toggle_panel),
            align="center", gap="3", width="100%", flex_shrink="0",
        ),
        rx.cond(s.Status != "", rx.text(s.Status, size="1", color_scheme="amber")),
        _preset_bar("fitur"),
        rx.flex(candle, returns, delta, tpo, volume, model, direction="row", gap="8px", flex="1", min_height="0",
                width="100%", overflow_x="auto", overflow_y="hidden", align="stretch"),
        **_DOCK_STYLE,
    )


def _indicator_panel() -> rx.Component:
    s = GMM_State

    def options(flag, *children):
        return rx.cond(flag, rx.vstack(*children, spacing="2", width="100%"))

    tpo = _card(
        "TPO", "layers",
        _section("Tampil"), _switch("Show Session", "Ind_TPO", "Di samping tiap candle"),
        options(s.Ind_TPO,
                _segmented("Bentuk", "Ind_TPO_Shape", ["Histogram", "Kotak TPO"]),
                _section("Tick per baris"), _number_row("Session", "Ind_TPO_Ticks", "0 = ikut Research"),
                _section("Opsi"), _switch("Garis POC / VA", "Ind_TPO_Lines"),
                _switch("Median", "Ind_TPO_Median"), _switch("Developing POC", "Ind_TPO_Dev")),
    )
    volume = _card(
        "Volume Profile", "bar-chart-horizontal",
        _section("Tampil"), _switch("Show Session", "Ind_VP", "Di samping tiap candle"),
        options(s.Ind_VP,
                _switch("Gabung VP + Delta", "Ind_Combine", "Butuh Volume Delta nyala"),
                _section("Tick per baris"), _number_row("Session", "Ind_VP_Ticks", "0 = ikut Research"),
                _section("Opsi"), _segmented("Versi", "Ind_VP_Mode", ["Biasa", "Bull/Bear"]),
                _segmented("Sumber volume", "Ind_VP_Source", ["Candle", "Aggressor"]),
                _switch("Garis POC / VA", "Ind_VP_Lines"), _switch("Developing POC", "Ind_VP_Dev")),
    )
    delta = _card(
        "Volume Delta", "diff",
        _section("Tampil"), _switch("Show Session", "Ind_Delta", "Di samping tiap candle"),
        options(s.Ind_Delta,
                _section("Tick per baris"), _number_row("Session", "Ind_Delta_Ticks", "0 = ikut Research"),
                _section("Opsi"), _segmented("Bentuk", "Ind_Delta_Style", ["Besar", "+ / -"]),
                _segmented("Sumber volume", "Ind_Delta_Source", ["Candle", "Aggressor"])),
    )
    cvd = _card(
        "CVD", "activity",
        _section("Tampil"), _switch("Tampilkan CVD", "Ind_CVD", "Di bawah tiap candle"),
        options(s.Ind_CVD,
                _section("Opsi"), _segmented("Bentuk", "Ind_CVD_Style", ["Candle", "Garis", "+ / -"]),
                _segmented("Satuan", "Ind_CVD_Unit", ["% volume", "BTC"])),
    )
    following = _card(
        "Candle berikutnya", "arrow-right",
        _section("Tampil"), _switch("Show Candle", "Ind_Next", "Di kanan tiap candle"),
        options(s.Ind_Next,
                _section("Opsi"), _segmented("Posisi", "Ind_Next_Pos", ["Harga asli", "Open di 0"]),
                _number_row("Opacity isi", "Ind_Next_Fill", "0 - 1")),
    )
    return rx.box(
        rx.flex(
            rx.text("Setting indikator session", size="3", weight="bold"),
            rx.spacer(),
            rx.icon_button(rx.icon("x", size=14), size="1", variant="ghost", on_click=s.toggle_shape_panel),
            align="center", gap="3", width="100%", flex_shrink="0",
        ),
        _preset_bar("chart"),
        rx.flex(tpo, volume, delta, cvd, following, direction="row", gap="8px", flex="1", min_height="0",
                width="100%", overflow_x="auto", overflow_y="hidden", align="stretch"),
        **_DOCK_STYLE,
    )


def _settings() -> rx.Component:
    """Tombol pembuka panel + badge fitur aktif, seperti baris Setting di tab Research."""
    s = GMM_State
    return rx.vstack(
        rx.flex(
            rx.button(rx.icon("settings-2", size=14), "Setting fitur", size="2",
                      variant=rx.cond(s.Panel_Open, "solid", "surface"), on_click=s.toggle_panel),
            rx.button("Jalankan", size="2", on_click=s.run, loading=s.Running),
            *[rx.cond(getattr(s, name), rx.badge(text, color_scheme="green", variant="soft", size="1"))
              for text, name in _FEATURE_FLAGS],
            spacing="2", wrap="wrap", align="center",
        ),
        rx.text("Timeframe ", s.Timeframe, " menit (1440 = harian, sesi mulai 08.00 WITA), latih ",
                s.Year_From, "-", s.Year_To, ".", size="1", color_scheme="gray"),
        rx.cond(s.Status != "", rx.text(s.Status, size="2", color_scheme="amber")),
        rx.cond(s.Panel_Open, _panel()),
        spacing="2", align="start", width="100%",
    )


def _view_controls() -> rx.Component:
    s = GMM_State
    return rx.flex(
        _select("Sumbu", "Axis_Mode", [AXIS_PCA, AXIS_PAIR], s.Axis_Mode),
        rx.cond(s.Axis_Mode == AXIS_PAIR, rx.flex(
            _select("Sumbu X", "Axis_X", s.Feature_Options, s.Axis_X),
            _select("Sumbu Y", "Axis_Y", s.Feature_Options, s.Axis_Y),
            spacing="3")),
        _check("Elips", "Show_Ellipse", s.Show_Ellipse),
        _field("Ukuran elips (sigma)", "Sigma", s.Sigma, "110px"),
        _field("Opacity isi", "Fill", s.Fill),
        _field("Probabilitas maks (%)", "Max_Prob", s.Max_Prob, "130px"),
        rx.button("Sampel acak", variant="soft", on_click=s.random_day),
        wrap="wrap", spacing="3", align="end", width="100%",
    )


def _day_list() -> rx.Component:
    s = GMM_State

    def row(r):
        return rx.flex(
            rx.box(width="8px", height="8px", border_radius="50%", background=r[3], flex_shrink="0"),
            rx.text(r[0], size="2", weight=rx.cond(s.Picked == r[0], "bold", "regular")),
            rx.spacer(),
            rx.text("K", r[1], " ", r[2], size="1", color_scheme="gray"),
            rx.icon_button(rx.icon("eye", size=14), size="1", title="Lihat Deep Chart",
                           variant=rx.cond(s.Picked == r[0], "solid", "soft"), on_click=s.open_day(r[0])),
            align="center", spacing="2", width="100%",
        )

    return rx.vstack(
        rx.input(value=s.Search, on_change=lambda v: GMM_State.set_value("Search", v),
                 placeholder="Cari, mis. 2024-03 atau 14:00", size="2", width="100%"),
        rx.text(s.Day_Total, rx.cond(s.Result_TF < 1440, " candle", " hari"), size="1", color_scheme="gray"),
        rx.box(rx.vstack(rx.foreach(s.Day_Rows, row), spacing="2", width="100%"),
               overflow_y="auto", flex="1", min_height="0", width="100%", padding_right="10px"),
        rx.flex(
            rx.icon_button(rx.icon("chevron-left", size=14), size="1", variant="soft", on_click=s.turn_page(-1)),
            rx.text("Halaman ", s.Page, " / ", s.Day_Pages, size="1"),
            rx.icon_button(rx.icon("chevron-right", size=14), size="1", variant="soft", on_click=s.turn_page(1)),
            align="center", justify="between", width="100%",
        ),
        width=rx.cond(s.Result_TF < 1440, "300px", "250px"), height="560px", flex_shrink="0", spacing="2", padding="8px",
        border="1px solid #2b2b43", border_radius="8px",
    )


def _cluster_filter() -> rx.Component:
    s = GMM_State

    def chip(c):
        return rx.button(
            rx.box(width="8px", height="8px", border_radius="50%", background=c[2]), c[1],
            size="2", color_scheme="gray", variant=rx.cond(s.Pick_From == c[0], "solid", "soft"),
            on_click=s.set_value("Pick_From", c[0]),
        )

    return rx.flex(
        rx.text("Filter kelompok:", size="2"), rx.foreach(s.Cluster_Chips, chip),
        wrap="wrap", spacing="2", align="center", width="100%",
    )


def _prev_filter() -> rx.Component:
    s = GMM_State

    def chip(kind: str):
        return rx.button(kind, size="2", color_scheme="gray", variant=rx.cond(s.Pick_Prev == kind, "solid", "soft"),
                         on_click=s.set_value("Pick_Prev", kind))

    return rx.flex(
        rx.text(rx.cond(s.Result_TF < 1440, "Close vs candle sebelumnya:", "Close vs candle kemarin:"), size="2"), *[chip(k) for k in (ALL, *dt.PREV_KINDS)],
        wrap="wrap", spacing="2", align="center", width="100%",
    )


def _delta_filter() -> rx.Component:
    s = GMM_State

    def chip(kind: str):
        return rx.button(kind, size="2", color_scheme="gray", variant=rx.cond(s.Pick_Delta == kind, "solid", "soft"),
                         on_click=s.set_value("Pick_Delta", kind))

    return rx.flex(
        rx.text("Absorpsi:", size="2"), *[chip(k) for k in (ALL, *dt.DELTA_KINDS)],
        wrap="wrap", spacing="2", align="center", width="100%",
    )


def _pattern_filter() -> rx.Component:
    s = GMM_State

    def chip(kind: str):
        return rx.button(kind, size="2", color_scheme="gray",
                         variant=rx.cond(s.Pick_Pattern == kind, "solid", "soft"),
                         on_click=s.set_value("Pick_Pattern", kind))

    return rx.flex(
        rx.text("Pola candle:", size="2"), *[chip(k) for k in (ALL, *dt.PATTERNS)],
        wrap="wrap", spacing="2", align="center", width="100%",
    )


def _return_filter() -> rx.Component:
    s = GMM_State

    def chip(kind: str):
        return rx.button(kind, size="2", color_scheme="gray",
                         variant=rx.cond(s.Pick_Return == kind, "solid", "soft"),
                         on_click=s.set_value("Pick_Return", kind))

    return rx.flex(
        rx.text("Arah return:", size="2"), *[chip(k) for k in (ALL, dt.RETURN_UP, dt.RETURN_DOWN)],
        rx.cond(s.Has_Zero, chip(dt.RETURN_ZERO)),
        wrap="wrap", spacing="2", align="center", width="100%",
    )


def _cvd_filter() -> rx.Component:
    s = GMM_State

    def chip(kind):
        return rx.button(kind, size="2", color_scheme="gray", variant=rx.cond(s.Pick_CVD == kind, "solid", "soft"),
                         on_click=s.set_value("Pick_CVD", kind))

    return rx.flex(rx.text("Letak CVD:", size="2"), rx.foreach(s.CVD_Chips, chip),
                   wrap="wrap", spacing="2", align="center", width="100%")


def _poc_filter(title: str, name: str, kinds: list = dt.POC_ZONES) -> rx.Component:
    s = GMM_State

    def chip(kind: str):
        return rx.button(kind, size="2", color_scheme="gray",
                         variant=rx.cond(getattr(s, name) == kind, "solid", "soft"), on_click=s.set_value(name, kind))

    return rx.flex(rx.text(title, size="2"), *[chip(k) for k in (ALL, *kinds)],
                   wrap="wrap", spacing="2", align="center", width="100%")


def _shapes() -> rx.Component:
    """Candle yang lolos filter, berjajar dengan open di 0."""
    s = GMM_State
    return rx.vstack(
        rx.flex(
            rx.vstack(
                rx.text("Bentuk candle (open disejajarkan di 0)", size="2", weight="bold"),
                rx.text("Ikut filter di atas; pilih satu kelompok untuk membandingkan. Urut dari yang terbaru ke terlama.",
                        size="1", color_scheme="gray"),
                spacing="1",
            ),
            rx.spacer(),
            rx.button(rx.icon("settings-2", size=14), "Setting indikator", size="2",
                      variant=rx.cond(s.Shape_Panel, "solid", "surface"), on_click=s.toggle_shape_panel),
            _field("Candle per halaman", "Shape_Size", s.Shape_Size, "130px"),
            rx.button("Sebelumnya", size="2", variant="soft", on_click=s.turn_shape(-1)),
            rx.text(s.Shape_Page, " / ", s.Shape_Pages, size="2"),
            rx.button("Berikutnya", size="2", variant="soft", on_click=s.turn_shape(1)),
            spacing="3", align="end", wrap="wrap", width="100%",
        ),
        rx.cond((s.Ind_TPO | s.Ind_VP | s.Ind_Delta | s.Ind_CVD) & (s.Shape_Size.to(int) > session_shapes.MAX_SLOTS),
                rx.text(f"Indikator tampil bila candle per halaman paling banyak {session_shapes.MAX_SLOTS}.",
                        size="1", color_scheme="amber")),
        rx.cond(s.Shape_Panel, _indicator_panel()),
        rx.cond(s.Next_Summary != "", rx.text(s.Next_Summary, size="2")),
        rx.cond(s.Entry_Summary != "", rx.text(s.Entry_Summary, size="2", weight="medium")),
        rx.box(rx.plotly(data=s.Shape_Figure, width="100%",
                         config={"displaylogo": False, "scrollZoom": False}),
               width="100%", border="1px solid #2b2b43", border_radius="8px", overflow="hidden"),
        spacing="2", width="100%",
    )


def _guide() -> rx.Component:
    return rx.card(
        rx.vstack(
            rx.text("Cara membaca tabel", size="2", weight="bold"),
            rx.grid(
                rx.foreach(GMM_State.Guide_Rows, lambda g: rx.box(
                    rx.text(g[0], size="2", weight="bold"), rx.text(g[1], size="1", color_scheme="gray"),
                )),
                columns=rx.breakpoints(initial="1", sm="2", lg="3"), spacing="3", width="100%",
            ),
            spacing="2", width="100%",
        ),
        width="100%",
    )


def _saved_days() -> rx.Component:
    s = GMM_State
    return rx.flex(
        rx.text("Tanggal tersimpan:", size="2"),
        rx.foreach(s.Saved, lambda d: rx.flex(
            rx.button(d, size="1", variant=rx.cond(s.Picked == d, "solid", "soft"), on_click=s.view_day(d)),
            rx.icon_button(rx.icon("x", size=12), size="1", variant="ghost", color_scheme="gray",
                           on_click=s.remove_day(d), title="Hapus"),
            align="center", spacing="1",
        )),
        rx.cond(s.Saved.length() > 0, rx.button("Hapus semua", size="1", variant="outline", color_scheme="gray",
                                                 on_click=s.clear_days),
                rx.text("belum ada, klik satu titik", size="1", color_scheme="gray")),
        wrap="wrap", spacing="3", align="center", width="100%",
    )


def _table() -> rx.Component:
    s = GMM_State

    def cell(c):
        top = c[1] == "1"
        return rx.table.cell(
            c[0],
            background=rx.cond(top, f"rgba(255,167,38,{s.Mark_Level})", "transparent"),   # warna Volatility Profile
            color=rx.cond(top & (s.Mark_Level > 0.55), "#131722", "inherit"),              # tetap terbaca
        )

    def group(c):
        active = s.Pick_From == c[0].split(" ")[0]
        return rx.table.cell(rx.flex(
            rx.icon_button(rx.icon("eye", size=14), size="1", variant=rx.cond(active, "solid", "ghost"),
                           on_click=s.view_group(c[0]), title="Lihat bentuk candle kelompok ini"),
            rx.text(c[0], white_space="nowrap"), spacing="3", align="center",
        ))

    def line(r):
        return rx.table.row(rx.foreach(r, lambda c, i: rx.cond(i == 0, group(c), cell(c))))

    return rx.box(
        rx.table.root(
            rx.table.header(rx.table.row(rx.foreach(s.Table_Head, lambda h: rx.table.column_header_cell(h)))),
            rx.table.body(rx.foreach(s.Table_Rows, line)),
            size="1", variant="surface",
        ),
        overflow_x="auto", width="100%",
    )


def _train_test_table() -> rx.Component:
    s = GMM_State
    return rx.cond(
        s.Test_Rows.length() > 0,
        rx.vstack(
            rx.text("Latih -> uji: candle berikutnya", size="2", weight="bold"),
            rx.text("Latih = tahun latih di kartu Model, uji = candle di luar tahun itu. Latih + / Uji + = persen candle "
                    "berikutnya yang hijau; bandingkan dengan baris Semua candle. Konsisten = latih dan uji searah "
                    "dan besarnya mirip. Return = rata-rata (close - open) candle berikutnya, belum dipotong biaya. "
                    "Candle sedikit = angka mudah berubah.", size="1", color_scheme="gray"),
            rx.box(
                rx.table.root(
                    rx.table.header(rx.table.row(rx.foreach(s.Test_Head, lambda h: rx.table.column_header_cell(h)))),
                    rx.table.body(rx.foreach(s.Test_Rows, lambda r: rx.table.row(
                        rx.foreach(r, lambda c: rx.table.cell(c, white_space="nowrap"))))),
                    size="1", variant="surface",
                ),
                overflow_x="auto", width="100%",
            ),
            spacing="2", width="100%", align="start",
        ),
    )


def machine_learning() -> rx.Component:
    s = GMM_State
    return rx.vstack(
        rx.heading("Gaussian Mixture: tipe candle", size="5"),
        rx.text("BTCUSDT futures dari data 1 menit lokal. Model dilatih pada tahun latih saja.", size="2",
                color_scheme="gray"),
        rx.flex(usage_card(
            "Gaussian Mixture",
            "Mengelompokkan candle yang cirinya mirip, tanpa diberi tahu jawabannya.",
            "Menemukan tipe candle (misalnya sempit, lebar, momentum) untuk dipelajari dan dijadikan filter backtest.",
            "Persentase = keyakinan bahwa candle milik kelompok itu, bukan peluang harga naik.",
            "Kelompoknya berkaitan dengan besar gerakan, bukan arah. Biarkan Normalisasi hari di kartu Model menyala agar "
            "akhir pekan tidak menjadi kelompok sendiri."), width="100%"),
        _settings(),
        rx.cond(
            s.Table_Rows.length() > 0,
            rx.vstack(
                rx.text(s.Info, size="2"),
                _view_controls(),
                _cluster_filter(),
                rx.cond(s.Has_Return, _return_filter()),
                rx.cond(s.Use_CVD_Range, _cvd_filter()),
                rx.cond(s.Use_POC_TPO, _poc_filter("Posisi TPO POC:", "Pick_POC_TPO")),
                rx.cond(s.Use_POC_VP, _poc_filter("Posisi VPOC:", "Pick_POC_VP")),
                rx.cond(s.Use_POCD_TPO, _poc_filter("Delta TPO POC:", "Pick_POCD_TPO", dt.POC_DELTAS)),
                rx.cond(s.Use_POCD_VP, _poc_filter("Delta VPOC:", "Pick_POCD_VP", dt.POC_DELTAS)),
                rx.cond(s.Use_VAC_TPO, _poc_filter("Close vs VA TPO:", "Pick_VAC_TPO", dt.VA_CLOSES)),
                rx.cond(s.Use_VAC_VP, _poc_filter("Close vs VA Volume:", "Pick_VAC_VP", dt.VA_CLOSES)),
                rx.cond(s.Has_Shape, _pattern_filter()),
                rx.cond(s.Has_Prev, _prev_filter()),
                rx.cond(s.Has_Level, _delta_filter()),
                rx.flex(
                    rx.box(
                        rx.plotly(data=s.Figure, width="100%", height="560px",
                                  on_click=lambda pts: GMM_State.click_point(pts),
                                  config={"displaylogo": False, "scrollZoom": False}),
                        flex="1", min_width="0", border="1px solid #2b2b43", border_radius="8px",
                        overflow="hidden",
                    ),
                    _day_list(),
                    spacing="3", width="100%", align="start",
                ),
                rx.text("Rata-rata fitur per kelompok (nilai asli, seluruh hari)", size="2", weight="bold"),
                _guide(),
                rx.flex(
                    _field("Opacity tanda nilai terbesar (0-1)", "Mark_Alpha", s.Mark_Alpha, "200px"),
                    spacing="3", align="end",
                ),
                _table(),
                rx.box(_shapes(), id="gmm-shapes", width="100%"),
                _train_test_table(),
                _saved_days(),
                width="100%", spacing="3", align="start",
            ),
        ),
        rx.cond(
            s.Picked != "",
            rx.vstack(
                rx.text(s.Picked_Text, size="2", weight="bold"),
                rx.box(Session_Chart(), width="100%"),
                width="100%", spacing="2", align="start", id="gmm-deepchart",
            ),
        ),
        on_mount=s.load,
        width="100%", spacing="3", align="start",
    )
