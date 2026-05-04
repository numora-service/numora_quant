# 📊 Pilar 1 — Data Engineering & Research

> **Misi**: menyajikan candle pasar dalam bentuk yang **bersih, cepat dibaca, dan kaya fitur**, lalu menyediakan ruang riset visual untuk merumuskan hipotesis.
>
> **Output utama**: `Feature_Frame` — DataFrame OHLCV + kolom turunan (TPO, VP, Aggression, dst.) yang akan dikonsumsi oleh **Pilar 2 (Strategy)**.

---

## 🧩 Sub-modul Pilar 1

```
_1_data_n_research/
├── io/                      # 1. ACQUIRE
│   ├── binance_vision.py    # bulk historis (kamu sudah punya)
│   ├── hyperliquid_live.py  # snapshot live (sudah ada di app/data/hype_api)
│   └── parquet_store.py     # CRUD parquet (refactor dari parquete_manager.py)
│
├── normalize/               # 2. NORMALIZE  → OHLCV_Candle schema
│   ├── schema.py            # 🔑 single source of truth
│   └── validators.py        # cek tz, gap, duplicate, dtype
│
├── features/                # 3. ENRICH    → Feature_Frame
│   ├── price_level.py       # row_size, price_bins, value_area
│   ├── tpo.py               # Time Price Opportunity (full + developing)
│   ├── volume_profile.py    # Volume Profile (full + developing)
│   ├── aggression.py        # delta, z-score, spike detection
│   ├── resampler.py         # 1m → 5m/15m/1h/...
│   └── registry.py          # daftar fitur yang bisa di-toggle
│
├── api.py                   # 4. PUBLIC API: load_features(...)
└── cache.py                 # in-memory + disk cache (LRU)
```

> **Catatan**: file di atas sengaja **tidak ada Reflex / Plotly**. Komponen visual ada di `_quant_core_visual/_1_data_n_research/` dan hanya **memanggil** `api.load_features(...)`.

---

## 1️⃣ Acquire — Mengambil Data Mentah

### 1.1 Sumber Data (Multi-Source Strategy)

| Sumber | Kelebihan | Kekurangan | Pakai untuk |
|---|---|---|---|
| **Binance Vision** (CSV bulk monthly/daily) | Gratis, lengkap, ada `taker_buy_volume` | Hanya pasangan Binance, latency hari kemarin | Backtest historis jangka panjang |
| **Hyperliquid SDK** | Real-time, perp dengan funding rate, native perp DEX | Coin list lebih terbatas | Live data + execution |
| **Aster** (rencana) | Diversifikasi venue | Belum diintegrasi | Future |

### 1.2 Konsolidasi Downloader (refactor)
Saat ini ada **dua entry point** terpisah:
- `app/data/hype_api/candle.py` → Hyperliquid
- `numora_quant/_quant_core_visual/_1_data_n_research/_components/data_cmp/data_cmp_helper/parquete_manager.py` → Binance Vision

Usulkan **satu interface adapter**:
```python
# _calculation/_1_data_n_research/io/__init__.py
class DataSource(Protocol):
    def fetch(self, symbol: str, timeframe: str,
              start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame: ...

class BinanceVisionSource(DataSource): ...
class HyperliquidSource(DataSource): ...
class AsterSource(DataSource): ...
```

UI Pilar 1 cukup pilih dropdown sumber → adapter yang dipanggil. Tidak perlu mengubah kode UI saat menambah source baru.

### 1.3 Penyimpanan: Parquet Hierarkis
Struktur sekarang sudah bagus, lanjutkan:
```
_offline_data/
└── {SYMBOL}/{derivative}/{timeframe}/
    ├── 2025-01.parquet   # bulanan untuk timeframe ≤ 1h
    ├── 2025-02.parquet
    ├── 2026.parquet      # tahunan untuk timeframe ≥ 1d
    └── ...
```
**Aturan tambahan**:
- Tambah file `_meta.json` per symbol → simpan rentang tanggal yang sudah di-cache, tick_size, last_sync_timestamp.
- Compress: `snappy` (cepat) untuk dev, `zstd` untuk archival.
- Tambah kolom `source` (str kategori) → audit asal data.

---

## 2️⃣ Normalize — Menyamakan Bentuk

