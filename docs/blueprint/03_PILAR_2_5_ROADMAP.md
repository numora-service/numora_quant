# 🗺️ Pilar 2 – 5 — Roadmap Ringkas

> Dokumen ringkasan untuk Pilar 2 sampai 5. Detail per-pilar akan dibuat setelah arah pilar 1 disepakati.

---

## 🎯 Pilar 2 — Strategy & Risk Management

### Ide Inti
Strategi = **fungsi murni** dari `Feature_Frame` ke `list[Signal]`.

### Library Strategi yang Bisa Dibangun dari TPO/VP-mu
| Strategi | Logika dasar | Fitur input |
|---|---|---|
| **Value Area Mean Reversion** | Sell di VAH, Buy di VAL, exit di POC | `tpo_vah`, `tpo_val`, `tpo_poc` |
| **Breakout dari Balance** | Jika harga break VAH dengan delta_zscore > 2 → LONG | `tpo_vah`, `delta_zscore` |
| **Single Print Hunter** | Cari area "tipis" (1 huruf) → magnet harga | `tpo letters` matrix |
| **POC Migration Trade** | POC bergeser searah trend → ride momentum | `developing_tpo` |
| **Aggression Climax Reversal** | Spike delta + harga di luar VA → fade | `is_buy_spike`, `tpo_vah` |

### Risk Manager (modul terpisah, bisa dipakai semua strategi)
- **Position sizing**: fixed fraction, Kelly fractional, volatility-adjusted (ATR based)
- **VaR**: historical, parametric, Monte Carlo
- **Sharpe / Sortino / Calmar**: rolling window
- **Maximum Drawdown** dengan recovery analysis
- **Monte Carlo simulation** untuk equity curve probabilistik

### UI yang Dibutuhkan
1. Strategy selector (dari registry)
2. Param form (auto-generate dari schema strategy)
3. Risk profile slider (conservative ↔ aggressive)
4. Live preview: paste 1 candle → show signal yang akan dihasilkan

### Output → Pilar 3
File `approved_strategies.json` berisi metadata strategy + range parameter yang akan diuji backtest.

---

## ⚗️ Pilar 3 — Backtest & Optimization

### Engine: 2 Lapis
1. **Vectorized Backtest** (cepat, untuk screening parameter): pakai pandas/numpy ops bulk.
2. **Event-driven Backtest** (akurat, untuk validasi): loop bar-by-bar, simulasikan latency, slippage, partial fill.

### Komponen
- **Portfolio**: tracking position, cash, equity, fees.
- **Execution simulator**: market order pakai next-bar open + slippage model (% + bid-ask spread proxy).
- **Metrics**: PnL absolut/relatif, hit rate, profit factor, Sharpe/Sortino/Calmar, MDD, exposure time, expectancy, MAE/MFE per trade.
- **Walk-forward analysis**: window in-sample / out-of-sample bergeser.

### Optimizer
- **Grid search** untuk param diskrit (≤ 4 dimensi)
- **Optuna (Bayesian/TPE)** untuk param kontinu
- **Multi-objective**: maksimasi Sharpe sambil minimasi MDD
- Output: heatmap + Pareto frontier

### UI
1. Backtest config (strategy + symbol + period + risk profile)
2. Equity curve interaktif + drawdown shading
3. Trade list (tabel dengan filter)
4. Param sensitivity heatmap
5. Tombol **"Promote to Paper Trade"** → kirim ke Pilar 4

### Aturan Kritis
- **Lookahead bias guard**: feature engine HANYA boleh pakai data ≤ candle saat ini saat replay (use `developing_*` versions).
- **Survivorship bias guard**: kalau backtest multi-symbol, simbol delisted tetap masuk.

---

## 🚀 Pilar 4 — Execution & Paper Trade

### Tiga Mode (selectable di UI dengan dialog konfirmasi)
| Mode | Source data | Eksekusi | Resiko uang |
|---|---|---|---|
| **Backtest** | Historis | Simulasi penuh | 0 |
| **Paper** | Live feed | Simulasi (di server kita) | 0 |
| **Live** | Live feed | Real order ke exchange | 💸 nyata |

