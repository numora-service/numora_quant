"""
TPO / VP / Footprint figure builders — extracted dari _calculation/.../tpo.py.

Fungsi yang ada di sini:
    - TPO_Figure
    - VP_Figure
    - Footprint_Figure
    - Footprint_Figure_Dynamic
    - generate_tpo_heatmap_trace

Catatan:
    Logic 100% identik dengan TPO.py asli (baris 369-1126).
    Block dead-code di baris 307-365 asli (komentar def + body)
    sengaja TIDAK ikut karena memang sudah inactive sejak awal.
"""

import pandas as pd
from numora_quant._quant_core_visual._1_data_n_research.figures.candle_style import footprint_candle_shapes
from numora_quant._quant_core_calculation._1_data_n_research.features._tpo_compute import session_median
import string
import numpy as np
import plotly.graph_objects as go

from numora_quant._quant_core_calculation._1_data_n_research.features.price_level import (
    calculate_value_area,
    create_price_bins,
    get_row_size,
)


DASH_STYLES = ("solid", "dot", "dash", "longdash", "dashdot", "longdashdot")


def _hex_rgba(color: str, opacity: float) -> str:
    c = (color or "#ffffff").lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    try:
        r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    except (ValueError, IndexError):
        r, g, b = 255, 255, 255
    return f"rgba({r},{g},{b},{max(0.0, min(1.0, float(opacity))):.2f})"


def line_style(styles, kind, color, width, dash, keep_color: bool = False) -> dict:
    """Gaya garis POC/VAH/VAL. styles = {"POC": {color, opacity, width, dash}, ...} atau None.

    styles None -> gaya bawaan. keep_color=True (garis per sisi Bull/Bear) mempertahankan
    warna sisi (termasuk opacity-nya), hanya ketebalan/bentuk yang mengikuti pengaturan.
    """
    st = (styles or {}).get(kind) if kind else None
    if not st:
        return dict(color=color, width=width, dash=dash)
    dash_ = st.get("dash", dash)
    if dash_ not in DASH_STYLES:
        dash_ = dash
    out_color = color if keep_color else _hex_rgba(st.get("color", "#ffffff"), st.get("opacity", 1.0))
    return dict(color=out_color, width=float(st.get("width", width)), dash=dash_)


def diagonal_imbalance(bear: list, bull: list, ratio: float) -> tuple[list, list]:
    """Imbalance diagonal footprint. Level harga urut naik.

    Bearish di P: Bear[P] >= ratio x Bull[P+1]. Bullish di P: Bull[P] >= ratio x Bear[P-1].
    Kedua sisi pembanding harus bervolume (> 0).
    """
    n = min(len(bear), len(bull))
    bear_flags = [i < n - 1 and bear[i] > 0 and bull[i + 1] > 0 and bear[i] >= ratio * bull[i + 1] for i in range(n)]
    bull_flags = [i > 0 and bull[i] > 0 and bear[i - 1] > 0 and bull[i] >= ratio * bear[i - 1] for i in range(n)]
    return bear_flags, bull_flags


def imbalance_zones(item: dict, ratio: float, end_time) -> list[tuple]:
    """Zona imbalance developing satu sesi: (sisi, harga, waktu_mulai, waktu_akhir).

    Tiap bracket TPO, volume Bear/Bull diakumulasi lalu dicek diagonal. Zona dimulai
    pada bracket imbalance terbentuk, berakhir pada bracket saat kondisinya hilang,
    atau di akhir sesi bila tidak pernah hilang.
    """
    prices = item.get("Price_Index", [])
    n = len(prices)
    events: dict = {}
    rows = zip(item.get("TPO_Positions", []), item.get("TPO_Positions_Bear_Vol", []),
               item.get("TPO_Positions_Bull_Vol", []))
    for i, (times, bears, bulls) in enumerate(rows):
        for t, br, bl in zip(times, bears, bulls):
            events.setdefault(pd.to_datetime(t), []).append((i, br, bl))
    bear, bull = [0.0] * n, [0.0] * n
    open_at: dict = {}
    zones = []
    for t in sorted(events):
        for i, br, bl in events[t]:
            bear[i] += br
            bull[i] += bl
        for side, flags in zip(("bear", "bull"), diagonal_imbalance(bear, bull, ratio)):
            for i, flag in enumerate(flags):
                key = (side, i)
                if flag and key not in open_at:
                    open_at[key] = t
                elif not flag and key in open_at:
                    zones.append((side, prices[i], open_at.pop(key), t))
    end = pd.to_datetime(end_time)
    zones += [(side, prices[i], t0, end) for (side, i), t0 in open_at.items()]
    return zones


def Imbalance_Zone_Figure(target_fig: go.Figure, results: list, ratio: float, session_minutes: float,
                          colors: dict | None = None) -> go.Figure:
    """Kotak zona imbalance di chart harga: merah = bearish, hijau = bullish."""
    fill = {"bear": "rgba(239,83,80,0.22)", "bull": "rgba(38,166,154,0.22)"}
    edge = {"bear": "rgba(239,83,80,0.85)", "bull": "rgba(38,166,154,0.85)"}
    for side in ("bear", "bull"):
        if colors and colors.get(side):
            fill[side], edge[side] = _hex_rgba(colors[side], 0.22), _hex_rgba(colors[side], 0.85)
    shapes = []
    for item in results or []:
        prices = item.get("Price_Index", [])
        if len(prices) < 2:
            continue
        tick = abs(prices[1] - prices[0])
        end = pd.to_datetime(item["Anchor_Time"]) + pd.Timedelta(minutes=session_minutes)
        for side, price, t0, t1 in imbalance_zones(item, ratio, end):
            if t1 <= t0:
                continue
            shapes.append(dict(type="rect", name="imbalance", xref="x", yref="y", x0=t0, x1=t1,
                               y0=price - tick, y1=price, fillcolor=fill[side], layer="below",
                               line=dict(color=edge[side], width=1)))
    for shape in shapes:
        target_fig.add_shape(**shape)
    return target_fig


def format_vol(v):
    if v == 0: return "0"
    if v >= 1000: return f"{v/1000:.2f} K"
    return str(int(v))


