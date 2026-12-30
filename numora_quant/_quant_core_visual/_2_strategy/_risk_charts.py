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


GAIN_RGB = "38,166,154"  # hijau dan merah yang sama dengan candle di chart Execution
LOSS_RGB = "239,83,80"
SPREAD_WIDTH = 0.2  # bagian lebar gambar untuk batang sebaran di kanan


def _path_trace(sample: dict[str, Any], positive: bool) -> go.Scatter | None:
    """Semua jalur contoh satu warna sebagai satu garis terputus-putus (None memisahkan jalur)."""
    xs: list[float | None] = []
    ys: list[float | None] = []
    for path, flag in zip(sample["paths"], sample["positive"], strict=True):
        if flag is positive:
            xs.extend([*sample["trade"], None])
            ys.extend([*path, None])
    if not xs:
        return None
    rgb = GAIN_RGB if positive else LOSS_RGB
    return go.Scatter(
        x=xs,
        y=ys,
        mode="lines",
        line=dict(color=f"rgba({rgb},0.30)", width=0.7),
        hoverinfo="skip",
        connectgaps=False,
        showlegend=False,
    )


def _area_key(positive: bool) -> go.Scatter:
    """Hanya untuk keterangan warna: garis jalur terlalu tipis untuk dikenali di kotak keterangan."""
    return go.Scatter(
        x=[None],
        y=[None],
        name="Berakhir untung" if positive else "Berakhir rugi atau impas",
        mode="lines",
        line=dict(color=f"rgb({GAIN_RGB if positive else LOSS_RGB})", width=3),
        hoverinfo="skip",
    )


def _comma(text: str) -> str:
    """Angka gaya Indonesia: koma desimal, titik ribuan."""
    return text.replace(",", "\u00a0").replace(".", ",").replace("\u00a0", ".")


def _spread_trace(spread: dict[str, Any]) -> go.Bar:
    """Batang mendatar: tinggi = rentang hasil akhir, panjang = bagian jalur yang berakhir di rentang itu.

    Bagian jalur ditulis di ujung tiap batang. Batang tidak punya kotak keterangan saat disorot: mode sorot gambar
    ini membaca semua garis pada satu nomor trade, dan untuk batang mendatar mode itu memilih batang yang
    panjangnya paling dekat dengan kursor, bukan batang di bawah kursor.
    """
    edges = spread["edges"]
    return go.Bar(
        x=spread["share_pct"],
        y=[(low + high) / 2 for low, high in zip(edges[:-1], edges[1:], strict=True)],
        width=spread["step"] * 0.86,
        orientation="h",
        name="Sebaran hasil akhir",
        marker=dict(
            color=[f"rgba({GAIN_RGB if flag else LOSS_RGB},0.85)" for flag in spread["positive"]],
            line=dict(width=0),
        ),
        text=[
            _comma(f"{share:.1f}%") if count else ""
            for share, count in zip(spread["share_pct"], spread["count"], strict=True)
        ],
        textposition="outside",
        textfont=dict(size=9, color="rgba(255,255,255,0.75)"),
        cliponaxis=False,
        hoverinfo="skip",
        showlegend=False,
    )


def fan_figure(
    data: dict[str, list[float]], spread: dict[str, Any] | None = None, sample: dict[str, Any] | None = None
) -> go.Figure:
    """Kiri: jalur contoh, dua pita persentil dan garis urutan asli. Kanan: batang sebaran hasil akhir.

    Kedua bagian berbagi sumbu tegak (perubahan modal dalam persen), jadi batang di kanan sejajar dengan tempat
    jalur berakhir. Hijau = berakhir untung, merah = berakhir rugi atau impas; batasnya garis putus-putus di 0%.
    Sumbu tegak mengikuti rentang batang sebaran, dilebarkan bila pita persentil atau urutan asli melewatinya.
    Jalur contoh yang lebih ekstrem dari itu terpotong di tepi gambar.
    """
    spread = spread or {}
    sample = sample or {}
    fig = make_subplots(
        rows=1,
        cols=2,
        shared_yaxes=True,
        column_widths=[1 - SPREAD_WIDTH, SPREAD_WIDTH],
        horizontal_spacing=0.012,
    )
    if data:
        if sample:
            for positive in (False, True):
                trace = _path_trace(sample, positive)
                if trace is not None:
                    fig.add_trace(trace, row=1, col=1)
                    fig.add_trace(_area_key(positive), row=1, col=1)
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
                    ),
                    row=1,
                    col=1,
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
                ),
                row=1,
                col=1,
            )
        fig.add_hline(y=0, line_dash="dash", line_width=1, line_color=f"rgba({LOSS_RGB},0.9)")
    if spread:
        fig.add_trace(_spread_trace(spread), row=1, col=2)
        low, high = spread["edges"][0], spread["edges"][-1]
        for key in ("p5", "p95", "actual"):
            if data.get(key):
                low, high = min(low, *data[key]), max(high, *data[key])
        pad = (high - low) * 0.02
        fig.update_yaxes(range=[low - pad, high + pad])
        fig.add_annotation(
            text="Hasil akhir",
            xref="x2 domain",
            yref="paper",
            x=0,
            y=1.0,
            xanchor="left",
            yanchor="bottom",
            showarrow=False,
            font=dict(size=11, color="rgba(255,255,255,0.7)"),
        )
    fig.update_xaxes(title_text="Nomor trade", tickformat="d", row=1, col=1)
    longest = max(spread["share_pct"]) if spread else 1.0
    # Ruang di kanan batang terpanjang untuk tulisan persennya.
    fig.update_xaxes(title_text="Jalur (%)", range=[0, longest * 1.45], nticks=4, ticksuffix="%", row=1, col=2)
    fig.update_yaxes(title_text="Perubahan modal (%)", row=1, col=1)
    fig.update_layout(bargap=0)
    _style(fig)
    fig.update_layout(margin=dict(t=30))
    return fig
