"""Tab Machine Learning: prediksi volatilitas session berikutnya.

Angka utama = gabungan HAR-X dan LightGBM. HMM memberi label rezim, DTW mencari session yang mirip.
Rumusnya di ``analytics/volatility.py``.
"""
from __future__ import annotations

import asyncio

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import reflex as rx

from numora_quant._quant_core_calculation._1_data_n_research.analytics import volatility as vol
from numora_quant._quant_core_visual._1_data_n_research._components.data_cmp.data_cmp_helper import vol_store as store
from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.chart_settings_panel import _DOCK_STYLE
from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.ml_gmm import (
    BG,
    _card,
    _number_row,
    _section,
    _switch,
    machine_learning,
    usage_card,
)
from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.research_chart_opt import (
    DATA_DIR_BASE,
    Chart_State,
    Session_Chart,
)

VIEWS = ("Prediksi", "Rezim HMM", "Session mirip", "Ketepatan")
MAIN, PLAIN, BAR = "#FFA726", "#90A4AE", "rgba(120,144,156,0.45)"
STATE_COLORS = ("#42A5F5", "#78909C", "#FFA726")        # sempit, normal, lebar: bukan hijau / merah agar tidak dibaca arah
SCROLL_JS = "setTimeout(()=>document.getElementById('vol-deepchart')?.scrollIntoView({behavior:'smooth'}),400)"

# model -> (apa ini, kegunaan, cara baca, batasan)
USAGE = {
    "HAR biasa": (
        "Regresi dari volatilitas kemarin, rata-rata 7 hari, dan rata-rata 30 hari.",
        "Garis pembanding. Model yang lebih rumit baru layak dipakai bila mengalahkan ini.",
        "Garis putus-putus abu-abu di grafik.",
        "Tidak tahu nama hari: Senin ditebak terlalu rendah, Sabtu terlalu tinggi."),
    "HAR-X": (
        "HAR ditambah nama hari session yang akan datang, dilatih dari data terbaru saja.",
        "Memperkirakan besar gerakan besok sambil memperhitungkan akhir pekan yang sepi.",
        "Dipakai di dalam angka utama. Pengaruh tiap hari terlihat di kotak Pola hari.",
        "Tidak tahu berita atau jadwal rilis data ekonomi."),
    "LightGBM kuantil": (
        "Banyak pohon keputusan kecil yang belajar batas bawah, tengah, dan batas atas.",
        "Memberi pita: seberapa kecil dan seberapa besar gerakan yang masih wajar. Berguna untuk "
        "jarak stop, target, dan ukuran posisi.",
        "Pita oranye tipis. Bawaan 10-90%: sekitar 8 dari 10 session jatuh di dalamnya.",
        "Sekitar 2 dari 10 session tetap keluar dari pita, terutama saat ada kejutan."),
    "HMM": (
        "Menebak keadaan pasar yang tidak terlihat (Sempit, Normal, Lebar) dari range yang sudah dibandingkan "
        "dengan kebiasaan hari itu.",
        "Memberi label suasana pasar, misalnya untuk memilah hasil backtest per rezim.",
        "Persentase = keyakinan model. State cenderung bertahan beberapa hari.",
        "Bukan sinyal arah dan bukan tanda breakout. Panic adalah aturan terpisah, bukan state HMM."),
    "DTW": (
        "Membandingkan jalur volatilitas per 30 menit; jamnya boleh bergeser sampai 2 jam.",
        "Mencari session lama yang ritmenya mirip untuk dipelajari di chart, dan sebagai pembanding perkiraan.",
        "Jarak kecil = lebih mirip. Klik mata untuk membuka session itu di Deep Chart.",
        "Kemiripan bentuk harga tidak menebak arah, jadi arah tidak ditampilkan."),
}
VIEW_USAGE = {
    "Prediksi": ("HAR biasa", "HAR-X", "LightGBM kuantil"),
    "Rezim HMM": ("HMM",),
    "Session mirip": ("DTW",),
}


def _date(text: str) -> str:
    stamp = pd.to_datetime(text, errors="coerce")
    return "" if pd.isna(stamp) else stamp.strftime("%Y-%m-%d")


def _day(stamp: pd.Timestamp) -> str:
    return f"{vol.DAYS[stamp.dayofweek]}, {stamp:%Y-%m-%d}"