def TPO_Figure(target_fig:go.Figure, tpo_results:list, Hours_Segment:float = 24, col_index:int=1, Block_Minutes:float|None=None, Combine_VP:bool=True, styles=None, imbalance_ratio: float = 3.0,
               place=None, boxes: bool = False)->go.Figure:
    
    fig                 = target_fig
    loop_int            = Hours_Segment
    # Lebar satu huruf TPO. Default lama: segmen / 48. Untuk drill-down (segmen
    # pendek) Block_Minutes dikirim eksplisit supaya sama dengan blok di compute.
    MAX_TPO_WIDTH_MS    = (Block_Minutes if Block_Minutes else ((Hours_Segment * 60) / 48)) * 60000
    
    # 💡 IMBALANCE RATIO (bawaan 3.0 / 300%, bisa diatur dari setting chart)
    IMBALANCE_RATIO     = float(imbalance_ratio)
    MIN_VOL_THRESHOLD   = 1.0 
    
    def format_vol(v):
        if v == 0: return "0"
        if v >= 1000: return f"{v/1000:.1f}k"
        return str(int(v))

    if tpo_results:
        for tpo_item in tpo_results:
            
            Anchor_Time     = pd.to_datetime(tpo_item["Anchor_Time"])
            profile_prices  = tpo_item["Price_Index"]
            
            tpo_counts      = tpo_item.get("TPO_Values", [])
            tpo_positions   = tpo_item.get("TPO_Positions", [])
            tpo_bear_vols   = tpo_item.get("TPO_Positions_Bear_Vol", [])
            tpo_bull_vols   = tpo_item.get("TPO_Positions_Bull_Vol", [])
            
            def get_cum_vols_up_to(p_idx, target_time):
                if p_idx < 0 or p_idx >= len(profile_prices):
                    return 0.0, 0.0
                
                p_arr = tpo_positions[p_idx] if p_idx < len(tpo_positions) else []
                br_arr = tpo_bear_vols[p_idx] if p_idx < len(tpo_bear_vols) else []
                bl_arr = tpo_bull_vols[p_idx] if p_idx < len(tpo_bull_vols) else []
                
                c_br, c_bl = 0.0, 0.0
                for k, t in enumerate(p_arr):
                    if pd.to_datetime(t) <= target_time:
                        c_br += br_arr[k] if k < len(br_arr) else 0.0
                        c_bl += bl_arr[k] if k < len(bl_arr) else 0.0
                    else:
                        break 
                return c_br, c_bl

            if len(profile_prices) > 1:
                tick_size = abs(profile_prices[1] - profile_prices[0])
            else:
                tick_size = 10 
                
            bar_thickness = tick_size * 1
            max_profile_value = max(tpo_counts) if tpo_counts else 0
            start_time = Anchor_Time
            if place:       # tata letak berjarak: huruf TPO mengisi kotak di samping candle
                start_time, room_ms, line_from, line_to = place(Anchor_Time, Hours_Segment * 60)
                MAX_TPO_WIDTH_MS = room_ms / max(max_profile_value, 1)
            max_width_time  = start_time + pd.Timedelta(milliseconds=MAX_TPO_WIDTH_MS * max_profile_value)
            
            vah, val, poc, vp_poc = tpo_item['TPO_Vah'], tpo_item['TPO_Val'], tpo_item['TPO_Poc'], tpo_item['VP_Poc']
            tpo_colors = [ 'rgba(242, 255, 56, 0.5)' if price == vp_poc else 'rgba(255, 255, 255, 0.5)' if price == poc else 'rgba(46, 139, 87, 0.3)' if val <= price <= vah  else 'rgba(54, 60, 78, 0.3)' for price in profile_prices]
            y_shifted = [price - (tick_size/2) for price in profile_prices]
            plain_boxes = boxes and not Combine_VP     # sama dengan Kotak TPO di Machine Learning
            if plain_boxes:
                tpo_colors = ['rgba(242, 255, 56, 0.65)' if price == poc else
                              'rgba(46, 139, 87, 0.55)' if val <= price <= vah else 'rgba(120, 130, 160, 0.40)'
                              for price in profile_prices]
            
            x_widths, x_bases, y_prices, c_colors, text_arrays = [], [], [], [], []
            
            for idx, (tpo_count, price_level, default_color) in enumerate(zip(tpo_counts, y_shifted, tpo_colors)):
                
                pos_arr  = tpo_positions[idx] if idx < len(tpo_positions) else []
                bear_arr = tpo_bear_vols[idx] if idx < len(tpo_bear_vols) else []
                bull_arr = tpo_bull_vols[idx] if idx < len(tpo_bull_vols) else []
                
                cum_bear = 0.0
                cum_bull = 0.0
                
                for i in range(int(tpo_count)):
                    x_pos = start_time + pd.Timedelta(milliseconds=(MAX_TPO_WIDTH_MS * i)) # Distribusi
                    # x_pos = pd.to_datetime(pos_arr[i]) if i < len(pos_arr) else Anchor_Time + pd.Timedelta(milliseconds=(MAX_TPO_WIDTH_MS * i)) # candle
                    
                    cum_bear += bear_arr[i] if i < len(bear_arr) else 0.0
                    cum_bull += bull_arr[i] if i < len(bull_arr) else 0.0
                    
                    # Developing: pembanding diagonal dipotong pada WAKTU huruf TPO ini
                    # terbentuk (pos_arr), bukan posisi gambarnya (x_pos).
                    t_letter = pd.to_datetime(pos_arr[i]) if i < len(pos_arr) else x_pos
                    diag_bear_below, _ = get_cum_vols_up_to(idx - 1, t_letter)
                    _, diag_bull_above = get_cum_vols_up_to(idx + 1, t_letter)
                    
                    final_color = default_color
                    is_bull_imb = False
                    is_bear_imb = False
                    
                    # ====================================================================
                    # 💡 FIX: WAJIB ADA VOLUME DI KEDUA SISI DIAGONAL (> 0)
                    # ====================================================================
                    
                    # 1. Cek Bullish Imbalance: Ask[P] vs Bid[P-1]
                    if idx > 0: 
                        if cum_bull > 0 and diag_bear_below > 0: # <-- Kunci Anti-Noise
                            if cum_bull >= (diag_bear_below * IMBALANCE_RATIO):
                                is_bull_imb = True
                                
                    # 2. Cek Bearish Imbalance: Bid[P] vs Ask[P+1]
                    if idx < (len(profile_prices) - 1): 
                        if cum_bear > 0 and diag_bull_above > 0: # <-- Kunci Anti-Noise
                            if cum_bear >= (diag_bull_above * IMBALANCE_RATIO):
                                is_bear_imb = True
                    # ====================================================================

                    if not Combine_VP:
                        # TPO polos: tanpa pewarnaan imbalance & tanpa teks volume
                        is_bull_imb = is_bear_imb = False

                    if is_bull_imb and not is_bear_imb:
                        final_color = 'rgba(38, 166, 154, 0.85)' # Hijau Solid
                    elif is_bear_imb and not is_bull_imb:
                        final_color = 'rgba(239, 83, 80, 0.85)' # Merah Solid
                    elif is_bull_imb and is_bear_imb:
                        final_color = 'rgba(156, 39, 176, 0.85)' # Ungu

                    # Kotak TPO: ada celah antar huruf supaya tiap periode terlihat sendiri
                    x_bases.append(x_pos + pd.Timedelta(milliseconds=MAX_TPO_WIDTH_MS * 0.1) if boxes else x_pos)
                    y_prices.append(price_level)
                    c_colors.append(final_color)
                    x_widths.append(MAX_TPO_WIDTH_MS * (0.8 if boxes else 1.0))
                    
                    if Combine_VP and (cum_bear + cum_bull) >= MIN_VOL_THRESHOLD:
                        text_arrays.append(f"{format_vol(cum_bear)} | {format_vol(cum_bull)}")
                    else:
                        text_arrays.append("") 

            fig.add_trace(go.Bar(
                    name='TPO Pictogram',
                    orientation='h',
                    x       = x_widths,      
                    base    = x_bases,    
                    y       = y_prices,      
                    width   = tick_size * (0.8 if boxes else 0.95), 
                    
                    marker=dict(color=c_colors),
                    hoverinfo='skip',
                    showlegend=False,
                    
                    text=text_arrays, 
                    textposition='inside',
                    insidetextanchor='middle',
                    textfont=dict(color='white', size=9) 
                ),
                row=1, col=col_index
            )
            
            offset      = bar_thickness / 2
            Line_VAH    = vah
            Line_VAL    = val - tick_size
            Line_POC    = poc - offset
            
            max_width_line_shape = Anchor_Time + pd.Timedelta(milliseconds=(loop_int * 60 * 60000 ))
            
            poc_from, lines_from, lines_to = ((line_from, line_from, line_to) if place
                                              else (max_width_time, Anchor_Time, max_width_line_shape))
            fig.add_shape(type="line", xref="x1", yref="y1", x0=poc_from, x1=lines_to, y0=Line_POC, y1=Line_POC, line=line_style(styles, "POC", "#F2FF38" if plain_boxes else "rgba(255, 255, 255, 0.7)", 1, "solid"))
            fig.add_shape(type="line", xref="x1", yref="y1", x0=lines_from, x1=lines_to, y0=Line_VAH , y1=Line_VAH , line=line_style(styles, "VAH", "rgba(224, 137, 237, 0.7)", 1, "dot"))
            fig.add_shape(type="line", xref="x1", yref="y1", x0=lines_from, x1=lines_to, y0=Line_VAL , y1=Line_VAL , line=line_style(styles, "VAL", "rgba(150, 237, 137, 0.7)", 1, "dot"))
            
            df_dev = tpo_item.get("TPO_Developing")
            if df_dev is not None and not df_dev.empty:
                Line_Mid = df_dev['tpo_mid'] - tick_size / 2   # tengah kotak harga, sama dengan POC
                fig.add_trace(go.Scatter(
                        x=df_dev['datetime'], 
                        y=Line_Mid,
                        mode='lines',
                        name='Dev. Mid',
                        line=dict(color='rgba(237, 174, 137, 1)', width=1, shape='hv'),
                        hoverinfo='skip',
                        showlegend=False,
                    ),
                    row=1, col=1
                )
            
    fig.update_layout(
        barmode='overlay',
        xaxis=dict(type='date', showspikes=True, spikemode="across"),
        xaxis2=dict(type='date', visible=False)
    )

    return fig


