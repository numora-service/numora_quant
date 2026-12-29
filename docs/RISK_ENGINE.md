# Risk engine dasar (M3)

Kode: `numora_quant/_quant_core_calculation/_2_strategy/risk/`. Tes: `_2_strategy/tests/test_risk_engine.py`.

## Apa ini

Satu pintu yang dilewati setiap rencana order sebelum dikirim. Engine menerima keadaan akun dan niat order
dari strategi, lalu menjawab: **disetujui dengan ukuran sekian**, atau **ditolak karena alasan ini**.

Engine tidak mengirim order, tidak membuka koneksi, dan tidak memakai API key. Sejak M4 mesin backtest
memanggilnya untuk setiap order (lihat `docs/BACKTEST.md`); live engine (M6) akan memakai engine yang sama,
sehingga aturan risikonya identik di kedua tempat.

## Kegunaan

Strategi hanya menentukan arah, harga masuk, dan stop. Berapa banyak yang dibeli ditentukan engine dari satu
pertanyaan: **berapa uang yang rela hilang bila stop kena?**

```
qty = uang yang rela hilang / rugi per 1 unit bila stop kena
```

Rugi per unit sudah memuat jarak ke stop, biaya masuk dan keluar, dan slippage. Jadi stop yang jauh memberi
ukuran kecil, stop yang dekat memberi ukuran besar, dan rugi saat stop kena kira-kira sama di setiap trade.

## Cara mencoba

```bash
python scripts/risk_check.py --side long --equity 1000 --entry 90000 --atr 150
```

Tanpa `--step`, `--min-qty`, dan `--min-notional`, aturan ukuran order diambil dari endpoint publik Binance.
Contoh keluaran (aturan bursa diisi manual dengan angka contoh, bukan angka resmi):

```
Rencana : LONG BTCUSDT, masuk 90,000.00, stop 89,700.00 (0.33% dari harga)
Akun    : ekuitas 1,000.00, risiko per trade 0.50%
Bursa   : step 0.001, min qty 0.001, min notional 100 (sumber: argumen perintah)
DISETUJUI: qty 0.011, nilai order 990.00
  Leverage sesudah order : 0.99x (batas 3x)
  Rugi bila stop kena    : 4.68 (0.47% ekuitas), 30% di antaranya biaya dan slippage
  Pembatas ukuran        : RISK
```

Kode keluar: 0 disetujui, 1 ditolak, 2 masukan salah atau aturan bursa tidak bisa diambil.

## Aturan bawaan

Semua angka di bawah adalah **asumsi awal yang berhati-hati, belum disetujui pemilik**. Ubah lewat `RiskConfig`.

| Aturan | Bawaan | Arti |
|---|---|---|
| `risk_per_trade` | 0,5% | Bagian ekuitas yang boleh hilang bila satu trade kena stop, termasuk biaya |
| `daily_loss_limit` | 2% | Ekuitas turun sebesar ini sejak awal session: order baru berhenti sampai session berikutnya |
| `max_drawdown` | 10% | Ekuitas turun sebesar ini dari puncaknya: kill switch aktif, harus direset manual |
| `max_leverage` | 3x | Total nilai semua posisi dibagi ekuitas |
| `max_symbol_leverage` | sama dengan `max_leverage` | Nilai posisi satu simbol dibagi ekuitas |
| `max_open_positions` | 1 | Jumlah simbol yang boleh punya posisi sekaligus |
| `max_trades_per_session` | 10 | Jumlah posisi baru per session |
| `max_consecutive_losses` | 3 | Rugi beruntun sebanyak ini: berhenti sampai session berikutnya |
| `min_stop_fraction` | 0,1% | Jarak stop minimum terhadap harga masuk |
| `fee_rate` | 0,05% per sisi | 0,1% pulang pergi, sesuai `AGENTS.md` |
| `slippage_rate` | 0,02% per sisi | Asumsi, belum diukur dari data order sungguhan |
| `session_start_utc_hour` | 0 | Awal session 00.00 UTC = 08.00 WITA, sama dengan indikator `session_stats` |

## Urutan pemeriksaan

Order **pengurang posisi** (`reduce_only=True`) selalu disetujui selama ada posisi berlawanan arah yang bisa
dikurangi. Ini berlaku juga saat kill switch aktif atau batas harian tercapai, supaya posisi selalu bisa ditutup.

Order **pembuka posisi** melewati pemeriksaan berikut. Semua alasan penolakan dilaporkan sekaligus.

