"""
TPO compute primitives — extracted dari tpo.py original tanpa mengubah logika.

Fungsi yang ada di sini:
    - Segmented_TPO   : memecah session 24h jadi block-block TPO
    - Ultra_TPO       : engine inti TPO + VP per-segment dengan developing values
    - Generate_Value_Area : POC → VAH/VAL expansion (Steidlmayer)

Catatan:
    Logic 100% identik dengan tpo.py asli (baris 1-305).
    File ini dipanggil oleh tpo.py (yang tetap exist sebagai shim re-export).
"""

# === Imports (compute-only, no Plotly) ===
import hashlib
import threading
from collections import OrderedDict

import pandas as pd
import string  # noqa: F401  (dipertahankan untuk parity dengan original)
import numpy as np

# resample_dataframe masih dibutuhkan untuk parity dengan original tpo.py.
# Lokasi modul akan dipindah di Tahap 3 (parquet_store refactor).
try:
    from numora_quant._quant_core_visual._1_data_n_research._components.data_cmp.data_cmp_helper.parquete_manager import (
        resample_dataframe,
    )
except ImportError:  # pragma: no cover
    resample_dataframe = None  # akan diisi saat io/parquet_store siap

# Helper price-level — pakai modul snake_case yang sudah di-copy ke folder ini.
from .price_level import (
    calculate_value_area,
    create_price_bins,
    get_row_size,
)



def segment_block_minutes(segment_minutes: float) -> float:
    """Lebar satu blok TPO (menit) untuk sebuah segmen.

    Aturan lama: segmen dibagi 48 blok (24h -> 30 menit, 4h -> 5 menit).
    Untuk segmen pendek (< 1.5 menit per blok, mis. 1H, 15m, 1m) dipakai
    1 menit, karena data dasar adalah kline 1 menit.
    """
    block = float(segment_minutes) / 48.0
    return block if block >= 1.5 else 1.0


def session_median(high: float, low: float) -> float:
    """Median session = titik tengah range harga: (High - Low) / 2 + Low."""
    return (high - low) / 2 + low


# --------------------------------------------------------------------------
# Cache hasil Segmented_TPO. Mengubah tampilan (warna, garis, footprint, zona,
# subplot) tidak perlu menghitung ulang profil selama data dan tick-nya sama.
# --------------------------------------------------------------------------
_SEGMENT_CACHE: "OrderedDict[tuple, list]" = OrderedDict()
_AGG_CACHE: "OrderedDict[tuple, pd.DataFrame]" = OrderedDict()
_SEGMENT_CACHE_MAX = 24
_AGG_CACHE_MAX = 2
_CACHE_LOCK = threading.Lock()


def _fingerprint(df, columns: tuple) -> tuple:
    """Sidik jari isi data: jumlah baris, waktu awal/akhir, dan hash kolom yang dipakai."""
    if df is None or df.empty:
        return (0,)
    cols = [c for c in columns if c in df.columns]
    digest = hashlib.sha1()
    for c in cols:
        values = df[c]
        digest.update(f"{c}:{values.dtype}".encode())          # tipe & zona waktu ikut dibedakan
        if isinstance(values.dtype, pd.CategoricalDtype):
            digest.update(repr(list(values.cat.categories)).encode())
            digest.update(np.ascontiguousarray(values.cat.codes.to_numpy()))
        elif values.dtype.kind == "M":
            digest.update(np.ascontiguousarray(values.array.asi8))
        elif values.dtype.kind in "biuf":
            digest.update(np.ascontiguousarray(values.to_numpy()))
        else:
            digest.update(pd.util.hash_pandas_object(values, index=False).to_numpy())
    return (len(df), digest.hexdigest())


def _cache_get(cache: OrderedDict, key):
    with _CACHE_LOCK:
        if key in cache:
            cache.move_to_end(key)
            return cache[key]
    return None


def _cache_put(cache: OrderedDict, key, value, maxsize: int):
    with _CACHE_LOCK:
        cache[key] = value
        cache.move_to_end(key)
        while len(cache) > maxsize:
            cache.popitem(last=False)