def VP_Figure(target_fig:go.Figure, tpo_results:list, Hours_Segment:int = 24 )->go.Figure:
    
    fig                 = target_fig
    loop_int            = Hours_Segment
    MAX_TPO_WIDTH_MS    = 1 if len(tpo_results) == 1 else 86400000
    

    if tpo_results:
        
        for tpo_item in tpo_results:
            
            Anchor_Time     = pd.to_datetime(tpo_item["Anchor_Time"])
            profile_prices  = tpo_item["Price_Index"]
            
            
            if len(profile_prices) > 1:
                tick_size = abs(profile_prices[1] - profile_prices[0])
            else:
                tick_size = 10 # Angka aman jika hanya ada 1 baris harga
                
            bar_thickness = tick_size * 1
            
            # Kalkulasi Skala Milidetik (Horizontal)
            max_volume_value = max(tpo_item["VP_Values"])
                
                
            if max_volume_value > 0:
                volume_to_ms_ratio = MAX_TPO_WIDTH_MS / max_volume_value
            else:
                volume_to_ms_ratio = 0
                
                
            
            widths_in_ms    = [v * volume_to_ms_ratio for v in tpo_item["VP_Values"]]
            max_width_time  = Anchor_Time + pd.Timedelta(milliseconds=MAX_TPO_WIDTH_MS)
            
            vah, val, poc, tpo_poc   = tpo_item['VP_Vah'], tpo_item['VP_Val'], tpo_item['VP_Poc'], tpo_item['TPO_Poc']
            
            # Sedikit penyesuaian warna agar lebih solid (Opacity dinaikkan ke 0.5)
            tpo_colors          = [ 'rgba(255, 255, 255, 0.5)' if price == tpo_poc else 'rgba(242, 255, 56, 0.5)' if price == poc else 'rgba(46, 139, 87, 0.3)' if val <= price <= vah  else 'rgba(54, 60, 78, 0.3)' for price in profile_prices]
            tpo_border_colors   = [ 'rgba(255, 255, 255, 0.5)' if price == poc else 'rgba(46, 139, 87, 0.5)' if val <= price <= vah  else 'rgba(54, 60, 78, 0.3)' for price in profile_prices]
             
            
            # rgb(242 255 56)
            y_shifted = [price - (tick_size/2) for price in profile_prices]
            
            # y_shifted_poc = [price - (tick_size/2) if price == poc price for price in profile_prices]
            
            # 3. Trace Histogram TPO
            fig.add_trace(go.Bar(
                    name='TPO Profile',
                    
                    y                   = y_shifted,
                    x                   = widths_in_ms,
                    base                = Anchor_Time, 
                    orientation         = 'h',
                    marker_color        = tpo_colors, 
                    marker_line_width   = 1, 
                    marker_line_color   = tpo_border_colors,
                    hoverinfo           = 'skip',
                    showlegend          = False,
                    
                    
                        
                    # offsetgroup=str(Anchor_Time),
            
                    width               = bar_thickness,
                    # text                = tpo_item["TPO_Values"],
                    # text_auto           = True,
                    # xaxis="x1",
                ),
                row=1, col=2
            )
                
            
            
            
            # style
            offset      = bar_thickness / 2
            Line_VAH    = vah
            Line_VAL    = val - tick_size
            Line_POC    = poc - offset
            
            max_width_line_shape = Anchor_Time + pd.Timedelta(milliseconds=(loop_int * 60 * 60000 ))
            
            # fig.add_shape(type="line", x0=Anchor_Time, x1=max_width_line_shape, y0=tpo_item["Price_Index"][0], y1=tpo_item["Price_Index"][0], line=dict(color="rgba(255, 255, 255, 0.3)", width=1))

            # Garis POC
            # fig.add_shape(type="line", xref="x2", yref="y2", x0=max_width_time, x1=max_width_line_shape, y0=Line_POC, y1=Line_POC, line=dict(color="rgba(255, 255, 255, 0.7)", width=1,   ))
            # fig.add_shape(type="line", xref="x2", yref="y2", x0=Anchor_Time, x1=max_width_line_shape, y0=Line_VAH , y1=Line_VAH , line=dict(color="rgba(224, 137, 237, 0.7)", width=1, dash="dot", ))
            # fig.add_shape(type="line", xref="x2", yref="y2", x0=Anchor_Time, x1=max_width_line_shape, y0=Line_VAL , y1=Line_VAL , line=dict(color="rgba(150, 237, 137, 0.7)", width=1, dash="dot", ))
            
            # fig.add_shape(type="line", xref="x2", yref="y2", x0=max_width_time, x1=max_width_line_shape, y0=Line_POC, y1=Line_POC, line=dict(color="rgba(255, 255, 255, 0.7)", width=1,   ))
            # fig.add_shape(type="line", xref="x2", yref="y2", x0=Anchor_Time, x1=max_width_line_shape, y0=Line_VAH , y1=Line_VAH , line=dict(color="rgba(224, 137, 237, 0.7)", width=1, dash="dot", ))
            # fig.add_shape(type="line", xref="x2", yref="y2", x0=Anchor_Time, x1=max_width_line_shape, y0=Line_VAL , y1=Line_VAL , line=dict(color="rgba(150, 237, 137, 0.7)", width=1, dash="dot", ))
            
            
            
            # DEVELOPING TPO
            df_dev = tpo_item["TPO_Developing"]
            
            if df_dev is not None and not df_dev.empty:
        
                Line_VAH = df_dev['tpo_vah']
                Line_VAL = df_dev['tpo_val'] - tick_size
                Line_POC = df_dev['tpo_poc'] - offset
                Line_Mid = df_dev['tpo_mid']
                
            #     # Line_POC_Width = [2 if poc == poc_val else 1 for poc_val in df_dev['poc']]
                
                # fig.add_trace(go.Scatter(
                #         x=df_dev['datetime'], 
                #         y=Line_Mid,
                #         mode='lines',
                #         name='Dev. Mid',
                #         line=dict(color='rgba(237, 174, 137, 1)', width=1, shape='hv'),
                #         hoverinfo='skip',
                #         showlegend=False,
                #         # xaxis="x2",
                #     ),
                #     row=1, 
                #     col=2
                # )
        
                # fig.add_trace(go.Scatter(
                #     x=df_dev['datetime'], 
                #     y=Line_POC,
                #     mode='lines',
                #     name='Dev. POC',
                #     # KUNCI: shape='hv' membuat garis patah-patah/berundak
                #     line=dict(color='rgba(255, 255, 255, 0.4)', width=2, shape='hv',  dash="dot"),
                #     hoverinfo='skip',
                #     showlegend=False,
                #     xaxis="x2",
                # ))

                # # Garis Developing VAH (Dash Biru)
                # fig.add_trace(go.Scatter(
                #     x=df_dev['datetime'],
                #     y=Line_VAH,
                #     mode='lines',
                #     name='Dev. VAH',
                #     line=dict(color='rgba(224, 137, 237, 0.4)', width=2, dash='dot', shape='hv'),
                #     hoverinfo='skip',
                #     showlegend=False,
                #     xaxis="x2",
                # ))

                # # Garis Developing VAL (Dash Biru)
                # fig.add_trace(go.Scatter(
                #     x=df_dev['datetime'],
                #     y=Line_VAL,
                #     mode='lines',
                #     name='Dev. VAL',
                #     line=dict(color='rgba(150, 237, 137, 0.4)', width=2, dash='dot', shape='hv'),
                #     hoverinfo='skip',
                #     showlegend=False,
                #     xaxis="x2",
                # ))
            
    # Harus ada fig.update_layout(barmode='overlay', ...) di akhir agar histogram tidak menumpuk aneh 
    
    fig.update_layout(
        barmode='overlay',
        
        # xaxis=dict(
        #     type='date',
        #     showspikes=True, 
        #     spikemode="across"
        # ),
        
        # xaxis2=dict(
        #     type='date',
        #     overlaying='x2', # Menimpa sumbu X utama
        #     matches='x2',    # Kunci pergerakan zoom/pan agar selalu sinkron dengan sumbu X utama
        #     visible=False   # Sembunyikan garis dan angkanya agar tidak tumpang tindih
        # )
    )

    return fig  




def Developing_Figure(target_fig: go.Figure, tpo_results: list, show_tpo: bool = False, show_vp: bool = False, col_index: int = 1, vp_split: bool = False,
                      show_bull: bool = False, show_bear: bool = False, show_median: bool = False, styles=None) -> go.Figure:
    """Garis developing POC / VAH / VAL per segmen (step, berubah tiap menit).

    TPO : POC putih, VAH ungu, VAL hijau (solid tipis).
    VP  : POC kuning, VAH merah muda, VAL hijau muda (putus-putus).
    Data berasal dari item["TPO_Developing"] (dihitung di Ultra_TPO).
    """
    fig = target_fig
    series = {
        "tpo": (("tpo_poc", "Dev TPO POC", "rgba(255,255,255,0.95)", "solid"),
                ("tpo_vah", "Dev TPO VAH", "rgba(224,137,237,0.95)", "solid"),
                ("tpo_val", "Dev TPO VAL", "rgba(150,237,137,0.95)", "solid")),
        "vp":  (("vp_poc",  "Dev VP POC",  "rgba(242,255,56,0.95)",  "dash"),
                ("vp_vah",  "Dev VP VAH",  "rgba(255,138,128,0.95)", "dash"),
                ("vp_val",  "Dev VP VAL",  "rgba(128,222,234,0.95)", "dash")),
        "bear": (("vpbear_poc", "Dev Bear POC", "rgba(255,167,38,0.95)", "solid"),
                 ("vpbear_vah", "Dev Bear VAH", "rgba(239,83,80,0.95)",  "solid"),
                 ("vpbear_val", "Dev Bear VAL", "rgba(171,71,188,0.95)", "solid")),
        "bull": (("vpbull_poc", "Dev Bull POC", "rgba(255,167,38,0.95)", "solid"),
                 ("vpbull_vah", "Dev Bull VAH", "rgba(38,166,154,0.95)", "solid"),
                 ("vpbull_val", "Dev Bull VAL", "rgba(171,71,188,0.95)", "solid")),
        "median": (("tpo_median", "Dev TPO Median", "rgba(0,229,255,0.95)", "solid"),),
    }
    # vp_split (lama) = Bull + Bear sekaligus
    show_bull = show_bull or (show_vp and vp_split)
    show_bear = show_bear or (show_vp and vp_split)
    kinds = [k for k, on in (("tpo", show_tpo), ("vp", show_vp and not vp_split), ("bear", show_bear),
                             ("bull", show_bull), ("median", show_median)) if on]
    for item in tpo_results:
        df = item.get("TPO_Developing")
        if df is None or len(df) == 0:
            continue
        # Kotak harga p menempati [p - tick, p]: samakan dengan garis statis
        # (POC di tengah kotak, VAH di tepi atas, VAL di tepi bawah). Median = harga asli.
        prices = item.get("Price_Index") or []
        tick = abs(prices[1] - prices[0]) if len(prices) > 1 else float(item.get("row_size") or 0)
        shift = {"poc": tick / 2, "median": 0.0, "vah": 0.0, "val": tick}
        for kind in kinds:
            for col, name, color, dash in series[kind]:
                if col not in df.columns:
                    continue
                kind_ = {"poc": "POC", "vah": "VAH", "val": "VAL"}.get(col.rsplit("_", 1)[-1])
                sided = kind in ("bull", "bear")
                ls = line_style(styles, kind_, color, 1.4, dash, keep_color=sided)
                ls["shape"] = "hv"
                fig.add_trace(go.Scatter(
                    x=df["datetime"], y=df[col] - shift[col.rsplit("_", 1)[-1]], customdata=df[col], mode="lines", name=name,
                    line=ls,
                    hovertemplate=f"{name}: %{{customdata:,.1f}}<extra></extra>",
                    showlegend=False,
                ), row=1, col=col_index)
    return fig


