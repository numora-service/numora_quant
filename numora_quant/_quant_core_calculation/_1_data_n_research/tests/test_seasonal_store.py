from numora_quant._quant_core_visual._1_data_n_research._components.data_cmp.data_cmp_helper import chart_loader as cl
from numora_quant._quant_core_visual._1_data_n_research._components.data_cmp.data_cmp_helper import seasonal_store as ss

from .test_chart_loader import _klines, _write, offline  # noqa: F401


def test_saved_once_then_rebuilt_when_data_arrives(tmp_path, offline, monkeypatch):
    _write(tmp_path, "1d", "2020-01-01", _klines("2020-01-01", 40, "1D"))
    calls = []
    original = cl.load_daily_history
    monkeypatch.setattr(cl, "load_daily_history", lambda *a: calls.append(1) or original(*a))

    assert len(ss.load_seasonal(tmp_path)) == 40
    out = ss.seasonal_dir(tmp_path)
    assert sorted(p.name for p in out.glob("*")) == [
        "daily.parquet", "meta.parquet", "monthly.parquet", "weekday.parquet", "yearly.parquet"]
    assert len(ss.load_seasonal(tmp_path)) == 40 and len(calls) == 1      # dari file, tanpa hitung ulang

    _write(tmp_path, "1d", "2020-02-10", _klines("2020-02-10", 1, "1D"))
    assert len(ss.load_seasonal(tmp_path)) == 41 and len(calls) == 2

    (out / "daily.parquet").write_bytes(b"rusak")
    assert len(ss.load_seasonal(tmp_path)) == 41 and len(calls) == 3


def test_hourly_reads_only_new_files(tmp_path, monkeypatch):
    _write(tmp_path, "1m", "2020-01-01", _klines("2020-01-01", 1440, "1min"))
    assert len(ss.load_hourly(tmp_path)) == 24
    assert round(ss.load_hourly(tmp_path)["range"].iloc[0], 6) == 2.0        # (101 - 99) / 100

    read = []
    original = ss.pd.read_parquet
    monkeypatch.setattr(ss.pd, "read_parquet", lambda p, *a, **k: read.append(p.name) or original(p, *a, **k))
    _write(tmp_path, "1m", "2020-01-02", _klines("2020-01-02", 90, "1min"))   # jam kedua hanya 30 menit
    assert len(ss.load_hourly(tmp_path)) == 25
    assert "2020-01-02.parquet" in read and "2020-01-01.parquet" not in read
