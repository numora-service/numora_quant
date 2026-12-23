"""Warna & opacity candle kustom: body, border, dan wick diatur terpisah.

Plotly memakai satu warna untuk border sekaligus wick, jadi saat warna kustom aktif
candlestick asli dibuat transparan (hover & klik tetap jalan), lalu digambar ulang:
body + border sebagai candlestick tanpa wick, dan wick sebagai garis tersendiri.

style = {"up"/"down": {"body", "border", "wick"}}, nilainya rgba() siap pakai.
"""
import plotly.graph_objects as go


def rgba(color: str, opacity: float) -> str:
    return f"rgba({int(color[1:3], 16)},{int(color[3:5], 16)},{int(color[5:7], 16)},{float(opacity):g})"


def footprint_candle_shapes(x, half, o, h, lo, c, style: dict, ref: dict) -> list:
    """Candle di tengah footprint: wick atas & bawah dipisah agar tidak tembus body."""
    col = style["up" if c >= o else "down"]
    top, bottom = max(o, c), min(o, c)
    wick = dict(type="line", name="fp_candle", x0=x, x1=x, line=dict(color=col["wick"], width=1), **ref)
    return [
        dict(wick, y0=top, y1=h),
        dict(wick, y0=lo, y1=bottom),
        dict(type="rect", name="fp_candle", x0=x - half, x1=x + half, y0=bottom, y1=top,
             fillcolor=col["body"], line=dict(color=col["border"], width=1), **ref),
    ]


def apply_candle_style(fig: go.Figure, style: dict, names=("Resample", "1D")) -> go.Figure:
    """Terapkan gaya ke candle harga. Candle yang sudah diganti footprint dilewati."""
    if not style:
        return fig
    targets = [t for t in fig.data if t.type == "candlestick" and t.name in names and t.opacity != 0]
    for trace in targets:
        rows = list(zip(trace.x, trace.open, trace.high, trace.low, trace.close))
        axes = dict(xaxis=trace.xaxis or "x", yaxis=trace.yaxis or "y")
        trace.opacity = 0
        fig.add_trace(go.Candlestick(
            x=[r[0] for r in rows], name=f"{trace.name} body", showlegend=False, hoverinfo="skip",
            open=[r[1] for r in rows], close=[r[4] for r in rows],
            high=[max(r[1], r[4]) for r in rows], low=[min(r[1], r[4]) for r in rows],
            increasing=dict(line=dict(color=style["up"]["border"], width=1), fillcolor=style["up"]["body"]),
            decreasing=dict(line=dict(color=style["down"]["border"], width=1), fillcolor=style["down"]["body"]),
        ))
        fig.data[-1].update(**axes)
        for side, rising in (("up", True), ("down", False)):
            xs, ys = [], []
            for t, o, h, lo, c in rows:
                if (c >= o) == rising:
                    xs += [t, t, None, t, t, None]
                    ys += [max(o, c), h, None, lo, min(o, c), None]
            fig.add_trace(go.Scatter(
                x=xs, y=ys, mode="lines", line=dict(color=style[side]["wick"], width=1),
                name=f"{trace.name} wick", showlegend=False, hoverinfo="skip",
            ))
            fig.data[-1].update(**axes)
    return fig