def Median_Figure(target_fig: go.Figure, tpo_results: list, Segment_Minutes: float, col_index: int = 1) -> go.Figure:
    """Garis Median (titik tengah High-Low) per segmen / per session + label."""
    fig = target_fig
    seg_ms = float(Segment_Minutes) * 60000.0
    xr = f"x{'' if col_index == 1 else col_index}"
    yr = f"y{'' if col_index == 1 else col_index}"
    for item in tpo_results:
        high, low = item.get("High"), item.get("Low")
        if high is None or low is None:
            continue
        t0 = pd.to_datetime(item["Anchor_Time"])
        t1 = t0 + pd.Timedelta(milliseconds=seg_ms)
        y = session_median(high, low)
        fig.add_shape(type="line", xref=xr, yref=yr, x0=t0, x1=t1, y0=y, y1=y,
                      line=dict(color="rgba(0,229,255,0.9)", width=1.3, dash="longdash"))
        fig.add_annotation(x=t1, y=y, xref=xr, yref=yr, text="Median", showarrow=False,
                           xanchor="right", yanchor="bottom", font=dict(size=9, color="rgba(0,229,255,0.9)"))
    return fig


def _value_area(prices: list, totals: dict, poc: float, pct: float = 70.0):
    """Value Area sederhana: melebar dari POC (pasangan 2 level) sampai pct% volume."""
    grand = sum(totals.values())
    if grand <= 0 or poc not in totals:
        return poc, poc
    i = prices.index(poc)
    lo = hi = i
    acc = totals[poc]
    while acc < grand * pct / 100.0 and (lo > 0 or hi < len(prices) - 1):
        up = sum(totals[prices[j]] for j in (hi + 1, hi + 2) if j < len(prices))
        dn = sum(totals[prices[j]] for j in (lo - 1, lo - 2) if j >= 0)
        if up >= dn and hi < len(prices) - 1:
            step = [j for j in (hi + 1, hi + 2) if j < len(prices)]
            hi = step[-1]
            acc += up
        elif lo > 0:
            step = [j for j in (lo - 1, lo - 2) if j >= 0]
            lo = step[-1]
            acc += dn
        else:
            step = [j for j in (hi + 1, hi + 2) if j < len(prices)]
            hi = step[-1]
            acc += up
    return prices[hi], prices[lo]


def Merge_Segments(tpo_results: list, va_percent: float = 70.0) -> list:
    """Gabungkan banyak segmen (per jam / per menit) menjadi 1 profil.

    Dipakai panel Footprint kanan pada mode drill-down: volume Bear/Bull
    dijumlahkan per level harga sehingga total sama dengan seluruh jendela.
    """
    if not tpo_results:
        return []
    steps = []
    for r in tpo_results:
        pi = r.get("Price_Index", [])
        if len(pi) > 1:
            steps.append(abs(pi[1] - pi[0]))
    step = min(steps) if steps else 1
    lo = min(min(r["Price_Index"]) for r in tpo_results if r.get("Price_Index"))
    hi = max(max(r["Price_Index"]) for r in tpo_results if r.get("Price_Index"))
    prices = list(range(int(lo), int(hi) + int(step), int(step)))
    bull = {p: 0.0 for p in prices}
    bear = {p: 0.0 for p in prices}
    for r in tpo_results:
        for p, b, s_ in zip(r["Price_Index"], r["VP_Values_Bull"], r["VP_Values_Bear"]):
            bull[int(p)] = bull.get(int(p), 0.0) + float(b)
            bear[int(p)] = bear.get(int(p), 0.0) + float(s_)
    total = {p: bull[p] + bear[p] for p in prices}
    poc = max(total, key=total.get) if total else 0
    vah, val = _value_area(prices, total, poc, va_percent)
    return [{
        "Anchor_Time"   : tpo_results[0]["Anchor_Time"],
        "Price_Index"   : prices,
        "VP_Values_Bull": [bull[p] for p in prices],
        "VP_Values_Bear": [bear[p] for p in prices],
        "VP_Values"     : [total[p] for p in prices],
        "VP_Poc"        : float(poc),
        "VP_Vah"        : float(vah),
        "VP_Val"        : float(val),
    }]


def _profile_stats(prices: list, vols: list, va_percent: float = 70.0):
    """POC, VAH, VAL sebuah profil (list harga ascending + list volume)."""
    totals = {p: float(v) for p, v in zip(prices, vols)}
    if not totals or max(totals.values()) <= 0:
        return None, None, None
    poc = max(totals, key=totals.get)
    vah, val = _value_area(list(prices), totals, poc, va_percent)
    return poc, vah, val


