from hyperliquid.utils import constants
from ._hype_utils import setup

import time
import pandas as pd

address, info, exchange = setup(base_url=constants.MAINNET_API_URL, skip_ws=True)


def candles_snapshot( symbol, timeframe="12h", date_str=None, tz="Asia/Singapore"):

    if date_str is None:
        date_str = pd.Timestamp.now(tz=tz).strftime("%Y-%m-%d")
    
    base_date   = pd.Timestamp(date_str, tz=tz)
    start_ts    = base_date + pd.Timedelta(hours=8)
    end_ts      = start_ts + pd.Timedelta(days=1) - pd.Timedelta(milliseconds=1)
    
    # 4. Konversi ke Unix Milidetik (Integer) 
    start       = start_ts.value // 10**6
    end         = end_ts.value // 10**6



    # start = round(time.time()*1000 - intervals[timeframe]*interval)
    # end = round(time.time()*1000)
    sn              = info.candles_snapshot(symbol, timeframe, start, end)
    
    sn              = pd.DataFrame(sn)
     
    sn              = sn.drop(labels='t', axis=1)
    sn              = sn.drop(labels='s', axis=1)
    sn              = sn.drop(labels='i', axis=1)
    # sn['RAWtime']   = sn["T"]
    sn.columns      = ['Time', "o", "c", "h", "l", "Vol", "N" ] # RAWtime
    
    cols_to_convert = ["o", "c", "h", "l", "Vol"]
    sn[cols_to_convert] = sn[cols_to_convert].apply(pd.to_numeric, errors='coerce')
    
    # sn["Time"]      = pd.to_datetime(sn["Time"], unit='ms')
    # sn['ISOtime']   = sn["Time"].dt.tz_localize('UTC').dt.tz_convert('Asia/Singapore').dt.ceil('s')
    
    
    # kl = kl.set_index("Time")
    # kl.index = pd.to_datetime(kl["Time"], unit='ms')
    
    
    return sn.to_dict(orient="records")