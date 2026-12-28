"""Tes perintah sinkronisasi. Sumber data ditiru; tidak ada jaringan."""

from __future__ import annotations

from numora_quant._quant_core_calculation._1_data_n_research.io.binance_client import BinanceRestClient
from numora_quant._quant_core_calculation._1_data_n_research.io.kline_store import rows_to_frame, write_klines
from numora_quant._quant_core_calculation._1_data_n_research.io.sync_cli import main

from ._binance_fakes import MINUTE, T0, FakeResponse, FakeSession, KlineServer, klines

DAY = 1440 * MINUTE


def _run(tmp_path, *argv, rows=None, **kwargs):
    lines: list[str] = []
    if rows is not None:
        session = FakeSession(handler=KlineServer(rows))
        kwargs["client"] = BinanceRestClient("futures", session=session, sleep=lambda s: None)
        kwargs.setdefault("now", lambda: (T0 + DAY) / 1000)
    code = main(["--data-dir", str(tmp_path), *argv], out=lines.append, **kwargs)
    return code, "\n".join(lines)


def test_sinkronisasi_bersih_keluar_nol(tmp_path):
    code, text = _run(tmp_path, "--start", "2026-12-26", rows=klines(T0, 10), now=lambda: (T0 + 10 * MINUTE) / 1000)
    assert code == 0
    assert "10 ditulis" in text and "Laporan kualitas" in text
    assert (tmp_path / "BTCUSDT" / "futures" / "1m" / "2026-12-26.parquet").exists()


def test_ada_gap_keluar_dua(tmp_path):
    rows = [r for i, r in enumerate(klines(T0, 10)) if i != 4]
    code, text = _run(tmp_path, "--start", "2026-12-26", rows=rows, now=lambda: (T0 + 10 * MINUTE) / 1000)
    assert code == 2 and "9 ditulis" in text


def test_data_rusak_ditolak_keluar_satu(tmp_path):
    rows = klines(T0, 5)
    rows[2][3] = "999999.0"  # low di atas high
    code, text = _run(tmp_path, "--start", "2026-12-26", rows=rows)
    assert code == 1 and "DITOLAK" in text
    assert not (tmp_path / "BTCUSDT").exists()


def test_tanpa_start_di_store_kosong_gagal_dengan_pesan(tmp_path):
    code, text = _run(tmp_path, rows=[])
    assert code == 1 and "start" in text


def test_lokasi_dibatasi_dilaporkan_bukan_traceback(tmp_path):
    session = FakeSession([FakeResponse(451, text="restricted location")])
    client = BinanceRestClient("futures", session=session, sleep=lambda s: None)
    code, text = _run(tmp_path, "--start", "2026-12-26", client=client, now=lambda: (T0 + DAY) / 1000)
    assert code == 1 and "451" in text


def test_check_membaca_data_tersimpan_tanpa_mengunduh(tmp_path):
    rows = [r for i, r in enumerate(klines(T0, 10)) if i not in (5, 6)]
    write_klines(tmp_path, rows_to_frame(rows), "BTCUSDT", "1m")
    code, text = _run(tmp_path, "--check")
    assert code == 2
    assert "gap 2026-12-26 00:05 s.d. 2026-12-26 00:06 UTC (2 candle)" in text


def test_check_data_bersih_dan_store_kosong(tmp_path):
    code, text = _run(tmp_path, "--check")
    assert code == 1 and "Belum ada data" in text
    write_klines(tmp_path, rows_to_frame(klines(T0, 10)), "BTCUSDT", "1m")
    code, text = _run(tmp_path, "--check")
    assert code == 0 and "bersih" in text


def test_check_dengan_rentang_menghitung_candle_yang_seharusnya_ada(tmp_path):
    write_klines(tmp_path, rows_to_frame(klines(T0 + 5 * MINUTE, 5)), "BTCUSDT", "1m")
    code, text = _run(tmp_path, "--check", "--start", "2026-12-26 00:00", "--end", "2026-12-26 00:09")
    assert code == 2 and "(5 candle)" in text


def test_data_only_host_hanya_untuk_spot_rest(tmp_path):
    code, text = _run(tmp_path, "--data-only-host", "--start", "2026-12-26")
    assert code == 1 and "spot" in text
