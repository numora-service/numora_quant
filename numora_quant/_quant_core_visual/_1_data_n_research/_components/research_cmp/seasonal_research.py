"""Tab Seasonal: kotak return tahunan, bulanan, harian dan per nama hari."""
from __future__ import annotations

import asyncio

import pandas as pd
import plotly.graph_objects as go
import reflex as rx

from numora_quant._quant_core_calculation._1_data_n_research.analytics import seasonality as sn
from numora_quant._quant_core_visual._1_data_n_research._components.data_cmp.data_cmp_helper.chart_loader import (
    load_daily_history,
)
from numora_quant._quant_core_visual._1_data_n_research._components.data_cmp.data_cmp_helper.feature_adapter import (
    DATA_DIR_BASE,
)

GREEN, RED, BG = "#26A69A", "#EF5350", "#131722"
_SCALE = [[0.0, RED], [0.5, "#2a2e39"], [1.0, GREEN]]
HEADERS = ["", "Jumlah", "% hijau", "Rata-rata", "Median", "Hijau beruntun", "Merah beruntun", "p"]
METRIC_GREEN, METRIC_MEAN = "% hijau", "Rata-rata return"


def _layout(fig: go.Figure, height: int) -> go.Figure:
    fig.update_layout(height=height, margin=dict(l=50, r=10, t=10, b=30), paper_bgcolor=BG, plot_bgcolor=BG,
                      font=dict(color="#d1d4dc", size=12))
    fig.update_xaxes(showgrid=False, zeroline=False)
    fig.update_yaxes(showgrid=False, zeroline=False, autorange="reversed")
    return fig


def _boxes(z, x, y, text, hover, limit: float, height: int, gap: int = 3) -> go.Figure:
    fig = go.Figure(go.Heatmap(
        z=z, x=x, y=y, text=text, customdata=hover, texttemplate="%{text}" if text else None,
        hovertemplate="%{customdata}<extra></extra>", colorscale=_SCALE, zmin=-limit, zmax=limit,
        xgap=gap, ygap=gap, showscale=False, hoverongaps=False,
    ))
    return _layout(fig, height)


class Seasonal_State(rx.State):
    _days       : pd.DataFrame = pd.DataFrame()   # seluruh candle harian, hanya di server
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
            daily = await asyncio.to_thread(load_daily_history, DATA_DIR_BASE)
            if len(daily) < 30:
                self.Info = "Data harian belum ada."
            else:
                days = sn.daily_returns(daily)
                # tahun dengan data < 30 hari (mis. hanya 31-12) tidak bermakna
                days = days[days.groupby("year")["ret"].transform("size") >= 30].reset_index(drop=True)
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
        self.Loading = False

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
        groups = [(str(y), g) for y, g in d.groupby("year")] + [("Semua", d)]
        z, text, hover = [], [], []
        for label, g in groups:
            stats = [sn.summarize(g[g["weekday"] == w]["ret"], 0.5) for w in range(7)]
            z.append([None if not s["n"] else (s["mean"] if mean else s["pct_green"] - 50) for s in stats])
            text.append(["" if not s["n"] else (f"{s['mean']:+.2f}" if mean else f"{s['pct_green']:.0f}%")
                         for s in stats])
            hover.append([f"{sn.WEEKDAYS[w]} {label}: {s['pct_green']:.1f}% hijau, rata-rata {s['mean']:+.2f}%, "
                          f"{s['n']} hari" for w, s in enumerate(stats)])
        fig = _boxes(z, sn.WEEKDAYS, [g[0] for g in groups], text, hover, 1 if mean else 20,
                     60 + 34 * len(groups))
        fig.update_yaxes(type="category")
        return fig

    @staticmethod
    def _row(name: str, values, base: float) -> list[str]:
        s = sn.summarize(values, base)
        return [name, str(s["n"]), f"{s['pct_green']:.1f}%", f"{s['mean']:+.2f}%", f"{s['median']:+.2f}%",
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


def _card(title: str, *children) -> rx.Component:
    return rx.box(
        rx.text(title, weight="bold", margin_bottom="8px"), *children,
        width="100%", padding="14px", border_radius="12px", background=BG,
        border="1px solid rgba(255,255,255,0.08)",
    )


def _plot(figure) -> rx.Component:
    return rx.plotly(data=figure, width="100%", config={"displayModeBar": False})


def _table(rows) -> rx.Component:
    return rx.table.root(
        rx.table.header(rx.table.row(*[rx.table.column_header_cell(h) for h in HEADERS])),
        rx.table.body(rx.foreach(rows, lambda row: rx.table.row(rx.foreach(row, lambda c: rx.table.cell(c))))),
        size="1", width="100%",
    )


def _year_select(label: str, value, on_change) -> rx.Component:
    return rx.hstack(rx.text(label, size="2"), rx.select(Seasonal_State.Years, value=value, on_change=on_change),
                     align="center", spacing="2")


def seasonal_research() -> rx.Component:
    return rx.vstack(
        rx.hstack(
            _year_select("Dari", Seasonal_State.Year_From, Seasonal_State.set_Year_From),
            _year_select("Sampai", Seasonal_State.Year_To, Seasonal_State.set_Year_To),
            rx.cond(Seasonal_State.Loading, rx.spinner()),
            spacing="4", align="center", wrap="wrap",
        ),
        rx.text(Seasonal_State.Info, size="2", color="gray"),
        rx.cond(
            Seasonal_State.Ready,
            rx.vstack(
                _card("Return tahunan (%)", _plot(Seasonal_State.Yearly_Figure)),
                _card("Return bulanan (%)", _plot(Seasonal_State.Monthly_Figure)),
                _card("Return harian",
                      _year_select("Tahun", Seasonal_State.Cal_Year, Seasonal_State.set_Cal_Year),
                      _plot(Seasonal_State.Calendar_Figure)),
                _card("Perilaku per nama hari",
                      rx.segmented_control.root(
                          rx.segmented_control.item(METRIC_GREEN, value=METRIC_GREEN),
                          rx.segmented_control.item(METRIC_MEAN, value=METRIC_MEAN),
                          value=Seasonal_State.Metric, on_change=Seasonal_State.set_Metric,
                      ),
                      _plot(Seasonal_State.Weekday_Figure),
                      _table(Seasonal_State.Weekday_Rows)),
                _card("Perilaku per nama bulan (hanya bulan utuh)", _table(Seasonal_State.Month_Rows)),
                rx.text("* periode belum utuh. p di bawah 0,05 berarti persentase hijaunya jarang terjadi karena "
                        "kebetulan; karena banyak yang diuji sekaligus, anggap itu kandidat, bukan bukti.",
                        size="2", color="gray"),
                width="100%", spacing="4",
            ),
        ),
        on_mount=Seasonal_State.load,
        width="100%", spacing="3",
    )
