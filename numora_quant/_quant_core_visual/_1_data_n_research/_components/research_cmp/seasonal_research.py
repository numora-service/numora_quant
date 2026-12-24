"""Tab Seasonal: kotak return dan volatilitas (bulanan, harian, per jam)."""
from __future__ import annotations

import asyncio

import pandas as pd
import plotly.graph_objects as go
import reflex as rx

from numora_quant._quant_core_calculation._1_data_n_research.analytics import seasonality as sn
from numora_quant._quant_core_visual._1_data_n_research._components.data_cmp.data_cmp_helper.seasonal_store import (
    load_hourly,
    load_seasonal,
)
from numora_quant._quant_core_visual._1_data_n_research._components.data_cmp.data_cmp_helper.feature_adapter import (
    DATA_DIR_BASE,
)

GREEN, RED, BG = "#26A69A", "#EF5350", "#131722"
_SCALE = [[0.0, RED], [0.5, "#2a2e39"], [1.0, GREEN]]
HEADERS = ["", "Jumlah", "% hijau", "% merah", "Rata-rata", "Median", "Hijau beruntun", "Merah beruntun", "p (hijau)"]
METRIC_GREEN, METRIC_RED, METRIC_MEAN = "% hijau", "% merah", "Rata-rata return"
VIEW_RETURN, VIEW_VOL = "Return", "Volatilitas"
VOL_HEADERS = ["", "Jumlah", "Rata-rata range", "Median range"]
YEAR_HEADERS = ["Tahun", "Jumlah hari", "Rata-rata range harian", "Median range harian", "Rata-rata range 1 jam"]
ALL_LABEL = "Semua"
HOURS = [f"{h:02d}" for h in range(24)]
RGB_GREEN, RGB_RED, RGB_VOL = "38,166,154", "239,83,80", "255,167,38"


def _layout(fig: go.Figure, height: int) -> go.Figure:
    fig.update_layout(height=height, margin=dict(l=50, r=10, t=10, b=30), paper_bgcolor=BG, plot_bgcolor=BG,
                      font=dict(color="#d1d4dc", size=12))
    fig.update_xaxes(showgrid=False, zeroline=False)
    fig.update_yaxes(showgrid=False, zeroline=False, autorange="reversed")
    return fig


def _boxes(z, x, y, text, hover, limit: float, height: int, gap: int = 3) -> go.Figure:
    fig = go.Figure(go.Heatmap(
        z=z, x=x, y=y, text=text, customdata=hover, texttemplate="%{text}" if text else None, textfont=dict(color="#ffffff"),
        hovertemplate="%{customdata}<extra></extra>", colorscale=_SCALE, zmin=-limit, zmax=limit,
        xgap=gap, ygap=gap, showscale=False, hoverongaps=False,
    ))
    return _layout(fig, height)


def _shade(fig: go.Figure, rgb: str) -> go.Figure:
    """Satu warna saja: nilai tertinggi paling pekat, terendah paling transparan."""
    values = [v for row in fig.data[0].z for v in row if v is not None]
    if values:
        low, high = min(values), max(values)
        fig.update_traces(colorscale=[[0.0, f"rgba({rgb},0.08)"], [1.0, f"rgba({rgb},1)"]],
                          zmin=low, zmax=high if high > low else low + 1)
    return fig


def _profile(labels: list[str], stats: pd.DataFrame, key: str, height: int) -> go.Figure:
    """Profil horizontal: panjang dan kepekatan batang = rata-rata range."""
    by_key = {int(r[key]): r for _, r in stats.iterrows()}
    keys = list(range(1, 13)) if key == "month" else list(range(len(labels)))
    mean = [float(by_key[k]["mean"]) if k in by_key else None for k in keys]
    present = [v for v in mean if v is not None]
    low, high = (min(present), max(present)) if present else (0, 1)
    colors = [f"rgba({RGB_VOL},{0.15 + 0.85 * ((v - low) / (high - low) if high > low else 1):.2f})"
              if v is not None else "rgba(0,0,0,0)" for v in mean]
    fig = go.Figure(go.Bar(
        x=mean, y=labels, orientation="h", marker=dict(color=colors),
        text=["" if v is None else f"{v:.2f}%" for v in mean], textposition="outside", cliponaxis=False,
        hovertemplate="%{y}: %{x:.2f}%<extra></extra>",
    ))
    _layout(fig, height)
    fig.update_xaxes(visible=False, range=[0, high * 1.15])
    fig.update_yaxes(type="category")
    return fig


