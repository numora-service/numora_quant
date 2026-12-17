"""Diagnostik pakai kolom datetime yang benar."""
from pathlib import Path
import pandas as pd
from numora_quant._quant_core_calculation._1_data_n_research.io.parquet_store import ParquetStore

ROOT = Path("numora_quant/_quant_core_calculation/_1_data_n_research/_offline_data")
start = pd.Timestamp("2026-05-01", tz="UTC")
end   = pd.Timestamp("2026-05-31 23:59:59", tz="UTC")

store = ParquetStore(data_dir=ROOT)
df = store.read_range("BTCUSDT", "1m", start, end, derivative="futures")

df = df.set_index("datetime").sort_index()
print(f"Rows       : {len(df):,}")
print(f"Range      : {df.index.min()} → {df.index.max()}")
udays = df.index.normalize().unique()
print(f"Unique days: {len(udays)}")
print(f"Days       : {[d.strftime('%Y-%m-%d') for d in udays]}")

daily = df[["open","high","low","close","volume"]].resample("24h", offset="8h").agg(
    {"open":"first","high":"max","low":"min","close":"last","volume":"sum"}
).dropna(how="all")
print(f"\nDaily (24h @ 8h WITA): {len(daily)} baris")
print(daily)
