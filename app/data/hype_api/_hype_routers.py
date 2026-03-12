from fastapi import APIRouter
from fastapi.responses import HTMLResponse
# from ...dependencies import get_hype_token_header
from pydantic import BaseModel


from .candle import historical_candles_snapshot_1D



# Visual Candle
from app.analysis.visual import get_snapshot_convert_to_html


class Ticker(BaseModel):
    ticker: str



router = APIRouter(
    prefix="/hyperliquid",
    tags=["hyperliquid"],
    # dependencies=[Depends(get_hype_token_header)],
    responses={404: {"description": "Not found"}},
)


# from .user import (
#     user_filled_position, 
#     user_open_order, 
#     user_portofolio, 
#     historical_orders, 
#     funding_history, 
#     user_fees, 
#     all_mids,
#     user_state,
#     spot_user_state,
#     user_rate_limit,
#     user_vault_equities,
# )

# @router.get("/")
# async def User():
#     # filled_position = user_filled_position()
#     # Open_Order = user_open_order()
#     Porto = user_portofolio()
#     # HisOrder = historical_orders()
#     # funding = funding_history()
#     # fees = user_fees()
#     # mids = all_mids()
#     # userState = user_state()
#     # RateLimit = user_rate_limit()
#     # uservault_equities = user_vault_equities()
#     return Porto
 
# @router.get("/coin/{ticker}", response_class=HTMLResponse)

# async def Coin(ticker: str):
#     snapshot = candles_snapshot_1D(ticker, "1h", "2026-02-21") 
     
#     # html_content = get_snapshot_convert_to_html(snapshot)
#     # return HTMLResponse(content=html_content)
#     return snapshot
    
 
   
    # return snapshot