class Seasonal_State(rx.State):
    _days       : pd.DataFrame = pd.DataFrame()   # seluruh candle harian, hanya di server
    _hours      : pd.DataFrame = pd.DataFrame()   # range per jam (dari 1m), hanya di server
    View        : str = VIEW_RETURN
    Hour_Info   : str = ""
    Loading     : bool = False
    Ready       : bool = False
    Info        : str  = ""
    Years       : list[str] = []
    Year_From   : str = ""
    Year_To     : str = ""
    Cal_Year    : str = ""
    Metric      : str = METRIC_GREEN

    @rx.event
    async def load(self):
        self.Loading = True
        yield
        try:
            days = await asyncio.to_thread(load_seasonal, DATA_DIR_BASE)
            if days.empty:
                self.Info = "Data harian belum ada (minimal 30 hari)."
            else:
                self._days = days
                self.Years = [str(y) for y in sorted(days["year"].unique())]
                if self.Year_From not in self.Years:
                    self.Year_From = self.Years[0]
                if self.Year_To not in self.Years:
                    self.Year_To = self.Years[-1]
                if self.Cal_Year not in self.Years:
                    self.Cal_Year = self.Years[-1]
                first, last = days["date"].iloc[0], days["date"].iloc[-1]
                missing = len(pd.date_range(first, last)) - len(days)
                self.Info = (f"BTCUSDT futures, {first:%d-%m-%Y} s/d {last:%d-%m-%Y}, {len(days)} hari"
                             + (f", {missing} hari kosong" if missing else "") + ". Hari mulai 08.00 WITA.")
                self.Ready = True
        except Exception as e:
            self.Info = f"Gagal memuat data: {e}"
        if self.View == VIEW_VOL:
            yield Seasonal_State.load_hours
        self.Loading = False

    @rx.event
    async def load_hours(self):
        """Dipanggil hanya saat tampilan volatilitas dibuka (olahan 1m pertama kali agak lama)."""
        if self._hours.empty:
            self.Hour_Info = "Menyiapkan data per jam, pertama kali bisa beberapa detik..."
            yield
        try:
            hours = await asyncio.to_thread(load_hourly, DATA_DIR_BASE)
            if hours.empty:
                self.Hour_Info = "Data 1 menit belum ada."
                return
            wita = hours["datetime"].dt.tz_convert("Asia/Makassar")
            # hari trading mulai 08.00 WITA, jadi 00.00-07.59 ikut hari sebelumnya
            day = wita - pd.Timedelta(hours=8)
            self._hours = hours.assign(hour=wita.dt.hour, weekday=day.dt.weekday, year=day.dt.year)
            self.Hour_Info = (f"Dari data 1 menit lokal {wita.iloc[0]:%d-%m-%Y} s/d {wita.iloc[-1]:%d-%m-%Y}. "
                              "Jam dalam WITA.")
        except Exception as e:
            self.Hour_Info = f"Gagal memuat data per jam: {e}"

    @rx.event
    def set_View(self, v: str | list[str]):
        self.View = v if isinstance(v, str) else v[0]
        if self.View == VIEW_VOL:
            return Seasonal_State.load_hours

    @rx.event
    def set_Year_From(self, v: str):
        self.Year_From = v
        if int(v) > int(self.Year_To):
            self.Year_To = v

    @rx.event
    def set_Year_To(self, v: str):
        self.Year_To = v
        if int(v) < int(self.Year_From):
            self.Year_From = v

    @rx.event
    def set_Cal_Year(self, v: str):
        self.Cal_Year = v

    @rx.event
    def set_Metric(self, v: str | list[str]):
        self.Metric = v if isinstance(v, str) else v[0]

    def _range(self) -> pd.DataFrame:
        d = self._days
        if d.empty or not self.Year_From:
            return d
        return d[(d["year"] >= int(self.Year_From)) & (d["year"] <= int(self.Year_To))]

    @rx.var
    def Yearly_Figure(self) -> go.Figure:
        d = self._range()
        if d.empty:
            return go.Figure()
        p = sn.period_returns(d, "year")
        x = [str(y) for y in p.year]
        text = [f"{r:+.1f}%{'' if f else ' *'}" for r, f in zip(p.ret, p.full)]
        hover = [f"{y}: {r:+.2f}% ({n} hari)" for y, r, n in zip(p.year, p.ret, p.days)]
        fig = _boxes([p.ret.tolist()], x, ["Tahun"], [text], [hover], 60, 110)
        fig.update_xaxes(type="category")
        return fig

    @rx.var
    def Monthly_Figure(self) -> go.Figure:
        d = self._range()
        if d.empty:
            return go.Figure()
        p = sn.period_returns(d, "month")
        years = sorted(p.year.unique())
        z, text, hover = ([[None] * 12 for _ in years] for _ in range(3))
        for r in p.itertuples():
            i, j = years.index(r.year), r.month - 1
            z[i][j] = r.ret
            text[i][j] = f"{r.ret:+.1f}{'' if r.full else '*'}"
            hover[i][j] = f"{sn.MONTHS[j]} {r.year}: {r.ret:+.2f}% ({r.days} hari)"
        text = [[t or "" for t in row] for row in text]
        fig = _boxes(z, sn.MONTHS, [str(y) for y in years], text, hover, 25, 60 + 36 * len(years))
        fig.update_yaxes(type="category")
        return fig

    @rx.var
    def Calendar_Figure(self) -> go.Figure:
        d = self._days
        if d.empty or not self.Cal_Year:
            return go.Figure()
        year = int(self.Cal_Year)
        first = pd.Timestamp(year, 1, 1)
        monday = first - pd.Timedelta(days=first.weekday())
        weeks = (pd.Timestamp(year, 12, 31) - monday).days // 7 + 1
        z, hover = ([[None] * weeks for _ in range(7)] for _ in range(2))
        for r in d[d["year"] == year].itertuples():
            col = (r.date - monday).days // 7
            z[r.weekday][col] = r.ret
            hover[r.weekday][col] = f"{sn.WEEKDAYS[r.weekday]} {r.date:%d-%m-%Y}: {r.ret:+.2f}%"
        x = [monday + pd.Timedelta(weeks=i) for i in range(weeks)]
        fig = _boxes(z, x, sn.WEEKDAYS, None, hover, 5, 230, gap=2)
        fig.update_xaxes(tickvals=[pd.Timestamp(year, m, 1) for m in range(1, 13)], ticktext=sn.MONTHS)
        return fig

    @rx.var
    def Weekday_Figure(self) -> go.Figure:
        d = self._range()
        if d.empty:
            return go.Figure()
        mean = self.Metric == METRIC_MEAN
        red = self.Metric == METRIC_RED
        key = "pct_red" if red else "pct_green"
        groups = [(str(y), g) for y, g in d.groupby("year")] + [("Semua", d)]
        z, text, hover = [], [], []
        for label, g in groups:
            stats = [sn.summarize(g[g["weekday"] == w]["ret"], 0.5) for w in range(7)]
            z.append([None if not s["n"] else (s["mean"] if mean else s[key]) for s in stats])
            text.append(["" if not s["n"] else (f"{s['mean']:+.2f}" if mean else f"{s[key]:.0f}%")
                         for s in stats])
            hover.append([f"{sn.WEEKDAYS[w]} {label}: {s['pct_green']:.1f}% hijau, {s['pct_red']:.1f}% merah, "
                          f"rata-rata {s['mean']:+.2f}%, {s['n']} hari" for w, s in enumerate(stats)])
        fig = _boxes(z, sn.WEEKDAYS, [g[0] for g in groups], text, hover, 1, 60 + 34 * len(groups))
        if not mean:
            _shade(fig, RGB_RED if red else RGB_GREEN)
        fig.update_yaxes(type="category")
        return fig

    @staticmethod
    def _row(name: str, values, base: float) -> list[str]:
        s = sn.summarize(values, base)
        return [name, str(s["n"]), f"{s['pct_green']:.1f}%", f"{s['pct_red']:.1f}%", f"{s['mean']:+.2f}%", f"{s['median']:+.2f}%",
                str(s["streak_green"]), str(s["streak_red"]), f"{s['p']:.3f}"]

    @rx.var
    def Weekday_Rows(self) -> list[list[str]]:
        d = self._range()
        if d.empty:
            return []
        base = float((d["ret"] > 0).mean())
        return [self._row(n, d[d["weekday"] == w]["ret"], base) for w, n in enumerate(sn.WEEKDAYS)]

    @rx.var
    def Month_Rows(self) -> list[list[str]]:
        d = self._range()
        if d.empty:
            return []
        p = sn.period_returns(d, "month")
        p = p[p["full"]]
        if p.empty:
            return []
        base = float((p["ret"] > 0).mean())
        return [self._row(n, p[p["month"] == m + 1]["ret"], base) for m, n in enumerate(sn.MONTHS)]


    # ------------------------------------------------------------ volatilitas
    def _hour_range(self) -> pd.DataFrame:
        h = self._hours
        if h.empty or not self.Year_From:
            return h
        return h[(h["year"] >= int(self.Year_From)) & (h["year"] <= int(self.Year_To))]

    def _year_stats(self) -> list[tuple]:
        """(label, jumlah hari, rata-rata, median, rata-rata per jam) tiap tahun lalu keseluruhan."""
        d = self._range()
        if d.empty:
            return []
        h = self._hour_range()
        groups = [(str(y), g, y) for y, g in d.groupby("year")] + [(ALL_LABEL, d, None)]
        rows = []
        for label, g, year in groups:
            hours = h if year is None or h.empty else h[h["year"] == year]
            rows.append((label, len(g), float(g["range"].mean()), float(g["range"].median()),
                         None if hours.empty else float(hours["range"].mean())))
        return rows

    @rx.var
    def Vol_Year_Rows(self) -> list[list[str]]:
        return [[label, str(n), f"{mean:.2f}%", f"{median:.2f}%", "-" if hour is None else f"{hour:.2f}%"]
                for label, n, mean, median, hour in self._year_stats()]

    @rx.var
    def Vol_Year_Profile(self) -> go.Figure:
        rows = self._year_stats()
        if not rows:
            return go.Figure()
        stats = pd.DataFrame({"idx": range(len(rows)), "mean": [r[2] for r in rows]})
        return _profile([r[0] for r in rows], stats, "idx", 60 + 30 * len(rows))

    @rx.var
    def Vol_Month_Figure(self) -> go.Figure:
        d = self._range()
        if d.empty:
            return go.Figure()
        stats = sn.volatility(d, ["year", "month"])
        years = sorted(stats.year.unique())
        z, hover = ([[None] * 12 for _ in years] for _ in range(2))
        text = [[""] * 12 for _ in years]
        for r in stats.itertuples():
            i, j = years.index(r.year), r.month - 1
            z[i][j], text[i][j] = r.mean, f"{r.mean:.1f}%"
            hover[i][j] = f"{sn.MONTHS[j]} {r.year}: rata-rata range harian {r.mean:.2f}% ({r.n} hari)"
        fig = _boxes(z, sn.MONTHS, [str(y) for y in years], text, hover, 1, 60 + 36 * len(years))
        fig.update_yaxes(type="category")
        return _shade(fig, RGB_VOL)

    @rx.var
    def Vol_Month_Profile(self) -> go.Figure:
        d = self._range()
        return go.Figure() if d.empty else _profile(sn.MONTHS, sn.volatility(d, "month"), "month", 360)

    @rx.var
    def Vol_Calendar_Figure(self) -> go.Figure:
        d = self._days
        if d.empty or not self.Cal_Year:
            return go.Figure()
        year = int(self.Cal_Year)
        first = pd.Timestamp(year, 1, 1)
        monday = first - pd.Timedelta(days=first.weekday())
        weeks = (pd.Timestamp(year, 12, 31) - monday).days // 7 + 1
        z, hover = ([[None] * weeks for _ in range(7)] for _ in range(2))
        for r in d[d["year"] == year].itertuples():
            col = (r.date - monday).days // 7
            z[r.weekday][col] = r.range
            hover[r.weekday][col] = f"{sn.WEEKDAYS[r.weekday]} {r.date:%d-%m-%Y}: range {r.range:.2f}%"
        x = [monday + pd.Timedelta(weeks=i) for i in range(weeks)]
        fig = _boxes(z, x, sn.WEEKDAYS, None, hover, 1, 230, gap=2)
        fig.update_xaxes(tickvals=[pd.Timestamp(year, m, 1) for m in range(1, 13)], ticktext=sn.MONTHS)
        # batas atas persentil 95 agar satu hari ekstrem tidak membuat hari lain pudar
        values = d[d["year"] == year]["range"]
        _shade(fig, RGB_VOL)
        if len(values):
            fig.update_traces(zmin=float(values.min()), zmax=float(values.quantile(0.95)) or 1.0)
        return fig

    @rx.var
    def Vol_Weekday_Profile(self) -> go.Figure:
        d = self._range()
        return go.Figure() if d.empty else _profile(sn.WEEKDAYS, sn.volatility(d, "weekday"), "weekday", 260)

    @rx.var
    def Vol_Hour_Figure(self) -> go.Figure:
        h = self._hour_range()
        if h.empty:
            return go.Figure()
        z, hover = ([[None] * 24 for _ in range(7)] for _ in range(2))
        for r in sn.volatility(h, ["weekday", "hour"]).itertuples():
            z[r.weekday][r.hour] = r.mean
            hover[r.weekday][r.hour] = f"{sn.WEEKDAYS[r.weekday]} {r.hour:02d}.00: {r.mean:.2f}% ({r.n} sampel)"
        fig = _boxes(z, HOURS, sn.WEEKDAYS, None, hover, 1, 270, gap=2)
        fig.update_xaxes(type="category")
        return _shade(fig, RGB_VOL)

    @rx.var
    def Vol_Hour_Profile(self) -> go.Figure:
        h = self._hour_range()
        return go.Figure() if h.empty else _profile(HOURS, sn.volatility(h, "hour"), "hour", 560)

    @staticmethod
    def _vol_rows(df: pd.DataFrame, key: str, labels: list[str], offset: int = 0) -> list[list[str]]:
        if df.empty:
            return []
        stats = sn.volatility(df, key)
        return [[labels[int(k) - offset], str(int(n)), f"{m:.2f}%", f"{md:.2f}%"]
                for k, m, md, n in zip(stats[key], stats["mean"], stats["median"], stats["n"])]

    @rx.var
    def Vol_Month_Rows(self) -> list[list[str]]:
        return self._vol_rows(self._range(), "month", sn.MONTHS, offset=1)

    @rx.var
    def Vol_Weekday_Rows(self) -> list[list[str]]:
        return self._vol_rows(self._range(), "weekday", sn.WEEKDAYS)


