"""Daftar coin pilihan dan coin aktif: berkas JSON kecil, tanpa jaringan."""

from datetime import UTC, datetime

import pandas as pd
import pytest

from numora_quant._quant_core_calculation._1_data_n_research.features import price_level, tpovp
from numora_quant._quant_core_calculation._1_data_n_research.io import coin_store as cs

RULES = {"symbol": "ETHUSDT", "tick_size": "0.01", "step_size": "0.001", "min_qty": "0.001", "min_notional": "20"}


def test_a_missing_or_broken_file_means_only_btcusdt(tmp_path):
    path = tmp_path / "coins.json"
    assert cs.load(path) == {"active": "BTCUSDT", "coins": ["BTCUSDT"], "since": cs.DEFAULT_SINCE, "filters": {}}
    path.write_text("{bukan json")
    assert cs.active(path) == "BTCUSDT"
    path.write_text('{"active": "XRPUSDT", "coins": ["eth/usdt", "../x", "ETHUSDT"], "since": "kapan"}')
    assert cs.load(path)["coins"] == ["ETHUSDT"] and cs.active(path) == "ETHUSDT"  # aktif harus ada di daftar
    assert cs.load(path)["since"] == cs.DEFAULT_SINCE


def test_the_default_path_follows_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv(cs.PATH_ENV, str(tmp_path / "lain.json"))
    cs.add("solusdt")
    assert (tmp_path / "lain.json").exists() and cs.load()["coins"] == ["BTCUSDT", "SOLUSDT"]


def test_add_pick_and_remove(tmp_path):
    path = tmp_path / "app" / "coins.json"
    assert cs.add(" eth-usdt ", path)["coins"] == ["BTCUSDT", "ETHUSDT"]
    assert cs.active(path) == "BTCUSDT"  # menambah tidak mengganti coin aktif
    with pytest.raises(ValueError, match="sudah ada"):
        cs.add("ETHUSDT", path)
    with pytest.raises(ValueError, match="tidak sah"):
        cs.add("../../etc", path)
    with pytest.raises(ValueError, match="belum ada di daftar"):
        cs.set_active("SOLUSDT", path)
    assert cs.set_active("ethusdt", path)["active"] == "ETHUSDT"
    with pytest.raises(ValueError, match="sedang aktif"):
        cs.remove("ETHUSDT", path)
    assert cs.remove("BTCUSDT", path)["coins"] == ["ETHUSDT"]
    with pytest.raises(ValueError, match="tidak ada di daftar"):
        cs.remove("BTCUSDT", path)


def test_the_list_has_a_size_limit(tmp_path):
    path = tmp_path / "coins.json"
    for index in range(cs.MAX_COINS - 1):
        cs.add(f"C{index}USDT", path)
    with pytest.raises(ValueError, match="penuh"):
        cs.add("LAGIUSDT", path)


def test_since_is_a_real_month_and_gives_the_download_window(tmp_path):
    path = tmp_path / "coins.json"
    assert cs.set_since("2023-06", path)["since"] == "2023-06"
    for bad in ("2023", "2023-13", "2016-12", "2999-01", ""):
        with pytest.raises(ValueError):
            cs.set_since(bad, path)
    now = datetime(2027, 1, 3, 2, tzinfo=UTC)
    assert cs.download_window("2023-06", now) == ("2023-06-01", "2027-01-02")  # sampai kemarin (UTC)
    with pytest.raises(ValueError, match="belum ada hari"):
        cs.download_window("2027-01", datetime(2027, 1, 1, 5, tzinfo=UTC))


def test_exchange_rules_are_kept_per_coin_and_give_the_tick(tmp_path):
    path = tmp_path / "coins.json"
    cs.add("ETHUSDT", path)
    assert cs.filters("ETHUSDT", path) == {} and cs.known_tick("ETHUSDT", path) is None
    assert cs.tick_source("ETHUSDT", path) == ""
    cs.set_filters("ETHUSDT", RULES, path)
    assert cs.filters("ETHUSDT", path) == {
        key: RULES[key] for key in ("tick_size", "step_size", "min_qty", "min_notional")
    }
    assert cs.known_tick("ETHUSDT", path) == 0.01 and cs.tick_source("ETHUSDT", path) == "bursa"
    with pytest.raises(ValueError, match="min_qty"):
        cs.set_filters("ETHUSDT", {**RULES, "min_qty": "0"}, path)
    with pytest.raises(ValueError, match="bukan angka"):
        cs.set_filters("ETHUSDT", {**RULES, "tick_size": "abc"}, path)
    cs.set_tick("ETHUSDT", 0.5, path)  # perkiraan tidak menimpa aturan resmi
    assert cs.known_tick("ETHUSDT", path) == 0.01


def test_tick_is_estimated_from_local_candles_when_the_rules_are_missing(tmp_path):
    path = tmp_path / "coins.json"
    folder = tmp_path / "data" / "XRPUSDT" / "futures" / "1m"
    folder.mkdir(parents=True)
    assert cs.infer_tick(tmp_path / "data", "XRPUSDT") is None and cs.last_close(tmp_path / "data", "XRPUSDT") is None
    frame = pd.DataFrame({"open": [2.1234, 2.12], "high": [2.13, 2.125], "low": [2.1, 2.1199], "close": [2.12, 2.1201]})
    frame.to_parquet(folder / "2026-12-31.parquet")
    assert cs.infer_tick(tmp_path / "data", "XRPUSDT") == 0.0001
    assert cs.last_close(tmp_path / "data", "XRPUSDT") == 2.1201
    cs.add("XRPUSDT", path)
    cs.set_tick("XRPUSDT", 0.0001, path)
    assert cs.known_tick("XRPUSDT", path) == 0.0001 and cs.tick_source("XRPUSDT", path) == "perkiraan"
    assert cs.filters("XRPUSDT", path) == {}  # perkiraan bukan aturan bursa: form Backtest tidak memakainya


def test_row_size_keeps_the_old_table_and_uses_stored_ticks_for_other_coins():
    assert tpovp.get_row_size("BTCUSDT", 100) == pytest.approx(10.0)  # kamus lama tetap dipakai
    assert price_level.get_row_size("ETHUSDT", 100) == pytest.approx(1.0)
    assert tpovp.get_row_size("BNBUSDT", 100) == pytest.approx(10.0)  # belum dikenal: bawaan lama 0,1
    cs.add("BNBUSDT")
    cs.set_filters("BNBUSDT", {**RULES, "tick_size": "0.010"})
    assert tpovp.get_row_size("BNBUSDT", 100) == pytest.approx(1.0)
    assert price_level.get_row_size("bnbusdt", 250) == pytest.approx(2.5)
    cs.set_filters("BTCUSDT", {**RULES, "tick_size": "0.5"})
    assert tpovp.get_row_size("BTCUSDT", 100) == pytest.approx(10.0)  # kamus lama menang atas berkas
