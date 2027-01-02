"""Pengaturan tes seluruh repo.

Daftar coin pilihan pemilik (`runtime/app/coins.json`) tidak boleh memengaruhi tes, dan tes tidak boleh
menulis ke `runtime/`. Karena itu selama tes berkas daftar coin dialihkan ke folder sementara, sehingga
coin aktif selalu bawaan (BTCUSDT) kecuali tes itu sendiri mengubahnya.
"""

from __future__ import annotations

import pytest

from numora_quant._quant_core_calculation._1_data_n_research.io import coin_store


@pytest.fixture(autouse=True)
def _isolated_coin_store(tmp_path_factory, monkeypatch):
    path = tmp_path_factory.mktemp("coins") / "coins.json"
    monkeypatch.setenv(coin_store.PATH_ENV, str(path))
    yield path