1. Kill switch, batas rugi harian, rugi beruntun, jumlah trade per session.
2. Masukan: ekuitas, harga, dan stop harus angka yang sah. Order tanpa stop ditolak.
3. Stop harus di sisi yang benar dan tidak lebih dekat dari `min_stop_fraction`.
4. Posisi: tidak boleh ada posisi berlawanan di simbol yang sama; jumlah simbol terbuka di bawah batas.
5. Aturan bursa untuk simbol itu harus sudah dimuat.
6. Ukuran = yang terkecil dari: jatah risiko per trade, sisa jatah rugi session, sisa leverage total, sisa
   leverage simbol, qty maksimum bursa. Lalu dibulatkan **ke bawah** ke kelipatan `stepSize`.
7. Bila hasilnya di bawah qty minimum atau nilai order minimum bursa, order **ditolak**. Ukuran tidak pernah
   dibulatkan ke atas, karena itu berarti mengambil risiko lebih besar dari yang diizinkan.

## Cara membaca keputusan

`RiskDecision` memuat `approved`, `qty` dan `qty_text` (teks persis untuk dikirim ke bursa), `notional`,
`risk_amount` (perkiraan rugi bila stop kena), `risk_fraction`, `leverage_after`, `bound_by`, `reasons`, dan
`messages`.

`bound_by` menjelaskan apa yang menentukan ukuran:

| Nilai | Arti |
|---|---|
| `RISK` | Ukuran ditentukan jatah risiko per trade. Ini keadaan normal |
| `DAILY_BUDGET` | Sisa jatah rugi session lebih kecil dari jatah per trade, jadi ukuran diperkecil |
| `LEVERAGE`, `SYMBOL_LEVERAGE` | Stop terlalu dekat sehingga ukuran dari risiko melewati batas leverage |
| `MAX_QTY` | Terbentur qty maksimum per order di bursa |
| `REDUCE_ONLY` | Order pengurang posisi |

Kode alasan penolakan:

| Kode | Arti | Kapan terbuka lagi |
|---|---|---|
| `KILL_SWITCH` | Kill switch aktif | Setelah direset manual |
| `DAILY_LOSS_LIMIT` | Ekuitas turun sampai batas harian | Session berikutnya (08.00 WITA) |
| `MAX_CONSECUTIVE_LOSSES` | Rugi beruntun mencapai batas | Session berikutnya |
| `MAX_TRADES_PER_SESSION` | Jumlah trade session ini sudah penuh | Session berikutnya |
| `MAX_OPEN_POSITIONS` | Jumlah simbol dengan posisi sudah penuh | Setelah ada posisi yang ditutup |
| `OPPOSITE_POSITION` | Ada posisi berlawanan di simbol itu | Setelah posisi itu ditutup |
| `INVALID_INPUT` | Harga, ekuitas, atau stop kosong atau bukan angka | Perbaiki masukan |
| `INVALID_STOP` | Stop di sisi yang salah | Perbaiki stop |
| `STOP_TOO_TIGHT` | Stop lebih dekat dari `min_stop_fraction` | Jauhkan stop |
| `NO_EQUITY` | Ekuitas nol atau negatif | Setelah ada ekuitas |
| `NO_SYMBOL_FILTERS` | Aturan bursa simbol itu belum dimuat | Muat aturan bursa |
| `NO_RISK_BUDGET` | Sisa jatah rugi session habis | Session berikutnya |
| `LEVERAGE_FULL` | Batas leverage sudah terpakai penuh | Setelah posisi dikurangi |
| `BELOW_MIN_QTY` | Ukuran aman lebih kecil dari qty minimum bursa | Tambah ekuitas atau jauhkan stop |
| `BELOW_MIN_NOTIONAL` | Nilai order aman lebih kecil dari minimum bursa | Tambah ekuitas |
| `NO_POSITION_TO_REDUCE` | Order pengurang tetapi tidak ada posisi | Tidak ada yang perlu dilakukan |

## Batas rugi harian

- Diukur dari **ekuitas** (saldo ditambah untung rugi posisi yang masih terbuka), bukan hanya trade yang sudah
  tertutup. Jadi posisi yang sedang rugi ikut terhitung.
- Ekuitas awal session = ekuitas terakhir session sebelumnya. Bila engine tidak mengamati session sebelumnya,
  dipakai pengamatan pertama session ini.
- Sekali tercapai, tetap terkunci sampai session berikutnya walau ekuitas pulih.
- Ukuran order ikut mengecil saat mendekati batas, sehingga satu trade yang kena stop sesuai model biaya tidak
  melewati batas harian.

## Kill switch

Tiga cara aktif:

1. **Otomatis**: ekuitas turun `max_drawdown` dari puncaknya.
2. **Manual**: `engine.trip_kill_switch("alasan")`. Tombol di UI akan memanggil ini (M7).
3. **File**: bila `RiskEngine(kill_file=...)` diisi dan file itu ada. Tombol darurat dari luar proses: cukup
   buat file kosong di alamat itu.