def _prepare_agg(df_aggTrades: pd.DataFrame, key: tuple) -> pd.DataFrame:
    """aggTrades ringkas: konversi is_buyer_maker -> volume Bear/Bull cukup sekali."""
    cached = _cache_get(_AGG_CACHE, key)
    if cached is not None:
        return cached
    maker_str = df_aggTrades['is_buyer_maker'].astype(str).str.lower()
    quantity = df_aggTrades['quantity'].to_numpy()
    out = pd.DataFrame({
        'datetime': df_aggTrades['datetime'].array,
        'price'   : df_aggTrades['price'].to_numpy(),
        'quantity': quantity,
        'vol_bear': np.where(maker_str.isin(['true', '1', 't']), quantity, 0.0),
        'vol_bull': np.where(maker_str.isin(['false', '0', 'f']), quantity, 0.0),
    })
    _cache_put(_AGG_CACHE, key, out, _AGG_CACHE_MAX)
    return out


def Segmented_TPO(df_Session: pd.DataFrame, symbol: str, block_size: str, ticks_per_row: int, va_percent: int, hours:int=24, df_aggTrades:pd.DataFrame=None, minutes: float | None = None, dev_split: bool = False)->list[dict]:
    """Pecah sesi menjadi segmen TPO/VP/Footprint.

    Args:
        hours  : panjang segmen dalam jam (maks 24). Perilaku lama.
        minutes: panjang segmen dalam menit (drill-down: 60 = per jam,
                 15 = per 15 menit, 1 = per menit). Kalau diisi, menimpa `hours`.
    """
    key_agg = _fingerprint(df_aggTrades, ('datetime', 'price', 'quantity', 'is_buyer_maker'))
    key = (symbol, block_size, ticks_per_row, va_percent, hours, minutes, dev_split, key_agg,
           _fingerprint(df_Session, ('datetime', 'open', 'high', 'low', 'close', 'volume')))
    results = _cache_get(_SEGMENT_CACHE, key)
    if results is None:
        if df_aggTrades is not None and not df_aggTrades.empty:
            df_aggTrades = _prepare_agg(df_aggTrades, key_agg)
        results = _compute_segments(df_Session, symbol, block_size, ticks_per_row, va_percent,
                                    hours, df_aggTrades, minutes, dev_split)
        _cache_put(_SEGMENT_CACHE, key, results, _SEGMENT_CACHE_MAX)
    # salinan dangkal: pemanggil boleh mengganti isi dict tanpa merusak cache
    return [dict(item) for item in results]