def VP_Segment_Figure(target_fig: go.Figure, tpo_results: list, Segment_Minutes: float, col_index: int = 1,
                      lines_only: bool = False, width_frac: float = 0.92, center_lines: bool | None = None,
                      mode: str = "split", source: str = "candle", va_percent: float = 70.0, styles=None,
                      colors: dict | None = None, place=None, leftward: bool = False) -> go.Figure:
    """Volume Profile per segmen / per session.

    mode:
      "total" : Volume Profile biasa (Bull + Bear digabung), 1 histogram + POC/VAH/VAL.
      "split" : Bull dan Bear terpisah. Profil Bull dihitung dari candle hijau, profil
                Bear dari candle merah (source="candle"), masing-masing dengan
                POC / VAH / VAL sendiri + zona Value Area. Bear di separuh kiri
                segmen, Bull di separuh kanan.
      "delta" : Bull - Bear per level harga (hijau ke kanan, merah ke kiri dari garis tengah).
    source: "candle" (volume menurut arah candle) atau "aggressor" (aggTrades).
    place: tata letak berjarak (lihat figures/profile_layout.py).
    leftward: delta semua ke kiri dari sumbu VP (dipakai saat digabung dengan VP).
    lines_only: hanya garis POC/VAH/VAL (+ zona VA untuk split), tanpa histogram.
    """
    fig = target_fig
    seg_ms = float(Segment_Minutes) * 60000.0
    max_w  = seg_ms * float(width_frac)
    ax = lambda: f"x{'' if col_index == 1 else col_index}"
    ay = lambda: f"y{'' if col_index == 1 else col_index}"
    if center_lines is None:
        center_lines = lines_only

    for item in tpo_results:
        prices = item.get("Price_Index", [])
        if not prices:
            continue
        Anchor_Time = pd.to_datetime(item["Anchor_Time"])
        tick = abs(prices[1] - prices[0]) if len(prices) > 1 else 10
        n = len(prices)
        if source == "candle" and item.get("VPC_Bull") is not None:
            bull = list(item.get("VPC_Bull")) or [0.0] * n
            bear = list(item.get("VPC_Bear")) or [0.0] * n
        else:
            bull = list(item.get("VP_Values_Bull", [])) or [0.0] * n
            bear = list(item.get("VP_Values_Bear", [])) or [0.0] * n
        total = [b + s_ for b, s_ in zip(bull, bear)]
        if not total or max(total) <= 0:
            continue
        y = [p - tick / 2 for p in prices]
        src_label = "Candle" if source == "candle" else "Aggressor"
        hover = [
            f"{Anchor_Time:%H:%M} | Harga {p:,.0f} ({src_label})<br>Bull {b:,.2f}<br>Bear {s_:,.2f}<br>Total {b + s_:,.2f}<br>Delta {b - s_:,.2f}"
            for p, b, s_ in zip(prices, bull, bear)
        ]

        base, width_ms = Anchor_Time, max_w
        if place:
            base, width_ms, x_from, x_to = place(Anchor_Time, Segment_Minutes)
        elif center_lines:
            x_from = Anchor_Time - pd.Timedelta(milliseconds=seg_ms * 0.4)
            x_to   = Anchor_Time + pd.Timedelta(milliseconds=seg_ms * 0.4)
        else:
            x_from = Anchor_Time
            x_to   = Anchor_Time + pd.Timedelta(milliseconds=seg_ms)

        def hline(level, x0, x1, color, dash="solid", width=1, kind=None, keep=False):
            if level is None:
                return
            fig.add_shape(type="line", xref=ax(), yref=ay(), x0=x0, x1=x1, y0=level, y1=level,
                          line=line_style(styles, kind, color, width, dash, keep))

        def va_zone(vah, val, x0, x1, color):
            if vah is None or val is None:
                return
            fig.add_shape(type="rect", xref=ax(), yref=ay(), x0=x0, x1=x1,
                          y0=val - tick, y1=vah, fillcolor=color, line=dict(width=0), layer="below")

        # ---------------------------------------------------------------- split
        if mode == "split":
            half_ms = width_ms * 0.46
            sides = (
                ("Bear", bear, base,
                 "rgba(229,57,53,0.50)", "rgba(239,83,80,0.95)", "rgba(239,83,80,0.65)", "rgba(229,57,53,0.10)"),
                ("Bull", bull, base + pd.Timedelta(milliseconds=width_ms * 0.5),
                 "rgba(38,166,154,0.50)", "rgba(38,166,154,0.95)", "rgba(38,166,154,0.65)", "rgba(38,166,154,0.10)"),
            )
            if colors:
                sides = tuple((nm, v, t, *(_hex_rgba(colors[nm.lower()], a) for a in (0.50, 0.95, 0.65, 0.10)))
                              for nm, v, t, *_ in sides)
            for name, vols, base_t, bar_c, poc_c, va_c, zone_c in sides:
                poc, vah, val = _profile_stats(prices, vols, va_percent)
                if poc is None:
                    continue
                if lines_only:
                    z0, z1 = x_from, x_to
                else:
                    z0, z1 = base_t, base_t + pd.Timedelta(milliseconds=half_ms)
                va_zone(vah, val, z0, z1, zone_c)
                if not lines_only:
                    peak = max(vols)
                    k = half_ms / peak if peak > 0 else 0
                    fig.add_trace(go.Bar(
                        name=f"VP {name}", orientation="h", y=y, x=[v * k for v in vols], base=[base_t] * n,
                        width=tick * 0.95, showlegend=False, hovertext=hover, hoverinfo="text",
                        marker=dict(color=[
                            "rgba(242,255,56,0.60)" if p == poc else bar_c for p in prices]),
                    ), row=1, col=col_index)
                hline(poc - tick / 2, z0, z1, poc_c, "solid", 1.4, "POC", True)
                hline(vah,            z0, z1, va_c, "dot", 1, "VAH", True)
                hline(val - tick,     z0, z1, va_c, "dot", 1, "VAL", True)
            continue

        # ---------------------------------------------------------------- delta
        if mode == "delta" and not lines_only:
            deltas = [b - s_ for b, s_ in zip(bull, bear)]
            dmax   = max(abs(d) for d in deltas) or 1.0
            half_w = width_ms if leftward else width_ms / 2.0
            center = base + pd.Timedelta(milliseconds=half_w)
            poc_d  = prices[max(range(n), key=lambda i: abs(deltas[i]))]
            up_c   = _hex_rgba(colors["bull"], 0.60) if colors else "rgba(38,166,154,0.60)"
            down_c = _hex_rgba(colors["bear"], 0.60) if colors else "rgba(229,57,53,0.60)"
            fig.add_trace(go.Bar(
                name="VP Delta", orientation="h", y=y,
                x=[(-abs(d) if leftward else d) / dmax * half_w for d in deltas], base=[center] * n,
                width=tick * 0.95, showlegend=False, hovertext=hover, hoverinfo="text",
                marker=dict(color=[
                    "rgba(242,255,56,0.60)" if p == poc_d and not leftward else (up_c if d >= 0 else down_c)
                    for p, d in zip(prices, deltas)]),
            ), row=1, col=col_index)
            fig.add_shape(type="line", xref=ax(), yref=ay(), x0=center, x1=center,
                          y0=min(prices) - tick / 2, y1=max(prices) + tick / 2,
                          line=dict(color="rgba(255,255,255,0.35)", width=1))
            continue

        # ---------------------------------------------------------------- total (biasa)
        if source == "aggressor" and item.get("VP_Poc"):
            poc, vah, val = item.get("VP_Poc"), item.get("VP_Vah"), item.get("VP_Val")
        else:
            poc, vah, val = _profile_stats(prices, total, va_percent)
        if not lines_only:
            k = width_ms / max(total)
            fig.add_trace(go.Bar(
                name="VP", orientation="h", y=y, x=[t * k for t in total], base=[base] * n,
                width=tick * 0.95, showlegend=False, hovertext=hover, hoverinfo="text",
                marker=dict(color=[
                    "rgba(242,255,56,0.60)" if p == poc
                    else ("rgba(46,139,87,0.45)" if (val is not None and val <= p <= vah) else "rgba(120,130,160,0.35)")
                    for p in prices]),
            ), row=1, col=col_index)
        hline(vah,                              x_from, x_to, "rgba(224,137,237,0.7)", "dot", 1, "VAH")
        hline(None if val is None else val - tick, x_from, x_to, "rgba(150,237,137,0.7)", "dot", 1, "VAL")
        hline(None if poc is None else poc - tick / 2, x_from, x_to, "rgba(242,255,56,0.9)", "solid", 1, "POC")

    fig.update_layout(barmode="overlay")
    return fig


