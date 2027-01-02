import asyncio
import json
import os
import re
import reflex as rx
import pandas as pd
import plotly.graph_objects as go


# from reflex.components.plotly.plotly import Point 
from functools import lru_cache
from typing import Any, List, Dict

from datetime import datetime, date, timedelta      
from pathlib import Path
# Pintu tunggal Pilar 1 (load_features) via adapter UI.
# Adapter otomatis fallback ke read_monthly_parquet legacy bila parquet baru
# belum di-seed → UI tidak pernah crash karena migrasi.
from numora_quant._quant_core_visual._1_data_n_research._components.data_cmp.data_cmp_helper.chart_loader import (
    file_stamp,
    load_day_1m,
    load_month_daily,
    month_window,
)
from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.research_chart_figures import (
    numora_template_style_candleStick_trace,
    numora_template_layout_figure,
    numora_loading_chart,
    numora_resampler,
    Deep_Chart,
    )


from numora_quant._quant_core_calculation._1_data_n_research.io import coin_store
from numora_quant._quant_core_visual._1_data_n_research._research_states import Research_State
from numora_quant._quant_core_visual._1_data_n_research.figures.candle_style import rgba
from numora_quant._quant_core_visual._1_data_n_research._components.research_cmp.chart_settings_panel import (
    settings_bar,
    settings_dock,
)




DATA_DIR_BASE           = Path("numora_quant/_quant_core_calculation/_1_data_n_research/_offline_data")
TPO_TICKS_PER_ROW       = 1000
TPO_VALUE_AREA_PERCENT  = 70
TPO_BLOCK_SIZE          = "30min"



_DASH_CHOICES = ("solid", "dot", "dash", "longdash", "dashdot", "longdashdot")


def build_line_style(opts: dict):
    """Ubah opsi gaya garis (Line_Custom, POC_Color, ...) menjadi dict untuk figure. None = bawaan."""
    if not opts.get("Line_Custom"):
        return None
    return {
        k: dict(color=opts[f"{k}_Color"], opacity=opts[f"{k}_Opacity"],
                width=opts[f"{k}_Width"], dash=opts[f"{k}_Dash"])
        for k in ("POC", "VAH", "VAL")
    }


def build_candle_style(opts: dict):
    """Opsi Candle_* menjadi warna rgba body/border/wick. None = tampilan bawaan."""
    if not opts.get("Candle_Custom"):
        return None
    return {
        side: {part.lower(): rgba(opts[f"Candle_{key}_{part}"], opts[f"Candle_{part}_Opacity"])
               for part in ("Body", "Border", "Wick")}
        for side, key in (("up", "Up"), ("down", "Down"))
    }


def build_cvd_style(opts: dict):
    """Sama seperti candle harga, untuk candle CVD. CVD_Up_Color/CVD_Down_Color = warna body."""
    if not opts.get("CVD_Color_Custom"):
        return None
    return {
        side: {
            "body":   rgba(opts[f"CVD_{key}_Color"],  opts["CVD_Body_Opacity"]),
            "border": rgba(opts[f"CVD_{key}_Border"], opts["CVD_Border_Opacity"]),
            "wick":   rgba(opts[f"CVD_{key}_Wick"],   opts["CVD_Wick_Opacity"]),
        }
        for side, key in (("up", "Up"), ("down", "Down"))
    }


def indicator_settings(opts: dict) -> dict:
    """Setting per indikator (tick, delta, warna, garis) untuk Deep_Chart."""
    def colors(flag, **keys):
        return {k: opts[v] for k, v in keys.items()} if opts.get(flag) else None
    vp_line = {k[3:]: v for k, v in opts.items() if k.startswith("VP_") and k[3:].startswith(("Line_", "POC_", "VAH_", "VAL_"))}
    return dict(
        Ticks_Per_Row       = opts["TPO_Ticks"],
        VP_Ticks_Per_Row    = opts["VP_Ticks"],
        FP_Ticks_Per_Row    = opts["FP_Ticks"],
        Delta_Ticks_Per_Row = opts["Delta_Ticks"],
        TPO_Sub_Ticks       = opts["TPO_Sub_Ticks"],
        VP_Sub_Ticks        = opts["VP_Sub_Ticks"],
        FP_Sub_Ticks        = opts["FP_Sub_Ticks"],
        Delta_Sub_Ticks     = opts["Delta_Sub_Ticks"],
        Show_Delta          = opts["Show_Delta"],
        Delta_Source        = opts["Delta_Source"],
        Line_Style          = build_line_style(opts),
        VP_Line_Style       = build_line_style(vp_line),
        VP_Colors           = colors("VP_Color_Custom", bull="VP_Bull_Color", bear="VP_Bear_Color"),
        FP_Colors           = colors("FP_Color_Custom", bull="FP_Bull_Color", bear="FP_Bear_Color", poc="FP_POC_Color"),
        Delta_Colors        = colors("Delta_Color_Custom", bull="Delta_Bull_Color", bear="Delta_Bear_Color"),
        CVD_Style           = build_cvd_style(opts),
        FP_Text_Size        = opts["FP_Text_Size"],
        Imb_Scope           = opts["Imb_Scope"],
        Candle_Style        = build_candle_style(opts),
        Gap_Candle          = opts["Gap_Candle"],
        Merge_VP_Delta            = opts["Merge_VP_Delta"],
        TPO_Form           = opts["TPO_Form"],
        View_Candles       = opts.get("View_Candles", 0),
    )


def upgrade_settings(data: dict) -> dict:
    """Setting versi lama -> baru: tick subplot bersama, tick footprint, dan gaya garis VP."""
    out = dict(data)
    # Setting yang disimpan sebelum ada tata letak seperti Machine Learning: chart jam dan menit
    # memakai bawaan baru untuk TPO, delta, dan gaya VP (sekali saja, pilihan berikutnya dihormati).
    for p in ("Hr", "Mn"):
        if f"{p}_TPO_Form" not in data:
            for name in ("Show_TPO", "Combine", "Show_Delta", "VP_Style"):
                out.pop(f"{p}_{name}", None)
    for p in ("Day", "Hr", "Mn"):
        def copy(old, new):
            if f"{p}_{old}" in data:
                out.setdefault(f"{p}_{new}", data[f"{p}_{old}"])
        for ind in ("TPO", "VP", "FP", "Delta"):
            copy("Sub_Ticks", f"{ind}_Sub_Ticks")
        copy("TPO_Ticks", "FP_Ticks")
        copy("VP_Ticks", "Delta_Ticks")
        copy("VP_Source", "Delta_Source")
        for k in ("Line_Custom", *[f"{l}_{a}" for l in ("POC", "VAH", "VAL") for a in ("Color", "Opacity", "Width", "Dash")]):
            copy(k, f"VP_{k}")
        # dulu satu warna CVD dipakai untuk body, border, dan wick
        for side in ("Up", "Down"):
            copy(f"CVD_{side}_Color", f"CVD_{side}_Border")
            copy(f"CVD_{side}_Color", f"CVD_{side}_Wick")
    return out


_AGG_COLUMNS = ["datetime", "price", "quantity", "is_buyer_maker"]


@lru_cache(maxsize=2)
def _read_aggtrades_cached(path: str, mtime_ns: int) -> pd.DataFrame:
    df = pd.read_parquet(path, columns=_AGG_COLUMNS)
    df["is_buyer_maker"] = df["is_buyer_maker"].astype("category")   # jauh lebih hemat memori
    return df


def read_aggtrades(path) -> pd.DataFrame:
    """aggTrades satu hari, di-cache. File yang diunduh ulang (mtime berubah) dibaca lagi."""
    return _read_aggtrades_cached(str(path), os.stat(path).st_mtime_ns)


def month_data_key(target_date: str, timeframe: str, symbol: str = "BTCUSDT") -> str:
    """Penanda data satu bulan: berubah bila coin, bulan, timeframe, atau file datanya berubah."""
    start, end = month_window(target_date)
    stamps = [file_stamp(DATA_DIR_BASE, symbol, tf, start, end) for tf in ("1d", "1m")]
    return f"{symbol}|{target_date[:7]}|{timeframe}|{stamps}"


def drill_block_minutes(hr_tf_min: int) -> int:
    """Ukuran satu tombol chart per menit = candle chart per jam, minimal 15 agar tidak ratusan tombol."""
    return max(15, int(hr_tf_min))


