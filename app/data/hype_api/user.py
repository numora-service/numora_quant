from hyperliquid.utils import constants
from ._hype_utils import setup
import json
from datetime import datetime
from pydantic import BaseModel

address, info, exchange = setup(base_url=constants.MAINNET_API_URL, skip_ws=True)

def user_portofolio():
    data = info.portfolio(address)
    return data 

def user_filled_position():
    data = info.user_fills(address)
    return data 

def user_open_order():
    data = info.frontend_open_orders(address)
    return data 
     
# def user_state
def user_state():
    data = info.user_state(address)
    return data 

# def spot_user_state
def spot_user_state():
    data = info.spot_user_state(address)
    return data 

# all_mids
def all_mids():
    data = info.all_mids("")
    return data 

# user_fills_by_time
# address: str,
# start_time: int,
# end_time: int | None = None,
# aggregate_by_time: bool | None = False
def user_fills_by_time():
    data = info.user_fills_by_time(address)
    return data 

# funding_history
# name: str,
# startTime: int,
# endTime: int | None = None
def funding_history():
    data = info.funding_history(address)
    return data 

# user_fees
def user_fees():
    data = info.user_fees(address)
    return data 

# user_staking_summary
def user_staking_summary():
    data = info.user_staking_summary(address)
    return data 

# user_staking_rewards
def user_staking_rewards():
    data = info.user_staking_rewards(address)
    return data 

# delegator_history
def delegator_history():
    data = info.delegator_history(address)
    return data 

# user_rate_limit
def user_rate_limit():
    data = info.user_rate_limit(address)
    return data 

# user_role
def user_role():
    data = info.user_role(address)
    return data 

# user_vault_equities
def user_vault_equities():
    data = info.user_vault_equities(address)
    return data 

# user_twap_slice_fills
def user_twap_slice_fills():
    data = info.user_twap_slice_fills(address)
    return data 

# user_non_funding_ledger_updates
# user: str,
# startTime: int,
# endTime: int | None = None
def user_non_funding_ledger_updates():
    data = info.user_non_funding_ledger_updates(address)
    return data 

# historical_orders

def historical_orders():
    data = info.historical_orders(address)
    return data 

# def All_User_Information():

def user_packed_information():
    Portofolio_Summaries_Dict: dict[str, dict[str,str]] = {}
    data = info.portfolio(address)
    
    Key = {
        0:"day",
        1:"week",
        2:"month",
        3:"all",
        4:"PerpDay",
        5:"PerpWeek",
        6:"PerpMonth",
        7:"PerpAll",
    }
    
    # coba cek ini besok
    for i,x in enumerate(data):
        Portofolio_Summaries_Dict[Key[i]] = {
        "vlm"                       : x[1]["vlm"],
        "accountValueHistory"       : x[1]["accountValueHistory"][-1][1],
        "pnlHistory"                : x[1]["pnlHistory"][-1][1],
        # "accountValueHistory_raw"   : x[1]["accountValueHistory"],
        "accountValueHistory_raw"   : [],
        "pnlHistory_raw"            : []
         
        }
        for z in x[1]["accountValueHistory"]:
            Ditc = {"time": datetime.fromtimestamp(z[0] / 1000).strftime('%d %b %H:%M'), "value": z[1]}
            Portofolio_Summaries_Dict[Key[i]]["accountValueHistory_raw"].append(Ditc)
            
        for c in x[1]["pnlHistory"]:
            pnl = {"time": datetime.fromtimestamp(c[0] / 1000).strftime('%d %b %H:%M'), "value": c[1]}
            Portofolio_Summaries_Dict[Key[i]]["pnlHistory_raw"].append(pnl)
            
        # Portofolio_Summaries_Dict[Key[i]]["accountValueHistory_raw"] = json.dumps(Portofolio_Summaries_Dict[Key[i]]["accountValueHistory_raw"])
        # Portofolio_Summaries_Dict[Key[i]]["pnlHistory_raw"]         = json.dumps(Portofolio_Summaries_Dict[Key[i]]["pnlHistory_raw"])

    
            
    # historical_order > filled_Position ID = oid
    User_filled_position = info.user_fills(address)
    User_historical_order = info.historical_orders(address)
    # User_fees = info.user_fees(address)  -->> di risk
    User_state = info.user_state(address)
    User_open_order = info.frontend_open_orders(address)
    
    # coba ubah ke JSON
    # return json.dumps(Portofolio_Summaries_Dict)
    return Portofolio_Summaries_Dict
    
    
# PRICE
# l2_snapshot
# candles_snapshot
# subscribe
# unsubscribe
# _remap_coin_subscription