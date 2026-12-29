"""Candle per sesi dengan open di 0, ditambah indikator sesi (TPO, Volume Profile, Delta, CVD).

TPO dan Volume Profile memakai ``Ultra_TPO``, sama dengan chart Research. "Aggressor" di sini
memakai taker buy dari candle 1 menit, dibagi rata ke level harga yang dilewati.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from numora_quant._quant_core_calculation._1_data_n_research.analytics import day_types as dt
from numora_quant._quant_core_calculation._1_data_n_research.features._tpo_compute import Ultra_TPO

BG, UP, DOWN = "#131722", "#26A69A", "#EF5350"
POC, VAH, VAL = "#F2FF38", "#E089ED", "#96ED89"
MAX_SLOTS = 30          # lebih dari ini profil tidak terbaca
CVD_POINTS = 120
CANDLE = 0.07            # lebar body candle bila ada profil di sampingnya (satuan slot)


@lru_cache(maxsize=4096)
def _minutes(path: str, stamp: int, start: str, tf: int) -> pd.DataFrame:
    df = pd.read_parquet(path, columns=["datetime", "open", "high", "low", "close", "volume",
                                        "taker_buy_base_asset_volume"])
    df["datetime"] = pd.to_datetime(df["datetime"], utc=True).dt.tz_convert("Asia/Makassar")
    df = df.drop_duplicates("datetime").sort_values("datetime")
    if start:
        first = pd.Timestamp(start, tz="Asia/Makassar")
        df = df[(df["datetime"] >= first) & (df["datetime"] < first + pd.Timedelta(minutes=tf))]
    return df.reset_index(drop=True)


@lru_cache(maxsize=2048)
def _profile(path: str, stamp: int, start: str, tf: int, ticks: int, period: int, developing: bool) -> dict:
    df = _minutes(path, stamp, start, tf)
    ref = Ultra_TPO(df, "BTCUSDT", f"{period}min", ticks, 70, dev_split=developing)
    _, deltas = dt.developing(df, ref["row_size"], period)
    return {**ref, "taker_delta": deltas["taker"]}


def locate(data_dir, date: str, tf: int) -> tuple[str, int, str] | None:
    """(file 1m, waktu ubah, awal candle intraday) untuk satu tanggal di daftar."""
    start = date if len(date) > 10 else ""
    day = (pd.Timestamp(date) - pd.Timedelta(hours=8)).strftime("%Y-%m-%d") if start else date
    path = Path(data_dir) / "BTCUSDT" / "futures" / "1m" / f"{day}.parquet"
    return (str(path), path.stat().st_mtime_ns, start) if path.exists() else None


def _fade(color: str, alpha: float) -> str:
    return f"rgba({int(color[1:3], 16)},{int(color[3:5], 16)},{int(color[5:7], 16)},{alpha})"


def layout(panels: list, combine: bool) -> tuple[float, dict]:
    """Posisi di dalam satu slot candle (-0.5..0.5): (letak candle, {panel: (kiri, lebar, garis dari, sampai)}).

    Biasa: candle di kiri, profil berjajar di kanannya. Gabung: delta (ke kiri) dan VP (ke kanan) berbagi
    satu sumbu di kiri candle, TPO di kanan candle. Garis POC / VA diteruskan sampai menempel candle.
    """
    if not panels:
        return 0.0, {}
    edge = CANDLE / 2
    if combine:
        tpo = "tpo" in panels
        candle, axis, droom, vroom = (0.02, -0.28, 0.17, 0.2) if tpo else (0.26, -0.18, 0.26, 0.34)
        slots = {"delta": (axis - droom, droom, None, None), "vp": (axis, vroom, axis, candle - edge)}
        if tpo:
            left, room = 0.13, 0.34
            slots["tpo"] = (left, room, candle + edge, left + room)
        return candle, slots
    candle, first = -0.42, -0.30
    step = (0.47 - first) / len(panels)
    slots = {}
    for k, name in enumerate(panels):
        left, room = first + k * step, step * 0.86
        slots[name] = (left, room, candle + edge if k == 0 else left, left + room)
    return candle, slots


def cvd_path(df: pd.DataFrame, percent: bool) -> np.ndarray:
    """CVD dari awal candle (mulai 0), sama rumusnya dengan subplot CVD Research."""
    cvd = np.concatenate([[0.0], np.cumsum(2 * df["taker_buy_base_asset_volume"].to_numpy()
                                           - df["volume"].to_numpy())])
    total = float(df["volume"].sum())
    return cvd / total * 100 if percent and total else cvd


def figure(data_dir, candles: pd.DataFrame, raw_open: list, prob: list, first: int, size: int, tf: int,
           limit: float, opts: dict) -> go.Figure:
    """``candles`` = hasil ``dt.from_open`` satu halaman; ``raw_open`` = harga open aslinya."""
    panels = [name for name in ("vp", "tpo", "delta") if opts[name]]
    crowded = size > MAX_SLOTS          # terlalu padat: indikator disembunyikan
    show_cvd = opts["cvd"] and not crowded
    if crowded:
        panels = []
    fig = make_subplots(rows=2 if show_cvd else 1, cols=1, shared_xaxes=True, vertical_spacing=0.03,
                        row_heights=[0.72, 0.28] if show_cvd else None)
    boxes = "tpo" in panels and opts.get("tpo_boxes")     # kotak butuh ruang tinggi
    height = 440 + (180 if panels else 0) + (220 if boxes else 0) + (200 if show_cvd else 0)
    fig.update_layout(height=height, margin=dict(l=50, r=10, t=10, b=30), paper_bgcolor=BG,
                      plot_bgcolor=BG, font=dict(color="#d1d4dc", size=12), showlegend=False,
                      barmode="overlay", hovermode="closest")
    number = list(range(first, first + len(candles)))
    ahead = opts.get("next")          # return candle berikutnya (pecahan), NaN bila belum ada
    marks = []                        # (teks, warna) di bawah tiap candle
    for v in ahead if ahead is not None else []:
        if v != v:
            marks.append(("?", "#787b86"))
            continue
        sign = "+" if v > 0 else "-" if v < 0 else "0"
        text = " ".join(([sign] if opts.get("next_sign", True) else [])
                        + ([f"{(abs(v) if opts.get('next_sign', True) else v) * 100:{'' if opts.get('next_sign', True) else '+'}.2f}%"]
                           if opts.get("next_pct") else []))
        marks.append((text, UP if v > 0 else DOWN if v < 0 else "#787b86"))
    side = opts.get("entry")          # "long" / "short": simulasi entry di candle berikutnya
    trades = []                       # per candle: [(teks, warna)] open ke high (H), low (L), close (C)
    if side:
        height += 40                  # dua baris tambahan di bawah candle
        fig.update_layout(height=height)
        for close, high, low in opts["entry_moves"]:
            trades.append([(f"{name} ?", "#787b86") if v != v else
                           (f"{name} {v * 100:+.2f}%", UP if v > 0 else DOWN if v < 0 else "#787b86")
                           for name, v in (("H", high), ("L", low), ("C", close))])
    entries = []                      # (x masuk, x keluar, harga masuk, harga keluar, warna, teks)
    after = opts.get("after")         # candle berikutnya per baris (None = tidak digambar)
    half = 1.0 if after is None else 0.48     # lebar satu candle di dalam slotnya
    # dengan profil, lebar candle ikut mengecil bersama slotnya supaya jaraknya tetap
    wide = CANDLE * half if panels else 0.6 * (1.0 if after is None else 0.55)
    combine = bool(opts.get("combine")) and "vp" in panels and "delta" in panels
    offset, slots = layout(panels, combine)
    shapes, wick_x, wick_y = [], {}, {}
    body = {}                                 # (warna, berikutnya?) -> batang
    cvd_values = []

    def line(x0, x1, y, color, dash="solid"):
        shapes.append(dict(type="line", xref="x", yref="y", x0=x0, x1=x1, y0=y, y1=y,
                           line=dict(color=color, width=1, dash=dash)))

    items = []      # (pusat, nomor, tanggal, harga dasar %, open %, high %, low %, close %, p, berikutnya?)
    for k, (n, (date, h, l, c, o, p)) in enumerate(zip(number, zip(candles["date"], candles["high"], candles["low"],
                                                                   candles["close"], raw_open, prob))):
        items.append((n if after is None else n - 0.25, n, date, o, 0.0, h, l, c, p, False))
        if after is None or after[k] is None:
            continue
        date2, o2, h2, l2, c2 = after[k]
        base = o if opts.get("after_real", True) else o2     # harga asli vs open sejajar di 0
        pct = [(v / base - 1) * 100 for v in (o2, h2, l2, c2)]
        items.append((n + 0.25, n, date2, base, *pct, p, True))

    for center, n, date, o, op, h, l, c, p, ghost in items:
        X = lambda x: center + (x - n) * half       # posisi di slot -> posisi di setengah slot
        color = UP if c >= op else DOWN
        x = X(n + offset)
        text = f"{date}<br>high {h:+.2f}% | low {l:+.2f}% | close {c:+.2f}%"
        if ghost:
            text = f"Berikutnya: {text}<br>open {op:+.2f}% | return {((100 + c) / (100 + op) - 1):+.2%}"
        else:
            text += f"<br>probabilitas {p:.0%}" + (f"<br>session berikutnya {marks[n - first][0]}" if marks else "")
        if ghost and side:
            moved = trades[n - first]
            tone = moved[2][1]
            text += (f"<br>Entry {side.title()} di open, keluar di close (sebelum biaya)<br>"
                     + " | ".join(value for value, _ in moved))
            reach = (CANDLE * half if panels else 0.6 * 0.55) / 2 + 0.02
            entries.append((x - reach, x + reach, op, c, tone, text))
        body.setdefault((color, ghost), []).append((x, op, c - op, text))
        # sumbu tidak menembus isi body yang transparan
        wick_x.setdefault(color, []).extend([x, x, None, x, x, None])
        wick_y.setdefault(color, []).extend([l, min(op, c), None, max(op, c), h, None])
        where = locate(data_dir, date, tf) if (panels or show_cvd) else None
        if not where:
            continue
        percent = lambda price: (np.asarray(price, dtype=float) / o - 1) * 100
        if panels:
            developing = (opts["tpo"] and opts["tpo_dev"]) or (opts["vp"] and opts["vp_dev"])
        for name in panels:
            r = _profile(*where, tf, opts[f"{name}_ticks"], opts["period"], developing)
            row = r["row_size"]
            start, span, line_from, line_to = slots[name]
            left, room = X(n + start), span * half
            height = float(row / o * 100) * 0.92
            volume = r["VP_Values"]
            if name == "tpo":
                levels = sorted(r["tpo_profile"])
                values = [r["tpo_profile"][v] for v in levels]
                poc, vah, val = r["tpo_poc"], r["tpo_vah"], r["tpo_val"]
            else:
                levels = sorted(volume)
                if opts[f"{name}_source"] == "aggressor":
                    delta = [r["taker_delta"].get(v, 0.0) for v in levels]
                else:
                    delta = [r["VP_Values_Bull"].get(v, 0.0) - r["VP_Values_Bear"].get(v, 0.0) for v in levels]
                values = [volume[v] for v in levels]
                poc, vah, val = r["vp_poc"], r["vp_vah"], r["vp_val"]
            if not levels:
                continue
            y = percent([v - row / 2 for v in levels]).tolist()

            def bar(lengths, base, colors, hover):
                fig.add_trace(go.Bar(orientation="h", y=y, x=lengths, base=base, width=height,
                                     marker=dict(color=colors, line=dict(width=0)), hovertext=hover,
                                     hoverinfo="text"), row=1, col=1)

            if name == "delta":
                peak = max((abs(d) for d in delta), default=0) or 1.0
                # semua batang ke kiri dari sumbu di kanan slot, warna menunjukkan tanda delta
                middle = left + room
                # "+ / -": hanya arah, semua batang sama panjang
                lengths = [float(np.sign(d)) if opts.get("delta_sign") else d / peak for d in delta]
                bar([-abs(v) * room for v in lengths], [middle] * len(y),
                    [UP if d >= 0 else DOWN for d in delta],
                    [f"{date}<br>harga {v:,.0f}<br>delta {d:,.1f}" for v, d in zip(levels, delta)])
                shapes.append(dict(type="line", xref="x", yref="y", x0=middle, x1=middle, y0=y[0], y1=y[-1],
                                   line=dict(color="rgba(255,255,255,0.35)", width=1)))
                continue
            scale = room / (max(values) or 1)
            hover = [f"{date}<br>harga {v:,.0f}<br>{'TPO' if name == 'tpo' else 'volume'} {t:,.0f}"
                     for v, t in zip(levels, values)]
            if name == "vp" and opts["vp_split"]:
                sell = [(t - d) / 2 for t, d in zip(values, delta)]
                buy = [(t + d) / 2 for t, d in zip(values, delta)]
                bar([v * scale for v in sell], [left] * len(y), "rgba(239,83,80,0.65)", hover)
                bar([v * scale for v in buy], [left + v * scale for v in sell], "rgba(38,166,154,0.65)", hover)
            else:
                colors = ["rgba(242,255,56,0.65)" if v == poc else
                          "rgba(46,139,87,0.55)" if val <= v <= vah else "rgba(120,130,160,0.40)" for v in levels]
                if name == "tpo" and boxes:     # TPO asli: satu kotak per periode di tiap baris harga
                    unit = scale
                    cells = [(yy, i, color, text) for yy, t, color, text in zip(y, values, colors, hover)
                             for i in range(int(t))]
                    fig.add_trace(go.Bar(orientation="h", y=[c[0] for c in cells], x=[unit * 0.78] * len(cells),
                                         base=[left + c[1] * unit for c in cells], width=height * 0.82,
                                         marker=dict(color=[c[2] for c in cells], line=dict(width=0)),
                                         hovertext=[c[3] for c in cells], hoverinfo="text"), row=1, col=1)
                else:
                    bar([v * scale for v in values], [left] * len(y), colors, hover)
            if opts[f"{name}_lines"]:
                x0, x1 = X(n + line_from), X(n + line_to)
                line(x0, x1, float(percent(poc - row / 2)), POC)
                line(x0, x1, float(percent(vah)), VAH, "dot")
                line(x0, x1, float(percent(val - row)), VAL, "dot")
            if name == "tpo" and opts["tpo_median"]:
                line(left, left + room, float((h - l) / 2 + l), "#FFFFFF", "dash")
            if opts[f"{name}_dev"]:
                path = r["tpo_developing"][f"{name}_poc"].to_numpy(dtype=float)
                every = max(len(path) // CVD_POINTS, 1)
                path = path[::every]
                fig.add_trace(go.Scatter(x=np.linspace(left, left + room, len(path)).tolist(),
                                         y=percent(path - row / 2).tolist(), mode="lines", hoverinfo="skip",
                                         line=dict(color="#FFFFFF" if name == "vp" else "#29B6F6", width=1.2,
                                                   shape="hv")), row=1, col=1)
        if show_cvd:
            path = cvd_path(_minutes(*where, tf), opts["cvd_percent"])
            cvd_values.append((center, date, path))

    for color, xs in wick_x.items():
        fig.add_trace(go.Scatter(x=xs, y=wick_y[color], mode="lines", hoverinfo="skip",
                                 line=dict(color=color, width=1.5)), row=1, col=1)
    for (color, ghost), bars in body.items():
        xs, bases, heights, hover = zip(*bars)
        fill = _fade(color, opts.get("after_fill", 0.1)) if ghost else color
        fig.add_trace(go.Bar(x=list(xs), y=list(heights), base=list(bases), width=wide, hovertext=list(hover),
                             hoverinfo="text", marker=dict(color=fill, line=dict(color=color, width=1.5))),
                      row=1, col=1)

    for x0, x1, y0, y1, tone, text in entries:
        # segitiga = entry (naik: long, turun: short), wajik = keluar; warna = untung / rugi
        fig.add_trace(go.Scatter(
            x=[x0, x1], y=[y0, y1], mode="lines+markers", hovertext=text, hoverinfo="text", name="Entry",
            line=dict(color=tone, width=1, dash="dot"),
            marker=dict(color=[UP if side == "long" else DOWN, tone], size=[11, 8],
                        symbol=["triangle-up" if side == "long" else "triangle-down", "diamond"],
                        line=dict(color="#ffffff", width=1))), row=1, col=1)

    unit = "%" if opts["cvd_percent"] else ""
    for n, date, path in cvd_values:      # n = pusat candle
        color = UP if path[-1] >= 0 else DOWN
        hover = f"{date}<br>CVD akhir {path[-1]:,.2f}{unit} | maks {path.max():,.2f}{unit} | min {path.min():,.2f}{unit}"
        if opts.get("cvd_sign"):          # hanya arah CVD penutupan, semua batang sama tinggi
            fig.add_trace(go.Bar(x=[n], y=[float(np.sign(path[-1]))], width=0.4 * half, marker=dict(color=color),
                                 hovertext=[hover], hoverinfo="text"), row=2, col=1)
        elif opts["cvd_line"]:
            every = max(len(path) // CVD_POINTS, 1)
            part = np.append(path[::every], path[-1])
            fig.add_trace(go.Scatter(x=np.linspace(n - 0.4 * half, n + 0.4 * half, len(part)).tolist(), y=part.tolist(),
                                     mode="lines", line=dict(color=color, width=1.3), hovertext=hover,
                                     hoverinfo="text"), row=2, col=1)
        else:
            fig.add_trace(go.Scatter(x=[n, n], y=[float(path.min()), float(path.max())], mode="lines",
                                     line=dict(color=color, width=1.5), hoverinfo="skip"), row=2, col=1)
            fig.add_trace(go.Bar(x=[n], y=[float(path[-1])], width=0.4 * half, marker=dict(color=color),
                                 hovertext=[hover], hoverinfo="text"), row=2, col=1)

    fig.update_layout(shapes=shapes)
    fig.update_yaxes(showgrid=False, zeroline=True, zerolinecolor="#787b86")
    fig.update_yaxes(range=[-limit, limit], ticksuffix="%", row=1, col=1)
    if show_cvd:
        if opts.get("cvd_sign"):
            fig.update_yaxes(title="CVD + / -", range=[-1.3, 1.3], tickmode="array", tickvals=[-1, 0, 1],
                             ticktext=["-", "0", "+"], row=2, col=1)
        else:
            fig.update_yaxes(title="CVD" + (" (% volume)" if opts["cvd_percent"] else " (BTC)"), row=2, col=1)
    fig.update_xaxes(showgrid=False, zeroline=False, range=[first - 0.6, first + size - 0.4])
    ticks = dict(tickmode="array", tickvals=number, tickangle=0,
                 ticktext=[f"{i}<br>{p:.0%}" + (f"<br><span style='color:{marks[k][1]}'><b>{marks[k][0]}</b></span>"
                                              if marks else "")
                          + "".join(f"<br><span style='color:{tone}'>{value}</span>"
                                    for value, tone in (trades[k] if side else []))
                           for k, (i, p) in enumerate(zip(number, prob))]) if not crowded else {}
    fig.update_xaxes(title="nomor urut, probabilitas" + (", session berikutnya" if marks else ""), showticklabels=True, row=2 if show_cvd else 1, col=1,
                     **ticks)
    return fig
