# 🧭 Numora Quant — Master Blueprint

> Dokumen ini menjelaskan **bagaimana 5 pilar tersambung sebagai satu rantai**.
> Tujuannya: jawab pertanyaan "output pilar X jadi input pilar mana?" sehingga setiap pilar dibangun dengan **kontrak data yang sama**.

---

## 🎯 Filosofi Numora Quant

> *"Data → Insight → Hipotesis → Bukti → Eksekusi → Pembelajaran"*

Setiap candle yang masuk ke dalam sistem akan melalui 5 transformasi:
1. **Data** — Dimasak menjadi struktur Parquet yang konsisten + ditambah fitur turunan (TPO, VP, Aggression).
2. **Strategy** — Dirumuskan jadi aturan: *"jika kondisi X di TPO/VP, ambil aksi Y, dengan risiko Z."*
3. **Backtest** — Aturan diuji ke ribuan candle masa lalu → keluarkan metrik performa.
4. **Execution** — Aturan yang lolos backtest dijalankan ke pasar (paper dulu, lalu live).
5. **Evaluation** — Hasil eksekusi nyata vs ekspektasi backtest → feedback ke Strategy & Data.

```
┌─────────────┐   features    ┌──────────────┐   signals    ┌──────────────┐
│  1. DATA &  │ ────────────► │ 2. STRATEGY  │ ───────────► │ 3. BACKTEST  │
│  RESEARCH   │               │ & RISK MGMT  │              │ & OPTIMIZE   │
└─────────────┘               └──────┬───────┘              └──────┬───────┘
       ▲                             │                              │
       │ feedback                    │ approved strategy            │ best params
       │ (re-research)               ▼                              ▼
       │                      ┌──────────────────────────────────────┐
       │                      │ 4. EXECUTION & PAPER TRADE           │
       │                      │  (Hyperliquid / Binance / Aster)     │
       │                      └──────────────────┬───────────────────┘
       │                                         │ trade journal
       │                                         ▼
       │                      ┌──────────────────────────────────────┐
       └──────────────────────│ 5. EVALUATION (live vs backtest)     │
                              └──────────────────────────────────────┘
```

---

## 🧱 Arsitektur Folder yang Diusulkan

Saat ini kamu sudah punya pemisahan `_quant_core_calculation` (logika) vs `_quant_core_visual` (UI). **Aku usulkan untuk dipertahankan & dipertajam** sebagai berikut:

```
numora_quant/
├── _quant_core_calculation/          # ⚙️  Pure Python, no Reflex, no Plotly
│   ├── _1_data_n_research/
│   │   ├── io/                       # parquet read/write, downloader Binance/Hyperliquid
│   │   ├── features/                 # tpo.py, volume_profile.py, aggression.py, price_level.py
│   │   ├── resampler.py
│   │   └── schema.py                 # 🔑 single source of truth kontrak DataFrame
│   ├── _2_strategy/
│   │   ├── base.py                   # abstract Strategy class
│   │   ├── risk/                     # var.py, sharpe.py, sortino.py, mdd.py, monte_carlo.py
│   │   └── library/                  # strategi konkret: tpo_breakout.py, vp_meanreversion.py, dst
│   ├── _3_backtest_n_optimizing/
│   │   ├── engine.py                 # event-driven backtest loop
│   │   ├── portfolio.py              # position, equity, fees, slippage
│   │   ├── metrics.py                # PnL, win rate, Sharpe live, profit factor
│   │   └── optimizer.py              # grid / random / bayesian (Optuna)
│   ├── _4_execution_n_paper_trade/
│   │   ├── adapters/                 # hyperliquid_adapter.py, binance_adapter.py, paper_adapter.py
│   │   ├── order_router.py
│   │   └── trade_journal.py          # write ke parquet/sqlite
│   └── _5_evaluation/
│       ├── reconciler.py             # bandingkan trade journal vs backtest
│       ├── attribution.py            # mana strategi/feature yang paling kontribusi PnL
│       └── reports.py
│
├── _quant_core_visual/               # 🎨 Reflex states + Plotly figures
│   ├── _1_data_n_research/           # (sudah ada)
│   ├── _2_strategy/                  # (placeholder)
│   ├── _3_backtest_n_optimizing/
│   ├── _4_execution_n_paper_trade/
│   └── _5_evaluation/
│
├── _components/                      # shared UI: nav, card, chart, template
├── exchange/                         # broker connectors (live)
└── numora_quant.py                   # entry Reflex + FastAPI
```

