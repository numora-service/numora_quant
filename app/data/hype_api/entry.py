from hyperliquid.utils import constants
from app.data.hype_api._hype_utils import setup, klines
# from order import MARKET
import pandas as pd
import json
import time

# from telechat import kirim_alert_trading

address, info, exchange = setup(base_url=constants.MAINNET_API_URL, skip_ws=True)

user_state = info.user_state(address)
spot_user_state = info.spot_user_state(address)
margin_summary = user_state["marginSummary"]["accountValue"]

usdc_data = next((item for item in spot_user_state['balances'] if item["coin"] == "USDC"), None)

# User Info


# print(json.dumps(usdc_data['total'], indent =2))

# kl = klines(info, "HYPE", "1h", 200)
# print(kl)


# order = exchange.market_open("HYPE", is_buy=True, sz=1, px=None, slippage=0.01)

# order_result = exchange.order("HYPE", False, 3, 30.444, {"limit": {"tif": "Gtc"}})
# print(json.dumps(order_result, indent =2))

# SendMsg = MARKET("LONG", "HYPE", 0.5, 10)
# print(SendMsg)

# kirim_alert_trading(SendMsg)

# close = exchange.market_close("HYPE")

# kirim_alert_trading("Total Equity: " + usdc_data['total'] + " USDC")

