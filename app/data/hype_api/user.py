from hyperliquid.utils import constants
from ._hype_utils import setup


address, info, exchange = setup(base_url=constants.MAINNET_API_URL, skip_ws=True)


def user_filled_position():
    user_state = info.user_fills(address)
    return user_state 

def user_open_order():
    user_state = info.frontend_open_orders(address)

    return user_state 


def user_portofolio():
    user_state = info.portfolio(address)

    return user_state 
     
# def user_state
# def spot_user_state
# all_mids
# user_fills_by_time
# funding_history
# user_fees
# user_staking_summary
# user_staking_rewards
# delegator_history
# user_rate_limit
# user_role
# user_vault_equities
# user_twap_slice_fills
# user_non_funding_ledger_updates
# historical_orders
    
# PRICE
# l2_snapshot
# candles_snapshot
# subscribe
# unsubscribe
# _remap_coin_subscription