### Aturan Pemisahan
| Folder | Boleh import | TIDAK boleh import |
|---|---|---|
| `_quant_core_calculation` | numpy, pandas, scipy, ta-lib, sdk exchange | reflex, plotly, fastapi |
| `_quant_core_visual` | semua di `_calculation` + reflex + plotly | API exchange langsung (lewat calculation/adapter saja) |
| `_components` | reflex, plotly | logika trading |

> **Manfaat**: kamu bisa unit-test seluruh `_calculation` tanpa nyalakan Reflex. Ini krusial buat backtest & risk math.

---

## 🔑 Kontrak Data (Schema) — Wajib Konsisten

Semua pilar bicara dengan struktur DataFrame yang sama. Definisikan sekali di `_calculation/_1_data_n_research/schema.py`:

### `OHLCV_Candle` (output Pilar 1)
| kolom | tipe | catatan |
|---|---|---|
| `datetime` | `pd.Timestamp` (tz-aware UTC) | index utama |
| `open` `high` `low` `close` | `float64` | |
| `volume` | `float64` | base asset |
| `taker_buy_base_asset_volume` | `float64` | dari Binance Vision; isi 0 kalau exchange tidak menyediakan |
| `trades` | `int64` | nullable |
| `symbol` | `str` (kategori) | denormalized buat multi-symbol |
| `timeframe` | `str` (kategori) | "1m", "5m", dst |

### `Feature_Frame` (output enrich, input ke Pilar 2)
DataFrame `OHLCV_Candle` + kolom turunan:
- `tpo_poc`, `tpo_vah`, `tpo_val`
- `vp_poc`, `vp_vah`, `vp_val`
- `delta`, `delta_zscore`, `is_buy_aggression`, `is_sell_aggression`
- (extensible) `ema_20`, `atr_14`, `vwap`, dst.

### `Signal` (output Pilar 2 → input Pilar 3 & 4)
```python
@dataclass
class Signal:
    timestamp: pd.Timestamp
    symbol: str
    side: Literal["LONG", "SHORT", "FLAT", "EXIT"]
    confidence: float          # 0..1
    entry_price: float
    stop_loss: float
    take_profit: float | None
    size_hint: float           # raw size, akan di-rescale risk manager
    strategy_id: str
    meta: dict                 # konteks: VAH/VAL/POC saat sinyal terbit
```

### `Trade` (output Pilar 3 backtest & Pilar 4 live → input Pilar 5)
```python
@dataclass
class Trade:
    trade_id: str
    strategy_id: str
    symbol: str
    side: Literal["LONG", "SHORT"]
    entry_time: pd.Timestamp
    exit_time: pd.Timestamp | None
    entry_price: float
    exit_price: float | None
    size: float
    fees: float
    realized_pnl: float | None
    source: Literal["backtest", "paper", "live"]
    signal_meta: dict          # ikut dibawa untuk evaluation
```

### `BacktestReport` (output Pilar 3 → input Pilar 4 & 5)
```python
@dataclass
class BacktestReport:
    strategy_id: str
    params: dict
    period: tuple[pd.Timestamp, pd.Timestamp]
    metrics: dict              # sharpe, sortino, mdd, var, profit_factor, win_rate
    equity_curve: pd.Series
    trades: list[Trade]
    monte_carlo: dict | None
```

> **Aturan**: setiap kali kamu menambah kolom/field baru, update schema.py + bump versi (`SCHEMA_VERSION="1.x"`). Backtest engine akan reject DataFrame dengan versi tidak cocok.

---

## 🔌 Cara Tiap Pilar Menyambung

### Pilar 1 → 2
- Pilar 1 menyediakan **`load_features(symbol, timeframe, start, end) -> Feature_Frame`** sebagai satu-satunya pintu masuk data ke Strategy.
- UI Research di Pilar 1 hanyalah **inspector visual** untuk Feature_Frame yang sama.

