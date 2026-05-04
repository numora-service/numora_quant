# 📊 Pilar 1 — Data Engineering & Research

> **Misi**: menyajikan candle pasar dalam bentuk yang **bersih, cepat dibaca, dan kaya fitur**, lalu menyediakan ruang riset visual untuk merumuskan hipotesis.
>
> **Output utama**: `Feature_Frame` — DataFrame OHLCV + kolom turunan (TPO, VP, Aggression, Footprint) yang akan dikonsumsi oleh **Pilar 2 (Strategy)**.

---

## 🎯 Keputusan Disepakati (4 Mei 2026)

1. ✅ **Timezone**: UTC tz-aware di storage. UI render ke `Asia/Makassar`.
2. ✅ **Sumber data**: API live exchange jadi prioritas — **Binance API utama**, lalu Hyperliquid, lalu Aster. Binance Vision (CSV bulk) hanya untuk eksperimen historis panjang.
3. ✅ **Storage strategi: HYBRID** — fitur deterministik pre-computed di parquet, fitur parametrik on-the-fly + cache.
4. ✅ **Footprint = fitur penuh** — bukan sekadar visualisasi, tapi sumber feature numerik (imbalance, stacked imbalance, delta per level) untuk strategi.
5. ✅ **Aturan migrasi: "Move, Don't Rewrite"** — logika TPO/VP/Aggression/Footprint existing **tidak diubah satu baris pun**.

---

## 🧩 Sub-modul Pilar 1

```
_1_data_n_research/
├── io/                      # 1. ACQUIRE — adapter sumber data
│   ├── base.py              # Protocol DataSource
│   └── sources/
│       ├── binance_api.py       # ✨ utama (REST + WS)
│       ├── binance_vision.py    # bulk CSV (eksperimen)
│       ├── hyperliquid.py
│       └── aster.py             # placeholder
│
├── normalize/               # 2. NORMALIZE → OHLCV_Candle schema
│   ├── schema.py            # ✅ SUDAH DIBUAT — single source of truth
│   └── validators.py        # gap, duplicate, sanity tambahan
│
├── features/                # 3. ENRICH → Feature_Frame
│   ├── tpo.py               # ✅ COPIED dari _visual/...research_cmp_helper/TPO.py
│   ├── tpovp.py             # ✅ COPIED dari tpovp.py
│   ├── aggression.py        # ✅ COPIED dari Aggression.py
│   ├── price_level.py       # ✅ COPIED dari PriceLevel.py
│   ├── tpo_historical.py    # ✅ COPIED dari TPO_hist.py
│   ├── volume_profile.py    # 🔜 split dari tpovp.py (tahap 2)
│   ├── footprint.py         # 🔜 extract numerik dari TPO.py (tahap 2)
│   └── registry.py          # 🔜 daftar fitur toggleable
│
├── api.py                   # 4. PUBLIC API — load_features(...)
└── cache.py                 # 5. CACHE LAYER (RAM + disk)
```

> Folder `_quant_core_visual/_1_data_n_research/figures/` akan menampung Plotly figure (Footprint_Figure, TPO_Figure, dll) — di-extract dari `TPO.py` di tahap 2.

---

## 📐 Schema (`normalize/schema.py`) — Sudah Dibuat ✅

3 tier kolom:

### TIER 1 — CORE (13 kolom, wajib di parquet)
| Kolom | Tipe | Catatan |
|---|---|---|
| `datetime` | `datetime64[ns, UTC]` | Index utama, tz-aware UTC |
| `open` `high` `low` `close` | `float64` | OHLC standar |
| `volume` | `float64` | Base asset |
| `taker_buy_base_asset_volume` | `float64` | 0 jika exchange tidak menyediakan |
| `trades` | `Int64` | Nullable |
| `symbol` | `category` | Denormalized untuk multi-symbol |
| `timeframe` | `category` | "1m", "5m", "1h", … |
| `taker_sell_vol` | `float64` | = `volume - taker_buy` (deterministik) |
| `delta` | `float64` | = `taker_buy - taker_sell` (deterministik) |
| `cumulative_delta` | `float64` | Rolling sum delta sejak awal segmen |

### TIER 2 — PARAMETRIC (9 kolom, on-the-fly + cache)
- `tpo_poc`, `tpo_vah`, `tpo_val`
- `vp_poc`, `vp_vah`, `vp_val`
- `delta_zscore`, `is_buy_spike`, `is_sell_spike`

