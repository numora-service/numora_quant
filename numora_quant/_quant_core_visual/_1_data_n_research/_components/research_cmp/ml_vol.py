"""Tab Machine Learning: prediksi volatilitas session berikutnya.

Isinya kesimpulan dengan kalimat biasa, chart candle dengan area gerak yang wajar, pola hari, dan ketepatan.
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
    machine_learning,
    usage_card,
)
from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.ml_profile_similarity import (
    profile_similarity,
)
from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.research_chart_opt import DATA_DIR_BASE

VIEWS = ("Chart area", "Pola hari", "Ketepatan", "Tentang model")
MAIN, PLAIN, BAR = "#FFA726", "#90A4AE", "rgba(120,144,156,0.45)"
INNER, OUTER = "rgba(255,167,38,0.24)", "rgba(255,167,38,0.10)"
MAX_BARS = 6000
ONE_DAY = pd.Timedelta(days=1)

# model -> (apa ini, kegunaan, cara baca, batasan)
USAGE = {
    "HAR-X": (
        "Rumus sederhana dari volatilitas kemarin, rata-rata 7 hari, rata-rata 30 hari, dan nama hari besok.",
        "Memperkirakan besar gerakan besok. Tahu bahwa akhir pekan biasanya sepi.",
        "Dipakai setengah bagian di angka perkiraan range.",
        "Tidak tahu berita atau jadwal rilis data ekonomi."),
    "LightGBM": (
        "Banyak pohon keputusan kecil yang belajar dari seluruh riwayat session.",
        "Memberi setengah bagian lain dari perkiraan range, dan menghitung area dalam serta area luar di chart.",
        "Area lebar = model memperkirakan pasar ramai. Area sempit = diperkirakan tenang.",
        "Kejutan besar tetap bisa menembus area luar."),
}


def _date(text: str) -> str:
    stamp = pd.to_datetime(text, errors="coerce")
    return "" if pd.isna(stamp) else stamp.strftime("%Y-%m-%d")


def _day(stamp: pd.Timestamp) -> str:
    return f"{vol.DAYS[stamp.dayofweek]}, {stamp:%Y-%m-%d}"


def _num(value: float, digits: int = 0) -> str:
    """Angka gaya Indonesia: 49.324 dan 3,98."""
    return "-" if pd.isna(value) else f"{value:,.{digits}f}".translate(str.maketrans(",.", ".,"))


def _pct(value: float, digits: int = 2) -> str:
    return "-" if pd.isna(value) else f"{_num(value * 100, digits)}%"


class Vol_State(rx.State):
    # berlaku setelah Jalankan
    Inner       : str = "50"       # % session yang seluruh geraknya tetap di area dalam
    Outer       : str = "90"
    Train_Days  : str = "730"      # data latih HAR-X, hari terakhir
    Year_From   : str = "2024"     # tahun pertama yang diprediksi
    Weeks       : str = "52"       # kejadian hari yang sama: Pola hari dan pembanding tanpa ML
    # langsung berlaku
    Minutes     : str = "60"       # timeframe candle
    Sessions    : str = "10"       # session di chart area
    Bars        : str = "120"      # session di grafik ketepatan
    View        : str = VIEWS[0]

    Panel_Open  : bool = False
    Running     : bool = False
    Status      : str = ""
    Target      : str = ""         # session yang DIPREDIKSI, memakai data sampai sehari sebelumnya
    Version     : int = 0
    _result     : dict = {}

    _SAVE_KEYS = ("Inner", "Outer", "Train_Days", "Year_From", "Weeks", "Minutes", "Sessions", "Bars", "View")
    _RERUN_KEYS = ("Inner", "Outer", "Train_Days", "Year_From", "Weeks")

    @staticmethod
    def _number(text: str, default: int, low: int, high: int) -> int:
        try:
            value = float(str(text).replace(",", "."))
        except ValueError:
            return default
        return int(min(max(value, low), high)) if np.isfinite(value) else default

    @rx.event
    def load(self):
        data = store.read_json(DATA_DIR_BASE, "settings.json", {})
        for k in self._SAVE_KEYS:
            if isinstance(data.get(k), str):
                setattr(self, k, data[k])
        if self.View not in VIEWS:
            self.View = VIEWS[0]
        if not self.Running:
            result = store.load_result(DATA_DIR_BASE)
            if result:
                self._apply(result)

    @rx.event
    def set_value(self, name: str, value: str):
        if name not in self._SAVE_KEYS:
            return
        setattr(self, name, value)
        try:
            store.write_json(DATA_DIR_BASE, "settings.json", {k: getattr(self, k) for k in self._SAVE_KEYS})
        except OSError as e:
            print(f"[vol] gagal menyimpan setting: {e}")
        self.Version += 1

    @rx.event
    def toggle_panel(self):
        self.Panel_Open = not self.Panel_Open

    def _settings(self) -> dict:
        """Setting model dalam angka; ValueError bila ada yang tidak masuk akal."""
        inner, outer, train, year, weeks = (float(str(getattr(self, k)).replace(",", ".")) for k in self._RERUN_KEYS)
        if not 1 <= inner < outer <= 99:
            raise ValueError("area dalam harus lebih kecil dari area luar, keduanya 1-99")
        if not vol.MIN_TRAIN <= train < 1e5:
            raise ValueError(f"data latih HAR-X minimal {vol.MIN_TRAIN} hari")
        if not 4 <= weeks < 1e4:
            raise ValueError("pola hari minimal 4 minggu")
        return {"inner": inner, "outer": outer, "train_days": int(train), "year_from": int(year), "weeks": int(weeks)}

    @rx.event
    async def run(self):
        if self.Running:
            return
        try:
            meta = self._settings()
        except (ValueError, OverflowError) as e:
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
                self.Status = f"Melatih ulang tiap bulan sejak {meta['year_from']}..."
                yield
                meta["engine"] = await asyncio.to_thread(vol.quantile_engine)
                pred = await asyncio.to_thread(
                    vol.predict, days, meta["year_from"], meta["inner"] / 100, meta["outer"] / 100,
                    meta["train_days"], meta["weeks"], meta["engine"])
                if not pred[vol.BLEND].notna().any():
                    raise ValueError(f"data sebelum {meta['year_from']} kurang dari {vol.MIN_TRAIN} session, "
                                     "mundurkan data atau majukan tahun uji")
                result = {"days": days, "pred": pred, "meta": meta}
                await asyncio.to_thread(store.save_result, DATA_DIR_BASE, result)
                self._apply(result)
                self.Status = ""
        except Exception as e:
            self.Status = f"Gagal: {e}"
        self.Running = False

    def _apply(self, result: dict):
        self._result = result
        ready = result["pred"][vol.BLEND].notna()
        self.Target = f"{result['days'].loc[ready, 'date'].iloc[-1] + ONE_DAY:%Y-%m-%d}" if ready.any() else ""
        self.Version += 1

    # ---------------------------------------------------------------- pilih session
    def _row(self, target: str = "") -> int:
        """Baris data terakhir yang dipakai memprediksi ``target`` (sehari sebelumnya); -1 bila tidak ada."""
        target = target or self.Target
        if not self._result or not target:
            return -1
        found = np.flatnonzero((self._result["days"]["date"] == pd.Timestamp(target) - ONE_DAY)
                               & self._result["pred"][vol.BLEND].notna())
        return int(found[0]) if len(found) else -1

    @rx.event
    def set_target(self, value: str):
        date = _date(value)
        if not date:
            return
        if self._row(date) < 0:
            return rx.toast.warning(f"Belum ada prediksi untuk session {date}.")
        self.Target = date
        self.Version += 1

    @rx.event
    def latest(self):
        if self._result:
            self._apply(self._result)

    @rx.event
    def click_candle(self, points: list[dict] = []):
        """Session mulai 08.00 WITA, jadi candle pukul 03.00 milik tanggal sebelumnya."""
        stamp = pd.to_datetime(str((points or [{}])[0].get("x", "")), errors="coerce")
        if not pd.isna(stamp):
            return Vol_State.set_target(f"{stamp - pd.Timedelta(hours=8):%Y-%m-%d}")

    @rx.event
    def click_bar(self, points: list[dict] = []):
        return Vol_State.set_target(str((points or [{}])[0].get("x", "")))

    # ---------------------------------------------------------------- angka
    def _session(self, i: int) -> dict:
        """Harga session yang diprediksi baris ``i``. ``state``: selesai, berjalan, atau belum."""
        days = self._result["days"]
        if i + 1 < len(days) and pd.notna(days["open"].iloc[i + 1]):
            return {**days.iloc[i + 1][["open", "high", "low"]].to_dict(), "state": "selesai"}
        bar = store.load_candles(DATA_DIR_BASE, [f"{days['date'].iloc[i] + ONE_DAY:%Y-%m-%d}"], 1440)
        if len(bar):
            return {**bar.iloc[0][["open", "high", "low"]].to_dict(), "state": "berjalan"}
        # pasar buka 24 jam: open session berikutnya hampir sama dengan close terakhir
        return {"open": days["close"].iloc[i], "high": np.nan, "low": np.nan, "state": "belum"}

    def _usual(self, i: int) -> float:
        return float(np.exp(self._result["pred"][vol.BLEND].iloc[i] - self._result["pred"][vol.USUAL].iloc[i]))

    @rx.var
    def Info(self) -> str:
        _ = self.Version
        if not self._result:
            return ""
        m, days = self._result["meta"], self._result["days"]
        text = (f"{_num(len(days))} session sampai {days['date'].iloc[-1]:%Y-%m-%d}. Diuji maju sejak {m['year_from']}, "
                f"dilatih ulang tiap awal bulan hanya dari masa lalu. Mesin {m['engine']}.")
        try:
            now = self._settings()
        except (ValueError, OverflowError):
            return text
        return text + (" Setting berubah: klik Jalankan." if any(now[k] != m.get(k) for k in now) else "")

    @rx.var(cache=False)
    def Stale(self) -> str:
        """Peringatan bila data lokal tertinggal dari session yang sedang berjalan (tanggal UTC = tanggal session)."""
        if not self._result:
            return ""
        last, today = self._result["days"]["date"].iloc[-1], pd.Timestamp.now(tz="UTC").tz_localize(None).normalize()
        return "" if last + ONE_DAY >= today else (
            f"Data session lengkap terakhir {last:%Y-%m-%d}, jadi perkiraan terbaru baru untuk {last + ONE_DAY:%Y-%m-%d}. "
            f"Unduh data terbaru lalu klik Jalankan agar mendapat perkiraan {today:%Y-%m-%d}.")

    @rx.var
    def Headline(self) -> str:
        _ = self.Version
        i = self._row()
        if i < 0:
            return ""
        day, ratio = self._result["days"]["date"].iloc[i] + ONE_DAY, self._usual(i)
        name = vol.DAYS[day.dayofweek]
        mood = (f"lebih ramai dari {name} biasa" if ratio >= 1.15 else
                f"lebih tenang dari {name} biasa" if ratio <= 0.85 else f"seperti {name} biasa")
        return f"{_day(day)}: diperkirakan {mood} ({_num(ratio, 2)}x)"

    @rx.var
    def Conclusion(self) -> list[list[str]]:
        """[judul, kalimat]."""
        _ = self.Version
        i = self._row()
        if i < 0:
            return []
        p, m, s = self._result["pred"].iloc[i], self._result["meta"], self._session(i)
        o, size, a, b = s["open"], *(float(np.exp(p[k])) for k in (vol.BLEND, "inner", "outer"))
        span = lambda d: f"{_num(o * (1 - d))} sampai {_num(o * (1 + d))}"
        start = "harga penutupan terakhir" if s["state"] == "belum" else "harga awal session"
        rows = [
            ["Besar gerakan", f"Jarak harga tertinggi ke terendah diperkirakan {_pct(size)}, sekitar {_num(size * o)} poin."],
            ["Area harga", f"Dihitung dari {start} {_num(o)}. Sekitar {m['inner']:g} dari 100 session tidak keluar dari "
                           f"{span(a)} (area dalam), dan {m['outer']:g} dari 100 tidak keluar dari {span(b)} (area luar)."],
        ]
        table = vol.score(self._result["pred"], self._result["days"])
        if table and table[0]["n"]:
            t = table[0]
            rows += [
                ["Untuk stop dan target",
                 f"Bila masuk di harga awal session, jarak {_pct(a)} (tepi area dalam) tersentuh di sisi yang dipilih (atas saja atau bawah saja) pada "
                 f"{t['touch']['inner']:.0%} session uji, jarak {_pct(b)} (tepi area luar) hanya {t['touch']['outer']:.0%}. "
                 "Stop yang lebih dekat dari area dalam mudah kena gerakan biasa; target di luar area luar jarang tercapai "
                 "dalam satu session."],
                ["Arah", "Tidak diketahui. Area ini sama lebar ke atas dan ke bawah karena model hanya menebak besar gerakan."],
                ["Seberapa bisa dipercaya",
                 f"Pada {_num(t['n'])} session uji, perkiraan range meleset rata-rata {_num(t['miss'][vol.BLEND] * 100, 2)} "
                 f"poin persen; menebak dari rata-rata hari yang sama meleset {_num(t['miss'][vol.USUAL] * 100, 2)}."],
            ]
        if s["state"] != "belum":
            reach = max(s["high"] / o - 1, 1 - s["low"] / o)
            where = "di dalam area dalam" if reach <= a else "keluar area dalam, masih di area luar" if reach <= b \
                else "keluar dari area luar"
            rows.append(["Kenyataan" if s["state"] == "selesai" else "Sejauh ini",
                         f"Harga bergerak {_num(s['low'])} sampai {_num(s['high'])}, range {_pct((s['high'] - s['low']) / o)}: {where}."])
        return rows

    # ---------------------------------------------------------------- grafik
    @rx.var
    def Area_Figure(self) -> go.Figure:
        """Candle intraday dengan kotak area per session. Kotak dihitung sebelum session itu dimulai."""
        _ = self.Version
        fig, i = go.Figure(), self._row()
        if i < 0:
            return self._style(fig, "Harga")
        days, pred = self._result["days"], self._result["pred"]
        minutes = self._number(self.Minutes, 60, 1, 1440)
        count = max(min(self._number(self.Sessions, 10, 1, 90), MAX_BARS * minutes // 1440), 1)
        end = min(i + 1 + count // 3, len(days))
        rows = range(max(end - count, 0), end)
        targets = {j: days["date"].iloc[j] + ONE_DAY for j in rows}
        bars = store.load_candles(DATA_DIR_BASE, [f"{t:%Y-%m-%d}" for t in targets.values()], minutes)
        session = (bars["time"] - pd.Timedelta(hours=8)).dt.normalize() if len(bars) else pd.Series(dtype="datetime64[ns]")
        line_x, line_y, out_x, out_y, tops, lows = [], [], [], [], [], []
        for j, target in targets.items():
            if pd.isna(pred["inner"].iloc[j]):
                continue
            mine = bars[session == target]
            o = mine["open"].iloc[0] if len(mine) else days["close"].iloc[j]
            x0, x1 = target + pd.Timedelta(hours=8), target + pd.Timedelta(hours=32)
            a, b = np.exp(pred["inner"].iloc[j]), np.exp(pred["outer"].iloc[j])
            for d, color in ((b, OUTER), (a, INNER)):
                fig.add_shape(type="rect", x0=x0, x1=x1, y0=o * (1 - d), y1=o * (1 + d), layer="below", fillcolor=color,
                              line=dict(color=MAIN, width=1.5 if j == i else 0))
            tops.append(o * (1 + b))
            lows.append(o * (1 - b))
            line_x += [x0, x1, None]
            line_y += [o, o, None]
            if len(mine):
                for value, edge, sign in ((mine["high"].max(), o * (1 + b), 1), (mine["low"].min(), o * (1 - b), -1)):
                    if sign * value > sign * edge:
                        at = mine["high"].idxmax() if sign > 0 else mine["low"].idxmin()
                        out_x.append(mine["time"].loc[at])
                        out_y.append(value)
            if j == i:
                for d in (b, a, -a, -b):
                    fig.add_annotation(x=x0, y=o * (1 + d), text=_num(o * (1 + d)), showarrow=False, xanchor="left",
                                       yanchor="bottom" if d > 0 else "top", font=dict(size=11, color="white"),
                                       bgcolor="rgba(19,23,34,0.75)")
        if len(bars):
            fig.add_candlestick(x=bars["time"], open=bars["open"], high=bars["high"], low=bars["low"], close=bars["close"],
                                name="Candle", increasing_line_color="#26A69A", decreasing_line_color="#EF5350",
                                increasing_fillcolor="#26A69A", decreasing_fillcolor="#EF5350", showlegend=False)
        fig.add_scatter(x=line_x, y=line_y, mode="lines", name="Harga awal", hoverinfo="skip",
                        line=dict(color="rgba(255,255,255,0.55)", width=1, dash="dot"))
        for name, color in (("Area dalam", "rgba(255,167,38,0.55)"), ("Area luar", "rgba(255,167,38,0.22)")):
            fig.add_scatter(x=[None], y=[None], mode="markers", name=name, marker=dict(symbol="square", size=13, color=color))
        fig.add_scatter(x=out_x or [None], y=out_y or [None], mode="markers", name="Keluar dari area luar", hoverinfo="skip",
                        marker=dict(symbol="circle-open", size=13, color="white", line=dict(width=2)))
        top, low = max([*tops, *bars["high"]]), min([*lows, *bars["low"]])      # kotak tidak ikut skala otomatis Plotly
        pad = 0.04 * (top - low)
        self._style(fig, "Harga")
        fig.update_layout(hovermode="closest", yaxis=dict(range=[low - pad, top + pad], tickformat=",.0f"), separators=",.",
                          xaxis=dict(rangeslider_visible=False, hoverformat="%Y-%m-%d %H:%M",
                                     range=[targets[rows[0]], targets[rows[-1]] + pd.Timedelta(hours=36)]))
        return fig

    @rx.var
    def Fit_Figure(self) -> go.Figure:
        _ = self.Version
        fig, i = go.Figure(), self._row()
        if i >= 0:
            n, bars = len(self._result["days"]), self._number(self.Bars, 120, 20, 2000)
            end = n if i >= n - bars else min(i + bars // 4 + 1, n)
            w = slice(max(end - bars, 0), end)
            x, p = self._result["days"]["date"].iloc[w] + ONE_DAY, np.exp(self._result["pred"].iloc[w]) * 100
            fig.add_bar(x=x, y=p["actual"], name="Kenyataan", marker_color=BAR, hovertemplate="%{y:.2f}%")
            fig.add_scatter(x=x, y=p[vol.USUAL], name="Tanpa ML", line=dict(color=PLAIN, width=1.2, dash="dot"),
                            hovertemplate="%{y:.2f}%")
            fig.add_scatter(x=x, y=p[vol.BLEND], name="Perkiraan", line=dict(color=MAIN, width=2), hovertemplate="%{y:.2f}%")
            fig.add_scatter(x=[pd.Timestamp(self.Target)], y=[np.exp(self._result["pred"][vol.BLEND].iloc[i]) * 100],
                            mode="markers", name="Session dipilih", hoverinfo="skip",
                            marker=dict(size=11, color=MAIN, line=dict(color="white", width=1.5)))
        return self._style(fig, "Range session (%)")

    @staticmethod
    def _style(fig: go.Figure, title: str) -> go.Figure:
        fig.update_layout(
            template="plotly_dark", paper_bgcolor=BG, plot_bgcolor=BG, margin=dict(l=60, r=15, t=36, b=36),
            hovermode="x unified", bargap=0.15, dragmode="pan", separators=",.",
            legend=dict(orientation="h", y=1.09, x=0), yaxis=dict(title=title, rangemode="tozero", gridcolor="#2b2b43"),
            xaxis=dict(gridcolor="#2b2b43", hoverformat="%a, %Y-%m-%d"))
        return fig

    # ---------------------------------------------------------------- pola hari dan ketepatan
    def _levels(self) -> list[float]:
        i = self._row()
        days = self._result["days"].iloc[:i + 1] if i >= 0 else None
        return [] if days is None else vol.weekday_pattern(days["lr"], days["wd"], self._result["meta"]["weeks"])

    @rx.var
    def Weekdays(self) -> list[list[str]]:
        """[hari, kelipatan, opacity]."""
        _ = self.Version
        level = self._levels()
        return [[name, f"{_num(v, 2)}x", f"{0.08 + 0.72 * (v - min(level)) / max(max(level) - min(level), 1e-9):.2f}"]
                for name, v in zip(vol.DAYS, level)]

    @rx.var
    def Weekday_Text(self) -> str:
        _ = self.Version
        level = self._levels()
        if not level:
            return ""
        top, low = int(np.argmax(level)), int(np.argmin(level))
        return (f"Kesimpulan: {vol.DAYS[top]} paling ramai dan {vol.DAYS[low]} paling sepi. Gerakan {vol.DAYS[top]} sekitar "
                f"{_num(level[top] / level[low], 1)} kali {vol.DAYS[low]}, jadi jarak stop yang sama tidak cocok untuk semua hari.")

    def _score(self) -> list[dict]:
        rows = vol.score(self._result["pred"], self._result["days"]) if self._result else []
        return rows if rows and rows[0]["n"] else []

    @rx.var
    def Score_Rows(self) -> list[list[str]]:
        _ = self.Version
        return [[r["period"], _num(r["n"]), _num(r["miss"][vol.BLEND] * 100, 2), _num(r["miss"][vol.USUAL] * 100, 2),
                 _num(r["r2"][vol.BLEND], 2), _num(r["r2"][vol.USUAL], 2),
                 f"{r['inside']['inner']:.0%}", f"{r['inside']['outer']:.0%}"] for r in self._score()]

    @rx.var
    def Score_Text(self) -> str:
        _ = self.Version
        rows = self._score()
        if not rows:
            return ""
        t, m = rows[0], self._result["meta"]
        ours, plain = t["miss"][vol.BLEND], t["miss"][vol.USUAL]
        wins = sum(r["miss"][vol.BLEND] < r["miss"][vol.USUAL] for r in rows[1:])
        return (f"Kesimpulan: kesalahan model {abs(1 - ours / plain):.0%} lebih {'kecil' if ours < plain else 'besar'} daripada "
                f"menebak tanpa ML, dan lebih baik di {wins} dari {len(rows) - 1} tahun. Area dalam berisi "
                f"{t['inside']['inner']:.0%} session (seharusnya {m['inner']:g}%) dan area luar {t['inside']['outer']:.0%} "
                f"(seharusnya {m['outer']:g}%).")


# -------------------------------------------------------------------- komponen
def _plot(figure, height: str, **extra) -> rx.Component:
    return rx.box(rx.plotly(data=figure, width="100%", height=height,
                            config={"displaylogo": False, "scrollZoom": False}, **extra),
                  width="100%", min_height=height, border="1px solid #2b2b43", border_radius="8px", overflow="hidden")


def _note(text) -> rx.Component:
    return rx.text(text, size="1", color_scheme="gray")


def _conclusion() -> rx.Component:
    s = Vol_State
    return rx.card(
        rx.vstack(
            rx.text("Kesimpulan", size="1", weight="bold", color_scheme="orange"),
            rx.text(s.Headline, size="5", weight="bold"),
            rx.foreach(s.Conclusion, lambda r: rx.flex(
                rx.text(r[0], size="2", weight="bold", flex="0 0 170px"), rx.text(r[1], size="2", flex="1 1 320px"),
                wrap="wrap", width="100%", column_gap="12px")),
            spacing="2", width="100%", align="start"),
        width="100%")


def _area() -> rx.Component:
    step = lambda n, text: rx.flex(rx.badge(n, color_scheme="orange"), rx.text(text, size="1"), spacing="2",
                                   align="start", flex="1 1 260px")
    return rx.vstack(
        rx.flex(
            step("1", "Satu kotak = satu session, 08.00 sampai 08.00 WITA. Kotak digambar dari perkiraan yang dibuat sebelum "
                      "session itu mulai."),
            step("2", "Pekat = area dalam, gerakan yang biasa. Pudar = area luar, gerakan besar yang masih wajar. Kotak lebar "
                      "berarti diperkirakan ramai."),
            step("3", "Lingkaran putih = harga menembus area luar, ada kejutan. Kotak tanpa candle = session yang belum ada "
                      "datanya."),
            wrap="wrap", spacing="3", width="100%"),
        _plot(Vol_State.Area_Figure, "520px", on_click=lambda pts: Vol_State.click_candle(pts)),
        _note("Klik candle untuk memilih session; kesimpulan di atas ikut berubah. Timeframe dan jumlah session ada di Setting."),
        width="100%", spacing="3", align="start")


def _weekday() -> rx.Component:
    s = Vol_State
    return rx.vstack(
        rx.text(s.Weekday_Text, size="2"),
        _note("Angka = besar gerakan hari itu dibanding rata-rata semua hari, dari minggu-minggu terakhir. Makin pekat makin "
              "besar; warna tidak berarti naik atau turun."),
        rx.flex(rx.foreach(s.Weekdays, lambda d: rx.box(
            rx.text(d[0], size="1"), rx.text(d[1], size="4", weight="bold"),
            background=f"rgba(255,167,38,{d[2]})", border="1px solid rgba(255,255,255,0.12)", border_radius="8px",
            padding="12px", flex="1 1 90px")), wrap="wrap", spacing="2", width="100%"),
        width="100%", spacing="3", align="start")


def _accuracy() -> rx.Component:
    s = Vol_State
    heads = ("Periode", "Session", "Meleset, model", "Meleset, tanpa ML", "R2 model", "R2 tanpa ML", "Isi area dalam",
             "Isi area luar")
    return rx.vstack(
        rx.text(s.Score_Text, size="2"),
        _note("Batang = kenyataan, garis oranye = perkiraan sehari sebelumnya, titik-titik = tanpa ML (rata-rata hari yang "
              "sama). Klik batang untuk memilih session."),
        _plot(s.Fit_Figure, "400px", on_click=lambda pts: Vol_State.click_bar(pts)),
        _note("Meleset = selisih rata-rata dalam poin persen, makin kecil makin baik. R2: 1 = tepat sempurna, 0 = sama saja "
              "dengan menebak rata-rata. Isi area = porsi session yang seluruh geraknya tetap di dalam area."),
        rx.box(rx.table.root(
            rx.table.header(rx.table.row(*[rx.table.column_header_cell(h) for h in heads])),
            rx.table.body(rx.foreach(s.Score_Rows, lambda r: rx.table.row(rx.foreach(r, lambda c: rx.table.cell(c))))),
            size="1", variant="surface"), overflow_x="auto", width="100%"),
        width="100%", spacing="3", align="start")


def _about() -> rx.Component:
    return rx.vstack(
        rx.flex(*[usage_card(name, *text) for name, text in USAGE.items()], wrap="wrap", spacing="3", width="100%",
                align="stretch"),
        _note("Sudah diuji lalu tidak dipakai karena kalah atau tidak menambah ketepatan berarti: HAR biasa, GARCH, HMM "
              "(rezim), dan DTW (session mirip)."),
        width="100%", spacing="3", align="start")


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
            _card("Chart", "chart-candlestick",
                  _section("Langsung berlaku"),
                  number("Timeframe", "Minutes", "menit, 1-1440"),
                  number("Session di chart", "Sessions", "1-90, lebih sedikit bila timeframe kecil"),
                  number("Session di Ketepatan", "Bars", "20-2000")),
            _card("Model", "chart-line",
                  _section("Butuh Jalankan"),
                  number("Area dalam", "Inner", "% session tetap di dalam"),
                  number("Area luar", "Outer", "% session tetap di dalam"),
                  number("Latih HAR-X", "Train_Days", "hari terakhir, min 300"),
                  number("Uji mulai tahun", "Year_From", "Dinilai sejak tahun ini"),
                  number("Pola hari", "Weeks", "minggu terakhir")),
            direction="row", gap="8px", flex="1", min_height="0", width="100%", overflow_x="auto", overflow_y="hidden",
            align="stretch",
        ),
        **_DOCK_STYLE,
    )


def volatility() -> rx.Component:
    s = Vol_State
    return rx.vstack(
        rx.heading("Prediksi Volatilitas", size="5"),
        rx.text("Memperkirakan seberapa jauh harga BTCUSDT biasanya bergerak dalam satu session, bukan arahnya.", size="2",
                color_scheme="gray"),
        rx.flex(
            rx.button(rx.icon("settings-2", size=14), "Setting", size="2", on_click=s.toggle_panel,
                      variant=rx.cond(s.Panel_Open, "solid", "surface")),
            rx.button("Jalankan", size="2", on_click=s.run, loading=s.Running),
            rx.cond(s.Target != "", rx.flex(
                rx.text("Session", size="1", color_scheme="gray"),
                rx.input(value=s.Target, type="date", size="2", on_change=s.set_target),
                rx.button("Terbaru", size="1", variant="soft", on_click=s.latest),
                align="center", spacing="2")),
            spacing="3", wrap="wrap", align="center",
        ),
        rx.cond(s.Status != "", rx.text(s.Status, size="2", color_scheme="amber")),
        rx.cond(s.Stale != "", rx.text(s.Stale, size="2", color_scheme="amber")),
        rx.cond(s.Panel_Open, _panel()),
        rx.cond(
            s.Headline != "",
            rx.vstack(
                _conclusion(),
                rx.segmented_control.root(*[rx.segmented_control.item(v, value=v) for v in VIEWS], value=s.View,
                                          on_change=lambda v: Vol_State.set_value("View", v)),
                rx.match(s.View, ("Pola hari", _weekday()), ("Ketepatan", _accuracy()), ("Tentang model", _about()), _area()),
                _note(s.Info),
                width="100%", spacing="3", align="start",
            ),
            rx.vstack(rx.text("Belum ada hasil. Klik Jalankan; data 1 menit dibaca sekali lalu disimpan.", size="2"), _about(),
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
    pages = ("Tipe candle (GMM)", "Prediksi Volatilitas", "Kemiripan profil")
    return rx.vstack(
        rx.segmented_control.root(*[rx.segmented_control.item(p, value=p) for p in pages], value=ML_Tab_State.Page,
                                  on_change=lambda v: ML_Tab_State.show(v), size="2"),
        rx.match(
            ML_Tab_State.Page,
            (pages[1], volatility()),
            (pages[2], profile_similarity()),
            machine_learning(),
        ),
        width="100%", spacing="4", align="start",
    )