### Pilar 2 → 3
- Strategy adalah **fungsi murni**: `Strategy.generate_signals(features: Feature_Frame, params: dict) -> list[Signal]`.
- Risk manager adalah **fungsi murni**: `RiskManager.size(signal, portfolio_state) -> float`.
- Backtest tinggal me-replay candle, panggil `generate_signals` per bar, lalu eksekusi via `Portfolio` virtual.

### Pilar 3 → 4
- Output backtest yang lulus threshold (mis. Sharpe ≥ 1.5, MDD ≤ 15%) di-tag sebagai **"approved strategy"** dan disimpan ke `_calculation/_2_strategy/library/<strategy>/approved_<timestamp>.json` (params + metrik).
- Pilar 4 hanya boleh menjalankan strategi yang ada di approved list (safety guard).

### Pilar 4 → 5
- Setiap order paper/live menulis ke **trade_journal.parquet**. Kolomnya = `Trade` schema.
- Pilar 5 mengambil trade_journal + backtest_report, lalu menghasilkan **slippage report**, **expectancy drift**, dan **strategy decay alert**.

### Pilar 5 → 1 & 2 (loop)
- Kalau decay terdeteksi (misal Sharpe live < 50% Sharpe backtest selama 30 hari), Pilar 5 men-trigger:
  - Re-research di Pilar 1 (apakah regime berubah?)
  - Re-optimize / disable strategy di Pilar 2.

---

## 🚦 Roadmap Eksekusi (urutan disarankan)

| Tahap | Deliverable | Estimasi effort |
|---|---|---|
| **0** | Security migration + folder restructure (sudah disiapkan) | ½ hari |
| **1A** ✅ | Pindahkan TPO/VP/Aggression/Footprint ke `_calculation/_1_data_n_research/features/` + buat `schema.py` & `normalize.py` | SELESAI (Tahap 1–2) |
| **1B** ✅ | Bangun `load_features()` API + cache layer (L1 RAM LRU + L2 disk parquet) + IO adapter Binance | SELESAI (Tahap 3) |
| **1C** ✅ | UI wire-up (Chart_State / Data_State pakai `load_features()`) + cleanup folder lama + fix bug `Upload_cmp` + env var | SELESAI (Tahap 4–5) |
| **2A** | `Strategy` base class + 1 strategi contoh (mis. *VAH/VAL Mean Reversion*) | 2 hari |
| **2B** | Risk metrics (VaR, Sharpe, Sortino, MDD, Monte Carlo) | 2-3 hari |
| **2C** | UI Strategy builder (form params + preview) | 2 hari |
| **3A** | Backtest engine (event-driven, vectorized first) | 3-5 hari |
| **3B** | Optimizer (Optuna integration) | 2 hari |
| **3C** | UI Backtest report (equity curve, trade list, heatmap params) | 2-3 hari |
| **4A** | Adapter abstraction + Hyperliquid testnet | 3 hari |
| **4B** | Order router + paper engine | 2 hari |
| **4C** | UI Execution console + safety dialog | 2 hari |
| **5A** | Reconciler + attribution | 2-3 hari |
| **5B** | UI Evaluation dashboard | 2 hari |

> Total kasar: ~5–6 minggu kerja fokus untuk MVP utuh.

---

## 📝 Konvensi Kode

- **Bahasa komentar**: Indonesia (sesuai gaya kodemu sekarang).
- **Naming class**: PascalCase. `Strategy`, `BacktestEngine`, `RiskManager`.
- **Naming function**: snake_case. `load_features`, `generate_signals`.
- **State Reflex**: suffix `_State` (`Chart_State`, `Strategy_State`).
- **Async first**: semua I/O (download, read parquet besar) pakai `async` + `httpx`.
- **Logger**: `loguru` (lebih nyaman dari logging stdlib).
- **Test**: pytest, file `_test.py` di sebelah modul (`tpo.py` ↔ `tpo_test.py`).

---

## 📂 Lanjutan
- [02_PILAR_1_DATA_RESEARCH.md](./02_PILAR_1_DATA_RESEARCH.md) — detail granular pilar 1
- 03_PILAR_2_STRATEGY.md *(akan dibuat berikutnya)*
- 04_PILAR_3_BACKTEST.md
- 05_PILAR_4_EXECUTION.md
- 06_PILAR_5_EVALUATION.md