### TIER 3 — FOOTPRINT (8 kolom, fitur penuh)
- `fp_imbalance_buy_max`, `fp_imbalance_sell_max`
- `fp_stacked_imbalance_buy`, `fp_stacked_imbalance_sell`
- `fp_total_delta`, `fp_delta_poc_price`, `fp_delta_min`, `fp_delta_max`

### Public API Schema
```python
from numora_quant._quant_core_calculation._1_data_n_research.normalize import (
    SCHEMA_VERSION,            # "1.0.0"
    validate_ohlcv,            # gerbang validator
    add_deterministic_features,# tambah delta, cumulative_delta
    CORE_DTYPES,
    PARAMETRIC_FEATURES,
    FOOTPRINT_FEATURES,
)
```

---

## 🔄 Status Migrasi (Tahap 1 — SELESAI)

### ✅ Sudah Selesai
| Aksi | Hasil |
|---|---|
| Buat branch `refactor/pillar-1-migration` | ✅ |
| Buat folder `_calculation/_1_data_n_research/{io,normalize,features,tests}` | ✅ |
| Buat folder `_visual/_1_data_n_research/figures/` | ✅ |
| Copy `TPO.py` → `features/tpo.py` (byte-identical) | ✅ |
| Copy `tpovp.py` → `features/tpovp.py` (byte-identical) | ✅ |
| Copy `Aggression.py` → `features/aggression.py` (byte-identical) | ✅ |
| Copy `PriceLevel.py` → `features/price_level.py` (byte-identical) | ✅ |
| Copy `TPO_hist.py` → `features/tpo_historical.py` (byte-identical) | ✅ |
| Buat `normalize/schema.py` + validator | ✅ tested |
| Hapus `TPOVP.py` kosong (placeholder) | ✅ |
| Commit ke branch | ✅ |

### 🔜 Tahap 2 — Split Compute vs Visual (next)
File `tpo.py` (1126 baris) campur compute & figure. Kita pisah:
- **Tetap di `features/tpo.py`** → fungsi compute (calculate_tpo_full, calculate_value_area, dll)
- **Pindah ke `_visual/_1_data_n_research/figures/footprint_figure.py`** → `Footprint_Figure`, `Footprint_Figure_Dynamic`, dan figure-figure Plotly lainnya

### ✅ Tahap 2 — Split Compute vs Visual [SELESAI]
- [x] `features/_tpo_compute.py` (pure compute) + `features/tpo.py` (shim) + `_visual/.../figures/tpo_figures.py` (Plotly)
- [x] `features/footprint.py` dengan extract metric numerik (imbalance, stacked, delta/level)
- [x] `features/volume_profile.py` (re-export tpovp)
- [x] `features/registry.py` dengan FEATURE_REGISTRY (mulai dgn aggression z-score)
- [x] Snapshot test: parity Ultra_TPO new vs old PASSED
- [x] 6 pytest test PASSED, commit `a141dc5`

### ✅ Tahap 3 — IO + Cache + Pipeline [SELESAI]
Bangun pintu data tunggal `load_features()` dengan pipeline lengkap:
- [x] `io/base.py` — Protocol `DataSource` + exception hierarchy
- [x] `io/binance_api.py` — REST adapter (Spot + USDⓈ-M Futures) dengan paginasi 1000 candle
- [x] `io/parquet_store.py` — facade tipis di atas parquete_manager (read_range, write_yearly, upsert)
- [x] `cache.py` — `FeatureCache` L1 RAM (LRU 32 entry) + L2 disk parquet
- [x] `api.py` — `FeatureLoader.load_features(...)` orchestrator pipeline
- [x] TPO/VP/Footprint handler khusus (segmenting + parameter custom)
- [x] 5 pytest test PASSED (schema, parquet round-trip, cache hit/miss, end-to-end, aggression-only)

Contoh pemakaian dari Pilar 2/UI:
```python
from numora_quant._quant_core_calculation._1_data_n_research.api import load_features

features = load_features(
    symbol="BTCUSDT", timeframe="5m",
    start="2025-01-01", end="2025-01-31",
    features=["aggression", "tpo", "vp", "footprint"],
    source="binance", derivative="spot",
    params={
        "tpo": {"block_size": "30min", "ticks_per_row": 1000, "va_percent": 70, "hours_segment": 24},
        "footprint": {"imbalance_threshold": 3.0},
    },
)
# features punya kolom: tpo_poc, vp_poc, fp_imbalance_buy_max, delta_zscore, dst.
```

### ✅ Tahap 4 — UI Wire-up [SELESAI]

UI Reflex sekarang masuk lewat **pintu tunggal Pilar 1** dengan strategi *non-breaking*:

**Adapter baru:** `_quant_core_visual/_1_data_n_research/_components/data_cmp/data_cmp_helper/feature_adapter.py`
- `load_monthly_df(symbol, timeframe, year_month, derivative, tz=Asia/Makassar, ...)` → bungkus `load_features()` untuk window 1 bulan kalender
- `load_daily_df(symbol, date_str, derivative, timeframe, tz=Asia/Makassar)` → bungkus `load_features()` untuk 1 hari
- **Fallback aman:** kalau parquet yearly Pilar 1 belum di-seed, otomatis jatuh ke `read_monthly_parquet` / `read_daily_parquet` legacy → UI **tidak akan crash** selama transisi
- Konversi tz: storage UTC → tampilan Asia/Makassar (sesuai konvensi UI lama)

**Konsumen yang sudah diwire-up:**
- `_components/research_cmp/research_chart_opt.py` → `Chart_State.set_Monthly_DF()` pakai `load_monthly_df`
- `_data_states.py` → `Data_State_Parquete_Getter.Get_Session_Data_Snapshot/Get_Data_Snapshot` pakai `load_daily_df`

**Validasi:** 16 pytest PASSED (11 lama + 5 baru tahap 4).
- Test 1: `load_monthly_df` pakai parquet Pilar 1 ketika ter-seed
- Test 2: fallback ke legacy bila Pilar 1 kosong tapi daily files ada
- Test 3: tz handling daily loader (None=UTC, default=Asia/Makassar)
- Test 4: empty result untuk simbol tidak ada (no crash)
- Test 5: window parser bulan (Dec edge → tahun naik)

**Tidak diubah:** logika TPO/VP/Aggression/Footprint, schema parquet, fungsi `numora_resampler`. Sesuai prinsip *Move, Don't Rewrite*.

### ✅ Tahap 5 — Cleanup [SELESAI]

Migrasi Pilar 1 sekarang **bersih**: tidak ada lagi modul ganda, tidak ada hardcoded host, tidak ada bug `rx.event`.

**Yang dihapus permanen:**
- Folder `numora_quant/_quant_core_visual/_1_data_n_research/_components/research_cmp/research_cmp_helper/` (5 file: TPO.py, TPO_hist.py, tpovp.py, Aggression.py, PriceLevel.py)
- `data_cmp_helper/parquete_manager copy.py`
- `research_cmp/research_BTC_chart_cmp backup.py`
- `research_cmp/research_chart_opt copy.py` & `research_chart_opt copy 2.py`

**Bug fix:**
- `Upload_cmp.py` — 3 method handler hilang `@` decorator (`Preview`, `Cancel_Upload`, `validate_n_create_parquete`) → sebelum perbaikan handler tidak teregistrasi sebagai event Reflex.

**Konfigurasi (config-driven):**
- 4 hardcoded `http://localhost:8000` di `Binance_Downloader_cmp.py` & `Upload_cmp.py` diganti env var `FASTAPI_INTERNAL_BASE_URL` (sesuai `.env.example`).
- Helper `_backend_url(path)` di `Binance_Downloader_cmp.py` jadi single point untuk konstruksi URL backend.

**Redirect import legacy:**
- `research_chart_figures.py` import `aggression_Figure` sekarang langsung dari `_quant_core_calculation/_1_data_n_research/features/aggression.py`.
- Komentar SHIM di `features/tpo.py` di-update; tidak ada lagi referensi legacy live.

**Validasi:** 15 PASSED + 1 SKIPPED (skip by design — test parity TPO terhadap modul lama yang memang sudah dihapus, sudah ber-`pytest.skip` fallback). Semua file UI lulus `py_compile`.

**Catatan:** Folder duplikat `app/_quant_core_calculation/` (jika ada) belum dihapus karena di luar scope Pilar 1; akan ditangani saat audit struktur app/ menyeluruh.

---

## 🚪 `load_features()` — Pintu Tunggal Akses Data

Belum diimplementasi (tahap berikutnya). Signature target:

```python
# _calculation/_1_data_n_research/api.py
def load_features(
    symbol: str,
    timeframe: str,
    start: pd.Timestamp,
    end: pd.Timestamp,
    features: list[str] | None = None,    # default: hanya CORE; pilih dari registry
    source: str = "binance",              # binance | binance_vision | hyperliquid | aster
    cache: bool = True,
) -> pd.DataFrame:
    """Pipeline: io.fetch → normalize.validate → features.enrich → cache → return."""
```