def _compute_segments(df_Session, symbol, block_size, ticks_per_row, va_percent, hours, df_aggTrades, minutes, dev_split) -> list[dict]:
    if minutes is not None:
        segment_minutes = max(1.0, min(float(minutes), 24 * 60.0))
    else:
        if(hours > 24):
            hours = 24
        segment_minutes = float(hours) * 60.0
  
    tpo_results = []
    agg_sorted  = (df_aggTrades is not None and not df_aggTrades.empty
                   and df_aggTrades['datetime'].is_monotonic_increasing)
    loop_time   = f'{segment_minutes}min'

    loop_block_size = f'{segment_block_minutes(segment_minutes)}min'
    
    start_time  = df_Session.iloc[0]['datetime']
    end_time    = df_Session.iloc[-1]['datetime']
    
    # end_time    = start_time + pd.Timedelta(hours=72) alternatif
    
    current_tpo_start = start_time
    delta_loop = pd.Timedelta(loop_time)
    
    

  
    while current_tpo_start < end_time:
        current_tpo_end = current_tpo_start + delta_loop
        
        # print("current_tpo_start", current_tpo_start, "current_tpo_end", current_tpo_end, flush=True)
        
        mask_chunk               = (df_Session['datetime'] >= current_tpo_start) & (df_Session["datetime"] < current_tpo_end)
        df_chunk:pd.DataFrame    = df_Session.loc[mask_chunk]

        # Jika di jam ini ada data candle, buatkan TPO-nya
        if not df_chunk.empty:
            
            chunk_agg_copy = pd.DataFrame()
            if df_aggTrades is not None and not df_aggTrades.empty:
                if agg_sorted:
                    lo = df_aggTrades['datetime'].searchsorted(current_tpo_start, side='left')
                    hi = df_aggTrades['datetime'].searchsorted(current_tpo_end, side='left')
                    chunk_agg_copy = df_aggTrades.iloc[lo:hi]
                else:
                    mask_agg = (df_aggTrades['datetime'] >= current_tpo_start) & (df_aggTrades['datetime'] < current_tpo_end)
                    chunk_agg_copy = df_aggTrades.loc[mask_agg]
            
            tpo = Ultra_TPO(df_chunk, symbol, loop_block_size, ticks_per_row, va_percent, chunk_agg_copy, dev_split)
            # Simpan VP versi CANDLE (bullish -> sisi Bull, bearish -> sisi Bear)
            # sebelum nilai aggTrades menimpa VP_Values_Bull/Bear di bawah.
            candle_bull = dict(tpo.get('VP_Values_Bull', {}))
            candle_bear = dict(tpo.get('VP_Values_Bear', {}))
            
            # ====================================================================
            # 💡 INJEKSI AGGTRADES (MENGIKUTI CETAKAN KEYS DARI ULTRA_TPO!)
            # ====================================================================
            
            if df_aggTrades is not None and not df_aggTrades.empty:
                chunk_agg = chunk_agg_copy
                
                # print(current_tpo_start, flush=True)
                
                if not chunk_agg.empty:
                    row_size = int(get_row_size(symbol, ticks_per_row))
                    chunk_agg = chunk_agg.copy()
                    
                    # 1. Bulatkan harga aggTrades agar BISA DICOCOKKAN dengan keys Ultra_TPO
                    chunk_agg['matched_key'] = (np.ceil(chunk_agg['price'] / row_size) * row_size).astype(int)
                    
                    # 2. vol_bear / vol_bull sudah disiapkan di _prepare_agg
                    
                    # 3. Jumlahkan secara kilat menggunakan kunci yang sudah dibulatkan
                    grouped = chunk_agg.groupby('matched_key')[['vol_bull', 'vol_bear', 'quantity']].sum()
                    
                    # print( chunk_agg, flush=True)
                    # print("grouped", grouped, flush=True)
            
                    vp_bull = {}
                    vp_bear = {}
                    vp_total = {}
                    
                    for price_key in tpo['tpo_profile'].keys(): # <-- Loop pakai cetakan asli Anda
                        if price_key in grouped.index:
                            vp_bull[price_key]  = float(grouped.loc[price_key, 'vol_bull'])
                            vp_bear[price_key]  = float(grouped.loc[price_key, 'vol_bear'])
                            vp_total[price_key] = float(grouped.loc[price_key, 'quantity'])
                        else:
                            # Jika harga ini ada di Klines tapi kebetulan kosong di aggTrades, isi 0
                            vp_bull[price_key]  = 0.0
                            vp_bear[price_key]  = 0.0
                            vp_total[price_key] = 0.0
                    
                    # Timpa hasil Klines dengan data presisi ini
                    tpo['VP_Values']      = vp_total
                    tpo['VP_Values_Bull'] = vp_bull
                    tpo['VP_Values_Bear'] = vp_bear
                    
                    if vp_total:
                        vp_poc = max(vp_total, key=vp_total.get)
                        vp_vah, vp_val = Generate_Value_Area(vp_total, row_size, va_percent, vp_poc)
                        tpo['vp_poc'] = float(vp_poc)
                        tpo['vp_vah'] = float(vp_vah)
                        tpo['vp_val'] = float(vp_val)
                    
            # ====================================================================

            # Karena sekarang VP_Values dipaksa mengikuti tpo_profile.keys(), 
            # penyusunan index akhirnya menjadi SANGAT SEDERHANA dan bersih:
            price_index          = sorted(list(tpo['tpo_profile'].keys()))
            
            tpo_values = [tpo['tpo_profile'].get(p, 0) for p in price_index]
            tpo_positions = [tpo['tpo_profile_position'].get(p, []) for p in price_index]
            
            # 💡 AMBIL DATA BEAR & BULL UNTUK SETIAP BLOK TPO
            tpo_positions_bear_vol = [tpo['tpo_profile_position_bear_vol'].get(p, []) for p in price_index]
            tpo_positions_bull_vol = [tpo['tpo_profile_position_bull_vol'].get(p, []) for p in price_index]
            
            vp_values  = [tpo['VP_Values'].get(p, 0.0) for p in price_index]
            vp_bull    = [tpo['VP_Values_Bull'].get(p, 0.0) for p in price_index]
            vp_bear    = [tpo['VP_Values_Bear'].get(p, 0.0) for p in price_index]

            tpo_results.append({
                "Anchor_Time"       : str(current_tpo_start), 
                "Price_Index"       : price_index,  
                "High"              : tpo["high"],
                "Low"               : tpo["low"],
                "TPO_Values"        : tpo_values, 
                "TPO_Positions"     : tpo_positions,
                
                # 💡 INJEKSI KE HASIL AKHIR
                "TPO_Positions_Bear_Vol" : tpo_positions_bear_vol,
                "TPO_Positions_Bull_Vol" : tpo_positions_bull_vol,
                
                "TPO_Poc"           : float(tpo['tpo_poc']),
                "TPO_Vah"           : float(tpo['tpo_vah']),
                "TPO_Val"           : float(tpo['tpo_val']),
                "TPO_Developing"    : tpo.get('tpo_developing', pd.DataFrame()),
                
                "VP_Values"         : vp_values,
                "VP_Values_Bull"    : vp_bull,
                "VP_Values_Bear"    : vp_bear,
                
                # VP versi candle (bullish ke Bull, bearish ke Bear)
                "VPC_Bull"          : [candle_bull.get(p, 0.0) for p in price_index],
                "VPC_Bear"          : [candle_bear.get(p, 0.0) for p in price_index],
                
                "VP_Poc"            : float(tpo['vp_poc']),
                "VP_Vah"            : float(tpo['vp_vah']),
                "VP_Val"            : float(tpo['vp_val']),
            })
        
        # lanjut ke waktu selanjutnya
        current_tpo_start = current_tpo_end
        
    # print("tpo_results", tpo_results, tpo_results[0]['Anchor_Time'])
    
    return tpo_results
    


