"""Gambar Plotly halaman Trade Evaluation dari titik yang sudah dihitung."""

from typing import Any

import plotly.graph_objects as go
from plotly.subplots import make_subplots

from numora_quant._quant_core_visual._2_strategy._risk_charts import INK, _style


def curve_figure(data: dict[str, list[Any]]) -> go.Figure:
    """Hasil bersih kumulatif dan penurunan dari puncak (USDT), satu titik tiap trade selesai, waktu WITA."""
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.66, 0.34], vertical_spacing=0.07)
    if data.get("time"):
        for i, (key, title) in enumerate([("pnl", "Hasil kumulatif"), ("drawdown", "Penurunan")], 1):
            fig.add_trace(
                go.Scatter(
                    x=data["time"],
                    y=data[key],
                    name=title,
                    mode="lines+markers",
                    line=dict(color=INK, width=1.6, shape="hv"),
                    marker=dict(size=4),
                    hovertemplate="%{y:,.2f} USDT<extra></extra>",
                    fill="tozeroy" if i == 2 else "none",
                    fillcolor="rgba(131,200,255,0.17)",
                ),
                row=i,
                col=1,
            )
        fig.add_hline(y=0, line=dict(color="rgba(255,255,255,0.35)", width=1, dash="dot"), row=1, col=1)
    fig.update_yaxes(title_text="Hasil bersih (USDT)", row=1, col=1)
    fig.update_yaxes(title_text="Turun (USDT)", autorange="reversed", rangemode="tozero", row=2, col=1)
    fig.update_xaxes(type="date", hoverformat="%d/%m/%Y %H:%M WITA")
    fig.update_xaxes(title_text="Waktu trade selesai (WITA)", row=2, col=1)
    fig.update_layout(showlegend=False)
    return _style(fig)
