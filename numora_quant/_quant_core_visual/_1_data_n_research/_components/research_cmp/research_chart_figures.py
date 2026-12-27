import plotly.graph_objects as go
from   plotly.subplots import make_subplots

import pandas as pd

# Tahap 7: numora_resampler dipindah ke pillar1/resampler.py.
# Re-export di sini supaya kode lama tetap bisa `from research_chart_figures
# import numora_resampler` tanpa modifikasi.
from numora_quant._quant_core_calculation._1_data_n_research.resampler import (
    numora_resampler,  # noqa: F401  (re-exported untuk backward-compat)
)
from numora_quant._quant_core_visual._1_data_n_research.figures.candle_style import apply_candle_style, footprint_candle_shapes
from numora_quant._quant_core_visual._1_data_n_research.figures import profile_layout


def Deep_Chart( 
               
        DataFrame_Resample   :pd.DataFrame, 
        DataFrame_Ori        :pd.DataFrame,
        Show_Aggression      :bool=False,
        TPO_Settings         :dict={},

        DataFrame_AggTrades: pd.DataFrame = None # 💡 TAMBAHKAN PARAMETER INI
        
    )-> go.Figure:
    
    
    # ------------------------------
    
    fig = go.Figure()
    
    df_1D, df_ori    = numora_resampler(DataFrame_Ori , "24h", "8h", True)
    
    # Tentative Delta
    df_1D['buy_vol']        = df_1D['taker_buy_base_asset_volume']
    df_1D['sell_vol']       = df_1D['volume'] - df_1D['buy_vol']
    df_1D['delta']          = df_1D['buy_vol'] - df_1D['sell_vol']
    
    custom_hover_1D = [
        f"Vol: {row['volume']:,.0f}<br>Delta: {row['delta']:,.0f}" 
        for _, row in df_1D.iterrows()
    ]
    # Tentative Delta
    
    
    
    # Pengaturan tampilan (semua default = perilaku lama)
    show_subplot = bool(TPO_Settings.get("Show_Subplot", True))

    show_cvd = bool(TPO_Settings.get("Show_CVD", False))
    n_cols   = 2 if show_subplot else 1
    # Panel ringkasan session di subplot kanan (masing-masing mandiri)
    sub_tpo   = show_subplot and bool(TPO_Settings.get("Sub_TPO", False))
    sub_vp    = show_subplot and bool(TPO_Settings.get("Sub_VP", False))
    sub_delta = show_subplot and bool(TPO_Settings.get("Sub_Delta", False))
    sub_fp    = show_subplot and bool(TPO_Settings.get("Sub_Footprint", True))
    # Subplot per jam: tiap jam terpilih mendapat grup panel sendiri (footprint tetap satu)
    sub_groups = max(1, int(TPO_Settings.get("Sub_Groups", 1) or 1)) if TPO_Settings.get("Sub_Separate") else 1
    n_slots   = max(1, (int(sub_tpo) + int(sub_vp) + int(sub_delta)) * sub_groups + int(sub_fp))
    right_w   = min(0.2 + 0.07 * (n_slots - 1), 0.45)

    fig = make_subplots(
        rows=(2 if show_cvd else 1), cols=n_cols,
        column_widths       =   ([1.0 - right_w, right_w] if show_subplot else [1.0]),
        row_heights         =   ([0.74, 0.26] if show_cvd else None),
        specs               =   ([[{}, {}], [{}, None]] if (show_cvd and show_subplot)
                                 else ([[{}], [{}]] if show_cvd else None)),
        vertical_spacing    =   0.04,
        
        horizontal_spacing  =   0.04, # Jarak antar chart diperlebar
        shared_yaxes        =   True,       # Sangat penting agar skala harga kiri-kanan independen
        shared_xaxes        =   True,
    )
    
    if show_subplot:
        fig.add_trace(go.Candlestick(
                x       = df_1D['datetime'], 
                name    = "1D",
                open    = df_1D['open'],   high    = df_1D['high'],   
                low     = df_1D['low'],    close   = df_1D['close'],
                text    = custom_hover_1D ,
                hoverinfo = "x+y+text",
                # xperiod = 86400000
            ), 
                      
            row=1, 
            col=2
        )
    
    fig.add_trace(go.Candlestick(
        x       = DataFrame_Resample['datetime'], 
        name    = "Resample",
        open    = DataFrame_Resample['open'],   high    = DataFrame_Resample['high'],   
        low     = DataFrame_Resample['low'],    close   = DataFrame_Resample['close'],
        ), 
                  
        row=1, 
        col=1
    )
    
    
   
    
    fig = Show_Opening_Price(fig, DataFrame_Resample['open'][0])
    
    
    
    fig.update_xaxes(
        showticklabels=True,  # 💡 PAKSA MUNCULKAN TULISAN TANGGAL/JAM
        matches=None,         # 💡 PASTIKAN ZOOM/PAN KIRI & KANAN TERPISAH
        rangeslider_visible=False
    )
    
    fig.update_yaxes(side="right", tickformat=",.1f")

    
    # TEMPLATING
    fig = numora_template_style_candleStick_trace(fig)
    fig = numora_template_layout_figure(fig, clickmode="none", hovermode="x unified")

    
     
    # CVD (subplot di bawah chart harga) - candle: akumulasi delta volume 1 menit
    # per candle timeframe chart (open = CVD awal, close = CVD akhir,
    # high/low = ekstrem CVD per menit di dalam candle).
    if show_cvd:
        import numpy as np
        df_cvd = DataFrame_Ori.copy().reset_index(drop=True)
        df_cvd["_delta"] = df_cvd["taker_buy_base_asset_volume"] * 2.0 - df_cvd["volume"]
        cvd_scope = TPO_Settings.get("CVD_Scope", "session")
        seg_min   = float(TPO_Settings.get("Segment_Minutes") or (TPO_Settings.get("Hours_Segment", 24) * 60))
        t_ori     = pd.to_datetime(df_cvd["datetime"])
        if cvd_scope == "segment":
            grp = ((t_ori - t_ori.iloc[0]).dt.total_seconds() // (seg_min * 60)).astype(int)
            df_cvd["_cvd"] = df_cvd.groupby(grp)["_delta"].cumsum()
        else:
            df_cvd["_cvd"] = df_cvd["_delta"].cumsum()
        df_cvd["_start"] = df_cvd["_cvd"] - df_cvd["_delta"]

        # kelompokkan menit ke candle timeframe chart (DataFrame_Resample)
        t_res  = pd.to_datetime(DataFrame_Resample["datetime"]).reset_index(drop=True)
        bucket = np.searchsorted(t_res.values.astype("datetime64[ns]"), t_ori.values.astype("datetime64[ns]"), side="right") - 1
        df_cvd["_bucket"] = np.clip(bucket, 0, len(t_res) - 1)
        g = df_cvd.groupby("_bucket")
        c_open  = g["_start"].first()
        c_close = g["_cvd"].last()
        c_high  = pd.concat([g["_cvd"].max(), c_open], axis=1).max(axis=1)
        c_low   = pd.concat([g["_cvd"].min(), c_open], axis=1).min(axis=1)
        c_x     = t_res.iloc[c_open.index]
        fig.add_trace(go.Candlestick(
            x=c_x, open=c_open.values, high=c_high.values, low=c_low.values, close=c_close.values,
            name="CVD", showlegend=False,
            increasing_line_color="#26A69A", decreasing_line_color="#EF5350",
            increasing_fillcolor="rgba(38,166,154,0.55)", decreasing_fillcolor="rgba(239,83,80,0.55)",
            hoverinfo="x+y",
        ), row=2, col=1)
        apply_candle_style(fig, TPO_Settings.get("CVD_Style"), names=("CVD",))
        fig.update_xaxes(matches="x", row=2, col=1, rangeslider_visible=False)
        fig.update_yaxes(tickformat=",.0f", row=2, col=1)
        ax = "3" if show_subplot else "2"   # nomor sumbu baris ke-2
        fig.add_annotation(text="CVD", xref=f"x{ax} domain", yref=f"y{ax} domain", x=0.005, y=0.95,
                           showarrow=False, font=dict(size=11, color="rgba(66,165,245,0.9)"),
                           xanchor="left", yanchor="top")

    # AGGRESSION
    if(Show_Aggression):
        # Tahap 5: import dari calculation layer (single source of truth).
        from numora_quant._quant_core_calculation._1_data_n_research.features.aggression import (
                aggression_Figure
        )
        
        df_used = DataFrame_Ori if Show_Aggression else DataFrame_Resample
        fig     = aggression_Figure(fig, df_used)
    
    
    # TPO
    if(TPO_Settings['Show']):
        
        # Compute (pure, no Plotly) — calculation layer
        from numora_quant._quant_core_calculation._1_data_n_research.features.tpo import (
            Segmented_TPO,
        )
        from numora_quant._quant_core_calculation._1_data_n_research.features._tpo_compute import (
            segment_block_minutes,
        )
        # Figure builders (Plotly) — visual layer
        from numora_quant._quant_core_visual._1_data_n_research.figures.tpo_figures import (
            TPO_Figure,
            VP_Figure,
            Footprint_Figure,
            Imbalance_Zone_Figure,
        )
        from numora_quant._quant_core_visual._1_data_n_research.figures.figure_batch import FigureBatch
        
        from numora_quant._quant_core_calculation._1_data_n_research.features.price_level import get_row_size

        def _clamp_ticks(t) -> int:
            """Row size harus >= 1 satuan harga (hasil dibulatkan ke int di engine)."""
            try:
                t = int(t)
            except (TypeError, ValueError):
                t = 1
            base = get_row_size(TPO_Settings.get("Symbol") or "BTCUSDT", 1)
            min_t = int(-(-1.0 // base)) if base > 0 else 1
            return max(t, min_t, 1)

        # Drill-down: Segment_Minutes (mis. 1440 = harian, 60 = per jam, 1 = per menit).
        # Default tetap 24 jam supaya perilaku lama tidak berubah.
        segment_minutes = float(TPO_Settings.get("Segment_Minutes") or (TPO_Settings.get("Hours_Segment", 24) * 60))
        segment_hours   = segment_minutes / 60.0
        block_minutes   = segment_block_minutes(segment_minutes)

        ticks_tpo = _clamp_ticks(TPO_Settings.get("Ticks_Per_Row"))
        ticks_vp  = _clamp_ticks(TPO_Settings.get("VP_Ticks_Per_Row") or ticks_tpo)

        dev_bull_on = bool(TPO_Settings.get("Dev_VP_Bull", False)) or (
            bool(TPO_Settings.get("Dev_VP", False)) and TPO_Settings.get("VP_Mode", "total") == "split")
        dev_bear_on = bool(TPO_Settings.get("Dev_VP_Bear", False)) or (
            bool(TPO_Settings.get("Dev_VP", False)) and TPO_Settings.get("VP_Mode", "total") == "split")
        segment_dev_split = dev_bull_on or dev_bear_on
        show_median = bool(TPO_Settings.get("Show_Median", False))
        dev_median  = bool(TPO_Settings.get("Dev_Median", False))

        def _segmented(ticks: int, minutes: float, dev_split: bool) -> list:
            return Segmented_TPO(
                df_Session      = DataFrame_Ori,
                symbol          = TPO_Settings.get("Symbol"),
                block_size      = TPO_Settings.get("Block_Size"),
                ticks_per_row   = ticks,
                va_percent      = TPO_Settings.get("VA_Percentage"),
                hours           = TPO_Settings.get("Hours_Segment"),
                df_aggTrades    = DataFrame_AggTrades,
                minutes         = minutes,
                dev_split       = dev_split,
            )

        tpo_results = _segmented(ticks_tpo, segment_minutes, segment_dev_split and ticks_vp == ticks_tpo)

        # ------------------------------------------------------------------
        # Pengaturan Deep Chart (semua opsional; default = tampilan lama)
        #   Show_TPO        : huruf TPO (kolom utama)
        #   Combine_TPO_VP  : TPO digabung volume Bear|Bull + warna imbalance
        #                     (seperti chart harian). Mati = TPO polos.
        #   Show_VP         : Volume Profile (sayap merah Bear / hijau Bull)
        #   VP_Scope        : "segment" = 1 profil per segmen, "session" = 1 profil
        #                     gabungan seluruh jendela
        #   VP_Style        : "bars" (histogram) atau "lines" (hanya POC/VAH/VAL)
        #   Show_Footprint  : footprint (panel kanan, dan per candle bila
        #                     Footprint_On_Candle)
        #   Show_Subplot    : panel kanan (candle 1D + footprint) - ditangani di atas
        # ------------------------------------------------------------------
        show_tpo       = bool(TPO_Settings.get("Show_TPO", True))
        combine_vp     = bool(TPO_Settings.get("Combine_TPO_VP", True))
        tpo_scope      = TPO_Settings.get("TPO_Scope", "segment")
        show_vp        = bool(TPO_Settings.get("Show_VP", False))
        vp_scope       = TPO_Settings.get("VP_Scope", "segment")
        vp_style       = TPO_Settings.get("VP_Style", "bars")
        vp_mode        = TPO_Settings.get("VP_Mode", "total")        # total | split | delta
        vp_source      = TPO_Settings.get("VP_Source", "candle")     # candle | aggressor
        show_footprint = bool(TPO_Settings.get("Show_Footprint", True))
        fp_on_candle   = bool(TPO_Settings.get("Footprint_On_Candle", False))
        dev_tpo        = bool(TPO_Settings.get("Dev_TPO", False))
        dev_vp         = bool(TPO_Settings.get("Dev_VP", False))
        va_pct         = TPO_Settings.get("VA_Percentage", 70)

        from numora_quant._quant_core_visual._1_data_n_research.figures.tpo_figures import (
            VP_Segment_Figure, Merge_Segments, Developing_Figure, Median_Figure, Subplot_Session_Figure,
        )

        merged = Merge_Segments(tpo_results, va_pct)
        if merged and len(df_1D) > 0:
            merged[0]["Anchor_Time"] = df_1D["datetime"].iloc[0]

        # Hasil "1 session": 1 profil untuk seluruh jendela data (maks 24 jam,
        # batas Segmented_TPO). Kalau segmen sudah = jendela, pakai hasil yang sama.
        span_min       = (pd.to_datetime(DataFrame_Ori["datetime"].iloc[-1]) -
                          pd.to_datetime(DataFrame_Ori["datetime"].iloc[0])).total_seconds() / 60.0 + 1.0
        window_minutes = float(min(max(span_min, segment_minutes), 1440.0))
        full_window_minutes = window_minutes
        # Banyak jam terpilih: "pisah" = 1 profil per jam terpilih (Session_Minutes=60),
        # "gabung" = 1 profil untuk seluruh jendela (bawaan).
        block_minutes = float(TPO_Settings.get("Block_Minutes") or 60)
        _ov = TPO_Settings.get("Session_Minutes")
        if _ov and float(_ov) < window_minutes:
            window_minutes = max(float(_ov), segment_minutes)
        imb_ratio = float(TPO_Settings.get("Imbalance_Pct") or 300) / 100.0
        sub_imb   = imb_ratio if TPO_Settings.get("Sub_Imbalance", True) else None
        fp_style  = TPO_Settings.get("FP_Style", "dynamic")
        styles = TPO_Settings.get("Line_Style")  # None = gaya garis bawaan (TPO)
        vp_styles = TPO_Settings["VP_Line_Style"] if "VP_Line_Style" in TPO_Settings else styles
        vp_colors    = TPO_Settings.get("VP_Colors")      # None = warna bawaan
        fp_colors    = TPO_Settings.get("FP_Colors")
        delta_colors = TPO_Settings.get("Delta_Colors")
        fp_text      = int(TPO_Settings.get("FP_Text_Size") or 11)
        show_delta   = bool(TPO_Settings.get("Show_Delta", False))
        delta_source = TPO_Settings.get("Delta_Source", vp_source)
        need_session   = (show_tpo and tpo_scope == "session") or (show_vp and vp_scope == "session") \
                         or (dev_tpo and tpo_scope == "session") or (dev_vp and vp_scope == "session")\
                         or ((show_median or dev_median) and tpo_scope == "session") \
                         or ((dev_bull_on or dev_bear_on) and vp_scope == "session") \
                         or sub_tpo or sub_vp or sub_delta
        use_window = need_session and window_minutes > segment_minutes + 0.5
        dev_split_vp = segment_dev_split
        # Tiap indikator punya tick sendiri, untuk segmen dan untuk panel session
        def _sub_ticks(key: str) -> int:
            return _clamp_ticks(TPO_Settings.get(key) or TPO_Settings.get("Sub_Ticks") or ticks_tpo)
        ticks_fp    = _clamp_ticks(TPO_Settings.get("FP_Ticks_Per_Row") or ticks_tpo)
        ticks_delta = _clamp_ticks(TPO_Settings.get("Delta_Ticks_Per_Row") or ticks_vp)

        def _per_segment(ticks: int) -> list:
            return tpo_results if ticks == ticks_tpo else _segmented(ticks, segment_minutes, False)
        if use_window:
            session_results = _segmented(ticks_tpo, window_minutes, dev_split_vp and ticks_vp == ticks_tpo)
        else:
            session_results = tpo_results

        # Tick VP berbeda dari tick TPO -> hitung ulang khusus VP / developing VP.
        if (show_vp or dev_vp or segment_dev_split) and ticks_vp != ticks_tpo:
            vp_seg_results = _segmented(ticks_vp, segment_minutes, dev_split_vp)
            vp_session_results = _segmented(ticks_vp, window_minutes, dev_split_vp) if use_window else vp_seg_results
        else:
            vp_seg_results, vp_session_results = tpo_results, session_results

        # Tata letak berjarak: VP + Delta di kiri candle, TPO di kanan (figures/profile_layout.py)
        gap_on  = bool(TPO_Settings.get("Gap_Candle", False))
        boxes   = TPO_Settings.get("TPO_Form", "bars") == "boxes"
        merge   = bool(TPO_Settings.get("Merge_VP_Delta", False)) and show_vp and show_delta
        panels_on = [name for name, on in (("tpo", show_tpo), ("vp", show_vp), ("delta", show_delta)) if on]
        times = pd.to_datetime(DataFrame_Resample["datetime"])
        candle_minutes = (times.diff().median().total_seconds() / 60.0) if len(times) > 1 else segment_minutes
        fp_drawn = show_footprint and fp_on_candle and len(tpo_results) > 1
        gap_on = gap_on or merge          # gabung VP + Delta selalu butuh ruang di samping candle

        def _place(name: str, results: list, minutes: float):
            if not gap_on or not results:
                return None
            layout_mode = profile_layout.mode_of(results, minutes, candle_minutes)
            if name == "tpo" and layout_mode != "candle":
                return None           # TPO satu session (chart hari) tetap di posisi aslinya
            return profile_layout.placer(name, panels_on, merge, layout_mode, fp_drawn)

        # Semua trace/shape ditampung dulu, dipasang sekali di akhir (jauh lebih cepat)
        fig = FigureBatch(fig)

        # 1) TPO (per segmen atau 1 session)
        if show_tpo:
            if tpo_scope == "session":
                fig = TPO_Figure(fig, session_results, window_minutes / 60.0, 1,
                                 Block_Minutes=segment_block_minutes(window_minutes), Combine_VP=combine_vp, styles=styles, imbalance_ratio=imb_ratio,
                                 boxes=boxes, place=_place("tpo", session_results, window_minutes))
            else:
                fig = TPO_Figure(fig, tpo_results, segment_hours, 1,
                                 Block_Minutes=block_minutes, Combine_VP=combine_vp, styles=styles, imbalance_ratio=imb_ratio,
                                 boxes=boxes, place=_place("tpo", tpo_results, segment_minutes))

        # 2) Volume Profile (per segmen atau 1 session)
        if merge and vp_mode == "delta":
            vp_mode = "total"             # delta sudah ada di sisi kirinya
        if show_vp:
            if vp_scope == "session":
                fig = VP_Segment_Figure(fig, vp_session_results, window_minutes, 1,
                                        lines_only=(vp_style == "lines"),
                                        width_frac=(0.25 if vp_style != "lines" else 0.92),
                                        center_lines=False,
                                        mode=vp_mode, source=vp_source, va_percent=va_pct, styles=vp_styles, colors=vp_colors,
                                        place=_place("vp", vp_session_results, window_minutes))
            else:
                fig = VP_Segment_Figure(fig, vp_seg_results, segment_minutes, 1,
                                        lines_only=(vp_style == "lines"),
                                        mode=vp_mode, source=vp_source, va_percent=va_pct, styles=vp_styles, colors=vp_colors,
                                        place=_place("vp", vp_seg_results, segment_minutes))

        # 2b) Volume Delta per segmen (indikator sendiri)
        if show_delta:
            # digabung: delta mengikuti cakupan VP supaya keduanya berbagi satu sumbu
            whole = merge and vp_scope == "session" and use_window
            delta_minutes = window_minutes if whole else segment_minutes
            delta_results = _segmented(ticks_delta, window_minutes, False) if whole else _per_segment(ticks_delta)
            fig = VP_Segment_Figure(fig, delta_results, delta_minutes, 1, mode="delta",
                                    source=delta_source, va_percent=va_pct, colors=delta_colors,
                                    place=_place("delta", delta_results, delta_minutes), leftward=merge)

        # 3) Developing (POC/VAH/VAL yang berkembang sepanjang sesi)
        if dev_tpo:
            fig = Developing_Figure(fig, session_results if tpo_scope == "session" else tpo_results, True, False, 1, styles=styles)
        if dev_vp or dev_bull_on or dev_bear_on:
            fig = Developing_Figure(fig, vp_session_results if vp_scope == "session" else vp_seg_results,
                                    False, (dev_vp and vp_mode != "split"), 1, vp_split=False,
                                    show_bull=dev_bull_on, show_bear=dev_bear_on, styles=vp_styles)
        # Median TPO (statis per segmen / session) dan developing median
        if show_median:
            if tpo_scope == "session":
                fig = Median_Figure(fig, session_results, window_minutes, 1)
            else:
                fig = Median_Figure(fig, tpo_results, segment_minutes, 1)
        if dev_median:
            fig = Developing_Figure(fig, session_results if tpo_scope == "session" else tpo_results,
                                    False, False, 1, show_median=True, styles=styles)

        # 3b) Ringkasan session di subplot kanan: VP / TPO / Delta, tick masing-masing
        def _sub_source(ticks: int, separate: bool) -> list:
            if separate:
                return _segmented(ticks, block_minutes, False)
            if window_minutes != full_window_minutes:
                # profil per jam aktif -> ringkasan subplot tetap gabungan seluruh jendela
                return _segmented(ticks, full_window_minutes, False)
            if ticks == ticks_tpo:
                return session_results if use_window else tpo_results
            if ticks == ticks_vp and (show_vp or dev_vp or segment_dev_split):
                return vp_session_results if use_window else vp_seg_results
            return _segmented(ticks, window_minutes if use_window else segment_minutes, False)

        panels = []   # (kwargs Subplot_Session_Figure, tick)
        if sub_vp:
            panels.append((dict(show_vp=True, source=vp_source, styles=vp_styles), _sub_ticks("VP_Sub_Ticks")))
        if sub_tpo:
            panels.append((dict(show_tpo=True, styles=styles), _sub_ticks("TPO_Sub_Ticks")))
        if sub_delta:
            panels.append((dict(show_delta=True, source=delta_source, delta_colors=delta_colors), _sub_ticks("Delta_Sub_Ticks")))

        if panels:
            sub_separate = bool(TPO_Settings.get("Sub_Separate")) and full_window_minutes > block_minutes
            sources = [_sub_source(t, sub_separate) for _, t in panels]
            if all(sources):
                sub_anchor = df_1D["datetime"].iloc[0] if len(df_1D) > 0 else sources[0][0]["Anchor_Time"]
                if sub_separate:
                    # satu grup panel per jam terpilih yang punya data, disusun ke kanan
                    groups = list(zip(*[[r for r in src if r.get("Price_Index")] for src in sources]))
                else:
                    groups = [tuple(src[0] if len(src) == 1 else Merge_Segments(src, va_pct)[0] for src in sources)]
                for gi, items in enumerate(groups):
                    for pi, ((kw, _), sub_item) in enumerate(zip(panels, items)):
                        label = pd.to_datetime(sub_item["Anchor_Time"]).strftime("%H:%M") if sub_separate else ""
                        fig = Subplot_Session_Figure(fig, sub_item, sub_anchor, 2,
                                                     first_slot=(1 if sub_fp else 0) + gi * len(panels) + pi,
                                                     va_percent=va_pct, label=label, boxes=boxes, **kw)

        # 3c) Zona imbalance developing di chart harga, cakupan dipilih sendiri:
        #     "segment" = dihitung ulang tiap candle/segmen (tick footprint segment)
        #     "session" = volume diakumulasi 1 session (tick footprint session, sama dengan panel kanan)
        if TPO_Settings.get("Show_Imb_Zone", True):
            if TPO_Settings.get("Imb_Scope", "segment") == "session" and window_minutes > segment_minutes + 0.5:
                zone_src = _segmented(_sub_ticks("FP_Sub_Ticks"), window_minutes, False)
                fig = Imbalance_Zone_Figure(fig, zone_src, imb_ratio, window_minutes, colors=fp_colors)
            else:
                fig = Imbalance_Zone_Figure(fig, _per_segment(ticks_fp), imb_ratio, segment_minutes, colors=fp_colors)

        # 4) Footprint: di candle (chart jam / menit) dan di subplot session (setting terpisah)
        if show_footprint and fp_on_candle and len(tpo_results) > 1:
            # footprint penuh per candle (chart per jam / per menit)
            fig = Footprint_Figure(fig, _per_segment(ticks_fp), segment_hours * 2, 1, style=fp_style,
                                   candles=DataFrame_Resample, colors=fp_colors, text_size=fp_text,
                                   candle_style=TPO_Settings.get("Candle_Style"))
        if sub_fp:
            ticks_fps = _sub_ticks("FP_Sub_Ticks")
            if ticks_fps == ticks_tpo:
                fp_src = tpo_results
            elif ticks_fps == ticks_vp and vp_seg_results is not tpo_results:
                fp_src = vp_seg_results
            else:
                fp_src = _segmented(ticks_fps, segment_minutes, False)
            if segment_minutes < 1440:
                fp_src = Merge_Segments(fp_src, va_pct)
                if fp_src and len(df_1D) > 0:
                    fp_src[0]["Anchor_Time"] = df_1D["datetime"].iloc[0]
            fig = Footprint_Figure(fig, fp_src, segment_hours if segment_minutes >= 1440 else 24, 2,
                                   imbalance_ratio=sub_imb, style=fp_style, candles=df_1D,
                                   colors=fp_colors, text_size=fp_text,
                                   candle_style=TPO_Settings.get("Candle_Style"))

        # Candle tanpa footprint dibuat kurus supaya ada jarak ke profil di kiri-kanannya.
        # Candlestick asli hanya disembunyikan, jadi hover dan klik tetap jalan.
        beside = [(show_tpo and tpo_scope == "segment"), (show_vp and vp_scope == "segment"), show_delta]
        if gap_on and any(beside) and not fp_drawn and segment_minutes <= candle_minutes * 1.5:
            half = pd.Timedelta(minutes=segment_minutes * profile_layout.BODY * 0.8)
            style = TPO_Settings.get("Candle_Style") or {
                side: {"body": color, "border": color, "wick": color}
                for side, color in (("up", "#26A69A"), ("down", "#EF5350"))}
            for t, o, h, lo, c in zip(times, DataFrame_Resample["open"], DataFrame_Resample["high"],
                                      DataFrame_Resample["low"], DataFrame_Resample["close"]):
                for shape in footprint_candle_shapes(t, half, o, h, lo, c, style, dict(xref="x", yref="y")):
                    fig.add_shape(**shape)
            fig.update_traces(opacity=0, selector=dict(type="candlestick", name="Resample"))

        fig = fig.build()

    # Warna candle kustom (setting Umum); tanpa itu tampilan bawaan tidak berubah
    apply_candle_style(fig, TPO_Settings.get("Candle_Style"))

    fit_candle_axis(fig, DataFrame_Resample["datetime"], TPO_Settings)

    return fig


def fit_candle_axis(fig: go.Figure, times, settings: dict) -> None:
    """Chart jam / menit (satu candle per segmen): sumbu pas di candle pertama dan terakhir.

    Tanpa ini Plotly menambah bantalan ~5% sehingga ada ruang kosong di tepi. Bila View_Candles
    diisi, tampilan awal hanya N candle terbaru dan sisanya digeser (pan).
    """
    times = pd.to_datetime(times).reset_index(drop=True)
    if len(times) < 2:
        return
    step = times.diff().min()
    if step * 1.5 < pd.Timedelta(minutes=float(settings.get("Segment_Minutes", 1440.0))):
        return      # chart hari: satu segmen berisi banyak candle
    count = int(settings.get("View_Candles", 0) or 0)
    limited = 0 < count < len(times)
    right = 0.55 if settings.get("Gap_Candle", True) else 1.05      # tata letak lama melebar ke kanan
    fig.update_xaxes(range=[times.iloc[-count if limited else 0] - step * 0.55,
                            times.iloc[-1] + step * right], col=1)
    if len(fig._grid_ref or []) > 1:                # CVD ikut tergeser bersama chart harga
        fig.update_xaxes(matches="x", row=2, col=1)
    fig.update_xaxes(automargin="height")           # label tanggal tidak menambah margin kiri
    if limited:
        fig.update_layout(dragmode="pan")




        
    



    



# numora_resampler() dipindah ke numora_quant._quant_core_calculation
# ._1_data_n_research.resampler — di-re-export di atas untuk backward-compat.







    


def numora_template_layout_figure(target_fig: go.Figure, clickmode:str="event+select", hovermode:str="x")-> go.Figure:
    fig = target_fig
    
    # 1. Atur Global Layout (HANYA warna dan margin)
    fig.update_layout(
        template        = "plotly_dark",
        paper_bgcolor   = "#131722",
        plot_bgcolor    = "#131722",
        hovermode       = hovermode,
        clickmode       = clickmode,
        # dragmode        = "pan",
        margin          = dict(l=0, r=30, t=0, b=30), # Beri margin kanan untuk angka
        showlegend      = False,
    )
    
    # 2. Gunakan update_xaxes & update_yaxes (Ini otomatis berlaku untuk x1, x2, y1, y2)
    fig.update_xaxes(
        showspikes      = True,
        spikethickness  = 1,
        spikemode       = "across",
        spikedash       = "5px",
        spikesnap       = "cursor",
        
        rangeslider_visible = False, 
    )

    fig.update_yaxes(
        side            = "right",    # Kunci: Semua kolom akan punya sumbu di kanan masing-masing
        showspikes      = True,
        spikethickness  = 1,
        spikemode       = "across",
        spikedash       = "5px",
        spikesnap       = "cursor",
        
        tickformat      = ",.1f",
        gridcolor       = "rgba(43, 43, 67, 0.5)",
    )
    
    return fig



def Show_Opening_Price(target_fig: go.Figure, open_price:float):
    fig = target_fig
    
    # row=1: garis hanya di baris chart harga (bukan di subplot CVD)
    fig.add_hline(y=open_price, line_dash="dot", line_width=1, line_color='rgba(255, 255, 255, 0.3)', row=1, col="all")
    
    return fig



def numora_template_style_candleStick_trace(target_fig: go.Figure)-> go.Figure:
    fig = target_fig
    
    # update_traces akan otomatis diaplikasikan ke semua candlestick di semua subplot
    fig.update_traces(
        # Warna khas Binance/TradingView
        increasing_line_color = '#26A69A', 
        decreasing_line_color = '#EF5350',
        # increasing_fillcolor  = '#26A69A',
        # decreasing_fillcolor  = '#EF5350',
        
        line = dict(width=1),
        
        # Pengaturan Hover Label agar tidak menutupi chart
        hoverlabel = dict(
            bgcolor     = "rgba(30, 34, 45, 0.9)", 
            bordercolor = "rgba(100, 100, 100, 0.5)",
            font        = dict(size=12, color="white"),
        ),
        
        selector = dict(type='candlestick')
    )
    
    
    
    return fig

def numora_loading_chart(msg:str = "⚠️ Data tidak tersedia untuk tanggal tersebut.") ->go.Figure:
    
    loading_fig = go.Figure()
    
    loading_fig.update_layout(
        title=msg,
        template="plotly_dark",
        paper_bgcolor="#131722",
        plot_bgcolor="#131722",
        xaxis=dict(visible=False),
        yaxis=dict(visible=False)
    )
    
    return loading_fig