def Ultra_TPO(df_1m: pd.DataFrame, symbol: str, block_size: str, ticks_per_row: int, va_percent: int, chunk_agg_copy:pd.DataFrame = None, dev_split: bool = False):
    
    from collections import defaultdict
    
    if df_1m.empty: return {
        "tpo_profile"           : dict(), 
        "tpo_profile_position"  : dict(),
        "tpo_profile_position_bear_vol": dict(),
        "tpo_profile_position_bull_vol": dict(),
        "tpo_developing"        : pd.DataFrame(),
        
        "tpo_poc"           : 0.0, 
        "tpo_vah"           : 0.0, 
        "tpo_val"           : 0.0,
        "row_size"          : 1.0,
        "high"              : None,
        "low"               : None,
        
        "VP_Values"         : dict(),
        "VP_Values_Bull"    : dict(),
        "VP_Values_Bear"    : dict(),
        
        "vp_poc"           : 0.0, 
        "vp_vah"           : 0.0, 
        "vp_val"           : 0.0,
    } 
    
    row_size = int(get_row_size(symbol, ticks_per_row))
    
    global_profile = defaultdict(int)
    global_profile_position = defaultdict(list)
    global_profile_bear_vol = defaultdict(list)
    global_profile_bull_vol = defaultdict(list)
    
    bullish_VP_Values   = defaultdict(float)
    bearish_VP_Values   = defaultdict(float)
    VP_Values           = defaultdict(float)
    
    dev_times       = []
    dev_tpo_poc     = []
    dev_tpo_vah     = []
    dev_tpo_val     = []
    dev_tpo_mid     = []
    dev_tpo_median  = []
    session_high, session_low = float("-inf"), float("inf")
    
    current_bracket_time = None
    current_bracket_visited = set()
    current_max_tpo = 0
    current_poc_array = []
    current_tpo_poc_price = 0
    
    current_max_vp = 0
    current_vp_poc_price = 0
    dev_vp_poc     = []
    dev_vp_vah     = []
    dev_vp_val     = []

    # Developing VP terpisah Bull (candle hijau) / Bear (candle merah) - opsional
    bull_max = bear_max = 0.0
    bull_poc = bear_poc = 0
    dev_bull = {"poc": [], "vah": [], "val": []}
    dev_bear = {"poc": [], "vah": [], "val": []}
    
    if 'datetime' not in df_1m.columns:
        df_1m = df_1m.reset_index()

    # =========================================================================
    # PRE-COMPUTE AGGTRADES
    # =========================================================================
    agg_vol_dict = {}
    if chunk_agg_copy is not None and not chunk_agg_copy.empty:
        df_agg = chunk_agg_copy.copy()
        df_agg['price_level'] = (np.ceil(df_agg['price'] / row_size) * row_size).astype(int)
        df_agg['bracket_time'] = df_agg['datetime'].dt.floor(block_size)
        
        if 'vol_bear' not in df_agg.columns:
            maker_str = df_agg['is_buyer_maker'].astype(str).str.lower()
            df_agg['vol_bear'] = np.where(maker_str.isin(['true', '1', 't']), df_agg['quantity'], 0.0)
            df_agg['vol_bull'] = np.where(maker_str.isin(['false', '0', 'f']), df_agg['quantity'], 0.0)
        
        grouped_agg = df_agg.groupby(['price_level', 'bracket_time'])[['vol_bull', 'vol_bear', 'quantity']].sum()
        agg_vol_dict = grouped_agg.to_dict('index')
        
    # 💡 DETEKSI APAKAH KITA PUNYA DATA TICK ATAU HARUS FALLBACK
    has_agg = bool(agg_vol_dict) 
    # =========================================================================

    # Loop Klines 1 Menit
    for row in df_1m.itertuples(index=False):
        current_time = row.datetime
        bracket_time = current_time.floor(block_size)
        
        if bracket_time != current_bracket_time:
            current_bracket_visited.clear()
            current_bracket_time = bracket_time
            
        upper_bin = int(np.ceil(row.high / row_size) * row_size)
        lower_bin = int(np.ceil(row.low / row_size) * row_size)
        
        session_high, session_low = max(session_high, row.high), min(session_low, row.low)

        is_bullish = row.close >= row.open
        num_bins = int((upper_bin - lower_bin) / row_size) + 1
        vol_per_bin = row.volume / num_bins if num_bins > 0 else 0
       
        for x in range(lower_bin, upper_bin + row_size, row_size):
            
            # FIX sinkron Footprint: pada mode fallback OHLCV, volume setiap menit
            # di bracket yang sama harus DIAKUMULASI ke slot bracket (bukan hanya
            # menit pertama), supaya total TPO Bear/Bull = VP_Values_Bear/Bull.
            if (not has_agg) and (x in current_bracket_visited):
                global_profile_bear_vol[x][-1] += vol_per_bin if not is_bullish else 0.0
                global_profile_bull_vol[x][-1] += vol_per_bin if is_bullish else 0.0
            
            if x not in current_bracket_visited:
                current_bracket_visited.add(x)
                global_profile[x] += 1
                global_profile_position[x].append(current_bracket_time)
                
                # =============================================================
                # 💡 SISTEM FALLBACK OTOMATIS: AGGTRADES vs OHLCV
                # =============================================================
                if has_agg:
                    # 1. Jika ada data Tick, pakai data presisi dari kamus AggTrades
                    vol_data = agg_vol_dict.get((x, current_bracket_time), {'vol_bull': 0.0, 'vol_bear': 0.0})
                    bear_to_add = float(vol_data['vol_bear'])
                    bull_to_add = float(vol_data['vol_bull'])
                else:
                    # 2. Jika TIDAK ADA data Tick, fallback porsi volume lilin (OHLCV)
                    bear_to_add = vol_per_bin if not is_bullish else 0.0
                    bull_to_add = vol_per_bin if is_bullish else 0.0
                    
                global_profile_bear_vol[x].append(bear_to_add)
                global_profile_bull_vol[x].append(bull_to_add)
                # =============================================================

                if( global_profile[x] > current_max_tpo):
                    current_max_tpo = global_profile[x]
                    current_poc_array.clear()
                    current_poc_array = [x]
                elif(current_max_tpo == global_profile[x] ):
                    if x not in current_poc_array:
                        current_poc_array.append(x)
                        
            # Volume Profile Uniform Slicing (Sebagai backup data Klines)
            if is_bullish:
                bullish_VP_Values[x] += vol_per_bin
                VP_Values[x] += vol_per_bin
            else:
                bearish_VP_Values[x] += vol_per_bin
                VP_Values[x] += vol_per_bin
                        
            if(VP_Values[x] > current_max_vp):
                current_max_vp = VP_Values[x]
                current_vp_poc_price = x

            if dev_split:
                if is_bullish and bullish_VP_Values[x] > bull_max:
                    bull_max, bull_poc = bullish_VP_Values[x], x
                elif (not is_bullish) and bearish_VP_Values[x] > bear_max:
                    bear_max, bear_poc = bearish_VP_Values[x], x
                        
        current_keys = global_profile.keys()
        current_tpo_mid = (max(current_keys) + min(current_keys)) / 2
        
        if(len(current_poc_array) == 1):
            current_tpo_poc_price = current_poc_array[0]
        elif(len(current_poc_array) > 1):
            current_tpo_poc_price = min(current_poc_array, key=lambda x: (abs(x - current_tpo_mid), x))

        current_tpo_vah, current_tpo_val = Generate_Value_Area(dict(global_profile), row_size, va_percent, current_tpo_poc_price)
        current_vp_vah, current_vp_val   = Generate_Value_Area(dict(VP_Values), row_size, va_percent, current_vp_poc_price)
        
        if dev_split:
            for side, vals, poc_ in ((dev_bull, bullish_VP_Values, bull_poc), (dev_bear, bearish_VP_Values, bear_poc)):
                if vals and poc_:
                    vh, vl = Generate_Value_Area(dict(vals), row_size, va_percent, poc_)
                    side["poc"].append(float(poc_)); side["vah"].append(float(vh)); side["val"].append(float(vl))
                else:
                    # belum ada candle sisi ini -> NaN (garis terputus, bukan nol)
                    side["poc"].append(float("nan")); side["vah"].append(float("nan")); side["val"].append(float("nan"))

        dev_times.append(current_time)
        dev_tpo_poc.append(float(current_tpo_poc_price))
        dev_tpo_vah.append(float(current_tpo_vah))
        dev_tpo_val.append(float(current_tpo_val))
        dev_tpo_mid.append(float(current_tpo_mid))
        dev_tpo_median.append(float(session_median(session_high, session_low)))
        dev_vp_poc.append(float(current_vp_poc_price))
        dev_vp_vah.append(float(current_vp_vah))
        dev_vp_val.append(float(current_vp_val))
       
    df_developing = pd.DataFrame({
        "datetime"  : dev_times,
        "tpo_poc"   : dev_tpo_poc,
        "tpo_vah"   : dev_tpo_vah,
        "tpo_val"   : dev_tpo_val,
        "tpo_mid"   : dev_tpo_mid,
        "tpo_median": dev_tpo_median,
        "vp_poc"    : dev_vp_poc,
        "vp_vah"    : dev_vp_vah,
        "vp_val"    : dev_vp_val,
    })
    if dev_split:
        for pre, side in (("vpbull", dev_bull), ("vpbear", dev_bear)):
            df_developing[f"{pre}_poc"] = side["poc"]
            df_developing[f"{pre}_vah"] = side["vah"]
            df_developing[f"{pre}_val"] = side["val"]
    
    return {
        "row_size"          : row_size,
        "high"              : float(session_high) if dev_times else None,
        "low"               : float(session_low) if dev_times else None,
        "tpo_profile"       : dict(global_profile), 
        "tpo_profile_position": dict(global_profile_position),
        "tpo_profile_position_bear_vol" : dict(global_profile_bear_vol),
        "tpo_profile_position_bull_vol" : dict(global_profile_bull_vol), 
        
        "tpo_developing"    : df_developing, 
        "tpo_poc"           : float(dev_tpo_poc[-1]) if dev_tpo_poc else 0.0,
        "tpo_vah"           : float(dev_tpo_vah[-1]) if dev_tpo_vah else 0.0,
        "tpo_val"           : float(dev_tpo_val[-1]) if dev_tpo_val else 0.0,
        
        "VP_Values"         : dict(VP_Values),
        "VP_Values_Bull"    : dict(bullish_VP_Values),
        "VP_Values_Bear"    : dict(bearish_VP_Values),
        "vp_poc"           : float(dev_vp_poc[-1]) if dev_vp_poc else 0.0,
        "vp_vah"           : float(dev_vp_vah[-1]) if dev_vp_vah else 0.0,
        "vp_val"           : float(dev_vp_val[-1]) if dev_vp_val else 0.0,
    }





    
