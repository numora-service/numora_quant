# uvicorn app.main:app --reload

from fastapi import Depends, FastAPI, Header
# from .dependencies import get_hype_token_header


from app.data.hype_api import _hype_routers
  

app = FastAPI(
    # dependencies=[Depends(get_hype_token_header)]
    )
    
     
 

app.include_router(_hype_routers.router)


# @app.get("/hypeAPI/snapshot/{coin_id}")
# def snapshot(coin_id: str):
#     kl = klines(info, coin_id, "1h", 200)
#     print(kl)
#     return {kl}



# @app.get("/hypeAPI/user")
# async def User():
#     user_info = hype_api.user_filled_position()
#     return user_info