def Subplot_Session_Figure(target_fig: go.Figure, item: dict, anchor, col_index: int = 2, first_slot: int = 0,
                           show_tpo: bool = False, show_vp: bool = False, show_delta: bool = False,
                           source: str = "candle", va_percent: float = 70.0, styles=None, label: str = "",
                           delta_colors: dict | None = None, boxes: bool = False) -> go.Figure:
    """Ringkasan session di subplot kanan (kesimpulan chart).

    Tiga panel mandiri, masing-masing mengisi satu slot lebar 2 ms (sama dengan
    lebar footprint) dan disusun ke kanan mulai dari slot `first_slot`:
      VP     : histogram volume total + garis POC / VAH / VAL
      TPO    : histogram TPO + angka per level + garis POC / VAH / VAL
      Delta  : delta (Bull - Bear) per level, hijau ke kanan, merah ke kiri
    """
    fig = target_fig
    prices = item.get("Price_Index", [])
    if not prices:
        return fig
    n = len(prices)
    tick = abs(prices[1] - prices[0]) if n > 1 else 10
    anchor = pd.to_datetime(anchor)
    slot_ms, pad_ms = 2.0, 0.08
    xr = f"x{'' if col_index == 1 else col_index}"
    yr = f"y{'' if col_index == 1 else col_index}"
    y = [p - tick / 2 for p in prices]
    k = first_slot

    def slot_start():
        return anchor + pd.Timedelta(milliseconds=-1.0 + k * slot_ms + pad_ms)

    def hline(level, x0, x1, color, dash="solid", width=1, kind=None):
        if level is None:
            return
        fig.add_shape(type="line", xref=xr, yref=yr, x0=x0, x1=x1, y0=level, y1=level,
                      line=line_style(styles, kind, color, width, dash))

    def title(x0, text):
        fig.add_annotation(x=x0, y=0.995, xref=xr, yref=f"{yr} domain", text=text, showarrow=False,
                           xanchor="left", yanchor="top", font=dict(size=9, color="rgba(200,200,200,0.8)"))

    usable = slot_ms - 2 * pad_ms

    if show_vp or show_delta:
        if source == "candle" and item.get("VPC_Bull") is not None:
            bull = list(item.get("VPC_Bull")) or [0.0] * n
            bear = list(item.get("VPC_Bear")) or [0.0] * n
        else:
            bull = list(item.get("VP_Values_Bull", [])) or [0.0] * n
            bear = list(item.get("VP_Values_Bear", [])) or [0.0] * n
    if show_vp:
        total = [b + s_ for b, s_ in zip(bull, bear)]
        if total and max(total) > 0:
            x0 = slot_start()
            x1 = x0 + pd.Timedelta(milliseconds=usable)
            poc, vah, val = _profile_stats(prices, total, va_percent)
            kscale = usable / max(total)
            colors = ["rgba(242,255,56,0.65)" if p == poc else
                      ("rgba(46,139,87,0.45)" if (val is not None and val <= p <= vah) else "rgba(120,130,160,0.35)")
                      for p in prices]
            fig.add_trace(go.Bar(
                name="Session VP", orientation="h", y=y, x=[t * kscale for t in total], base=[x0] * n,
                width=tick * 0.95, marker=dict(color=colors), showlegend=False,
                hovertext=[f"VP {p:,.0f}<br>Total {t:,.2f}<br>Bull {b:,.2f} | Bear {s_:,.2f}"
                           for p, t, b, s_ in zip(prices, total, bull, bear)], hoverinfo="text",
            ), row=1, col=col_index)
            hline(poc - tick / 2, x0, x1, "rgba(242,255,56,0.95)", "solid", 1, "POC")
            hline(vah, x0, x1, "rgba(224,137,237,0.8)", "dot", 1, "VAH")
            hline(val - tick, x0, x1, "rgba(150,237,137,0.8)", "dot", 1, "VAL")
            title(x0, f"{label} VP".strip())
        k += 1
    if show_tpo:
        counts = list(item.get("TPO_Values", []))
        if counts and max(counts) > 0:
            x0 = slot_start()
            x1 = x0 + pd.Timedelta(milliseconds=usable)
            poc, vah, val = item.get("TPO_Poc"), item.get("TPO_Vah"), item.get("TPO_Val")
            kscale = usable / max(counts)
            colors = ["rgba(255,255,255,0.55)" if p == poc else
                      ("rgba(46,139,87,0.45)" if (val is not None and vah is not None and val <= p <= vah) else "rgba(120,130,160,0.35)")
                      for p in prices]
            hover = [f"TPO {p:,.0f}: {c}" for p, c in zip(prices, counts)]
            if boxes:       # satu kotak per periode TPO
                unit = pd.Timedelta(milliseconds=kscale)
                cells = [(yy, x0 + unit * (i + 0.1), color, text)
                         for yy, c, color, text in zip(y, counts, colors, hover) for i in range(int(c))]
                fig.add_trace(go.Bar(
                    name="Session TPO", orientation="h", y=[c[0] for c in cells], x=[kscale * 0.8] * len(cells),
                    base=[c[1] for c in cells], width=tick * 0.8, marker=dict(color=[c[2] for c in cells]),
                    showlegend=False, hovertext=[c[3] for c in cells], hoverinfo="text",
                ), row=1, col=col_index)
            else:
                fig.add_trace(go.Bar(
                    name="Session TPO", orientation="h", y=y, x=[c * kscale for c in counts], base=[x0] * n,
                    width=tick * 0.95, marker=dict(color=colors), showlegend=False,
                    hovertext=hover, hoverinfo="text",
                ), row=1, col=col_index)
            # Angka TPO per level: bar transparan selebar slot agar ukuran teks mengikuti tinggi baris
            fig.add_trace(go.Bar(
                name="Session TPO angka", orientation="h", y=y, x=[usable] * n, base=[x0] * n,
                width=tick * 0.95, marker=dict(color="rgba(0,0,0,0)", line=dict(width=0)), showlegend=False,
                text=[str(int(c)) if c else "" for c in counts], textposition="inside", insidetextanchor="start",
                textangle=0, textfont=dict(size=11, color=["#000000" if p == poc else "#ffffff" for p in prices]),
                hoverinfo="skip",
            ), row=1, col=col_index)
            hline(None if poc is None else poc - tick / 2, x0 + pd.Timedelta(milliseconds=usable * 0.2), x1, "rgba(255,255,255,0.9)", "solid", 1, "POC")
            hline(vah, x0, x1, "rgba(224,137,237,0.8)", "dot", 1, "VAH")
            hline(None if val is None else val - tick, x0, x1, "rgba(150,237,137,0.8)", "dot", 1, "VAL")
            title(x0, f"{label} TPO".strip())
        k += 1

    if show_delta:
        deltas = [b - s_ for b, s_ in zip(bull, bear)]
        dmax = max((abs(d) for d in deltas), default=0.0)
        if dmax > 0:
            x0 = slot_start()
            center = x0 + pd.Timedelta(milliseconds=usable / 2.0)
            kscale = (usable / 2.0) / dmax
            fig.add_trace(go.Bar(
                name="Session Delta", orientation="h", y=y, x=[d * kscale for d in deltas], base=[center] * n,
                width=tick * 0.95, showlegend=False,
                marker=dict(color=[(_hex_rgba(delta_colors["bull"], 0.7) if delta_colors else "rgba(38,166,154,0.7)") if d >= 0
                                   else (_hex_rgba(delta_colors["bear"], 0.7) if delta_colors else "rgba(229,57,53,0.7)") for d in deltas]),
                hovertext=[f"Delta {p:,.0f}: {d:,.2f}" for p, d in zip(prices, deltas)], hoverinfo="text",
            ), row=1, col=col_index)
            fig.add_shape(type="line", xref=xr, yref=yr, x0=center, x1=center,
                          y0=min(prices) - tick / 2, y1=max(prices) + tick / 2,
                          line=dict(color="rgba(255,255,255,0.35)", width=1))
            title(x0, f"{label} Delta {sum(deltas):,.0f}".strip())
        k += 1
    fig.update_layout(barmode="overlay")
    return fig