### 2.1 OHLCV_Candle Schema (definitive)
```python
# _calculation/_1_data_n_research/normalize/schema.py
SCHEMA_VERSION = "1.0.0"

OHLCV_DTYPES = {
    "datetime": "datetime64[ns, UTC]",
    "open":     "float64",
    "high":     "float64",
    "low":      "float64",
    "close":    "float64",
    "volume":   "float64",
    "taker_buy_base_asset_volume": "float64",  # 0 jika tak tersedia
    "trades":   "Int64",                        # nullable
    "symbol":   "category",
    "timeframe":"category",
}

def validate_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    """Raise jika tidak comply, return df dengan dtype dipaksa benar."""
```

### 2.2 Validator Wajib
1. **Timezone**: semua datetime tz-aware UTC. UI boleh tampilkan `Asia/Makassar`, tapi storage = UTC.
2. **Gap detector**: cari hole > 1 candle, log warning. Penting untuk backtest yang akurat.
3. **Duplicate**: drop_duplicates by `datetime`.
4. **Sanity**: `high >= max(open, close, low)` & `low <= min(...)` & `volume >= 0`.
5. **Versi schema**: tolak DataFrame tanpa attribute `df.attrs["schema_version"]`.

> Validator ini dipanggil **sekali** pada saat data masuk ke parquet, bukan tiap kali dibaca. Tetapi semua function `_calculation` harus assert dtype di entry-point.

---

## 3️⃣ Enrich — Menambah Fitur

### 3.1 TPO (Time Price Opportunity)
**Apa**: peta distribusi harga berdasarkan waktu (huruf A-Z mengisi tiap baris harga). Output: profile, POC, VAH, VAL.

**Saat ini**: sudah ada di `tpovp.py` dan `TPO.py` (1126 baris — terlalu gemuk, perlu split). Logic-nya sudah benar.

**Usulan refactor** (`features/tpo.py`):
```python
@dataclass
class TPOResult:
    profile: pd.Series       # index=price, value=count_letter
    letters: dict[float, list[str]]
    poc: float
    vah: float
    val: float
    row_size: float
    block_size: str          # "30min"
    period: tuple[pd.Timestamp, pd.Timestamp]

def calculate_tpo(
    df_1m: pd.DataFrame,
    symbol: str,
    block_size: str = "30min",
    ticks_per_row: int = 100,
    va_percent: int = 70,
) -> TPOResult: ...

def calculate_developing_tpo(
    df_1m: pd.DataFrame, symbol: str, block_size: str, ...
) -> pd.DataFrame:    # kolom: datetime, poc, vah, val
    """Snapshot TPO yang ter-update tiap block — dipakai sbg fitur ML/strategi."""
```

### 3.2 Volume Profile
Sama struktur dengan TPO tapi pakai volume sebagai bobot. Kamu sudah punya `generate_volume_profile`. Pindahkan ke `features/volume_profile.py` dengan return `VPResult` analog `TPOResult`.

### 3.3 Aggression / Order Flow
**Apa**: net taker delta (buyer agresif vs seller agresif). Spike = candle dengan delta > 3σ.

Saat ini `Aggression.py` sudah menghitung dengan benar. Refactor ke:
```python
def add_aggression_features(df: pd.DataFrame, lookback: int = 100) -> pd.DataFrame:
    """Tambah kolom: delta, delta_zscore, is_buy_spike, is_sell_spike."""
```

### 3.4 Resampler
Sudah ada di `parquete_manager.py:resample_dataframe`. Pindahkan ke `features/resampler.py`. Tambah validasi: hasil resample harus tetap comply schema (especially `taker_buy_volume` ikut di-sum).

### 3.5 Feature Registry (kunci untuk skalabilitas)
```python
# features/registry.py
FEATURE_REGISTRY: dict[str, FeatureBuilder] = {
    "tpo":         TPOBuilder(block_size="30min", ticks_per_row=100),
    "tpo_dev":     DevelopingTPOBuilder(block_size="30min"),
    "vp":          VolumeProfileBuilder(ticks_per_row=100),
    "aggression":  AggressionBuilder(lookback=100),
    "ema_20":      EMABuilder(period=20),
    # ... bisa ditambah tanpa ubah struktur
}
```

UI Research di Pilar 1 menampilkan checkbox feature; user toggle → engine memanggil registry.

---

## 4️⃣ Public API

Satu pintu masuk untuk **semua pilar lain**:
```python
# _calculation/_1_data_n_research/api.py
def load_features(
    symbol: str,
    timeframe: str,
    start: pd.Timestamp,
    end: pd.Timestamp,
    features: list[str] = None,        # default: semua di registry
    source: str = "binance_vision",
    cache: bool = True,
) -> pd.DataFrame:                      # = Feature_Frame
    """
    Pipeline lengkap: io → normalize → enrich → return.
    Pilar 2/3/4 hanya boleh memanggil fungsi ini, tidak boleh menyentuh parquet langsung.
    """
```

