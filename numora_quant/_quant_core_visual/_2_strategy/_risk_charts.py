"""Gambar Plotly dari titik arsip dan persentil simulasi yang sudah dihitung."""

from typing import Any

import plotly.graph_objects as go
from plotly.subplots import make_subplots

INK = "#83c8ff"
HOVER_BG = "rgba(18,22,32,0.96)"
HOVER_BORDER = "rgba(255,255,255,0.28)"
HOVER_TEXT = "#f6f8fc"
PLOT_CONFIG = {"displaylogo": False, "scrollZoom": False, "responsive": True}


def _style(fig: go.Figure) -> go.Figure:
    """Latar bening mengikuti kartu dan label sumbu tetap terbaca di layar sempit."""
    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        margin=dict(l=10, r=10, t=16, b=8),
        font=dict(size=11),
        hovermode="x unified",
        # Latar kartu bening; tanpa ini kotak keterangan "x unified" ikut latar bening lalu tampil putih.
        hoverlabel=dict(bgcolor=HOVER_BG, bordercolor=HOVER_BORDER, font=dict(color=HOVER_TEXT, size=12)),
        legend=dict(orientation="h", yanchor="top", y=-0.21),
        separators=",.",
    )
    fig.update_xaxes(automargin=True, gridcolor="rgba(255,255,255,0.08)")
    fig.update_yaxes(automargin=True, gridcolor="rgba(255,255,255,0.08)")
    return fig


def equity_figure(data: dict[str, Any]) -> go.Figure:
    """Modal harian USDT dan drawdown positif dalam persen, sumbu waktu WITA bersama."""
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.66, 0.34], vertical_spacing=0.07)
    if data:
        for i, (key, title, unit) in enumerate([("equity", "Modal", " USDT"), ("drawdown", "Penurunan", "%")], 1):
            fig.add_trace(
                go.Scatter(
                    x=data["time"],
                    y=data[key],
                    name=title,
                    mode="lines",
                    line=dict(color=INK, width=1.6),
                    hovertemplate="%{y:,.2f}" + unit + "<extra></extra>",
                    fill="tozeroy" if i == 2 else "none",
                    fillcolor="rgba(131,200,255,0.17)",
                ),
                row=i,
                col=1,
            )
    fig.update_yaxes(title_text="Modal (USDT)", row=1, col=1)
    fig.update_yaxes(title_text="Turun (%)", autorange="reversed", rangemode="tozero", row=2, col=1)
    fig.update_xaxes(type="date", hoverformat="%d/%m/%Y %H:%M WITA")
    fig.update_xaxes(title_text="Waktu (WITA)", row=2, col=1)
    fig.update_layout(showlegend=False)
    return _style(fig)


def portfolio_figure(data: dict[str, list[Any]]) -> go.Figure:
    """Kurva gabungan mulai dari indeks 100, hanya untuk periode setelah penentuan bobot."""
    fig = go.Figure()
    if data:
        fig.add_trace(
            go.Scatter(
                x=data["time"],
                y=data["index"],
                name="Indeks modal",
                mode="lines",
                line=dict(color=INK, width=1.8),
                hovertemplate="Indeks %{y:,.2f}<extra></extra>",
            )
        )
        fig.add_hline(y=100, line_dash="dot", line_color="rgba(255,255,255,0.45)")
        fig.update_xaxes(type="date", title_text="Waktu (WITA)", hoverformat="%d/%m/%Y %H:%M WITA")
        fig.update_yaxes(title_text="Indeks modal")
    return _style(fig)


def fan_figure(data: dict[str, list[float]]) -> go.Figure:
    """Dua pita persentil dan garis urutan asli pada nomor trade yang sama."""
    fig = go.Figure()
    if data:
        for low, high, alpha in [(5, 95, 0.15), (25, 75, 0.32)]:
            group = f"P{low}–P{high}"
            for q in (low, high):
                fig.add_trace(
                    go.Scatter(
                        x=data["trade"],
                        y=data[f"p{q}"],
                        name=group,
                        legendgroup=group,
                        showlegend=q == high,
                        mode="lines",
                        line=dict(width=0, color=INK),
                        fill="tonexty" if q == high else "none",
                        fillcolor=f"rgba(131,200,255,{alpha})",
                        hovertemplate=f"P{q}: %{{y:,.2f}}%<extra></extra>",
                    )
                )
        for key, name, color in [("p50", "P50", INK), ("actual", "Urutan asli", "#f6f8fc")]:
            fig.add_trace(
                go.Scatter(
                    x=data["trade"],
                    y=data[key],
                    name=name,
                    mode="lines",
                    line=dict(color=color, width=1.7),
                    hovertemplate=name + ": %{y:,.2f}%<extra></extra>",
                )
            )
    fig.update_xaxes(title_text="Nomor trade", tickformat="d")
    fig.update_yaxes(title_text="Perubahan modal (%)")
    return _style(fig)