def _card(title: str, *children) -> rx.Component:
    return rx.box(
        rx.text(title, weight="bold", margin_bottom="8px"), *children,
        width="100%", padding="14px", border_radius="12px", background=BG,
        border="1px solid rgba(255,255,255,0.08)",
    )


def _plot(figure) -> rx.Component:
    return rx.plotly(data=figure, width="100%", config={"displayModeBar": False})


def _table(rows, headers: list[str] = HEADERS) -> rx.Component:
    return rx.table.root(
        rx.table.header(rx.table.row(*[rx.table.column_header_cell(h) for h in headers])),
        rx.table.body(rx.foreach(rows, lambda row: rx.table.row(rx.foreach(row, lambda c: rx.table.cell(c))))),
        size="1", width="100%",
    )


def _year_select(label: str, value, on_change) -> rx.Component:
    return rx.hstack(rx.text(label, size="2"), rx.select(Seasonal_State.Years, value=value, on_change=on_change),
                     align="center", spacing="2")


def _segment(options: list[str], value, on_change) -> rx.Component:
    return rx.segmented_control.root(
        *[rx.segmented_control.item(o, value=o) for o in options], value=value, on_change=on_change,
    )


def _volatility_view() -> rx.Component:
    return rx.vstack(
        _card("Rata-rata volatilitas per tahun dan keseluruhan", _plot(Seasonal_State.Vol_Year_Profile),
              _table(Seasonal_State.Vol_Year_Rows, YEAR_HEADERS),
              rx.text("Grafik memakai rata-rata range harian. Baris Semua mengikuti pilihan Dari dan Sampai.",
                      size="2", color="gray")),
        _card("Volatilitas bulanan (rata-rata range harian)", _plot(Seasonal_State.Vol_Month_Figure),
              rx.text("Profil per nama bulan", size="2", margin_top="12px"),
              _plot(Seasonal_State.Vol_Month_Profile),
              _table(Seasonal_State.Vol_Month_Rows, VOL_HEADERS)),
        _card("Volatilitas harian (range high-low)",
              _year_select("Tahun", Seasonal_State.Cal_Year, Seasonal_State.set_Cal_Year),
              _plot(Seasonal_State.Vol_Calendar_Figure),
              rx.text("Profil per nama hari", size="2", margin_top="12px"),
              _plot(Seasonal_State.Vol_Weekday_Profile),
              _table(Seasonal_State.Vol_Weekday_Rows, VOL_HEADERS)),
        _card("Volatilitas per 1 jam",
              rx.text(Seasonal_State.Hour_Info, size="2", color="gray"),
              _plot(Seasonal_State.Vol_Hour_Figure),
              rx.text("Profil per jam (WITA)", size="2", margin_top="12px"),
              _plot(Seasonal_State.Vol_Hour_Profile)),
        rx.text("Range = (high - low) / open. Makin pekat warnanya, makin besar gerakannya; "
                "warna tidak menunjukkan arah naik atau turun.", size="2", color="gray"),
        width="100%", spacing="4",
    )


