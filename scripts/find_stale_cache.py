"""Cari cache file yang lebih kecil / lebih tua dari daily parquet source."""
from pathlib import Path
import re
import pandas as pd

ROOT = Path("numora_quant/_quant_core_calculation/_1_data_n_research/_offline_data")
CACHE = ROOT / "_cache"
PAT = re.compile(r"^([A-Z0-9]+)__(spot|futures)__([^_]+)__(\d{8}T\d{6}Z)__(\d{8}T\d{6}Z)__.*\.parquet$")

print(f"{'File':<80s}  {'CacheKB':>8s}  {'SourceKB':>9s}  Verdict")
print("-" * 130)
stale = []
for c in sorted(CACHE.glob("*.parquet")):
    m = PAT.match(c.name)
    if not m:
        continue
    sym, deriv, tf, s, e = m.groups()
    s_dt = pd.to_datetime(s, utc=True); e_dt = pd.to_datetime(e, utc=True)
    src = ROOT / sym / deriv / tf
    if not src.exists():
        continue
    total_src_kb = sum(
        p.stat().st_size for p in src.glob("*.parquet")
        if s_dt <= pd.to_datetime(p.stem, utc=True, errors="coerce") < e_dt
    ) / 1024
    c_kb = c.stat().st_size / 1024
    ratio = c_kb / max(total_src_kb, 1)
    verdict = "❌ STALE" if ratio < 0.5 else "ok"
    print(f"{c.name:<80s}  {c_kb:>8.1f}  {total_src_kb:>9.1f}  {verdict}")
    if verdict.startswith("❌"):
        stale.append(c)

print(f"\n{len(stale)} cache stale ditemukan.")
if stale:
    print("Untuk hapus semua yg stale, jalankan:")
    for c in stale:
        print(f"  rm '{c}'")