def drill_blocks(hr_tf_min: int) -> list[dict]:
    """Daftar tombol: nomor blok dan rentang jamnya (hari mulai 08.00 WITA)."""
    m = drill_block_minutes(hr_tf_min)
    def clock(minute: int) -> str:
        return f"{(8 + minute // 60) % 24:02d}:{minute % 60:02d}"
    return [{"i": i, "title": f"{clock(i * m)} - {clock(min((i + 1) * m, 1440))}"}
            for i in range(-(-1440 // m))]


def remap_blocks(selected: list[int], old_tf: int, new_tf: int) -> list[int]:
    """Pindahkan pilihan ke ukuran blok baru tanpa mengubah rentang waktunya."""
    old, new = drill_block_minutes(old_tf), drill_block_minutes(new_tf)
    return sorted({j for i in selected for j in range(i * old // new, (min((i + 1) * old, 1440) - 1) // new + 1)})


class Chart_State(rx.State):
    
    SYMBOL : str = "BTCUSDT"
    
    # Session_Dataframe  : pd.DataFrame  = pd.DataFrame()
    
    Session_Timeframe  : str                    = "1min"
    Session_PointIndex : list[int]              = [0]
    Session_PointIndex_hover : list[int]        = [-1]
    # tanggal asli yang dipilih (urut klik). Chart detail hanya bergantung pada ini,
    # sehingga ganti bulan di navigator tidak menggambar ulang chart detail.
    Selected_Days            : list[str]        = []
    # True selama navigator tanggal dipakai di luar halaman Research (sub-tab Simulasi): chart session, per jam,
    # dan per menit tidak dihitung, karena tidak tampil di sana dan hitungannya berat (belasan detik per klik).
    Figures_Paused           : bool             = False
    
    Monthly_Dataframe  : pd.DataFrame  = pd.DataFrame()
    Monthly_Timeframe  : str           = "1440min"
    Monthly_Dataframe_load: bool       = False   
    Monthly_Key        : str           = ""      # bulan + data yang sedang dimuat
    
    Yearly_Dataframe : pd.DataFrame  = pd.DataFrame()
    
    
    plug_datestr       : str = "2026-03-01"

    # Drill-down: hari terpilih -> chart per jam -> klik jam -> chart per menit.
    Drill_Hour         : int = -1      # -1 = belum ada jam dipilih (jam terakhir yang diklik)
    Drill_Hours        : list[int] = []  # jam terpilih untuk chart per menit (boleh banyak)

    # Pengaturan Deep Chart - SETIAP chart punya setting sendiri:
    #   Day_ = chart hari, Hr_ = chart per jam, Mn_ = chart per menit
    # Simpan setting ke localStorage browser. Saved_Settings = JSON semua opsi Day/Hr/Mn,
    # Auto_Save = "True"/"False" (bila aktif, setiap perubahan langsung disimpan).
    Saved_Settings     : str = rx.LocalStorage("", name="numora_chart_settings_v2")
    Legacy_Settings    : str = rx.Cookie("", name="numora_chart_settings", max_age=31536000, same_site="lax", path="/")  # hanya dibaca
    Settings_Open      : str = ""      # panel setting yang terbuka: "" | "Day" | "Hr" | "Mn"
    Auto_Save          : str = rx.Cookie("False", name="numora_chart_autosave", max_age=31536000, same_site="lax", path="/")
    Settings_Notice    : str = ""

    Day_Show_TPO       : bool = True
    Day_Combine        : bool = True
    Day_TPO_Scope      : str  = "segment"   # "segment" | "session"
    Day_Show_VP        : bool = False
    Day_VP_Scope       : str  = "segment"   # "segment" | "session"
    Day_VP_Style       : str  = "bars"     # "bars" | "lines"
    Day_Show_Footprint : bool = True
    Day_Show_Subplot   : bool = True
    Day_Dev_TPO        : bool = False
    Day_Dev_VP         : bool = False
    Day_Dev_VP_Bull    : bool = False   # developing VP khusus candle bullish (POC/VAH/VAL)
    Day_Dev_VP_Bear    : bool = False   # developing VP khusus candle bearish (POC/VAH/VAL)
    Day_Show_Median    : bool = False   # garis Median TPO per segmen / session
    Day_Dev_Median     : bool = False   # developing Median TPO
    Day_VP_Mode        : str  = "total"      # "total" (biasa) | "split" (Bull & Bear terpisah) | "delta"
    Day_VP_Source      : str  = "candle"     # "candle" (arah candle) | "aggressor" (aggTrades)
    Day_Show_CVD       : bool = False
    Day_CVD_Scope      : str  = "session"    # "session" | "segment" (reset per segmen)
    Day_TPO_Ticks      : int  = 1000        # tick per baris TPO (row size = tick dasar simbol x nilai ini)
    Day_VP_Ticks       : int  = 1000        # tick per baris Volume Profile
    Day_Sub_Footprint  : bool = True    # subplot: footprint Bear|Bull gabungan
    Day_Sub_TPO        : bool = False   # subplot: Session TPO + POC/VAH/VAL
    Day_Sub_VP         : bool = False   # subplot: Session Volume Profile + POC/VAH/VAL
    Day_Sub_Delta      : bool = False   # subplot: Session Volume Delta
    Day_Multi_Mode     : str  = "aggregate"  # banyak jam terpilih: "aggregate" (gabung) | "separate" (pisah per jam)
    Day_TF_Min        : int  = 1  # timeframe candle drill dalam menit (bebas 1-1440); indikator mengikuti
    Day_Imb_Pct       : int  = 300  # threshold imbalance diagonal (%)
    Day_Imb_Scope      : str   = "segment"  # area imbalance: "segment" | "session"
    Day_Sub_Imbalance : bool = True  # bintang pada angka imbalance di footprint panel
    Day_Show_Imb_Zone : bool = True  # kotak zona imbalance di chart harga
    Day_FP_Style      : str  = "dynamic"  # footprint: "dynamic" (lebar sesuai volume) | "static" (kotak penuh)
    Day_Sub_Multi_Mode : str  = "aggregate"  # subplot session saat banyak jam: "aggregate" | "separate"
    Day_Line_Custom    : bool = False       # gaya garis POC/VAH/VAL kustom
    Day_POC_Color     : str   = "#FFFF38"
    Day_POC_Opacity   : float = 0.8
    Day_POC_Width     : float = 1.5
    Day_POC_Dash      : str   = "solid"
    Day_VAH_Color     : str   = "#E089ED"
    Day_VAH_Opacity   : float = 0.8
    Day_VAH_Width     : float = 1.5
    Day_VAH_Dash      : str   = "dot"
    Day_VAL_Color     : str   = "#96ED89"
    Day_VAL_Opacity   : float = 0.8
    Day_VAL_Width     : float = 1.5
    Day_VAL_Dash      : str   = "dot"
    Day_Show_Delta     : bool  = False  # delta per segmen di chart
    Day_Delta_Source   : str   = "candle"
    Day_FP_Ticks       : int   = 1000  # tick footprint di candle
    Day_FP_Sub_Ticks   : int   = 1000  # tick footprint session
    Day_TPO_Sub_Ticks  : int   = 1000
    Day_VP_Sub_Ticks   : int   = 1000
    Day_Delta_Ticks    : int   = 1000
    Day_Delta_Sub_Ticks: int   = 1000
    Day_VP_Line_Custom : bool  = False  # gaya garis khusus VP
    Day_VP_POC_Color   : str   = "#FFFF38"
    Day_VP_POC_Opacity : float = 0.8
    Day_VP_POC_Width   : float = 1.5
    Day_VP_POC_Dash    : str   = "solid"
    Day_VP_VAH_Color   : str   = "#E089ED"
    Day_VP_VAH_Opacity : float = 0.8
    Day_VP_VAH_Width   : float = 1.5
    Day_VP_VAH_Dash    : str   = "dot"
    Day_VP_VAL_Color   : str   = "#96ED89"
    Day_VP_VAL_Opacity : float = 0.8
    Day_VP_VAL_Width   : float = 1.5
    Day_VP_VAL_Dash    : str   = "dot"
    Day_VP_Color_Custom: bool  = False
    Day_VP_Bull_Color  : str   = "#26A69A"
    Day_VP_Bear_Color  : str   = "#EF5350"
    Day_FP_Color_Custom: bool  = False
    Day_FP_Bull_Color  : str   = "#26A69A"
    Day_FP_Bear_Color  : str   = "#EF5350"
    Day_Delta_Color_Custom : bool  = False
    Day_Delta_Bull_Color: str   = "#26A69A"
    Day_Delta_Bear_Color: str   = "#EF5350"
    Day_FP_POC_Color   : str   = "#FFFF38"
    Day_FP_Text_Size   : int   = 11
    Day_CVD_Color_Custom : bool  = False
    Day_CVD_Up_Color   : str   = "#26A69A"
    Day_CVD_Down_Color : str   = "#EF5350"
    Day_CVD_Up_Border      : str   = "#26A69A"
    Day_CVD_Down_Border    : str   = "#EF5350"
    Day_CVD_Up_Wick        : str   = "#26A69A"
    Day_CVD_Down_Wick      : str   = "#EF5350"
    Day_CVD_Body_Opacity   : float = 0.55
    Day_CVD_Border_Opacity : float = 1.0
    Day_CVD_Wick_Opacity   : float = 1.0
    Day_Gap_Candle      : bool  = True     # profil di samping candle, tidak menimpa
    Day_Merge_VP_Delta        : bool  = False    # gabung VP + Delta di kiri candle
    Day_TPO_Form       : str   = "bars"   # "bars" (histogram) | "boxes" (kotak TPO)
    Day_View_Candles    : int  = 0    # candle yang tampil sekaligus, 0 = semua
    Day_Candle_Custom    : bool  = False
    Day_Candle_Up_Body : str = "#26A69A"
    Day_Candle_Up_Border : str = "#26A69A"
    Day_Candle_Up_Wick : str = "#26A69A"
    Day_Candle_Down_Body : str = "#EF5350"
    Day_Candle_Down_Border : str = "#EF5350"
    Day_Candle_Down_Wick : str = "#EF5350"
    Day_Candle_Body_Opacity : float = 1.0
    Day_Candle_Border_Opacity : float = 1.0
    Day_Candle_Wick_Opacity : float = 1.0

    Hr_Show_TPO       : bool = True
    Hr_Combine        : bool = False
    Hr_TPO_Scope      : str  = "segment"   # "segment" | "session"
    Hr_Show_VP        : bool = True
    Hr_VP_Scope       : str  = "segment"   # "segment" | "session"
    Hr_VP_Style       : str  = "bars"     # "bars" | "lines"
    Hr_Show_Footprint : bool = True
    Hr_Show_Subplot   : bool = True
    Hr_Dev_TPO        : bool = False
    Hr_Dev_VP         : bool = False
    Hr_Dev_VP_Bull    : bool = False   # developing VP khusus candle bullish (POC/VAH/VAL)
    Hr_Dev_VP_Bear    : bool = False   # developing VP khusus candle bearish (POC/VAH/VAL)
    Hr_Show_Median    : bool = False   # garis Median TPO per segmen / session
    Hr_Dev_Median     : bool = False   # developing Median TPO
    Hr_VP_Mode        : str  = "total"      # "total" (biasa) | "split" (Bull & Bear terpisah) | "delta"
    Hr_VP_Source      : str  = "candle"     # "candle" (arah candle) | "aggressor" (aggTrades)
    Hr_Show_CVD       : bool = False
    Hr_CVD_Scope      : str  = "session"    # "session" | "segment" (reset per segmen)
    Hr_TPO_Ticks      : int  = 100        # tick per baris TPO (row size = tick dasar simbol x nilai ini)
    Hr_VP_Ticks       : int  = 100        # tick per baris Volume Profile
    Hr_Sub_Footprint  : bool = True    # subplot: footprint Bear|Bull gabungan
    Hr_Sub_TPO        : bool = False   # subplot: Session TPO + POC/VAH/VAL
    Hr_Sub_VP         : bool = False   # subplot: Session Volume Profile + POC/VAH/VAL
    Hr_Sub_Delta      : bool = False   # subplot: Session Volume Delta
    Hr_Multi_Mode     : str  = "aggregate"  # banyak jam terpilih: "aggregate" (gabung) | "separate" (pisah per jam)
    Hr_TF_Min        : int  = 60  # timeframe candle drill dalam menit (bebas 1-1440); indikator mengikuti
    Hr_Imb_Pct       : int  = 300  # threshold imbalance diagonal (%)
    Hr_Imb_Scope      : str   = "segment"  # area imbalance: "segment" | "session"
    Hr_Sub_Imbalance : bool = True  # bintang pada angka imbalance di footprint panel
    Hr_Show_Imb_Zone : bool = True  # kotak zona imbalance di chart harga
    Hr_FP_Style      : str  = "dynamic"  # footprint: "dynamic" (lebar sesuai volume) | "static" (kotak penuh)
    Hr_Sub_Multi_Mode : str  = "aggregate"  # subplot session saat banyak jam: "aggregate" | "separate"
    Hr_Line_Custom    : bool = False       # gaya garis POC/VAH/VAL kustom
    Hr_POC_Color     : str   = "#FFFF38"
    Hr_POC_Opacity   : float = 0.8
    Hr_POC_Width     : float = 1.5
    Hr_POC_Dash      : str   = "solid"
    Hr_VAH_Color     : str   = "#E089ED"
    Hr_VAH_Opacity   : float = 0.8
    Hr_VAH_Width     : float = 1.5
    Hr_VAH_Dash      : str   = "dot"
    Hr_VAL_Color     : str   = "#96ED89"
    Hr_VAL_Opacity   : float = 0.8
    Hr_VAL_Width     : float = 1.5
    Hr_VAL_Dash      : str   = "dot"
    Hr_Show_Delta      : bool  = True  # delta per segmen di chart
    Hr_Delta_Source    : str   = "candle"
    Hr_FP_Ticks        : int   = 100  # tick footprint di candle
    Hr_FP_Sub_Ticks    : int   = 100  # tick footprint session
    Hr_TPO_Sub_Ticks   : int   = 100
    Hr_VP_Sub_Ticks    : int   = 100
    Hr_Delta_Ticks     : int   = 100
    Hr_Delta_Sub_Ticks : int   = 100
    Hr_VP_Line_Custom  : bool  = False  # gaya garis khusus VP
    Hr_VP_POC_Color    : str   = "#FFFF38"
    Hr_VP_POC_Opacity  : float = 0.8
    Hr_VP_POC_Width    : float = 1.5
    Hr_VP_POC_Dash     : str   = "solid"
    Hr_VP_VAH_Color    : str   = "#E089ED"
    Hr_VP_VAH_Opacity  : float = 0.8
    Hr_VP_VAH_Width    : float = 1.5
    Hr_VP_VAH_Dash     : str   = "dot"
    Hr_VP_VAL_Color    : str   = "#96ED89"
    Hr_VP_VAL_Opacity  : float = 0.8
    Hr_VP_VAL_Width    : float = 1.5
    Hr_VP_VAL_Dash     : str   = "dot"
    Hr_VP_Color_Custom : bool  = False
    Hr_VP_Bull_Color   : str   = "#26A69A"
    Hr_VP_Bear_Color   : str   = "#EF5350"
    Hr_FP_Color_Custom : bool  = False
    Hr_FP_Bull_Color   : str   = "#26A69A"
    Hr_FP_Bear_Color   : str   = "#EF5350"
    Hr_Delta_Color_Custom : bool  = False
    Hr_Delta_Bull_Color: str   = "#26A69A"
    Hr_Delta_Bear_Color: str   = "#EF5350"
    Hr_FP_POC_Color    : str   = "#FFFF38"
    Hr_FP_Text_Size    : int   = 11
    Hr_CVD_Color_Custom : bool  = False
    Hr_CVD_Up_Color    : str   = "#26A69A"
    Hr_CVD_Down_Color  : str   = "#EF5350"
    Hr_CVD_Up_Border      : str   = "#26A69A"
    Hr_CVD_Down_Border    : str   = "#EF5350"
    Hr_CVD_Up_Wick        : str   = "#26A69A"
    Hr_CVD_Down_Wick      : str   = "#EF5350"
    Hr_CVD_Body_Opacity   : float = 0.55
    Hr_CVD_Border_Opacity : float = 1.0
    Hr_CVD_Wick_Opacity   : float = 1.0
    Hr_Gap_Candle      : bool  = True     # profil di samping candle, tidak menimpa
    Hr_Merge_VP_Delta        : bool  = True    # gabung VP + Delta di kiri candle
    Hr_TPO_Form       : str   = "boxes"   # "bars" (histogram) | "boxes" (kotak TPO)
    Hr_View_Candles    : int  = 8    # candle yang tampil sekaligus, 0 = semua
    Hr_Candle_Custom    : bool  = False
    Hr_Candle_Up_Body : str = "#26A69A"
    Hr_Candle_Up_Border : str = "#26A69A"
    Hr_Candle_Up_Wick : str = "#26A69A"
    Hr_Candle_Down_Body : str = "#EF5350"
    Hr_Candle_Down_Border : str = "#EF5350"
    Hr_Candle_Down_Wick : str = "#EF5350"
    Hr_Candle_Body_Opacity : float = 1.0
    Hr_Candle_Border_Opacity : float = 1.0
    Hr_Candle_Wick_Opacity : float = 1.0

    Mn_Show_TPO       : bool = True
    Mn_Combine        : bool = False
    Mn_TPO_Scope      : str  = "segment"   # "segment" | "session"
    Mn_Show_VP        : bool = True
    Mn_VP_Scope       : str  = "segment"   # "segment" | "session"
    Mn_VP_Style       : str  = "bars"     # "bars" | "lines"
    Mn_Show_Footprint : bool = True
    Mn_Show_Subplot   : bool = True
    Mn_Dev_TPO        : bool = False
    Mn_Dev_VP         : bool = False
    Mn_Dev_VP_Bull    : bool = False   # developing VP khusus candle bullish (POC/VAH/VAL)
    Mn_Dev_VP_Bear    : bool = False   # developing VP khusus candle bearish (POC/VAH/VAL)
    Mn_Show_Median    : bool = False   # garis Median TPO per segmen / session
    Mn_Dev_Median     : bool = False   # developing Median TPO
    Mn_VP_Mode        : str  = "total"      # "total" (biasa) | "split" (Bull & Bear terpisah) | "delta"
    Mn_VP_Source      : str  = "candle"     # "candle" (arah candle) | "aggressor" (aggTrades)
    Mn_Show_CVD       : bool = False
    Mn_CVD_Scope      : str  = "session"    # "session" | "segment" (reset per segmen)
    Mn_TPO_Ticks      : int  = 100        # tick per baris TPO (row size = tick dasar simbol x nilai ini)
    Mn_VP_Ticks       : int  = 100        # tick per baris Volume Profile
    Mn_Sub_Footprint  : bool = True    # subplot: footprint Bear|Bull gabungan
    Mn_Sub_TPO        : bool = False   # subplot: Session TPO + POC/VAH/VAL
    Mn_Sub_VP         : bool = False   # subplot: Session Volume Profile + POC/VAH/VAL
    Mn_Sub_Delta      : bool = False   # subplot: Session Volume Delta
    Mn_Multi_Mode     : str  = "aggregate"  # banyak jam terpilih: "aggregate" (gabung) | "separate" (pisah per jam)
    Mn_TF_Min        : int  = 1  # timeframe candle drill dalam menit (bebas 1-1440); indikator mengikuti
    Mn_Imb_Pct       : int  = 300  # threshold imbalance diagonal (%)
    Mn_Imb_Scope      : str   = "segment"  # area imbalance: "segment" | "session"
    Mn_Sub_Imbalance : bool = True  # bintang pada angka imbalance di footprint panel
    Mn_Show_Imb_Zone : bool = True  # kotak zona imbalance di chart harga
    Mn_FP_Style      : str  = "dynamic"  # footprint: "dynamic" (lebar sesuai volume) | "static" (kotak penuh)
    Mn_Sub_Multi_Mode : str  = "aggregate"  # subplot session saat banyak jam: "aggregate" | "separate"
    Mn_Line_Custom    : bool = False       # gaya garis POC/VAH/VAL kustom
    Mn_POC_Color     : str   = "#FFFF38"
    Mn_POC_Opacity   : float = 0.8
    Mn_POC_Width     : float = 1.5
    Mn_POC_Dash      : str   = "solid"
    Mn_VAH_Color     : str   = "#E089ED"
    Mn_VAH_Opacity   : float = 0.8
    Mn_VAH_Width     : float = 1.5
    Mn_VAH_Dash      : str   = "dot"
    Mn_VAL_Color     : str   = "#96ED89"
    Mn_VAL_Opacity   : float = 0.8
    Mn_VAL_Width     : float = 1.5
    Mn_VAL_Dash      : str   = "dot"
    Mn_Show_Delta      : bool  = True  # delta per segmen di chart
    Mn_Delta_Source    : str   = "candle"
    Mn_FP_Ticks        : int   = 100  # tick footprint di candle
    Mn_FP_Sub_Ticks    : int   = 100  # tick footprint session
    Mn_TPO_Sub_Ticks   : int   = 100
    Mn_VP_Sub_Ticks    : int   = 100
    Mn_Delta_Ticks     : int   = 100
    Mn_Delta_Sub_Ticks : int   = 100
    Mn_VP_Line_Custom  : bool  = False  # gaya garis khusus VP
    Mn_VP_POC_Color    : str   = "#FFFF38"
    Mn_VP_POC_Opacity  : float = 0.8
    Mn_VP_POC_Width    : float = 1.5
    Mn_VP_POC_Dash     : str   = "solid"
    Mn_VP_VAH_Color    : str   = "#E089ED"
    Mn_VP_VAH_Opacity  : float = 0.8
    Mn_VP_VAH_Width    : float = 1.5
    Mn_VP_VAH_Dash     : str   = "dot"
    Mn_VP_VAL_Color    : str   = "#96ED89"
    Mn_VP_VAL_Opacity  : float = 0.8
    Mn_VP_VAL_Width    : float = 1.5
    Mn_VP_VAL_Dash     : str   = "dot"
    Mn_VP_Color_Custom : bool  = False
    Mn_VP_Bull_Color   : str   = "#26A69A"
    Mn_VP_Bear_Color   : str   = "#EF5350"
    Mn_FP_Color_Custom : bool  = False
    Mn_FP_Bull_Color   : str   = "#26A69A"
    Mn_FP_Bear_Color   : str   = "#EF5350"
    Mn_Delta_Color_Custom : bool  = False
    Mn_Delta_Bull_Color: str   = "#26A69A"
    Mn_Delta_Bear_Color: str   = "#EF5350"
    Mn_FP_POC_Color    : str   = "#FFFF38"
    Mn_FP_Text_Size    : int   = 11
    Mn_CVD_Color_Custom : bool  = False
    Mn_CVD_Up_Color    : str   = "#26A69A"
    Mn_CVD_Down_Color  : str   = "#EF5350"
    Mn_CVD_Up_Border      : str   = "#26A69A"
    Mn_CVD_Down_Border    : str   = "#EF5350"
    Mn_CVD_Up_Wick        : str   = "#26A69A"
    Mn_CVD_Down_Wick      : str   = "#EF5350"
    Mn_CVD_Body_Opacity   : float = 0.55
    Mn_CVD_Border_Opacity : float = 1.0
    Mn_CVD_Wick_Opacity   : float = 1.0
    Mn_Gap_Candle      : bool  = True     # profil di samping candle, tidak menimpa
    Mn_Merge_VP_Delta        : bool  = True    # gabung VP + Delta di kiri candle
    Mn_TPO_Form       : str   = "boxes"   # "bars" (histogram) | "boxes" (kotak TPO)
    Mn_View_Candles    : int  = 0    # candle yang tampil sekaligus, 0 = semua
    Mn_Candle_Custom    : bool  = False
    Mn_Candle_Up_Body : str = "#26A69A"
    Mn_Candle_Up_Border : str = "#26A69A"
    Mn_Candle_Up_Wick : str = "#26A69A"
    Mn_Candle_Down_Body : str = "#EF5350"
    Mn_Candle_Down_Border : str = "#EF5350"
    Mn_Candle_Down_Wick : str = "#EF5350"
    Mn_Candle_Body_Opacity : float = 1.0
    Mn_Candle_Border_Opacity : float = 1.0
    Mn_Candle_Wick_Opacity : float = 1.0

    
    
    
    @rx.event()
    async def set_Monthly_DF(self):
        
        research_state              = await self.get_state(Research_State)
        target_date                 = research_state.Research_Date_View

        # Ganti hari di bulan yang sama tidak perlu memuat ulang (kecuali file datanya berubah)
        month_key                   = month_data_key(target_date, self.Monthly_Timeframe, self.SYMBOL)
        if month_key == self.Monthly_Key and not self.Monthly_Dataframe.empty:
            return

        self.Monthly_Dataframe_load = True
        yield

        
        try: 
            # Chart bulanan cukup candle harian (futures/1d); 1m dimuat per tanggal yang dipilih.
            # di thread terpisah agar websocket tetap hidup saat membaca / mengunduh data
            df = await asyncio.to_thread(load_month_daily, DATA_DIR_BASE, target_date, self.SYMBOL)
            
            if df.empty:
                print(f"⚠️ Data Kosong untuk {target_date}. Periksa path folder Anda!")
                self.Monthly_Dataframe_load = False
                return

            self.Monthly_Dataframe  = df
            # pertama kali: hari pertama bulan itu. Di Simulasi tidak: di sana klik satu tanggal harus membuka
            # tanggal itu saja, bukan rentang dari tanggal 1.
            if not self.Selected_Days and not self.Figures_Paused:
                self.Selected_Days = self._month_days()[:1]
            self._sync_highlight()
            # dihitung ulang: data yang baru diunduh mengubah daftar file
            self.Monthly_Key        = month_data_key(target_date, self.Monthly_Timeframe, self.SYMBOL)
            
            
        except Exception as e:
            import traceback
            # Traceback akan membantu melihat di baris mana error sebenarnya terjadi
            traceback.print_exc() 
            print(f"\n❌ Gagal set_Monthly_DF OPT : {e}")
    
        self.Monthly_Dataframe_load = False
      
        
    
    def _month_days(self) -> list[str]:
        if self.Monthly_Dataframe.empty:
            return []
        return [t.isoformat() for t in self.Monthly_Dataframe['datetime']]

    def _sync_highlight(self):
        """Tandai di navigator tanggal terpilih yang ada di bulan yang tampil."""
        days = self._month_days()
        self.Session_PointIndex = [days.index(d) for d in self.Selected_Days if d in days]

    @rx.event
    def pause_figures(self):
        """Dipanggil sub-tab Simulasi: pilih tanggal di navigator tanpa menghitung chart Research."""
        self.Figures_Paused = True

    @rx.event
    def sync_coin(self):
        """Ikuti coin aktif dari pemilih coin. Ganti coin = data bulan dan session dimuat ulang untuk coin itu."""
        symbol = coin_store.active()
        if symbol != self.SYMBOL:
            self.SYMBOL = symbol
            self.Monthly_Key = ""
            # tanggal dan data bulan milik coin lama tidak dipakai lagi: chart mulai dari hari pertama bulan yang tampil
            self.Monthly_Dataframe = pd.DataFrame()
            self.Selected_Days = []
            self.Session_PointIndex = []

    @rx.event
    def resume_figures(self):
        """Dipanggil saat halaman Research dibuka: chart Research dihitung lagi untuk tanggal yang terpilih."""
        self.Figures_Paused = False
        if not self.Selected_Days:  # belum ada tanggal (navigator baru dipakai di Simulasi): hari pertama bulan itu
            self.Selected_Days = self._month_days()[:1]
            self._sync_highlight()

    def _selected_starts(self) -> list:
        return [pd.Timestamp(d).tz_convert("Asia/Makassar") for d in self.Selected_Days]

    @rx.event
    def test(self):
        print(f"\n[DEBUG] TESTTT", flush=True)
    
    
    
    
    @rx.event
    def set_session_selection(self, points: list[dict[str, Any]]= []):
        print(f"\n[DEBUG] Sinyal klik masuk! Data: {points}", flush=True)
        
        Catch:list[int] = []
        
        for i in points:
            if i["pointIndex"] not in Catch:
                Catch.append(i["pointIndex"]) 
        
        days  = self._month_days()
        Catch = [i for i in Catch if 0 <= i < len(days)]
        if len(Catch) > 0:
           self.Selected_Days = [days[i] for i in Catch]
           self._sync_highlight()
       
  
        
        print(f"[SESI TERPILIH] 🎯 Index: {self.Session_PointIndex}", flush=True)
    
    @rx.event
    def set_session_selection_date(self, index:int):
        days = self._month_days()
        if not 0 <= index < len(days):
            return
        # pilihan dari bulan lain diganti, pilihan di bulan yang sama di-toggle
        chosen = [d for d in self.Selected_Days if d in days]
        if days[index] in chosen:
            chosen.remove(days[index])
        else:
            chosen.append(days[index])
        self.Selected_Days = chosen
        self._sync_highlight()
        
    @rx.event
    def hover_session_selection_date(self, index:int):
    
        self.Session_PointIndex_hover = [index]
        
        # self.Session_PointIndex = Catch

        
        
        
    @rx.var
    def Monthly_Figure(self) -> go.Figure:
        
        fig = go.Figure()
        
        if self.Monthly_Dataframe.empty: 
            fig = go.Figure()
        
        try:
            df = self.Monthly_Dataframe
            
            print(f"\n[DEBUG] Memuat Monthly_Figure {df.shape}", flush=True)
            
            if df.empty or 'datetime' not in df.columns:
                return numora_loading_chart(msg="⏳ Memuat Data Bulanan...")
            
            
            fig.add_trace(go.Candlestick(
                name    = "Monthly Figure",
                
                x       = df['datetime'], 
                open    = df['open'],   high    = df['high'],   
                low     = df['low'],    close   = df['close'],
                
            ))
            
            fig = numora_template_layout_figure(fig)
            fig = numora_template_style_candleStick_trace(fig)
            
            fig.add_trace(
                    go.Scatter(
                        x=df['datetime'], 
                        y=df['high'], 
                        mode='markers',
                        marker=dict(
                            size=15,
                            color='rgba(255, 255, 255, 0.4)', 
                            symbol='star-dot',
                        ),
                        
                        selectedpoints=self.Session_PointIndex,  
                        
                        unselected=dict(marker=dict(opacity=0)),
                  
                        hoveron='points', 
                        hoverinfo='none',
                        showlegend=False
                    )
                )
            
            fig.add_trace(
                go.Scatter(
                    x=df['datetime'], 
                    y=df['high'], 
                    mode='markers',
                    marker=dict(
                        size=15,
                        color='rgba(255, 255, 255, 0.4)', 
                        symbol='star-dot',
                    ),
                    
                    selectedpoints=self.Session_PointIndex_hover,  
                    
                    unselected=dict(marker=dict(opacity=0)),
                
                    hoveron='points', 
                    hoverinfo='none',
                    showlegend=False
                )
            )
           
            
            # dsiini lanjutkan go Scater
           
            return fig
        
        except Exception as e:
                import traceback
                print(f"\n❌ Gagal memuat OPT : {e}")
                traceback.print_exc()
                
        return fig    
    

    @rx.var
    def Session_Figures(self) -> go.Figure:
        
        # Pastikan state siap dan valid !!!
        if self.Figures_Paused or not self.Selected_Days:
            return numora_loading_chart("Load Session Chart...")
        
        list_df_sessions = [] 
        # 💡 WADAH BARU UNTUK AGGTRADES
        list_df_agg_sessions = [] 

        loop_int  = 4
        loop_time = f'{loop_int}h' 
        
        loop_block_size = loop_int * 60 / 48
        TPO_BLOCK_SIZE = f'{loop_block_size}min'
        TPO_TICKS_PER_ROW = 1000
        
        
        # from numora_quant._quant_core_calculation._1_data_n_research.api import apply_labels

        # result = apply_labels(
        #     symbol="BTCUSDT",
        #     timeframe="1d",
        #     start="2025-01-01",
        #     end="2026-04-30",
        #     labelers=["forward_return", "mp_shape"],
        #     derivative="futures",
        #     offline_only=True,   # langsung pakai parquet, tanpa Binance
        # )
        # print(result["written_files"])

        for start_time in self._selected_starts():
            try:
                end_time    = start_time + pd.Timedelta(hours=24)
                
                # 1. Data 1m 24 jam hari ini saja (Untuk Candlestick Chart Klines)
                df_session_24h  = load_day_1m(DATA_DIR_BASE, start_time, self.SYMBOL)
                
                if df_session_24h.empty:
                    continue

                list_df_sessions.append(df_session_24h)
                
                # =======================================================
                # 💡 2. MEMUAT AGGTRADES HANYA UNTUK HARI YANG DIPILIH
                # =======================================================
                # Ambil tanggal dari start_time (misal: "2026-04-01")
                day_str = start_time.strftime("%Y-%m-%d")
                
                # Rute menuju file aggTrades harian tersebut
                agg_path = DATA_DIR_BASE / self.SYMBOL / "futures" / "aggtrades" / f"{day_str}.parquet"
                
                if agg_path.exists():
                    # Load secepat kilat menggunakan pandas parquet
                    df_agg_day = read_aggtrades(agg_path)
                    
                    # print("df_agg_day",df_agg_day)
                    
                    # Potong rentang waktu agar presisi sejajar dengan Klines
                    mask_agg = (df_agg_day['datetime'] >= start_time) & (df_agg_day['datetime'] < end_time)
                    df_agg_session = df_agg_day.loc[mask_agg].copy()
                    
                    if not df_agg_session.empty:
                        list_df_agg_sessions.append(df_agg_session)
                else:
                    print(f"⚠️ AggTrades untuk {day_str} belum didownload. Jatuh kembali menggunakan estimasi Klines.")
                # =======================================================

            except Exception as e:
                print(f"❌ Skip {start_time}: {e}")
                continue
        
        if not list_df_sessions:
            return numora_loading_chart()
        
        # Gabungkan potongan-potongan hari tersebut (Klines)
        combined_df             = pd.concat(list_df_sessions, ignore_index=True).sort_values('datetime')
        df_resampled, df_ori    = numora_resampler(combined_df , self.Session_Timeframe, "8h", True)
        
        # Gabungkan potongan-potongan hari tersebut (AggTrades)
        combined_agg_df = pd.DataFrame()
        if list_df_agg_sessions:
            combined_agg_df = pd.concat(list_df_agg_sessions, ignore_index=True).sort_values('datetime')
        
        
        
        # Lempar kedua DataFrame ke Deep_Chart
        fig = Deep_Chart(
                DataFrame_Resample  =   df_resampled, 
                DataFrame_Ori       =   df_ori, 
                
                
                DataFrame_AggTrades =   combined_agg_df, # 💡 INJEKSI DATA AGGTRADES KE DALAM DEEP CHART!
                
                Show_Aggression     =   True,
                TPO_Settings        =   dict(
                                            Show            =   True,
                                            Symbol          =   self.SYMBOL,
                                            Block_Size      =   TPO_BLOCK_SIZE,
                                            **indicator_settings(self._opts_Day()),
                                            Imbalance_Pct   =   self.Day_Imb_Pct,
                                            Sub_Imbalance   =   self.Day_Sub_Imbalance,
                                            Show_Imb_Zone   =   self.Day_Show_Imb_Zone,
                                            FP_Style        =   self.Day_FP_Style,
                                            Sub_TPO         =   self.Day_Sub_TPO,
                                            Sub_Footprint   =   self.Day_Sub_Footprint,
                                            Sub_VP          =   self.Day_Sub_VP,
                                            Sub_Delta       =   self.Day_Sub_Delta,
                                            VA_Percentage   =   TPO_VALUE_AREA_PERCENT,
                                            Hours_Segment   =   24,
                                            Show_TPO        =   self.Day_Show_TPO,
                                            Combine_TPO_VP  =   self.Day_Combine,
                                            TPO_Scope       =   self.Day_TPO_Scope,
                                            Show_VP         =   self.Day_Show_VP,
                                            VP_Scope        =   self.Day_VP_Scope,
                                            VP_Style        =   self.Day_VP_Style,
                                            Show_Subplot    =   self.Day_Show_Subplot,
                                            Show_Footprint  =   self.Day_Show_Footprint,
                                            Dev_TPO         =   self.Day_Dev_TPO,
                                            Dev_VP          =   self.Day_Dev_VP,
                                            Dev_VP_Bull     =   self.Day_Dev_VP_Bull,
                                            Dev_VP_Bear     =   self.Day_Dev_VP_Bear,
                                            Show_Median     =   self.Day_Show_Median,
                                            Dev_Median      =   self.Day_Dev_Median,
                                            VP_Mode         =   self.Day_VP_Mode,
                                            VP_Source       =   self.Day_VP_Source,
                                            Show_CVD        =   self.Day_Show_CVD,
                                            CVD_Scope       =   self.Day_CVD_Scope,
                                        )
            )
        
            
        return fig

    @rx.event
    def set_Session_Timeframe(self, tf_str:str = "1m"):
        self.Session_Timeframe = tf_str

    # ------------------------------------------------------------------
    # Drill-down helper: muat kline + aggTrades untuk sesi terpilih,
    # opsional dipotong ke 1 jam (hour) di dalam sesi.
    # ------------------------------------------------------------------
    def _load_drill_window(self, hour=None):
        """hour: None (seluruh hari) | int (1 blok) | list[int] (beberapa blok, boleh tidak berurutan).
        Ukuran blok mengikuti timeframe chart per jam (drill_block_minutes)."""
        if not self.Selected_Days:
            return None, None
        try:
            start_time = self._selected_starts()[0]
        except Exception:
            return None, None
        end_time = start_time + pd.Timedelta(hours=24)
        day_start  = start_time
        hours_sel  = None
        block      = drill_block_minutes(self.Hr_TF_Min)
        if hour is not None:
            hours_sel  = sorted({int(h) for h in ([hour] if isinstance(hour, (int, float)) else hour) if 0 <= int(h) * block < 1440})
            if not hours_sel:
                return None, None
            start_time = day_start + pd.Timedelta(minutes=hours_sel[0] * block)
            end_time   = day_start + pd.Timedelta(minutes=min((hours_sel[-1] + 1) * block, 1440))

        df_full = load_day_1m(DATA_DIR_BASE, day_start, self.SYMBOL)
        if df_full.empty:
            return None, None
        klines  = df_full.loc[(df_full['datetime'] >= start_time) & (df_full['datetime'] < end_time)].copy()
        if hours_sel is not None and len(hours_sel) < (hours_sel[-1] - hours_sel[0] + 1):
            ofs = ((klines['datetime'] - day_start).dt.total_seconds() // (block * 60)).astype(int)
            klines = klines.loc[ofs.isin(hours_sel)]
        if klines.empty:
            return None, None

        agg_df = pd.DataFrame()
        day_str  = day_start.strftime("%Y-%m-%d")
        agg_path = DATA_DIR_BASE / self.SYMBOL / "futures" / "aggtrades" / f"{day_str}.parquet"
        if agg_path.exists():
            df_agg = read_aggtrades(agg_path)
            agg_df = df_agg.loc[(df_agg['datetime'] >= start_time) & (df_agg['datetime'] < end_time)].copy()
            if hours_sel is not None and len(hours_sel) < (hours_sel[-1] - hours_sel[0] + 1) and not agg_df.empty:
                a_ofs  = ((agg_df['datetime'] - day_start).dt.total_seconds() // (block * 60)).astype(int)
                agg_df = agg_df.loc[a_ofs.isin(hours_sel)]
        return klines.sort_values('datetime'), agg_df

    def _opts_Day(self) -> dict:
        """Setting chart Day. Atribut ditulis eksplisit agar Reflex melacak dependensi var."""
        return dict(
            Show_TPO=self.Day_Show_TPO,
            Combine=self.Day_Combine,
            TPO_Scope=self.Day_TPO_Scope,
            Show_VP=self.Day_Show_VP,
            VP_Scope=self.Day_VP_Scope,
            VP_Style=self.Day_VP_Style,
            Show_Footprint=self.Day_Show_Footprint,
            Show_Subplot=self.Day_Show_Subplot,
            Dev_TPO=self.Day_Dev_TPO,
            Dev_VP=self.Day_Dev_VP,
            Dev_VP_Bull=self.Day_Dev_VP_Bull,
            Dev_VP_Bear=self.Day_Dev_VP_Bear,
            Show_Median=self.Day_Show_Median,
            Dev_Median=self.Day_Dev_Median,
            Gap_Candle=self.Day_Gap_Candle,
            Merge_VP_Delta=self.Day_Merge_VP_Delta,
            TPO_Form=self.Day_TPO_Form,
            View_Candles=self.Day_View_Candles,
            VP_Mode=self.Day_VP_Mode,
            VP_Source=self.Day_VP_Source,
            Show_CVD=self.Day_Show_CVD,
            CVD_Scope=self.Day_CVD_Scope,
            TPO_Ticks=self.Day_TPO_Ticks,
            VP_Ticks=self.Day_VP_Ticks,
            Sub_Footprint=self.Day_Sub_Footprint,
            Sub_TPO=self.Day_Sub_TPO,
            Sub_VP=self.Day_Sub_VP,
            Sub_Delta=self.Day_Sub_Delta,
            Multi_Mode=self.Day_Multi_Mode,
            Imb_Pct=self.Day_Imb_Pct,
            Imb_Scope=self.Day_Imb_Scope,
            Sub_Imbalance=self.Day_Sub_Imbalance,
            Show_Imb_Zone=self.Day_Show_Imb_Zone,
            FP_Style=self.Day_FP_Style,
            Sub_Multi_Mode=self.Day_Sub_Multi_Mode,
            Line_Custom=self.Day_Line_Custom,
            POC_Color=self.Day_POC_Color,
            POC_Opacity=self.Day_POC_Opacity,
            POC_Width=self.Day_POC_Width,
            POC_Dash=self.Day_POC_Dash,
            VAH_Color=self.Day_VAH_Color,
            VAH_Opacity=self.Day_VAH_Opacity,
            VAH_Width=self.Day_VAH_Width,
            VAH_Dash=self.Day_VAH_Dash,
            VAL_Color=self.Day_VAL_Color,
            VAL_Opacity=self.Day_VAL_Opacity,
            VAL_Width=self.Day_VAL_Width,
            VAL_Dash=self.Day_VAL_Dash,
            Show_Delta=self.Day_Show_Delta,
            Delta_Source=self.Day_Delta_Source,
            FP_Ticks=self.Day_FP_Ticks,
            FP_Sub_Ticks=self.Day_FP_Sub_Ticks,
            TPO_Sub_Ticks=self.Day_TPO_Sub_Ticks,
            VP_Sub_Ticks=self.Day_VP_Sub_Ticks,
            Delta_Ticks=self.Day_Delta_Ticks,
            Delta_Sub_Ticks=self.Day_Delta_Sub_Ticks,
            VP_Line_Custom=self.Day_VP_Line_Custom,
            VP_POC_Color=self.Day_VP_POC_Color,
            VP_POC_Opacity=self.Day_VP_POC_Opacity,
            VP_POC_Width=self.Day_VP_POC_Width,
            VP_POC_Dash=self.Day_VP_POC_Dash,
            VP_VAH_Color=self.Day_VP_VAH_Color,
            VP_VAH_Opacity=self.Day_VP_VAH_Opacity,
            VP_VAH_Width=self.Day_VP_VAH_Width,
            VP_VAH_Dash=self.Day_VP_VAH_Dash,
            VP_VAL_Color=self.Day_VP_VAL_Color,
            VP_VAL_Opacity=self.Day_VP_VAL_Opacity,
            VP_VAL_Width=self.Day_VP_VAL_Width,
            VP_VAL_Dash=self.Day_VP_VAL_Dash,
            VP_Color_Custom=self.Day_VP_Color_Custom,
            VP_Bull_Color=self.Day_VP_Bull_Color,
            VP_Bear_Color=self.Day_VP_Bear_Color,
            FP_Color_Custom=self.Day_FP_Color_Custom,
            FP_Bull_Color=self.Day_FP_Bull_Color,
            FP_Bear_Color=self.Day_FP_Bear_Color,
            Delta_Color_Custom=self.Day_Delta_Color_Custom,
            Delta_Bull_Color=self.Day_Delta_Bull_Color,
            Delta_Bear_Color=self.Day_Delta_Bear_Color,
            FP_POC_Color=self.Day_FP_POC_Color,
            FP_Text_Size=self.Day_FP_Text_Size,
            CVD_Color_Custom=self.Day_CVD_Color_Custom,
            CVD_Up_Color=self.Day_CVD_Up_Color,
            CVD_Down_Color=self.Day_CVD_Down_Color,
            CVD_Up_Border=self.Day_CVD_Up_Border,
            CVD_Down_Border=self.Day_CVD_Down_Border,
            CVD_Up_Wick=self.Day_CVD_Up_Wick,
            CVD_Down_Wick=self.Day_CVD_Down_Wick,
            CVD_Body_Opacity=self.Day_CVD_Body_Opacity,
            CVD_Border_Opacity=self.Day_CVD_Border_Opacity,
            CVD_Wick_Opacity=self.Day_CVD_Wick_Opacity,
            Candle_Custom=self.Day_Candle_Custom,
            Candle_Up_Body=self.Day_Candle_Up_Body,
            Candle_Up_Border=self.Day_Candle_Up_Border,
            Candle_Up_Wick=self.Day_Candle_Up_Wick,
            Candle_Down_Body=self.Day_Candle_Down_Body,
            Candle_Down_Border=self.Day_Candle_Down_Border,
            Candle_Down_Wick=self.Day_Candle_Down_Wick,
            Candle_Body_Opacity=self.Day_Candle_Body_Opacity,
            Candle_Border_Opacity=self.Day_Candle_Border_Opacity,
            Candle_Wick_Opacity=self.Day_Candle_Wick_Opacity,
        )

    def _opts_Hr(self) -> dict:
        """Setting chart Hr. Atribut ditulis eksplisit agar Reflex melacak dependensi var."""
        return dict(
            Show_TPO=self.Hr_Show_TPO,
            Combine=self.Hr_Combine,
            TPO_Scope=self.Hr_TPO_Scope,
            Show_VP=self.Hr_Show_VP,
            VP_Scope=self.Hr_VP_Scope,
            VP_Style=self.Hr_VP_Style,
            Show_Footprint=self.Hr_Show_Footprint,
            Show_Subplot=self.Hr_Show_Subplot,
            Dev_TPO=self.Hr_Dev_TPO,
            Dev_VP=self.Hr_Dev_VP,
            Dev_VP_Bull=self.Hr_Dev_VP_Bull,
            Dev_VP_Bear=self.Hr_Dev_VP_Bear,
            Show_Median=self.Hr_Show_Median,
            Dev_Median=self.Hr_Dev_Median,
            Gap_Candle=self.Hr_Gap_Candle,
            Merge_VP_Delta=self.Hr_Merge_VP_Delta,
            TPO_Form=self.Hr_TPO_Form,
            View_Candles=self.Hr_View_Candles,
            VP_Mode=self.Hr_VP_Mode,
            VP_Source=self.Hr_VP_Source,
            Show_CVD=self.Hr_Show_CVD,
            CVD_Scope=self.Hr_CVD_Scope,
            TPO_Ticks=self.Hr_TPO_Ticks,
            VP_Ticks=self.Hr_VP_Ticks,
            Sub_Footprint=self.Hr_Sub_Footprint,
            Sub_TPO=self.Hr_Sub_TPO,
            Sub_VP=self.Hr_Sub_VP,
            Sub_Delta=self.Hr_Sub_Delta,
            Multi_Mode=self.Hr_Multi_Mode,
            Imb_Pct=self.Hr_Imb_Pct,
            Imb_Scope=self.Hr_Imb_Scope,
            Sub_Imbalance=self.Hr_Sub_Imbalance,
            Show_Imb_Zone=self.Hr_Show_Imb_Zone,
            FP_Style=self.Hr_FP_Style,
            Sub_Multi_Mode=self.Hr_Sub_Multi_Mode,
            Line_Custom=self.Hr_Line_Custom,
            POC_Color=self.Hr_POC_Color,
            POC_Opacity=self.Hr_POC_Opacity,
            POC_Width=self.Hr_POC_Width,
            POC_Dash=self.Hr_POC_Dash,
            VAH_Color=self.Hr_VAH_Color,
            VAH_Opacity=self.Hr_VAH_Opacity,
            VAH_Width=self.Hr_VAH_Width,
            VAH_Dash=self.Hr_VAH_Dash,
            VAL_Color=self.Hr_VAL_Color,
            VAL_Opacity=self.Hr_VAL_Opacity,
            VAL_Width=self.Hr_VAL_Width,
            VAL_Dash=self.Hr_VAL_Dash,
            Show_Delta=self.Hr_Show_Delta,
            Delta_Source=self.Hr_Delta_Source,
            FP_Ticks=self.Hr_FP_Ticks,
            FP_Sub_Ticks=self.Hr_FP_Sub_Ticks,
            TPO_Sub_Ticks=self.Hr_TPO_Sub_Ticks,
            VP_Sub_Ticks=self.Hr_VP_Sub_Ticks,
            Delta_Ticks=self.Hr_Delta_Ticks,
            Delta_Sub_Ticks=self.Hr_Delta_Sub_Ticks,
            VP_Line_Custom=self.Hr_VP_Line_Custom,
            VP_POC_Color=self.Hr_VP_POC_Color,
            VP_POC_Opacity=self.Hr_VP_POC_Opacity,
            VP_POC_Width=self.Hr_VP_POC_Width,
            VP_POC_Dash=self.Hr_VP_POC_Dash,
            VP_VAH_Color=self.Hr_VP_VAH_Color,
            VP_VAH_Opacity=self.Hr_VP_VAH_Opacity,
            VP_VAH_Width=self.Hr_VP_VAH_Width,
            VP_VAH_Dash=self.Hr_VP_VAH_Dash,
            VP_VAL_Color=self.Hr_VP_VAL_Color,
            VP_VAL_Opacity=self.Hr_VP_VAL_Opacity,
            VP_VAL_Width=self.Hr_VP_VAL_Width,
            VP_VAL_Dash=self.Hr_VP_VAL_Dash,
            VP_Color_Custom=self.Hr_VP_Color_Custom,
            VP_Bull_Color=self.Hr_VP_Bull_Color,
            VP_Bear_Color=self.Hr_VP_Bear_Color,
            FP_Color_Custom=self.Hr_FP_Color_Custom,
            FP_Bull_Color=self.Hr_FP_Bull_Color,
            FP_Bear_Color=self.Hr_FP_Bear_Color,
            Delta_Color_Custom=self.Hr_Delta_Color_Custom,
            Delta_Bull_Color=self.Hr_Delta_Bull_Color,
            Delta_Bear_Color=self.Hr_Delta_Bear_Color,
            FP_POC_Color=self.Hr_FP_POC_Color,
            FP_Text_Size=self.Hr_FP_Text_Size,
            CVD_Color_Custom=self.Hr_CVD_Color_Custom,
            CVD_Up_Color=self.Hr_CVD_Up_Color,
            CVD_Down_Color=self.Hr_CVD_Down_Color,
            CVD_Up_Border=self.Hr_CVD_Up_Border,
            CVD_Down_Border=self.Hr_CVD_Down_Border,
            CVD_Up_Wick=self.Hr_CVD_Up_Wick,
            CVD_Down_Wick=self.Hr_CVD_Down_Wick,
            CVD_Body_Opacity=self.Hr_CVD_Body_Opacity,
            CVD_Border_Opacity=self.Hr_CVD_Border_Opacity,
            CVD_Wick_Opacity=self.Hr_CVD_Wick_Opacity,
            Candle_Custom=self.Hr_Candle_Custom,
            Candle_Up_Body=self.Hr_Candle_Up_Body,
            Candle_Up_Border=self.Hr_Candle_Up_Border,
            Candle_Up_Wick=self.Hr_Candle_Up_Wick,
            Candle_Down_Body=self.Hr_Candle_Down_Body,
            Candle_Down_Border=self.Hr_Candle_Down_Border,
            Candle_Down_Wick=self.Hr_Candle_Down_Wick,
            Candle_Body_Opacity=self.Hr_Candle_Body_Opacity,
            Candle_Border_Opacity=self.Hr_Candle_Border_Opacity,
            Candle_Wick_Opacity=self.Hr_Candle_Wick_Opacity,
        )

    def _opts_Mn(self) -> dict:
        """Setting chart Mn. Atribut ditulis eksplisit agar Reflex melacak dependensi var."""
        return dict(
            Show_TPO=self.Mn_Show_TPO,
            Combine=self.Mn_Combine,
            TPO_Scope=self.Mn_TPO_Scope,
            Show_VP=self.Mn_Show_VP,
            VP_Scope=self.Mn_VP_Scope,
            VP_Style=self.Mn_VP_Style,
            Show_Footprint=self.Mn_Show_Footprint,
            Show_Subplot=self.Mn_Show_Subplot,
            Dev_TPO=self.Mn_Dev_TPO,
            Dev_VP=self.Mn_Dev_VP,
            Dev_VP_Bull=self.Mn_Dev_VP_Bull,
            Dev_VP_Bear=self.Mn_Dev_VP_Bear,
            Show_Median=self.Mn_Show_Median,
            Dev_Median=self.Mn_Dev_Median,
            Gap_Candle=self.Mn_Gap_Candle,
            Merge_VP_Delta=self.Mn_Merge_VP_Delta,
            TPO_Form=self.Mn_TPO_Form,
            View_Candles=self.Mn_View_Candles,
            VP_Mode=self.Mn_VP_Mode,
            VP_Source=self.Mn_VP_Source,
            Show_CVD=self.Mn_Show_CVD,
            CVD_Scope=self.Mn_CVD_Scope,
            TPO_Ticks=self.Mn_TPO_Ticks,
            VP_Ticks=self.Mn_VP_Ticks,
            Sub_Footprint=self.Mn_Sub_Footprint,
            Sub_TPO=self.Mn_Sub_TPO,
            Sub_VP=self.Mn_Sub_VP,
            Sub_Delta=self.Mn_Sub_Delta,
            Multi_Mode=self.Mn_Multi_Mode,
            Imb_Pct=self.Mn_Imb_Pct,
            Imb_Scope=self.Mn_Imb_Scope,
            Sub_Imbalance=self.Mn_Sub_Imbalance,
            Show_Imb_Zone=self.Mn_Show_Imb_Zone,
            FP_Style=self.Mn_FP_Style,
            Sub_Multi_Mode=self.Mn_Sub_Multi_Mode,
            Line_Custom=self.Mn_Line_Custom,
            POC_Color=self.Mn_POC_Color,
            POC_Opacity=self.Mn_POC_Opacity,
            POC_Width=self.Mn_POC_Width,
            POC_Dash=self.Mn_POC_Dash,
            VAH_Color=self.Mn_VAH_Color,
            VAH_Opacity=self.Mn_VAH_Opacity,
            VAH_Width=self.Mn_VAH_Width,
            VAH_Dash=self.Mn_VAH_Dash,
            VAL_Color=self.Mn_VAL_Color,
            VAL_Opacity=self.Mn_VAL_Opacity,
            VAL_Width=self.Mn_VAL_Width,
            VAL_Dash=self.Mn_VAL_Dash,
            Show_Delta=self.Mn_Show_Delta,
            Delta_Source=self.Mn_Delta_Source,
            FP_Ticks=self.Mn_FP_Ticks,
            FP_Sub_Ticks=self.Mn_FP_Sub_Ticks,
            TPO_Sub_Ticks=self.Mn_TPO_Sub_Ticks,
            VP_Sub_Ticks=self.Mn_VP_Sub_Ticks,
            Delta_Ticks=self.Mn_Delta_Ticks,
            Delta_Sub_Ticks=self.Mn_Delta_Sub_Ticks,
            VP_Line_Custom=self.Mn_VP_Line_Custom,
            VP_POC_Color=self.Mn_VP_POC_Color,
            VP_POC_Opacity=self.Mn_VP_POC_Opacity,
            VP_POC_Width=self.Mn_VP_POC_Width,
            VP_POC_Dash=self.Mn_VP_POC_Dash,
            VP_VAH_Color=self.Mn_VP_VAH_Color,
            VP_VAH_Opacity=self.Mn_VP_VAH_Opacity,
            VP_VAH_Width=self.Mn_VP_VAH_Width,
            VP_VAH_Dash=self.Mn_VP_VAH_Dash,
            VP_VAL_Color=self.Mn_VP_VAL_Color,
            VP_VAL_Opacity=self.Mn_VP_VAL_Opacity,
            VP_VAL_Width=self.Mn_VP_VAL_Width,
            VP_VAL_Dash=self.Mn_VP_VAL_Dash,
            VP_Color_Custom=self.Mn_VP_Color_Custom,
            VP_Bull_Color=self.Mn_VP_Bull_Color,
            VP_Bear_Color=self.Mn_VP_Bear_Color,
            FP_Color_Custom=self.Mn_FP_Color_Custom,
            FP_Bull_Color=self.Mn_FP_Bull_Color,
            FP_Bear_Color=self.Mn_FP_Bear_Color,
            Delta_Color_Custom=self.Mn_Delta_Color_Custom,
            Delta_Bull_Color=self.Mn_Delta_Bull_Color,
            Delta_Bear_Color=self.Mn_Delta_Bear_Color,
            FP_POC_Color=self.Mn_FP_POC_Color,
            FP_Text_Size=self.Mn_FP_Text_Size,
            CVD_Color_Custom=self.Mn_CVD_Color_Custom,
            CVD_Up_Color=self.Mn_CVD_Up_Color,
            CVD_Down_Color=self.Mn_CVD_Down_Color,
            CVD_Up_Border=self.Mn_CVD_Up_Border,
            CVD_Down_Border=self.Mn_CVD_Down_Border,
            CVD_Up_Wick=self.Mn_CVD_Up_Wick,
            CVD_Down_Wick=self.Mn_CVD_Down_Wick,
            CVD_Body_Opacity=self.Mn_CVD_Body_Opacity,
            CVD_Border_Opacity=self.Mn_CVD_Border_Opacity,
            CVD_Wick_Opacity=self.Mn_CVD_Wick_Opacity,
            Candle_Custom=self.Mn_Candle_Custom,
            Candle_Up_Body=self.Mn_Candle_Up_Body,
            Candle_Up_Border=self.Mn_Candle_Up_Border,
            Candle_Up_Wick=self.Mn_Candle_Up_Wick,
            Candle_Down_Body=self.Mn_Candle_Down_Body,
            Candle_Down_Border=self.Mn_Candle_Down_Border,
            Candle_Down_Wick=self.Mn_Candle_Down_Wick,
            Candle_Body_Opacity=self.Mn_Candle_Body_Opacity,
            Candle_Border_Opacity=self.Mn_Candle_Border_Opacity,
            Candle_Wick_Opacity=self.Mn_Candle_Wick_Opacity,
        )

    def _drill_figure(self, hour: int | None, timeframe: str, segment_minutes: float, ticks_per_row: int, opts: dict):
        klines, agg_df = self._load_drill_window(hour)
        if klines is None:
            return numora_loading_chart("Pilih sesi harian terlebih dahulu...")
        
        # Timeframe fleksibel: tiap candle = satu segmen indikator (TPO/VP/footprint/developing)
        try:
            segment_minutes = float(str(timeframe).replace("min", ""))
        except ValueError:
            timeframe, segment_minutes = ("60min", 60.0) if hour is None else ("1min", 1.0)
        hours_list = list(hour) if isinstance(hour, (list, tuple)) else ([hour] if hour is not None else [])
        df_resampled, df_ori = numora_resampler(klines, timeframe, "8h", True)
        block = drill_block_minutes(self.Hr_TF_Min)
        fig = Deep_Chart(
            DataFrame_Resample  = df_resampled,
            DataFrame_Ori       = df_ori,
            DataFrame_AggTrades = agg_df,
            Show_Aggression     = False,
            TPO_Settings        = dict(
                Show            = True,
                Symbol          = self.SYMBOL,
                Block_Size      = f"{max(segment_minutes / 48, 1.0)}min",
                **indicator_settings(opts),
                Imbalance_Pct    = opts.get("Imb_Pct", 300),
                Sub_Imbalance    = opts.get("Sub_Imbalance", True),
                Show_Imb_Zone    = opts.get("Show_Imb_Zone", True),
                FP_Style         = opts.get("FP_Style", "dynamic"),
                Sub_Separate     = bool(opts.get("Sub_Multi_Mode") == "separate" and hour is not None),
                Sub_Groups       = (len(hours_list) if hour is not None else 1),
                Block_Minutes    = block,
                Session_Minutes  = (float(block) if (opts.get("Multi_Mode") == "separate" and hour is not None) else None),
                Sub_Footprint    = opts.get("Sub_Footprint", True),
                Sub_TPO          = opts.get("Sub_TPO", False),
                Sub_VP           = opts.get("Sub_VP", False),
                Sub_Delta        = opts.get("Sub_Delta", False),
                VA_Percentage   = TPO_VALUE_AREA_PERCENT,
                Hours_Segment   = 24,
                Segment_Minutes = segment_minutes,
                # Setting per chart (Hr_ / Mn_) + footprint per candle
                Show_TPO            = opts["Show_TPO"],
                Combine_TPO_VP      = opts["Combine"],
                TPO_Scope           = opts["TPO_Scope"],
                Show_VP             = opts["Show_VP"],
                VP_Scope            = opts["VP_Scope"],
                VP_Style            = opts["VP_Style"],
                Footprint_On_Candle = True,
                Show_Footprint      = opts["Show_Footprint"],
                Show_Subplot        = opts["Show_Subplot"],
                Dev_TPO             = opts["Dev_TPO"],
                Dev_VP              = opts["Dev_VP"],
                Dev_VP_Bull         = opts.get("Dev_VP_Bull", False),
                Dev_VP_Bear         = opts.get("Dev_VP_Bear", False),
                Show_Median         = opts.get("Show_Median", False),
                Dev_Median          = opts.get("Dev_Median", False),
                VP_Mode             = opts["VP_Mode"],
                VP_Source           = opts["VP_Source"],
                Show_CVD            = opts["Show_CVD"],
                CVD_Scope           = opts["CVD_Scope"],
            ),
        )
        if hour is None:
            # posisi bintang tiap blok; digambar di browser (assets/numora_block_star.js)
            day_start = self._selected_starts()[0]
            ofs  = ((klines["datetime"] - day_start).dt.total_seconds() // (block * 60)).astype(int)
            fig.update_layout(meta={"blocks": {
                str(i): [(day_start + pd.Timedelta(minutes=i * block)).strftime("%Y-%m-%d %H:%M:%S"), float(high)]
                for i, high in klines.groupby(ofs)["high"].max().items()}})
        return fig

    @rx.var
    def Block_Buttons(self) -> list[dict]:
        return drill_blocks(self.Hr_TF_Min)

    @rx.var
    def Block_Label(self) -> str:
        m = drill_block_minutes(self.Hr_TF_Min)
        return "Jam:" if m == 60 else f"Blok {m} menit:"

    @rx.var
    def Hour_Figures(self) -> go.Figure:
        """Chart per jam untuk sesi terpilih: candle 1H + footprint/VP tiap jam."""
        if self.Figures_Paused:
            return numora_loading_chart("Load Session Chart...")
        return self._drill_figure(None, f"{self.Hr_TF_Min}min", 60.0, 100, self._opts_Hr())

    @rx.var
    def Minute_Figures(self) -> go.Figure:
        """Chart per menit untuk jam terpilih: candle 1m + footprint/VP tiap menit."""
        if self.Figures_Paused or not self.Drill_Hours:
            return numora_loading_chart("Klik salah satu nomor atau candle di chart per jam...")
        return self._drill_figure(self.Drill_Hours, f"{self.Mn_TF_Min}min", 1.0, 100, self._opts_Mn())

    _BOOL_OPTS = ("Show_TPO", "Combine", "Show_VP", "Show_Delta", "Dev_TPO", "Dev_VP", "Dev_VP_Bull", "Dev_VP_Bear", "Show_Median", "Dev_Median",
                  "Line_Custom", "VP_Line_Custom", "VP_Color_Custom", "FP_Color_Custom", "Delta_Color_Custom", "CVD_Color_Custom",
                  "Sub_Footprint", "Sub_TPO", "Sub_VP", "Sub_Delta", "Show_CVD", "Show_Footprint", "Show_Subplot", "Sub_Imbalance", "Show_Imb_Zone", "Candle_Custom",
                  "Gap_Candle", "Merge_VP_Delta")
    _INT_OPTS = ("TPO_Ticks", "VP_Ticks", "FP_Ticks", "Delta_Ticks", "TPO_Sub_Ticks", "VP_Sub_Ticks", "FP_Sub_Ticks", "Delta_Sub_Ticks",
                 "TF_Min", "Imb_Pct", "FP_Text_Size", "View_Candles")
    _INT_RANGE = {"View_Candles": (0, 1440), "TF_Min": (1, 1440), "Imb_Pct": (100, 2000), "FP_Text_Size": (7, 18)}
    _FLOAT_OPTS = {f"{p}{k}_{a}": r for p in ("", "VP_") for k in ("POC", "VAH", "VAL")
                   for a, r in (("Opacity", (0.05, 1.0)), ("Width", (0.5, 6.0)))}
    _FLOAT_OPTS.update({f"{c}_{k}_Opacity": (0.0, 1.0) for c in ("Candle", "CVD") for k in ("Body", "Border", "Wick")})
    _COLOR_OPTS = ("POC_Color", "VAH_Color", "VAL_Color", "VP_POC_Color", "VP_VAH_Color", "VP_VAL_Color",
                   "VP_Bull_Color", "VP_Bear_Color", "FP_Bull_Color", "FP_Bear_Color", "FP_POC_Color",
                   "Delta_Bull_Color", "Delta_Bear_Color", "CVD_Up_Color", "CVD_Down_Color",
                   *(f"CVD_{k}_{p}" for k in ("Up", "Down") for p in ("Border", "Wick")),
                   *(f"Candle_{k}_{p}" for k in ("Up", "Down") for p in ("Body", "Border", "Wick")))
    _TEXT_OPTS = {"TPO_Form": ("bars", "boxes"), "TPO_Scope": ("segment", "session"), "VP_Scope": ("segment", "session"), "VP_Style": ("bars", "lines"),
                  "VP_Mode": ("total", "split", "delta"), "VP_Source": ("aggressor", "candle"), "CVD_Scope": ("session", "segment"),
                  "Delta_Source": ("aggressor", "candle"), "Imb_Scope": ("segment", "session"),
                  "Multi_Mode": ("aggregate", "separate"), "FP_Style": ("dynamic", "static"), "Sub_Multi_Mode": ("aggregate", "separate"),
                  **{f"{p}{k}_Dash": _DASH_CHOICES for p in ("", "VP_") for k in ("POC", "VAH", "VAL")}}

    def _settings_dict(self) -> dict:
        out = {}
        for p in ("Day", "Hr", "Mn"):
            for o in self._BOOL_OPTS + tuple(self._TEXT_OPTS) + self._INT_OPTS + tuple(self._FLOAT_OPTS) + self._COLOR_OPTS:
                out[f"{p}_{o}"] = getattr(self, f"{p}_{o}")
        return out

    def _autosave(self):
        if self.Auto_Save == "True":
            self.Saved_Settings = json.dumps(self._settings_dict())

    def _apply_opt(self, name: str, value) -> bool:
        """Validasi lalu terapkan satu opsi chart. name = '<Day|Hr|Mn>_<Opsi>'. True bila diterima."""
        prefix, _, opt = str(name).partition("_")
        if prefix not in ("Day", "Hr", "Mn"):
            return False
        if opt in self._BOOL_OPTS:
            ok = isinstance(value, bool)
        elif opt in self._TEXT_OPTS:
            ok = value in self._TEXT_OPTS[opt]
        elif opt in self._INT_OPTS:
            lo, hi = self._INT_RANGE.get(opt, (1, 100000))
            ok = isinstance(value, int) and not isinstance(value, bool) and lo <= value <= hi
        elif opt in self._FLOAT_OPTS:
            lo, hi = self._FLOAT_OPTS[opt]
            ok = isinstance(value, (int, float)) and not isinstance(value, bool) and lo <= float(value) <= hi
            value = float(value) if ok else value
        elif opt in self._COLOR_OPTS:
            ok = isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", value) is not None
        else:
            ok = False
        if ok:
            if name == "Hr_TF_Min" and self.Drill_Hours:
                self.Drill_Hours = remap_blocks(self.Drill_Hours, self.Hr_TF_Min, value)
            setattr(self, name, value)
        return ok

    @rx.event
    def save_Settings(self):
        """Simpan semua setting chart (hari, jam, menit) ke cookie."""
        self.Saved_Settings  = json.dumps(self._settings_dict())
        self.Settings_Notice = "Setting tersimpan di browser"

    @rx.event
    def load_Settings(self):
        """Muat setting tersimpan (dipanggil saat chart dimuat). Nilai tidak valid diabaikan."""
        self.Settings_Open = ""   # halaman baru dimuat: dock tertutup
        raw = self.Saved_Settings or self.Legacy_Settings
        if not raw:
            return
        try:
            data = json.loads(raw)
        except Exception:
            return
        for name, value in upgrade_settings(data).items():
            self._apply_opt(name, value)

    @rx.event
    def reset_Settings(self):
        """Hapus cookie dan kembalikan semua setting ke bawaan."""
        d = Chart_State.get_fields()
        for name in self._settings_dict():
            fld = d.get(name)
            if fld is not None:
                setattr(self, name, fld.default)
        self.Saved_Settings  = ""
        self.Legacy_Settings = ""
        self.Drill_Hours     = []
        self.Settings_Notice = "Setting dikembalikan ke bawaan"

    @rx.event
    def set_Auto_Save(self, value: bool):
        self.Auto_Save = "True" if value else "False"
        if value:
            self.Saved_Settings = json.dumps(self._settings_dict())

    @rx.event
    def toggle_Settings(self, prefix: str):
        """Buka panel setting sebuah chart; klik lagi untuk menutup."""
        self.Settings_Open = "" if self.Settings_Open == prefix else prefix

    @rx.event
    def set_Session_Show(self, name: str, value: bool):
        """Show Session: menyalakan panel kanan bila sedang mati."""
        if self._apply_opt(name, bool(value)):
            if value:
                setattr(self, name.partition("_")[0] + "_Show_Subplot", True)
            self._autosave()

    @rx.event
    def toggle_Opt(self, name: str):
        """Hidup/matikan opsi boolean sebuah chart. name = '<Day|Hr|Mn>_<Opsi>'."""
        prefix, _, opt = name.partition("_")
        if prefix in ("Day", "Hr", "Mn") and opt in ("Show_TPO", "Combine", "Show_VP", "Dev_TPO", "Dev_VP", "Dev_VP_Bull", "Dev_VP_Bear", "Show_Median", "Dev_Median", "Sub_Footprint", "Sub_TPO", "Sub_VP", "Sub_Delta", "Show_CVD",
                                                      "Show_Footprint", "Show_Subplot"):
            setattr(self, name, not getattr(self, name))
            self._autosave()

    @rx.event
    def set_Opt_Bool(self, name: str, value: bool):
        """Set eksplisit opsi boolean (dipakai switch). name = '<Day|Hr|Mn>_<Opsi>'."""
        if self._apply_opt(name, bool(value)):
            self._autosave()

    @rx.event
    def set_Opt(self, name: str, value: str):
        """Atur opsi teks sebuah chart (VP_Scope, VP_Style, Multi_Mode, bentuk garis, ...)."""
        if self._apply_opt(name, value):
            self._autosave()

    @rx.event
    def set_Opt_Float(self, name: str, value: str):
        """Atur opsi angka desimal (opacity, ketebalan garis)."""
        try:
            v = float(value)
        except (TypeError, ValueError):
            return
        if self._apply_opt(name, v):
            self._autosave()

    @rx.event
    def set_Opt_Color(self, name: str, value: str):
        """Atur warna garis (format #RRGGBB)."""
        if self._apply_opt(name, value):
            self._autosave()

    @rx.event
    def set_Opt_Int(self, name: str, value: str):
        """Atur tick per baris TPO / VP sebuah chart (1 - 100000)."""
        prefix, _, opt = name.partition("_")
        try:
            v = int(float(value))
        except (TypeError, ValueError):
            return
        if self._apply_opt(name, v):
            self._autosave()

    @rx.event
    def set_Drill_Hour(self, hour: int = 0):
        """Pilih satu jam saja (mengganti pilihan sebelumnya)."""
        self.Drill_Hour  = int(hour)
        self.Drill_Hours = [int(hour)]

    @rx.event
    def toggle_Drill_Hour(self, hour: int = 0):
        """Tambah / lepas satu jam dari pilihan (multi-select)."""
        h = int(hour)
        cur = list(self.Drill_Hours)
        if h in cur:
            cur.remove(h)
        else:
            cur.append(h)
        self.Drill_Hours = sorted(cur)
        self.Drill_Hour  = self.Drill_Hours[-1] if self.Drill_Hours else -1

    @rx.event
    def set_Drill_Range(self, start: int = 0, end: int = 23):
        """Pilih rentang jam berurutan, mis. 14 sampai 17."""
        last = len(drill_blocks(self.Hr_TF_Min)) - 1
        a, b = sorted((max(0, min(last, int(start))), max(0, min(last, int(end)))))
        self.Drill_Hours = list(range(a, b + 1))
        self.Drill_Hour  = b

    @rx.event
    def clear_Drill_Hours(self):
        self.Drill_Hours = []
        self.Drill_Hour  = -1

    @rx.event
    def set_Drill_Hour_from_click(self, points: list[dict[str, Any]] = []):
        """Klik candle/footprint pada chart per jam -> pilih jam tersebut."""
        try:
            if not points or not self.Selected_Days:
                return
            start = self._selected_starts()[0]
            x     = pd.to_datetime(points[0]["x"])
            if getattr(start, "tzinfo", None) is not None:
                start = start.tz_localize(None) if hasattr(start, "tz_localize") else start.replace(tzinfo=None)
            if getattr(x, "tzinfo", None) is not None:
                x = x.tz_localize(None)
            # ujung kotak footprint bisa sedikit di luar candle: bulatkan ke candle terdekat
            candle = round((x - start).total_seconds() / (self.Hr_TF_Min * 60)) * self.Hr_TF_Min
            block  = int(candle // drill_block_minutes(self.Hr_TF_Min))
            if 0 <= candle < 1440:
                self.Drill_Hour = block
                self.Drill_Hours = [block]
        except Exception as e:
            print(f"[DRILL] klik jam gagal: {e}", flush=True)


def TimeFrame() -> rx.components:
    
    TimeFrameList: dict[str, str] = {
        "1m": "1min",
        "3m": "3min",
        "5m": "5min",
        "15m": "15min",
        "30m": "30min",
        "1H": "60min",
        "2H": "120min",
        "4H": "240min",
        "6H": "360min",
        "8H": "480min",
        "12H": "720min",
    }
    
    return rx.flex(
        rx.foreach(
            TimeFrameList,
            lambda item, index :rx.button(
                item[0],
                variant="soft",
                
                on_click=Chart_State.set_Session_Timeframe(item[1])
            )
        ),
        spacing="2",
        padding="10px"
    )
    
    
def Chart_Options(prefix: str, label: str = "") -> rx.Component:
    """Tombol + ringkasan setting SATU chart. prefix: "Day" | "Hr" | "Mn"."""
    return settings_bar(Chart_State, prefix, label)


def Hour_Selector() -> rx.Component:
    """Pilih jam untuk chart per menit. Klik beberapa jam untuk digabung."""
    return rx.vstack(
        rx.flex(
            rx.text(Chart_State.Block_Label, size="2"),
            rx.foreach(
                Chart_State.Block_Buttons,
                lambda b: rx.button(
                    b["i"].to(int),
                    size="1",
                    variant=rx.cond(Chart_State.Drill_Hours.contains(b["i"].to(int)), "solid", "soft"),
                    on_click=Chart_State.toggle_Drill_Hour(b["i"].to(int)),
                    title=b["title"],
                    custom_attrs={
                        "data-numora-block": b["i"],
                        "data-selected": rx.cond(Chart_State.Drill_Hours.contains(b["i"].to(int)), "1", "0"),
                    },
                ),
            ),
            spacing="1",
            wrap="wrap",
            align="center",
        ),
        rx.flex(
            rx.text("Pilih cepat:", size="1", color_scheme="gray"),
            rx.button("Semua", size="1", variant="outline", on_click=Chart_State.set_Drill_Range(0, 1439)),
            rx.button("Hapus", size="1", variant="outline", color_scheme="gray", on_click=Chart_State.clear_Drill_Hours),
            spacing="1",
            wrap="wrap",
            align="center",
        ),
        spacing="2",
        padding="10px",
        align="start",
    )


def Drill_Charts() -> rx.Component:
    """Chart turunan dari hari terpilih: per jam, lalu per menit."""
    box_style = dict(
        border="1px solid #2b2b43", padding="0", border_radius="8px",
        overflow="hidden", margin_top="12px", width="100%",
    )
    return rx.fragment(
        rx.box(
            rx.text("Per jam (timeframe bisa diubah; footprint + VP per candle). Klik candle untuk turun ke per menit.",
                    size="2", padding="10px"),
            Chart_Options("Hr", "chart per jam"),
            rx.plotly(
                data=Chart_State.Hour_Figures,
                height="700px", width="100%",
                on_click=lambda pts: Chart_State.set_Drill_Hour_from_click(pts),
                config={"scrollZoom": False, "displaylogo": False},
            ),
            id="numora-hr-chart",
            **box_style,
        ),
        rx.script(src="/numora_block_star.js"),
        rx.box(
            rx.text("Per menit (timeframe bisa diubah; footprint + VP per candle) untuk nomor terpilih. Ukuran tiap nomor mengikuti candle chart per jam (minimal 15 menit).",
                    size="2", padding="10px"),
            Hour_Selector(),
            Chart_Options("Mn", "chart per menit"),
            rx.plotly(
                data=Chart_State.Minute_Figures,
                height="650px", width="100%",
                config={"scrollZoom": False, "displaylogo": False},
            ),
            **box_style,
        ),
        key="Drill_Charts",
    )


def Session_Chart() ->rx.Component:
    return rx.fragment(
        
            rx.box(
                Chart_Options("Day", "chart hari"),
                TimeFrame(),
                rx.plotly(
                    data=Chart_State.Session_Figures,
                    height="600px", # Dipertinggi sedikit karena banyak data
                    width="100%",
                ),
                on_mount=Chart_State.load_Settings,
                border="1px solid #2b2b43",
                padding="0",
                border_radius="8px",
                overflow="hidden",
                # margin_bottom="4"
            ),
            Drill_Charts(),
            settings_dock(Chart_State),
        
        key="Session_Chart"
    )
    
    
    
def Monthly_Chart(on_pick: Any = None) ->rx.Component:
    """`on_pick`: kejadian tambahan sesudah candle diklik (dipakai sub-tab Simulasi). None = tanpa tambahan."""
    def picked(points):
        chosen = Chart_State.set_session_selection(points)
        return chosen if on_pick is None else [chosen, on_pick]

    return rx.fragment(
      
        Container_Template_Chart(
            rx.plotly(
                data=Chart_State.Monthly_Figure,
                width="100%",
                height="100%",
                # selection_mode="points",
                on_click = lambda Test :  picked(Test),
                on_selected= lambda Test :  picked(Test),
                # on_hover = Chart_State.set_session_selection,
                # on_selecting = Chart_State.set_session_selection,
                
                config={
                    "scrollZoom": True,
                    "displaylogo": False,
                },
            ),
        ),

        on_mount=Chart_State.set_Monthly_DF,
        key="Main_Chart"
    )
    
    
def Container_Template_Chart(content:rx.Component= rx.fragment(key="Null"))->rx.Component:
    return rx.box(
               
        rx.box(
            rx.hstack(
                rx.spinner(loading=True, size="3"),
                rx.text("Loading . . .", margin="auto"),
            ),
            
            rx.cond(
                Chart_State.Monthly_Dataframe_load,
                
                rx.el.style("""

                    .load_shimmer {
                        animation: shimmer 0.3s ease forwards;
                        translate: 0 -100%;
                    }
                    
                    @keyframes shimmer {
                        from {
                            translate: 0 -100%;
                        }
                        to {
                            translate: 0 0;
                        }
                    }

                """), 
                
                rx.el.style("""
                    
                    .load_shimmer {
                        animation: shimmer_back 0.3s ease 0.5s forwards;
                        translate: 0 0;
                    }

                    @keyframes shimmer_back {
                        0% {
                            translate: 0 0;
                        }
                        100% {
                            translate: 0 100%;
                        }
                        
                    }

                """), 
            ),
            
            
            class_name="load_shimmer",
   
            backdrop_filter = "blur(5px)",
            border          = "1px solid rgba(255, 255, 255, 0.2)",
            box_shadow      = "0 4px 30px rgba(0, 0, 0, 0.1)",
            
            z_index         = 100,  
            position        = "absolute",   
            width           = "100%",
            height          = "100%",
            # display         = rx.cond(Chart_State.Monthly_Dataframe_load,"grid", "none"),
            display         = "grid",
            place_items     = "center",
            
            
            
        ),
        content, 
    
        width           = "100%",
        height          = "100%",
        border          = "1px solid #2b2b43",
        padding         = "0",
        overflow        = "hidden",
        position        = "relative",
        border_radius   = "8px",
        z_index         = 1,  
        box_shadow      = "rgba(0, 0, 0, 0.24) 0px 3px 8px", # revisi
        background      = "#131722",

        display         = "grid",
        align_items     = "stretch",
    )
   