Kontrak ini membuat Pilar 2-5 tidak peduli data datang dari Binance, Hyperliquid, atau Aster.

---

## 5️⃣ Cache Layer
- **L1 (RAM)**: `functools.lru_cache` di `load_features` — kunci = (symbol, timeframe, start, end, features tuple).
- **L2 (Disk)**: hash-based pickle di `.cache/features/` — invalidate bila `_meta.json.last_sync_timestamp` berubah.
- Tambah env `NUMORA_CACHE_DISABLE=1` untuk debugging.

---

## 6️⃣ UI Research (`_quant_core_visual/_1_data_n_research/`)

### 6.1 Tujuan UI
1. **Inspection**: visualisasi candle + overlay fitur (POC/VAH/VAL line, aggression marker).
2. **Hypothesis lab**: user pilih symbol + tanggal + fitur → lihat pola → catat insight.

### 6.2 Page Layout (rev)
```
┌──────────────────────────────────────────────────────────────────┐
│  [Symbol ▼] [TF ▼] [Source ▼]   [Date Range Picker]    [Refresh]│
├──────────────────────────────────────────────────────────────────┤
│                                                                  │
│           Monthly Chart (kerangka navigasi)                      │
│           - klik 1 hari = drill-down ke Session Chart            │
│                                                                  │
├──────────────────────────────────────────────────────────────────┤
│           Session Chart (24h, candle + TPO + VP overlay)         │
│           Right panel: profile bars + POC/VAH/VAL stats          │
├──────────────────────────────────────────────────────────────────┤
│  Feature Toggles: [✓ TPO] [✓ VP] [✓ Aggression] [ ] EMA20 ...    │
│  Notes editor (markdown) → simpan ke notes/{symbol}/{date}.md    │
└──────────────────────────────────────────────────────────────────┘
```

### 6.3 State (Reflex)
- `Research_State` — selected_symbol, timeframe, date_range, enabled_features (list[str]).
- `Chart_State` — main_dataframe (cache), figure_monthly, figure_session.
- `Notes_State` — markdown content, autosave.

### 6.4 Bug Saat Ini yang Perlu Diperbaiki
| Bug | Lokasi | Fix |
|---|---|---|
| `rx.event` tanpa `@` (decorator hilang) | `Upload_cmp.py` `Preview()`, `Cancel_Upload()`, `validate_n_create_parquete()` | Tambah `@` di depan `rx.event` |
| File `parquete_manager copy.py` (orphan) | `data_cmp_helper/` | Hapus |
| `app/_quant_core_calculation/_1_data_n_research/TPOVP.py` (kosong, duplikat) | `app/...` | Pilih satu lokasi (rekomendasi: hapus folder `app/_quant_core_calculation/`) |
| Hardcoded localhost di `Binance_Downloader_cmp.py` | sda | Ganti pakai `os.getenv("FASTAPI_INTERNAL_BASE_URL")` |
| `config.json` di-commit publik | root | Lihat `00_SECURITY_MIGRATION.md` |

---

## 7️⃣ Penyambung ke Pilar 2

Ketika Pilar 1 selesai, Pilar 2 cukup melakukan:
```python
from numora_quant._quant_core_calculation._1_data_n_research.api import load_features

features = load_features(
    symbol="BTCUSDT", timeframe="5m",
    start=pd.Timestamp("2025-01-01", tz="UTC"),
    end=pd.Timestamp("2025-12-31", tz="UTC"),
    features=["tpo_dev", "vp", "aggression"],
)

# Strategi tinggal pakai:
# - features["tpo_poc"], features["tpo_vah"], features["tpo_val"]
# - features["delta_zscore"], features["is_buy_spike"]
```

Inilah jembatan ke pilar berikutnya.

---

## ✅ Checklist Pilar 1 (Definition of Done)

- [ ] Schema `OHLCV_Candle` & `Feature_Frame` terdefinisi di `schema.py` + unit test
- [ ] `parquet_store.py` selesai dengan CRUD + `_meta.json`
- [ ] Adapter `BinanceVisionSource` & `HyperliquidSource` implement `DataSource` protocol
- [ ] TPO / VP / Aggression / Resampler dipindah ke `features/` + masing-masing ada `*_test.py`
- [ ] `load_features()` API berfungsi end-to-end
- [ ] Cache layer (L1 + L2) jalan
- [ ] Bug-bug di tabel 6.4 fixed
- [ ] Notes editor terintegrasi (markdown autosave)
- [ ] README pilar 1 dengan contoh pemakaian dari Pilar 2