### Adapter Pattern
```python
class ExchangeAdapter(Protocol):
    async def place_order(...) -> Order
    async def cancel_order(...) -> bool
    async def get_position(...) -> Position
    async def stream_candles(...) -> AsyncIterator[Candle]
```
Adapter konkret:
- `HyperliquidAdapter` — sudah punya SDK ✅
- `BinanceAdapter` — pakai `python-binance` (testnet dulu)
- `AsterAdapter` — TBD
- `PaperAdapter` — wraps adapter live tapi intercept order

### Order Router
- Route by symbol → adapter mapping config.
- **Pre-trade check**: cek approved strategy, cek risk limit harian (max DD/day), cek posisi total exposure.
- **Idempotency key**: tiap order tagged `{strategy_id}-{signal_timestamp}-{uuid4}` untuk recovery dari restart.

### Trade Journal
Setiap event → append ke `trade_journal.parquet`:
```
timestamp | strategy_id | symbol | side | qty | px | order_type |
status | fees | latency_ms | source(paper/live) | signal_meta(json)
```

### UI Execution
1. **Health panel**: status koneksi, last heartbeat, latency
2. **Active strategies**: list strategi yang running + toggle pause/resume
3. **Position monitor**: live PnL, exposure
4. **Order blotter**: open/filled/canceled (real-time)
5. **Kill switch** besar berwarna merah 🔴
6. **Confirmation modal** sebelum live mode (typed-in symbol + amount)

### Telegram Notifier (sudah punya skeleton)
- Order filled → ping
- Daily summary → push
- Risk limit hit → urgent ping

---

## 🔍 Pilar 5 — Evaluation

### Misi
Bandingkan **realita vs ekspektasi**, deteksi **strategy decay**, dan **belajar**.

### Reconciliation
Untuk tiap trade live, cari trade backtest yang setara (sama strategy_id + waktu sinyal). Hitung:
- **Slippage** = realized_price − expected_price
- **Latency** = exec_time − signal_time
- **Missed signals** = sinyal yang tidak ter-eksekusi (kenapa? cek log)

### Attribution
- PnL by strategy
- PnL by feature (apakah `tpo_breakout` lebih kontribusi dari `vp_meanreversion`?)
- PnL by regime (bull vs bear vs range — kategorisasi bisa pakai ADX/realized vol)

### Decay Detection
- Rolling Sharpe live vs Sharpe backtest → jika rasio < 0.5 selama N hari → alert.
- Distribution drift (KS test) feature live vs feature backtest → regime change indicator.

### Output
1. **Daily evaluation report** (markdown auto-generate, bisa kirim ke Telegram)
2. **Strategy health score** (0-100) di dashboard
3. **Feedback loop** ke Pilar 1 (mungkin perlu re-research) atau Pilar 2 (perlu re-optimize)

### UI
1. **Comparison view**: live equity vs backtest equity (overlay)
2. **Slippage histogram** per strategi
3. **Strategy leaderboard** (sortable: Sharpe live, Win rate live, ΔSharpe vs backtest)
4. **Drift heatmap** per fitur

---

## 🔁 Loop Kontinu Antar Pilar

```
        ┌────► Re-research data (regime shift detected)
        │
[Pilar 5] ─┼────► Re-optimize params (decay detected)
        │
        └────► Disable strategy (catastrophic decay)
```

Setiap kali keputusan loop diambil, simpan ke `docs/decisions/YYYY-MM-DD-<slug>.md` (Architecture Decision Record gaya Quant).

---

## 📌 Apa yang Dibangun Duluan?

Rekomendasi urutan:

1. **Pilar 1 selesai dulu** (folder structure + `load_features` + 1 fitur lengkap end-to-end). Tanpa ini, semuanya kosong.
2. **Pilar 2 minimum** (1 strategy contoh + risk metrics dasar Sharpe/MDD). Sederhana saja dulu.
3. **Pilar 3 vectorized backtest** untuk strategy itu. Lihat hasilnya. Iterate.
4. **Pilar 4 paper mode** dengan Hyperliquid testnet. Validate adapter.
5. **Pilar 5 reconciler** sederhana → buat dashboard live vs backtest.
6. **Iterate**: tambah strategi, optimizer, multi-symbol, dst.

> Prinsip: **end-to-end thin slice dulu, lalu pertebal**. Bukan satu pilar selesai 100% baru pindah ke pilar berikutnya — itu jebakan over-engineering.
