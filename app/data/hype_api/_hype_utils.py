import getpass
import json
import os
from pathlib import Path

import  eth_account
from    eth_account.signers.local import LocalAccount

from    hyperliquid.exchange import Exchange
from    hyperliquid.info import Info

import time
import pandas as pd


def setup(base_url=None, skip_ws=False, perp_dexs=None):
    BASE_DIR = Path(__file__).resolve().parent.parent.parent.parent
    
    config_path = os.path.join(BASE_DIR, "config.json")
    
    with open(config_path) as f:
        config = json.load(f)
    account: LocalAccount = eth_account.Account.from_key(get_secret_key(config))
    address = config["account_address"]
    
    if address == "":
        address = account.address
        
    print("Running with account address:", address)
    
    if address != account.address:
        print("Running with agent address:", account.address)
        
    info            = Info(base_url, skip_ws, perp_dexs=perp_dexs)
    
    user_state      = info.user_state(address)
    spot_user_state = info.spot_user_state(address)
    margin_summary  = user_state["marginSummary"]
    
    if float(margin_summary["accountValue"]) == 0 and len(spot_user_state["balances"]) == 0:
        print("Not running the example because the provided account has no equity.")
        url = info.base_url.split(".", 1)[1]
        error_string = f"No accountValue:\nIf you think this is a mistake, make sure that {address} has a balance on {url}.\nIf address shown is your API wallet address, update the config to specify the address of your account, not the address of the API wallet."
        raise Exception(error_string)
    
    exchange = Exchange(account, base_url, account_address=address, perp_dexs=perp_dexs)
    
    return address, info, exchange


def get_secret_key(config):
    if config["secret_key"]:
        secret_key = config["secret_key"]
    else:
        keystore_path = config["keystore_path"]
        keystore_path = os.path.expanduser(keystore_path)
        if not os.path.isabs(keystore_path):
            keystore_path = os.path.join(os.path.dirname(__file__), keystore_path)
        if not os.path.exists(keystore_path):
            raise FileNotFoundError(f"Keystore file not found: {keystore_path}")
        if not os.path.isfile(keystore_path):
            raise ValueError(f"Keystore path is not a file: {keystore_path}")
        with open(keystore_path) as f:
            keystore = json.load(f)
        password = getpass.getpass("Enter keystore password: ")
        secret_key = eth_account.Account.decrypt(keystore, password)
    return secret_key


def setup_multi_sig_wallets():
    config_path = os.path.join(os.path.dirname(__file__), "config.json")
    with open(config_path) as f:
        config = json.load(f)

    authorized_user_wallets = []
    for wallet_config in config["multi_sig"]["authorized_users"]:
        account: LocalAccount = eth_account.Account.from_key(wallet_config["secret_key"])
        address = wallet_config["account_address"]
        if account.address != address:
            raise Exception(f"provided authorized user address {address} does not match private key")
        print("loaded authorized user for multi-sig", address)
        authorized_user_wallets.append(account)
    return authorized_user_wallets


def klines(info, symbol, timeframe="5m", interval=500):

    intervals={
        "1m":6000,
        "3m":18000,
        "5m":30000,
        "15": 90000,
        "1h": 3600000
    }

    start = round(time.time()*1000 - intervals[timeframe]*interval)
    end = round(time.time()*1000)
    kl = info.candles_snapshot(symbol, timeframe, start, end)
    kl = pd.DataFrame(kl)
    kl = kl.drop(labels='t', axis=1)
    kl = kl.drop(labels='s', axis=1)
    kl = kl.drop(labels='i', axis=1)
    kl.columns = ['Time', "O", "C", "H", "L", "Vol", "N"]
    kl = kl.set_index("Time")
    kl.index = pd.to_datetime(kl.index, unit='ms')

    return kl