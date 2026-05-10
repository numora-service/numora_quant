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
import string
import numpy as np
import plotly.graph_objects as go

from numora_quant._quant_core_calculation._1_data_n_research.features.price_level import (
    calculate_value_area,
    create_price_bins,
    get_row_size,
)


def TPO_Figure(target_fig:go.Figure, tpo_results:list, Hours_Segment:int = 24, col_index:int=1)->go.Figure:
    
    fig                 = target_fig
    loop_int            = Hours_Segment
    MAX_TPO_WIDTH_MS    = ((Hours_Segment * 60) / 48) * 60000 
    # MAX_TPO_WIDTH_MS    = loop_int * (60/100) * 60 * 60000  if len(tpo_results) == 1 else 86400000
    
    

    if tpo_results:
        
        for tpo_item in tpo_results:
            
            Anchor_Time     = pd.to_datetime(tpo_item["Anchor_Time"])
            profile_prices  = tpo_item["Price_Index"]
            
            tpo_counts      = tpo_item["TPO_Values"]
            tpo_positions   = tpo_item["TPO_Positions"]
            
            if len(profile_prices) > 1:
                tick_size = abs(profile_prices[1] - profile_prices[0])
            else:
                tick_size = 10 # Angka aman jika hanya ada 1 baris harga
                
            bar_thickness = tick_size * 1
            
            # Kalkulasi Skala Milidetik (Horizontal)
            max_profile_value = max(tpo_item["TPO_Values"])
            
            
            if max_profile_value > 0:
                ms_per_unit = MAX_TPO_WIDTH_MS * max_profile_value
            else:
                ms_per_unit = 60000
                
            
            
            max_width_time  = Anchor_Time + pd.Timedelta(milliseconds=MAX_TPO_WIDTH_MS * max_profile_value)
            
            vah, val, poc, vp_poc = tpo_item['TPO_Vah'], tpo_item['TPO_Val'], tpo_item['TPO_Poc'], tpo_item['VP_Poc']
            
            # tpo_colors = ['rgba(255, 255, 255, 0.4)' if price == poc else 'rgba(46, 139, 87, 0.4)' if val <= price <= vah else 'rgba(54, 60, 78, 0.4)' for price in profile_prices]
            tpo_colors = [ 'rgba(242, 255, 56, 0.5)' if price == vp_poc else 'rgba(255, 255, 255, 0.5)' if price == poc else 'rgba(46, 139, 87, 0.3)' if val <= price <= vah  else 'rgba(54, 60, 78, 0.3)' for price in profile_prices]
            
            y_shifted = [price - (tick_size/2) for price in profile_prices]
            
            
            # 1. Siapkan array untuk "Balok Lego" kita
            x_widths = [] # Lebar horizontal (konstan 30 menit)
            x_bases  = [] # Titik awal waktu (Anchor)
            y_prices = [] # Posisi harga
            c_colors = [] # Warna
            
            for tpo_count, tpo_position, price_level, color  in zip(tpo_counts, tpo_positions, y_shifted, tpo_colors ):
                
                for i in range(int(tpo_count)):
                    # Titik mulai balok ini
                    # x_pos = Anchor_Time + pd.Timedelta(milliseconds=(MAX_TPO_WIDTH_MS * i)) // Normal Distributed
                    x_pos = pd.to_datetime(tpo_position[i]) # TPO Actual Position
                    
                    x_bases.append(x_pos)
                    y_prices.append(price_level)
                    
                    c_colors.append(color)
                    
                    # if i == 1:
                    #     c_colors.append("white")
                    # else:
                    #     c_colors.append(color)

                    # Lebar balok selalu 30 Menit (1.800.000 ms)
                    x_widths.append(MAX_TPO_WIDTH_MS)

            # 2. Cetak ribuan balok kecil ini dalam SATU Bar Trace
            fig.add_trace(go.Bar(
                    name='TPO Pictogram',
                    orientation='h', # Horizontal
                    
                    x       =   x_widths,      # Panjang setiap kotak ke kanan
                    base    =   x_bases,    # Posisi awal waktu setiap kotak
                    y       =   y_prices,      # Posisi harga
                    
                    # 💡 INI KUNCINYA: Ketebalan kotak di sumbu Y (Harga)
                    # Karena menggunakan go.Bar, dia akan menempel sempurna tanpa celah!
                    width=tick_size, 
                    
                    marker=dict(
                        color=c_colors,
                        # Garis tepi agar baloknya terlihat terpisah seperti Pictogram
                        # line=dict(width=1, color="rgba(0,0,0,0.4)") 
                    ),
                    
                    hoverinfo='skip',
                    showlegend=False,
                ),
                row=1, 
                col=col_index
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
            
            
            
            fig.add_shape(type="line", xref="x1", yref="y1", x0=max_width_time, x1=max_width_line_shape, y0=Line_POC, y1=Line_POC, line=dict(color="rgba(255, 255, 255, 0.7)", width=1,   ))
            fig.add_shape(type="line", xref="x1", yref="y1", x0=Anchor_Time, x1=max_width_line_shape, y0=Line_VAH , y1=Line_VAH , line=dict(color="rgba(224, 137, 237, 0.7)", width=1, dash="dot", ))
            fig.add_shape(type="line", xref="x1", yref="y1", x0=Anchor_Time, x1=max_width_line_shape, y0=Line_VAL , y1=Line_VAL , line=dict(color="rgba(150, 237, 137, 0.7)", width=1, dash="dot", ))
            
            
            
            # DEVELOPING TPO
            df_dev = tpo_item["TPO_Developing"]
            
            if df_dev is not None and not df_dev.empty:
        
                Line_VAH = df_dev['tpo_vah']
                Line_VAL = df_dev['tpo_val'] - tick_size
                Line_POC = df_dev['tpo_poc'] - offset
                Line_Mid = df_dev['tpo_mid']
                
            #     # Line_POC_Width = [2 if poc == poc_val else 1 for poc_val in df_dev['poc']]
                
                fig.add_trace(go.Scatter(
                        x=df_dev['datetime'], 
                        y=Line_Mid,
                        mode='lines',
                        name='Dev. Mid',
                        line=dict(color='rgba(237, 174, 137, 1)', width=1, shape='hv'),
                        hoverinfo='skip',
                        showlegend=False,
                        # xaxis="x2",
                    ),
                    row=1, 
                    col=1
                )
        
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
        
        xaxis=dict(
            type='date',
            showspikes=True, 
            spikemode="across"
        ),
        
        xaxis2=dict(
            type='date',
            # overlaying='x', # Menimpa sumbu X utama
            # matches='x',    # Kunci pergerakan zoom/pan agar selalu sinkron dengan sumbu X utama
            visible=False   # Sembunyikan garis dan angkanya agar tidak tumpang tindih
        )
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




def Footprint_Figure(target_fig: go.Figure, tpo_results: list, Hours_Segment: int = 24, col_index: int = 2) -> go.Figure:
    
    fig = target_fig
    
    # 💡 KUNCI ARSITEKTUR 1: Lebar Horizontal dibuat FIX (Konstan)
    # Anda bisa menyesuaikan angka 15/100 ini agar kotaknya lebih gemuk atau kurus
    FIXED_BLOCK_WIDTH_MS = 1 if len(tpo_results) == 1 else  Hours_Segment * (15/100) * 60 * 60000 
    
    # Fungsi bantuan untuk menyingkat angka (Contoh: 1450 -> 1.45 K)
    def format_vol(v):
        if v == 0: return "0"
        if v >= 1000: return f"{v/1000:.2f} K"
        return str(int(v))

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
                    bear_colors.append('rgba(242, 255, 56, 0.8)')
                    bull_colors.append('rgba(242, 255, 56, 0.8)')
                    text_colors.append('black')
                else:
                    # Hitung Opacity (Semakin besar volume, Alpha semakin mendekati 1.0)
                    # Base alpha 0.15 agar kotak yang volumenya 0 tetap terlihat kotaknya
                    bear_alpha = 0.15 + (0.85 * (s / max_vol))
                    bull_alpha = 0.15 + (0.85 * (b / max_vol))
                    
                    bear_colors.append(f'rgba(229, 57, 53, {bear_alpha:.2f})')   # Merah (Bid)
                    bull_colors.append(f'rgba(38, 166, 154, {bull_alpha:.2f})')  # Hijau (Ask)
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
                
                text=[format_vol(s) for s in bear_vols], 
                textposition='inside',
                insidetextanchor='middle', # 💡 Posisikan teks persis di TENGAH kotak
                textfont=dict(color=text_colors, size=11),
                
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
                
                text=[format_vol(b) for b in bull_vols], 
                textposition='inside',
                insidetextanchor='middle', # 💡 Posisikan teks persis di TENGAH kotak
                textfont=dict(color= text_colors, size=11),
                
                hovertext=hover_texts,
                hoverinfo="text",
                showlegend=False
            ), row=1, col=col_index)

            # =======================================================
            # TRACE 3: GARIS PEMBATAS TENGAH (ANCHOR)
            # # =======================================================
            # fig.add_shape(
            #     type="line", xref=f"x{col_index}", yref=f"y{col_index}",
            #     x0=Anchor_Time, x1=Anchor_Time, 
            #     y0=min(prices) - tick_size, y1=max(prices) + tick_size, 
            #     line=dict(color="rgba(255, 255, 255, 0.6)", width=1, dash="dot")
            # )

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
      



