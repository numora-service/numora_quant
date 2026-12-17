"""Bandingkan FeatureLoader (cache on/off) dgn ParquetStore langsung."""
from pathlib import Path
import pandas as pd
from numora_quant._quant_core_calculation._1_data_n_research.api import FeatureLoader
from numora_quant._quant_core_calculation._1_data_n_research.io.parquet_store import ParquetStore

ROOT = Path("numora_quant/_quant_core_calculation/_1_data_n_research/_offline_data")
start = pd.Timestamp("2026-05-01", tz="UTC")
end   = pd.Timestamp("2026-05-31 23:59:59", tz="UTC")

# 1) ParquetStore langsung (baseline)
store = ParquetStore(data_dir=ROOT)
df_store = store.read_range("BTCUSDT", "1m", start, end, derivative="futures")
print(f"[STORE.read_range         ] rows={len(df_store):,}  udays={df_store['datetime'].dt.normalize().nunique()}")

# 2) FeatureLoader dgn cache=True (yg dipakai chart)
loader = FeatureLoader(data_dir=ROOT)
df_ft = loader.load_features(
    symbol="BTCUSDT", timeframe="1m",
    start=start, end=end, derivative="futures", cache=True,
)
print(f"[FeatureLoader cache=True ] rows={len(df_ft):,}  ", end="")
if "datetime" in df_ft.columns:
    print(f"udays={df_ft['datetime'].dt.normalize().nunique()}")
    print(f"                            range: {df_ft['datetime'].min()} → {df_ft['datetime'].max()}")
else:
    print(f"cols={list(df_ft.columns)[:8]}")

# 3) FeatureLoader dgn cache=False (bypass cache)
df_ft_nc = loader.load_features(
    symbol="BTCUSDT", timeframe="1m",
    start=start, end=end, derivative="futures", cache=False,
)
print(f"[FeatureLoader cache=False] rows={len(df_ft_nc):,}  ", end="")
if "datetime" in df_ft_nc.columns:
    print(f"udays={df_ft_nc['datetime'].dt.normalize().nunique()}")

# 4) Lokasi cache
cache_dir = ROOT / "_cache"
print(f"\nCache dir : {cache_dir}  (exists={cache_dir.exists()})")
if cache_dir.exists():
    entries = list(cache_dir.rglob("*"))
    files = [p for p in entries if p.is_file()]
    print(f"Cache files: {len(files)}")
    # Sample file yang mungkin match BTCUSDT + 2026-05
    match = [p for p in files if "BTCUSDT" in str(p) and ("2026-05" in str(p) or "1m" in str(p))]
    for p in match[:15]:
        try:
            print(f"  - {p.relative_to(cache_dir)}  ({p.stat().st_size/1024:.1f} KB)")
        except Exception:
            print(f"  - {p}")