def Footprint_Figure(target_fig: go.Figure, tpo_results: list, Hours_Segment: int = 24, col_index: int = 2,
                     imbalance_ratio: float | None = None, style: str = "static", candles=None,
                     colors: dict | None = None, text_size: int = 11, candle_style: dict = None) -> go.Figure:
    
    fig = target_fig
    
    # 💡 KUNCI ARSITEKTUR 1: Lebar Horizontal dibuat FIX (Konstan)
    # Anda bisa menyesuaikan angka 15/100 ini agar kotaknya lebih gemuk atau kurus
    FIXED_BLOCK_WIDTH_MS = 1 if len(tpo_results) == 1 else  Hours_Segment * (15/100) * 60 * 60000 
    
    # Fungsi bantuan untuk menyingkat angka (Contoh: 1450 -> 1.45 K)
    def format_vol(v):
        if v == 0: return "0"
        if v >= 1000: return f"{v/1000:.2f} K"
        return str(int(v))

    # Mode dinamis: sisi Bear dan Bull dipisah, candle digambar di celah tengah
    # (seperti TradingView). Total lebar tiap sisi tetap, jadi tidak menabrak segmen lain.
    gap_ms = FIXED_BLOCK_WIDTH_MS * 0.16 if style == "dynamic" else 0.0
    side_ms = FIXED_BLOCK_WIDTH_MS - gap_ms
    gap_td = pd.Timedelta(milliseconds=gap_ms)
    # Warna: None = bawaan
    def _rgb(hex_color, default):
        return ", ".join(_hex_rgba(hex_color, 1)[5:-1].split(",")[:3]) if hex_color else default
    colors   = colors or {}
    bear_rgb = _rgb(colors.get("bear"), "229, 57, 53")
    bull_rgb = _rgb(colors.get("bull"), "38, 166, 154")
    poc_static  = f"rgba({_rgb(colors.get('poc'), '242, 255, 56')}, 0.8)"
    poc_dynamic = f"rgba({_rgb(colors.get('poc'), '255, 255, 255')}, 0.92)"
    ohlc = {}
    if style == "dynamic" and candles is not None and len(candles) > 0:
        for t, o, h, lo, c in zip(pd.to_datetime(candles["datetime"]), candles["open"], candles["high"],
                                  candles["low"], candles["close"]):
            ohlc[t] = (o, h, lo, c)
    candle_shapes = []

    if tpo_results:
        for i, item in enumerate(tpo_results):
            
            Anchor_Time = pd.to_datetime(item.get("Anchor_Time", item.get("anchor_time"))) 
            prices      = item.get("Price_Index", item.get("profile_index", []))
            
            if not prices:
                continue
                
            if len(prices) > 1:
                tick_size = abs(prices[1] - prices[0])
            else:
                tick_size = 10
                
            bull_vols = item.get("VP_Values_Bull", item.get("bullish_volume", []))
            bear_vols = item.get("VP_Values_Bear", item.get("bearish_volume", []))
            
            if not bull_vols: bull_vols = [0.0] * len(prices)
            if not bear_vols: bear_vols = [0.0] * len(prices)

            deltas = [b - s for b, s in zip(bull_vols, bear_vols)]
            vp_poc = item.get("VP_Poc", item.get("poc", 0.0))
            
            # 💡 KUNCI ARSITEKTUR 2: HEATMAP LOGIC
            # Cari volume tertinggi untuk menentukan 100% Solid Color
            max_vol = max(max(bull_vols) if bull_vols else 0, max(bear_vols) if bear_vols else 0)
            if max_vol == 0: max_vol = 1 # Hindari division by zero
            
            bear_colors = []
            bull_colors = []
            text_colors = []
            
            for p, b, s in zip(prices, bull_vols, bear_vols):
                if p == vp_poc:
                    # Baris POC dicat Abu-abu/Putih seperti referensi gambar Anda
                    bear_colors.append(poc_static)
                    bull_colors.append(poc_static)
                    text_colors.append('black')
                else:
                    # Hitung Opacity (Semakin besar volume, Alpha semakin mendekati 1.0)
                    # Base alpha 0.15 agar kotak yang volumenya 0 tetap terlihat kotaknya
                    bear_alpha = 0.15 + (0.85 * (s / max_vol))
                    bull_alpha = 0.15 + (0.85 * (b / max_vol))
                    
                    bear_colors.append(f'rgba({bear_rgb}, {bear_alpha:.2f})')   # Merah (Bid)
                    bull_colors.append(f'rgba({bull_rgb}, {bull_alpha:.2f})')  # Hijau (Ask)
                    text_colors.append('white')
            
            # Array lebar fix untuk semua kotak
            fixed_widths = [FIXED_BLOCK_WIDTH_MS] * len(prices)
            
            # Sayap Buy mulai dari tengah ke kanan, Sayap Sell ditarik mundur dari tengah ke kiri
            buy_bases  = [Anchor_Time] * len(prices) 
            sell_bases = [Anchor_Time - pd.Timedelta(milliseconds=FIXED_BLOCK_WIDTH_MS)] * len(prices)
            
            y_shifted = [p - (tick_size/2) for p in prices]
            
            hover_texts = [
                f"Price: {p:,.1f}<br>Bull Vol: {b:,.2f}<br>Bear Vol: {s:,.2f}<br>Delta: {d:,.2f}" 
                for p, b, s, d in zip(prices, bull_vols, bear_vols, deltas)
            ]
            
            
            
            # Angka sel yang imbalance (diagonal) diberi bintang; imbalance_ratio None = tanpa tanda
            bear_flags, bull_flags = (diagonal_imbalance(bear_vols, bull_vols, imbalance_ratio) if imbalance_ratio
                                      else ([False] * len(prices), [False] * len(prices)))
            bear_text = [f"{format_vol(v)} ★" if f else format_vol(v) for v, f in zip(bear_vols, bear_flags)]
            bull_text = [f"{format_vol(v)} ★" if f else format_vol(v) for v, f in zip(bull_vols, bull_flags)]

            # Mode dinamis (gaya TradingView): lebar kotak mengikuti volume, POC putih 100%.
            # Angka ditaruh di bar transparan selebar sel agar tetap terbaca walau kotaknya tipis.
            if style == "dynamic":
                totals = [b + s for b, s in zip(bull_vols, bear_vols)]
                poc_px = vp_poc if vp_poc in prices else prices[totals.index(max(totals))]
                for name, vols, color, sign, anchor_text in (
                        ("Bear", bear_vols, bear_rgb, -1, "end"),
                        ("Bull", bull_vols, bull_rgb, 1, "start")):
                    share  = [1.0 if p == poc_px else v / max_vol for p, v in zip(prices, vols)]
                    widths = [side_ms * r for r in share]
                    bases  = ([Anchor_Time - gap_td - pd.Timedelta(milliseconds=w) for w in widths] if sign < 0
                              else [Anchor_Time + gap_td] * len(prices))
                    fig.add_trace(go.Bar(
                        name=f"{name} Volume Block", y=y_shifted, x=widths, base=bases, orientation='h',
                        width=tick_size * 0.95, showlegend=False, hovertext=hover_texts, hoverinfo="text",
                        marker=dict(color=[poc_dynamic if p == poc_px else f'rgba({color}, {0.25 + 0.65 * r:.2f})'
                                           for p, r in zip(prices, share)], line=dict(width=0)),
                    ), row=1, col=col_index)
                    fig.add_trace(go.Bar(
                        name=f"{name} Volume angka", y=y_shifted, x=[side_ms] * len(prices),
                        base=[Anchor_Time - gap_td - pd.Timedelta(milliseconds=side_ms) if sign < 0
                              else Anchor_Time + gap_td] * len(prices),
                        orientation='h', width=tick_size * 0.95,
                        marker=dict(color="rgba(0,0,0,0)", line=dict(width=0)), showlegend=False, hoverinfo="skip",
                        text=bear_text if sign < 0 else bull_text, textposition='inside', insidetextanchor=anchor_text,
                        textangle=0, textfont=dict(size=text_size, color=["#000000" if p == poc_px else "#ffffff" for p in prices]),
                    ), row=1, col=col_index)

            if style != "dynamic":
                # =======================================================
                # TRACE 1: SAYAP BEAR (MERAH) - STATIS KIRI
                # =======================================================
                fig.add_trace(go.Bar(
                    name='Bear Volume Block',
                    y=y_shifted,
                    x=fixed_widths,      
                    base=sell_bases,    
                    orientation='h',
                    width=tick_size * 0.95, # 0.95 agar jarak vertikal antar kotak sangat tipis
                
                    marker_color=bear_colors, # Menggunakan list warna Heatmap
                    marker_line_width=1,
                    marker_line_color='rgba(0, 0, 0, 0.5)', # Border hitam transparan khas Footprint
                
                    text=bear_text, 
                    textposition='inside',
                    insidetextanchor='middle', # 💡 Posisikan teks persis di TENGAH kotak
                    textfont=dict(color=text_colors, size=text_size),
                
                    hovertext=hover_texts,
                    hoverinfo="text",
                    showlegend=False
                ), row=1, col=col_index)

                # =======================================================
                # TRACE 2: SAYAP BULL (HIJAU) - STATIS KANAN
                # =======================================================
                fig.add_trace(go.Bar(
                    name='Bull Volume Block',
                    y=y_shifted,
                    x=fixed_widths,       
                    base=buy_bases,     
                    orientation='h',
                    width=tick_size * 0.95, 
                
                    marker_color=bull_colors, # Menggunakan list warna Heatmap
                    marker_line_width=1,
                    marker_line_color='rgba(0, 0, 0, 0.5)', 
                
                    text=bull_text, 
                    textposition='inside',
                    insidetextanchor='middle', # 💡 Posisikan teks persis di TENGAH kotak
                    textfont=dict(color= text_colors, size=text_size),
                
                    hovertext=hover_texts,
                    hoverinfo="text",
                    showlegend=False
                ), row=1, col=col_index)

            if Anchor_Time in ohlc:
                o, h, lo, c = ohlc[Anchor_Time]
                color = (colors.get("bull") or "#26a69a") if c >= o else (colors.get("bear") or "#ef5350")
                half = gap_td * 0.65
                ref = dict(xref=f"x{'' if col_index == 1 else col_index}", yref=f"y{'' if col_index == 1 else col_index}")
                if candle_style:
                    candle_shapes += footprint_candle_shapes(Anchor_Time, half, o, h, lo, c, candle_style, ref)
                    continue
                candle_shapes.append(dict(type="line", name="fp_candle", x0=Anchor_Time, x1=Anchor_Time, y0=lo, y1=h,
                                          line=dict(color=color, width=1), **ref))
                candle_shapes.append(dict(type="rect", name="fp_candle", x0=Anchor_Time - half, x1=Anchor_Time + half,
                                          y0=min(o, c), y1=max(o, c), fillcolor=color,
                                          line=dict(color=color, width=1), **ref))

            # =======================================================
            # TRACE 3: GARIS PEMBATAS TENGAH (ANCHOR)
            # # =======================================================
            # fig.add_shape(
            #     type="line", xref=f"x{col_index}", yref=f"y{col_index}",
            #     x0=Anchor_Time, x1=Anchor_Time, 
            #     y0=min(prices) - tick_size, y1=max(prices) + tick_size, 
            #     line=dict(color="rgba(255, 255, 255, 0.6)", width=1, dash="dot")
            # )

    if candle_shapes:
        for shape in candle_shapes:
            fig.add_shape(**shape)
        # candlestick asli disembunyikan (hover/klik tetap jalan) agar tidak menutupi footprint
        fig.update_traces(opacity=0, selector=dict(type="candlestick", name="Resample" if col_index == 1 else "1D"))
    fig.update_layout(barmode='overlay')
    return fig