Contoh pemakaian dari Pilar 2:
```python
from numora_quant._quant_core_calculation._1_data_n_research.api import load_features

features = load_features(
    symbol="BTCUSDT", timeframe="5m",
    start=pd.Timestamp("2025-01-01", tz="UTC"),
    end=pd.Timestamp("2025-12-31", tz="UTC"),
    features=["tpo", "vp", "footprint", "aggression"],
)
# Strategi tinggal pakai: features["tpo_poc"], features["fp_imbalance_buy_max"], dst.
```

---

## 🎨 UI Research (`_quant_core_visual/_1_data_n_research/`)

### Yang Dipertahankan
- `index.py` — page layout
- `_data_states.py`, `_research_states.py` — Reflex states
- Komponen `data_cmp/`, `research_cmp/` — UI form, chart container, calendar

### Yang Akan Diupdate (Tahap 3)
- Import statement di komponen yang memanggil TPO/VP/Aggression/Footprint
- Penggunaan `load_features()` di state, menggantikan akses Parquet langsung

### Bug Backlog yang Perlu Diperbaiki
| Bug | Lokasi | Fix |
|---|---|---|
| `rx.event` tanpa `@` decorator | `Upload_cmp.py` | Tambah `@` |
| `parquete_manager copy.py` orphan | `data_cmp_helper/` | Hapus di Tahap 4 |
| `app/_quant_core_calculation/` duplikat kosong | `app/...` | Hapus di Tahap 4 |
| Hardcoded localhost di `Binance_Downloader_cmp.py` | sda | Ganti `os.getenv("FASTAPI_INTERNAL_BASE_URL")` |
| `config.json` bocor | root | Lihat `00_SECURITY_MIGRATION.md` |

---

## ✅ Checklist Pilar 1 (Definition of Done)

### Tahap 1 — Foundation [✅ SELESAI]
- [x] Branch `refactor/pillar-1-migration` dibuat
- [x] Folder structure `_calculation/_1_data_n_research/` siap
- [x] `schema.py` + validator + tests passing
- [x] File compute existing di-copy byte-identical ke `features/`
- [x] Commit & push

### Tahap 2 — Split Compute vs Visual [✅ SELESAI]
- [x] Pisah `tpo.py`: shim re-export, compute di `_tpo_compute.py`, figure di `_visual/.../figures/tpo_figures.py`
- [x] `features/footprint.py` dengan compute numerik (imbalance, stacked, delta per level)
- [x] `features/volume_profile.py` (extract dari `tpovp.py`)
- [x] `features/registry.py` dengan FEATURE_REGISTRY
- [x] Snapshot test: parity Ultra_TPO new vs old PASSED

### Tahap 3 — Pipeline & IO [✅ SELESAI]
- [x] Implementasi `io/base.py` (Protocol DataSource)
- [x] Implementasi `io/binance_api.py` (REST historis Spot + USDⓈ-M Futures)
- [x] Implementasi `io/parquet_store.py` (facade tipis ParquetStore)
- [x] Implementasi `cache.py` (L1 RAM LRU + L2 disk parquet)
- [x] Implementasi `api.py` `load_features()` + handler TPO/VP/Footprint
- [x] 5 pytest test PASSED

### Tahap 4 — UI Wire-up [✅ SELESAI]
- [x] `feature_adapter.py` (load_monthly_df + load_daily_df) dengan fallback legacy
- [x] `research_chart_opt.py` Chart_State pakai `load_monthly_df`
- [x] `_data_states.py` Data_State pakai `load_daily_df`
- [x] Tz handling UTC→Asia/Makassar dipertahankan
- [x] 5 pytest baru Tahap 4 PASSED (total 16 PASS, 0 regresi)
- [x] Sintaks semua file UI valid (`py_compile`)

### Tahap 5 — Cleanup [✅ SELESAI]
- [x] Hapus folder `research_cmp_helper/` (5 file Python)
- [x] Hapus 4 file `*copy*.py` / `*backup*.py` orphan
- [x] Fix 3 bug `@rx.event` missing di `Upload_cmp.py`
- [x] Ganti 4 hardcoded localhost → env var `FASTAPI_INTERNAL_BASE_URL`
- [x] Redirect import `Aggression` ke calculation layer
- [x] 15 PASS + 1 SKIP (skip by design), semua UI lulus py_compile

### Out-of-scope (Tindak lanjut terpisah)
- [ ] Audit struktur `app/_quant_core_calculation/` (jika masih ada duplikat)
- [ ] Eksekusi `00_SECURITY_MIGRATION.md` (rotasi key + git filter-repo)
- [ ] Merge branch `refactor/pillar-1-migration` ke `main`