def _pct(value: float) -> str:
    return "-" if pd.isna(value) else f"{value * 100:.2f}%"


class Vol_State(rx.State):
    # berlaku setelah Jalankan
    Low         : str = "10"       # batas bawah pita, %
    High        : str = "90"
    Train_Days  : str = "730"      # data latih HAR-X, hari terakhir
    Year_From   : str = "2024"     # tahun pertama yang diprediksi
    Weeks       : str = "52"       # kejadian hari yang sama untuk normalisasi HMM dan Pola hari
    # langsung berlaku
    Panic_Drop  : str = "5"
    Similar     : str = "20"
    Same_Day    : bool = True
    Bars        : str = "120"
    Target      : str = "Range"
    View        : str = VIEWS[0]

    Panel_Open  : bool = False
    Running     : bool = False
    Status      : str = ""
    Anchor      : str = ""         # session terakhir yang sudah close; prediksinya untuk session sesudahnya
    Opened      : str = ""         # session yang dibuka di Deep Chart
    Version     : int = 0
    _result     : dict = {}

    _SAVE_KEYS = ("Low", "High", "Train_Days", "Year_From", "Weeks", "Panic_Drop", "Similar", "Same_Day", "Bars",
                  "Target", "View")
    _RERUN_KEYS = ("Low", "High", "Train_Days", "Year_From", "Weeks")

    @staticmethod
    def _number(text: str, default: float, low: float, high: float) -> float:
        try:
            value = float(str(text).replace(",", "."))
        except ValueError:
            return default
        return min(max(value, low), high) if np.isfinite(value) else default

    @rx.event
    def load(self):
        data = store.read_json(DATA_DIR_BASE, "settings.json", {})
        for k in self._SAVE_KEYS:
            if k in data and isinstance(data[k], type(getattr(self, k))):
                setattr(self, k, data[k])
        if self.View not in VIEWS:
            self.View = VIEWS[0]
        if self.Target not in vol.TARGETS:
            self.Target = "Range"
        if not self.Running:
            result = store.load_result(DATA_DIR_BASE)
            if result:
                self._apply(result)
        return Chart_State.load_Settings

    @rx.event
    def set_value(self, name: str, value: str):
        if name not in self._SAVE_KEYS:
            return
        setattr(self, name, value)
        self._persist()
        self.Version += 1

    @rx.event
    def set_flag(self, name: str, value: bool):
        if name == "Same_Day":
            self.Same_Day = bool(value)
            self._persist()
            self.Version += 1

    def _persist(self):
        try:
            store.write_json(DATA_DIR_BASE, "settings.json", {k: getattr(self, k) for k in self._SAVE_KEYS})
        except OSError as e:
            print(f"[vol] gagal menyimpan setting: {e}")

    @rx.event
    def toggle_panel(self):
        self.Panel_Open = not self.Panel_Open

    def _settings(self) -> dict:
        """Setting model dalam angka; ValueError bila ada yang tidak masuk akal."""
        low, high, train, year, weeks = (float(str(getattr(self, k)).replace(",", ".")) for k in self._RERUN_KEYS)
        if not 0 < low < 50 < high < 100:
            raise ValueError("pita bawah harus 1-49 dan pita atas 51-99")
        if train < vol.MIN_TRAIN:
            raise ValueError(f"data latih HAR-X minimal {vol.MIN_TRAIN} hari")
        if weeks < 4:
            raise ValueError("pola hari minimal 4 minggu")
        return {"low": low, "high": high, "train_days": int(train), "year_from": int(year), "weeks": int(weeks)}

    @rx.event
    async def run(self):
        if self.Running:
            return
        try:
            meta = self._settings()
        except ValueError as e:
            self.Status = f"Periksa angka: {e}."
            return
        self.Running, self.Status = True, "Menyiapkan data..."
        yield
        try:
            gen, days = store.build_days(DATA_DIR_BASE), None
            while days is None:
                done, total, days = await asyncio.to_thread(next, gen)
                if days is None:
                    self.Status = f"Membaca data 1 menit {done}/{total} file (hanya file baru)..."
                    yield
            if days.empty:
                self.Status = "Data 1 menit lokal belum ada."
            else:
                meta["engine"], pred = await asyncio.to_thread(vol.quantile_engine), {}
                for name, column in vol.TARGETS.items():
                    self.Status = f"Melatih ulang tiap bulan sejak {meta['year_from']}: {name.lower()}..."
                    yield
                    pred[name] = await asyncio.to_thread(
                        vol.predict, days, column, meta["year_from"], meta["low"] / 100, meta["high"] / 100,
                        meta["train_days"], meta["engine"])
                self.Status = "Mencari rezim HMM..."
                yield
                regime = await asyncio.to_thread(vol.regimes, days, meta["year_from"], meta["weeks"])
                if not pred["Range"][vol.BLEND].notna().any():
                    raise ValueError(f"data sebelum {meta['year_from']} kurang dari {vol.MIN_TRAIN} session, "
                                     "mundurkan data atau majukan tahun uji")
                result = {"days": days, "pred": pred, "regime": regime, "meta": meta}
                await asyncio.to_thread(store.save_result, DATA_DIR_BASE, result)
                self._apply(result)
                self.Status = ""
        except Exception as e:
            self.Status = f"Gagal: {e}"
        self.Running = False

    def _apply(self, result: dict):
        self._result = result
        ready = result["pred"]["Range"][vol.BLEND].notna()
        self.Anchor = result["days"].loc[ready, "date"].iloc[-1].strftime("%Y-%m-%d") if ready.any() else ""
        self.Opened = ""
        self.Version += 1

    # ---------------------------------------------------------------- session acuan
    def _row(self) -> int:
        """Baris session acuan; -1 bila belum ada."""
        if not self._result or not self.Anchor:
            return -1
        found = np.flatnonzero(self._result["days"]["date"] == pd.Timestamp(self.Anchor))
        return int(found[0]) if len(found) else -1

    def _predicted(self, date: str) -> bool:
        days = self._result["days"] if self._result else None
        if days is None:
            return False
        ready = self._result["pred"]["Range"][vol.BLEND].notna()
        return bool((ready & (days["date"] == pd.Timestamp(date))).any())

    @rx.event
    def set_anchor(self, value: str):
        date = _date(value)
        if not date:
            return
        if not self._predicted(date):
            return rx.toast.warning(f"Belum ada prediksi untuk session {date}.")
        self.Anchor = date
        self.Version += 1

    @rx.event
    def latest(self):
        if self._result:
            self._apply(self._result)

    @rx.event
    def click_bar(self, points: list[dict] = []):
        """Batang di grafik = session yang diprediksi, jadi acuannya satu hari sebelumnya."""
        date = _date(str((points or [{}])[0].get("x", "")))
        if date:
            return Vol_State.set_anchor((pd.Timestamp(date) - pd.Timedelta(days=1)).strftime("%Y-%m-%d"))

    @rx.event
    async def open_session(self, date: str):
        self.Opened = date
        chart = await self.get_state(Chart_State)
        chart.Selected_Days = [f"{date}T08:00:00+08:00"]
        chart.Drill_Hours, chart.Drill_Hour = [], -1
        return rx.call_script(SCROLL_JS)

    # ---------------------------------------------------------------- isi layar
    @rx.var
    def Info(self) -> str:
        _ = self.Version
        if not self._result:
            return ""
        m, days = self._result["meta"], self._result["days"]
        text = (f"{len(days)} session sampai {days['date'].iloc[-1]:%Y-%m-%d}. Prediksi maju sejak {m['year_from']}, "
                f"dilatih ulang tiap awal bulan hanya dari masa lalu. Pita {m['low']:g}-{m['high']:g}%, mesin "
                f"{m['engine']}.")
        try:
            now = self._settings()
        except ValueError:
            return text
        return text + (" Setting berubah: klik Jalankan." if any(now[k] != m[k] for k in now) else "")

    @rx.var
    def Tiles(self) -> list[list[str]]:
        """[judul, angka besar, keterangan]."""
        _ = self.Version
        i = self._row()
        if i < 0:
            return []
        days, meta = self._result["days"], self._result["meta"]
        p, reg = self._result["pred"][self.Target].iloc[i], self._result["regime"].iloc[i]
        close, target = days["close"].iloc[i], days["date"].iloc[i] + pd.Timedelta(days=1)
        value, low, high = (float(np.exp(p[k])) for k in (vol.BLEND, "low", "high"))
        points = (f"sekitar {value * close:,.0f} poin dari close {close:,.0f}".replace(",", ".")
                  if self.Target == "Range" else "volatilitas terealisasi 1 session, dari return 5 menit")
        column = vol.TARGETS[self.Target]
        same = days.loc[:i, column][days["wd"].loc[:i] == target.dayofweek].dropna().tail(meta["weeks"])
        usual = value / float(np.exp(same.mean())) if len(same) else np.nan
        tiles = [
            [f"{self.Target} {_day(target)}", _pct(value), points],
            [f"Pita {meta['low']:g}-{meta['high']:g}%", f"{_pct(low)} - {_pct(high)}",
             f"sekitar {meta['high'] - meta['low']:g} dari 100 session jatuh di sini"],
            [f"Dibanding {vol.DAYS[target.dayofweek]} biasa", "-" if pd.isna(usual) else f"{usual:.2f}x",
             f"1x = sama dengan {len(same)} {vol.DAYS[target.dayofweek]} terakhir"],
        ]
        if pd.notna(reg["state"]):
            state = int(reg["state"])
            alarm = vol.panic(days.iloc[[i]], self._result["regime"]["state"].iloc[[i]], self._panic()).iloc[0]
            tiles.append(["Rezim HMM saat ini", vol.STATES[state] + (" + Panic" if alarm else ""),
                          f"yakin {reg[f'p{state}']:.0%}; besok tetap {vol.STATES[state]} {reg[f'next{state}']:.0%}"])
        actual = p["actual"]
        tiles.append(["Kenyataan", _pct(np.exp(actual)) if pd.notna(actual) else "Belum ada",
                      ("di dalam pita" if low <= np.exp(actual) <= high else "di luar pita") if pd.notna(actual)
                      else "data session ini belum diunduh atau belum selesai"])
        return tiles

    def _panic(self) -> float:
        return self._number(self.Panic_Drop, 5, 0.1, 90)

    def _window(self) -> slice:
        n, i = len(self._result["days"]), self._row()
        bars = int(self._number(self.Bars, 120, 20, 2000))
        end = n if i >= n - bars else min(i + bars // 4 + 1, n)
        return slice(max(end - bars, 0), end)

    @rx.var
    def Figure(self) -> go.Figure:
        _ = self.Version
        fig = go.Figure()
        i = self._row()
        if i >= 0:
            w = self._window()
            days, p = self._result["days"].iloc[w], self._result["pred"][self.Target].iloc[w]
            x = days["date"] + pd.Timedelta(days=1)
            show = lambda column: np.exp(p[column]) * 100
            fig.add_bar(x=x, y=show("actual"), name="Kenyataan", marker_color=BAR, hovertemplate="%{y:.2f}%")
            fig.add_scatter(x=x, y=show("high"), line=dict(width=0), showlegend=False, name="Batas atas",
                            hovertemplate="%{y:.2f}%")
            fig.add_scatter(x=x, y=show("low"), line=dict(width=0), fill="tonexty", name="Pita LightGBM",
                            fillcolor="rgba(255,167,38,0.16)", hovertemplate="%{y:.2f}%")
            fig.add_scatter(x=x, y=show(vol.HAR), name="HAR biasa", line=dict(color=PLAIN, width=1.2, dash="dot"),
                            hovertemplate="%{y:.2f}%")
            fig.add_scatter(x=x, y=show(vol.BLEND), name="Perkiraan utama", line=dict(color=MAIN, width=2),
                            hovertemplate="%{y:.2f}%")
            chosen = self._result["pred"][self.Target].iloc[i]
            fig.add_scatter(x=[self._result["days"]["date"].iloc[i] + pd.Timedelta(days=1)],
                            y=[np.exp(chosen[vol.BLEND]) * 100], mode="markers", name="Session acuan",
                            marker=dict(size=11, color=MAIN, line=dict(color="white", width=1.5)), hoverinfo="skip")
        return self._style(fig, f"{self.Target} session (%)")

    @rx.var
    def Regime_Figure(self) -> go.Figure:
        _ = self.Version
        fig = go.Figure()
        if self._row() >= 0:
            w = self._window()
            days, reg = self._result["days"].iloc[w], self._result["regime"].iloc[w]
            for state, (name, color) in enumerate(zip(vol.STATES, STATE_COLORS)):
                mask = reg["state"] == state
                fig.add_bar(x=days["date"][mask], y=np.exp(reg["rel"][mask]), name=name, marker_color=color,
                            hovertemplate="%{y:.2f}x biasanya")
            alarm = vol.panic(days, reg["state"], self._panic())
            if alarm.any():
                fig.add_scatter(x=days["date"][alarm], y=np.exp(reg["rel"][alarm]), mode="markers", name="Panic",
                                marker=dict(symbol="triangle-down", size=10, color="white"), hoverinfo="skip")
            fig.add_hline(y=1, line=dict(color="rgba(255,255,255,0.35)", width=1, dash="dot"))
        return self._style(fig, "Range dibanding biasanya di hari itu (x)")

    @staticmethod
    def _style(fig: go.Figure, title: str) -> go.Figure:
        fig.update_layout(
            template="plotly_dark", paper_bgcolor=BG, plot_bgcolor=BG, margin=dict(l=55, r=15, t=36, b=36),
            hovermode="x unified", bargap=0.15, barmode="overlay", dragmode="pan",
            legend=dict(orientation="h", y=1.09, x=0), yaxis=dict(title=title, rangemode="tozero", gridcolor="#2b2b43"),
            xaxis=dict(gridcolor="#2b2b43", hoverformat="%a, %Y-%m-%d"))
        return fig

    @rx.var
    def Weekdays(self) -> list[list[str]]:
        """[hari, kelipatan, opacity]: pola hari sampai session acuan."""
        _ = self.Version
        i = self._row()
        if i < 0:
            return []
        days = self._result["days"].iloc[:i + 1]
        level = vol.weekday_pattern(days[vol.TARGETS[self.Target]], days["wd"], self._result["meta"]["weeks"])
        low, high = min(level), max(level)
        return [[name, f"{v:.2f}x", f"{0.08 + 0.72 * (v - low) / max(high - low, 1e-9):.2f}"]
                for name, v in zip(vol.DAYS, level)]

    @rx.var
    def Regime_Rows(self) -> list[list[str]]:
        _ = self.Version
        if not self._result:
            return []
        return vol.regime_table(self._result["days"], self._result["regime"], self._panic())

    def _neighbours(self) -> pd.DataFrame:
        i = self._row()
        if i < 0:
            return pd.DataFrame()
        near = vol.similar(self._result["days"], i, int(self._number(self.Similar, 20, 1, 200)), self.Same_Day)
        column = self._result["days"][vol.TARGETS[self.Target]]
        near["now"], near["after"] = column.iloc[near["row"]].to_numpy(), column.shift(-1).iloc[near["row"]].to_numpy()
        return near

    @rx.var
    def Similar_Rows(self) -> list[list[str]]:
        """[tanggal, hari, jarak, session itu, session besoknya]."""
        _ = self.Version
        near = self._neighbours() if self.View == "Session mirip" else pd.DataFrame()
        dates = self._result["days"]["date"] if len(near) else None
        return [[f"{dates.iloc[int(r.row)]:%Y-%m-%d}", vol.DAYS[dates.iloc[int(r.row)].dayofweek], f"{r.distance:.2f}",
                 _pct(np.exp(r.now)), _pct(np.exp(r.after))] for r in near.itertuples()]

    @rx.var
    def Similar_Text(self) -> str:
        _ = self.Version
        near = self._neighbours() if self.View == "Session mirip" else pd.DataFrame()
        if near.empty:
            return "Belum ada session pembanding."
        i = self._row()
        mean = float(np.exp(near["after"].mean()))
        main = float(np.exp(self._result["pred"][self.Target][vol.BLEND].iloc[i]))
        return (f"Session acuan {_day(self._result['days']['date'].iloc[i])}. Setelah {len(near)} session paling mirip, "
                f"{self.Target.lower()} besoknya rata-rata {_pct(mean)}. Perkiraan utama: {_pct(main)}.")

    @rx.var
    def Score_Head(self) -> list[str]:
        _ = self.Version
        if not self._result:
            return []
        rows = vol.score(self._result["pred"][self.Target], self._result["days"]["date"].dt.year)
        return ["Model"] + [f"{r['period']} ({r['n']})" for r in rows]

    def _scores(self, key: str, form) -> list[list[list[str]]]:
        """Sel = [teks, "1" bila terbaik di kolomnya]."""
        rows = vol.score(self._result["pred"][self.Target], self._result["days"]["date"].dt.year)
        best = [(max if key == "r2" else min)(r[key].values()) for r in rows]
        return [[[name, ""]] + [["-" if pd.isna(r[key][m]) else form(r[key][m]), "1" if r[key][m] == b else ""]
                                for r, b in zip(rows, best)]
                for m, name in zip(vol.MODELS, (vol.HAR, vol.HARX, "LightGBM (tengah)", "Gabungan = perkiraan utama"))]

    @rx.var
    def R2_Rows(self) -> list[list[list[str]]]:
        _ = self.Version
        return self._scores("r2", lambda v: f"{v:.2f}") if self._result else []

    @rx.var
    def Miss_Rows(self) -> list[list[list[str]]]:
        _ = self.Version
        if not self._result:
            return []
        rows = vol.score(self._result["pred"][self.Target], self._result["days"]["date"].dt.year)
        inside = [["Isi pita (kenyataan di dalam)", ""]] + [[f"{r['inside']:.0%}", ""] for r in rows]
        return self._scores("miss", _pct) + [inside]


# -------------------------------------------------------------------- komponen
def _tile(t) -> rx.Component:
    return rx.card(
        rx.text(t[0], size="1", color_scheme="gray"),
        rx.text(t[1], size="6", weight="bold", white_space="nowrap"),
        rx.text(t[2], size="1", color_scheme="gray"),
        flex="1 1 190px",
    )


def _usage(*views: str) -> rx.Component:
    names = [name for view in views for name in VIEW_USAGE[view]]
    return rx.vstack(
        rx.text("Kegunaan model", size="2", weight="bold"),
        rx.flex(*[usage_card(name, *USAGE[name]) for name in names], wrap="wrap", spacing="3", width="100%",
                align="stretch"),
        width="100%", spacing="2")


def _plot(figure, **extra) -> rx.Component:
    return rx.box(rx.plotly(data=figure, width="100%", height="430px",
                            config={"displaylogo": False, "scrollZoom": False}, **extra),
                  width="100%", min_height="430px", border="1px solid #2b2b43", border_radius="8px", overflow="hidden")


def _note(text) -> rx.Component:
    return rx.text(text, size="1", color_scheme="gray")


def _table(head, body) -> rx.Component:
    return rx.box(rx.table.root(rx.table.header(rx.table.row(head)), rx.table.body(body), size="1", variant="surface"),
                  overflow_x="auto", width="100%")


def _forecast() -> rx.Component:
    s = Vol_State
    return rx.vstack(
        _note("Batang = kenyataan, garis oranye = perkiraan utama, pita = rentang wajar. Titik oranye = session acuan. "
              "Klik batang untuk melihat perkiraan yang dibuat sehari sebelumnya."),
        _plot(s.Figure, on_click=lambda pts: Vol_State.click_bar(pts)),
        rx.text("Pola hari", size="2", weight="bold"),
        _note("Kelipatan tiap hari terhadap rata-rata mingguan, dari minggu-minggu terakhir. Makin pekat makin besar "
              "gerakannya; warna tidak berarti naik atau turun."),
        rx.flex(rx.foreach(s.Weekdays, lambda d: rx.box(
            rx.text(d[0], size="1"), rx.text(d[1], size="3", weight="bold"),
            background=f"rgba(255,167,38,{d[2]})", border="1px solid rgba(255,255,255,0.12)", border_radius="8px",
            padding="8px 12px", flex="1 1 90px")), wrap="wrap", spacing="2", width="100%"),
        _usage("Prediksi"),
        width="100%", spacing="3", align="start",
    )


def _regime() -> rx.Component:
    s = Vol_State
    heads = ("Rezim", "Session", "Porsi", "Range vs biasanya", "Range besok vs biasanya", "Besok rezim sama",
             "Session turun", "Sabtu-Minggu")
    return rx.vstack(
        _note("Tinggi batang = range session dibanding rata-rata hari yang sama; 1x = biasa. Segitiga putih = Panic."),
        _plot(s.Regime_Figure),
        _note("Kolom range memakai nilai tengah (median). Sabtu-Minggu sekitar 28% di tiap rezim berarti pengaruh nama "
              "hari sudah hilang. Session turun dekat 50% berarti rezim tidak menunjukkan arah. Baris Panic sudah "
              "termasuk di Lebar, dan jumlahnya sedikit sehingga angkanya mudah berubah."),
        _table(rx.fragment(*[rx.table.column_header_cell(h) for h in heads]),
               rx.foreach(s.Regime_Rows, lambda r: rx.table.row(rx.foreach(r, lambda c: rx.table.cell(c))))),
        _usage("Rezim HMM"),
        width="100%", spacing="3", align="start",
    )


def _similar() -> rx.Component:
    s = Vol_State
    heads = ("", "Tanggal", "Hari", "Jarak", rx.fragment(s.Target, " session itu"), rx.fragment(s.Target, " besoknya"))
    return rx.vstack(
        rx.text(s.Similar_Text, size="2"),
        _table(rx.fragment(*[rx.table.column_header_cell(h) for h in heads]),
               rx.foreach(s.Similar_Rows, lambda r: rx.table.row(
                   rx.table.cell(rx.icon_button(rx.icon("eye", size=14), size="1", title="Buka di Deep Chart",
                                                variant=rx.cond(s.Opened == r[0], "solid", "ghost"),
                                                on_click=s.open_session(r[0]))),
                   rx.foreach(r, lambda c: rx.table.cell(c))))),
        rx.cond(s.Opened != "", rx.vstack(
            rx.text(s.Opened, " (mulai 08.00 WITA)", size="2", weight="bold"),
            rx.box(Session_Chart(), width="100%"), width="100%", spacing="2", id="vol-deepchart")),
        _usage("Session mirip"),
        width="100%", spacing="3", align="start",
    )


def _accuracy() -> rx.Component:
    s = Vol_State

    def cell(c):
        return rx.table.cell(c[0], white_space="nowrap",
                             background=rx.cond(c[1] == "1", "rgba(255,167,38,0.30)", "transparent"))

    def table(rows):
        return _table(rx.foreach(s.Score_Head, lambda h: rx.table.column_header_cell(h)),
                      rx.foreach(rows, lambda r: rx.table.row(rx.foreach(r, cell))))

    return rx.vstack(
        rx.text("R2: seberapa banyak naik turunnya terjelaskan", size="2", weight="bold"),
        _note("1 = tepat sempurna, 0 = sama saja dengan menebak rata-rata, negatif = lebih buruk dari rata-rata."),
        table(s.R2_Rows),
        rx.text("Selisih rata-rata dan isi pita", size="2", weight="bold"),
        _note("Selisih = jarak rata-rata perkiraan dari kenyataan, dalam poin persen; makin kecil makin baik. Isi pita "
              "sebaiknya dekat lebar pitanya, misalnya 80% untuk pita 10-90%."),
        table(s.Miss_Rows),
        rx.flex(usage_card("Ketepatan", "Membandingkan prediksi dengan kenyataan yang belum dilihat model saat memprediksi.",
                           "Mengecek apakah model masih layak dipercaya, dan apakah model rumit memang mengalahkan HAR biasa.",
                           "Sel oranye = terbaik di periode itu. Angka dalam kurung = jumlah session.",
                           "Tahun dengan sedikit session mudah berubah. Semua angka soal besar gerakan, bukan untung rugi."), width="100%"),
        width="100%", spacing="3", align="start",
    )


def _panel() -> rx.Component:
    s = Vol_State
    number = lambda *a: _number_row(*a, state=s)
    return rx.box(
        rx.flex(
            rx.text("Setting prediksi volatilitas", size="3", weight="bold"), rx.spacer(),
            rx.button("Jalankan", size="1", on_click=s.run, loading=s.Running),
            rx.icon_button(rx.icon("x", size=14), size="1", variant="ghost", on_click=s.toggle_panel),
            align="center", spacing="3", width="100%", flex_shrink="0",
        ),
        rx.cond(s.Status != "", rx.text(s.Status, size="1", color_scheme="amber")),
        rx.flex(
            _card("Prediksi", "chart-line",
                  _section("Butuh Jalankan"),
                  number("Pita bawah", "Low", "%, 1-49"), number("Pita atas", "High", "%, 51-99"),
                  number("Latih HAR-X", "Train_Days", "hari terakhir, min 300"),
                  number("Uji mulai tahun", "Year_From", "Dinilai sejak tahun ini"),
                  _section("Langsung berlaku"), number("Session di grafik", "Bars", "20-2000")),
            _card("Rezim HMM", "layers",
                  _section("Butuh Jalankan"), number("Pola hari", "Weeks", "minggu terakhir, juga kotak Pola hari"),
                  _section("Langsung berlaku"), number("Batas Panic", "Panic_Drop", "% turun, rezim Lebar")),
            _card("Session mirip", "copy",
                  _section("Langsung berlaku"), number("Jumlah session", "Similar", "1-200"),
                  _switch("Hari yang sama saja", "Same_Day", "Senin dibanding Senin", state=s)),
            direction="row", gap="8px", flex="1", min_height="0", width="100%", overflow_x="auto", overflow_y="hidden",
            align="stretch",
        ),
        **_DOCK_STYLE,
    )


def volatility() -> rx.Component:
    s = Vol_State
    segment = lambda name, items: rx.segmented_control.root(
        *[rx.segmented_control.item(v, value=v) for v in items], value=getattr(s, name),
        on_change=lambda v: Vol_State.set_value(name, v))
    return rx.vstack(
        rx.heading("Prediksi Volatilitas", size="5"),
        rx.text("Memperkirakan seberapa besar gerakan BTCUSDT di session berikutnya, bukan arahnya. Gunakan untuk "
                "mengatur jarak stop, target, dan ukuran posisi.", size="2", color_scheme="gray"),
        rx.flex(
            rx.button(rx.icon("settings-2", size=14), "Setting", size="2", on_click=s.toggle_panel,
                      variant=rx.cond(s.Panel_Open, "solid", "surface")),
            rx.button("Jalankan", size="2", on_click=s.run, loading=s.Running),
            segment("Target", list(vol.TARGETS)),
            rx.cond(s.Anchor != "", rx.flex(
                rx.text("Session acuan", size="1", color_scheme="gray"),
                rx.input(value=s.Anchor, type="date", size="2", on_change=s.set_anchor),
                rx.button("Terbaru", size="1", variant="soft", on_click=s.latest),
                align="center", spacing="2")),
            spacing="3", wrap="wrap", align="center",
        ),
        rx.cond(s.Status != "", rx.text(s.Status, size="2", color_scheme="amber")),
        rx.cond(s.Panel_Open, _panel()),
        rx.cond(
            s.Tiles.length() > 0,
            rx.vstack(
                rx.text(s.Info, size="1", color_scheme="gray"),
                rx.flex(rx.foreach(s.Tiles, _tile), wrap="wrap", spacing="3", width="100%"),
                segment("View", VIEWS),
                rx.match(s.View, ("Rezim HMM", _regime()), ("Session mirip", _similar()), ("Ketepatan", _accuracy()),
                         _forecast()),
                width="100%", spacing="3", align="start",
            ),
            rx.vstack(rx.text("Belum ada hasil. Klik Jalankan; data 1 menit dibaca sekali lalu disimpan.", size="2"),
                      _usage(*VIEW_USAGE),
                      width="100%", spacing="3"),
        ),
        on_mount=s.load, width="100%", spacing="3", align="start",
    )


class ML_Tab_State(rx.State):
    Page: str = "Tipe candle (GMM)"

    @rx.event
    def show(self, page: str):
        self.Page = page


def machine_learning_tab() -> rx.Component:
    """Isi tab Machine Learning: pilih alat, satu alat tampil penuh."""
    pages = ("Tipe candle (GMM)", "Prediksi Volatilitas")
    return rx.vstack(
        rx.segmented_control.root(*[rx.segmented_control.item(p, value=p) for p in pages], value=ML_Tab_State.Page,
                                  on_change=lambda v: ML_Tab_State.show(v), size="2"),
        rx.cond(ML_Tab_State.Page == pages[1], volatility(), machine_learning()),
        width="100%", spacing="4", align="start",
    )