def Footprint_Figure_Dynamic(target_fig: go.Figure, tpo_results: list, Hours_Segment: int = 24, col_index: int = 2) -> go.Figure:
    
    fig = target_fig
    loop_int = Hours_Segment
    
    # KUNCI ARSITEKTUR: Lebar sayap maksimal 30% dari total sesi agar tidak saling menabrak
    MAX_SIDE_WIDTH_MS = 1 if len(tpo_results) == 1 else loop_int * (30/100) * 60 * 60000 
    
    if tpo_results:
        for item in tpo_results:
            
            # Ambil data utama dengan fallback name
            Anchor_Time = pd.to_datetime(item.get("Anchor_Time", item.get("anchor_time"))) 
            prices      = item.get("Price_Index", item.get("profile_index", []))
            
            if not prices:
                continue
                
            if len(prices) > 1:
                tick_size = abs(prices[1] - prices[0])
            else:
                tick_size = 10
                
            # =========================================================
            # 💡 PERBAIKAN: Ambil langsung sebagai List!
            # Menggunakan .get() berantai untuk fleksibilitas nama Key di Segmented_TPO
            # =========================================================
            bull_vols = item.get("VP_Values_Bull", item.get("bullish_volume", []))
            bear_vols = item.get("VP_Values_Bear", item.get("bearish_volume", []))
            
            # Safety check jika data kosong
            if not bull_vols: bull_vols = [0.0] * len(prices)
            if not bear_vols: bear_vols = [0.0] * len(prices)

            # Hitung Delta secara dinamis
            deltas = [b - s for b, s in zip(bull_vols, bear_vols)]
            
            # Cari volume absolut terbesar sebagai patokan 100% lebar balok sayap
            max_vol = max(max(bull_vols) if bull_vols else 0, max(bear_vols) if bear_vols else 0)
            ms_per_unit = MAX_SIDE_WIDTH_MS / max_vol if max_vol > 0 else 60000
            
            # 1. Kalkulasi Sayap Kanan (BULL) -> Hijau
            buy_widths = [v * ms_per_unit for v in bull_vols]
            buy_bases  = [Anchor_Time] * len(prices) # Mulai dari tengah, tembak ke kanan
            
            # 2. Kalkulasi Sayap Kiri (BEAR) -> Merah
            sell_widths = [v * ms_per_unit for v in bear_vols]
            # Titik mulai ditarik mundur (dikurangi) sepanjang sell_widths, tembak ke tengah
            sell_bases  = [Anchor_Time - pd.Timedelta(milliseconds=w) for w in sell_widths] 
            
            # Atur posisi harga tepat di tengah tinggi balok
            y_shifted = [p - (tick_size/2) for p in prices]
            
            # Teks interaktif untuk Hover
            hover_texts = [
                f"Price: {p:,.1f}<br>Bull Vol: {b:,.2f}<br>Bear Vol: {s:,.2f}<br>Delta: {d:,.2f}" 
                for p, b, s, d in zip(prices, bull_vols, bear_vols, deltas)
            ]
            
            # =======================================================
            # TRACE 1: SAYAP BEAR (MERAH KE KIRI)
            # =======================================================
            fig.add_trace(go.Bar(
                name='Bear Volume',
                y=y_shifted,
                x=sell_widths,      
                base=sell_bases,    
                orientation='h',
                width=tick_size * 0.9, # Beri sedikit celah antar baris harga
                
                marker_color='rgba(239, 83, 80, 0.4)', 
                marker_line_width=1,
                marker_line_color='rgba(239, 83, 80, 0.8)',
                
                text=[f"{s:,.0f} " if s > 0 else "" for s in bear_vols], 
                textposition='inside',
                insidetextanchor='end', # Teks merapat ke sisi Anchor Time
                textfont=dict(color="white", size=10),
                
                hovertext=hover_texts,
                hoverinfo="text",
                showlegend=False
            ), row=1, col=col_index)

            # =======================================================
            # TRACE 2: SAYAP BULL (HIJAU KE KANAN)
            # =======================================================
            fig.add_trace(go.Bar(
                name='Bull Volume',
                y=y_shifted,
                x=buy_widths,       
                base=buy_bases,     
                orientation='h',
                width=tick_size * 0.9, 
                
                marker_color='rgba(38, 166, 154, 0.4)', 
                marker_line_width=1,
                marker_line_color='rgba(38, 166, 154, 0.8)',
                
                text=[f" {b:,.0f}" if b > 0 else "" for b in bull_vols], 
                textposition='inside',
                insidetextanchor='start', # Teks merapat ke sisi Anchor Time
                textfont=dict(color="white", size=10),
                
                hovertext=hover_texts,
                hoverinfo="text",
                showlegend=False
            ), row=1, col=col_index)

            # =======================================================
            # TRACE 3: GARIS PEMBATAS TENGAH & POC VOLUME
            # =======================================================
            # Garis putus-putus pembatas Anchor
            # fig.add_shape(
            #     type="line", xref=f"x{col_index}", yref=f"y{col_index}",
            #     x0=Anchor_Time, x1=Anchor_Time, 
            #     y0=min(prices) - tick_size, y1=max(prices) + tick_size, 
            #     line=dict(color="rgba(255, 255, 255, 0.5)", width=1, dash="dot")
            # )
            
            # Tambahkan Garis POC Volume (Putih tebal) menembus sayap
            vp_poc = item.get("vp_poc", item.get("poc", 0.0))
            max_width_line_shape = Anchor_Time + pd.Timedelta(milliseconds=MAX_SIDE_WIDTH_MS)
            min_width_line_shape = Anchor_Time - pd.Timedelta(milliseconds=MAX_SIDE_WIDTH_MS)
            
            print("vp_poc", vp_poc)
            
            if vp_poc > 0:
                fig.add_shape(
                    type="line", xref=f"x{col_index}", yref=f"y{col_index}", 
                    x0=min_width_line_shape, x1=max_width_line_shape, 
                    y0=vp_poc - (tick_size/2), y1=vp_poc - (tick_size/2), 
                    line=dict(color="rgba(255, 255, 255, 0.8)", width=2)
                )

    fig.update_layout(barmode='overlay')
    return fig

# pakai belakangan 
def generate_tpo_heatmap_trace(tpo_results: list, symbol:str, ticks_per_row:int)-> go.Figure:
    """
    Mengubah array tpo_results menjadi trace go.Heatmap.
    """
    
    row_size = int(get_row_size(symbol, ticks_per_row))
    
    
    if not tpo_results:
        return None
    
    

    # 1. Kumpulkan semua titik Waktu (Sumbu X)
    x_times = [item['Anchor_Time'] for item in tpo_results]

    # 2. Cari Harga Terendah dan Tertinggi dari SELURUH layar
    all_prices = []
    for item in tpo_results:
        all_prices.extend(item['Price_Index'])
        
    # print("all_prices", all_prices)
        
    if not all_prices:
        return None

    min_price = min(all_prices)
    max_price = max(all_prices)

    # 3. Buat Sumbu Y yang kontinu (Tanpa ada harga yang bolong)
    # np.arange butuh batas atas dilebihkan sedikit agar harga tertinggi ikut masuk
    y_prices = np.arange(min_price, max_price + row_size, row_size)

    # 4. Siapkan Matriks Z (TPO Count / Volume Density)
    # Bentuk matriks: [jumlah_baris_harga, jumlah_kolom_waktu], isi dengan 0
    z_matrix = np.zeros((len(y_prices), len(x_times)))

    # Dictionary untuk pencarian index super cepat (The Quant Way)
    price_to_index = {price: i for i, price in enumerate(y_prices)}

    # 5. Isi Matriks Z dengan nilai TPO dari masing-masing sesi
    for x_idx, item in enumerate(tpo_results):
        prices = item['Price_Index']
        values = item['TPO_Values']

        for p, v in zip(prices, values):
            if p in price_to_index:
                y_idx = price_to_index[p]
                z_matrix[y_idx][x_idx] = v

    # 6. Bersihkan angka 0 menjadi None agar transparan di chart (Opsional tapi direkomendasikan)
    # Jika bernilai 0, Plotly tidak akan mewarnainya (tembus pandang ke background)
    z_matrix = np.where(z_matrix == 0, np.nan, z_matrix)

    # print("z_matrix", z_matrix)
    # 7. Rakit trace Heatmap
    # fig_ori_copy.add_traces(go.Heatmap(
    #     x=x_times,
    #     y=y_prices,
    #     z=z_matrix,
    #     # Pilihan warna khas Quant: 'Blues', 'Viridis', 'Plasma', atau 'Inferno'
    #     colorscale='Blues', 
        
    #     # 💡 SANGAT PENTING UNTUK CHART TRADING:
    #     opacity=0.6,          # Buat transparan agar Candlestick di depannya tetap terlihat
    #     showscale=False,      # Matikan colorbar di samping agar chart tetap bersih
    #     hoverinfo='x+y+z',    # Tooltip rapi saat di-hover
    #     name='Liquidity Map'
    # ))

    return x_times, y_prices, z_matrix

     # x_times, y_prices, z_matrix = generate_tpo_heatmap_trace(tpo_results, "BTCUSDT", TPO_TICKS_PER_ROW)
           
       
        
        # # 2. SHIFTING SUMBU X (Agar Rata Kiri dengan Candlestick)
        # # Kita geser titik pusat Heatmap ke depan sebanyak SETENGAH dari loop_time (misal: +2 Jam)
        # shift_delta = pd.Timedelta(hours=loop_int / 2)
        # x_times_shifted = [pd.to_datetime(x) + shift_delta for x in x_times]
        
        # # 3. Masukkan Heatmap
        # fig.add_traces(go.Heatmap(
        #     x=x_times_shifted,    # Gunakan sumbu X yang sudah digeser!
        #     y=y_prices,
        #     z=z_matrix,
        #     # # colorscale='Blues', 
        #     # colorbar_bgcolor ='rgba(255, 255, 255, 1)',
        #     # colorbar_bordercolor='rgba(255, 255, 255, 1)',
        #     opacity=0.6,          
        #     showscale=False,      
        #     hoverinfo='x+y+z',    
        #     name='Liquidity Map',
        #     # zsmooth=False         # Pastikan ini False agar kotak TPO terlihat tegas
        # ))
      



