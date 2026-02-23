from fastapi import APIRouter
from fastapi.responses import HTMLResponse
# from ...dependencies import get_hype_token_header
from pydantic import BaseModel

from .user import user_filled_position, user_open_order, user_portofolio
from .candle import candles_snapshot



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




@router.get("/")
async def User():
    filled_position = user_filled_position()
    Open_Order = user_open_order()
    Porto = user_portofolio()
    return filled_position, Open_Order, Porto

@router.get("/coin/{ticker}", response_class=HTMLResponse)

async def Coin(ticker: str):
    snapshot = candles_snapshot(ticker, "1h", "2026-02-21") 
     
    # html_content = get_snapshot_convert_to_html(snapshot)
    # return HTMLResponse(content=html_content)
    return snapshot
    
 
   
    # return snapshot