def seasonal_research() -> rx.Component:
    return rx.vstack(
        rx.hstack(
            _segment([VIEW_RETURN, VIEW_VOL], Seasonal_State.View, Seasonal_State.set_View),
            _year_select("Dari", Seasonal_State.Year_From, Seasonal_State.set_Year_From),
            _year_select("Sampai", Seasonal_State.Year_To, Seasonal_State.set_Year_To),
            rx.cond(Seasonal_State.Loading, rx.spinner()),
            spacing="4", align="center", wrap="wrap",
        ),
        rx.text(Seasonal_State.Info, size="2", color="gray"),
        rx.cond(
            Seasonal_State.Ready,
            rx.cond(Seasonal_State.View == VIEW_VOL, _volatility_view(), rx.vstack(
                _card("Return tahunan (%)", _plot(Seasonal_State.Yearly_Figure)),
                _card("Return bulanan (%)", _plot(Seasonal_State.Monthly_Figure)),
                _card("Return harian",
                      _year_select("Tahun", Seasonal_State.Cal_Year, Seasonal_State.set_Cal_Year),
                      _plot(Seasonal_State.Calendar_Figure)),
                _card("Perilaku per nama hari",
                      _segment([METRIC_GREEN, METRIC_RED, METRIC_MEAN],
                               Seasonal_State.Metric, Seasonal_State.set_Metric),
                      _plot(Seasonal_State.Weekday_Figure),
                      _table(Seasonal_State.Weekday_Rows)),
                _card("Perilaku per nama bulan (hanya bulan utuh)", _table(Seasonal_State.Month_Rows)),
                rx.text("* periode belum utuh. p di bawah 0,05 berarti persentase hijaunya jarang terjadi karena "
                        "kebetulan; karena banyak yang diuji sekaligus, anggap itu kandidat, bukan bukti.",
                        size="2", color="gray"),
                width="100%", spacing="4",
            )),
        ),
        on_mount=Seasonal_State.load,
        width="100%", spacing="3",
    )