def Generate_Value_Area(Price_Bins:dict[float,int], Tick:int, VA_Percent: int = 70, POC_Price:int = 0):
    
    Price_Bins          = dict(sorted(Price_Bins.items()))
    TPO_Total           = sum(Price_Bins.values())
    
    
    
    TPO_Target_Val      = TPO_Total * (VA_Percent / 100)
    TPO_Current_Val     = Price_Bins[POC_Price]
    
    VAH_Price = POC_Price
    VAL_Price = POC_Price
    
    while TPO_Current_Val < TPO_Target_Val:
        Next_VAH = Price_Bins[VAH_Price + Tick] if (VAH_Price + Tick) in Price_Bins else 0
        Next_VAL = Price_Bins[VAL_Price - Tick] if (VAL_Price - Tick) in Price_Bins else 0
    
        if(Next_VAH == 0 and Next_VAL == 0):
            break
        
        if Next_VAH >= Next_VAL:
            VAH_Price       += Tick
            TPO_Current_Val += Next_VAH
            
        else :
            VAL_Price       -= Tick
            TPO_Current_Val += Next_VAL
        
        if Next_VAH == 1:
            VAH_Price       += Tick
            TPO_Current_Val += Next_VAH 
            
        if Next_VAL == 1:
            VAL_Price       -= Tick
            TPO_Current_Val += Next_VAL
        
    
    
    return VAH_Price, VAL_Price