Mematikannya hanya lewat `engine.reset_kill_switch("RESET")`. Kata `RESET` wajib persis, supaya tidak terpanggil
tanpa sengaja. Saat direset, puncak ekuitas dipasang ulang ke ekuitas terakhir. Kill switch ikut tersimpan
di `engine.save(path)`, jadi tetap aktif setelah proses dinyalakan ulang.

Kill switch **tidak menutup posisi**. Ia hanya menolak order pembuka. Menutup posisi tetap keputusan strategi
atau pemilik, dan order penutupnya selalu diizinkan.

## Aturan ukuran order bursa

`SymbolFilters` memuat `tickSize`, `stepSize`, `minQty`, `maxQty`, dan minimum notional. Angkanya **tidak
ditulis tetap di kode** karena Binance bisa mengubahnya; diambil dari `exchangeInfo` (endpoint publik):

```python
from numora_quant._quant_core_calculation._2_strategy.risk import fetch_symbol_filters, save_symbol_filters

filters = fetch_symbol_filters("BTCUSDT", market="futures")
save_symbol_filters("symbol_filters.json", {"BTCUSDT": filters}, source="Binance exchangeInfo")
```

Order `MARKET` memakai filter `MARKET_LOT_SIZE` bila ada, selain itu `LOT_SIZE`. Rincian dan sumber resminya
ada di `docs/BINANCE.md`.

## Seberapa besar biaya dibanding jarak stop

Angka deskriptif dari BTCUSDT futures, 1 Jan 2024 sampai 30 Apr 2026 (1.225.440 candle 1 menit, di luar
holdout), ATR 14 periode, biaya 0,05% dan slippage 0,02% per sisi. Ini bukan pengujian strategi dan tidak
memuat return.

Cara baca: kolom "Bagian biaya" adalah porsi rugi saat stop kena yang habis untuk biaya dan slippage, bukan
untuk gerak harga. Makin besar angkanya, makin sulit strategi itu menutup biayanya. Kolom "Ditolak" adalah
porsi candle yang jarak stopnya di bawah `min_stop_fraction` 0,1%.

| Timeframe | Stop | Jarak stop (median) | Bagian biaya | Ditolak `STOP_TOO_TIGHT` |
|---|---|---|---|---|
| 1 menit | 1 x ATR | 0,06% | 70% | 78% |
| 1 menit | 2 x ATR | 0,12% | 53% | 38% |
| 1 menit | 3 x ATR | 0,18% | 43% | 18% |
| 5 menit | 2 x ATR | 0,33% | 30% | 2,5% |
| 15 menit | 2 x ATR | 0,62% | 18% | 0,0% |
| 60 menit | 2 x ATR | 1,32% | 9,5% | 0,0% |
| 240 menit | 2 x ATR | 2,76% | 4,8% | 0,0% |

Artinya: stop berbasis ATR pada candle 1 menit membuat lebih dari separuh risiko habis untuk biaya. Ini sejalan
dengan temuan riset sebelumnya bahwa setup 1 jam pun belum menutup biaya 0,1%.

## Yang dijamin dan yang tidak

Dijamin oleh tes (dengan model biaya di atas dan stop terisi di harga stop):

- Rugi satu trade yang kena stop tidak melebihi `risk_per_trade`.
- Rugi beruntun dalam satu session berhenti sebelum melewati `daily_loss_limit`.
- Rugi beruntun lintas hari berhenti di kill switch; drawdown paling jauh `max_drawdown` ditambah satu trade.
- Keputusan pada waktu t tidak berubah oleh kejadian sesudah t, dan sama setelah engine dipulihkan dari file.

Tidak dijamin:

- **Harga melompati stop** (gap, likuidasi berantai). Rugi nyata bisa lebih besar dari `risk_amount`. Batas
  harian baru bereaksi setelah ekuitas yang turun itu teramati.
- **Order yang masih menunggu terisi** tidak diketahui engine. Dua niat order pada saat yang sama bisa
  sama-sama disetujui. Pemanggil (M6) harus menunggu satu terisi sebelum mengajukan berikutnya.
- **Stop posisi yang sudah terbuka** tidak diketahui engine, jadi sisa jatah rugi session tidak dikurangi
  risiko posisi yang masih berjalan.
- **Setoran dan penarikan** harus dicatat lewat `record_cash_flow`. Bila tidak, penarikan terbaca sebagai rugi
  (order diblokir, arah yang aman) dan setoran terbaca sebagai untung.
- **Funding** dan **harga likuidasi** tidak dimodelkan. Funding baru terlihat lewat ekuitas.
- Engine tidak aman dipakai dari beberapa thread sekaligus.
- Order pengurang posisi tidak diperiksa terhadap minimum notional bursa.
