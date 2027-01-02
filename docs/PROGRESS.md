# PROGRESS — catatan antar sesi Numora Quant

Dibaca di awal sesi bersama `AGENTS.md`, diperbarui di akhir sesi. Tulis apa adanya, termasuk yang gagal.

Pembaruan terakhir: 1 Jan 2027 malam (chart Bebas di tab Simulasi, cabang `feat/sim-free-chart`; sebelumnya hasil uji
pemilik: funding sesudah holdout dan pengumpul potret opsi terbukti terhadap layanan asli).

## Status ringkas (audit 1 Jan 2027 malam, `main` @ `8a5c7b9`)

Semua PR sampai #66 sudah di-merge; tidak ada PR kode yang terbuka. Rinciannya, bukti, dan rencana perbaikan ada
di bagian "Audit gap penyelesaian". Tabel "Status milestone" di bawah adalah riwayat per milestone dan sebagian
kalimatnya ("menunggu review") sudah lewat; status terkini adalah daftar ini.

Arti label: IMPLEMENTED = kode dan tes ada di `main`. TESTED_WITH_MOCK = hanya pernah diuji dengan layanan
tiruan atau data buatan. VERIFIED_WITH_REAL_SERVICE = pernah berjalan terhadap server Binance asli atau Demo
Trading, dengan bukti tercatat. BLOCKED = tidak bisa dikerjakan atau diuji sampai penghalangnya hilang.
NEEDS_OWNER_DECISION = menunggu jawaban pemilik.

### IMPLEMENTED (kode + tes di `main`; 3.536 tes lulus, 1 dilewati)

- Data: unduhan candle, transaksi, open interest, arsip opsi 2023, funding; riwayat unduhan per tanggal.
- Riset: TPO, Volume Profile, Footprint, Aggression, Seasonal, tab ML (tipe candle, prediksi volatilitas,
  kemiripan profil).
- Strategy: daftar dan skor, Detail, Perbandingan, Metode (17 metode: 12 TERSEDIA, 1 RENCANA, 1 BUTUH DATA, 3
  BLOCKED), Simulasi (chart lightweight, indikator, skrip gaya Pine, profil, gamma), Risk (Monte Carlo iid dan
  blok), Portofolio (kosong sampai ada dua strategi LAYAK).
- Backtesting & Optimization: backtest dan walk-forward lewat klik, checklist, PBO, riwayat.
- Execution: live engine (replay, paper, demo, testnet), chart live, kotak posisi, volatilitas ML.
- Trade Evaluation: sesi demo dan akun asli (impor berkas), snapshot satu hari per trade.
- Risk engine pra-order (`RiskEngine.evaluate`): 12 aturan `RiskConfig`, dipakai backtest dan live engine.

### TESTED_WITH_MOCK (belum pernah menyentuh layanan asli)

- Order take profit di bursa (`place_take_profit`, `TAKE_PROFIT_MARKET`): tidak ada strategi yang mengisi
  `take_profit`, jadi belum bisa terpicu di Demo Trading.
- Order dikirim saat candle mulai (PR #46): tes memakai bursa tiruan; belum ada sesi Demo Trading sesudahnya.
- Penolakan order, kode -2022, harga terlewati, posisi yatim, keluar karena sinyal (batal stop lalu tutup).
- Pengumpul potret opsi (`collect_option_gex.py`): jawaban REST tiruan.
  Pembaruan 1 Jan 2027, 21.18 WITA: satu potret sudah terbukti di Mac pemilik (lihat VERIFIED). Yang masih
  hanya tiruan: mode berulang `--every` dan tampilan potret baru itu di chart Simulasi.
- Funding sesudah holdout lewat REST (`forward.parquet`): jawaban REST tiruan.
  Pembaruan 1 Jan 2027, 21.14 WITA: sudah terbukti lewat skrip di Mac pemilik (lihat VERIFIED). Yang masih
  hanya tiruan: tombol Funding di tab Data (`run_funding_job`) untuk rentang sesudah holdout.
- Trade Evaluation akun asli: berkas buatan; berkas ekspor Binance sungguhan belum pernah dicoba.
- Snapshot trade: sesi buatan; sesi Demo Trading sungguhan belum dicoba.

### VERIFIED_WITH_REAL_SERVICE (bukti tercatat)

- Binance Demo Trading, sesi `tn2` (30 sampai 31 Des 2026, Mac pemilik): kunci diterima, aturan simbol dari
  bursa (step 0,0001), dua order MARKET masuk terisi, dua order stop lewat Algo Order API terpasang (status
  `NEW`) lalu terpicu (`FINISHED`) dan menutup posisi, pencocokan posisi cocok, tanpa order ganda.
- Stream kline dan aggTrade Demo Trading (sesi `tn1` dua jam, `tn2`), stream kline produksi (sesi paper `coba1`).
- Arsip `data.binance.vision` dari sandbox: candle, aggTrades, open interest (2.068 hari), opsi (147 hari),
  funding Jan 2020 sampai Apr 2026 (76 bulan, 6.936 kejadian, checksum dicek).
- REST futures publik dari Mac pemilik (`risk_check.py`, unduhan candle).
- Funding sesudah holdout (1 Jan 2027, 21.14 WITA, Mac pemilik): `sync_funding.py --source rest` untuk 26 sampai
  31 Des 2026 menulis `forward.parquet` berisi 18 kejadian tanpa lubang.
- Pengumpul potret opsi (1 Jan 2027, 21.18 WITA, Mac pemilik): `collect_option_gex.py` menyimpan satu potret REST
  `eapi` (560 kontrak) ke `option/eoh/2027-01-01.parquet` dan `option/gex_1h/2027-01-01.parquet`.

### BLOCKED

- Verifikasi apa pun ke `fapi`, `eapi`, `demo-fapi` dari sandbox: HTTP 451 (dicek ulang 1 Jan 2027). Hanya bisa
  dari Mac pemilik; panduannya di `docs/OWNER_VERIFICATION.md`.
- Portofolio gabungan dan forward test: tidak ada strategi LAYAK; bukti baru hanya dari data sesudah 25 Des 2026.
- Gamma exposure, VPIN, order book imbalance sebagai sinyal: datanya tidak cukup (status katalog BLOCKED).
- Mode uang sungguhan di engine sesi: tidak ada dan tidak dikerjakan tanpa izin eksplisit. (Tiket order manual
  untuk akun asli ada sejak 2 Jan 2027; lihat bagian "Tiket order manual".)

### NEEDS_OWNER_DECISION

- Lima pelaksanaan sandbox saat memeriksa halaman Backtest (PR #61): dihitung berapa (usul aturan di bagian audit).
- Angka bawaan `RiskConfig` dan modal awal (terbuka sejak M3).
- Apakah satu walk-forward dihitung 1 pengujian (terbuka sejak M4; sementara: ya).
- Sesi Demo Trading baru `tn3` (+1 pengujian) untuk mengukur PR #46.
- Komponen risiko mana yang dibangun: VaR/ES, stress test, risiko likuidasi, monitoring drift (semuanya BELUM ada).
- Tombol batal backtest, pengujian beberapa strategi sekaligus, funding akun asli, tarikan otomatis kunci baca,
  seret stop di chart Execution (sudah diputuskan mau, belum dibangun), galeri snapshot.

## Status milestone

| Milestone | Isi | Status |
|---|---|---|
| M0 | `AGENTS.md`, struktur, CI, `PROGRESS.md` | Selesai, sudah di `main` |
| M1 | Binance client (REST, WebSocket, testnet) dan pipeline data | Selesai, sudah di `main` (PR #13). Pemindahan pengunduh UI ke `sync_klines` juga sudah di `main` (PR #14). REST futures dan testnet belum diuji ke server asli (lihat bawah) |
| M2 | Fitur dan indikator mode batch dan inkremental, uji paritas | Selesai, sudah di `main` (PR #15). 9 indikator; TPO, VP, Footprint tetap batch saja |
| M3 | Risk engine dasar | Selesai, sudah di `main` (PR #16, #17). Dipakai backtest sejak M4 dan live engine sejak M6. Aturan bawaan masih asumsi |
| M4 | Backtest, walk-forward, test tracker | Selesai, sudah di `main` (PR #19). Dua strategi acuan; belum ada strategi yang layak |
| M5 | ML: pembanding, HAR-X, LightGBM, GMM/HMM, conformal | Selesai, sudah di `main` (PR #20). Modul dan penilaian; tampilan aplikasi belum diubah (M7) |
| M6 | WebSocket market data dan live engine (replay, paper, testnet) | Bagian 1 (stream data pasar, live engine, replay, paper) sudah di `main` (PR #21, #22). Pemilik menjalankan sesi paper `coba1` ke server Binance asli di mesinnya (laporan pemilik). Bagian 2 (order uang mainan ke Binance Demo Trading, `--mode testnet`) selesai di PR #28, menunggu review pemilik; BELUM pernah dijalankan ke server Binance (sandbox ditolak HTTP 451), hanya diuji dengan bursa tiruan. Bagian 3 (order stop pelindung di bursa lewat Algo Order API) selesai di PR M6 bagian 3 (PR #29), ditumpuk di atas PR #28, menunggu review pemilik; juga hanya diuji dengan bursa tiruan |
| M7 | Chart live dan halaman UI | Bagian 1 (halaman Execution: chart live sesi paper, status akun dan risiko, mode demo) sudah di `main` (PR #23). Bagian 2 (Volume Profile, TPO, volume delta di chart live) selesai di PR M7 bagian 2, menunggu review pemilik (PR #26); di sandbox hanya diuji dengan sesi demo (candle buatan). Bagian 3 (Footprint di chart live dari stream aggTrade) selesai di PR M7 bagian 3, ditumpuk di atas PR #26, menunggu review pemilik; belum pernah tersambung ke Binance asli. Tampilan ML (M5) dan halaman pilar lain BELUM |
| M8 | Strategy List, Detail, perbandingan | Sudah di `main` (PR #30 lewat PR #31). Halaman penampil: hanya membaca daftar strategi dan test tracker. Pelengkap 30 Des (bersama PR M9): Daftar diurutkan dengan skor komposit dan memberi peringatan bila trade kurang dari 30; dua hal ini diminta prompt induk tetapi terlewat di PR #30. Portofolio belum ada. Tambahan 30 Des siang (PR jawaban pemilik): kurang dari 30 trade cukup peringatan (tetap berperingkat), replay dipisah dari hasil historis, Detail menampilkan kurva modal dari arsip, tab Risk berisi Monte Carlo urutan trade |
| M9 | Method Library tier 1, lalu tier berikutnya | Tier 1 di `main` (PR #32): katalog 17 metode di 5 tier, sub-tab Metode, strategi `tsmom`, triple barrier + meta-label + purged k-fold, GARCH(1,1). Walk-forward TSMOM (T000016): BELUM LAYAK. Sesudah jawaban pemilik 30 Des: arsip per catatan, Monte Carlo, tab Risk; pembanding acak (T000017) dan meta-labeling di atas `tsmom` dan `donchian_breakout` (T000018, T000019), semuanya BELUM LAYAK. Malam: `tsmom` dan `donchian_breakout` dengan funding historis (T000020, T000021) dan meta-labeling rancangan kedua (T000022, T000023), semuanya BELUM LAYAK; return grid diarsipkan dan PBO dicatat. GARCH ditunda pemilik. Tier berikutnya: lihat bagian per PR di bawah |

## Yang sudah ada (jangan ditulis ulang)

Isi PR #8 sampai #13 sudah ada di `main` sejak 29 Des 2026 (pemilik me-merge #13, yang ditumpuk di atas
#8–#12). Urutan tumpukannya dulu: #8, #9, #10, #11 (M0), #12 (hapus Hyperliquid), #13 (M1).

- `main`: Pilar 1 tahap 1–7. `load_features()` sebagai pintu tunggal data, registry fitur dan labeler
  (lihat `docs/CONTRIBUTING_FEATURES.md` dan `docs/CONTRIBUTING_LABELERS.md`), `io/binance_api.py` (REST klines
  spot dan futures), `io/parquet_store.py`, resampler, TPO, Volume Profile, Footprint, Aggression.
- PR #8: perbaikan sinkron volume Bear/Bull TPO dengan Footprint.
- PR #9: drill-down chart Research (Volume Profile per jam dan per menit), panel Setting chart, tab Seasonal,
  profil volatilitas.
- PR #10: tab Machine Learning. Tipe candle (GMM, dengan normalisasi nama hari) dan Prediksi Volatilitas
  (HAR-X + LightGBM untuk range, LightGBM kuantil untuk area harga, dihitung maju tiap bulan).
- Folder pilar 2–5 di `_quant_core_visual` hanya halaman kosong; di `_quant_core_calculation` baru `__init__.py`.

## M1: Binance client dan pipeline data (29 Des 2026)

Fakta Binance dan tautan sumbernya ada di `docs/BINANCE.md`. Semua kode baru ada di
`_quant_core_calculation/_1_data_n_research/`; tidak ada file lama yang diubah.

Selesai:

- `io/binance_endpoints.py`: alamat REST dan WebSocket per pasar (futures, spot, testnet), tabel bobot klines.
- `io/binance_client.py`: `BinanceRestClient` tanpa API key. Menghitung bobot, membaca header pemakaian,
  menunggu saat mendekati batas, mencoba lagi pada 429/5xx/gangguan jaringan, berhenti pada 418 dan 451.
- `io/binance_vision.py`: arsip bulk harian dengan verifikasi SHA-256.
- `io/binance_ws.py`: penyusun alamat stream dan pembaca pesan kline dan aggTrade. Tidak membuka koneksi.
- `normalize/data_quality.py`: `check_klines` (gap, duplikat, urutan, waktu tidak pas, OHLC tidak masuk akal).
- `io/kline_store.py` dan `io/kline_sync.py`: penulisan atomik tanpa dobel dan `sync_klines` inkremental
  (lanjut dari candle terakhir, candle yang belum tutup dibuang, data rusak ditolak, laporan kualitas JSON).
- `io/sync_cli.py` + `scripts/sync_binance.py`: perintah sekali jalan untuk sinkronisasi dan `--check`.
- 91 tes baru, semuanya dengan sesi tiruan (tanpa jaringan).

Uji terhadap server asli (dari sandbox, di luar CI, hasil ditulis ke folder sementara):

| Yang diuji | Hasil |
|---|---|
| Arsip futures 1m 20–21 Des 2026 lewat `sync_klines(source="vision")` | 2.880 candle; kedua file identik dengan file di store |
| Arsip futures 1d Feb–Mar 2026 | 59 candle; kedua file bulanan identik dengan file di store |
| Arsip spot 1m 30 Mar 2026 | 1.440 candle; identik kecuali kolom `close_time` (lihat temuan) |
| REST `data-api.binance.vision` spot 1m 30 Mar 2026 (2 permintaan) | 1.440 candle, sama dengan hasil arsip; lanjutan inkremental 121 candle |
| REST spot 1h hari berjalan | 18 diunduh, 1 candle belum tutup dibuang, 17 ditulis |
| REST `fapi.binance.com`, `demo-fapi.binance.com`, `api.binance.com` | GAGAL: HTTP 451 dari sandbox; client berhenti dengan `RegionBlockedError` |
| `check_klines` pada seluruh store | futures 1m 3.676.320 dari 3.676.320 candle (31 Des 2019–26 Des 2026), 0 gap, 369 candle volume nol; spot 1m 655.200; futures 1d 1.857; spot 1d 455; semuanya bersih |

Gagal atau belum terverifikasi:

- REST futures USD-M, testnet futures, dan REST spot utama belum pernah menjawab dari sandbox (HTTP 451).
  Perilaku client untuk host itu hanya terbukti lewat sesi tiruan. Perlu dijalankan di mesin pemilik.
- Jalur `/market` WebSocket testnet futures tidak disebut dokumentasi; alamatnya asumsi sampai M6.

Temuan:

- Kolom `datetime` di file store bertipe `timestamp[tz=Asia/Makassar]`, bukan UTC. Instannya benar dan nama
  file memakai tanggal UTC, jadi tidak ada data yang salah, tetapi ini tidak sama dengan aturan "storage UTC".
  M1 mempertahankannya agar TPO, Volume Profile, dan loader tidak berubah. Perlu keputusan pemilik.
- Semua 455 file spot 1m dan 15 file spot 1d menyimpan `close_time` dalam mikrodetik (arsip spot sejak 2025
  memakai mikrodetik; pengunduh lama mengubah waktu buka tetapi tidak `close_time`). File futures memakai
  milidetik. Kode baru selalu menulis milidetik. Tidak ada kode yang memakai `close_time`, jadi tidak ada
  hitungan yang terpengaruh; file lama tidak diubah.
- Contoh pesan kline di dokumentasi Binance tidak konsisten (low di atas open); `check_klines` menolaknya,
  dan itu sudah dijadikan tes.
- Dua format tulis masih hidup berdampingan: file harian (pengunduh UI dan kode M1) dan file tahunan
  (`ParquetStore.upsert`, dipakai `chart_loader._download`).

## M1 lanjutan: pengunduh UI dipindah ke `sync_klines` (29 Des 2026)

Selesai:

- `io/sync_service.py` (murni, tanpa Reflex dan FastAPI): `download_klines_range` (per bulan kalender,
  kegagalan satu bulan dicatat dan tidak membatalkan bulan lain), `JobBoard` (status unduhan di memori,
  satu unduhan per simbol/pasar/timeframe), `run_download_job`, `validate_request`.
- `io/kline_sync.py`: sumber arsip memakai arsip bulanan bila satu bulan diminta utuh, turun ke harian bila
  belum terbit.
- `numora_quant.py`: `POST /fast_api/download_vision` meneruskan klines sampai 1d ke `run_download_job`;
  aggTrades tetap ke fungsi lama. Baru: `GET /fast_api/download_status`.
- `Binance_Downloader_cmp.py`: tiga tombolnya menjadi event latar yang memantau status dan menampilkan
  ringkasan hasil. Tata letak tidak diubah.
- 34 tes baru (24 `test_sync_service.py`, 10 `tests/test_download_api.py`) dan 5 tes `tests/test_rxconfig.py`.

Perilaku yang berubah bagi pemakai:

- Isian "to" sekarang berlaku (dulu tombol mengirim `end_date = start_date`), juga untuk aggTrades.
- Baris "Monthly 1D" punya isian sendiri. Dulu ia berbagi isian dengan baris "Monthly", jadi yang diunduh
  bisa berbeda dengan yang tertulis di barisnya.
- "to" lebih awal dari "from", simbol yang bukan huruf/angka, dan pasar selain futures/spot ditolak dengan pesan.
- Klines: checksum arsip dicek, data rusak ditolak, hasil dan kekurangan data tampil di bawah tombol.
- Spot: `close_time` kini ditulis dalam milidetik (file spot lama mikrodetik; tidak ada kode yang memakainya).

Uji terhadap server asli (dari sandbox, di luar CI):

| Yang diuji | Hasil |
|---|---|
| `download_klines_range` futures 1m Feb–Mar 2026 (arsip bulanan), ke folder sementara | 84.960 candle; 59 dari 59 file identik dengan store |
| Futures 1d Jan–Mar 2026 | 90 candle; 3 dari 3 file identik |
| Spot 1m Mar 2026 | 44.640 candle; 31 dari 31 file identik setelah `close_time` dikeluarkan dari perbandingan |
| Futures 1m Des 2026 (bulan berjalan, arsip bulanan belum terbit, turun ke harian) | 38.880 candle; 26 file identik, 1 file belum ada di store; arsip 28 dan 29 Des belum terbit dan dilaporkan |
| Tombol di aplikasi (`reflex run` + browser), simbol ETHUSDT supaya data BTCUSDT tidak tersentuh | Monthly 1m Feb–Mar: 84.960 candle, hijau. Monthly 1D Apr–Mei: 61 candle, hijau. Daily 25–29 Des: 4.320 candle, oranye dengan catatan arsip belum terbit. "to" < "from": merah, ditolak. aggTrades: jalur lama terpanggil |

Folder ETHUSDT hasil uji sudah dihapus.

Temuan:

- GAGAL sebelum diperbaiki: di `reflex run`, penulis candle M1 membuat file `<nama>.parquet.tmp` di dalam
  folder project, dan hot reload menganggapnya perubahan kode. Backend restart di tengah unduhan: dari
  permintaan Feb–Mar hanya Februari yang tersimpan (28 file) dan status unduhannya hilang. Perbaikan: pola
  `.tmp` ditambahkan ke `HOTRELOAD_IGNORE_PATTERNS` di `rxconfig.py`; diuji ulang, 59 file tersimpan. Ada tes
  penjaganya. Ini juga berlaku untuk `scripts/sync_binance.py` bila dijalankan saat `reflex run` hidup.
- Arsip bulk tidak memuat hari berjalan. Tombol melaporkannya sebagai "arsip harian belum terbit".

Belum terverifikasi:

- Tombol belum dicoba di mesin pemilik (macOS). Jalur aggTrades hanya diuji sampai fungsi lamanya terpanggil
  (dengan simbol yang tidak ada), bukan unduhan aggTrades sungguhan.

## M2: indikator batch dan inkremental (29 Des 2026)

Penjelasan, tabel indikator, dan cara menambah indikator ada di `docs/INCREMENTAL_FEATURES.md`. Kode baru di
`_1_data_n_research/features/incremental/`.

Selesai:

- `bar.py` (`Bar`, konversi dari DataFrame store dan dari pesan kline), `base.py` (`IncrementalIndicator`,
  `Window`, registry `register_incremental` yang memasangkan class inkremental dengan fungsi batch-nya).
- `indicators.py`: 9 indikator. Empat sudah punya mode batch sebelumnya (`ema`, `bollinger`, `vwap`,
  `aggression_zscore`), lima baru (`atr`, `rsi`, `realized_vol`, `donchian`, `session_stats`).
- `batch.py`: mode batch lima indikator baru, `rolling_mean_std` (simpangan baku bergulir yang eksak), serta
  Bollinger dan Aggression z-score versi eksak.
- `pipeline.py`: `FeaturePipeline` (beberapa indikator per candle tutup; menolak candle mundur atau dobel;
  berhenti bila ada candle terlewat tanpa mengubah keadaan; `peek` untuk candle berjalan; simpan dan pulih
  keadaan lewat JSON).
- `parity.py` dan `parity_cli.py` + `scripts/check_feature_parity.py`: uji paritas, uji tanpa masa depan, uji
  simpan dan pulih.
- 122 tes baru (`tests/test_incremental_features.py`), data buatan dengan potongan harga datar dan volume nol.
  Tes sengaja diuji dengan merusak rumus (6 mutasi); satu mutasi lolos, lalu kasus ujinya ditambah.

Uji pada data sungguhan (di luar CI; hanya nilai indikator, tanpa return atau hasil strategi):

| Yang diuji | Hasil |
|---|---|
| Paritas 9 indikator (29 kolom), BTCUSDT futures 1m, 1 Jan 2020–30 Apr 2026, batas 1e-9 | 3.329.280 candle, 0 lubang, 0 baris berbeda. Selisih relatif terbesar 8,9e-11 (`delta_zscore`); 19 dari 29 kolom sama persis |
| Kecepatan mode inkremental, 9 indikator sekaligus | sekitar 16.000 candle per detik (62 mikrodetik per candle) di sandbox |
| Ukuran keadaan tersimpan (JSON), 9 indikator | sekitar 5 KB |
| GAGAL pada percobaan pertama: fungsi `bollinger` lama sebagai pembanding, rentang sama | 114 candle berbeda di `bb_upper` dan `bb_lower` (sampai 0,011 dolar), 115 di `bb_width`. Penyebab di temuan bawah |

Temuan:

- Bug lama diperbaiki: `_examples/vwap.py` dengan `anchor="session"` membagi waktu dengan angka nanodetik,
  padahal kolom `datetime` store bersatuan milidetik. Akibatnya VWAP "session" tidak pernah reset dan sama
  dengan `anchor="none"` (pada 3 hari data Maret 2026 selisihnya sampai 3,7% dari VWAP yang benar). Sekarang
  satuannya disamakan dulu. `anchor="day"` (bawaan) tidak terpengaruh.
- `rolling().std()` pandas menumpuk galat pembulatan seiring panjang data. Pada baris 2.538.552 dari 3,3 juta
  candle, 20 close yang sama persis (69.566,1) memberi simpangan baku 0,0057, bukan 0; dengan riwayat 1.000
  candle hasilnya 0. Dicek dengan hitungan pecahan eksak. Jadi hasil batch lama bergantung pada panjang data
  yang dimuat. Dampaknya kecil (paling besar 0,011 dolar di pita Bollinger), tetapi cukup untuk membuat uji
  paritas gagal, dan pada Aggression z-score jendela tanpa transaksi bisa dibagi angka sisa pembulatan
  alih-alih dikosongkan (terlihat di data buatan; di data sungguhan tidak ada jendela seperti itu). Fungsi lama tidak diubah; mode batch untuk paritas memakai `rolling_mean_std`.
- Rumus pita VWAP lama bukan varians tertimbang baku (selisih kuadrat memakai VWAP saat itu, bukan VWAP
  akhir). Ditiru apa adanya di mode inkremental. Perlu keputusan pemilik bila ingin diganti.
- `features/aggression.py` lama mengimpor plotly di lapisan kalkulasi dan memakai rata-rata serta simpangan
  baku seluruh data yang tampil (melihat masa depan). Hanya dipakai untuk tampilan chart; tidak diubah.

Belum ada atau belum terverifikasi:

- TPO, Volume Profile, dan Footprint belum punya mode inkremental. Bila strategi live membutuhkannya, itu
  pekerjaan tersendiri (perlu aggTrades live).
- Indikator baru belum dimunculkan di daftar centang UI dan belum dipakai strategi apa pun.
- `scripts/check_feature_parity.py` belum dijalankan di mesin pemilik (macOS, versi pandas bisa berbeda).
- Paritas baru diuji pada timeframe 1m. Timeframe lain memakai kode yang sama tetapi belum diuji pada data
  sungguhan.

## M3: risk engine dasar (29 Des 2026)

Penjelasan untuk pemilik: `docs/RISK_ENGINE.md`. Semua kode baru ada di `_2_strategy/risk/`; tidak ada file
lama yang diubah selain dokumen. Engine tidak mengirim order dan belum dipanggil siapa pun.

Selesai:

- `models.py`: `RiskConfig` (aturan, divalidasi), `SymbolFilters` (aturan ukuran order bursa, dibaca dari
  `exchangeInfo`), `Position`, `AccountState`, `OrderIntent`, `RiskDecision`, dan 16 kode alasan penolakan
  beserta kalimat penjelasannya.
- `sizing.py`: fungsi murni. Stop dari ATR, rugi per unit (jarak stop + biaya + slippage), porsi biaya,
  pembulatan qty ke bawah dan stop ke arah harga masuk.
- `engine.py`: `RiskEngine`. Ukuran posisi dari risiko per trade, batas rugi harian berbasis ekuitas, jatah
  rugi session yang menyusut, batas leverage total dan per simbol, batas jumlah posisi dan trade per session,
  berhenti setelah rugi beruntun, kill switch (otomatis dari drawdown, manual, atau lewat file), simpan dan
  pulih keadaan lewat JSON. Order pengurang posisi selalu diizinkan.
- `filters.py`: ambil aturan bursa lewat `BinanceRestClient.exchange_info()`, simpan dan muat JSON.
- `cli.py` + `scripts/risk_check.py`: perintah sekali jalan untuk mencoba satu rencana order.
- 132 tes baru (`_2_strategy/tests/test_risk_engine.py`), tanpa jaringan. Tes diuji dengan merusak rumus
  (26 mutasi): semuanya tertangkap.

Yang gagal sesudah merge (ditemukan pemilik, 29 Des 2026):

- `scripts/risk_check.py` gagal di mesin pemilik dengan `SyntaxError: multiple exception types must be
  parenthesized` di `risk/models.py`. Penyebab: `except A, B:` tanpa kurung hanya sah di Python 3.14, dan
  formatter ruff dengan `target-version = "py314"` membuang kurungnya. CI hanya menjalankan 3.14 sehingga
  tidak tertangkap. Perbaikan: kurung dikembalikan, `target-version` ruff diturunkan ke `py312`, CI
  menjalankan semua gerbang di Python 3.12 dan 3.14. Hasil di Python 3.12: 506 tes lulus, 1 dilewati.
  Hanya satu baris yang terkena di seluruh repo.

Yang gagal di tengah jalan:

- Dua tes gagal pada putaran pertama. Satu karena tesnya salah memanggil `session_ids`. Satu lagi menemukan
  kelemahan sungguhan: engine hanya menyimpan satu alasan berhenti per session, sehingga bila rugi beruntun
  dan batas rugi harian tercapai bersamaan, hanya satu yang dilaporkan. Diperbaiki: semua alasan dicatat.
- Aturan ukuran order BTCUSDT yang sebenarnya tidak bisa diambil dari sandbox (`fapi.binance.com` HTTP 451,
  `data-api.binance.vision` HTTP 418 karena IP sandbox sedang diblokir Binance). Tidak dicoba ulang. Karena itu
  angka step, minimum qty, dan minimum notional tidak ditulis di kode maupun dokumen.

Angka deskriptif (BTCUSDT futures, 1 Jan 2024–30 Apr 2026, 1.225.440 candle 1 menit, ATR 14, biaya 0,05% dan
slippage 0,02% per sisi; bukan pengujian strategi, tanpa return):

| Timeframe, stop 2 x ATR | Jarak stop median | Bagian rugi yang habis untuk biaya | Candle dengan stop < 0,1% |
|---|---|---|---|
| 1 menit | 0,12% | 53% | 38% |
| 5 menit | 0,33% | 30% | 2,5% |
| 15 menit | 0,62% | 18% | 0,0% |
| 60 menit | 1,32% | 9,5% | 0,0% |
| 240 menit | 2,76% | 4,8% | 0,0% |

Belum ada atau belum terverifikasi:

- Aturan bawaan (risiko 0,5% per trade, rugi harian 2%, drawdown 10%, leverage 3x, 1 posisi, 10 trade per
  session, 3 rugi beruntun, stop minimum 0,1%, slippage 0,02% per sisi) adalah asumsi, belum disetujui pemilik.
- Pembaca `exchangeInfo` futures: terverifikasi ke server asli di mesin pemilik (29 Des 2026, Python 3.12.12).
  `python scripts/risk_check.py --side long --equity 1000 --entry 90000 --atr 150` menjawab: BTCUSDT futures,
  order MARKET, step 0,001, minimum qty 0,001, minimum notional 50; order disetujui dengan qty 0,011. Angka itu
  hasil pembacaan pada tanggal tersebut dan bisa berubah, jadi tetap tidak ditulis di kode. Belum diverifikasi:
  Spot, testnet, order LIMIT, dan simbol lain.
- Akibat aturan itu pada harga 90.000: order terkecil 0,001 BTC bernilai 90 USDT, jadi yang mengikat adalah
  minimum qty, bukan minimum notional. Dengan risiko 0,5% per trade dan biaya bawaan, ekuitas terkecil yang
  masih disetujui kira-kira 85 USDT (stop 0,33%), 137 (0,62%), 263 (1,32%), 522 (2,76%). Di bawah itu order
  ditolak `BELOW_MIN_QTY`. Ini hitungan engine, bukan pengujian strategi.
- Engine belum dipakai backtest (M4) maupun live (M6), jadi belum ada bukti dari rangkaian trade sungguhan.
- Tidak dimodelkan: harga melompati stop, order yang masih menunggu terisi, stop posisi yang sudah terbuka,
  funding, harga likuidasi. Rinciannya di `docs/RISK_ENGINE.md` bagian "Yang dijamin dan yang tidak".
- Letak file keadaan engine dan file aturan bursa belum diputuskan (keputusan M6). Bila ditaruh di dalam
  folder project, polanya harus ditambahkan ke `rxconfig.py` supaya tidak memicu hot reload.

## M4: backtest, walk-forward, test tracker (29 Des 2026)

Penjelasan untuk pemilik dan cara pakai: `docs/BACKTEST.md`. Kode baru di `_3_backtest_n_optimizing/` dan
`_2_strategy/strategies/`. File lama yang diubah hanya `rxconfig.py` (pola `.jsonl` supaya file tracker tidak
memicu hot reload), tesnya, dan dokumen.

Selesai:

- `_2_strategy/strategies/`: kontrak sinyal (`side`, `stop`, `take_profit`, `exit_long`, `exit_short`; sinyal
  di baris t hanya memakai data sampai tutup candle t), pemeriksa sinyal, registry, dan dua strategi acuan:
  `donchian_breakout` dan `random_entry` (pembanding acak). `_2_strategy/_common.py`: ATR dan Donchian batch
  dari registry fitur M2.
- `bars.py`: candle timeframe bebas (menit) dari candle 1 menit tersimpan; candle gabungan yang tidak lengkap
  dibuang dan dihitung. `holdout.py`: rentang holdout proyek dan penjaganya.
- `engine.py`: mesin backtest candle demi candle. Masuk di harga buka candle t+1; ukuran posisi dan semua
  batas dari `RiskEngine` yang sama dengan M3; fee dan slippage dari `RiskConfig`; stop menang bila stop dan
  target tersentuh di candle yang sama; harga yang melompati stop terisi di harga buka (rugi lebih besar dari
  rencana); funding opsional.
- `walkforward.py`: jendela latih dan uji bergulir atau berjangkar, embargo, pemilihan parameter hanya di
  jendela latih, ekuitas dirantai antar lipatan.
- `tracker.py`: `research/test_tracker.jsonl`, hanya bisa ditambah. `runner.py`: satu pintu yang menjalankan
  uji look-ahead, backtest, statistik, checklist, lalu mencatat ke tracker. `lookahead.py`: sinyal dihitung
  ulang pada data yang dipotong; bila berubah, strategi ditolak dan tidak dicatat sebagai hasil.
- `stats.py`, `metrics.py`, `checklist.py`, `report.py`: uji t satu sisi, Bonferroni dan Holm, Sharpe dan
  Deflated Sharpe, drawdown, rincian per tahun, tujuh butir checklist dari ATURAN WAJIB, dan laporan teks.
- `cli.py` + `scripts/run_backtest.py`: perintah sekali jalan.
- 136 tes baru, tanpa jaringan. Di antaranya: trade dihitung tangan (qty, fee, slippage, net cocok sampai
  desimal), paritas "data masa depan tidak mengubah trade lama", strategi curang yang harus ditolak, dan
  pembukaan holdout yang tercatat sebelum data dibaca.
- Uji mutasi: 60 perubahan sengaja-salah pada rumus dan penjaga. Putaran pertama 57 tertangkap, 3 lolos.
  Tiga tes ditambahkan untuk menutupnya (drawdown dari rugi mengambang saat posisi masih terbuka, high dan low
  candle gabungan di tengah candle, koreksi jumlah pengujian di checklist). Putaran kedua: 60 dari 60 tertangkap.

Yang gagal di tengah jalan:

- Uji look-ahead menangkap bug sungguhan di `random_entry`: arah acaknya diambil dari deret acak kedua yang
  panjangnya bergantung pada jumlah sinyal, sehingga arah trade lama berubah saat data bertambah. Diperbaiki
  (satu deret acak dua kolom per candle) dan diberi tes regresi.
- Tiga tes gagal pada putaran pertama karena kesalahan di sisi tes (ekuitas di bawah minimum notional, salah
  hitung candle 7 menit yang dibuang, argumen posisi `ChecklistRules`). Bukan bug kode.
- Tiga mutasi lolos pada putaran pertama (lihat di atas): tesnya memang kurang, sekarang sudah ditambah.

Hasil pengujian di data asli (dua pengujian, masing-masing satu kali; rincian di `docs/BACKTEST.md`):

Hipotesis ditulis dan di-commit lebih dulu (commit `72b277d`), baru perintahnya dijalankan. Keduanya gagal,
sesuai perkiraan. BTCUSDT futures 60 menit, ekuitas awal 10.000 USDT, fee 0,05% dan slippage 0,02% per sisi,
funding tidak dihitung.

| Pengujian | Rentang | Trade | Biaya total | Bersih | p (terkoreksi kelompok) | Jumlah pengujian kelompok / semua | Kesimpulan |
|---|---|---|---|---|---|---|---|
| `random_entry` (T000005) | 1 Jan 2024–30 Apr 2026 | 72 | 325,21 | −576,65 (−5,77%) | 0,8745 (0,8745) | 1 / 2.629 | BELUM LAYAK |
| `donchian_breakout` walk-forward (T000006) | 31 Des 2020–4 Mar 2026, 21 lipatan | 637 | 1.974,18 | −2.097,20 (−20,97%) | 0,8757 (1,0000) | 6 / 2.630 | BELUM LAYAK |

- Masuk acak: kill switch drawdown 10% aktif 19 Jun 2024 dan 343 sinyal sesudahnya ditolak, jadi hanya lima
  setengah bulan yang benar-benar dinilai. Sebagai pemeriksaan mesin, hasil ini lemah.
- Donchian: sebelum biaya hampir nol (−123,03), biaya yang membuatnya rugi. 3 dari 7 tahun positif; 9 dari 21
  jendela uji positif. Drawdown 24,06% (kill switch direset tiap lipatan; drawdown terdalam dalam satu lipatan
  9,98%, jadi tidak pernah aktif). 126 backtest latih dipakai memilih
  parameter. Sisa 5 Mar–30 Apr 2026 tidak dinilai karena tidak cukup satu jendela.
- Tidak ada strategi yang layak. Tidak ada pengujian ulang dengan pengaturan lain.

Keputusan dan asumsi M4 (perlu dikonfirmasi pemilik):

- Satu walk-forward dihitung 1 pengujian, karena parameter dipilih hanya dari jendela latih dan yang dinilai
  hanya jendela uji. Jumlah kombinasi dan jumlah backtest latih tetap dicatat di tracker. Pencarian parameter
  polos (tanpa walk-forward) sengaja tidak dibuat.
- Koreksi pengujian berganda: Bonferroni per kelompok (`--family`). p dikali semua pengujian di tracker juga
  ditampilkan sebagai pembanding yang lebih keras.
- Ambang checklist: minimal 30 trade (di bawah 100 diberi peringatan), alpha 0,05, minimal 3 periode, minimal
  2/3 periode positif, peringatan bila satu periode menyumbang lebih dari 50% hasil. Biaya dianggap realistis
  bila fee minimal 0,05% dan slippage di atas nol per sisi.
- Perintah baris selalu menjawab BELUM LAYAK sampai butir "ada tes" dan "ada dokumentasi" dikonfirmasi manusia.
- Kill switch direset di awal tiap lipatan walk-forward (ini menguntungkan strategi; dicatat sebagai batasan).
- Ekuitas awal 10.000 USDT dan aturan bursa hari ini (step 0,001, minimum qty 0,001, minimum notional 50)
  dipakai untuk seluruh sejarah.
- Pembukaan holdout tercatat walau pengujiannya kemudian gagal jalan.

Belum ada atau belum terverifikasi:

- Funding tidak dihitung (bawaan 0) karena data funding historis belum ada di store. Untuk posisi yang
  dibawa berhari-hari, hasil backtest terlalu optimis atau terlalu pesimis sebesar funding itu. (Diperbarui 30 Des 2026 sore:
  data funding dan `--funding historical` sudah ada; catatan sampai T000019 tetap tanpa funding.)
- Drawdown dan batas rugi harian hanya diamati di tutup candle, bukan di dalam candle. Order selalu dianggap
  terisi penuh di harga buka dengan slippage tetap; tidak ada antrean, likuiditas, atau likuidasi.
- Target terisi di harga target dikurangi slippage (dianggap order market saat tersentuh), bukan order limit.
- Git sha kode tidak dicatat di tracker.
- Perintah `run_backtest.py` belum dijalankan di mesin pemilik (Python 3.12.12). Di sandbox lulus di 3.12 dan 3.14.
- Mesin belum dibandingkan dengan backtester lain (misalnya vectorbt) pada strategi yang sama.

## M5: pembanding, HMM, conformal, penilaian model (29 Des 2026)

Penjelasan untuk pemilik dan cara pakai: `docs/ML.md`. Kode baru di `_1_data_n_research/analytics/ml/`. File
lama yang diubah hanya `_3_backtest_n_optimizing/tracker.py` (jenis catatan `model_eval`) dan dokumen.
`analytics/volatility.py`, `analytics/day_types.py`, dan tab Machine Learning tidak disentuh.

Selesai:

- `ml/sessions.py`: `daily_sessions` mengubah candle 1 menit menjadi tabel session, memakai rumus yang sama
  dengan tab Machine Learning (`volatility.session_row`). Diuji sama dengan cache aplikasi pada data asli
  Jan–Mar 2023.
- `ml/baselines.py`: empat pembanding (naif, rata-rata hari yang sama, EWMA, HAR biasa) dan `walk_forward_ols`
  (latih ulang tiap awal bulan). Diuji menghasilkan angka yang sama persis dengan HAR-X milik aplikasi.
- `ml/evaluation.py`: R2, meleset, isi area, pinball loss, uji Diebold-Mariano (Newey-West, koreksi HLN).
- `ml/conformal.py`: kalibrasi batas atas area harga dari selisih session-session sebelumnya.
- `ml/hmm.py`: HMM Gaussian dengan numpy saja (tanpa dependensi baru), range dinormalisasi nama hari, dihitung
  maju (`regime_walk_forward`).
- `ml/evaluate.py`, `ml/report.py`, `ml/cli.py`, `scripts/ml_evaluate.py`: penilaian semua model, laporan teks
  dengan panduan baca, dan pencatatan lima kandidat ke test tracker. Hipotesis dan kriteria lulus ada di kode
  (`HYPOTHESES`) dan di `docs/ML.md`.

Tes dan gerbang:

- 51 tes baru di `_1_data_n_research/tests/test_ml_models.py`. Seluruh repo: 693 lulus, 1 dilewati, di Python
  3.12 dan 3.14; cakupan 84,99%; ruff, format, dan mypy lulus.
- Uji mutasi: 60 perubahan sengaja-salah pada rumus dan penjaga. Putaran pertama 58 tertangkap, 2 lolos (bobot
  EWMA tertukar tidak terlihat karena tes memakai bobot 0,5; batas conformal diganti batas mentah tidak
  terlihat). Tes ditambah, lalu keduanya tertangkap.

Hasil penilaian pada data asli (satu kali, 29 Des 2026, setelah hipotesis di-commit di `0deb5e7`; rincian di
bagian "Hasil" `docs/ML.md`). Data 2020-01-01 sampai 2026-04-30, 2.312 session; dinilai 1 Jan 2024–30 Apr 2026,
851 session. Trade 0, biaya tidak ada, jumlah pengujian di kelompok 20, holdout tidak dibuka.

| Kandidat | R2 | Meleset (poin persen) | Lawan | p terkoreksi | Perkiraan | Hasil |
|---|---|---|---|---|---|---|
| HAR-X | 0,454 | 1,28 | HAR biasa (R2 0,190) | 2,5e-18 | lulus | LULUS |
| LightGBM | 0,428 | 1,29 | HAR biasa | 4,0e-20 | lulus | LULUS |
| Gabungan HAR-X + LightGBM | 0,455 | 1,27 | HAR biasa | 4,2e-22 | lulus | LULUS |
| HAR-X + HMM | 0,455 | 1,28 | HAR-X | 1,0 | gagal | GAGAL |
| Conformal area harga | - | - | area sebelum dikalibrasi | - | tidak pasti | GAGAL |

Pembanding lain: naif R2 -0,269; rata-rata hari yang sama 0,218; EWMA 0,101.

Yang gagal:

- HAR-X + HMM: p mentah 0,47 (terkoreksi 1,0) dan tidak lebih tepat di 2026. HMM tidak menambah ketepatan.
- Conformal: isi keseluruhan area dalam 50,4% -> 50,4% dan area luar 91,0% -> 89,3% (masih dalam 3 poin), tetapi
  penyimpangan tahunan terbesar naik (2,5 -> 3,3 poin dan 4,0 -> 4,2 poin) karena 2026 memburuk.
- Keduanya tidak dipakai untuk tebakan. Area harga tetap memakai batas sebelum dikalibrasi.

Keputusan dan asumsi M5 (perlu dikonfirmasi pemilik):

- Tiap kandidat model dihitung 1 pengujian di kelompok "prediksi volatilitas". Empat pembanding tidak
  dihitung karena bukan kandidat.
- Kriteria lulus kandidat tebakan range: kesalahan kuadrat lebih kecil dari pembandingnya, p Diebold-Mariano
  satu sisi dikali jumlah pengujian kelompok di bawah 0,05, dan lebih tepat di setiap tahun kalender yang
  berisi minimal 60 session. Kriteria conformal: isi kedua area berjarak paling banyak 3 poin persen dari
  janji dan penyimpangan tahunan terbesar tidak naik.
- HAR-X + HMM dibandingkan dengan HAR-X (bukan dengan HAR biasa), karena pertanyaannya "apakah HMM menambah
  sesuatu".
- GARCH tidak dibuat (butuh dependensi baru; riset lama R2 0,13–0,14). EWMA dipakai sebagai gantinya.
- `analytics/ml/evaluate.py` dan `cli.py` mengimpor test tracker, penjaga holdout, dan pembaca candle dari
  `_3_backtest_n_optimizing`. Impor lintas pilar ini diterima karena ketiganya fasilitas proyek, dan menulis
  ulang penjaga holdout di dua tempat lebih berbahaya.
- Tampilan aplikasi tidak diubah di M5. Karena HMM dan conformal gagal di penilaian, keduanya tidak dipakai
  untuk tebakan. Di M7 rezim HMM boleh ditampilkan hanya sebagai keterangan "tenang/ramai" (perlu persetujuan
  pemilik); area harga tetap memakai batas sebelum dikalibrasi.

Belum terverifikasi dan batasan:

- Data 2024–April 2026 sudah pernah dilihat saat model volatilitas dipilih di riset lama. Hasil penilaian
  pada jendela itu bukan bukti bersih untuk HAR-X, LightGBM, dan gabungan.
- Belum ada strategi yang memakai model ini; ketepatan tebakan belum diuji menjadi keuntungan.
- HMM hanya dicoba dengan 2 keadaan dan satu masukan (range). Volume dan jumlah keadaan lain belum dicoba;
  mencobanya menambah hitungan pengujian.
- Perintah `ml_evaluate.py` belum dijalankan di mesin pemilik (Python 3.12.12).

## M6 bagian 1: stream data pasar, live engine, replay, paper (29 Des 2026)

Panduan: `docs/LIVE_ENGINE.md`. Fakta WebSocket dan sumbernya: `docs/BINANCE.md`. Semua kode baru ada di
`_quant_core_calculation/_4_execution_n_paper_trade/`. Tidak ada order sungguhan dan tidak ada API key yang
dibaca. Tampilan aplikasi tidak diubah.

Yang selesai:

- `aggregator.py`: menggabung candle dasar (bawaan 1 menit) menjadi candle timeframe strategi (menit bebas).
  Candle strategi yang kehilangan satu candle dasar tidak dibentuk.
- `paper.py`: akun tiruan. Isi order, biaya, slippage, stop, stop terlewati, dan take profit dihitung dengan
  aturan yang sama dengan mesin backtest.
- `engine.py`: `LiveEngine`. Tiap candle: eksekusi keputusan candle sebelumnya di harga buka, periksa stop dan
  take profit, laporkan ekuitas ke risk engine, lalu hitung sinyal bila candle strategi lengkap. Sinyal
  dihitung oleh fungsi strategi yang sama dengan backtest. Setiap order lewat `RiskEngine.evaluate`.
  Keadaannya bisa disimpan dan dilanjutkan di titik mana pun.
- `journal.py`: folder sesi `runtime/live/<sesi>/` (`state.json` atomik, `bars.jsonl`, `trades.jsonl`,
  `journal.jsonl`, file `KILL`). Keadaan risk engine ikut di `state.json`; ini jawaban untuk "letak file
  keadaan risk engine" yang ditunda sejak M3. Folder `runtime/` tidak di-commit dan dikecualikan dari hot reload.
- `stream.py`: pembaca stream kline. Hanya candle tutup yang diteruskan; sambung ulang dengan jeda bertambah;
  candle terlewat ditambal lewat REST; lubang yang tidak tertambal menghentikan stream; koneksi diam 60 detik
  disambung ulang; koneksi diganti tiap 23 jam; HTTP 403/418/451 menghentikan program.
- `replay.py`: memutar candle tersimpan ke engine (dengan penjaga holdout), merekam pesan WebSocket mentah ke
  file, dan memutar rekaman itu sebagai koneksi tiruan.
- `cli.py` dan `scripts/run_live.py`: mode `parity`, `replay`, `paper` (termasuk `--resume`, `--record-ws`,
  `--max-minutes`).
- Test tracker: jenis baru `replay` (1 pengujian), `paper` (1 pengujian, dicatat saat mulai), `parity` (0).
- Dependensi baru: `websockets>=14.0` (di sandbox terpasang 17.4).

Hasil pemeriksaan (bukan hasil strategi):

- Paritas di tes: live engine dibanding mesin backtest pada 10 skenario acak ditambah strategi terdaftar
  (`random_entry`, `donchian_breakout`); trade, kurva ekuitas, penolakan order, dan waktu kill switch sama
  persis. Semua jalur keluar tercakup (stop, stop terlewati, take profit, sinyal, batas waktu, akhir data).
- Simpan lalu lanjut di 16 titik potong (candle dasar 60 menit dan 1 menit) sama persis dengan jalan tanpa
  putus; begitu juga lewat folder sesi, termasuk proses mati di tengah penulisan.
- Paritas di data asli: `random_entry`, 60 menit, 1 Jan 2024–30 Apr 2026 (konfigurasi T000005), 20.424 candle.
  Backtest 72 trade, live engine 72 trade, hasil IDENTIK (setiap trade, kurva ekuitas, penolakan order).
  Tercatat sebagai T000012 dan T000013 (jenis `parity`, hitungan 0). Dua catatan karena perintahnya terjalankan
  dua kali di sandbox (proses pertama dikira berhenti, ternyata selesai); keduanya identik dan dibiarkan karena
  tracker hanya boleh ditambah. Untung rugi tidak dicetak dan tidak dilihat.
- Uji mutasi pilar 4: 89 kerusakan sengaja di kode. Putaran pertama 79 tertangkap tes, 10 lolos. Tindak
  lanjut: 6 ditutup dengan tes baru, 2 ternyata kode berlebih dan dihapus, 2 tidak mengubah perilaku (penjagaan
  ganda: `approved and qty > 0`, dan cek umur koneksi sebelum menunggu pesan). Tiga mutasi tambahan untuk kode
  yang diubah juga tertangkap. Akhir: 88 dari 90 tertangkap, 2 setara.
- Kecepatan: satu keputusan sinyal sekitar 8–19 milidetik (strategi dihitung ulang pada seluruh riwayat).

Yang ketemu dan diperbaiki lewat uji mutasi:

- Belum ada tes bahwa satu sinyal dieksekusi hanya sekali saat candle dasar lebih pendek dari timeframe
  (kodenya benar, tesnya yang tidak ada). Sekarang ada.
- Celah nyata: bila sesi paper mati tepat setelah menulis candle pemanasan dan sebelum `state.json`, memulai
  ulang menambahkan candle pemanasan kedua ke file yang sama. Sekarang `write_warmup` mengganti isi file.
- `restore` dulu diam-diam memotong `trades.jsonl` agar cocok dengan `state.json`. Sekarang ketidakcocokan di
  masa lalu ditolak dengan pesan jelas (hanya sisa proses mati yang dibuang).

Verifikasi di mesin pemilik (29 Des 2026, Python 3.12, setelah PR #21 di-merge):

- Paritas `donchian_breakout` 60 menit, 1 Jan–30 Jun 2024, 4.368 candle: backtest 132 trade, live engine 132
  trade, IDENTIK. Tercatat T000014 di mesin pemilik (hitungan 0).
- Sesi paper `coba1` (`donchian_breakout`, 15 menit, `--max-minutes 30`) berhasil mulai: 300 candle pemanasan
  terunduh lewat REST futures produksi (jadi REST futures terjangkau dari mesin pemilik). Tercatat T000015
  (1 pengujian jenis `paper`). Hasil sambungan WebSocket dan ringkasan akhir sesi BELUM dilaporkan.
- Catatan T000014 dan T000015 ada di `research/test_tracker.jsonl` mesin pemilik dan perlu di-commit dan
  di-push pemilik; kalau tidak, nomor catatan berikutnya dari sandbox akan bertabrakan.
- Kekurangan yang ketemu: layar diam setelah baris "Tombol darurat" sehingga tidak terlihat apakah stream
  tersambung. Diperbaiki di PR lanjutan: baris `[stream] tersambung ke ...` dan satu baris tiap candle strategi
  tutup (harga tutup, ekuitas, posisi).

Keputusan dan asumsi M6 (perlu dikonfirmasi pemilik):

- M6 dibagi dua. Bagian 1 (sesi ini): data pasar, live engine, replay, paper. Bagian 2: order ke testnet lewat
  REST bertanda tangan dan rekonsiliasi posisi. Bagian 2 ditunda karena butuh kunci testnet di mesin pemilik dan
  pengecekan ulang dokumentasi order (termasuk kemungkinan order bersyarat pindah ke Algo Order API).
- Tidak ada mode LIVE di kode.
- Ping dari sisi klien dimatikan; koneksi mati dideteksi dari 60 detik tanpa pesan. Asumsi: stream kline
  BTCUSDT selalu ada pembaruan.
- Replay dan sesi paper baru masing-masing 1 pengujian; cek paritas 0 pengujian dan tidak mencetak untung rugi.
  Melanjutkan sesi (`--resume`) bukan pengujian baru.
- Paritas angka dengan backtest hanya dijamin bila candle dasar = timeframe dan riwayat tanpa batas. Dengan
  candle dasar 1 menit, stop diperiksa per menit sehingga hasil boleh berbeda dari backtest.
- Kill switch dan file `KILL` tidak menutup posisi (sama dengan backtest dan keputusan M3). Posisi juga tidak
  ditutup saat sesi dihentikan.
- `--resume` memproses candle yang terlewat lewat REST seolah engine tetap hidup. Melanjutkan dengan strategi,
  parameter, simbol, timeframe, saldo awal, atau biaya berbeda ditolak; batas risiko lain boleh diubah.
- Sinyal dari candle pemanasan terakhir tidak dieksekusi.
- Funding tidak dihitung di akun paper.
- Candle pemanasan sesi paper diunduh dari REST dan bisa jatuh di periode holdout (misalnya 16–25 Des 2026
  bila sesi dimulai akhir Desember). Candle itu hanya dipakai menghitung indikator; tidak ada trade dan tidak
  ada penilaian di sana. Ini TIDAK dianggap membuka holdout. Bila pemilik tidak setuju, sesi paper harus
  ditunda sampai pemanasannya seluruhnya sesudah 25 Des 2026.
- Data live sesudah 25 Des 2026 adalah uji maju, bukan holdout.

Belum terverifikasi dan batasan:

- Stream belum pernah tersambung ke server Binance asli (sandbox tidak bisa menjangkaunya). Diuji dengan
  koneksi tiruan dan dengan pustaka `websockets` asli lewat 127.0.0.1 (ping dijawab pong, penolakan HTTP 451,
  server diam).
- Jalur `/market` untuk WebSocket testnet tidak disebut dokumentasi; alamatnya disusun sama dengan produksi.
- `run_live.py` belum dijalankan di mesin pemilik (Python 3.12.12).
- Mode `replay` belum dijalankan di data asli untuk strategi mana pun (itu pengujian strategi; butuh hipotesis).
- Akun paper tidak meniru antrean order, isi sebagian, penolakan bursa, atau funding.
- `journal.jsonl` bisa memuat kejadian ganda di sekitar titik program mati.

## M7 bagian 1: chart live dan halaman Execution (29 Des 2026)

Panduan: `docs/LIVE_UI.md`. PR M7 ditumpuk di atas PR #22 (perbaikan keluaran terminal sesi paper), yang saat
PR ini dibuka belum di-merge. Tidak ada order sungguhan, tidak ada API key, holdout tidak dibuka, dan hitungan
pengujian tidak bertambah (tetap 2.635 di repo; T000014 dan T000015 masih hanya di mesin pemilik).

Yang selesai:

- Halaman `/terminal/execution` (`_quant_core_visual/_4_execution_n_paper_trade/`): penampil sesi paper. Chart
  candle dengan candle berjalan, volume, penanda masuk/keluar/ditolak, garis masuk/stop/take profit, panel
  ekuitas; empat kartu (Sesi & koneksi, Akun & posisi, Risiko & tombol darurat, Setting chart); tabel bersub
  tab (Trade, Order ditolak, Jurnal) dengan panduan baca; kartu penjelasan kegunaan, cara baca, dan batasan.
- Chart live memakai TradingView Lightweight Charts 5.4.0 (keputusan pemilik 29 Des: chart live pakai pustaka
  ini, chart riset tetap Plotly). Pustakanya disajikan dari `assets/`, tanpa CDN. Pembungkusnya
  `assets/numora_live_chart.js`. Roda mouse tidak men-zoom chart. Timeframe chart input angka bebas (menit).
- `session_view.py` (logika murni): membaca folder sesi, menggabung candle ke timeframe chart, menyusun
  penanda dan garis, menilai kesehatan sesi, memformat angka (gaya Indonesia) dan waktu (WITA). Status risiko
  dihitung `RiskEngine.status()` dari keadaan tersimpan; tidak ada rumus baru.
- `live.json`: denyut yang ditulis engine tiap candle dasar tutup dan tiap `--heartbeat-seconds` (bawaan 1
  detik). Berisi candle strategi yang sedang berjalan (`BarAggregator.preview`), harga terakhir, ekuitas di
  harga itu, dan keadaan stream (`KlineStream.connected`, `last_message_at`). Hanya untuk ditampilkan; engine
  tidak membacanya dan `--resume` tidak bergantung padanya.
- Mode `demo` di `run_live.py` (`demo.py`): engine yang sama dengan paper, candle buatan (jalan acak) yang
  dipercepat, supaya layar bisa dicoba tanpa internet. Catatannya ke `<sesi>/demo_tracker.jsonl`, bukan ke
  test tracker asli. Berhenti sendiri setelah 10 menit.
- Tombol KILL di halaman membuat atau menghapus file `KILL` di folder sesi. Itu satu-satunya yang ditulis
  halaman.
- Catatan `start` di jurnal sesi sekarang memuat `data_source` (`binance` atau `synthetic`) dan `market`.
- Utang lint berkurang: `_4_execution_n_paper_trade/index.py` (dulu halaman kosong) keluar dari daftar
  pengecualian lint dan format.

Hasil pemeriksaan (bukan hasil strategi):

- Diperiksa di browser dengan sesi demo: chart tampil dan candle berjalan berubah tiap detik; roda mouse
  menggulir halaman dan tidak mengubah rentang chart; tombol perbesar, perkecil, tampilkan semua bekerja;
  timeframe 15 dan 60 diterima, 7 ditolak dengan pesan dan chart tetap di nilai sah terakhir; saklar ekuitas
  dan garis posisi bekerja; tombol KILL membuat dan menghapus file dan engine lalu menolak order; sub tab
  tabel berganti; pindah halaman lalu kembali, chart terisi lagi.
- Seluruh repo: 1017 tes lulus, 1 dilewati, di Python 3.12 dan 3.14; cakupan 87,67%; ruff, format, dan mypy
  lulus. Kode UI (`_quant_core_visual`) tidak punya tes otomatis.
- Uji mutasi ringan pada kode baru (ubah satu baris, lihat apakah ada tes yang gagal): 36 mutasi. Putaran
  pertama 31 tertangkap dan 5 lolos. Kelimanya ditutup dengan tes baru. Putaran akhir 36 dari 36 tertangkap.

Yang ketemu dan diperbaiki di sesi ini:

- Nama sesi datang dari browser dan dipakai sebagai nama folder. Tanpa penjagaan, nama seperti `../x` bisa
  membuat file `KILL` di luar folder sesi. Sekarang semua jalur lewat `session_view.session_dir`, yang hanya
  menerima nama folder polos dari sesi yang benar-benar ada. Ada tesnya.
- Keluaran mode demo dulu menyarankan `--resume`, padahal sesi demo tidak bisa dilanjutkan. Kalimatnya diganti.
- Perintah paper di kartu penjelasan menunjuk file `research/symbol_filters.json` yang tidak ada. Diganti
  dengan argumen `--step`, `--min-qty`, `--min-notional` seperti di dokumen.
- Catatan proses: uji mutasi dijalankan bersamaan dengan suntingan kode dan sempat menghapus suntingan itu
  (skrip mutasi mengembalikan isi file lama). Ketahuan dari tes yang gagal, lalu diulang. Uji mutasi jangan
  dijalankan sambil menyunting file yang sama.

Keputusan dan asumsi M7 (perlu dikonfirmasi pemilik):

- Halaman Execution hanya penampil. Memulai dan menghentikan sesi tetap dari terminal. Alasannya: proses yang
  dimulai dari aplikasi ikut mati saat backend Reflex restart, dan aturan "tidak ada order tanpa izin" lebih
  mudah dijaga bila layar tidak bisa menjalankan apa pun.
- Layar membaca folder sesi sekali per detik (bukan sambungan langsung ke engine). Lebih lambat dari aliran
  tick, tetapi engine dan layar tidak saling bergantung: layar boleh mati tanpa mengganggu sesi.
- Chart hanya timeframe sesi dan kelipatannya. Candle chart yang tidak lengkap dibuang dan dihitung.
- Kesehatan sesi dinilai dari waktu ubah `live.json` (jam komputer), batas diam 10 detik.
- Sesi demo bukan pengujian strategi dan tidak dihitung.
- `live.json` ditulis tanpa fsync (boleh hilang saat listrik mati; isinya hanya tampilan).
- Jumlah candle di chart dibatasi 5000 (bawaan 500), karena biaya memperbarui chart naik mengikuti panjang
  riwayat.
- M7 dibagi: bagian 1 (sesi ini) halaman Execution. Sisanya (tampilan ML dari M5, halaman pilar lain) belum.

Belum terverifikasi dan batasan:

- Halaman belum pernah dilihat dengan sesi paper yang tersambung ke Binance asli; hanya sesi demo.
- Sesi lama tanpa `live.json` (misalnya `coba1`) tampil "Tidak diketahui" dan tanpa candle berjalan sampai
  dilanjutkan dengan kode baru.
- Kecepatan chart belum diukur dengan angka.
- Kode UI (`_states.py`, `index.py`, `numora_live_chart.js`) tidak punya tes otomatis; hanya diperiksa di
  browser. Logika yang dipakainya (`session_view`) punya tes.
- `rx.moment` butuh paket npm `moment` dan `react-moment`, dipasang Reflex saat `reflex run` pertama (butuh
  internet sekali). `reflex.lock/` sengaja tidak diubah di PR ini karena versi paket di sandbox berbeda dari
  mesin pemilik; `reflex run` di mesin pemilik akan memperbaruinya sendiri.
- Pustaka chart (sekitar 200 kB) dimuat di semua halaman.

## M7 bagian 2: Volume Profile, TPO, volume delta di chart live (29 Des 2026)

Permintaan pemilik (29 Des malam): indikator di chart live = "Volume Profile, TPO dan volume delta". Panduan:
`docs/LIVE_UI.md` bagian "Indikator". Tidak ada order sungguhan, tidak ada API key, holdout tidak dibuka, dan
hitungan pengujian tidak bertambah (tidak ada strategi yang diuji; ketiganya alat baca, bukan sinyal).

Yang selesai:

- `live_profile.py` (logika murni, baru): memotong candle dasar per hari (00.00 UTC = 08.00 WITA) lalu
  memanggil `Segmented_TPO` milik tab Research untuk tiap hari. Rumus TPO dan Volume Profile TIDAK ditulis
  ulang (Move, Don't Rewrite). Tiap hari diberi tanda `partial` (candle dasar tidak lengkap) dan `developing`
  (hari berjalan). Hasil per hari disimpan di ingatan; hanya hari yang berubah yang dihitung ulang.
- `base.jsonl` (file baru di folder sesi): candle dasar yang sudah tutup, ditulis `run_live.py` saat pemanasan
  dan tiap candle dasar tutup. Hanya untuk layar; engine dan `--resume` tidak membacanya, jadi hasil sesi
  tidak berubah. Gagal menulis tidak menghentikan sesi.
- Isi mundur: sesi yang dibuat sebelum pembaruan ini (misalnya `coba1`) tidak punya `base.jsonl`. Saat
  dilanjutkan dengan `--resume`, candle dasarnya diunduh ulang lewat REST untuk rentang candle strategi yang
  tersimpan, paling banyak 10.080 candle terakhir. Dicatat di jurnal (`base_backfill`). Gagal mengunduh tidak
  menghentikan sesi.
- Volume delta: `2 x taker buy - volume` per candle chart, dari angka `taker_buy_base` yang sudah ada di
  `bars.jsonl`. `live.json` kini membawa `taker_buy_base` candle yang sedang berjalan
  (`BarAggregator.preview`), jadi batang delta candle berjalan ikut bergerak.
- `session_view.load_view(..., profile_ticks, va_percent)`: menambah `profiles` (dengan waktu candle chart
  pertama dan terakhir di tiap hari), `profile_note`, `profile_error`; `chart_rows` menambah `delta`;
  `chart_profiles` dan `profile_key` untuk layar.
- Chart (`assets/numora_live_chart.js`): profil digambar di kanvas chart lewat primitive Lightweight Charts, di
  belakang candle. TPO oranye satu warna; Volume Profile hijau (candle naik) dan merah (candle turun). Besar
  kecil nilai TIDAK memakai warna, hanya kepekatan: POC 0,85, value area 0,5, lainnya 0,22. Garis POC utuh,
  VAH dan VAL putus-putus. Panel "Delta" sendiri. Legenda kedua berisi level hari di bawah kursor.
- Kartu baru "Indikator chart" (kartu kelima; batas enam): saklar Volume Profile, TPO, garis level, delta;
  input angka bebas tick per baris (bawaan 200) dan value area (bawaan 70); cara baca singkat. Tiga baris
  penjelasan (apa, guna, batasan) di kartu "Tentang halaman ini".

Hasil pemeriksaan (bukan hasil strategi):

- Seluruh repo: 1073 tes lulus, 1 dilewati, di Python 3.12 dan 3.14; cakupan 87,87%; ruff, format, dan mypy lulus.
- Tes profil membandingkan hasil `live_profile` dengan `Segmented_TPO` yang dipanggil langsung pada candle
  yang sama, dan satu contoh dihitung tangan.
- Uji mutasi ringan pada kode baru: 50 mutasi. Putaran pertama 47 tertangkap, 3 lolos. Dua ditutup dengan tes
  baru (candle tanpa volume yang mengisi lubang; `base.jsonl` di tanda perubahan folder). Satu setara, bukan
  celah: penjagaan "kurang dari 2 candle" bisa diubah jadi "kurang dari 1" tanpa mengubah hasil, karena
  `Segmented_TPO` sendiri tidak mengembalikan apa pun untuk satu candle. Akhir: 49 dari 50 tertangkap.
- Diperiksa di browser dengan sesi demo (candle buatan, 5 menit): profil dua hari tampil; saklar VP, TPO,
  garis level, dan delta bekerja (delta mati = panel hilang); tick per baris 50 dan 137 diterima, 5 ditolak
  ("isi minimal 10") dan chart tetap di nilai sah terakhir, 10 ditolak ("lebih dari 800 baris"); value area 0
  ditolak, 40 mengubah VAH dan VAL; timeframe chart 15 dan 60 menempatkan profil di hari yang benar; legenda
  berganti saat kursor pindah hari; roda mouse menggulir halaman dan tidak mengubah rentang chart; muat ulang
  halaman mengisi chart lagi dan candle bertambah.
- Waktu hitung (sandbox, 2.100 candle dasar): `load_view` dengan profil 0,42 detik pada panggilan pertama,
  sekitar 9 ms berikutnya; tanpa profil 1,7 ms. Satu hari candle 1 menit 0,08 sampai 0,15 detik per hitung.

Yang ketemu dan diperbaiki di sesi ini:

- Di timeframe kecil profil menutup hampir seluruh layar (lebarnya dihitung dari lebar satu hari). Sekarang
  lebar jalur dibatasi 36% lebar layar (24% bila hanya satu profil).
- Bila awal hari sudah tergulir keluar layar, profil ikut hilang. Sekarang profil ditempel di tepi kiri layar
  selama harinya masih terlihat.
- Label garis TPO dan VP saling menimpa bila levelnya berdekatan. Label TPO digeser ke kiri.
- Tes lama `test_health_follows_the_heartbeat_file_age_not_the_synthetic_clock` kadang gagal (juga sebelum
  perubahan ini): ia memeriksa tepat di batas 10 detik dan waktu ubah file berpecahan detik bisa meleset
  sepersejuta detik. Waktu ubah file di tes itu sekarang detik bulat.
- Keanehan mesin TPO lama yang diteruskan apa adanya (tidak diperbaiki, karena itu rumus Research): pada
  profil yang hampir rata `TPO_Vah` bisa satu baris di atas baris tertinggi; simbol yang tidak dikenal
  memakai tick dasar 0,1.

Belum terverifikasi dan batasan:

- Belum dilihat dengan sesi paper yang tersambung ke Binance asli (sandbox kena HTTP 451). Isi mundur lewat
  REST hanya diuji dengan pengunduh tiruan.
- Volume Profile dihitung dari candle 1 menit (volume dibagi rata ke baris harga yang dilewati), bukan dari
  tiap transaksi. Hijau dan merah = arah candle 1 menit, bukan sisi agresor.
- Delta dari kline (`2 x taker buy - volume`), bukan dari tiap transaksi. Tidak ada garis delta kumulatif.
- Blok TPO 30 menit mengikuti jam. Huruf TPO tidak digambar.
- Profil paling banyak 31 hari; satu hari paling banyak 800 baris harga; isi mundur paling banyak 10.080
  candle. Sesi yang sudah berhenti dan tidak dilanjutkan tidak punya profil.
- Garis level digambar di tengah baris, sedangkan angkanya batas atas baris (sama dengan Research).
- Kode UI dan JavaScript tetap tanpa tes otomatis; hanya diperiksa di browser.

Keputusan dan asumsi M7 bagian 2 (perlu dikonfirmasi pemilik):

- Profil per hari (08.00 WITA), bukan per session Asia/London/New York dan bukan satu profil untuk seluruh
  layar.
- Tata letak: TPO di kiri, Volume Profile di kanannya, keduanya menempel di tepi kiri hari.
- Bawaan tick per baris 200 (BTCUSDT: 20 USDT per baris) dan value area 70%.
- Footprint dan Aggression tidak dibawa ke chart live (butuh data tiap transaksi; stream sekarang hanya
  kline). Keduanya tetap utuh di tab Research.
- Candle dasar disimpan untuk layar saja; chart tetap hanya timeframe sesi dan kelipatannya. (Dicabut di
  tambahan di bawah.)

### Tambahan: timeframe chart bebas mulai 1 menit (29 Des 2026 malam)

Pemilik mengira batas "minimal 15 menit" di chart sesi `coba1` adalah batasan Lightweight Charts. Bukan: itu
aturan di `session_view` dari M7 bagian 1, saat candle 1 menit belum disimpan. Sejak `base.jsonl` ada aturan
itu tidak perlu lagi, jadi dicabut. Tidak ada strategi yang diuji; hitungan pengujian tidak bertambah.

Yang selesai:

- `session_view.chart_source`: kelipatan timeframe sesi tetap disusun dari `bars.jsonl` (riwayat sepanjang
  sesi); angka lain (mis. 1, 5, 20 menit di sesi 15 menit) disusun dari `base.jsonl`. Penggabungnya tetap
  `build_candles` yang sama, hanya sumber candlenya berbeda.
- Ekuitas pada timeframe dari candle dasar: `run_live.py` kini mencatat ekuitas engine tiap candle dasar tutup
  (kolom `equity` di `base.jsonl`), dan chart memakainya apa adanya. Percobaan pertama memakai catatan candle
  strategi terakhir (garis tangga); di browser garis itu tampak melompat antara nilai berjalan dan catatan 15
  menit, jadi diganti. Cara tangga tinggal sebagai cadangan untuk baris tanpa `equity` (pemanasan, isi mundur,
  tulisan kode lama). Tidak ada ekuitas yang dihitung ulang di layar.
- `live.json` menambah `forming_base` (candle dasar yang belum tutup) supaya candle berjalan ikut bergerak di
  timeframe kecil. Proses sesi lama yang belum menulisnya dikenali dan diberi catatan di layar.
- `session_view.pick_chart_minutes`: pembaca isian timeframe (angka menit bebas) dipindah dari kode UI ke
  logika murni supaya bisa dites.
- `live_profile.clean_base` kini membawa `taker_buy_base` (untuk delta); rumus profil tetap hanya menerima
  kolom harga dan volume.
- Hanya ekor `base.jsonl` yang digabung tiap muat ulang (cukup untuk jumlah candle di layar; ekor diperpanjang
  bila ada lubang panjang).
- Kiriman tiap detik ke chart hanya membawa 4 candle terakhir. `session_view.tail_is_enough` kini mengenali
  saat itu tidak cukup (tab browser tertidur, candle terlewat baru terisi lewat REST, kelompok dibuang) dan
  layar mengirim data penuh sambil mempertahankan posisi gulir. Celah ini sudah ada sejak M7 bagian 1, tetapi
  baru terasa di timeframe 1 menit. Ditemukan peninjau kode.

Pemeriksaan:

- Seluruh repo: 1125 tes lulus, 1 dilewati, di Python 3.14 (cakupan 87,99%); di Python 3.12 seluruh repo lulus sebelum dua tes terakhir ditambah (1124) dan paket pilar 4 diulang sesudahnya (420 lulus); ruff, format, dan mypy lulus.
- Uji mutasi ringan pada kode baru: 31 mutasi. Putaran pertama 29 tertangkap, 2 lolos (perpanjangan ekor saat
  kelompok terbaru semuanya tidak lengkap; ekuitas candle berjalan saat candle dasar tertinggal). Keduanya
  ditutup dengan tes baru, lalu 31 dari 31 tertangkap.
- Browser, sesi demo 15 menit (candle buatan): timeframe chart 1, 3, 5, 7, 20, 45, dan kosong; `0`, `abc`, dan
  angka 26 digit ditolak dengan pesan dan chart tetap di nilai sah terakhir; di 1 menit 500 lebih candle tanpa
  lubang; garis ekuitas bergerak tiap menit setelah posisi dibuka; roda mouse menggulir halaman.
- Belum dilihat dengan sesi paper yang tersambung ke Binance asli (sandbox ditolak HTTP 451).

Batasan:

- Sesi lama tanpa `base.jsonl` tetap hanya timeframe sesi dan kelipatannya sampai dilanjutkan dengan `--resume`.
- Riwayat timeframe dari candle dasar hanya sepanjang `base.jsonl` (isi mundur paling banyak 10.080 candle).
- Ekuitas per menit hanya ada untuk candle dasar yang diproses kode baru. Bagian riwayat sebelum itu tetap
  berbentuk tangga.
- Batas candle chart dihitung dari epoch UTC, jadi 7 atau 11 menit tidak selalu mulai tepat 08.00 WITA.
- Timeframe chart paling besar 43.200 menit (30 hari).
- Timeframe terkecil 1 menit (candle dasar). Di bawah itu butuh stream transaksi (aggTrade), belum ada.

## M7 bagian 3: Footprint di chart live dari stream aggTrade (30 Des 2026)

Permintaan pemilik (29 Des malam, "oke lanjut" atas usulan): stream aggTrade supaya Footprint dan delta
akurat bisa tampil di chart live. Panduan: `docs/LIVE_UI.md` bagian "Footprint per candle",
`docs/LIVE_ENGINE.md` bagian "Stream transaksi untuk Footprint", `docs/BINANCE.md` bagian "aggTrade untuk
footprint live". Tidak ada order sungguhan, tidak ada API key, holdout tidak dibuka, hitungan pengujian tidak
bertambah (Footprint adalah alat baca; imbalance tidak diuji sebagai sinyal). PR ditumpuk di atas PR #26 yang
belum di-merge.

Yang selesai:

- `io/binance_client.py`: `agg_trades` (REST `aggTrades`, bobot dihitung sebelum mengirim, `from_id` tidak boleh
  dicampur waktu). `binance_endpoints.py`: bobot dan batas `aggTrades`.
- `trade_stream.py` (baru): `TradeStream` membaca stream `aggTrade` satu simbol di koneksi terpisah dari kline.
  Sambung ulang, pergantian koneksi tiap 23 jam, penambalan lewat REST mulai dari nomor terakhir (maks 20
  halaman). Lubang yang tidak tertambal dilaporkan sebagai `TradeGap` dan stream lanjut; tidak pernah
  menghentikan sesi.
- `trade_flow.py` (baru, logika murni): `FlowBuilder` menumpuk transaksi per candle dasar (harga pada langkah 1
  satuan harga, volume beli agresif, volume jual agresif); `footprints` menggabungnya menjadi footprint per
  candle chart pada tinggi baris pilihan. Rumus dipakai ulang: baris harga sama dengan `_tpo_compute`,
  imbalance lewat `diagonal_imbalance`, metrik lewat `extract_footprint_metrics`.
- `features/footprint.py`: `diagonal_imbalance` dipindah apa adanya dari `figures/tpo_figures.py` (visual) ke
  calculation, supaya Footprint tab Research dan chart live memakai satu rumus. Tab Research tidak berubah.
- `flow.jsonl` (file baru di folder sesi): ringkasan transaksi per candle dasar yang tutup. `live.json`
  menambah `forming_flow` (menit berjalan) dan `flow` (keadaan stream transaksi). Hanya untuk layar.
- `run_live.py`: jalur Footprint berjalan sebagai tugas terpisah di samping engine; `--no-footprint`
  mematikannya. Saat berhenti, menit yang sedang ditumpuk ikut ditulis (`open: true` bila belum berakhir).
  `--resume` melanjutkan baris terakhir `flow.jsonl` (`FlowBuilder.restore`) dan menambal dari nomor aggTrade
  terakhirnya. Menit tidak ditutup lewat jam selama stream putus atau belum selesai menambal. Kegagalan jalur
  ini hanya dicatat (`flow_stopped`, `flow_write_failed`), sesi tetap jalan.
- Mode demo membuat transaksi buatan yang jumlah volumenya sama dengan candle buatannya.
- `session_view.load_view(..., footprint_ticks, footprint_ratio)`: menambah `footprints`, `footprint_note`,
  `footprint_error`; `chart_footprints`, `footprint_marks`, `footprint_changes` (layar mengirim semua footprint
  yang berubah dan daftar yang hilang, bukan hanya candle terakhir). `flow.jsonl` dibaca bertahap (hanya
  tambahan baru; dibaca ulang dari awal bila file diganti atau ditulis ulang). Candle yang melewati 400 baris
  dilewati sendiri, candle lain tetap tampil.
- Chart: primitive kedua di depan candle menggambar sel jual (kiri) dan beli (kanan), kotak POC candle, tanda
  imbalance, delta di bawah candle, tanda "sebagian". Angka ditulis bila sel cukup besar; bila tidak, baris
  Footprint di pojok chart menyebut sebabnya dan angka tick yang perlu diisi.
- Halaman: kartu baru "Order flow" (saklar volume delta dipindah ke sini, saklar Footprint, tick per baris,
  perbandingan imbalance). Jumlah kartu jadi 6 (batas pemilik), disusun 3 kolom 2 baris. Saat Footprint
  menyala chart ditinggikan (520 menjadi 860 piksel) dan menampilkan 12 candle terakhir.

Pemeriksaan:

- `ruff check` dan `ruff format --check` bersih; `mypy` bersih (162 file sumber); `node --check` untuk
  `assets/numora_live_chart.js` lulus.
- Python 3.14: 1.463 tes lulus, 1 dilewati, cakupan 88,97%. Python 3.12: 1.463 lulus, 1 dilewati. Paket
  pilar 4 saja 745 tes; file baru: `test_trade_flow.py` 143, `test_trade_stream.py` 42, `test_demo_trades.py`
  8, `test_binance_agg_trades.py` 13.
- Dua putaran tinjauan kode oleh peninjau terpisah sebelum commit. Putaran 1 menemukan dan kode diperbaiki:
  `--resume` gagal oleh baris `flow.jsonl` yang rusak; cache footprint tanpa sidik isi; menit terakhir hilang
  saat sesi berhenti; `forming_flow` diabaikan bila `flow.jsonl` belum ada; ekor file rusak dan file yang
  ditulis ulang; isian `²` dan angka sangat panjang; layar hanya mengirim candle terakhir dan tidak pernah
  menghapus footprint; satu candle terlalu lebar mengosongkan semua footprint; transaksi tambalan terbuang
  saat putus-sambung di batas menit; `--resume` menimpa volume menit yang dilanjutkan. Putaran 2: tanda
  `settled` saat koneksi ditutup, transaksi ganda pertama mematikan pemeriksaan lubang, menit berjalan yang
  sama dengan baris tersimpan saat `--resume`, menit hasil `restore` yang lengkap diturunkan jadi `open`,
  harga raksasa di file. Semua diperbaiki dan diberi tes regresi.
- Uji mutasi tangan: 72 mutasi di `trade_flow.py`, `trade_stream.py`, `cli.py`, `journal.py`,
  `session_view.py`. Putaran pertama 66 dari 70 tertangkap. Tiga yang lolos ditutup dengan 4 tes baru (tanda
  lubang yang berakhir lebih jauh, file pengganti dengan ekor sama, file berubah tanpa bertambah besar, baris
  pertama ekor yang terpotong) dan diulang bersama 2 varian tambahan: semuanya tertangkap. Satu mutasi setara
  dibiarkan: syarat `not running` saat membaca cache footprint (candle berjalan tidak pernah disimpan ke
  cache, dan isi cache hanya bergantung pada kuncinya).
- Uji browser dengan sesi demo (30 Des 2026, diulang setelah perbaikan): saklar Footprint nyala dan mati
  (tinggi chart 860 dan 520 piksel), footprint bertambah tiap candle (9 menjadi 18), tick 100, 250, 500
  diterima dan petunjuk tick ikut berganti, `abc`, 5, `²`, dan angka 20 digit ditolak dengan pesan,
  perbandingan 0,5 dan 1000 ditolak, roda mouse menggulir halaman tanpa mengubah rentang chart, 6 kartu
  dalam 3 kolom 2 baris. Ctrl+C pada sesi demo menulis menit terakhir ke `flow.jsonl`.
- Stream aggTrade belum pernah tersambung ke Binance asli (sandbox ditolak HTTP 451). Uji pertama dilakukan
  pemilik.

Keputusan dan asumsi M7 bagian 3 (perlu dikonfirmasi pemilik):

- Footprint bawaan MATI, karena saat menyala tampilan candle dan tinggi chart berubah.
- Bawaan tick per baris 100 (BTCUSDT: 10 USDT), sama dengan Footprint tab Research, dan perbandingan 3. Pada
  timeframe 15 menit baris 10 USDT biasanya terlalu tipis untuk memuat angka; chart menyebut angka yang perlu
  diisi. Tick otomatis tidak dibuat (pemilik lebih suka isian bebas); ditawarkan sebagai pertanyaan.
- Disimpan per candle dasar (1 menit) pada langkah 1 satuan harga, bukan per transaksi. Cukup untuk semua
  timeframe chart dan tinggi baris yang didukung aplikasi; tidak cukup untuk chart di bawah 1 menit.
- Stream transaksi di koneksi terpisah dari kline. Alasannya: stream kline menghentikan sesi bila berlubang,
  sedangkan data layar tidak boleh menghentikan apa pun.
- Riwayat footprint sebelum sesi dijalankan tidak diisi mundur (REST hanya 48 jam, bobot 20 per 1000
  transaksi).
- ASUMSI yang tidak terdokumentasi Binance: nomor aggTrade tidak dijamin naik tepat 1. Jadi lompatan nomor di
  tengah satu koneksi tidak dianggap lubang; kehilangan di sana hanya terlihat dari cakupan volume terhadap
  kline (candle ditandai "sebagian" bila di bawah 99,5%).
- Candle "sebagian" tetap digambar dari transaksi yang ada, tidak disembunyikan.

Batasan:

- Belum pernah tersambung ke stream aggTrade Binance asli (sandbox ditolak HTTP 451). Diuji dengan koneksi
  tiruan, pustaka `websockets` asli lewat 127.0.0.1, dan transaksi buatan sesi demo.
- Ukuran `flow.jsonl` di pasar asli belum diukur (demo: sekitar 1 kB per menit) dan file belum dirotasi.
- Footprint paling banyak 300 candle chart terakhir dan 400 baris per candle.
- Belum ada delta kumulatif (CVD). Fitur Footprint untuk penelitian (kolom per candle di tab Research) tidak
  diisi dari stream ini.
- Kode UI dan JavaScript tetap tanpa tes otomatis; hanya diperiksa di browser dengan sesi demo.
- `flow.jsonl` dianggap hanya-tambah: tulis ulang di tengah file di luar 256 byte penjaga, bersamaan dengan
  penambahan baris, tidak terdeteksi sampai halaman dibuka ulang.
- Transaksi yang tiba setelah menitnya ditulis (lebih dari 2 detik terlambat) dibuang, hanya dihitung.
- Cakupan di atas 100% tidak ditandai "sebagian".
- Setelah `--resume`, `first_id` menit yang dilanjutkan dan `last_trade_ms` kosong sampai transaksi baru
  pertama (hanya keterangan).
- Antrean transaksi buatan mode demo dibatasi 10.000; tidak pernah tercapai pada kecepatan yang diuji.

## M6 bagian 2: order uang mainan ke Binance Demo Trading (30 Des 2026)

Permintaan pemilik (30 Des, "lanjutkan ya" setelah memberi tahu sudah punya API key). ASUMSI: yang dilanjutkan
adalah M6 bagian 2, karena itu milestone paling awal yang belum selesai dan satu-satunya yang memakai kunci.
Panduan: `docs/TESTNET.md`; fakta Binance dan sumbernya: `docs/BINANCE.md` bagian "Order bertanda tangan ke
testnet". Tidak ada order sungguhan, tidak ada kunci yang diminta, ditempel, atau dipakai di sandbox, holdout
tidak dibuka, hitungan pengujian di repo tidak bertambah.

Yang selesai:

- `io/binance_signed.py` (baru): client REST bertanda tangan (HMAC SHA256) yang HANYA menuju
  `https://demo-fapi.binance.com`. Pasar lain ditolak saat objek dibuat, alamat ditulis tetap di kode,
  pengalihan HTTP 3xx tidak diikuti. Kunci dibaca dari `BINANCE_TESTNET_API_KEY` dan
  `BINANCE_TESTNET_API_SECRET` (nama berbeda dari kunci akun asli). Isinya: sinkron jam, mode posisi, posisi,
  order terbuka (biasa dan Algo), saldo, cari order, kirim order MARKET.
- `exchange_mirror.py` (baru): `ExchangeMirror` mengirim kejadian `entry` dan `exit` akun paper sebagai order
  MARKET (keluar = `reduceOnly`), mencatat semuanya di `orders.jsonl`, dan mencocokkan posisi bursa dengan
  catatannya sesudah tiap order dan tiap `--reconcile-seconds`.
- `cli.py`: `--mode testnet`, `--adopt-position`, `--reconcile-seconds`. Aturan ukuran order diambil utuh dari
  `exchangeInfo` bursa testnet. Sesi baru dicatat 1 pengujian (jenis `paper`) setelah semua pemeriksaan awal
  lolos.
- Halaman Execution: lencana "Testnet" dan bagian "Order testnet (uang mainan)" di kartu Akun & posisi. Jumlah
  kartu tetap 6.

Tes dan gerbang (30 Des 2026):

- Seluruh repo: 1.724 tes lulus, 1 dilewati, di Python 3.14 (cakupan 89,50%) dan di Python 3.12. Sebelum sesi
  ini 1.463 lulus, jadi bertambah 261 tes. `ruff check`, `ruff format --check`, dan `mypy` (167 file) lulus.
- Tes baru: `test_binance_signed.py` 136, `test_exchange_mirror.py` 83, `test_testnet_cli.py` 27, dan 13
  tambahan di `test_session_view.py`. Semuanya memakai bursa tiruan dan sesi HTTP tiruan, tanpa jaringan dan
  tanpa kunci asli.
- Uji mutasi tangan: 45 perusakan satu baris pada kode pengaman (alamat tetap, pengalihan, penyamaran pesan,
  aturan kirim ulang, niat sebelum kirim, `reduceOnly`, penutupan posisi yatim, file `KILL`, kejadian basi,
  kunci sesi, pencocokan persis, aturan bursa utuh). 44 membuat tes gagal. 1 lolos dan memang setara: cek
  `is_testnet` yang rangkap dengan cek nama pasar dan alamat. 6 yang awalnya lolos ditutup dengan tes baru.
- Uji browser di sandbox (sesi buatan dengan bursa tiruan): sesi testnet menampilkan lencana "Testnet" dan
  bagian "Order testnet (uang mainan)"; sesi demo tidak; jumlah kartu tetap 6.
- Cakupan file baru: `binance_signed.py` 97%, `exchange_mirror.py` 95%. Yang tidak teruji: cabang khusus
  Windows di kunci sesi, daya tahan `fsync` yang sebenarnya, jaringan dan TLS sungguhan, dan perilaku server
  Binance yang sebenarnya.

Keputusan dan asumsi M6 bagian 2 (semuanya pilihan saya, belum dikonfirmasi pemilik):

- Akun paper tetap pembuat keputusan dan live engine tidak diubah. Order testnet adalah cermin kejadian engine,
  jadi tiap order sudah lewat `RiskEngine.evaluate`. Akibatnya order terkirim sekitar satu candle dasar setelah
  harga acuan paper.
- Semua keraguan menghentikan cermin (berhenti membuka posisi dan membuat file `KILL` sesi): order ditolak,
  nasib order tidak diketahui, order belum berstatus akhir, order keluar terisi sebagian, posisi bursa berbeda
  dari catatan. Order penutup tetap dikirim.
- Order yang nasibnya tidak diketahui tidak pernah dikirim ulang. Semua HTTP 5xx dan 408 pada pengiriman order
  dianggap tidak diketahui kecuali yang dinyatakan pasti gagal oleh dokumentasi (HTTP 503 "Service
  Unavailable." dan kode -1008).
- Saat `--resume`, posisi bursa yang tidak lagi dipegang akun paper ditutup otomatis dengan order
  `reduceOnly`. Ini satu-satunya order yang tidak berasal dari kejadian engine.
- Saat `--resume`, posisi bursa yang searah dengan akun paper tetapi beda ukuran (program mati di candle yang
  menutup lalu membuka posisi searah) TIDAK ditutup. Ia dibiarkan sampai akun paper keluar, dan selisihnya
  ditulis di terminal dan di baris `size_note`. Hasil trade itu di testnet tidak sebanding dengan akun paper.
- Order penutup dan penutupan posisi yatim tidak memeriksa file `KILL`, karena hanya mengurangi posisi.
- Leverage, jenis margin, dan mode posisi akun testnet tidak diubah kode. Akun hedge ditolak.
- Kunci sesi `orders.lock` mencegah dua proses pada satu sesi.

Temuan tinjauan yang diperbaiki sebelum PR (tinjauan sebaya atas diff): posisi tertinggal di bursa bila program
mati di antara penyimpanan keadaan engine dan pengiriman order keluar; pengalihan HTTP bisa membelokkan
permintaan bertanda tangan; isi jawaban bursa ikut tersalin ke catatan; halaman gateway 502/504 dianggap pasti
gagal dan order dikirim ulang; order terisi sebagian yang belum berstatus akhir dianggap selesai; ekor
`orders.jsonl` yang terpotong menelan baris berikutnya; batas qty terbesar bursa hilang dari `RiskEngine`;
pembulatan menyembunyikan selisih posisi; `--adopt-position` bisa mengadopsi posisi tanpa order keluar; layar
menulis "TIDAK COCOK" untuk `0` dan `0.000`. Dari penulisan tes: pesan "Masih ada 0 order terbuka" untuk order
yang belum berstatus akhir (kini menyebut nomor ordernya), dan posisi searah beda ukuran yang tidak terlihat
saat `--resume` (kini dicatat dan diberitakan).

Batasan:

- BELUM pernah dijalankan ke server Binance. Sandbox ditolak (HTTP 451), jadi semuanya diuji dengan bursa
  tiruan dan sesi HTTP tiruan. Uji pertama ke Demo Trading dilakukan pemilik.
- Tidak ada order stop di bursa. Bila program mati, posisi testnet terbuka tanpa pelindung sampai `--resume`.
  (Ditutup di M6 bagian 3, lihat bawah.)
- Order masuk yang basi (lebih dari dua candle dasar) tidak dikirim, jadi setelah `--resume` akun paper dan akun
  testnet bisa berbeda sampai posisi paper itu ditutup.
- Komisi dan funding akun testnet tidak dibaca; untung rugi tetap milik akun paper.
- `slip_bps` memuat pergerakan harga selama jeda kirim, jadi bukan ukuran kualitas eksekusi. Binance
  menyatakan harga dan eksekusi Demo Trading bisa berbeda dari pasar asli.
- Kunci sesi tidak bisa memeriksa proses mati di Windows (file harus dihapus tangan).
- Jalur `/market` WebSocket testnet masih belum terverifikasi; candle sesi testnet berasal dari stream itu.

## M6 bagian 3: order stop di bursa (30 Des 2026)

Permintaan pemilik (30 Des, "lanjut order stop dan M8"). Dikerjakan berurutan: order stop dulu, M8 sesudah
order stop lulus tes. Cabang `feat/m6-exchange-stop`, ditumpuk di atas PR #28 (belum di-merge). Panduan:
`docs/TESTNET.md` bagian "Order stop di bursa"; fakta Binance dan sumbernya: `docs/BINANCE.md` bagian "Order
stop lewat Algo Order API". Tidak ada order sungguhan, tidak ada kunci yang diminta atau dipakai di sandbox,
holdout tidak dibuka, hitungan pengujian di repo tidak bertambah.

Yang selesai:

- `io/binance_signed.py`: `place_stop` (`POST /fapi/v1/algoOrder`, `STOP_MARKET`, `closePosition=true`,
  `CONTRACT_PRICE`), `find_stop`, `cancel_stop`, `open_stop_ids`, dan `StopResult`. Tetap hanya menuju alamat
  testnet.
- `exchange_mirror.py`: setelah order masuk terisi, cermin memasang satu order stop di harga stop akun paper
  (dibulatkan ke kelipatan harga bursa ke arah yang lebih ketat). Order stop dibatalkan dan dipastikan batal
  sebelum order keluar dikirim. Tiap pencocokan posisi menanyakan status order stop dan membaca daftar order
  bersyarat terbuka. Saat `--resume` order stop sesi ditanyakan ke bursa dan diganti bila sisi atau harganya
  tidak sesuai.
- `cli.py`: order stop AKTIF sebagai bawaan mode testnet; `--no-exchange-stop` mematikannya.
  `--reconcile-seconds 0` ditolak selama order stop aktif.
- Halaman Execution: baris "Stop di bursa" di bagian "Order testnet (uang mainan)". Jumlah kartu tetap 6.

Tes dan gerbang (30 Des 2026):

- Seluruh repo: 2.000 tes lulus, 1 dilewati, di Python 3.14 (cakupan 89,97%) dan di Python 3.12. Sebelum sesi
  ini 1.724 lulus, jadi bertambah 276 tes. `ruff check`, `ruff format --check`, dan `mypy` (167 file) lulus.
- Jumlah tes per file sesudah sesi ini: `test_binance_signed.py` 202, `test_exchange_mirror.py` 247,
  `test_testnet_cli.py` 48, `test_session_view.py` 227. Semuanya memakai bursa tiruan dan sesi HTTP tiruan,
  tanpa jaringan dan tanpa kunci asli.
- Uji mutasi tangan: 55 perusakan satu baris pada kode order stop (parameter order, pembulatan harga pemicu,
  sisi, penutupan saat harga terlewati, verifikasi jawaban, penantian `FINISHED`, konfirmasi pembatalan,
  penggantian saat `--resume`, penahanan order keluar, order bersyarat asing, pencocokan berkala, pesan
  peringatan). 55 membuat tes gagal; 2 yang awalnya lolos ditutup dengan tes baru.
- Uji asap ujung ke ujung lewat CLI dengan bursa tiruan: 3 order stop dipasang lalu dibatalkan sebelum order
  keluar; posisi SHORT mendapat stop BUY yang dibulatkan ke bawah.
- Cakupan: `binance_signed.py` 98%, `exchange_mirror.py` 97%, `cli.py` 98%, `session_view.py` 99%. Yang tidak
  teruji sama dengan M6 bagian 2: `fsync` yang sebenarnya, cabang khusus Windows, jaringan sungguhan, dan
  perilaku server Binance yang sebenarnya.
- Tampilan baris "Stop di bursa" di halaman Execution dicek di browser bersama M8 (lihat bagian M8).

Keputusan dan asumsi M6 bagian 3 (pilihan saya, belum dikonfirmasi pemilik):

- Order stop aktif sebagai bawaan. Alasannya: tanpa itu posisi testnet tidak punya pelindung saat program mati.
- Harga pemicu = harga stop akun paper apa adanya (harga absolut), bukan jarak yang sama dari harga isi
  testnet. Harga testnet bisa berbeda dari pasar asli, jadi order stop bisa terpicu saat akun paper belum
  keluar, atau sebaliknya.
- Take profit tidak dipasang di bursa; tetap dijalankan sebagai order keluar akun paper.
- Aturan dasar: setelah pemasangan, order stop dipastikan terpasang, atau posisi sudah tertutup, atau cermin
  berhenti. Semua keraguan (ditolak, nasib tidak diketahui, jawaban bursa berbeda dari yang diminta, tidak bisa
  dibatalkan atau dicek, terpicu tetapi belum selesai, selesai dengan sisa posisi, hilang, ada order bersyarat
  lain pada simbol itu) menghentikan cermin.
- Harga stop yang sudah terlewati saat dipasang (kode -2021 atau -4142): posisi ditutup saat itu juga dengan
  order `reduceOnly`.
- Catatan posisi hanya dikosongkan bila bursa menyatakan order stop `FINISHED`. Selama `TRIGGERING` atau
  `TRIGGERED`, posisi nol belum dianggap bukti, dan order keluar akun paper ditahan sampai order stop berakhir.
- Jawaban pembatalan tidak dipercaya; order stop baru dianggap tidak ada bila statusnya batal menurut bursa,
  atau bursa tidak mengenal nomornya dan daftar order bersyarat terbuka tidak memuatnya.
- Pemasangan stop dan order penutup tidak diblokir file `KILL` karena keduanya mengurangi risiko.
- Bila cermin sudah berhenti lalu muncul sebab baru, sebab baru itu yang ditampilkan (dengan sebab pertama di
  belakangnya), supaya operator tidak membaca sebab lama.

Temuan tinjauan yang diperbaiki sebelum PR (empat putaran tinjauan sebaya atas diff, ditambah temuan penulis
tes): buku dikosongkan saat order stop baru `TRIGGERING`; posisi nol dianggap bukti stop terisi; pembatalan
dianggap berhasil tanpa konfirmasi; hasil pemasangan diabaikan; gagal mengecek order stop tidak terlihat di
layar; galat pembulatan float menggeser harga pemicu satu kelipatan; order stop salah sisi atau salah harga
dipertahankan saat `--resume`; isian order lama dihitung dua kali saat catatan dibangun ulang; order keluar
dibuang saat order stop sedang dijalankan bursa (kini ditahan lalu dikirim untuk sisa posisi); order stop yang
pemasangannya belum pasti tidak dicek lagi; nomor order stop yang baru batal dianggap order asing karena daftar
bursa terlambat; jawaban `NEW` dengan sisi atau harga berbeda diterima; order stop terpicu lalu ditolak tidak
dikenali; `--reconcile-seconds 0` mematikan satu-satunya jalan mengenali stop terpicu; order penutup dikirim
untuk posisi yang sudah nol; pemasangan dihitung dua kali; sebab berhenti yang lebih genting tertimpa sebab
lama; harga stop NaN membuat penulisan catatan gagal; order stop yang belum pasti batal tidak diperingatkan
saat sesi berakhir tanpa posisi.

Batasan:

- BELUM pernah dijalankan ke server Binance. Belum bisa dipastikan apakah Algo Order API berlaku di Demo
  Trading (`demo-fapi.binance.com`); bila ditolak, cermin berhenti dengan pesan "order stop ditolak bursa" dan
  sesi baru dijalankan dengan `--no-exchange-stop`.
- Order stop dipicu harga TESTNET, sedangkan akun paper memakai candle pasar asli. Hasil trade di testnet tidak
  sebanding dengan akun paper.
- Order stop terpicu baru dikenali saat pencocokan berikutnya (bawaan 60 detik) atau saat order keluar akun
  paper; belum ada user data stream.
- Order stop yang macet di `TRIGGERING` membuat order keluar akun paper ditahan terus; posisi bergantung pada
  bursa dan cermin berhenti sampai manusia memeriksa.
- Bila posisi bursa berlawanan arah atau lebih besar dari catatan setelah order stop berakhir, cermin tidak
  mengirim order apa pun dan menunggu manusia.
- Batas 200 order bersyarat per akun (dokumentasi Binance) tidak diperiksa; sesi memegang paling banyak satu.

## M8: halaman Strategy (30 Des 2026)

Permintaan pemilik (30 Des, "lanjut order stop dan M8"). Dikerjakan setelah order stop (M6 bagian 3) lulus tes
dan PR #29 dibuka. Cabang `feat/m8-strategy-pages`, ditumpuk di atas PR #29. Panduan: `docs/STRATEGY_UI.md`.
Tidak ada pengujian strategi yang dijalankan, holdout tidak dibuka, hitungan pengujian tidak bertambah.

Yang selesai:

- `_3_backtest_n_optimizing/strategy_view.py` (logika murni): membaca `STRATEGY_REGISTRY` dan
  `research/test_tracker.jsonl`, lalu menyusun teks siap tampil untuk tiga layar: `list_rows`, `detail`,
  `compare`. Angka gaya Indonesia, waktu WITA, kosong ditulis "-".
- `_quant_core_visual/_2_strategy/`: halaman `/terminal/strategy_n_risk` tab Strategy, satu kartu dengan tiga
  sub-tab (Daftar, Detail, Bandingkan) dan tombol Muat ulang. Tiap tabel punya panduan baca di atasnya.
  Persentase hasil bersih satu warna; kecerahan mengikuti besar angka. Tab Risk tetap tulisan lama ditambah
  keterangan "belum dikerjakan".
- `pyproject.toml`: pengecualian lint dan format lama untuk `_2_strategy/index.py` dihapus (file ditulis ulang
  dan kini lulus lint penuh). Tidak ada pengecualian baru.

Isi halaman dengan tracker sekarang (15 catatan, 2.636 pengujian):

| Strategi | Bukti | Trade | Biaya (USDT) | Hasil bersih | Drawdown | p terkoreksi | Putusan |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `donchian_breakout` | T000006, walk-forward 21 lipatan | 637 | 1.974,18 | -20,97% | 24,06% | 1,0000 | BELUM LAYAK |
| `random_entry` | T000005, backtest | 72 | 325,21 | -5,77% | 10,42% | 0,8745 | BELUM LAYAK |

Kedua baris ini angka lama dari M4, bukan pengujian baru. Tidak ada strategi yang layak.

Keputusan dan asumsi (semua bisa diubah pemilik):

- Hasil satu strategi = catatan TERAKHIR berjenis backtest, walk-forward, atau replay. Tidak ada pemilihan
  hasil terbaik; catatan terakhir yang tidak lengkap ditampilkan dengan "-".
- Catatan yang menyentuh holdout tidak ditampilkan: bertanda `touches_holdout = true`, tanpa tanda, atau
  bertanda `false` tetapi rentang data atau rentang lipatannya jelas bersinggungan dengan holdout proyek.
  Hitungannya tetap dijumlahkan.
- Sesi paper, cek paritas, riset lama, dan penilaian model hanya dihitung dan muncul di Riwayat.
- Bandingkan tidak memuat selisih, peringkat, atau pemenang. Peringatan muncul untuk tiap kondisi uji yang
  berbeda atau tidak diketahui (metode, rentang data, simbol, timeframe, modal, aturan risiko, tarif biaya).
- Putusan, checklist, dan p terkoreksi diambil dari catatan; tidak dihitung ulang dengan jumlah pengujian
  sekarang.
- File tracker rusak atau hitungan tidak sah: halaman kosong dengan pesan, bukan jumlah parsial.
- Catatan `replay` digabung dengan backtest dan diberi label.

Pemeriksaan:

- Tes baru: `tests/test_strategy_view.py`, 188 tes. Cakupan `strategy_view.py` 100% (365 dari 365 baris).
- Uji mutasi di salinan repo: 69 perubahan sengaja pada kode (tanda holdout, batas tanggal, pemilihan catatan
  terakhir, zona waktu, batas hitungan, peringatan perbandingan). 67 tertangkap tes. 2 lolos dan dinilai
  setara: keduanya pengaman ganda pada pemeriksaan aturan risiko kosong, jadi hasil tampilan tidak berubah.
- Gerbang penuh: 2.188 tes lulus, 1 dilewati (Python 3.14, cakupan total 90,29%; Python 3.12 juga 2.188 lulus).
  `ruff check`, `ruff format --check`, dan `mypy` (169 berkas) bersih.
- Dua putaran tinjauan sebaya menemukan sembilan celah, semuanya ditutup sebelum commit: catatan bertanda
  `false` dengan tanggal di dalam holdout tetap tampil; lipatan walk-forward di dalam holdout tetap tampil;
  jenis catatan yang bukan teks disalin ke layar; batas leverage per simbol kosong ditulis "tidak dibatasi"
  (padahal mengikuti batas total); tahun 9999 dan angka sangat besar membuat halaman gagal; file bukan UTF-8
  tidak dibungkus; kondisi uji yang kosong dianggap sama; aturan risiko yang tidak terbaca dianggap sama;
  parameter bersarang sangat dalam membuat halaman gagal. Putaran ketiga: tidak ada temuan.
- Uji browser di sandbox (data tracker asli): alamat polos, `?tab=strategy`, `?tab=risk`, tiga sub-tab, klik
  nama di Daftar membuka Detail, memilih dua strategi yang sama memberi pesan "Pilih dua strategi yang
  berbeda", Muat ulang, dan tracker yang sengaja dirusak (pesan muncul, semua angka kosong, pulih setelah file
  dikembalikan). Lebar ponsel 390 piksel: isi terbaca dan tabel bisa digulir, tetapi menu samping memakan
  sebagian besar lebar (perilaku template lama, tidak diubah).
- Baris "Stop di bursa" di halaman Execution (M6 bagian 3) ikut dicek di browser dengan sesi buatan `tnx`:
  tampil "Terpasang: beli seluruh posisi bila harga menyentuh 30621,6, dipastikan ...; Sesi jalan ini: 3
  dipasang, 0 terpicu". Folder sesi buatan itu dihapus sesudahnya.

Batasan:

- Hanya dua strategi acuan, keduanya BELUM LAYAK. Halaman ini belum punya bahan untuk perbandingan yang
  setara: dua catatan yang ada berbeda metode dan rentang data, jadi peringatan selalu muncul.
- Tidak ada kurva modal atau daftar trade: arsip `--out` tidak disimpan per nomor catatan.
- State halaman tidak punya tes otomatis (repo belum punya tes untuk lapisan visual); diuji lewat browser.
- Tab Risk masih kosong. Monte Carlo belum ada.

Catatan merge (30 Des 2026): PR #28 masuk `main`. PR #29 dan PR #30 di-merge pemilik saat base-nya masih
cabang induk tumpukan (`feat/m6-testnet-orders` dan `feat/m6-exchange-stop`), jadi isinya belum sampai `main`.
Tidak ada kode yang hilang: cabang `feat/m6-exchange-stop` memuat order stop dan M8. PR susulan
`chore/land-stop-m8-on-main` membawa keduanya ke `main` tanpa perubahan kode. Pelajaran untuk PR bertumpuk:
setelah PR bawah di-merge, pastikan base PR berikutnya sudah `main` sebelum menekan merge.

## M9 tier 1: Method Library, dan pelengkap M8 (30 Des 2026)

Permintaan pemilik (30 Des, "lanjut kerjakan ya, pertanyaannya aku jawab pas sudah selesai semua"). Cabang
`feat/m9-method-library-tier1` dari `main`, satu PR ke `main` (tidak ditumpuk, supaya tidak terulang salah
base). Panduan: `docs/METHOD_LIBRARY.md` dan `docs/STRATEGY_UI.md`.

Celah M8 yang ditutup di sini: prompt induk butir 8 meminta Strategy List "ranking pakai skor komposit,
peringatan jumlah trade < 30". PR #30 tidak memuat keduanya (waktu itu sengaja ditulis "tanpa peringkat").
Itu kekeliruan membaca permintaan, bukan keputusan pemilik.

Yang selesai:

- Skor komposit (`strategy_view.py`: `score_parts`, `composite_score`, `score_text`, `few_trades`): 0 sampai
  100 dari Sharpe tahunan (30), hasil tahunan dibanding drawdown (25), periode positif (20), profit factor
  (15), signifikansi setelah koreksi (10). Hasil bersih tidak positif = skor 0. Tanpa skor sebagian. Daftar
  urut peringkat; kurang dari 30 trade = peringatan dan tanpa nomor peringkat. Kartu Hasil tersimpan di Detail
  menampilkan skor dan rinciannya. Bandingkan tetap tanpa skor dan tanpa pemenang.
- Katalog metode (`_2_strategy/methods/catalog.py`): 17 metode di 5 tier dengan kegunaan, cara baca, batasan,
  kebutuhan data, status, letak kode dan tes, dan rujukan. Tersedia 9, rencana 2, butuh data 3, blocked 3.
  `validate_catalog` menolak isi yang saling bertentangan.
- Sub-tab Metode di halaman Strategy: ringkasan, penjelasan tier, tabel metode dengan panduan baca, dan tiga
  kartu rincian metode yang diklik. Template navigasi tidak disentuh.
- Strategi `tsmom` (`_2_strategy/strategies/tsmom.py`): ikut tanda return N candle, stop ATR, keluar saat tanda
  berbalik, tidak masuk ulang sesudah stop sampai tanda berubah.
- `methods/triple_barrier.py` (`triple_barrier`, `meta_labels`, `label_spans`) dan `methods/purged_cv.py`
  (`purged_kfold`, `overlap_count`). Aturan isi label sama dengan mesin backtest.
- `methods/garch.py`: GARCH(1,1) dengan taksiran kemungkinan maksimum, filter, forecast, dan walk-forward
  tanpa look-ahead. Menutup "baseline wajib (naive, HAR, GARCH)" dari sisi kode; belum dipasang ke penilaian M5.

Pengujian yang dijalankan (satu, hipotesis ditulis dulu, tercatat `T000016`):

| Strategi | Bukti | Trade | Biaya (USDT) | Hasil bersih | Drawdown | p | p terkoreksi | Putusan |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `tsmom` 60 menit | T000016, walk-forward 21 lipatan, 6 kombinasi | 681 | 2.464,76 | +21,78% (1.890 hari) | 17,62% | 0,1826 | 1,0000 | BELUM LAYAK |

Hipotesis gagal sesuai perkiraan: hasil bersih positif tetapi tidak bisa dibedakan dari kebetulan. Funding
tidak dihitung. Ini bukan bukti strategi menguntungkan. Rincian per tahun dan batasannya di
`docs/METHOD_LIBRARY.md`.

Isi Daftar sekarang (16 catatan, 2.637 pengujian): `tsmom` peringkat 1 skor 25,2; `donchian_breakout` peringkat
2 skor 0,0; `random_entry` peringkat 3 skor 0,0. Ketiganya BELUM LAYAK. Skor ketiganya tidak setara
sepenuhnya: `random_entry` diuji dengan backtest biasa pada rentang lain.

Keputusan dan asumsi (semua bisa diubah pemilik):

- Definisi tier 1 sampai 5 (prompt induk tidak mendefinisikannya): lihat `docs/METHOD_LIBRARY.md`.
- Bobot dan rumus skor komposit, aturan "rugi = skor 0", dan "kurang dari 30 trade tanpa nomor peringkat".
- TSMOM memakai keluarga `setup 1 jam` (keluarga itu kini 7 pengujian), grid 3 lookback x 2 jarak stop.
- Deflated Sharpe yang sudah ada sejak M4 dikatalogkan sebagai metode tier 1; PBO sebagai rencana.
- HAR di katalog adalah HAR pada range harian (M5), bukan realized volatility 5 menit.
- Status TERSEDIA berarti kode dan tes ada, bukan "sudah dinilai".

Tinjauan rekan (hanya baca) dan tindak lanjutnya, semuanya sebelum PR dibuka:

- Riwayat pendek di engine live: dengan `max_history` kurang dari `lookback + 2`, TSMOM masuk lagi tepat
  sesudah stop. Sekarang `StrategySpec.min_history` dan `history_needed` ada, dan `LiveEngine` menolak riwayat
  yang kurang. Bawaan 5000 tidak terkena; walk-forward tidak terkena (sinyal dihitung pada riwayat penuh).
- TSMOM menerima close nol atau negatif dan parameter tidak sah (pembagian nol terbaca sebagai sinyal). Sekarang
  ditolak dengan pesan jelas.
- Skor: p terkoreksi negatif dulu MENAMBAH skor; jumlah trade pecahan dulu tetap dapat nomor peringkat;
  `composite_score` yang dipanggil langsung dulu memberi skor pada catatan holdout. Ketiganya ditutup.
- Teks Deflated Sharpe diperbaiki: patokannya Sharpe terbaik yang wajar dari jumlah pengujian keluarga (7 untuk
  T000016), bukan nol dan bukan seluruh tracker.
- Durasi T000016 adalah 1.890 hari kalender (45.360 candle); 1.889 di tracker adalah jumlah return harian.
- Tracker gagal dibaca: putusan uji metode ditulis "Tidak diketahui", bukan "Belum pernah diuji".
- Perubahan TSMOM di atas dibuat SESUDAH T000016 dijalankan. Sinyal aturan lama dan kode sekarang dibandingkan
  pada data yang sama (55.488 candle, 6 kombinasi): sama persis. Tidak ada backtest ulang, hitungan tetap.

Pemeriksaan:

- `ruff check .` dan `ruff format --check .` bersih (149 berkas); `mypy` bersih (180 berkas).
- `pytest` Python 3.14: 2.491 lulus, 1 dilewati, cakupan 90,59%. Python 3.12: 2.491 lulus, 1 dilewati.
- Tes baru: katalog metode 71, `tsmom` 48, GARCH 28, triple barrier dan purged k-fold 40, skor komposit dan
  peringkat 110 (`test_strategy_view.py` dari 188 menjadi 298), penjaga riwayat engine 5. Cakupan
  `strategy_view.py`, `tsmom.py`, dan `catalog.py` 100%.
- Uji mutasi oleh rekan penulis tes, pada keadaan SEBELUM tindak lanjut tinjauan: bagian skor 44 mutasi, 43
  tertangkap, 1 lolos yang setara; `tsmom.py` 28 mutasi, 28 tertangkap. Tidak diulang sesudah tindak lanjut.
- Browser (sebelum tindak lanjut tinjauan): Daftar dengan peringkat dan skor, kartu skor di Detail, sub-tab
  Metode dengan 17 baris, klik VPIN dan TSMOM. Sesudah tindak lanjut hanya dicek impor modul halaman, lint,
  mypy, dan tes; halaman tidak dibuka ulang.
- 15 baris lama test tracker tidak berubah; hanya bertambah satu baris (T000016).

Batasan:

- GARCH, triple barrier, meta-label, dan purged k-fold hanya dites dengan data buatan. Belum ada model ML yang
  dilatih dengan label ini, dan GARCH belum dibandingkan dengan model M5.
- Hipotesis TSMOM tidak di-commit terpisah sebelum dijalankan (di M4 di-commit dulu). Yang ada: hipotesis
  tersimpan di catatan `T000016` oleh perintah yang sama, dan hanya satu perintah TSMOM yang pernah dijalankan.
- Tier 2 sampai 5 belum punya kode baru. Carry/basis butuh riwayat funding; pairs dan HRP butuh aset kedua.
- Portofolio belum ada. State halaman tetap tanpa tes otomatis; diuji lewat browser.
- Rujukan diverifikasi dengan membuka halamannya (30 Des 2026), tetapi isi makalah tidak dibaca seluruhnya.

## Jawaban pemilik, arsip per catatan, tab Risk (30 Des 2026 siang)

Pemilik menjawab pertanyaan butir 14 sampai 17 di "Langkah berikutnya" dan meminta semua pekerjaan lanjutan
dikerjakan. Pekerjaan dibagi ke beberapa PR kecil berurutan; bagian ini mencatat PR pertama.

### Jawaban pemilik (30 Des 2026, 12.56 WITA)

| Pertanyaan | Jawaban | Tindak lanjut |
|---|---|---|
| (y) bobot dan rumus skor komposit | Sementara sesuai | Tidak diubah |
| (z) kurang dari 30 trade | Peringatan saja | Nomor peringkat tetap diberi; peringatan tetap tampil (PR ini) |
| (aa) definisi tier | Sementara sesuai | Tidak diubah |
| (ab) GARCH sebagai pembanding model volatilitas | Tunda | Tidak dijalankan |
| (ac) meta-labeling pada data asli | Uji di atas `tsmom` DAN `donchian_breakout`, pemilik memilih | PR pengujian baru |
| (ad) arsip kurva modal per catatan | Buatkan | PR ini |
| (ae) berikutnya | Lakukan semuanya | Tier 2, funding, tab Risk + Monte Carlo, tampilan ML: PR berikutnya |
| (o) tiap penolakan order menghentikan cermin | Pemilik bertanya "apa maksudnya?" | Dijelaskan ulang dengan bahasa sederhana; kode tidak diubah sampai dijawab |
| (p) penutupan otomatis posisi yatim saat `--resume` | Tidak | PR testnet |
| (r) order stop di bursa aktif sebagai bawaan | "Ditentukan oleh risk management" | ASUMSI: tetap aktif, karena tiap order masuk wajib punya stop dari risk engine; `--no-exchange-stop` tetap ada. Menunggu konfirmasi |
| (s) harga pemicu stop | Harga stop akun paper apa adanya | Sudah begitu; ditegaskan di PR testnet |
| (t) take profit di bursa | Ya | PR testnet |
| (u) catatan replay | Dipisah | PR ini |
| (v) `random_entry` walk-forward rentang sama | "Pilih yang terbaik" | KEPUTUSAN agen: dijalankan (1 pengujian baru), supaya ada pembanding acak pada rentang dan lipatan yang sama. PR pengujian baru |

### Yang selesai di PR ini

- Peringkat: strategi dengan kurang dari 30 trade tetap diberi nomor peringkat dan tetap diberi peringatan.
- Replay dipisah: catatan `replay` bukan lagi hasil historis. Tidak ikut Daftar, peringkat, atau Bandingkan;
  hanya muncul di Riwayat. Angka hasil replay belum punya tampilan sendiri.
- Tanggal catatan tanpa jam (`2026-05-02`) atau berformat ISO kini ikut dicek terhadap holdout. Sebelumnya
  hanya `YYYY-MM-DD HH:MM` yang dikenali, sehingga bentuk lain lolos dari pemeriksaan (temuan tinjauan).
- Arsip per catatan (`_3_backtest_n_optimizing/archive.py`): `research/runs/<ID>/` berisi `trades.parquet`,
  `equity.parquet` (titik harian UTC), dan `meta.json` (skema 2, sha256 kedua berkas, rentang data). Backtest
  dan walk-forward baru mengarsip otomatis (`--no-archive` untuk mematikan). Isi arsip dicocokkan dengan
  catatannya saat disimpan; saat disimpan dan dibaca semua waktu trade dan kurva harus berada di dalam rentang
  catatan dan tidak menyentuh holdout.
- `--rearchive ID`: membuat arsip catatan lama dengan menjalankannya ulang. Ini reproduksi, bukan pengujian
  baru: tidak menulis tracker, dan hanya disimpan bila jumlah trade, ekuitas akhir, biaya, return, penolakan
  risk engine, dan (walk-forward) parameter terpilih serta trade per lipatan cocok dengan catatan.
- Catatan baru kini juga menyimpan aturan ukuran order, `max_hold_bars`, rentang muat data, pengaturan
  walk-forward, dan hash commit git (utang M4 "git sha di tracker" lunas untuk catatan baru).
- Monte Carlo (`monte_carlo.py`): mengacak ulang urutan trade dari arsip, per trade (iid) atau per blok
  berurutan. Keluaran: sebaran hasil akhir, drawdown terdalam, rugi beruntun terpanjang, dan peluang mencapai
  batas kill switch. Tidak menjalankan backtest dan tidak menambah hitungan pengujian.
- Tab Risk (dulu kosong): pengaturan simulasi (input angka bebas), fan chart, tabel persentil, tabel peluang,
  dan kartu kegunaan, cara baca, batasan. Sub-tab Detail: kartu Kurva modal (ekuitas dan drawdown harian).

### Reproduksi arsip pada data asli (bukan pengujian baru)

| Catatan | Strategi | Hasil reproduksi | Catatan |
|---|---|---|---|
| T000005 | `random_entry`, backtest | Cocok persis, 72 trade | Butuh `--max-hold-bars 24` (dipakai saat M4, tidak tersimpan di catatan lama). Tanpa itu hasilnya 15 trade dan ditolak |
| T000006 | `donchian_breakout`, walk-forward | Cocok persis, 637 trade | |
| T000016 | `tsmom`, walk-forward | Cocok persis, 681 trade | |

Tracker tetap 16 catatan, 2.637 pengujian. Ukuran `research/runs/` sekitar 340 KB. Aturan ukuran order yang
dipakai: `--step 0.001 --min-qty 0.001 --min-notional 50`.

Contoh keluaran tab Risk untuk `tsmom` (T000016), 1.000 jalur, blok 9 trade, seed 0. Ini bukan pengujian dan
bukan bukti untung; strateginya tetap BELUM LAYAK:

| Ukuran | P5 | P50 | P95 | Urutan asli |
|---|---|---|---|---|
| Hasil akhir | -14,26% | +20,47% | +80,75% | +21,78% |
| Drawdown terdalam (dilihat per trade) | 7,84% | 13,71% | 24,44% | 14,89% |
| Rugi beruntun terpanjang | 13 | 18 | 26 | 13 |

Peluang hasil akhir rugi atau impas 19,9%; peluang drawdown mencapai 10% (batas kill switch) 81,7%; peluang
rugi beruntun mencapai 3 trade 100%. Drawdown di sini dilihat saat trade selesai, jadi lebih dangkal dari
drawdown catatan (17,62%, per candle).

### Tinjauan rekan dan tindak lanjut

Peninjau terpisah membaca diff PR ini. Yang ditemukan dan diperbaiki sebelum PR dibuka:

1. Arsip tidak memeriksa waktu isinya: arsip dengan waktu di holdout atau di luar rentang catatan bisa tampil.
   Diperbaiki (lihat di atas); arsip dibuat ulang dengan skema 2.
2. Menimpa arsip bisa menghapus berkas lain bila folder tujuan bertabrakan dengan berkas tracker, dan tidak ada
   pemulihan bila langkah akhir gagal. Diperbaiki: folder tujuan hanya boleh berisi tiga berkas arsip, dan
   arsip lama dipulihkan bila gagal.
3. `--rearchive` hanya membandingkan awal data. Diperbaiki: akhir data ikut dibandingkan.
4. Galat disk (mis. penuh) lolos tanpa pesan. Diperbaiki: pesan menyebut nomor catatan yang sudah tersimpan.
5. Peringkat persentil urutan asli salah bila semua jalur bernilai sama (selisih pembulatan). Diperbaiki.
6. Memori sementara Monte Carlo bisa sekitar 1,28 GB pada bentuk tertentu. Diperbaiki: sekitar 65 sampai 75
   MB di luar kurva hasil; hasil untuk seed yang sama tidak berubah.
7. Tanggal tanpa jam lolos dari cek holdout di halaman Strategy. Diperbaiki.

### Batasan dan yang belum

- Kurva modal arsip berupa titik harian. Drawdown resmi tetap angka di catatan (per candle).
- Monte Carlo menganggap trade masa lalu mewakili masa depan dan tidak menerapkan kill switch di dalam jalur.
- Catatan lama tidak menyimpan `max_hold_bars` dan aturan ukuran order; reproduksinya bergantung pada dokumen.
- Portofolio belum ditulis. PBO butuh kurva modal SEMUA kombinasi parameter; arsip hanya menyimpan hasil akhir.
- Belum dijalankan di mesin pemilik.

## Pembanding acak walk-forward dan meta-labeling (30 Des 2026 siang)

Dasar: jawaban pemilik (ac) "uji keduanya yang bagus aku pilih" dan (v) "pilih yang terbaik". Hipotesis
ditulis dan di-commit lebih dulu: `research/preregistration/2026-12-30.md` (commit `96ca9d6`). Tiap perintah
dijalankan satu kali pada data 1 Jan 2020 sampai 30 Apr 2026. Holdout tidak dibuka. Funding tidak dihitung.

### Yang selesai

- Strategi `meta_tsmom` dan `meta_donchian` (`strategies/meta_filter.py`) dan modelnya
  (`methods/meta_model.py`): regresi logistik L2, 10 fitur dari candle sampai saat sinyal, dilatih ulang tiap
  720 candle hanya dari trade yang sudah selesai, aktif setelah 100 label. Model hanya boleh membatalkan
  sinyal masuk. Ditinjau rekan sebelum dijalankan: tanpa kebocoran; satu temuan (label dengan stop terlalu
  dekat) diperbaiki. 22 tes.
- Tiga pengujian baru, semuanya BELUM LAYAK:

| Catatan | Strategi | Keluarga (n) | Trade | Biaya (USDT) | Hasil bersih | p | p terkoreksi | Jendela uji berdagang |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T000017 | `random_entry` | pembanding acak (2) | 687 | 3.541,63 | +2,94% | 0,4033 | 0,8066 | 21 dari 21 |
| T000018 | `meta_tsmom` | setup 1 jam (8) | 43 | 78,52 | +5,57% | 0,2121 | 1,0 | 4 dari 21 |
| T000019 | `meta_donchian` | setup 1 jam (9) | 15 | 32,09 | −0,51% | 0,5772 | 1,0 | 4 dari 21 |

- Arsip ketiganya ada di `research/runs/`. Katalog metode, `docs/METHOD_LIBRARY.md` (bagian "Hasil uji 30 Des
  2026 siang", dengan tabel banding lima catatan), dan tes katalog diperbarui.

### Arti hasilnya

- Meta-labeling dalam bentuk yang diuji tidak membantu. Sesudah model aktif ia membatalkan hampir semua
  sinyal (contoh `tsmom` lookback 720: 662 dari 773), sehingga jendela latih punya kurang dari 30 trade dan 17
  dari 21 jendela uji tidak berdagang. Sebabnya: strategi ikut tren hanya menang 23% sampai 35% trade, jadi
  peluang "untung" jarang melewati ambang 0,5, padahal hasilnya datang dari sedikit trade besar.
- +5,57% pada `meta_tsmom` bukan hasil saringan: 37 dari 43 trade terjadi sebelum model aktif (penolakan
  pertama 18 Jun 2021), jadi itu `tsmom` biasa selama enam bulan pertama.
- Pembanding acak pada rentang yang sama: +2,94%, tidak beda dari nol. Perkiraan saya "negatif sebesar biaya"
  tidak tepat tandanya, tetapi selisihnya di dalam rentang kebetulan (t = 0,24). Mesin tidak dicurigai.
- Tidak ada yang bisa dipilih pemilik dari dua meta-labeling ini.

### Temuan tambahan: peringkat

- Dengan skor komposit sekarang, `meta_tsmom` menjadi peringkat 1 (skor 47,8) di atas `tsmom` (25,2), padahal
  ia hanya berdagang di 4 dari 21 jendela uji. Skor memberi nilai untuk drawdown kecil, dan drawdown kecil di
  sini berasal dari tidak adanya posisi. Skor tidak saya ubah (pemilik: "sementara sesuai"). Yang ditambahkan
  hanya peringatan di Daftar dan Detail: "Hanya 4 dari 21 jendela uji berdagang: angka tidak mewakili seluruh
  rentang" (`strategy_view.idle_folds`, `record_warning`). Pertanyaan untuk pemilik ada di butir 19.

### Catatan kejujuran

- T000018 dan T000019 tercatat `git_dirty = true`: saat keduanya dijalankan, keluaran T000017 (tracker dan
  arsip) belum di-commit. Kode strategi dan mesin sama dengan commit `96ca9d6`.
- `random_entry` memakai `--min-train-trades 1`; alasannya ditulis di pra-registrasi sebelum dijalankan.
- Sesudah hasil keluar saya menjalankan diagnostik hitungan sinyal (berapa yang diteruskan, diterima,
  dibatalkan) untuk menjelaskan sebabnya. Itu bukan penilaian kinerja dan tidak menambah hitungan.
- Tidak ada pengaturan yang diubah lalu dijalankan ulang.

## Funding historis, Wasserstein pada profile, PBO (30 Des 2026 sore)

Dasar: jawaban pemilik (ae) "lakukan semuanya". Cabang `feat/funding-tier2`, di atas PR #34.

### Yang selesai

- Riwayat funding BTCUSDT USD-M: `io/funding_store.py` (unduh dari arsip data.binance.vision atau REST, tanpa
  kunci; simpan ke `_offline_data/BTCUSDT/futures/funding/funding.parquet`; baca dengan pemeriksaan waktu ganda,
  mundur, dan lubang) dan `scripts/sync_funding.py` (menolak rentang holdout kecuali dibuka dan dicatat).
- Diunduh dari sandbox lewat arsip Vision (REST ditolak 451 dari sandbox): 6.936 kejadian, 1 Jan 2020 00.00 UTC
  sampai 30 Apr 2026 16.00 UTC, tidak ada lubang terdeteksi, kolom harga mark kosong (arsip tidak memuatnya).
  Rata-rata 0,0111% per 8 jam (setahun sederhana 12,17%), 85,8% kejadian positif; per tahun: 2020 17,19%,
  2021 30,61%, 2022 4,16%, 2023 7,87%, 2024 11,92%, 2025 5,13%, 2026 (sampai 30 Apr) 0,38%. Berkas 102 KB
  ikut di-commit (SHA-256 `cc80a5da...f85858`) supaya sidik di catatan pengujian bisa dicocokkan.
- Mesin backtest: `BacktestConfig.funding_events` (waktu dan tarif sebenarnya). CLI `--funding
  {none,fixed,historical}`. Catatan menyimpan mode, jumlah kejadian, rentang, dan dua sidik SHA-256;
  `--rearchive` menolak bila berkas funding hilang atau berubah. Tanpa funding, hasil mesin identik bit demi
  bit dengan sebelumnya (diperiksa peninjau).
- `methods/wasserstein_profile.py`: profile volume per sesi dinormalkan (harga ke 0 sampai 1, volume ke
  jumlah 1), jarak Wasserstein-1, matriks jarak, sesi lampau paling mirip, dan ukuran "tidak biasa" dengan
  persentil. Semua hanya memakai sesi sebelum tanggal sasaran.
- `_3_backtest_n_optimizing/pbo.py`: PBO lewat CSCV (Bailey dkk., 2017), termasuk kemiringan penurunan.
- Katalog: `pbo` dan `wasserstein_profile` menjadi TERSEDIA (keduanya menulis "BELUM dinilai pada data asli"),
  `carry_basis` dari BUTUH DATA menjadi RENCANA, penghalang `hrp_markowitz` diperbarui (arsip kurva modal
  sudah ada sejak PR #33). Jumlah: tersedia 11, rencana 1, butuh data 2, blocked 3.
- Dokumen: `docs/DATA_FUNDING.md` (baru), `docs/METHOD_LIBRARY.md` (bagian "Tier 2 dan data funding"),
  `docs/BACKTEST.md`, `docs/BINANCE.md`.

### Yang TIDAK dilakukan

- Tidak ada pengujian strategi. Wasserstein dan PBO tidak dijalankan pada data asli; strategi lama tidak
  dijalankan ulang dengan funding. Hitungan tracker tetap 2.640 (19 catatan).
- Strategi carry belum ditulis: butuh dua kaki (futures dan spot) yang belum didukung mesin backtest.
- PBO untuk pengujian lama belum bisa dihitung: arsip hanya menyimpan kurva modal kombinasi terpilih.
- Belum ada tampilan layar untuk Wasserstein, PBO, maupun funding.

### Batasan yang perlu diketahui

- Pembayaran funding di backtest = arah x jumlah unit x harga BUKA candle x tarif. Bursa memakai harga mark;
  selisihnya kecil tetapi tidak nol. Saat jeda antarcandle dipakai harga tutup terakhir.
- Pemeriksaan lubang funding bersifat heuristik (jarak melebihi median). Perubahan jadwal funding bisa memicu
  peringatan palsu atau menyamarkan lubang pendek.
- Unduhan ulang di mesin lain bisa menghasilkan berkas parquet dengan byte berbeda (versi pyarrow) walau isinya
  sama; sidik deret kejadian (`funding_events_sha256`) tetap sama, sidik berkas bisa berbeda. Karena itu berkas
  hasil unduhan ini yang di-commit.

## Volatilitas ML di halaman Execution dan take profit di bursa (30 Des 2026 sore)

Dasar: jawaban pemilik (ae) "lakukan semuanya" (sisa M7: tampilan ML), (t) take profit di bursa "yes", (p)
posisi yatim tidak ditutup otomatis, (s) pemicu stop = harga stop paper apa adanya. Cabang
`feat/execution-ml-tp`, di atas PR funding dan tier 2.

### Yang selesai

- `_4_execution_n_paper_trade/ml_view.py` (hitungan murni): membaca perkiraan volatilitas yang SUDAH tersimpan
  (`forecasts.parquet` dari M5, lalu `result.parquet` dari tab ML) untuk SATU sesi berjalan. Tidak melatih ulang,
  tidak memakai jaringan, menolak tanggal holdout. Status: Tersedia, Perkiraan usang, Belum ada berkas, Berkas
  rusak, Rentang holdout, Awal session tidak ada.
- Kartu "Indikator chart" kini punya dua sub-tab: "Profil harian" (isi lama, tidak diubah) dan "Volatilitas ML"
  (tebakan range, "sudah X% dari tebakan", batas atas gerak 90%, rezim HMM bila tersimpan, berkas dan umurnya,
  saklar "Garis batas gerak (bukan target)", lalu kegunaan, cara baca, batasan). Jumlah kartu tetap 6.
- `session_view.load_view` mengisi `session_ohlc` (OHLC satu hari UTC utuh sebelum dipotong `max_bars`), supaya
  harga buka 08.00 WITA tetap benar walau jendela chart pendek.
- Take profit di bursa (testnet): `place_take_profit` (`TAKE_PROFIT_MARKET`, `closePosition=true`), dipasang
  hanya sesudah order stop dipastikan aktif; pemicu dibulatkan menjauhi harga masuk. Bisa dimatikan dengan
  `--no-exchange-take-profit`. Order stop tidak pernah dibatalkan karena alur take profit gagal.
- Posisi yatim saat `--resume`: tidak ada order yang dikirim; cermin berhenti, file `KILL` ditulis, layar
  menulis langkah manualnya (tutup sendiri di Binance Demo Trading, hapus `KILL`, `--resume --adopt-position`).
- Pemicu stop di bursa memakai harga stop akun paper apa adanya (sudah begitu; kini tertulis sebagai keputusan).

### Uji browser (sandbox, sesi `demo` dengan candle buatan)

- Enam kartu: Sesi & koneksi, Akun & posisi, Risiko & tombol darurat, Setting chart, Indikator chart, Order flow.
- Data asli: `result.parquet` terakhir berisi tebakan untuk sesi 27 Des 2026, jadi status "Perkiraan usang",
  semua angka "-", dan saklar garis yang dinyalakan tidak menggambar apa pun. Garis Masuk dan Stop serta Volume
  Profile dan TPO tetap tampil.
- Jalur "Tersedia" diuji dengan satu berkas `forecasts.parquet` BUATAN (tebakan 4%, batas 5,8%) yang dihapus
  sesudah uji: tebakan 4,00% (3.293,79), "sudah 87% dari tebakan (3,48% / 2.865,71)", batas 77.568,85 sampai
  87.120,86, cocok dengan hitungan tangan dari harga buka sesi 82.344,86. Garis batas atas muncul dengan label
  "Batas atas gerak ML (bukan target)"; garis posisi tidak terganggu.
- Temuan: garis batas tidak memperlebar skala harga, jadi batas yang berada di luar rentang tampil tidak
  terlihat sampai chart digeser (dicatat di `docs/LIVE_UI.md`).

### Yang TIDAK dilakukan dan batasan

- Tidak ada sesi testnet yang dijalankan dan tidak ada order yang dikirim ke Binance dari sandbox; alur take
  profit hanya diuji dengan bursa tiruan. Urutan status nyata Binance saat pasangan order `closePosition`
  dibatalkan belum terverifikasi.
- Tidak ada pengujian strategi; hitungan tracker tetap 2.640 (19 catatan). Holdout tidak dibuka.
- Perkiraan volatilitas tidak diperbarui otomatis; berkas harus dibuat ulang dari tab ML atau skrip M5.
- Batas conformal tidak dipakai (gagal lulus penilaian M5).

## Skor turun, arsip grid + PBO, funding historis, meta-labeling rancangan kedua (30 Des 2026 malam)

Cabang `feat/research-round2`, di atas PR #36. Rincian hasil: `docs/METHOD_LIBRARY.md` bagian "Hasil uji 30 Des
2026 malam". Pra-registrasi: `research/preregistration/2026-12-30-b.md`.

### Jawaban pemilik (30 Des 2026, 18.09 WITA)

| Butir | Pertanyaan | Jawaban pemilik | Dikerjakan di |
| --- | --- | --- | --- |
| 1 (o) | Bursa menolak order | "tutup penolakan dan dicatat" | PR testnet (sesudah PR ini) |
| 2 (r) | Stop bursa aktif sebagai bawaan | "benar" | tidak ada perubahan kode |
| 3 (am) | Penutupan otomatis saat sesi berjalan | "harus ada order, jadi meskipun terlewati harus close" | PR testnet |
| 4 (ah) | Meta-labeling dihentikan atau rancangan baru | "coba rancangan baru" | PR ini (T000022, T000023) |
| 5 (ai) | Peringkat: peringatan atau skor turun | "skornya turun" | PR ini |
| 6 (aj) | `tsmom` dan `donchian_breakout` diulang dengan funding | "funding historis" | PR ini (T000020, T000021) |
| 7 (ak) | Return semua kombinasi grid diarsipkan | "iya" | PR ini |
| 8 (al) | Wasserstein diberi tampilan | "hanya di ML karna itu penelitian blm masuk ke real trade" | PR tampilan (sesudah PR ini) |
| 9 (ag) | Portofolio sekarang atau menunggu | "kerjakan tapi kosongkan dulu" | PR tampilan |

### Yang selesai

- Skor komposit walk-forward dikali bagian jendela uji yang berdagang (`strategy_view.fold_coverage`).
  `meta_tsmom` turun dari 47,8 ke 9,1 (4 dari 21 jendela). Rincian skor di Detail menulis pengalinya.
- Walk-forward menyimpan return harian SEMUA kombinasi grid di tiap jendela uji (`grid_returns.parquet` di arsip,
  dengan SHA-256) dan mencatat PBO di tracker (`pbo`, `n_grid_runs`). Hasil yang dilaporkan tidak berubah dan
  hitungan pengujian tetap 1 per perintah. Ditolak saat holdout dibuka. `--rearchive` membangun ulang dan
  mencocokkan PBO. Baris PBO tampil di laporan CLI dan di Detail (bagian Signifikansi).
- Meta-labeling rancangan kedua: `meta_impas_tsmom` dan `meta_impas_donchian` (ambang titik impas dari hasil
  latih dalam satuan R). Rancangan pertama tidak diubah.
- Empat pengujian dijalankan satu kali masing-masing (tabel di bawah). Semuanya BELUM LAYAK.
- Katalog metode (`tsmom`, `meta_labeling`, `pbo`, `carry_basis`) dan `docs/METHOD_LIBRARY.md` diperbarui.

Cara baca: satu baris = satu pengujian; biaya dalam USDT termasuk funding; p terkoreksi = p dikali jumlah
pengujian keluarga `setup 1 jam` saat itu.

| Catatan | Strategi | Keluarga (jumlah) | Trade | Biaya | Hasil bersih | p | p terkoreksi | PBO | Jendela berdagang |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T000020 | `tsmom` + funding | setup 1 jam (10) | 680 | 2.763,53 | +17,94% | 0,2112 | 1,0 | 0,63 | 21 dari 21 |
| T000021 | `donchian_breakout` + funding | setup 1 jam (11) | 670 | 2.254,32 | −24,80% | 0,9115 | 1,0 | 0,14 | 21 dari 21 |
| T000022 | `meta_impas_tsmom` | setup 1 jam (12) | 531 | 2.119,57 | +24,23% | 0,1457 | 1,0 | 0,64 | 21 dari 21 |
| T000023 | `meta_impas_donchian` | setup 1 jam (13) | 631 | 2.647,37 | −6,62% | 0,5926 | 1,0 | 0,67 | 21 dari 21 |

### Arti hasilnya

- Funding historis menurunkan `tsmom` dari +21,78% ke +17,94% (funding 357,83 USDT) dan tidak mengubah putusan.
- Rancangan kedua tidak lagi membuat strategi berhenti berdagang, tetapi tidak terbukti menambah keunggulan:
  selisih return harian `meta_impas_tsmom` terhadap `tsmom` t = 0,26; `meta_impas_donchian` terhadap
  `donchian_breakout` t = 1,53 dan tetap rugi. PBO 0,63 sampai 0,67 berarti pemilihan parameter di jendela latih
  tidak lebih baik dari menebak.
- Peringkat sekarang: `tsmom` 23,4; `meta_impas_tsmom` 22,5; `random_entry` 14,0; `meta_tsmom` 9,1; sisanya 0.
  Peringkat bukan bukti: tidak ada yang lolos checklist.
- Perkiraan saya yang salah: `meta_impas_donchian` saya duga banyak jendela kosong; ternyata semua berdagang.

### Catatan kejujuran dan batasan

- Keempat catatan `git_dirty = false`; tiap hasil di-commit sebelum perintah berikutnya dijalankan.
- Catatan lama T000006 dan T000016 dibuat sebelum aturan ukuran order bursa ikut dicatat, jadi banding
  "dengan dan tanpa funding" tidak sepenuhnya setara (jumlah trade Donchian 637 dan 670).
- Label meta-labeling tidak memuat funding. Ambang titik impas memakai rata-rata semua sinyal latih, bukan
  taksiran per sinyal.
- PBO dari 6 kombinasi dan 8 blok (70 pembagian) kasar; ia diagnostik, bukan syarat checklist.
- Hitungan sinyal diterima dan ditolak serta uji selisih harian adalah diagnostik dari arsip yang sudah ada,
  bukan pengujian baru.

## Portofolio (kosong) dan Kemiripan profil di tab ML (30 Des 2026 malam)

Cabang `feat/portfolio-profile-ui`, di atas PR #37. Menjawab butir 8 dan 9 dari jawaban pemilik 18.09 WITA:
Wasserstein "hanya di ML karena itu penelitian, belum masuk ke real trade", dan portofolio "kerjakan tapi
kosongkan dulu".

### Yang selesai

- **Sub-tab Portofolio** (Strategy, sesudah Metode). Logika murni di
  `_3_backtest_n_optimizing/portfolio.py` (bobot sama rata, HRP, varians minimum long-only) dan
  `portfolio_view.py` (memilih kandidat dan menyusun tampilan); UI di `_quant_core_visual/_2_strategy`.
  Kandidat hanya strategi yang hasil historis TERBARUNYA berputusan LAYAK dan punya arsip yang sah. Butuh
  minimal 2 kandidat dan 32 tanggal bersama: bobot dihitung dari 30 hari bersama pertama, kurva gabungan
  (indeks 100) hanya dari hari sesudahnya, sehingga bobot tidak melihat masa yang dinilainya. Dokumen:
  `docs/PORTFOLIO.md`.
- **Keadaan sekarang: kosong.** Tidak ada strategi LAYAK, jadi tidak ada bobot, kurva, atau angka gabungan
  yang dihitung. Halaman menampilkan tabel "Strategi yang belum ikut" dengan syarat checklist yang gagal untuk
  tiap strategi. Ini bukan cacat; halaman baru terisi bila ada dua strategi lolos checklist.
- **Halaman Kemiripan profil** (Research, tab Machine Learning, halaman ketiga). Membandingkan BENTUK Volume
  Profile tiap sesi harian (08.00 sampai 08.00 WITA) memakai jarak Wasserstein-1 setelah harga dipetakan ke
  0% (Low) sampai 100% (High) dan volume dijumlah menjadi 1. Skor "tidak biasa" dibandingkan dengan sesi lampau
  yang bernama hari sama (normalisasi nama hari) dan dengan semua hari. Semua hitungan kausal: sesi hanya
  dibandingkan dengan sesi yang selesai sebelumnya. Hitungan berat disimpan ke parquet oleh
  `scripts/build_profile_similarity.py` (2.312 sesi, 1 Jan 2020 sampai 30 Apr 2026, 50 bin); halaman hanya
  membaca. Dokumen: `docs/PROFILE_SIMILARITY.md`.
- **Katalog metode**: `hrp_markowitz` menjadi TERSEDIA (dengan keterangan KOSONG), `wasserstein_profile`
  menunjuk ke halaman ML dan tetap "BELUM dinilai sebagai sinyal". Hitungan katalog: tersedia 12, rencana 1,
  butuh data 1, blocked 3.

### Uji browser (sandbox)

- Portofolio: pesan "Belum ada strategi berputusan LAYAK", tujuh baris alasan, tanpa angka gabungan.
- Detail: baris "PBO" tampil di bagian Signifikansi dengan cara bacanya (contoh `donchian_breakout`: 0,14
  dari 70 pembagian). Daftar: urutan dan skor sesuai catatan (tsmom 23,4; meta_impas_tsmom 22,5).
- Kemiripan profil: kartu ringkasan, grafik bentuk profil, tabel sesi paling mirip dengan panduan baca di
  atasnya, grafik riwayat, dan kartu Apa ini, Kegunaan, Cara baca, Batasan. Kedua grafik tidak membesar oleh
  roda mouse. Persentase memakai satu warna dengan opacity.
- Cacat yang ditemukan dan diperbaiki: isian "Jumlah sesi mirip (k)" menerima 8 tetapi tabel tetap 5 baris
  karena arsip hanya menyimpan 5. Sekarang panel menulis berapa yang disimpan arsip dan perintah untuk
  membangun ulang bila ingin lebih.

### Yang TIDAK dilakukan dan batasan

- Tidak ada pengujian strategi; hitungan tetap 2.644. Holdout tidak dibuka; skrip pembangun menolak tanggal
  holdout.
- Kemiripan profil adalah alat deskriptif. Ia belum pernah diuji sebagai sinyal dan tidak dipakai mesin live,
  backtest, atau risk. Memakainya sebagai sinyal berarti hipotesis baru yang harus dicatat di tracker.
- Portofolio belum pernah dijalankan pada strategi nyata, karena belum ada yang LAYAK. Yang diuji hanya
  logikanya dengan data buatan di tes.
- Tidak ada tes render DOM untuk halaman Kemiripan profil; yang diuji adalah logika murni dan pemilihan data.

## Testnet: penolakan ditutup dan dicatat, harga terlewati tetap ditutup (30 Des 2026 malam)

Cabang `feat/testnet-reject-close`, di atas PR #38. Menjawab butir 1 dan 3 dari jawaban pemilik 18.09 WITA:
"tutup penolakan dan dicatat" dan "harus ada order, jadi meskipun terlewati harus close". Hanya menyangkut
`--mode testnet` (uang simulasi). **Belum pernah dijalankan ke Binance**; semua diuji dengan bursa tiruan.

### Yang selesai

- Pilihan CLI `--on-reject {close,halt}` (hanya `--mode testnet`). Bawaan `close`. `halt` = perilaku lama:
  berhenti dan membiarkan posisi bursa untuk pemilik.
- Mode `close`: saat ada masalah yang meninggalkan posisi bursa tanpa pelindung pasti, kejadiannya dicatat di
  `orders.jsonl` (`flatten`), lalu posisi bursa ditutup dengan order MARKET `reduceOnly` sebesar posisi yang
  baru dicek (nomor `nq-<sid>-<waktu>-f<n>`). Paling banyak satu order per pengecekan, dicoba lagi tiap
  pengecekan sampai posisi nol (`flatten_try`). Order stop dan take profit baru dibatalkan SETELAH posisi nol
  (`flat`), lalu cermin berhenti. Order `reduceOnly` tidak bisa membuka atau membalik posisi.
- Harga take profit sudah terlewati saat dipasang (`tp_crossed`, kode -2021 atau -4142): dulu hanya peringatan.
  Sekarang, pada mode `close`, posisi ditutup saat itu juga lewat satu order MARKET `reduceOnly` (`tp_close`,
  nomor berakhiran `-p`); order stop dibatalkan setelah posisi nol dan cermin jalan terus, sama seperti jalur
  `stop_close` untuk harga stop yang terlewati. Bila order penutup itu gagal, penutupan berulang di atas
  mengambil alih.

| Kejadian saat sesi berjalan | `close` (bawaan) |
| --- | --- |
| Order masuk ditolak, tidak diketahui, atau tidak terisi | Dicatat, berhenti; posisi bursa (bila ada) ditutup |
| Order keluar ditolak, tidak diketahui, atau terisi sebagian | Dicatat, posisi ditutup `reduceOnly`, berhenti |
| Order stop ditolak, tidak diketahui, hilang, atau berbeda | Dicatat, posisi ditutup, berhenti |
| Harga stop terlewati | Posisi ditutup sekarang (`stop_close`), cermin jalan terus |
| Harga take profit terlewati | Posisi ditutup sekarang (`tp_close`), cermin jalan terus |
| Stop atau take profit terpicu, selesai dengan sisa posisi | Sisa ditutup, berhenti |
| Stop atau take profit terpicu tetapi belum selesai | Berhenti dan menunggu (bursa sedang menutup) |
| Masalah pemasangan take profit selain "terlewati" | Peringatan atau berhenti; stop tetap melindungi |
| Posisi bursa berbeda dari catatan, atau ada order pihak lain | Berhenti, TIDAK ditutup otomatis |
| Posisi yatim saat mulai atau `--resume` | Berhenti, TIDAK ditutup otomatis |

Tabel lengkap dua mode ada di `docs/TESTNET.md`.

### Yang belum pasti (hanya bisa dijawab oleh Binance Demo Trading)

- Apakah order MARKET `reduceOnly` ditolak (-2022) selama `STOP_MARKET closePosition` masih terpasang. Kode
  sekarang tidak membatalkan stop sebelum posisi nol; bila bursa menolak karena itu, penutupan tidak akan
  berhasil dan cermin hanya berhenti sambil terus mencoba. Lihat pertanyaan (aq).
- Kode galat yang dipakai bursa untuk "harga sudah terlewati" pada order take profit. Bila bukan -2021 atau
  -4142, `tp_close` tidak berjalan dan yang muncul hanya peringatan `tp_rejected`.
- Kode galat `reduceOnly` saat posisi sudah nol, dan perilaku pencarian order di Demo Trading.
- Dari sandbox ini `demo-fapi.binance.com` menjawab HTTP 451 (lokasi dibatasi), jadi uji ke bursa hanya bisa
  dilakukan di mesin pemilik (panduan `docs/TESTNET.md`).

### Yang TIDAK dilakukan

- Tidak ada order ke bursa, tidak ada API key, tidak ada sesi testnet. Tidak ada mode uang sungguhan.
- Tidak ada pengujian strategi; hitungan tetap 2.644. Holdout tidak dibuka.

## Tindak lanjut jawaban pemilik 19.21 WITA (30 Des 2026 malam)

Cabang `feat/testnet-close-followup`, di atas PR #39.

### Jawaban pemilik (30 Des 2026, 19.21 WITA)

| Pertanyaan | Jawaban pemilik | Yang dikerjakan |
| --- | --- | --- |
| (ao) Meta-labeling berhenti atau rancangan ketiga | "oke setuju" (berhenti) | Dicatat di katalog dan di Keputusan; tidak ada pengujian baru |
| Testnet dijalankan di mana | "aku jalankan di mac" | Tidak ada perubahan kode; host testnet lama tidak ditambahkan |
| (aq) Stop dibatalkan sebelum order penutup bila ditolak -2022 | "boleh" | Dikerjakan di PR ini |
| (ar), (at) Posisi yatim, posisi berbeda dari catatan, order pihak lain | "berhenti saja" | Tidak ada perubahan (perilaku sekarang) |
| (as) Stop atau take profit terpicu tetapi belum selesai | "langsung tutup kalau sudah terpicu" | Dikerjakan di PR ini |
| (ap) Arsip kemiripan profil dinaikkan ke 20 | "oke" | Arsip dibangun ulang dengan `--k 20` |

### Yang selesai

- **-2022 dan order stop.** Bila bursa menolak order penutup `reduceOnly` dengan -2022: take profit dibatalkan
  dulu; bila masih -2022 atau take profit tidak ada, order stop dibatalkan TEPAT sebelum order penutup
  berikutnya. Order `tp_close`, `stop_close`, atau keluar yang ditolak -2022 langsung membawa tanda itu, jadi
  penutupan pertama sudah membatalkan order yang menghalangi. Penolakan dengan kode lain tidak pernah membuat
  stop dibatalkan sebelum posisi nol. Tiap pembatalan dicatat di `flatten_try`.
- **Terpicu tetapi belum selesai.** Order stop atau take profit yang sudah terpicu tetapi belum berstatus
  selesai setelah ditanya ulang (bawaan 5 kali berjarak 0,5 detik): pada `--on-reject close`, sisa posisi
  bursa langsung ditutup `reduceOnly`. Bila bursa sudah menutupnya sendiri, tidak ada order yang dikirim.
  `--on-reject halt` tetap menunggu seperti dulu.
- **Arsip kemiripan profil k = 20.** `sessions.parquet` dibangun ulang (331 KiB menjadi 777 KiB). Diperiksa:
  kolom jarak dan persentil identik dengan arsip lama, lima sesi teratas tiap sesi tidak berubah, dan
  `profiles.parquet` sama byte demi byte. 2.292 dari 2.312 sesi punya 20 sesi mirip; 20 sesi pertama punya
  lebih sedikit karena riwayatnya belum cukup.
- **Meta-labeling dihentikan.** Katalog metode mencatat keputusan itu. Tidak ada rancangan ketiga pada data
  sampai 30 Apr 2026.

### Yang TIDAK dilakukan dan batasan

- Semua perubahan testnet hanya diuji dengan bursa tiruan (9 tes baru). Belum pernah dijalankan ke Binance.
- Membatalkan stop sebelum order penutup berarti: bila order penutup itu gagal lagi, posisi tanpa stop sampai
  percobaan berikutnya (pengecekan berikutnya) berhasil. Ini akibat langsung dari keputusan (aq).
- Belum pasti: apakah bursa menerima order `reduceOnly` saat order stop sedang dieksekusi. Bila ditolak,
  penutupan dicoba lagi di tiap pengecekan.
- Tidak ada pengujian strategi; hitungan tetap 2.644. Holdout tidak dibuka; skrip pembangun arsip menolak
  tanggal holdout.

## Risk: kotak keterangan gelap, kartu Kesimpulan, tata letak; sesi testnet pertama (30 Des 2026 malam)

Cabang `feat/risk-conclusion`, di atas `main` @ `e86eadc`.

### Permintaan pemilik (30 Des 2026, 21.23 dan 21.24 WITA)

- Kotak keterangan chart Monte Carlo berlatar putih dan tidak terbaca: diperbaiki.
- Fitur kesimpulan di tab Risk, berupa penjelasan singkat yang menyesuaikan hasil simulasi.
- Pengaturan simulasi tidak bersebelahan dengan chart: pengaturan di atas, chart di bawahnya.

### Yang selesai

- **Kotak keterangan.** Penyebab: latar chart bening dan `hovermode="x unified"`, sehingga Plotly memakai kotak
  putih dengan teks terang. `_risk_charts._style` kini menetapkan `hoverlabel` gelap (`rgba(18,22,32,0.96)`)
  dengan teks `#f6f8fc`. Berlaku untuk tiga chart yang memakai latar bening: sebaran Monte Carlo, kurva modal di
  Detail, dan indeks Portofolio. Chart lain berlatar pekat dan tidak terkena masalah ini.
- **Kartu Kesimpulan.** `monte_carlo.conclusion` menyusun satu kalimat inti dan lima baris (Hasil akhir, Drawdown
  terdalam, Rugi beruntun, Urutan asli, Catatan) dari ringkasan simulasi dengan aturan tetap. Aturan dan
  batasannya ada di `docs/STRATEGY_UI.md`. Kalimat inti selalu memuat status kelayakan strategi.
- **Tata letak.** Urutan kartu: Pengaturan simulasi (selebar halaman, satu baris isian), Sebaran kurva modal,
  Kesimpulan, Ringkasan, Kegunaan. Lima kartu.
- **Tes.** 16 tes baru: aturan kalimat inti di tiap ambang, ambang persentil urutan asli, batas tidak tercatat,
  trade kurang dari 30, iid dan blok, kesesuaian angka dengan tabel, kotak keterangan gelap di tiap chart, state
  terisi dan dikosongkan.

### Uji browser (sandbox)

`donchian_breakout`, metode blok 9 trade, 1.000 jalur, seed 0. Urutan kartu sesuai permintaan. Kotak keterangan
gelap dan terbaca di chart Monte Carlo dan di kurva modal sub-tab Detail. Kartu Kesimpulan menulis: hampir semua
jalur berakhir rugi (P95 -0,90%), nilai tengah -25,10%, 95,6% jalur rugi atau impas, batas kill switch 10,0%
tercapai di 99,6% jalur, batas rugi beruntun 3 trade tercapai di 100,0% jalur, drawdown urutan asli 26,35%
(persentil 32). Angka itu sama dengan tabel Ringkasan di bawahnya.

### Sesi testnet pertama `tn1` (dijalankan pemilik di Mac)

- Percobaan pertama ditolak: HTTP 401, kode -2015. Penyebabnya kunci, bukan kode: kunci yang dipakai tidak
  dikenali Binance Demo Trading. Dicek dari sandbox ke host testnet lama dengan kunci palsu: kunci 64 huruf yang
  tidak terdaftar menghasilkan -2015, kunci cacat atau tanpa header menghasilkan -2014.
- Pemilik membuat kunci Demo Trading baru. Uji saldo dengan curl diterima (5.000 USDT, 5.000 USDC, 0,01 BTC).
- Sesi `tn1` berjalan sejak sekitar 20.16 WITA: `donchian_breakout` 15 menit, `--max-minutes 120`, akun siap
  dengan posisi 0, order terbuka 0, order stop terbuka 0. Bursa demo melaporkan step 0,0001 BTC.
- Tracker mencatat T000024 (jenis `paper`, pasar `futures_testnet`, sesi `tn1`). Pemilik meng-commit dan
  mendorongnya langsung ke `main` (`e86eadc`).
- Hasil sesi (`orders.jsonl` lengkap dan ringkasan layar) belum diterima saat bagian ini ditulis.

### Yang TIDAK dilakukan dan batasan

- Kartu Kesimpulan bukan rekomendasi dan bukan bukti untung; ambangnya ambang pembacaan, bukan hasil uji.
- Monte Carlo bukan pengujian strategi. PR ini tidak menjalankan backtest dan tidak menulis tracker.
- Hal yang belum pasti dari bursa demo belum terjawab: apakah step 0,0001 diterima untuk order, kode -2022 saat
  stop terpasang, kode saat harga take profit terlewati, dan status order terpicu. Menunggu `orders.jsonl`.
- Holdout tidak dibuka.

## Hasil sesi testnet `tn1`: tidak ada sinyal, tidak ada order (30 Des 2026 malam)

Cabang `docs/tn1-result`, hanya dokumen. PR #41 sudah di-merge pemilik.

### Hasil yang dikirim pemilik (30 Des 2026, 22.20 WITA)

Sesi berhenti sendiri karena `--max-minutes 120` tercapai (sekitar 20.16 sampai 22.16 WITA).

| Butir | Angka |
| --- | --- |
| Candle strategi diproses | 8 (15 menit), pemanasan 300 |
| Trade tertutup | 0 |
| Biaya | 0 USDT |
| Hasil bersih | 0 USDT; ekuitas paper tetap 10.000 |
| Order testnet | 0 dikirim, 0 terisi, 0 ditolak, 0 tidak diketahui nasibnya |
| Order stop dan take profit bursa | 0 dipasang |
| Posisi saat berhenti | catatan sesi 0, menurut bursa 0 |

### Yang terbukti dan yang belum

- Terbukti terhadap Binance Demo Trading: kunci diterima, pemeriksaan akun saat mulai, aturan simbol dari
  bursa (step 0,0001), stream candle berjalan dua jam tanpa putus yang menghentikan sesi, dan pencocokan posisi
  saat berhenti.
- BELUM terbukti: semua hal yang menyangkut order. Tidak satu pun order dikirim, jadi step 0,0001, kode -2022,
  kode harga take profit terlewati, dan status order terpicu masih belum terjawab.
- Hasil 0 trade bukan bukti apa pun tentang strategi: tidak ada sinyal dalam 8 candle.

### Seberapa sering sinyal muncul (deskriptif, bukan pengujian)

Dihitung dari candle 15 menit futures 1 Mei 2025 sampai 30 Apr 2026 (35.040 candle; holdout tidak disentuh):
candle yang tutup di luar channel 20 candle sebelumnya, tanpa untung rugi dan tanpa aturan risiko.

| Lama sesi | Bagian jendela tanpa satu pun sinyal |
| --- | --- |
| 2 jam | 54,3% |
| 4 jam | 29,1% |
| 8 jam | 6,9% |
| 12 jam | 1,5% |

Rata-rata 9,3 candle bersinyal per hari. Jadi sesi 2 jam lebih sering kosong daripada tidak; sesi 8 jam atau
lebih hampir selalu mendapat sinyal. Sinyal belum tentu menjadi order: aturan risiko masih bisa menolaknya.

Pemilik bertanya (22.25 WITA) apakah timeframe 5 menit membuat sinyal lebih cepat muncul. Hitungan yang sama
pada candle 5 menit (105.120 candle, rentang yang sama):

| Ukuran | 5 menit | 15 menit |
| --- | --- | --- |
| Candle bersinyal per hari | 31,0 | 9,3 |
| Jendela 1 jam tanpa sinyal | 36,2% | 72,2% |
| Jendela 2 jam tanpa sinyal | 11,4% | 54,3% |
| Jendela 4 jam tanpa sinyal | 0,8% | 29,1% |
| Nilai tengah jarak stop (2 x ATR / harga) | 0,28% | 0,54% |
| Sinyal dengan jarak stop di bawah 0,1% (ditolak aturan risiko) | 5,2% | 0,1% |
| Sinyal yang ukurannya dipotong batas leverage 3x | 18,7% | 1,9% |

ATR di sini hitungan perkiraan (perataan Wilder), jadi tiga baris terakhir adalah perkiraan. Timeframe berbeda
berarti sesi baru (`tn2`, +1 pengujian); `tn1` tidak bisa dilanjutkan dengan timeframe lain. Dengan sinyal yang
lebih rapat, batas 3 rugi beruntun dan 10 trade per hari lebih mungkin menghentikan sesi sebelum waktunya.

### Yang TIDAK dilakukan

- Tidak ada perubahan kode. Tidak ada pengujian strategi; hitungan tetap 2.645. Holdout tidak dibuka.
## Execution: kotak posisi, label PnL, dan zoom roda mouse di chart (30 Des 2026 malam)

Cabang `feat/execution-position-box`, di atas `main` @ `c4b1d5f`.

### Permintaan pemilik (30 Des 2026, 23.18 WITA)

- Stop loss dan take profit digambar sebagai area seperti alat posisi TradingView: merah dari harga masuk ke
  stop, hijau dari harga masuk ke take profit.
- PnL posisi terbuka (untung atau rugi) tampil di chart.
- (23.30 WITA) Chart bisa dilebarkan dan disempitkan dengan roda mouse seperti TradingView.
- (23.29 WITA) Area stop dan take profit bisa diseret. BELUM dikerjakan: lihat pertanyaan (av) di bawah.

### Yang selesai

- **Hitungan (calculation).** `session_view._position_box` menghasilkan kunci view baru `position_box`: sisi,
  awal candle masuk, harga masuk, stop, take profit, qty, PnL, dan tiga teks label. PnL = angka belum
  direalisasi akun (ekuitas dikurangi kas, sama dengan kartu Akun); persennya terhadap harga masuk x qty. Teks
  Stop dan Target = hasil bila keluar tepat di harga itu, sebelum biaya keluar. `chart_position` menyiapkan
  kirimannya ke chart.
- **Gambar (visual).** `assets/numora_live_chart.js` mendapat primitive ketiga: area di belakang candle
  (kepekatan 0,16), tiga label berlatar pekat di depan. Label digeser bila menimpa teks keterangan pojok kiri
  atas. Stop dan take profit ikut menentukan rentang sumbu harga. Kotak ikut saklar "Garis posisi".
- Strategi tanpa take profit hanya mendapat area merah. Tidak ada take profit yang dikarang.
- **Zoom roda mouse.** Saklar baru "Zoom roda mouse" di kartu Setting chart (`Wheel_Zoom`, bawaan nyala).
  Menyala: roda mouse di atas chart men-zoom sumbu waktu; di luar chart halaman tetap tergulir. Dimatikan:
  perilaku lama (roda mouse selalu menggulir halaman). Ini mengubah aturan lama "chart tidak menangkap
  scroll" khusus untuk chart live Execution, atas permintaan pemilik; `AGENTS.md` diperbarui. Chart Plotly
  tidak berubah.
- Teks "Cara baca" di halaman Execution dan `docs/LIVE_UI.md` diperbarui.

### Uji browser (sandbox, tiga sesi `demo` dengan candle buatan)

- LONG dengan stop dan take profit: 2 area, 3 label, 3 garis. SHORT dengan take profit: area merah di atas
  garis masuk, hijau di bawahnya, area mulai di candle masuk. SHORT tanpa take profit: 1 area, 2 label.
- Saklar "Garis posisi" dimatikan: kotak, label, dan garis hilang, sumbu harga kembali ke rentang candle.
- Zoom roda mouse menyala: roda di atas chart mengubah lebar candle (8,7 px menjadi 11,6 px lalu 6,2 px) dan
  halaman tidak tergulir; roda di luar chart menggulir halaman dan rentang chart tetap. Dimatikan: roda di
  atas chart menggulir halaman dan rentang chart tetap.
- Dua dari tiga sesi uji memakai `state.json` yang diubah tangan (arah dan take profit) hanya untuk melihat
  tata letak; angka PnL-nya bukan hasil strategi. Folder sesi uji dihapus.

### Pertanyaan terbuka

- (av) Menyeret area stop dan take profit: (1) hanya alat ukur di layar (menggeser level untuk melihat
  untung rugi di harga itu, stop sesi tidak berubah), atau (2) benar-benar mengubah stop dan take profit sesi
  yang berjalan? Pilihan (2) butuh jalur perintah baru dari halaman ke engine (sekarang hanya file KILL),
  di sesi testnet berarti membatalkan dan memasang ulang order stop di Binance Demo Trading, dan membuat hasil
  sesi bukan lagi hasil murni strategi (stop digeser tangan). Belum dikerjakan sampai pemilik memilih.

### Yang TIDAK dilakukan dan batasan

- Menyeret stop dan take profit belum ada (pertanyaan (av)).
- Tidak ada tes otomatis untuk gambar kanvas dan untuk kiriman `Execution_State`; keduanya hanya diuji lewat
  browser. Hitungan dan teks label diuji otomatis.
- Label PnL adalah PnL akun paper sesi, bukan PnL akun Binance Demo Trading.
- Hasil lengkap sesi `tn2` belum dicatat; menunggu ringkasan akhir dan `orders.jsonl` dari pemilik.
  Koreksi 1 Jan 2027: `orders.jsonl` sesi `tn2` sudah dibaca dari Mac pemilik; hasilnya di bagian "Audit gap
  penyelesaian", butir 1. Kalimat di atas dibiarkan sebagai riwayat.
- Tidak ada backtest, tidak ada catatan tracker baru. Holdout tidak dibuka.

## Risk: batang sebaran hasil akhir dan analisis area hijau merah (31 Des 2026 dini hari)

Cabang `feat/monte-carlo-distribution`, di atas `main` @ `fab7295`.

### Permintaan pemilik (31 Des 2026, 00.40 dan 00.42 WITA)

- Di chart Monte Carlo, di ujung kanan ada bar chart yang menunjukkan distribusi (contoh gambar: kurva modal di
  kiri, batang "final value" di kanan).
- Area merah dan hijau ditampilkan dan diberi analisis.

### Yang selesai

- **Hitungan (calculation).** `monte_carlo.distribution` mengelompokkan hasil akhir semua jalur ke batang
  selebar sama. Lebar dibulatkan (1, 2, 2,5, 5 kali pangkat sepuluh) dan batas batang adalah kelipatannya, jadi
  0% selalu batas batang: tiap batang murni hijau (untung) atau merah (rugi atau impas, sama dengan
  `prob_loss_pct`). Rentang gambar persentil 0,5 sampai 99,5; jalur di luar itu dihitung di batang paling ujung
  areanya dan bagiannya dilaporkan. `monte_carlo.sample_paths` mengambil 150 jalur contoh merata menurut hasil
  akhir. `monte_carlo.distribution_rows` menyusun analisis dengan aturan tetap. `risk_view.monte_carlo_view`
  menambah kunci `distribution`, `paths`, `analysis`.
- **Gambar (visual).** `_risk_charts.fan_figure` sekarang dua bagian dengan sumbu tegak bersama: kiri jalur
  contoh, pita, P50, urutan asli; kanan batang sebaran dengan persen di ujung tiap batang. Garis putus-putus di
  0%. Kartu "Sebaran kurva modal" mendapat panduan baca dan blok "Analisis sebaran hasil akhir" (tanda warna
  per area). Chart tetap Plotly tanpa zoom roda mouse.
- Dokumen: `docs/STRATEGY_UI.md` (bagian baru cara baca batang dan tabel isi analisis).

### Uji browser (sandbox)

- `random_entry` (T000017, 687 trade, 1.000 jalur, blok 9, seed 0): 20 batang, 55,3% jalur hijau dan 44,7%
  merah; angka merah sama dengan tabel peluang. Batang sejajar dengan sumbu kurva modal.
- Temuan saat uji: kotak keterangan mode "satu nomor trade" memilih batang yang PANJANGNYA paling dekat dengan
  kursor, bukan batang di bawah kursor. Karena itu batang tidak diberi kotak keterangan; persennya ditulis
  langsung di batang.

### Yang TIDAK dilakukan dan batasan

- Bukan pengujian: tidak ada backtest, tidak ada catatan tracker baru. Holdout tidak dibuka.
- Luas hijau berbanding merah bukan peluang untung ke depan. Semua strategi masih BELUM LAYAK.
- Lebar batang mengikuti rentang hasil akhir; jumlah batang berubah-ubah (sekitar 12 sampai 25) dan tidak bisa
  diatur dari halaman.
- Pekerjaan chart simulasi strategi (indikator gaya TradingView, profil rentang) masih berjalan di cabang
  `feat/strategy-sim-chart`, belum di-push.

## Strategy: sub-tab Simulasi, indikator gaya TradingView, profil rentang (31 Des 2026 dini hari)

Cabang `feat/strategy-sim-chart`, di atas `main` @ `fab7295` dan sudah memuat cabang PR #44 (digabung supaya
`PROGRESS.md` dan `index.py` tidak bentrok). Urutan merge: PR #44 dulu, lalu PR ini.

### Permintaan pemilik (31 Des 2026, 00.25 sampai 00.30 WITA)

- "di strategy aku sama sekali tidak bisa melihat simulasinya dichart, bisakah kamu menambahkan simulasi chartnya?"
- "indikator pada research harusnya ada juga di strategy"
- "seperti trading view, klik indikator > muncul list > lalu aku pilih, terus ada floating setting seperti periode"
- "TPO dan VP bukan cuma indikator tapi bisa dilihat secara dinamis dengan mendrag area seperti layaknya trading view"
- "bisa gambar juga ngga?" (belum dikerjakan, lihat bawah)

### Yang selesai

- **Katalog indikator (calculation).** `_2_strategy/chart_indicators.py`: 17 indikator di 7 kelompok (Strategi,
  Tren, Volatilitas, Momentum, Order flow, Profil, Level). Tiap indikator membawa kegunaan, cara baca, batasan,
  dan batas angka; isian di luar batas ditolak dengan pesan. Rumus tidak ditulis ulang: garis memanggil fungsi
  batch M2, EMA dan VWAP memakai fungsi lama di `features/_examples`.
- **Garis strategi.** `StrategySpec.plots` (baru, opsional): `donchian_breakout` dan `tsmom` mendaftarkan garis
  yang dibandingkan dengan harga tutup; strategi meta-labeling memakai garis strategi dasarnya. Backtest dan
  engine live tidak memanggil `plots`.
- **Profil rentang.** `live_profile.range_profile`: Volume Profile dan TPO untuk rentang bebas lewat
  `Segmented_TPO`. Rentang lebih dari 24 jam = gabungan potongan 24 jam, POC dan value area dihitung dari
  jumlahnya (`Generate_Value_Area`). Paling panjang 31 hari.
- **Penyusun layar.** `_3_backtest_n_optimizing/sim_view.py`: membaca trade ARSIP (`research/runs/`) dan candle
  1 menit dari store, menggabungnya ke timeframe catatan, lalu menyusun kotak trade, penanda masuk dan keluar,
  garis indikator, profil harian, dan profil rentang. Garis strategi walk-forward memakai parameter tiap lipatan.
  Aturan yang sama dengan sub-tab Detail: catatan yang menyentuh holdout tidak tampil; candle di holdout tidak
  dibaca.
- **Layar.** Sub-tab "Simulasi" di halaman Strategy (`_sim_states.py`, `_sim_tab.py`), 4 kartu: chart, trade
  terpilih, tabel trade di layar (panduan baca di atasnya), kegunaan dan batasan. Tombol Indikator membuka
  daftar terkelompok dengan pencarian; panel setting mengambang di chart (isian angka bebas, Terapkan, Bawaan,
  tiga keterangan). Legenda di kiri atas chart: mata, gerigi, silang. Navigasi: trade sebelumnya dan
  berikutnya, nomor trade, tanggal WITA, jumlah candle 50 sampai 2000, klik baris tabel. Saklar "Zoom roda
  mouse" sama dengan Execution.
- **Chart.** `assets/numora_live_chart.js` (dipakai juga Execution) mendapat garis indikator, panel indikator,
  kotak trade arsip, dan alat seret rentang (`setTool`, `takeRange`). Atribusi TradingView tetap.
- Potongan tampilan bersama halaman Strategy dipindah apa adanya dari `index.py` ke `_parts.py`.
- Dokumen: `docs/SIMULATION_CHART.md` (cara pakai, cara baca, dan cara menambah indikator untuk pemula
  Python), `docs/STRATEGY_UI.md`, `AGENTS.md`.

### Tes

- 46 tes baru, tanpa jaringan: `test_chart_indicators.py` (15, termasuk 6 kasus isian salah),
  `test_sim_view.py` (18), `test_strategy_sim.py` (9), tambahan `test_live_profile.py` (4). Satu harapan lama
  (`SUB_TABS`) diperbarui.
- Tanpa look-ahead diperiksa langsung: untuk SETIAP indikator garis di katalog, nilai di candle t tidak berubah
  bila candle sesudah t dibuang. Garis Donchian diperiksa terhadap sinyal: setiap sinyal LONG jatuh di candle
  yang tutup di atas garis masuk LONG, dan garisnya tidak memuat candle itu sendiri.
- Profil rentang satu hari penuh sama persis dengan profil harian; rentang tiga potong sama dengan jumlah
  tiga profilnya.
- Seluruh tes sesudah cabang PR #44 digabung: 3.136 lulus, 1 dilewati, di Python 3.14 (cakupan 91,30%) dan
  Python 3.12. `ruff check`, `ruff format --check`, dan `mypy` (209 berkas) lulus.

### Yang ditemukan dan diperbaiki oleh tes

- Bila test tracker tidak terbaca, pesan sebabnya tertimpa pesan "Belum ada catatan". Sekarang pesan asli
  yang tampil.
- Bila chart gagal disusun (mis. candle tidak ada di store), nomor trade di layar tetap maju padahal chart
  masih trade lama. Sekarang nomor kembali ke trade yang sedang tampil.

### Uji browser (sandbox)

- `meta_impas_donchian` (T000023, 631 trade, 60 menit): chart tampil (300 candle, kotak trade, 4 garis
  strategi, volume, Volume Profile harian 13 profil). Trade #100 lewat isian. RSI dipasang dari daftar, panel
  setting terbuka; periode 0 ditolak, periode 5 diterapkan. Mata menyembunyikan, silang menghapus. Profil
  rentang: seret membuat rentang (gabungan 3 potong 24 jam), seret tepi kanan memperlebar (5 potong). Lebar
  640 piksel tanpa gulir mendatar. Halaman Execution dengan sesi `demo` tetap tampil benar.
- Diulang sesudah cabang PR #44 digabung ke cabang ini: sub-tab Simulasi tampil sama (300 candle, 5 kotak
  trade, 13 profil harian). Profil rentang dibuat dengan menyeret, lalu dipindah dengan menyeret pita di
  dasarnya: rentang 4 sampai 6 Jan pindah ke 7 sampai 9 Jan 2021 dan profilnya dihitung ulang. Tab Risk:
  simulasi 1.000 jalur `donchian_breakout` menampilkan batang sebaran di kanan dan blok "Analisis sebaran
  hasil akhir" (4,4% jalur berakhir untung, 95,6% rugi atau impas; ini bukan pengujian).
- Yang tidak diuji di browser: layar sentuh, dan menyeret rentang melewati tepi data yang dimuat.

### Yang TIDAK dilakukan dan batasan

- **Bukan pengujian.** Tidak ada strategi yang dijalankan, tidak ada catatan tracker baru. Hitungan tetap
  2.646. Holdout tidak dibuka. Semua strategi masih BELUM LAYAK; chart ini tidak mengubah itu.
- **Alat gambar (garis, kotak, teks) belum ada.** Bisa dibuat, dijadwalkan sesudah PR ini.
- **Stop dan take profit yang bisa diseret belum ada.** Menunggu jawaban pertanyaan (av).
- **Footprint tidak ada di Simulasi**: aggTrades hanya tersimpan beberapa hari. Footprint tetap fitur penuh di
  Research dan Execution.
- TPO, Volume Profile, Aggression, dan Footprint sebagai MASUKAN sinyal strategi belum ada; itu pekerjaan
  riset (pengujian baru, perlu pra-registrasi), bukan tampilan.
- Pilihan indikator tidak disimpan: hilang saat halaman dimuat ulang. Belum ada "setting bernama" untuk chart ini.

## Live engine: order dikirim saat candle mulai (31 Des 2026 pagi)

Cabang `fix/order-at-open`. Jawaban pemilik 06.08 WITA: "perbaiki sekarang" untuk order bursa yang telat
sekitar satu menit (terukur 61 detik di sesi `tn2`).

### Sebab

Engine mengeksekusi keputusan di harga BUKA candle dasar berikutnya, tetapi baru dipanggil saat candle itu
TUTUP. Akun paper tidak terpengaruh (harga bukanya sama saja), tetapi order ke bursa baru berangkat satu
candle dasar kemudian, di harga yang sudah bergeser.

### Perbaikan

- `stream.py`: `KlineStream.updates()` mengabarkan dua hal: candle tutup (`UPDATE_CLOSED`, sama dengan isi
  `bars()`), dan candle baru mulai (`UPDATE_OPENED`), sekali per candle, begitu pesan pertamanya datang.
  `bars()` tidak berubah isinya.
- `engine.py`: `LiveEngine.on_open(open_time, open_price)` mengerjakan langkah 1 (eksekusi keputusan yang
  menunggu) saat candle mulai. `on_bar` untuk candle yang sama lalu hanya mengerjakan stop, take profit,
  ekuitas, dan sinyal. Replay dan parity tidak memanggil `on_open`; jalurnya tidak berubah.
- `cli.py`: putaran sesi memanggil `on_open` untuk kabar awal candle, menyimpan keadaan, lalu meneruskan
  order ke cermin testnet.
- `journal.py`: `restore` menerima trade yang ditutup `on_open` (waktu keluarnya tepat di awal candle
  berikutnya) hanya bila `state.json` sudah mencatat awal candle itu.

### Tanpa look-ahead

Dari candle yang belum tutup hanya `open_time` dan `open` yang dibaca. Harga buka sudah pasti saat candle
mulai. High, low, close, dan volume candle berjalan tidak pernah sampai ke engine. Sumber: dokumentasi resmi
Binance USD-M Futures, Kline/Candlestick Streams (dicek 31 Des 2026): pembaruan candle berjalan dikirim tiap
250 milidetik bila ada, dengan `o` = harga buka dan `x` = candle sudah tutup atau belum.

### Tes

- 36 tes baru di `test_order_at_open.py`, tanpa jaringan.
- Paritas: 10 skenario acak yang sama dengan tes paritas lama dijalankan dengan `on_open`; trade, kurva
  ekuitas, dan keadaan engine sama persis dengan backtest dan dengan jalur tanpa `on_open`.
- Sesi testnet dari ujung ke ujung dengan bursa tiruan: saat order masuk berangkat, pesan terakhir dari
  stream adalah AWAL candle masuk. Tanpa kabar awal candle (pembanding), pesan terakhirnya TUTUP candle itu.
  Trade akun paper dan jurnalnya sama di kedua cara.
- Mati di antara `on_open` dan `on_bar` lalu `--resume`: tidak masuk dua kali, trade tidak hilang, baris
  trade yatim dibuang.

### Batasan

- **Belum diukur di Demo Trading.** Sandbox tidak bisa menjangkau Binance (HTTP 451). Selisih waktu yang
  sebenarnya baru diketahui dari sesi testnet berikutnya di Mac pemilik (bandingkan `time` baris `intent`
  di `orders.jsonl` dengan `event_time`).
- Keluar karena stop atau take profit di akun PAPER tetap dinilai saat candle tutup. Di bursa, order stop
  dan take profit terpicu sendiri.
- Bila harga buka di pesan pertama berbeda dari harga buka candle tutupnya (tidak diharapkan), jurnal
  mencatat `open_mismatch`; harga yang dipakai tidak dikoreksi.
- Bukan pengujian strategi: hitungan pengujian tetap 2.646. Holdout tidak dibuka. Tidak ada order sungguhan.

## Kit skrip indikator gaya Pine (31 Des 2026 pagi)

Cabang `feat/indicator-kit`, ditumpuk di atas `fix/order-at-open` (PR #46). Permintaan pemilik 06.23 sampai 06.25
WITA: manual membuat indikator seperti Pine Script v6 di `batch.py`, pembantu `barstate`, `timeframe.change`,
manual dan pembantu gambar (plot, box, line, fill dua plot, polyline, label), dan pembantu lain yang diperlukan.

### Yang selesai

- Paket baru `_1_data_n_research/features/kit/` (murni, tanpa Reflex dan Plotly):
  - `ta` (22 fungsi): `sma, ema, rma, wma, stdev, highest, lowest, atr, tr, rsi, roc, change, cum, crossover,
    crossunder, cross, barssince, valuewhen, pivothigh, pivotlow, na, nz`. `ta.rsi`, `ta.atr`, dan `ta.stdev(...,
    biased=False)` memakai rumus yang SAMA dengan `incremental/batch.py` (inti angkanya dipindah ke
    `kit/_numeric.py` dan `batch.py` mengimpornya; hasil `batch.*` tidak berubah, tes paritas lama tetap lulus).
  - `timeframe` (10): `change, period_id, htf, in_minutes, of, time, time_close, hour, minute, dayofweek`. Menerima
    menit bebas (15, 45, 240) atau `"D"`, `"W"`, `"M"`. Hari mulai 08.00 WITA; jam dan nama hari dalam WITA.
  - `barstate` (7): `isfirst, islast, isconfirmed, isrealtime, ishistory, isnew, islastconfirmedhistory`.
  - `color` (warna bernama, `color.new(warna, transparansi)`, `color.rgb`, `color.where(kondisi, ya, tidak)`).
  - `inputs.int/float/bool`: isian di panel setting, dengan batas dan keterangan.
  - `@indicator(...)` dan objek skrip `s`: data (`s.open/high/low/close/volume/time/bar_index/inputs`) dan sembilan
    perintah gambar `s.plot, s.hline, s.fill, s.bgcolor, s.plotshape, s.box, s.line, s.label, s.polyline`.
    Gaya ditulis sebagai kata biasa (`style="stepline"`); kata yang salah ditolak dengan pesan yang menyebut
    pilihan yang sah.
  - `examples.py`: lima skrip contoh (kotak hari, kanal dan tanda potong, zigzag pivot, MACD, RSI berpita).
  - `manual.py`: membangkitkan `docs/INDICATOR_MANUAL.md` (1.911 baris, 56 entri) dari docstring. Tiap entri
    berisi kegunaan, isian, keluaran, contoh yang bisa dijalankan, catatan, dan padanan Pine-nya.
- `incremental/batch.py`: docstring berisi manual ringkas; `barstate, color, indicator, inputs, ta, timeframe`
  sudah diimpor di sana; ada bagian "INDIKATOR BUATANMU" tempat pemilik menulis skrip. Skrip juga boleh ditaruh
  di berkas baru di `features/custom/` (dimuat otomatis; berkas yang rusak hanya dicatat sebagai peringatan).
- Chart Simulasi: skrip masuk daftar Indikator di kelompok baru "Skrip" (`chart_indicators.sync_scripts`), isiannya
  tampil di panel setting yang sama, dan `sim_view.build` mengirim plot (gaya garis, tangga, batang, area, titik;
  warna per candle) serta gambar (`payload["drawings"]`). `assets/numora_live_chart.js` menggambarnya. Skrip yang
  gagal tidak mematikan chart: baris indikatornya menulis sebabnya.
- Bug lama yang ketemu saat cek browser dan diperbaiki: dengan dua panel bawah (mis. ATR + RSI), panel pertama
  menyusut menjadi sekitar 26 piksel karena `setHeight` dipanggil berurutan. Sekarang tinggi diatur dengan
  perbandingan (`setStretchFactor`); dua panel bawah masing-masing 109 dan 110 piksel. Halaman Execution dicek
  ulang: tiga panel 312, 88, 88 piksel, tampil seperti sebelumnya.

### Yang dicek

- Tes baru: 80 di `tests/test_indicator_kit.py` (rumus `ta` terhadap `batch` dan hitungan tangan, tanpa
  look-ahead untuk tiap fungsi `ta` dan tiap skrip contoh, `barstate`, `timeframe`, `color`, `inputs`, pesan
  galat, batas 500 objek, manual sinkron dan contohnya bisa dijalankan, berkas di `features/custom/` terdaftar),
  1 di `test_chart_indicators.py`, 2 di `test_sim_view.py`.
- Browser (sandbox, catatan T000023, 300 candle 1 jam): kelima contoh dipasang lewat tombol Indikator.
  `NumoraLive.inspect` melaporkan yang tergambar: kotak hari 13 kotak, 13 garis, 14 label, 96 latar; kanal 1 isi
  dan 38 tanda; zigzag 33 label dan 1 polyline; MACD 1 garis mendatar dan 3 plot di panel sendiri; RSI 1 isi, 3
  garis mendatar, 14 tanda, 35 latar di panel sendiri.

### Batasan dan yang belum

- Hanya chart Simulasi. Chart live Execution belum menggambar skrip.
- Skrip hanya untuk DILIHAT. Backtest, engine live, dan test tracker tidak membacanya; memasang indikator bukan
  pengujian dan hitungan pengujian tetap 2.646.
- Skrip dijalankan sekali untuk seluruh tabel candle (vektor), bukan per candle seperti Pine. Akibatnya
  `barstate.isconfirmed` di data arsip selalu benar, dan `var` Pine diganti `cumsum`, `ffill`, atau `groupby`.
- Belum ada: `barcolor`, `plotchar`, `plotcandle`, `table`, `linefill`, tooltip label, `input.string/color/source`,
  menghapus atau mengubah objek gambar sesudah dibuat, alat gambar dengan mouse, dan `request.security` ke simbol
  lain (yang ada: `timeframe.htf` untuk timeframe lebih besar dari simbol yang sama).
- Maksimum 500 objek per jenis (box, line, label, polyline) dan 64 plot per skrip; lebih dari itu ditolak dengan
  pesan. Di Pine batas bawaan 50 dan objek tertua dibuang diam-diam.
- Tanda `plotshape` dan label digambar di kanvas chart, jadi tidak ikut terbawa bila chart diekspor oleh pustaka.

## Profil rentang: tata letak Research dan footprint (31 Des 2026 pagi)

Cabang `feat/range-profile-research`, ditumpuk di atas `feat/indicator-kit` (PR #47). Permintaan pemilik 07.46
WITA: profil rentang "tidak kebaca" untuk rentang panjang; batang kanan volume total, batang kiri delta, sama
seperti di Research; tambah footprint segment dan session.

### Sebab "tidak kebaca"

Bukan jumlah candle. Satu profil dibatasi 800 baris harga; rentang panjang dengan tick kecil (mis. 21 Feb sampai
14 Mar 2021 dengan 200 tick) melebihi batas itu, `range_profile` melempar `ProfileError`, dan layar hanya
menggambar kotak kosong tanpa sebab. Batas kedua: rentang paling panjang 31 hari.

### Yang selesai

- `live_profile.fit_ticks`: kelipatan tick terkecil yang membuat rentang muat di 800 baris. `range_profile(...,
  fit_rows=True)` memakainya; hasil memuat `ticks_per_row` yang dipakai dan `ticks_asked`. Legenda menulis
  "dipakai N tick per baris (diminta M: ...)".
- `MAX_RANGE_DAYS` 31 menjadi 92. Potongan 24 jam profil rentang disimpan di cache memori, jadi menggeser atau
  mengubah setting rentang yang sama tidak menghitung ulang. Terukur di sandbox: 21 hari sekitar 4,5 detik
  pertama kali lalu 0,07 detik; 83 hari sekitar 12,6 detik pertama kali.
- Rentang yang gagal dihitung dikirim dengan `reason`, dan pita rentang menulis "tidak digambar: sebabnya".
- Tata letak Research di `numora_live_chart.js` (`drawRange`): satu sumbu, delta di kiri (hijau/merah), volume
  total di kanan (abu-abu, value area lebih terang, POC kuning), TPO di sisi kanan rentang, garis POC/VAH/VAL
  dengan warna Research. Profil harian (`drawDay`) dan footprint aggTrades Execution tidak diubah.
- Footprint profil rentang, dua saklar baru di kelompok "Footprint":
  - **segment**: `live_profile.range_footprints` memanggil `Segmented_TPO` satu kali dengan `minutes` = timeframe
    chart, lalu `footprint_rows` menyusun Bull/Bear per baris, POC, delta, dan imbalance diagonal
    (`features/footprint.diagonal_imbalance`, rumus yang sama dengan Research). Digambar dengan `drawPrint` yang
    sudah ada. Paling banyak 300 candle per rentang dan 400 baris per candle.
  - **session**: satu footprint untuk seluruh rentang di kanan rentang, dengan tick sendiri.
- `ParamSpec.group` dan kunci `head` di `edit_fields`: panel setting profil rentang terbagi "Profil" dan
  "Footprint" dengan judul kelompok, seperti panel setting di Research.

### Test

- `test_live_profile.py` (+7): `fit_ticks`, rentang yang dulu ditolak kini muat, cache potongan, `footprint_rows`,
  `range_footprints` sama dengan `Segmented_TPO` langsung, masukan buruk dan candle yang dilewati.
- `test_sim_view.py` (+4): tick diperbesar dan ditulis di legenda, footprint segment dan session (jumlah volume
  sama dengan candle dan dengan profil), rentang lebih dari 300 candle menulis sebabnya, judul kelompok isian.
- Cek browser (Chromium sandbox, catatan T000023, candle arsip): rentang 951 candle (40 hari) terbaca dengan 400
  tick; delta kiri dan volume kanan; TPO di kanan; footprint session dengan angka (tick 5000); footprint segment
  dengan angka saat candle 68 piksel; halaman Execution (sesi demo) tetap menggambar profil harian.

### Batasan dan yang belum

- Bull dan Bear di footprint ini adalah ARAH candle 1 menit, bukan sisi agresor, sama dengan sumber "candle" di
  Research. Footprint dari tiap transaksi (aggTrades) tidak ada di Simulasi karena datanya hanya beberapa hari.
- Footprint segment hanya untuk rentang sampai 300 candle chart dan baru terlihat saat candle selebar 14 piksel
  atau lebih.
- Cache potongan hanya di memori (400 potong); hilang saat aplikasi dimulai ulang. Belum disimpan ke parquet.
- Bukan pengujian: tidak ada strategi yang dijalankan, tracker tidak ditulis, hitungan tetap 2.646, holdout tidak
  dibaca.

## Simulasi: navigator tanggal milik Research (31 Des 2026 pagi)

Cabang `feat/sim-date-navigator`, ditumpuk di atas `feat/range-profile-research` (PR #48). Permintaan pemilik
08.27 sampai 08.35 WITA: "bisa ngga yang simulasi dibuat seperti research? tapi chartnya tetap light weigh?",
"aku bisa pilih tanggal kayak research juga", "navigatornya pakai floating glass di research itu, aku bisa pilih
bulan tanggal tahun", "chartnya plotly gapapa yang navigator", "langsung ambil aja ... tujuan ku agar mudah di
navigas aja", lalu arah besarnya: "intinya apa yang bisa dilakukan pada research harus bisa dilakukan oleh
simulasi namun chart tampilan simulasi menggunakan light weigh".

### Yang selesai

- Drawer kaca Research DIPINDAH apa adanya ke `research_cmp/date_navigator.py` (Move, Don't Rewrite; nilai gaya
  kaca tidak diubah) dan dipakai dua halaman: `Tab_Research` dan sub-tab Simulasi.
- Kait `on_pick` opsional di `date_navigator`, `Monthly_Chart`, `research_calendar`: kejadian tambahan sesudah
  pilihan tanggal berubah. Tanpa `on_pick`, perilaku Research sama seperti sebelumnya.
- `sim_view.days_window` dan `build(window=...)`: chart dibuka untuk rentang tanggal (08.00 WITA tanggal paling
  awal sampai 08.00 WITA sesudah tanggal paling akhir), dipotong ke data catatan, ke awal holdout, dan ke 2000
  candle. Kartu trade pindah ke trade pertama di rentang itu.
- `Sim_State.open_days`: membaca `Chart_State.Selected_Days`. Tombol Tampilkan, panah trade, Cari, baris tabel,
  dan ganti catatan kembali ke mode satu trade.
- `Chart_State.Figures_Paused` (`pause_figures`, `resume_figures`): selama navigator dipakai di Simulasi, chart
  session, per jam, dan per menit Research tidak dihitung.
- `CalendarViewState.restore_view` di `on_load` Research: bulan yang terakhir dipilih di navigator dipakai lagi.

### Yang ditemukan saat cek browser

- Tanpa jeda, tiap klik tanggal di Simulasi menunggu sekitar 11 detik (satu sampai tiga tanggal terpilih, data
  Januari 2021 tanpa aggTrades), karena `Session_Figures` Research ikut dihitung walau tidak tampil. Dengan jeda:
  1,6 sampai 3,2 detik per klik tanggal, 5,5 detik untuk klik candle di chart bulanan (diukur di sandbox).
- Navigator dulu mencentang tanggal 1 secara otomatis saat bulan pertama dimuat. Di Simulasi itu membuat klik
  tanggal 15 membuka tanggal 1 sampai 15. Sekarang centang otomatis itu hanya terjadi di Research.
- Sudah ada di `main` sebelum PR ini: `on_load` Research selalu memuat bulan dari empat minggu lalu, sedangkan
  label navigator tetap di bulan yang terakhir dipilih, sehingga keduanya bisa berbeda sesudah pindah halaman.
  Diperbaiki dengan `restore_view`; navigator yang belum disentuh tetap seperti semula.
- Dicek di browser: Simulasi (pilih 2021, Maret, klik 15, 18, lepas 15; klik candle 10 Maret; Juni 2026 ditolak
  dengan pesan "di luar data catatan"), lalu Research (chart session sudah di tanggal yang sama, navigator
  menunjuk bulan yang sama dan tanggalnya tercentang; memilih tanggal di sana tetap menggambar chart session).

### Batasan yang masih ada

- Pesan tolak muncul di atas chart, jadi bisa tertutup drawer selama drawer terbuka.
- Navigator awalnya menunjuk bulan berjalan, yang di luar data catatan; pemilik memilih tahun dan bulan dulu.
- Timeframe chart Simulasi masih milik catatan, belum bebas dalam menit (dikerjakan di bagian berikutnya).
- Bukan pengujian: hitungan tetap 2.646, holdout tidak dibaca, tracker tidak ditulis.

## Simulasi: timeframe bebas dan profil session (31 Des 2026 siang)

Cabang `feat/sim-free-timeframe`, ditumpuk di atas `feat/sim-date-navigator` (PR #49). Langkah 1 dari daftar
"Simulasi setara Research"; pemilik menjawab "setuju" pukul 10.01 WITA.

### Yang selesai

- `sim_view.build(timeframe=...)`: timeframe chart bebas 1 sampai 1440 menit (`MAX_TIMEFRAME`). Candle, indikator,
  skrip kit, kotak trade, dan profil mengikuti timeframe chart. Trade arsip tidak dihitung ulang.
- Garis strategi tetap dihitung di timeframe catatan. Bila timeframe chart membagi habis timeframe catatan,
  nilainya direntang ke candle chart (`_spread`); bila tidak, tidak digambar dan legenda menulis sebabnya. Jam
  yang belum selesai di tepi kanan layar tidak diberi nilai.
- `bars_limit(minutes)`: batas candle mengikuti timeframe, karena yang dibatasi candle 1 menit yang dibaca
  (`MAX_SPAN_MINUTES` = 2000 x 60 menit, sekitar 83 hari). Isian di atas batas dikecilkan dan dicatat.
- Indikator baru `session` (`KIND_SESSION`, "Profil session (tata letak Research)"): profil tiap session di layar
  dengan hitungan profil rentang (`_profile_body`, dipakai bersama `_range_profile`): volume kanan, delta kiri,
  TPO, garis level, footprint segment dan session. Paling banyak 31 session terakhir; session di tepi kanan
  layar berhenti di candle terakhir yang terlihat. Menjadi indikator bawaan menggantikan "Volume Profile harian"
  (yang lama tetap ada di daftar).
- `numora_live_chart.js`: entri `ranges` bertanda `fixed` tidak punya latar, pegangan, atau batang judul, dan
  tidak bisa diseret; cukup garis putus-putus di awal session.
- `Sim_State`: kotak "Timeframe (menit)" (`Timeframe_Text`, `_tf`; 0 = ikut catatan), label batas jumlah candle
  (`Bars_Max`). Mengganti timeframe saja saat chart dibuka dari navigator tanggal tetap di tanggal itu.

### Yang diukur dan dicek di browser

- Sandbox, catatan T000023, 300 candle: timeframe 15, 45, 1 menit sekitar 3 detik dari tombol sampai chart
  berganti; 240 menit sekitar 11 detik dan 1440 menit sekitar 14 detik pada pembukaan pertama (31 session dan 50
  sampai 83 hari candle 1 menit; hitungan ulang di Python 0,35 detik sesudah tersimpan sementara).
- Dicek: timeframe 15, 45, 1, 240, 1440; isian 0 ditolak dengan pesan; navigator tanggal (15 Maret 2024) lalu
  timeframe 5 menit tetap di tanggal itu (288 candle); TPO, footprint segment, dan footprint session dinyalakan
  dari setting profil session; profil rentang diseret bersamaan dengan profil session; halaman Execution tetap
  menggambar profil hariannya.

### Batasan

- Delta dan footprint dari arah candle 1 menit, bukan dari transaksi (aggTrades); layar dan dokumen menyebutnya.
- Garis strategi tidak ada di timeframe yang tidak membagi habis timeframe catatan (45, 7, 240 untuk catatan 60).
- Profil session sangat sempit di timeframe besar (240 menit = 6 candle per session; 1440 menit = 1 candle).
- Teks bantuan di panel setting profil session masih memakai kata "rentang" (isiannya dipakai bersama profil
  rentang).
- Profil rentang yang diseret di satu timeframe bisa bergeser kurang dari satu candle saat timeframe diganti.
- Bukan pengujian: hitungan tetap 2.646, holdout tidak dibaca, tracker tidak ditulis.

### Simulasi setara Research: yang belum

Arah dari pemilik: semua yang bisa dilakukan di Research harus bisa di Simulasi, dengan chart lightweight. Selisih
yang tersisa, diurutkan dari yang paling terasa; masing-masing PR sendiri dan menunggu persetujuan pemilik:

1. SELESAI di PR #50 (timeframe bebas dan profil session, lihat bagian di atas).
2. SELESAI di PR #51 (panel Setting enam kartu, CVD, setting bernama; lihat bagian di bawah).
3. SELESAI di PR #52 (sumber transaksi, zona imbalance, garis developing dan median; lihat bagian
   "Simulasi: sumber transaksi, zona imbalance, garis developing").
4. Chart per jam dan per menit Research. KEPUTUSAN PEMILIK (31 Des 18.53 WITA): "panel terpisah saja". Belum
   dikerjakan; rencananya diajukan dulu ke pemilik.

## Simulasi: panel Setting enam kartu, CVD, setting bernama (31 Des 2026 sore)

Cabang `feat/sim-settings-panel` (PR #51), dari `main` sesudah PR #46 sampai #50 di-merge. Langkah 2 dari daftar
"Simulasi setara Research"; pemilik menjawab "lanjut nomor 2" pukul 12.12 WITA.

### Keputusan pemilik

- "Volume Profile harian" dan "TPO harian" TETAP ada di daftar indikator Simulasi ("tetap itu biarkan saja nomor
  1", 31 Des 12.12 WITA). Jangan dibuang.
- TPO, VP, Delta VP, dan Footprint "biarkan seperti research": nama saklar, urutan kartu, dan tata letak dock
  disalin dari `chart_settings_panel.py` (berkas itu tidak diubah).

### Yang selesai

- `_sim_settings.py`: tombol Setting dengan lencana, dan dock kaca enam kartu (Footprint, TPO, Volume Profile,
  Volume Delta, CVD, Umum). Saklar berlaku seketika; angka bebas berlaku saat kotaknya ditinggalkan; angka di luar
  batas ditolak dengan pesan dan kotaknya kembali ke nilai yang berlaku. Tiap kartu punya cara baca singkat.
- Dock mengatur indikator `session`. Profil yang disembunyikan atau dihapus dipasang lagi saat setting-nya
  disentuh. Gerigi profil session di legenda membuka dock, bukan panel mengambang. Profil rentang tetap memakai
  panel mengambangnya.
- Tick TPO sendiri (`tpo_ticks` di indikator `session`): bila berbeda dari tick Volume Profile,
  `_session_profiles` mengirim profil kedua khusus TPO (id `...t@...`) dengan levelnya sendiri. Label level TPO
  di `numora_live_chart.js` digeser bila batang VP ikut tampil, supaya tidak bertumpuk.
- Indikator baru `cvd` ("CVD (delta kumulatif)", kelompok Order flow, panel sendiri): jumlah berjalan
  `2 x taker buy - volume`, dengan pilihan reset tiap session. Lolos `test_lines_never_use_later_candles`.
- Setting profil session disimpan di browser (`numora_sim_profile_v1`): Simpan, Reset, Simpan otomatis.
- Setting indikator bernama (`sim_presets.py`, berkas `runtime/settings/sim_indicator_sets.json`): simpan, muat,
  hapus; paling banyak 30 setting dan 40 indikator per setting; profil dan garis strategi tidak ikut; indikator
  yang sudah tidak ada dilewati dengan catatan; berkas rusak ditolak dengan pesan dan tidak ditimpa.

### Asumsi (belum dikonfirmasi pemilik)

- Simulasi punya setting profil SENDIRI, tidak berbagi nilai dengan setting chart Research.
- Delta profil memakai tick Volume Profile (tidak dipisah seperti di Research).
- Setting bernama hanya untuk indikator selain profil; setting profil cukup satu simpanan di browser.

### Yang dicek di browser

Catatan T000023, 300 candle, 60 menit: dock terbuka dan tertutup; TPO menyala; tick TPO 50 menghasilkan 26 isi
untuk 13 session (legenda menulis tick diperbesar ke 100 karena lebih dari 800 baris); tick 0 ditolak dalam
sekitar 0,1 detik dan kotak kembali ke 200; CVD muncul di panel kedua; footprint segment dan session menyala;
gerigi profil session membuka dock; Simpan profil lalu sesi browser baru memakai simpanannya; setting bernama
"CVD saja" disimpan, dimuat, dihapus; Reset mengembalikan bawaan. Halaman Execution tetap menggambar chart dan
profil hariannya.

### Batasan

- Belum ada di Simulasi: garis developing dan median, zona imbalance di chart, bentuk kotak TPO, warna dan gaya
  garis kustom, footprint dan delta profil dari transaksi (aggTrades). Kartu Umum menuliskannya.
- Delta dan footprint profil tetap dari arah candle 1 menit; hanya CVD yang memakai sisi agresor (kolom taker
  buy), dengan resolusi satu candle chart.
- Dengan banyak session di layar, TPO bertick sendiri membuat chart padat (dua profil per session).
- Setting profil tersimpan per browser; setting bernama tersimpan per komputer (folder `runtime/`).
- Bukan pengujian: hitungan tetap 2.646, holdout tidak dibaca, tracker tidak ditulis.

## Simulasi: sumber transaksi, zona imbalance, garis developing (31 Des 2026 malam)

Cabang `feat/sim-aggtrades-footprint` (PR #52), dari `main` sesudah PR #51 di-merge. Langkah 3 dari daftar "Simulasi setara
Research"; pemilik menulis "tolong lanjut kan ke langkah 3" pukul 17.08 WITA.

### Yang selesai

- `io/trade_store.py` (baru, murni): `TradeDays` menjawab hari mana yang berkas aggTrades-nya ada (tanpa membuka
  berkas) dan mengembalikan transaksi yang sudah diringkas per menit, harga, dan sisi (`compact_day`; 2,3 juta
  baris menjadi sekitar 1,25 juta; ingatan untuk 3 hari). Berkas rusak atau berkolom lain dianggap tidak ada.
- `live_profile.py`: `range_profile` dan `range_footprints` menerima `trades`. Tiap potong 24 jam memakai
  transaksi hanya bila berkasnya ada dan jumlah koinnya cocok dengan volume candle (selisih paling banyak 1%,
  `window_trades`); selain itu candle 1 menit. Hasil membawa `source` (`trades`, `candle`, `mixed`).
  `range_zones` menghitung zona imbalance lewat `imbalance_zones`, yang dipindah dari `figures/tpo_figures.py`
  (visual) ke `features/footprint.py` (kalkulasi); tab Research memakai fungsi yang sama.
- `sim_view.py`: profil session dan profil rentang memakai sumber itu dan menulisnya di legenda. Profil session
  mengirim garis developing (POC, VAH, VAL untuk VP dan TPO, median berjalan; satu titik per candle chart = nilai
  saat candle itu ditutup), median session, dan zona imbalance.
- `numora_live_chart.js`: menggambar zona (lapis bawah) dan garis developing berundak serta garis Median (lapis
  atas). `xOf` diperbaiki: pustaka chart mengembalikan 0 untuk nomor candle pecahan, sehingga waktu yang jatuh di
  tengah candle (blok 30 menit pada chart 60 menit) tergambar dari tepi kiri chart. Ketemu saat cek di browser.
- Panel Setting: saklar baru "Area di chart" (Footprint), "Developing", "Median", "Developing Median" (TPO),
  "Developing" (Volume Profile), "Data transaksi" (Umum). Tetap enam kartu.

### Keputusan dan asumsi (belum dikonfirmasi pemilik)

- Data transaksi dipakai otomatis bila ada (saklar bawaan nyala), untuk VP, delta, footprint, dan zona imbalance.
- CVD TIDAK diubah. Kolom taker buy candle sudah sama dengan jumlah beli agresif aggTrades (17 Mar 2026: taker buy
  112.058,066 = beli agresif aggTrades 112.058,066; volume 218.278,97 lawan 218.278,96), jadi CVD dari aggTrades
  pada resolusi candle memberi angka yang sama.
- Garis developing, median, dan zona imbalance hanya untuk profil session. Zona memakai tick footprint Session.

### Yang dicek di browser

Catatan T000005, navigator tanggal 16 sampai 18 Mar 2026, 72 candle 60 menit, sandbox hanya punya berkas aggTrades
17 Mar 2026 dan 1 Apr 2026: session 17 Mar bersumber transaksi dan dua session lain candle; legenda menulis "sumber
volume: transaksi (aggTrades) untuk 1 session, candle 1 menit untuk session lain"; 29 dari 29 zona tergambar di
dalam session-nya (sebelum perbaikan `xOf` hanya 17 dan melebar ke tepi kiri); 21 garis developing (504 titik) dan
3 garis median tergambar; saklar "Data transaksi" mati membuat ketiga session bersumber candle dan legenda menulis
"data transaksi dimatikan". Halaman Execution tetap menggambar chart (361 candle, 5 profil harian).

### Batasan

- Garis developing Volume Profile selalu dari candle 1 menit; pada session bersumber transaksi ujungnya bisa
  sedikit berbeda dari level VP yang digambar.
- Zona imbalance baru pasti di akhir blok 30 menit tempat ia terbentuk tetapi digambar dari awal blok itu. Paling
  banyak 400 zona per session. Zona per segment belum ada.
- Hari transaksi pertama dibuka butuh 2 sampai 4 detik; hanya 3 hari disimpan di ingatan. Bila pemilik punya
  banyak hari aggTrades, 31 session bisa sekitar satu menit pada pembukaan pertama. Ringkasan per hari bisa
  disimpan ke parquet (belum dikerjakan; tawarkan bila terasa lambat).
- Jumlah hari aggTrades di Mac pemilik tidak diketahui (akses baca ke Mac tidak merespons di sesi ini).
- Dengan semua garis menyala, label level bisa bertumpuk di session yang sempit.
- Belum ada: bentuk kotak TPO, warna dan gaya garis kustom, developing terpisah sisi Bull dan Bear.
- Bukan pengujian: hitungan tetap 2.646, holdout tidak dibaca (`TradeDays` dibatasi rentang candle yang lolos cek
  holdout), tracker tidak ditulis.

## Ringkasan aggTrades disimpan ke parquet (31 Des 2026 malam)

PR #53, cabang `feat/trade-summary-parquet`, dari `main` sesudah PR #52 di-merge. Gerbang: 3.317 tes lulus, 1
dilewati, cakupan 91,80% (Python 3.14) dan 3.317 lulus (Python 3.12). Pemilik menjawab "2 boleh diringkas"
pukul 18.53 WITA atas tawaran menyimpan ringkasan aggTrades ke parquet.

### Yang selesai

- `io/trade_store.py`: `compact_day` menyimpan ringkasan per (menit, harga, sisi) ke folder tetangga
  `aggtrades_1m/YYYY-MM-DD.parquet` dan membacanya lagi selama cap sumbernya cocok (versi ringkasan, ukuran, dan
  waktu ubah berkas mentah, disimpan di `attrs` parquet). Ditulis lewat berkas sementara lalu ganti nama.
  Ringkasan rusak, versi lain, atau folder yang tidak bisa ditulis tidak menghentikan apa pun: berkas mentah
  dibaca seperti biasa.
- `summarize_all` dan `python -m ...io.trade_store`: meringkas semua hari sekaligus dan melaporkan jumlahnya.
- Kolom sisi dibangun lewat `Categorical.from_codes` (lebih cepat dari larik teks).

### Terukur di sandbox (17 Mar 2026, 2,3 juta transaksi, berkas mentah 50 MB)

- Ringkasan 4 MB. Baca berkas mentah lalu ringkas: 0,6 detik (berkas masih di ingatan sistem) sampai 3 detik;
  baca ringkasan: 0,03 sampai 0,06 detik.
- Satu session bersumber transaksi, digambar pertama kali: VP dan delta 1,19 detik menjadi 0,60 detik; semua
  bagian menyala 2,12 detik menjadi 1,47 detik. Sisanya adalah hitungan `Segmented_TPO` atas 1,25 juta baris, yang
  tidak diubah.
- Dicoba dan DIBUANG: meringkas lebih kasar per blok 30 menit (384 ribu baris). Hanya 0,58 menjadi 0,38 detik dan
  hasil VP serta volume per blok tidak sama persis, jadi tidak dipakai.

### Batasan

- Hitungan profil per hari tetap 0,6 sampai 1,5 detik saat pertama digambar; 31 session ber-aggTrades sekitar 20
  sampai 45 detik (perkiraan dari angka satu hari, belum diukur dengan 31 berkas). Bila masih terasa lambat,
  langkah berikutnya adalah menyimpan HASIL profil per hari ke parquet (belum dikerjakan).
- Angka di atas dari sandbox dengan dua berkas; di Mac pemilik belum diukur.
- Folder `aggtrades_1m` menambah sekitar 8% dari ukuran folder `aggtrades`.
- Bukan pengujian: hitungan tetap 2.646, tidak ada strategi yang dihitung, tracker tidak ditulis. Perintah
  `summarize_all` hanya mengubah format berkas mentah yang sudah diunduh.

## Squeeze Momentum dan temuan data OI (31 Des 2026 malam)

PR #54, cabang `feat/squeeze-momentum`, DITUMPUK di atas `feat/trade-summary-parquet` (PR #53): merge #53 dulu.
Gerbang: 3.325 tes lulus, 1 dilewati, cakupan 91,82% (Python 3.14) dan 3.325 lulus (Python 3.12).
Pemilik pukul 19.56 WITA: "lalu kamu bisa ambil data OI di binance ngga? sepertinya itu penting untuk indikator
gamma eksposure" dan "tambahkan juga indikator squeze momentum yang terkenal di trading view".

### Yang selesai

- `kit/ta.py`: `ta.linreg(source, length, offset)` (regresi linear kuadrat terkecil, sama dengan Pine), dengan
  entri manual dan tes tanpa look-ahead.
- `kit/library.py` (baru, "skrip siap pakai"): `squeeze_momentum`, Squeeze Momentum Indicator LazyBear, kelompok
  Momentum, panel sendiri. Batang momentum empat warna dan titik squeeze di garis nol. Isian: Periode BB 20,
  Pengali BB 1,5, Periode KC 20, Pengali KC 1,5, Pakai true range.
- Tes: hitungan dibandingkan dengan tulisan ulang rumus Pine memakai pandas biasa (empat set isian), warna batang
  dan titik, pendaftaran, dan tanpa look-ahead. Dicek di browser (Simulasi, T000023, 60 menit, 300 candle): batang
  dan titik tergambar di panel sendiri.

### Keputusan dan asumsi

- Pengali BB bawaan 1,5, BUKAN 2,0. Halaman skrip LazyBear di TradingView menulis bahwa kodenya punya salah ketik
  ("BB multiplier was stuck at 1.5") dan sumber perbaikannya ada di luar TradingView; jadi yang tergambar di
  TradingView memakai 1,5. Bawaan di sini mengikuti yang tergambar di TradingView. ASUMSI yang belum dikonfirmasi
  pemilik; isi 2,0 untuk versi perbaikan. Sumber perbaikan (pastebin) tidak bisa dibuka dari sandbox, jadi rumus
  ditulis dari skrip yang dikenal luas dan dicek lewat tes pembanding, bukan dibandingkan angka demi angka dengan
  TradingView.
- Titik squeeze PUTIH, bukan hitam seperti aslinya, karena latar chart gelap.
- Candle pertama data: true range memakai high - low (Pine mengosongkannya). Tertutup oleh warmup 41 candle.

### Temuan data OI (dicek 31 Des 2026, belum ada kode)

- OI FUTURES ada dan publik tanpa key: arsip `data.binance.vision/data/futures/um/daily/metrics/BTCUSDT/`
  (berkas harian, baris per 5 menit, kolom `sum_open_interest`, `sum_open_interest_value`, dan rasio long/short).
  Berkas pertama 2020-09-01; berkas 2026-12-29 ada. Arsip ini bisa dibuka dari sandbox. Baris bisa bolong (berkas
  29 Des 2026 melompat dari 00.00 ke 02.35). API `GET /futures/data/openInterestHist` hanya menyimpan 1 bulan
  terakhir (dokumentasi resmi), jadi riwayat panjang harus dari arsip.
- Gamma exposure TIDAK bisa dihitung dari OI futures. Yang dibutuhkan OI OPSI per strike dan gamma tiap kontrak.
  Binance punya `GET /eapi/v1/openInterest` (per underlying dan tanggal jatuh tempo, mengembalikan OI per simbol
  opsi) dan `GET /eapi/v1/mark` (memuat `gamma`, `delta`, `markIV`), tetapi keduanya hanya keadaan SAAT INI.
  Arsip opsi `data/option/daily/EOHSummary/BTCUSDT/` (per jam, memuat `gamma` dan `openinterest_contracts`)
  berhenti di 2023-10-23; berkas 2026-12-29 tidak ada (404).
- Akibatnya: GEX dari Binance hanya bisa dibangun MAJU (potret dikumpulkan dari Mac pemilik mulai sekarang), tidak
  ada riwayat 2024 sampai 2026 untuk diuji. `gamma_exposure` di Method Library tetap BLOCKED.

### Batasan

- Squeeze Momentum hanya untuk DILIHAT di chart Simulasi; belum pernah diuji sebagai sinyal, bukan pengujian
  (hitungan tetap 2.646), dan bukan dasar klaim profit.
- Belum ada unduhan OI, belum ada indikator OI, belum ada GEX.

## Simulasi setara Research, langkah 4: panel per jam dan per menit (31 Des 2026 malam)

Permintaan pemilik: "Lanjut langkah 4". Keputusan pemilik sebelumnya: panel terpisah, session lewat navigator
tanggal kaca, setting digabung ke panel Setting yang ada (tetap enam kartu).

### Yang selesai

- `sim_view.build(spans=...)`: hanya candle di dalam rentang yang digambar (boleh tidak berurutan) dan profil
  session dihitung per rentang. `sim_view.block_spans` mengubah nomor blok menjadi rentang; blok berurutan digabung.
- Kartu "Per jam dan per menit (satu session)" di bawah chart utama: dua chart lightweight, pemilih blok bernomor
  dengan Semua dan Hapus, tombol "Session trade ini". Session juga dibuka dari navigator tanggal (tanggal pertama
  yang diklik). Timeframe kedua panel diisi di kartu Umum panel Setting (bawaan 60 dan 1 menit).
- Tes: rentang blok, candle dan profil per rentang, tanpa membaca ke depan, state panel (blok, timeframe,
  navigator, tidak dihitung ulang bila pilihan sama). Dicek di browser (T000023, session 31 Des 2020): panel per
  jam 24 candle lalu 48 candle di 30 menit dengan footprint tiap candle; panel per menit 180 candle untuk blok
  0, 1, 5 (dua profil), lalu 12 candle di 5 menit; isian "abc" ditolak dan kotaknya kembali ke nilai lama.

### Keputusan dan asumsi

- Kedua panel memakai setting profil dan indikator yang SAMA dengan chart utama (tidak ada setting per panel
  seperti `Hr_` dan `Mn_` di Research). Alasannya batas enam kartu. ASUMSI; bila pemilik mau setting terpisah per
  panel, itu pekerjaan lanjutan.
- Garis strategi dan profil rentang seretan tidak digambar di panel.
- Blok tidak berurutan: satu profil per deret blok berurutan (bukan satu profil gabungan seperti Research).

### Batasan

- Klik candle di panel per jam belum memilih blok. Footprint tiap candle paling banyak 300 candle per profil.
- Kecepatan dengan data transaksi belum diukur untuk panel (di sandbox hanya dua hari aggTrades).
- Bukan pengujian; hitungan tetap 2.646.

## Arsip open interest futures dan indikator OI (31 Des 2026 malam)

Permintaan pemilik: "buatkan arsip oi juga untuk dipelajari". Ditumpuk di atas PR #55.

### Yang selesai

- `io/metrics_store.py` (baru): unduh arsip publik Binance Vision `futures/um/daily/metrics` (satu ZIP per hari
  UTC, potret tiap 5 menit, sejak 2020-09-01), cocokkan SHA-256 dengan `.CHECKSUM`, simpan satu parquet per hari
  di `_offline_data/<SIMBOL>/futures/metrics/`. `read_metrics` membaca rentang, `align` memasangkan potret ke
  candle (potret terakhir sebelum candle tutup; lubang tidak ditambal), `metrics_summary` meringkas isi.
- `scripts/sync_open_interest.py` (baru): pola `sync_funding.py`. Bawaan 1 Sep 2020 sampai 30 Apr 2026, melewati
  hari yang sudah ada, `--refresh` mengunduh ulang, menolak rentang holdout kecuali pembukaan tercatat.
- Dua indikator baru di chart Simulasi (kelompok Order flow, panel sendiri, `use/read/limits` terisi):
  "Open interest (futures)" (koin atau USDT) dan "Perubahan open interest" (persen dibanding N candle). Ikut
  tergambar di panel per jam dan per menit. `sim_view.build` menempelkan kolom arsip ke candle hanya bila salah
  satu indikator itu terpasang, dan hanya di rentang candle yang sudah lolos pemeriksaan holdout.
- Dokumen: `docs/DATA_OPEN_INTEREST.md` (baru), `docs/SIMULATION_CHART.md`, `docs/BINANCE.md`, `AGENTS.md`.

### Hasil unduhan nyata dari sandbox (deskripsi data, bukan hasil strategi)

2.068 hari, 594.931 potret dari 595.584 yang seharusnya (653 hilang), 356 potret tanpa angka OI, 95 hari dengan OI
kurang dari 288 potret, tidak ada hari tanpa berkas. Unduhan pertama GAGAL di 22 Mei 2021 karena arsip menulis OI
nol saat gangguan bursa; pengurai diubah supaya nol disimpan kosong, lalu unduhan diulang sampai selesai. Empat
potret sesudah gangguan itu (05.15 sampai 05.30 UTC) berisi angka pemulihan yang jelas terlalu kecil dan DIBIARKAN
apa adanya (dicatat di dokumen).

### Tes

Enam tes penyimpan (ZIP buatan, sesi tiruan, tanpa jaringan): urut dan buang ganda, nol menjadi kosong, satu
berkas per hari, lewati yang ada, 404 dicatat, checksum salah tidak menulis apa pun, holdout ditolak sebelum I/O,
`align` tanpa look-ahead, bawaan skrip berhenti sebelum holdout. Satu tes katalog indikator, satu tes layar
Simulasi (nilai garis = potret arsip, lubang = garis putus, store tanpa arsip = pesan unduh). Tes look-ahead
katalog yang lama kini ikut mencakup dua indikator OI. Dicek di browser pada catatan T000023.

### Asumsi (belum dikonfirmasi pemilik)

- Arti empat kolom rasio hanya disimpulkan dari nama kolom; disimpan tetapi belum digambar.
- `create_time` dianggap waktu potret sudah diketahui (jeda terbit tidak didokumentasikan Binance). Cukup untuk
  dilihat; harus diukur dulu sebelum OI menjadi sinyal strategi.
- OI nol atau negatif di arsip = tidak tercatat, disimpan kosong.

### Batasan

- Hanya futures USD-M. Data hanya untuk dilihat: belum ada fitur OI di M2, belum ada strategi, belum ada pengujian.
  Hitungan pengujian tetap 2.646. Holdout tidak dibuka; arsip yang diunduh berakhir 30 Apr 2026.
- Data sesudah holdout (26 Des 2026 ke atas) bisa diunduh dengan `--start 2026-12-26`, tetapi chart Simulasi hanya
  menggambar rentang catatan pengujian.

## Riwayat gamma exposure dari arsip opsi (31 Des 2026 malam)

Permintaan pemilik: "buat kan riwayat gamma exposure". Ditumpuk di atas PR #56.

### Yang selesai

- `io/option_store.py` (baru): unduh arsip publik Binance Vision `option/daily/EOHSummary` (satu ZIP per hari UTC,
  satu baris per kontrak per jam), cocokkan SHA-256, simpan tabel kontrak di `option/eoh/` dan GEX per jam di
  `option/gex_1h/`. Rumus: gamma x open interest x 1 BTC x harga^2 x 0,01; call positif, put negatif (konvensi).
- `io/metrics_store.py`: `fetch_csv` (unduh dan cek satu ZIP) dipakai bersama; `align` menerima kolom dan jarak
  potret, jadi aturan "potret terakhir sebelum candle tutup" sama untuk OI dan GEX.
- `scripts/sync_option_gex.py` (baru): bawaan seluruh arsip (18 Mei sampai 23 Okt 2023), `--refresh`, pola holdout
  yang sama.
- Dua indikator baru di chart Simulasi (kelompok Order flow, `use/read/limits` terisi): "Gamma exposure (opsi
  Binance, 2023)" di panel sendiri dan "Gamma walls (opsi Binance, 2023)" di atas candle.
- Dokumen: `docs/DATA_GAMMA_EXPOSURE.md` (baru), `docs/SIMULATION_CHART.md`, `docs/BINANCE.md`, `AGENTS.md`,
  teks `blocker` metode `gamma_exposure` (status tetap BLOCKED).

### Hasil unduhan nyata dari sandbox (deskripsi data, bukan hasil strategi)

147 hari terunduh, 12 hari tanpa berkas, 3.489 potret per jam, 327 jam tanpa potret di tengah. Net GEX median
+0,37 juta USDT per gerak 1% (persentil 1 sampai 99: -1,53 sampai +3,27 juta), positif di 67,9% jam; total GEX
median 4,96 juta. Open interest futures pada masa yang sama bernilai median 2,84 miliar USDT, jadi angka opsi
Binance kecil.

### Yang gagal atau ditemukan

- Hitungan pertama memberi lonjakan palsu: total GEX sampai 120 juta dan net sampai -77 juta USDT di 21 potret.
  Penyebabnya 42 baris kontrak yang masih dicatat arsip pada atau sesudah jam kedaluwarsanya (08.00 UTC) dengan
  gamma sangat besar. Kontrak yang sudah berakhir sekarang dibuang, dan ada tesnya.
- Pada 53,8% potret call wall dan put wall jatuh di strike yang sama (strike terdekat dengan harga pada kedaluwarsa
  terdekat). Wall menurut GEX lebih sering mengikuti harga daripada menjadi batas yang jauh. Dicatat di dokumen;
  definisinya tidak diubah.
- Tidak ada riwayat sesudah 23 Okt 2023. Pengumpul potret maju lewat REST `eapi` BELUM ditulis: dari sandbox
  ditolak (HTTP 451), jadi tidak bisa diuji di sini.

### Keputusan dan asumsi

- Baris jam `h` = potret akhir jam (terukur terhadap harga futures, tidak tertulis di dokumentasi Binance).
- Tanda net GEX mengikuti konvensi pasar saham; untuk kripto belum terbukti. Total GEX tidak memakai anggapan itu.
- Bukan pengujian: hitungan pengujian tetap 2.646, holdout tidak dibuka.

## Potret opsi maju, wall menurut open interest, rasio long/short (1 Jan 2027 dini hari)

Cabang `feat/gex-collector-walls-ratios`. Tiga jawaban pemilik atas pertanyaan butir 41 dan 40: pengumpul potret
maju "oke", definisi wall "pilih yang terbaik", empat kolom rasio "mau gambar juga". Tidak ada strategi yang
dijalankan; hitungan pengujian tetap 2.646.

### Yang selesai

- `io/option_store.py`: `fetch_snapshot` (REST publik `eapi`: `exchangeInfo`, `mark`, `openInterest` per tanggal
  kedaluwarsa), `append_snapshot` (tambah ke `option/eoh/` dan hitung ulang `option/gex_1h/` hari itu, potret
  bercap sama diganti, holdout diperiksa sebelum menulis), `collect_snapshot`. HTTP 451 menjadi
  `RegionBlockedError`, 418 dan 429 menjadi `RateLimitError`.
- `scripts/collect_option_gex.py`: satu potret lalu selesai, atau `--every MENIT` sampai Ctrl+C. Satu baris per
  potret (waktu WITA, kontrak, net dan total GEX, wall).
- Wall diganti: `call_oi_wall` dan `put_oi_wall` = strike dengan open interest terbesar. Kolom `call_wall` dan
  `put_wall` (menurut GEX) dihapus. Berkas `gex_1h` versi lama dihitung ulang dari `option/eoh/` tanpa unduh:
  `sync_gex` melaporkan `rebuilt`, dan `read_gex` menghitung ulang di memori bila berkas lama belum diganti.
- Indikator `gex_walls` berganti nama "Option walls (OI terbesar, opsi Binance)" dengan isian jarak terjauh dari
  harga (bawaan 25%). Indikator `gex` berganti nama "Gamma exposure (opsi Binance)".
- Indikator baru `long_short_ratio` (tiga garis dari arsip metrics, tiap garis bersaklar, garis 1) dan
  `taker_ratio` (dari kolom taker buy candle, periode bebas, garis 1). Keduanya di kelompok Order flow.
- `gex_summary` menghitung jam terisi, bukan jumlah potret, supaya potret yang lebih rapat dari satu jam tidak
  memberi angka lubang negatif.

### Ukuran yang dipakai untuk memilih wall (3.489 potret arsip 2023, bukan uji sinyal)

| Definisi | Dua wall sama | Call pada/atas harga | Put pada/bawah harga | Jarak median call, put | Pindah call, put |
| --- | --- | --- | --- | --- | --- |
| GEX terbesar, semua kontrak | 53,8% | 74,5% | 62,9% | 1,35%, 1,20% | 5,9%, 6,8% |
| GEX terbesar, sisa umur > 24 jam | 59,0% | 73,8% | 58,2% | 1,83%, 1,60% | 3,4%, 4,0% |
| GEX terbesar, sisa umur > 72 jam | 56,8% | 75,6% | 54,6% | 2,16%, 1,89% | 2,0%, 2,5% |
| Open interest terbesar (dipakai) | 15,9% | 86,1% | 77,1% | 10,06%, 4,64% | 0,9%, 3,0% |

### Pencocokan kolom rasio (dari jaringan pemilik, 31 Des 2026)

Arsip metrics 30 Des 2026 06.00 sampai 06.55 UTC dibanding REST `/futures/data/*`: trader besar akun selisih
terbesar 0,0003; trader besar posisi persis; semua akun 0,0005; rasio taker 0,0007 sesudah digeser satu potret
(REST bercap awal jendela, arsip bercap akhir jendela). Rasio taker dari candle 5 menit dibanding kolom arsip:
15 Agu 2023 selisih median 0,0000 terbesar 0,08; 10 Mar 2025 median 0,0005 terbesar 0,03.

### Pemeriksaan

- Arsip opsi di sandbox dibangun ulang dengan `sync_option_gex.py`: `rebuilt` 147 hari, 3.489 potret, tanpa unduh
  ulang (12 hari tanpa berkas tetap dicoba dan tetap tidak ada).
- Browser, Simulasi, 16 Agu 2023, 300 candle 60 menit: Option walls (2 garis di panel harga), Rasio long/short
  (3 garis), Rasio taker (1 garis), Gamma exposure (2 garis) semuanya tergambar di empat panel. Panel per jam dan
  per menit tidak dicek untuk indikator baru.

### Yang gagal atau belum

- Pengumpul potret BELUM PERNAH dijalankan sungguhan: REST `eapi` ditolak dari sandbox (HTTP 451). Tesnya memakai
  jawaban tiruan yang bentuknya disalin dari jawaban asli 30 Des 2026. Harus dicoba sekali di Mac.
- Tidak ada layanan latar: pengumpul hanya berjalan selama jendela Terminal terbuka dan Mac menyala.
- Wall yang jauh dari harga melebarkan skala harga chart; ditangani dengan tidak menggambar wall di luar batas
  jarak, bukan dengan mengubah skala otomatis chart.

### Keputusan dan asumsi

- Wall menurut GEX dibuang, bukan dijadikan pilihan (aturan pemilik: opsi yang lebih buruk dibuang).
- Rasio taker dihitung dari candle, tidak dibaca dari arsip, karena kolom arsip hanya berlaku untuk jendela 5 menit.
- ASUMSI: satu potret per jam cukup untuk pengumpul; pemilik bebas memilih jarak mulai 5 menit.
- Tidak ada yang diuji sebagai sinyal. `gamma_exposure` tetap BLOCKED.

## Unduhan transaksi dan open interest dari aplikasi, riwayat unduhan (1 Jan 2027 dini hari)

Cabang `feat/data-download-center` (di atas `feat/gex-collector-walls-ratios`). Permintaan pemilik: "OI dan KLINE
dan Aggregat trades tolong dibuatkan fitur untuk downloadnya ya, dibuat juga historical downloadnya tanggal berapa
yang sudah tanggal berapa belum". Tidak ada strategi yang dijalankan; hitungan pengujian tetap 2.646.

### Yang selesai

- `io/trade_sync.py` (baru, murni): `sync_trades` mengunduh arsip harian aggTrades per hari UTC, mencocokkan
  checksum, melewati hari yang sudah ada, dan melaporkan `written`, `skipped`, `rows`, `missing`, `errors`.
  `parse_trades` menyamakan arsip futures (berjudul, 7 kolom) dan spot (tanpa judul, 8 kolom, mikrodetik).
  Bentuk berkas sama dengan pengunduh lama.
- `io/sync_service.py`: `validate_data_request`, `run_trades_job`, `run_metrics_job` (papan tugas yang sama
  dengan candle). Open interest di spot dan rentang holdout ditolak sebelum unduhan dimulai.
- `numora_quant.py`: `POST /fast_api/download_vision` meneruskan `aggTrades` dan `openInterest` ke tugas baru.
  Fungsi lama di `parquete_manager` tidak diubah dan tinggal dipakai candle di atas 1d.
- `io/data_coverage.py` (baru, murni): `coverage` dan `coverage_all` menghitung dari nama berkas saja: tanggal
  pertama dan terakhir, hari ada, hari belum (sampai kemarin UTC), rentang sudah dan belum, kisi tahun kali
  bulan, ukuran di disk. Rentang kosong open interest dipecah di batas holdout dan bagian dalamnya ditandai
  terkunci.
- `Binance_Downloader_cmp.py`: pilihan `openInterest`, keterangan per jenis data, baris Monthly 1D hanya untuk
  candle, dan kartu "Riwayat unduhan" (tabel ringkas yang bisa diklik, sub-tab Kalender, Belum ada dengan tombol
  Unduh, Sudah ada). Satu warna dengan opacity, tanpa merah. Riwayat dihitung ulang tiap unduhan selesai.
- Tes baru: `test_trade_sync.py` 8, `test_data_coverage.py` 7, `test_sync_service.py` +14,
  `tests/test_download_api.py` +6 (satu tes lama diganti). Semua tanpa jaringan.
- Gerbang: ruff check, ruff format, mypy, manual sinkron; pytest penuh 3.396 lulus, 1 dilewati di Python 3.12 dan
  3.14 (sebelumnya 3.361).

### Pemeriksaan sungguhan dari sandbox (arsip `data.binance.vision`)

- Transaksi BTCUSDT futures 18 Mar 2026: 2.214.737 transaksi ditulis dalam 23 detik, berkas 51,6 MB. Jumlah koin
  226.755,197 dibanding volume 1.440 candle 1 menit hari itu 226.755,469. Kolom sama dengan berkas 17 Mar 2026
  dari pengunduh lama, dan `trade_store.compact_day` membacanya.
- Open interest 26 sampai 30 Des 2026 lewat tombol Unduh di sub-tab Belum ada: 5 hari ditulis, 1 hari potretnya
  kurang dari 288 (pesan oranye), riwayat langsung berubah dari 244 menjadi 239 hari belum.
- Candle 1 menit 27 sampai 30 Des 2026 lewat endpoint: 5.760 candle, data lengkap.
- Permintaan open interest 30 Apr sampai 2 Mei 2026 dan open interest spot: ditolak dengan pesan yang jelas.
- Browser: klik baris tabel mengganti jenis data di Data Downloader dan rincian riwayat; kalender, Belum ada, dan
  status unduhan tampil.

### Keputusan dan asumsi

- Arsip bulanan aggTrades tidak dipakai lagi; baris Monthly memecah bulan menjadi hari.
- ASUMSI: transaksi dan candle tetap boleh diunduh untuk tanggal holdout seperti sebelumnya (yang dibatasi
  pembacaannya oleh Simulasi dan backtest); hanya open interest yang ditolak saat diunduh. Ditanyakan ke pemilik.
- Riwayat menghitung ada atau tidaknya berkas, bukan kelengkapan isinya. Candle harian, funding, dan arsip opsi
  belum masuk riwayat.
- Yang tidak diperiksa: unduhan transaksi pasar spot sungguhan (hanya tes dengan arsip buatan), rentang transaksi
  panjang (ratusan hari), dan tampilan di layar sempit.

## Legenda chart Simulasi dirapikan (1 Jan 2027 dini hari)

Cabang `fix/sim-legend-tidy`. Permintaan pemilik: chart "terlihat messy", angka OHLC saat hover "menyesuaikan
warna candle", dan indikator "cukup tampilkan berapa angka settingsnya tidak perlu diskripsi / keterangannya".
Hanya tampilan; tidak ada strategi yang dijalankan, hitungan pengujian tetap 2.646.

- `assets/numora_live_chart.js`: `legendParts` dan `fillLegend` menulis O H L C hijau bila `close >= open`, merah
  bila tidak. Berlaku untuk semua chart lightweight (Simulasi, panel per jam dan per menit, Execution).
- `sim_view.build`: baris legenda punya `problem` (True = tidak digambar). Judul garis strategi memuat angka
  setting lipatan terakhir di layar (`_short_params`). Isi `detail` tidak diubah.
- `_sim_tab.py`: keterangan pindah ke tooltip nama indikator; hanya baris bermasalah yang menulis sebabnya
  (oranye). Panah lipat daftar indikator (`Sim_State.Legend_Open`, `toggle_legend`).
- `chart_indicators.GEX_MISSING`: kalimatnya kini dimulai dengan apa yang harus dijalankan. Sebabnya: pemilik
  membuka 18 Mei 2023 dan gamma tidak tampil. Di sandbox, sesudah `python scripts/sync_option_gex.py`, catatan
  T000023 trade 337 timeframe 1 menit menggambar 300 dari 300 titik net GEX, jadi dugaan terkuat arsip opsi belum
  diunduh di Mac (folder data tidak ikut git). Potret pertama arsip: 18 Mei 2023 pukul 09.00 WITA.
- Dicek di browser: OHLC berwarna, baris indikator pendek, baris gamma tanpa data berwarna oranye, lipatan
  menulis "4 indikator". Yang tidak dicek: candle merah lewat gerak kursor (hanya logika dan candle terakhir).

## Halaman Backtesting & Optimization (1 Jan 2027 dini hari)

Cabang `feat/backtest-page`, dibuat dari `fix/sim-legend-tidy` (merge sesudah PR legenda). Permintaan pemilik:
"langsung lanjut bagian backtesting dan optimization". Sebelumnya halaman ini kerangka kosong; mesinnya
(`cli.main`, `runner`, `walkforward`, `tracker`, `archive`, `report`) sudah ada sejak M4 dan TIDAK diubah.

- `_3_backtest_n_optimizing/run_form.py` (baru, logika murni): isian awal, pemeriksaan isian, penyusunan
  argumen untuk `cli.main`, dan `run` yang memanggil `cli.main` di bawah satu kunci. Halaman tidak punya jalur
  hitung sendiri, jadi angka di halaman sama dengan angka skrip. `Plan.command` = perintah terminal yang setara.
- `strategy_view.record_view` dan `run_rows` (baru): hasil satu catatan dan daftar riwayat. Catatan yang
  menyentuh holdout tidak pernah menampilkan angka. `risk_view.record_equity_chart` dipisah dari `equity_chart`.
- `_quant_core_visual/_3_backtest_n_optimizing/`: `Backtest_State` dan enam kartu (Pengujian, Setting dengan
  sub-tab, Jalankan, Hasil, Rincian, Riwayat pengujian). Tab Backtest dan Optimize berbagi isian.
- Gerbang tombol: jalankan hanya hidup sesudah "Periksa isian" lulus untuk mode itu DAN tanda paham dicentang;
  mengubah isian membatalkan keduanya. Satu klik = satu catatan tracker + satu arsip.
- Yang tidak bisa dari halaman: membuka holdout, `--rearchive`, `--no-archive`, `--out`, mengirim order.
- Tes: `tests/test_run_form.py` (42) dan `test_backtest_state.py` (10), semuanya pada store, tracker, dan arsip
  sementara; tracker proyek tidak disentuh.
- Dicek di browser (kedua tab): pesan hipotesis kosong, ringkasan dan perintah setara, tombol mati sebelum
  centang, status berjalan, hasil + checklist + kurva modal + laporan teks, grid 2x2 = 4 kombinasi dan 8 lipatan,
  PBO dan tabel lipatan, Lihat dan "Pakai isian ini" dari Riwayat, lima sub-tab Setting tanpa meluber, rentang
  holdout ditolak di layar. Tidak dicek di layar: mengganti strategi lewat pilihan, pasar spot, funding tetap,
  dan kegagalan karena riwayat funding tidak ada (keempatnya hanya lewat tes).

### Pengujian sandbox yang dibuang (diungkap apa adanya)

Untuk memeriksa halaman, lima pengujian dijalankan di sandbox lalu `research/` dikembalikan lewat git, sehingga
TIDAK masuk tracker. Semuanya `donchian_breakout` BTCUSDT futures 60 menit, bukan pencarian strategi:

| Pengujian | Berapa kali | Trade | Biaya | Hasil bersih | Putusan |
|---|---|---|---|---|---|
| Backtest 2024, tanpa funding | 1 | 263 | 1.230,62 USDT | -3,73% | BELUM LAYAK |
| Backtest 2024, funding historis | 2 (modul, halaman) | 263 | 1.293,53 USDT | -4,40% (drawdown 9,33%, p 0,6084) | BELUM LAYAK |
| Walk-forward 2022–2024, grid `entry_period` 20/55 x `atr_mult` 2/3 | 2 (modul, halaman) | 345 | 2.045,35 USDT | +12,20% (drawdown 13,77%, p 0,2344, terkoreksi 1,0000, PBO 0,34, 1 dari 2 periode positif) | BELUM LAYAK |

Hitungan resmi tetap 2.646 (25 catatan). Pertanyaan ke pemilik: apakah lima pengujian ini mau ikut dihitung.
Bila ya, hitungannya ditambah lewat catatan tracker di sesi berikutnya. Holdout tidak dibuka.

## Profil rentang tidak lagi menutupi chart (1 Jan 2027 pagi)

Cabang `fix/range-box-unobtrusive`. Permintaan pemilik: "di bagian profil rentang kotaknya menghalangi chart
lainnya, coba diatur agar tidak menghalangi ketika ditaruh". Hanya tampilan; hitungan pengujian tetap 2.646.

- `assets/numora_live_chart.js`: rentang yang sudah ditaruh tidak punya latar dan batang judul. Yang digambar
  (`rangeQuiet`): dua garis putus-putus setinggi profil (`rangeExtent`), pegangan kecil, dan garis 3 piksel di dasar
  panel. Bingkai penuh (`rangeFrame`) hanya saat kursor di pegangan (`held.rangeHot`), saat diseret, atau saat
  profilnya tidak ada (batang judul memuat sebabnya).
- Tepi hanya bisa dipegang setinggi profilnya; sebelumnya seluruh tinggi panel, sehingga menggeser chart di dekat
  tepi ikut menyeret rentang.
- Dicek di browser (T000023, 60 menit): menaruh rentang dengan menyeret, keadaan diam tanpa kotak, kursor di dasar
  rentang memunculkan batang judul, memindah dan melebarkan tetap bekerja, kursor di tepi di atas profil tidak
  mengubah kursor. Tidak dicek: panel per jam dan per menit (memakai berkas JS yang sama).

## Gamma per strike di chart Simulasi (1 Jan 2027 pagi)

Cabang `feat/gex-strike-profile` (di atas `fix/range-box-unobtrusive`). Pertanyaan pemilik, dengan gambar situs
gexstream: "setauku bentuk gamma exposure kayak gambar no 2 punya mu kok beda?". Jawabannya: yang sudah ada
adalah net GEX SEPANJANG waktu (satu angka per jam); gambar itu profil PER STRIKE pada satu saat. Datanya sama,
jadi tampilan per strike ditambahkan. Hanya tampilan; tidak ada strategi yang dijalankan, hitungan tetap 2.646.

- `io/option_store.py`: `strike_table` (GEX per strike per potret). Aturan kontrak dan rumus dipindah ke `_live`
  dan dipakai bersama `gex_table`, jadi jumlah semua strike = net GEX potret (ada tesnya). Tabel kontrak kosong
  kini tidak membuat `gex_table` gagal.
- `chart_indicators.py`: indikator `gex_strikes` "Gamma per strike (opsi Binance)", jenis baru `KIND_STRIKES`,
  kelompok Order flow, dengan kegunaan, cara baca, batasan. Isian: jarak strike terjauh (15%), lebar kolom (22%),
  saklar "Pisahkan call dan put", saklar "Lebarkan skala harga".
- `sim_view._gamma_strikes`: potret dipasangkan ke candle dengan `metrics_store.align` (potret terakhir sebelum
  candle tutup, umur paling lama satu candle atau satu jam). Dikirim sebagai `payload.strikes`.
- `assets/numora_live_chart.js`: batang mendatar di harga strike di sisi kanan panel harga, garis harga acuan,
  judul (waktu potret WITA, batang terpanjang, net semua strike), angka di batang terpanjang tiap sisi. Potret
  mengikuti kursor. `inspect().strikes` untuk pemeriksaan.
- Tes: 3 tes baru (`test_option_store.py`, `test_chart_indicators.py`, `test_sim_view.py`), tanpa jaringan.
- Dicek di browser dengan arsip nyata (T000023, 60 menit, lompat ke 20 Mei 2023): 225 potret untuk 300 candle;
  tampilan net, tampilan call dan put terpisah, skala harga melebar (13 strike terlihat, tanpa itu 5), kursor di
  candle 22 Mei mengganti potret, kursor di candle 16 Mei (sebelum arsip) menulis tidak ada potret.
- Tidak dicek: panel per jam dan per menit, dan potret yang dikumpulkan sendiri (REST opsi ditolak 451 dari
  sandbox). Titik-titik pada gambar situs itu tidak ditiru karena artinya tidak bisa dipastikan.
- Batasan tetap: arsip hanya 18 Mei sampai 23 Okt 2023, tanda hijau dan merah adalah konvensi, Binance hanya
  sebagian kecil pasar opsi BTC, belum pernah diuji sebagai sinyal; `gamma_exposure` tetap BLOCKED.

## Tombol unduh gamma opsi dan funding, "Unduh semua" (1 Jan 2027 siang)

Cabang `feat/download-option-funding` (di atas `feat/gex-strike-profile`). Permintaan pemilik: "buat kan fitur
tombol download untuk OI, gamma, dan funding". Open interest sudah bisa diunduh dari tab Data (PR unduhan
sebelumnya); gamma opsi dan funding sebelumnya hanya lewat skrip terminal. Tidak ada strategi yang dijalankan;
hitungan pengujian tetap 2.646.

### Yang selesai

- `io/sync_service.py`: jenis data baru `optionGex` dan `funding`; `data_spans` (rentang yang diunduh, murni);
  `run_option_job` memanggil `option_store.sync_gex`, `run_funding_job` memanggil `funding_store.sync_funding`
  bulan demi bulan supaya kemajuannya terlihat. Keduanya memakai papan tugas yang sama dengan candle dan tidak
  pernah melempar. `validate_data_request` menolak spot, rentang holdout, dan (gamma opsi) tanggal di luar arsip
  sebelum ada unduhan.
- `download_type` "full" = tombol "Unduh semua": open interest sejak 1 Sep 2020, gamma opsi 18 Mei sampai 23 Okt
  2023, funding sejak 1 Jan 2020 (sama dengan bawaan ketiga skrip), sampai kemarin UTC. Rentangnya dipecah dua di
  holdout, jadi holdout tidak pernah diminta. Tidak ada izin holdout yang bisa diberikan dari aplikasi.
- Funding sebelum holdout diambil dari arsip bulanan Binance Vision (checksum dicek), sesudah holdout dari REST
  publik `fundingRate`, karena arsip bulanan Desember 2026 memuat hari holdout.
- `io/data_coverage.py`: riwayat unduhan kini lima baris. Gamma opsi dihitung sampai akhir arsip (23 Okt 2023),
  bukan sampai kemarin. Funding disimpan satu berkas, jadi harinya dibaca dari kolom `funding_time` di
  `funding.parquet` dan `forward.parquet`; `holdout.parquet` tidak pernah dibuka.
- `numora_quant.py`: `POST /fast_api/download_vision` meneruskan dua jenis data baru ke tugasnya.
- Tab Data, kartu Data Downloader: pilihan jenis data bertambah `optionGex` dan `funding` (tombol Monthly dan
  Daily berlaku juga untuk keduanya), dan baris "Semua:" berisi tiga tombol: Open interest, Gamma opsi, Funding.
  Kartu tetap dua.
- 11 fungsi tes baru (23 kasus), semua tanpa jaringan.

### Dicek di browser dengan data nyata

- Tombol Gamma opsi: "0 hari ditulis, 147 hari sudah ada, 12 hari tanpa arsip di Binance". Dua belas hari itu
  (8 sampai 18 dan 25 Sep 2023) memang tidak ada di Binance, jadi tidak dianggap gagal.
- Tombol Funding: 76 bulan arsip (Jan 2020 sampai Apr 2026) terunduh dalam 117 detik, 6.936 kejadian ditulis.
  Bagian sesudah holdout (26 sampai 31 Des 2026) ditolak HTTP 451 dari sandbox dan dilaporkan sebagai "1 rentang
  gagal"; dari Mac pemilik REST futures selama ini bisa diakses, tetapi itu belum dicek untuk tombol ini.
- Tombol Open interest tidak diklik di browser (jalurnya sama dengan yang sudah ada, ditambah pemecahan rentang
  yang dites).

### Batasan

- Funding "Unduh semua" mengunduh ulang semua bulan tiap kali diklik (sekitar 2 menit), karena `sync_funding`
  tidak punya daftar bulan yang sudah lengkap.
- Gamma opsi tetap hanya arsip 2023; potret baru tetap lewat `scripts/collect_option_gex.py` di Mac.

## Halaman Trade Evaluation: sesi demo dan akun asli (1 Jan 2027 siang)

Cabang `feat/trade-evaluation`. Permintaan pemilik: "buatkan trade evaluation baik yang demo maupun yang asli".
Pemilik sedang di perjalanan, jadi keputusan kecil diambil sendiri dan ditulis sebagai asumsi di bawah. Tidak ada
strategi yang dijalankan; hitungan pengujian tetap 2.646.

### Yang selesai

- Logika murni baru di `_quant_core_calculation/_5_evaluation/` (tanpa Reflex dan Plotly):
  - `trade_log.py`: pemuat sesi engine (`trades.jsonl`, `journal.jsonl`, `state.json`, `orders.jsonl`), pembaca
    berkas riwayat trade (CSV, XLSX lewat pustaka bawaan, JSON `userTrades`), penyusun isian menjadi trade
    (posisi dari kosong sampai kosong, isian pembalik dipecah), dan simpanan impor di `runtime/real/`.
  - `report.py`: ringkasan (hasil bersih, biaya, profit factor, R, rentetan rugi, penurunan, uji t), saringan,
    rincian per hari/jam/sisi/alasan keluar/simbol/bulan, sebaran R, kurva, eksekusi, kesimpulan tertulis.
  - `view.py`: isi layar sebagai teks siap tampil untuk kedua sumber.
- Halaman `/terminal/evaluation` (sebelumnya kerangka kosong) dengan enam kartu: Sumber, Ringkasan, Biaya dan
  eksekusi, Kurva hasil, Rincian, Daftar trade. Sumber dipilih lewat saklar "Sesi demo" / "Akun asli".
- Persen pada tabel Rincian memakai satu warna dengan kepekatan; nilai tertinggi paling pekat, tidak ada merah.
- Kesimpulan tertulis berubah mengikuti angka dan tidak pernah menyatakan strategi layak atau menguntungkan.
- Panduan: `docs/TRADE_EVALUATION.md`.
- `pyproject.toml`: pengecualian lint dan format untuk `_5_evaluation/index.py` dihapus karena berkasnya ditulis
  ulang mengikuti aturan.

### Pemeriksaan

- 45 tes baru (33 hitungan + 8 isi layar + 4 keadaan halaman), tanpa jaringan, hanya menulis ke folder sementara.
- Dicek di browser sandbox: sesi buatan 48 trade dengan catatan order bursa (semua kartu, tab Rincian, kurva)
  dan impor berkas CSV contoh lewat kotak impor (2 trade selesai, 1 posisi terbuka, fee BNB dilaporkan), isian
  modal awal, perpindahan sumber. Data contoh dihapus sesudahnya.

### Yang belum atau tidak diuji

- Berkas ekspor sungguhan dari situs Binance belum pernah dicoba. Nama kolomnya tidak ada di dokumentasi resmi;
  pembaca menerima nama resmi `userTrades` dan nama ekspor yang umum.
- Sesi Demo Trading sungguhan (dengan `orders.jsonl` dari Mac pemilik) belum dicoba; yang diuji catatan buatan
  berbentuk sama.
- Funding akun asli tidak dihitung (tidak ada di berkas riwayat trade). Impor riwayat pendapatan belum dibuat.
- Fee yang dibayar dengan BNB tidak dikonversi ke USDT.

### Keputusan dan asumsi

- "Akun asli" dibaca dari berkas yang diimpor, bukan dari API, karena aturan proyek melarang API key asli dan
  engine belum punya mode uang sungguhan. Ini asumsi; bila pemilik ingin tarikan otomatis, perlu izin eksplisit
  dan kunci khusus baca di Mac pemilik.
- Hasil sesi demo adalah hasil akun paper; isian bursa simulasi hanya dipakai untuk mengukur selisih eksekusi.
- Uji t memakai return per trade bila ada (sesi engine), selain itu hasil bersih per trade (akun asli).
- Hari pada rincian dimulai 08.00 WITA; jam masuk ditampilkan dalam WITA.

## Snapshot trade di halaman Trade Evaluation (1 Jan 2027 malam)

Cabang `feat/evaluation-snapshot`. Permintaan pemilik: "tolong tambahkan snapshot, posisi dan 1 Day candle itu,
gunakan chart simulasi; jadi setiap ada trade position dia munculkan 1 hari itu, posisi pemasangan dan lokasi
takeprofit dan stoplossnya". Tidak ada strategi yang dijalankan; hitungan pengujian tetap 2.646.

### Yang selesai

- `_5_evaluation/snapshot.py` (murni): jendela satu hari (08.00 WITA sampai 08.00 WITA besoknya, diperpanjang
  sampai hari keluar, paling banyak 7 hari), candle pada timeframe bebas 1 sampai 1440 menit, dan kiriman ke chart
  berbentuk sama dengan chart Simulasi (kotak posisi, penanda masuk dan keluar dari `sim_view`).
- Candle sesi demo diambil dari catatan sesi itu sendiri (`bars.jsonl` atau `base.jsonl`). Candle akun asli
  diambil dari store 1 menit lewat pemeriksaan holdout yang sama dengan chart Simulasi.
- Trade sesi sekarang membawa `stop` dan `take_profit` dari `trades.jsonl` ke bentuk trade bersama.
- Kartu keenam menjadi "Snapshot dan daftar trade": chart di atas, rincian trade di bawahnya, lalu tabel. Klik
  baris tabel = gambar trade itu; baris terpilih diberi latar. Tetap enam kartu.
- Saklar "Zoom roda mouse" bawaannya mati (roda mouse menggulir halaman).

### Pemeriksaan

- 17 tes baru (12 hitungan + 5 keadaan halaman), tanpa jaringan, hanya menulis ke folder sementara.
- Dicek di browser sandbox dengan sesi buatan (candle acak, 6 trade, sebagian dengan take profit): kotak posisi,
  area stop dan take profit, klik baris, ganti timeframe ke 5 menit, tombol Otomatis. Data contoh dihapus.
- Akun asli dicek di browser dengan berkas buatan dua trade: hari di dalam holdout ditolak dengan pesan, hari
  yang belum ada di store meminta unduhan. Saklar zoom roda mouse menyala dan chart digambar ulang.

### Yang belum atau tidak diuji

- Snapshot akun asli belum dicek di browser dengan candle store sungguhan (diuji lewat tes dengan store
  sementara). Sesi Demo Trading sungguhan dari Mac pemilik juga belum.
- Stop yang digeser di tengah trade tidak digambar; yang digambar stop dan take profit awal.

### Keputusan dan asumsi

- "Snapshot" dibuat sebagai satu chart yang berganti mengikuti trade terpilih, bukan galeri banyak chart kecil.
  Ini asumsi; galeri bisa ditambahkan bila pemilik menginginkannya.
- Trade akun asli yang harinya di dalam holdout tidak digambar, karena aturan proyek melarang candle holdout
  dibaca di luar evaluasi final. Angka dan tabelnya tetap tampil.
- Indikator dan profil (TPO, Volume Profile, Footprint) tidak dipasang di snapshot; yang digambar candle, volume,
  dan posisi.

## Perbaikan: GMM dan prediksi volatilitas gagal karena berkas tahunan di folder 1 menit (1 Jan 2027 malam)

Laporan pemilik: tombol Jalankan di tab ML (Gaussian Mixture) berhenti dengan
`Gagal: time data "2026" doesn't match format "%Y-%m-%d"`.

- Penyebab: saat chart Research membuka hari yang masih berjalan, `chart_loader._download` menyimpan candle
  1 menit lewat `ParquetStore.upsert`, yang memecah berkas per tahun. Hasilnya `futures/1m/2026.parquet` dan
  `2027.parquet` di samping berkas harian `YYYY-MM-DD.parquet`. `gmm_store.build_features` dan
  `vol_store.build_days` menganggap setiap berkas di folder itu satu session dan memakai nama berkas sebagai
  tanggal, sehingga muncul "tanggal" bernama `2026`.
- Perbaikan: fungsi baru `parquet_store.daily_files(folder)` hanya mengembalikan berkas `YYYY-MM-DD.parquet`;
  GMM dan prediksi volatilitas memakainya. Baris `2026` yang telanjur masuk cache fitur dibuang sendiri saat
  dijalankan lagi (cache dicocokkan ke daftar berkas harian). Tidak ada rumus fitur yang berubah.
- Pembaca lain sudah aman dan tidak diubah: `read_range`, Seasonal, dan navigator bulanan membuang candle ganda
  per waktu; `kline_store`, chart Simulasi, cakupan data, dan kemiripan profil hanya membaca nama bertanggal.
- Tidak diubah: pemuat chart tetap menulis berkas tahunan di folder 1 menit. Memindahkannya ke berkas harian
  butuh kolom lengkap (`close_time`, `quote_asset_volume`, dan lainnya) yang tidak dibawa `BinanceAPI.fetch_klines`;
  menulis berkas harian berkolom kurang berisiko merusak `sync_klines`. Dicatat di "Utang dan risiko".
- Tes: +2 (GMM harian dan intraday dengan berkas tahunan serta cache lama yang tercemar; prediksi volatilitas).
- Belum dicek di Mac pemilik. Tidak ada pengujian strategi, holdout tidak dibuka, tidak ada order.

## Tombol "Pantau pasar live" di halaman Execution (1 Jan 2027 malam)

Keluhan pemilik: tidak bisa melihat pasar live saat ini, dan pilihan sesi hanya berisi `tn1`, `tn2`, `coba1`,
`demo` yang tidak jelas artinya. Sebabnya: halaman Execution hanya menampilkan sesi yang dijalankan dari
terminal, dan tidak ada sesi yang sedang berjalan. Sesi-sesi itu sisa uji 30-31 Des dan sudah berhenti.

Yang dibuat:

- Mode `watch` di `scripts/run_live.py` (`_run_watch` di `cli.py`): mesin paper yang sama, dengan strategi
  kosong (`pantau_pasar`, sinyal selalu nol). Sesi bawaan `pasar`, candle 1 menit, riwayat 3 hari, data publik
  tanpa kunci. Tidak ada posisi dan tidak ada order. Catatannya ditulis ke
  `runtime/live/pasar/watch_tracker.jsonl`, BUKAN ke test tracker proyek, sehingga hitungan pengujian tetap
  2.646. `--strategy` dan `--tf` kini opsional di parser dan tetap diwajibkan untuk mode lain.
- `watch.py`: mulai, keadaan, dan berhenti proses pantau (pid dan log di `runtime/watch/`).
- Halaman Execution: tombol "Pantau pasar live" / "Hentikan pantau", catatan di bawah tombol (sedang mulai,
  gagal beserta alasannya, dihentikan), lencana "Pantau pasar: tanpa strategi, tanpa order", dan baris
  penjelasan di kartu "Tentang halaman ini".

Tes: 8 kasus mode watch di `test_live_cli.py`, 6 di `test_watch.py` (proses sungguhan berupa skrip Python
kecil), 6 di `_quant_core_visual/_4_execution_n_paper_trade/tests/test_execution_watch.py`.

Dicoba di browser (sandbox): tombol ditekan dengan perintah asli, Binance menolak (HTTP 451) dan alasannya
tampil di bawah tombol; tombol ditekan dengan candle buatan sebagai pengganti Binance, sesi `pasar` terpilih
sendiri, chart bergerak, lalu "Hentikan pantau" menghentikan prosesnya.

BELUM teruji: terhadap server Binance asli, dan di Mac pemilik. Kartu akun di sesi pantau masih menampilkan
akun tiruan yang tidak terpakai.

Tidak ada pengujian strategi baru, holdout tidak dibuka, tidak ada order, tidak ada API key.

## Indikator di chart live Execution (2 Jan 2027 dini hari)

Permintaan pemilik: chart live juga diberi indikator, "semua yang ada di research".

Yang dibuat:

- `sim_view.draw_items`: putaran indikator dipindah keluar dari `build` menjadi fungsi sendiri (Move, Don't
  Rewrite). Chart Simulasi memanggilnya seperti sebelumnya; 82 tes Simulasi tetap lulus tanpa diubah.
- `_4_execution_n_paper_trade/live_indicators.py`: menyusun candle sesi (yang tutup dan yang berjalan) menjadi
  tabel untuk `draw_items`, daftar indikator untuk chart live, hitungan ringan untuk kiriman tiap detik, dan
  pembersihan simpanan browser. `session_view.minute_rows` memberi candle dasar 1 menit untuk profil session.
- Halaman Execution: tombol Indikator, legenda dengan ikon mata, gerigi, dan hapus, panel setting mengambang
  (Kegunaan, Cara baca, Batasan), kotak pilih. Komponennya dipakai ulang dari `_sim_tab.py` (diberi parameter
  state dan nomor chart). Daftar indikator disimpan di browser (`numora_live_indicators_v1`).
- `assets/numora_live_chart.js`: `update` menerima `overlay_tail` (ekor tiap garis) dan `ranges`.

Tersedia 14 indikator bawaan (EMA, SMA, VWAP, ATR, Bollinger, Donchian, realized volatility, momentum, RSI,
Aggression, CVD, rasio taker, profil session tata letak Research, level session kemarin) ditambah skrip pemilik.
Tidak disertakan beserta alasannya: OI, rasio long/short, gamma exposure (butuh arsip unduhan), garis strategi
(butuh catatan pengujian), profil rentang (alat seret belum dibawa ke chart live), dan volume, delta, VP, TPO
harian (sudah ada sebagai saklar).

Tes: 7 kasus di `test_live_indicators.py`, 8 di `test_execution_indicators.py`.

Dicoba di browser (sandbox) dengan sesi demo sebagai pengganti Binance: EMA, RSI, Aggression, CVD, profil
session, VWAP, dan skrip zigzag dipasang; nilai legenda berubah tiap detik; titik garis bertambah bersama candle;
sembunyikan, ubah periode, hapus bekerja; daftar kembali setelah halaman dimuat ulang.

BELUM teruji: terhadap candle Binance asli (sandbox ditolak HTTP 451) dan di Mac pemilik.

Batasan: indikator dihitung dari candle yang dimuat chart; profil session butuh candle dasar 1 menit; dengan
skrip yang menggambar, chart dibangun ulang sekali per candle dasar.

Tidak ada pengujian strategi baru (hitungan tetap 2.646), holdout tidak dibuka, tidak ada order, tidak ada API key.

## Hitung mundur candle di chart live (2 Jan 2027 dini hari)

Permintaan pemilik: "tolong dikasih count down juga mengikuti timeframe seperti trading view".

- `assets/numora_live_chart.js`: label sisa waktu sampai candle berjalan tutup, di sumbu harga tepat di bawah
  label harga terakhir (sewarna dan selebar label itu). Digambar lewat `priceAxisViews` primitive seri candle;
  angkanya dihitung browser tiap 250 milidetik dari jam komputer dan `chart_seconds`. Fungsi murni
  `countdownSeconds` dan `countdownText` diekspor untuk tes.
- Execution `_states.py`: saklar `Show_Countdown` (bawaan menyala) dan `payload.countdown`, yang hanya benar bila
  keadaan sesi Berjalan. Dikirim di tiap kiriman, jadi padam begitu sesi berhenti.
- Execution `index.py`: saklar "Hitung mundur candle" di kartu Setting chart.
- Chart Simulasi tidak berubah (tidak mengirim `countdown`, jadi tidak ada label).

Tes: 5 kasus di `test_execution_countdown.py` (12 contoh rumus lewat node).

Dicoba di browser (sandbox) dengan sesi demo berkecepatan waktu nyata: timeframe 5 menit dan 15 menit cocok
dengan jam, saklar mematikan dan menyalakan label. BELUM teruji terhadap candle Binance asli (sandbox ditolak
HTTP 451) dan di Mac pemilik.

Tidak ada pengujian strategi baru (hitungan tetap 2.646), holdout tidak dibuka, tidak ada order, tidak ada API key.

## Indikator profil, CVD candle, garis open session, simpan di chart live (2 Jan 2027 dini hari)

Permintaan pemilik (2 Jan 2027 01.13 sampai 01.34 WITA): setting chart live dibuat seperti Simulasi, CVD berupa
candle (juga di Simulasi), garis open session, setting bisa disimpan, tombol "Setting" diganti nama menjadi
"Indikator profil" di Research, Simulasi, dan live, baris Setting chart di atas chart, kartu Indikator chart dan
Order flow dihapus, volatilitas ML menjadi "Indikator ML". Pekerjaan ini hanya tampilan: tidak ada pengujian
strategi (hitungan tetap 2.646), holdout tidak dibuka, tidak ada order, tidak ada API key.

### Yang dikerjakan

- `chart_indicators.cvd_candles`: OHLC CVD per candle chart. Buka = CVD sebelum candle, tutup = CVD sesudahnya
  (sama dengan garis lama), tinggi dan rendah dari jalur delta candle 1 menit bila lengkap; bila tidak lengkap
  sumbu tidak dikarang.
- `sim_view.session_opens` dan saklar `open_line` di indikator profil session (bawaan mati): garis putus-putus di
  harga buka tiap session. Warna dihitung chart dari penutupan: hijau bila di atas atau sama dengan buka, merah
  bila di bawahnya. Profil session yang semua bagiannya mati tidak dihitung, jadi garis ini tidak butuh profil.
- `assets/numora_live_chart.js` (dipakai chart Simulasi dan live): seri candle untuk CVD dan lapisan garis open
  session.
- Halaman Execution: tiga kartu lama (Setting chart, Indikator chart, Order flow) diganti bar tombol + baris Setting
  chart di atas chart, dock "Indikator profil" enam kartu (Footprint, TPO, Volume Profile, Volume Delta, CVD,
  Umum), dan panel "Indikator ML". Profil session di live mulai dari semua bagian mati.
- Simpan di live mengikuti pola Research: Simpan otomatis (bawaan menyala), Simpan, Reset; ditambah simpanan
  bernama di `runtime/settings/live_chart_sets.json` (modul baru `live_presets.py`).
- Simulasi: tombol dan judul dock menjadi "Indikator profil", saklar "Garis open session" di kartu Umum, tombol
  Simpan di kepala dock. Research: tombol dan judul dock menjadi "Indikator profil".

### Bukti

- Tes baru: `_2_strategy/tests/test_cvd_candles.py`, `_4_execution_n_paper_trade/tests/test_live_presets.py`,
  `_quant_core_visual/_4_execution_n_paper_trade/tests/test_execution_dock.py`, dan tambahan di
  `test_sim_view.py`. Seluruh rangkaian tes, ruff, dan mypy lulus.
- Uji browser di sandbox dengan sesi demo (candle buatan): dock enam kartu, CVD candle, garis open session,
  simpan otomatis bertahan setelah muat ulang, simpanan bernama tersimpan dan dimuat lagi.

### Batasan dan asumsi

- Belum dicoba terhadap Binance asli (sandbox ditolak HTTP 451) dan belum di Mac pemilik.
- Tabel footprint session belum ada di chart live (ditambahkan di bagian 2 di bawah). Session yang awalnya tidak
  ada di data tidak bergaris open.
- Tombol "Setting" di tab ML Research (setting model, bukan setting chart) sengaja tidak diganti nama.
- "Indikator ML" baru ada di halaman live (sesi berjalan). Area volatilitas per session di chart Simulasi dan
  Research BELUM dibangun; itu menampilkan tebakan untuk hari historis sehingga harus dipastikan walk-forward dan
  tidak pernah memuat rentang holdout.
- Tiket order manual (Long/Short, size, Limit/Market) BELUM dibangun. Halaman Execution hanya penampil; engine
  belum punya jalur order manual dan tidak ada mode uang asli. Butuh keputusan pemilik: target akun (akun tiruan,
  Binance Demo Trading, atau uang asli) dan jenis order (NEEDS_OWNER_DECISION).

## Profil berjarak, footprint dinamis, developing Bull dan Bear (2 Jan 2027 dini hari, bagian 2)

Permintaan pemilik (2 Jan 2027 01.42 sampai 01.46 WITA): tabel footprint session menutup candle session
berikutnya, minta diberi jarak, juga untuk Volume Profile, Delta, dan TPO; saklar menyatu atau berjarak; footprint
statis atau dinamis seperti Research; developing Volume Profile Bull dan Bear; berlaku di chart Simulasi, live, dan
demo; setting chart disamakan. Pekerjaan ini hanya tampilan: tidak ada pengujian strategi (hitungan tetap 2.646),
holdout tidak dibuka, tidak ada order, tidak ada API key.

### Yang dikerjakan

- Indikator profil session (`chart_indicators`) mendapat lima parameter, semuanya bawaan mati: `dev_vp_bull`,
  `dev_vp_bear`, `fp_dynamic`, `gap`, `gap_bars` (2 sampai 50, bawaan 12). Teks pilihan dan catatan bersama
  (`SESSION_CHOICES`, `FP_STYLE_NOTE`, `LAYOUT_NOTE`, `DEV_SIDE_NOTE`) ditaruh di sini supaya dock Simulasi dan
  dock live menjelaskan hal yang sama.
- `live_profile.range_profile(dev_split=...)` meneruskan ke `Segmented_TPO(dev_split=True)` (kode Research, tidak
  diubah) dan mengembalikan garis `vpbull_*` dan `vpbear_*`.
- `sim_view.session_gap` menentukan lebar jarak dan bagian yang menempatinya; payload chart membawa
  `options.session_gap`, dan tiap profil membawa `show.gap`, `show.gap_parts`, `show.fp_dynamic` hanya bila
  menyala (payload lama tidak berubah bila semuanya mati).
- `assets/numora_live_chart.js`: ruang kosong dibuat dari slot tanpa data di sumbu waktu sesudah candle terakhir
  tiap session (`withGaps`), profil dan tabel footprint digambar di petaknya (`gapSlots`, footprint dua bagian),
  ruang kanan chart mengikuti lebar jarak (`rightRoom`), gaya footprint dinamis, garis developing Bull dan Bear.
  Chart live menyusun ulang slot saat candle pertama session baru masuk.
- Dock Simulasi dan dock live: pilihan Gaya (Statis, Dinamis), saklar Developing Bull dan Developing Bear, bagian
  Tata letak profil (Menyatu, Berjarak, Lebar jarak). Dock live juga mendapat tabel footprint session (Show
  Session), yang sebelumnya hanya ada di Simulasi. Tetap enam kartu.

### Bukti

- Tes baru di `test_sim_view.py` (developing Bull dan Bear tanpa look-ahead dan sama dengan hitungan Research,
  jarak bawaan mati, gaya footprint), `test_strategy_sim.py` (dock Simulasi), `test_execution_dock.py` (dock live,
  payload, dan fungsi chart lewat node: slot kosong, pembagian petak, ruang kanan). Seluruh rangkaian tes, ruff,
  dan mypy lulus.
- Uji browser di sandbox: chart Simulasi (catatan T000023) dan chart live (sesi demo, candle buatan). Mode Berjarak
  menaruh profil dan tabel footprint berangka di ruang kosong tanpa menutup candle; Menyatu sama dengan tampilan
  lama; Dinamis tergambar; tombol Tampilkan semua, Perbesar, dan Ke candle terakhir mempertahankan ruang kanan;
  pergantian session ditiru dengan kiriman buatan dan slotnya tersusun ulang; tidak ada galat JavaScript.

### Batasan dan asumsi

- Belum dicoba terhadap Binance asli (sandbox ditolak HTTP 451) dan belum di Mac pemilik. Pergantian session di
  chart live hanya diuji dengan kiriman tiruan, bukan dengan menunggu 08.00 WITA.
- Jarak dalam satuan candle, jadi lebarnya di layar ikut zoom. Bila petaknya sempit, angka footprint tidak ditulis
  dan muncul petunjuk "perlebar jarak".
- Footprint bawaan Statis (tampilan yang sudah ada); Research bawaannya dinamis. Satu pilihan gaya untuk segment
  dan session.
- Developing Bull dan Bear selalu dari candle 1 menit (arah candle), bukan dari data transaksi.
- Panel per jam dan per menit, profil rentang buatan sendiri, dan profil harian ringkas di chart live tidak ikut
  mode berjarak.
- Dock Simulasi dan dock live masih dua implementasi dengan kartu, label, dan teks yang sama; belum satu komponen.
- Masih BELUM dibangun dari permintaan malam ini: "Indikator ML" di chart Simulasi dan Research, dan tiket order
  manual (NEEDS_OWNER_DECISION: target akun dan jenis order).

## Audit gap penyelesaian (1 Jan 2027 malam)

Cabang `docs/completion-audit`, hanya dokumen. Permintaan pemilik: audit gap pada `main` terbaru tanpa mengulang
fitur, tanpa indikator baru, tanpa mengubah kode sebelum disetujui. Tidak ada strategi yang dijalankan, tidak ada
order, holdout tidak dibuka. Sumber bukti: kode dan tes di `main` @ `8a5c7b9`, `research/test_tracker.jsonl`,
dan folder `runtime/live/` serta store data di Mac pemilik yang DIBACA SAJA (tanpa perintah jaringan dari Mac).

### 1. Status empat hal terhadap layanan asli

| Hal | Status | Bukti |
|---|---|---|
| Demo Trading end-to-end | SEBAGIAN terbukti | `runtime/live/tn2/orders.jsonl` di Mac (23 baris): `intent` 2, `result` FILLED 2, `reconcile` ok 2, `stop` NEW 2, `stop_triggered` 2, `stop_filled` 2. Tracker T000024 (`tn1`) dan T000025 (`tn2`). Tidak ada sesi testnet sesudah 31 Des 2026 |
| Stop pelindung lewat Algo Order API | TERBUKTI untuk pasang dan terpicu | `tn2`: `algo_id` 1000000350934455 dan 1000000350975010, status `NEW` lalu `FINISHED`; isi stop 48.813,30 (pemicu 48.845,60; 6,6 bps) dan 48.967,90 (pemicu 48.966,40; 0,3 bps). Kode: `binance_signed.place_stop`; tes `test_binance_signed.py` (bursa tiruan). Stop kedua tercatat selesai 6,3 jam sesudah terpasang, pada detik yang sama dengan dua baris `kejadian sudah basi (candle yang dikejar setelah sesi mati)`: cermin baru mengetahuinya saat mengejar, jadi stop bursa menutup posisi ketika proses di Mac tidak berjalan. Waktu terpicu sebenarnya di bursa tidak tercatat. BELUM terbukti: batal stop (`cancel_stop`) dan take profit |
| Pengumpul potret opsi terkini | BELUM terbukti | `option_store.fetch_snapshot`, `collect_snapshot`; tes `test_option_store.py` baris 356 sampai 441 (jawaban tiruan). Sandbox: `eapi` HTTP 451. Mac: `option/eoh/` berakhir `2023-10-23.parquet`, 147 berkas, tidak ada potret baru |
| Funding sesudah holdout | BELUM terbukti | `funding_store._parts` menulis bagian ini ke `forward.parquet`; `sync_service.run_funding_job` memakai REST untuk rentang sesudah holdout; tes `test_sync_service.py:555`. Sandbox: HTTP 451 (tercatat di bagian tombol unduh). Mac: folder funding hanya berisi `funding.parquet` |

Hal di `tn2` yang belum tercatat sebelumnya: selisih waktu order 60,8 dan 62,9 detik (sebelum PR #46); selisih
isian masuk +6,3 dan +2,2 bps; stop kedua baru terpasang 13,8 detik sesudah order masuk (yang pertama 0,2
detik), sebabnya belum diketahui. Semua angka uang simulasi dan bukan bukti apa pun tentang strategi (2 trade).

Temuan sampingan di Mac: `main` lokal `ahead 1, behind 3`. Commit lokal `4d13106 ok` memuat teks `git pull` yang
terketik di docstring `bollinger` (`features/incremental/batch.py`) dan `funding.parquet` yang ditulis ulang
(101.990 menjadi 101.988 byte). Tidak diubah; cara merapikannya ada di `docs/OWNER_VERIFICATION.md`.

Hasil uji pemilik (`docs/OWNER_VERIFICATION.md`), dicatat sesudah tabel di atas ditulis:

- **Bagian 1, funding sesudah holdout: LULUS** (1 Jan 2027, 21.14 WITA, Mac pemilik, tanpa kunci). Perintah:
  `python scripts/sync_funding.py --start 2026-12-26 --end 2026-12-31 --source rest`. Keluaran: `count` 18 (3
  kejadian per hari x 6 hari), `dugaan_lubang_ms` kosong. Berkas `forward.parquet` (2.852 byte) muncul di folder
  funding; `funding.parquet` tidak ditulis perintah ini (jam ubahnya 21.05, sebelum perintah). Rentangnya seluruhnya sesudah holdout, jadi holdout tidak
  dibuka. Ini data, bukan pengujian strategi: hitungan tetap 2.646. Deskripsi enam hari itu (bukan sinyal, bukan
  klaim): rata-rata 0,0056% per 8 jam, 17 dari 18 kejadian positif, terbesar 0,01%.
  Yang terbukti: jalur `funding_store._rest` dan pemisahan berkas `_parts`. Yang belum: tombol Funding di tab
  Data (`run_funding_job`) untuk rentang yang sama.
- **Bagian 2, pengumpul potret opsi: LULUS** (1 Jan 2027, 21.18 WITA, Mac pemilik, tanpa kunci). Perintah:
  `python scripts/collect_option_gex.py`. Keluaran: `2027-01-01 21.18 WITA | 560 kontrak | net GEX +0.41 juta |
  total GEX 31.10 juta USDT per 1% | call wall 51,000 | put wall 48,000`. Berkas baru:
  `option/eoh/2027-01-01.parquet` (39.038 byte) dan `option/gex_1h/2027-01-01.parquet` (6.852 byte); sebelumnya
  folder itu berakhir di 2023-10-23. Yang terbukti: `option_store.fetch_snapshot` terhadap REST `eapi` asli dan
  `append_snapshot`. Yang belum: mode berulang `--every` dan tampilan potret ini di chart Simulasi. Satu potret
  bukan riwayat: gamma tetap hanya untuk dilihat dan tetap BLOCKED sebagai sinyal.
- Commit lokal `ok` di Mac sudah dibuang pemilik (`git reset --hard origin/main`, 21.18 WITA): `git status -sb`
  menampilkan `## main...origin/main` dan `funding.parquet` kembali ke versi GitHub (101.990 byte). Salah ketik
  di `batch.py` tidak pernah sampai ke GitHub.
- Sisa `docs/OWNER_VERIFICATION.md`: bagian 3 (sesi Demo Trading `tn3`, +1 pengujian) menunggu keputusan pemilik.

### 2. Matriks risk engine: spesifikasi dibanding kode dan tes

Sumber spesifikasi: `docs/blueprint/03_PILAR_2_5_ROADMAP.md` (Risk Manager, Decay Detection) dan
`docs/RISK_ENGINE.md`. Tercantum di blueprint atau katalog tidak dihitung sebagai ada; yang dihitung hanya
fungsi yang bisa dipanggil dan punya tes.

| Komponen | Sudah | Belum | Bukti |
|---|---|---|---|
| Aturan pra-order | Risiko per trade, batas rugi harian, drawdown, leverage total dan per simbol, jumlah posisi, trade per session, rugi beruntun, jarak stop minimum, kill switch | Angka bawaan masih asumsi | `_2_strategy/risk/engine.py`, `models.RiskConfig` (12 isian); `test_risk_engine.py` (91 fungsi tes, 132 kasus) |
| VaR / ES | Tidak ada | Seluruhnya: historis, parametrik, Monte Carlo, ES | Tidak ada fungsi VaR atau ES di repo. Yang mirip: persentil hasil akhir dan drawdown Monte Carlo (`monte_carlo.QUANTILES`, `risk_view`), yaitu sebaran hasil SELURUH deret trade, bukan rugi satu hari pada tingkat keyakinan tertentu |
| Stress test | Tidak ada | Seluruhnya (skenario gap, lonjakan biaya, rugi beruntun terburuk yang dipaksakan) | Tidak ada kode maupun tes |
| Block bootstrap | Blok melingkar atas return per trade, panjang blok bawaan atau diisi; dipakai tab Risk | Bootstrap atas return harian; selang kepercayaan Sharpe atau hasil bersih | `monte_carlo.simulate(method="block")`, `default_block`; `test_monte_carlo.py` (46 fungsi tes, 129 kasus, mis. `test_block_paths_are_contiguous_circular_runs`); `risk_view.py:184` |
| Alokasi portofolio | Sama rata, HRP, varians minimum; kontribusi risiko; kurva gabungan | Belum pernah dipakai pada strategi nyata (tab kosong: butuh dua LAYAK); tidak tersambung ke ukuran order live; Kelly tidak ada | `_3_backtest_n_optimizing/portfolio.py` (`calculate`, `select_candidates`), `portfolio_view.py`; `test_portfolio.py` (12 fungsi tes, 23 kasus) |
| Risiko likuidasi | Hanya batas leverage | Harga likuidasi, margin pemeliharaan, jarak stop terhadap harga likuidasi | `risk/engine.py:419-420` (`max_leverage`, `symbol_leverage`; 3 tes leverage). Dinyatakan tidak dimodelkan di `docs/RISK_ENGINE.md:203`, `_3_backtest_n_optimizing/engine.py:13`, `paper.py:7` |
| Monitoring drift | Angka deskriptif per sesi: selisih isian, jeda order, fee dibanding model | Perbandingan otomatis live dibanding backtest, uji sebaran (KS), Sharpe bergulir, alarm | `_5_evaluation/view.py::_session_execution` hanya menampilkan; tidak ada ambang atau peringatan |

### 3. Lima pelaksanaan saat memeriksa halaman Backtest (PR #61)

Catatan lama (bagian "Pengujian sandbox yang dibuang") TIDAK diubah. Daftar di bawah mencatat pelaksanaannya
satu per satu; semuanya 1 Jan 2027 dini hari WITA di sandbox, `donchian_breakout` BTCUSDT futures 60 menit, data
sampai 2024, lalu `research/` dikembalikan lewat git sehingga tracker tidak berubah.

| No | Jalur | Konfigurasi | Hasil dilihat | Sama persis dengan |
|---|---|---|---|---|
| X1 | modul | Backtest 2024, tanpa funding | ya (263 trade, -3,73%) | - |
| X2 | modul | Backtest 2024, funding historis | ya (263 trade, -4,40%) | - |
| X3 | halaman | Backtest 2024, funding historis | ya | X2 |
| X4 | modul | Walk-forward 2022 sampai 2024, grid 2x2 | ya (345 trade, +12,20%, PBO 0,34) | - |
| X5 | halaman | Walk-forward 2022 sampai 2024, grid 2x2 | ya | X4 |

Usul aturan klasifikasi (BELUM berlaku; menunggu pemilik):

1. **Pengujian** = pelaksanaan pada data pasar asli yang angkanya dilihat. Dihitung, dicatat di tracker SEBELUM
   dijalankan. Satu walk-forward tetap 1 (aturan sementara M4).
2. **Ulangan identik** = konfigurasi, data, dan hasil sama persis dengan pelaksanaan lain. Dihitung 0, tetapi
   dicatat. Preseden: T000013 (perintah `parity` terjalankan dua kali) dan jalan ulang untuk arsip.
3. **Uji jalur** (memeriksa perangkat lunak) wajib memakai data buatan atau store sementara, sehingga tidak ada
   angka strategi yang terlihat; dihitung 0. Bila terpaksa memakai data asli, ia jatuh ke butir 1.
4. **Diagnostik** atas trade yang sudah tercatat (Monte Carlo, PBO, hitungan kemunculan sinyal) dihitung 0
   selama tidak dipakai memilih strategi atau parameter.
5. Pelaksanaan yang dibuang tetap dicatat di tracker dengan jenis tersendiri (usul: `discarded`) dan catatan
   "hasil dibuang, tidak dipakai memilih apa pun", supaya hitungan tidak bergantung pada dokumen ini.

Penerapan ke lima pelaksanaan di atas: X1, X2, X4 = pengujian (3); X3, X5 = ulangan identik (0). Usul: tambah 3
ke keluarga `setup 1 jam`, total menjadi 2.649. Pilihan lain: 5 (tiap pelaksanaan dihitung, total 2.651) atau 0
(hanya daftar ini, total tetap 2.646). Sampai dijawab, hitungan resmi tetap 2.646 dan tracker tidak disentuh.

### 4. Inventaris

| Butir | Status | Bukti |
|---|---|---|
| Tombol batal backtest | TIDAK ADA | `run_form.run` memanggil `cli.main` di bawah `_RUN_LOCK` sampai selesai; `Backtest_State` (`_states.py:240`, event latar) tidak punya event untuk menghentikan proses yang berjalan (kata "membatalkan" di halaman hanya soal pemeriksaan isian) |
| Pengujian beberapa strategi | TIDAK ADA | Isian memuat satu `strategy` (`run_form.default_form`); argumen disusun `["--strategy", name, ...]` (`run_form.py:325`) |
| Portofolio gabungan strategi | Kode ADA, belum pernah terpakai | `portfolio.calculate` + tab Portofolio; kosong karena `select_candidates` mensyaratkan dua strategi LAYAK dan belum ada satu pun |
| Integrasi UI modul ML M5 | SEBAGIAN | Rezim HMM dan batas conformal tampil sebagai teks di Execution (`_4_execution_n_paper_trade/index.py:447-455`, lewat `ml_view.py` yang membaca berkas perkiraan). `baselines.py`, `evaluation.py`, `report.py` (penilaian model, T000007 sampai T000011) hanya lewat `scripts/ml_evaluate.py`; dari `analytics/ml`, halaman hanya mengimpor `profile_similarity` |
| Validasi isi dataset | SEBAGIAN | Riwayat unduhan menilai hari "ada" dari nama berkas dan ukuran saja (`data_coverage.present_days`); berkas kosong atau terpotong tetap terhitung ada. Pemeriksaan isi hanya ada saat menulis (`funding_store._validate`, `metrics_store` baris 99 sampai 107 dan 219) dan untuk candle lewat skrip (`sync_cli.check_store`, `scripts/check_parquet_gaps.py`); transaksi, open interest, dan opsi tidak punya pemeriksaan isi sesudah tersimpan |
| Funding downloader inkremental | TIDAK ADA | `run_funding_job` mengunduh ulang semua bulan tiap klik (76 bulan, 117 detik terukur) karena `sync_funding` tidak tahu bulan mana yang sudah lengkap |

### 5. Rencana perbaikan prioritas (USULAN, menunggu persetujuan; belum ada kode yang diubah)

Satu urutan. Tiap langkah satu PR kecil, tes lulus dulu baru lanjut.

| Urut | Pekerjaan | File dan fungsi | Tes | Kriteria selesai |
|---|---|---|---|---|
| 0 | Pemilik menjalankan `docs/OWNER_VERIFICATION.md` bagian 1 dan 2 (tanpa kode) | - | - | `forward.parquet` ada dengan 18 kejadian; satu potret opsi tersimpan; hasilnya dicatat di sini |
| 1 | Aturan klasifikasi pengujian dan catatan X1 sampai X5 | `tracker.py` (jenis catatan baru), `strategy_view` (jenis itu tidak ikut peringkat) | `test_walkforward_tracker.py`, `test_strategy_view.py` | Total tracker sama dengan angka yang dipilih pemilik; catatan lama tidak berubah satu byte pun; aturan tertulis di `AGENTS.md` |
| 2 | Take profit bisa diuji di Demo Trading | `strategies/reference.py`: parameter baru `tp_mult` pada `random_entry` dengan bawaan 0 (mati), sehingga hasil lama tidak berubah | `test_strategies.py` (bawaan = keluaran lama persis; `tp_mult` > 0 mengisi `take_profit` di sisi untung), `test_exchange_mirror.py` sudah ada | Sesi Demo Trading pemilik menunjukkan baris take profit berstatus `NEW` di `orders.jsonl` |
| 3 | Funding inkremental | `funding_store.sync_funding` (lewati bulan arsip yang kejadiannya sudah lengkap), `sync_service.run_funding_job` | `test_sync_service.py`, tes funding store | Klik kedua "Funding" tidak mengunduh bulan sebelum holdout; hanya rentang sesudah holdout yang diminta lagi; selesai di bawah 10 detik dengan bursa tiruan; holdout tetap tidak dibuka |
| 4 | Validasi isi dataset di riwayat unduhan | `data_coverage.py`: pemeriksaan isi per berkas (jumlah baris, waktu di dalam harinya, urut, tanpa ganda, kolom wajib tidak kosong), hasil disimpan ke parquet indeks supaya tidak dihitung ulang | `test_data_coverage.py` | Berkas kosong, terpotong, atau salah hari tampil sebagai "rusak", bukan "ada"; membuka kartu kedua kalinya tidak membaca ulang berkas yang tidak berubah |
| 5 | Tombol batal backtest | `run_form.run` (tanda batal), `walkforward.py` dan `runner.py` (periksa tanda di antara lipatan dan kombinasi grid), `Backtest_State` | `test_run_form.py`, `test_backtest_state.py` | Batal berhenti paling lama satu lipatan; tidak ada arsip setengah jadi; nasib catatan tracker mengikuti aturan langkah 1 |
| 6 | Risiko yang belum ada, sesuai pilihan pemilik: VaR/ES historis dan stress test atas kurva modal arsip; jarak stop terhadap harga likuidasi di `RiskEngine`; monitoring drift live dibanding backtest di Trade Evaluation | modul baru di `_3_backtest_n_optimizing` (VaR/ES, stress), `risk/engine.py`, `_5_evaluation/report.py` | tes baru per modul, angka dicek terhadap hitungan tangan | Tiap angka punya panduan baca dan batasan di layar; tidak dipakai memilih strategi; rumus margin dicek ke dokumentasi Binance lebih dulu |
| 7 | Pengujian beberapa strategi dan penilaian model ML di UI | `run_form.py`, halaman Backtest; kartu baca-saja dari catatan `model_eval` | `test_run_form.py` | Tiap strategi tetap satu catatan tracker dan satu pra-registrasi; hitungan bertambah sebanyak strategi yang dipilih |

Yang sengaja tidak masuk rencana: indikator baru, mode uang sungguhan, pembukaan holdout, dan pengujian strategi
baru.

## Chart Bebas di tab Simulasi (1 Jan 2027 malam)

Cabang `feat/sim-free-chart`. Permintaan pemilik: "ini simulasinya kok dibatasi tanggal tertentu? aku kan mau semua
candle" dan "harusnya dibagian simulasi, ada 1 chart yang aku bisa bebas bereksperimen, ada 1 yang diterapkan
pengujian". Tidak ada strategi yang dijalankan, holdout tidak dibuka, hitungan pengujian tetap 2.646.

### Yang selesai

- Saklar **Bebas | Pengujian** di atas kendali chart Simulasi. Pengujian = perilaku lama tanpa perubahan (trade
  arsip satu catatan, di rentang data catatan itu). Bebas = candle BTCUSDT futures saja, di tanggal mana pun yang
  sudah diunduh, tanpa catatan dan tanpa trade.
- `sim_view.build` menerima tanda `FREE_ID`: tanpa arsip, tanpa trade, garis strategi tidak digambar. Fungsi baru
  `_free_window` (jendela bebas yang menolak atau memotong holdout), `_newest_ms` (candle terbaru di luar holdout,
  dicari dari nama berkas), `free_shift` (geser satu layar, melompati holdout), `date_ms`.
- State: `Mode`, `Free`, `Ready`; panah menggeser satu layar, Cari membuka layar dari tanggal yang diisi, Tampilkan
  menjaga tepi kanan layar. Tiap mode mengingat timeframe, jumlah candle, dan tanggalnya sendiri. Chart Bebas
  tetap bekerja saat tidak ada catatan atau tracker tidak terbaca.
- Kartu "Layar chart bebas" menggantikan kartu trade dan tabel trade di mode Bebas. Pesan "Tanggal itu di luar data
  catatan ini" sekarang menyarankan chart Bebas.
- Perbaikan kecil di `assets/numora_live_chart.js`: angka garis yang sudah dilepas (mis. garis strategi saat
  pindah catatan atau pindah ke chart Bebas) tidak lagi tertinggal di baris legenda indikator lain.
- Dokumen: `docs/SIMULATION_CHART.md` bagian "Dua chart: Bebas dan Pengujian", dan `docs/WORKFLOW.md` (alur
  Research, Strategy, Backtesting: apa yang tersambung dan apa yang belum).

### Pemeriksaan

- 12 tes baru (7 hitungan, 5 keadaan halaman), tanpa jaringan, hanya menulis ke folder sementara. Satu tes
  memasang store buatan yang juga berisi candle di dalam holdout dan memastikan tidak ada pembacaan yang
  menyentuh rentang itu.
- Dicek di browser sandbox dengan store asli: chart Bebas terbuka di 26 sampai 30 Des 2026 (candle terbaru),
  lompat ke 10 Apr 2026 (di luar rentang catatan mana pun), geser kanan berhenti di 1 Mei 2026 lalu melompat ke 26
  Des 2026, tanggal 1 Jul 2026 ditolak dengan pesan holdout, timeframe 45 menit dengan 200 candle, lalu pindah ke
  Pengujian dan kembali (layar tiap mode tetap).

### Yang belum atau tidak diuji

- Muat otomatis saat chart digeser dengan mouse belum ada; pindah waktu lewat panah, tombol Cari, atau navigator
  tanggal. Satu layar paling banyak 2.000 candle (untuk timeframe kecil lebih sedikit, batas lama).
- Simbol chart Bebas tetap BTCUSDT futures; belum ada pilihan simbol atau pasar spot. (Pembaruan 3 Jan 2027:
  chart Bebas mengikuti coin aktif dari pemilih coin; pasar spot tetap belum ada.)
- Belum dicek di Mac pemilik.

### Keputusan dan asumsi

- Chart Bebas TIDAK menjalankan aturan masuk dan keluar. Mencoba aturan di atas candle adalah pengujian strategi,
  dan aturan proyek mewajibkan pengujian tercatat dengan biaya; itu tempatnya di halaman Backtest. Bila pemilik
  ingin mencoba aturan langsung di chart, itu fitur terpisah yang harus menulis ke tracker (NEEDS_OWNER_DECISION).
- Holdout tetap terkunci di chart Bebas walaupun hanya untuk dilihat, karena melihat candle holdout sebelum
  evaluasi final sudah termasuk membukanya.
- Mode bawaan saat tab dibuka tetap Pengujian, supaya perilaku lama tidak berubah.

## Tiket order manual, termasuk akun asli (2 Jan 2027)

Permintaan pemilik: panel order Long/Short, ukuran, Limit/Market di terminal sendiri. Pemilik memberi izin uang
asli secara eksplisit pada 2 Jan 2027 09.03 WITA, khusus untuk tiket order manual.

### Yang selesai

- `io/binance_signed.py`: order LIMIT, batal order, order terbuka, posisi, mark price. Pagar testnet tidak berubah.
- `io/binance_real.py` (baru): `RealMoneyClient` ke `https://fapi.binance.com`, hanya pasar futures, hanya bisa
  dibuat bila `NUMORA_REAL_MONEY=1`; kunci dari `BINANCE_API_KEY` dan `BINANCE_API_SECRET`.
- `_4_execution_n_paper_trade/manual_orders.py` (baru): validasi tiket terhadap aturan bursa, tinjau lalu kirim,
  jurnal niat sebelum kirim, satu kali kirim tanpa kirim ulang, batas nilai per order, file KILL, tutup posisi,
  batal order.
- Halaman Execution: tombol "Tiket order manual" dengan tiga kartu (`_order_states.py`, `_order_ticket.py`).
- 79 tes baru. Suite penuh: 3.698 lulus, 1 dilewati.
- Tambahan 2 Jan 2027 09.43 WITA (permintaan pemilik "stopp loss sama take profir kok blmada?"): stop loss dan
  take profit. Dari tiket untuk order Market pembuka posisi, atau dari kartu Posisi untuk posisi yang sudah ada.
  Order bersyarat `closePosition` dengan pemicu harga terakhir; ganti = batalkan lama lalu pasang baru; gagal
  pasang dilaporkan dengan status `partial` dan kalimat "posisi terbuka tanpa pelindung"; tutup posisi ikut
  membatalkan sisanya; tab "SL / TP" di kartu Order. `io/binance_signed.py` mendapat `open_stops`.
  17 tes baru untuk bagian ini. Suite penuh: 3.715 lulus, 1 dilewati.

### Status verifikasi

TESTED_WITH_MOCK. Jalur order diuji dengan transport tiruan (tes unit) dan bursa tiruan di browser (tinjau,
kirim Market, Limit lalu batal, KILL, tutup posisi, batas nilai, akun asli; untuk stop loss dan take profit:
pemicu di sisi salah ditolak, pasang bersama order Market, ganti dari kartu Posisi, batal satu, tutup posisi
ikut membatalkan sisanya). Belum pernah menyentuh server
Binance: sandbox ditolak HTTP 451 dan tidak ada kunci. Verifikasi pertama harus dilakukan pemilik di Mac, mulai
dari Demo Trading.

### Yang TIDAK dilakukan

Tidak ada order terkirim ke bursa mana pun. Tidak ada pengujian strategi baru; hitungan pengujian tetap 2.646.
Holdout tidak dibuka. Engine sesi (`scripts/run_live.py`) tidak diubah dan tetap tanpa order sungguhan.

### Batasan

Hanya One-way, hanya Market dan Limit, stop loss dan take profit selalu menutup seluruh posisi (tanpa trailing,
tanpa pemicu mark price) dan dari tiket hanya untuk order Market, leverage mengikuti akun Binance, tanpa
pembaruan otomatis. Perilaku order `closePosition` yang tertinggal setelah posisi tertutup belum terdokumentasi
di Binance; Numora menampilkannya dan menyediakan tombol batal. Risk engine sesi tidak memeriksa order manual. Rincian: `docs/LIVE_UI.md`.

## Pemilih coin (3 Jan 2027)

Permintaan pemilik: "fitur agar aku bisa memilih coin coin yang ingin aku teliti, simulasi dan live trade, ketika
aku ganti coin dia mencari kan juga data dan diubah ke parquete".

### Yang selesai

- `io/coin_store.py` (baru): daftar coin, coin aktif, bulan awal unduhan, dan aturan bursa per coin, disimpan di
  `runtime/app/coins.json` (tidak masuk git). Paling banyak 20 coin.
- `_components/coin/coin_picker.py` (baru): pemilih coin di kanan atas SETIAP halaman, dengan dialog "Kelola
  coin" (tambah, pakai, unduh, keluarkan, isian "Unduh sejak"). Dialog memuat keterangan apa, cara pakai, batas.
- Ganti coin = coin disimpan, candle 1 menit futures coin itu diunduh ke parquet lewat jalur yang sudah ada
  (`/fast_api/download_vision`, berkas harian data.binance.vision, dari bulan "Unduh sejak" sampai kemarin UTC),
  halaman dimuat ulang, kemajuan unduhan tampil di bawah pemilih. Candle harian dibentuk dari 1 menit lokal.
- Yang mengikuti coin aktif: chart Research (hari, per jam, per menit, navigator bulan), chart Bebas Simulasi,
  simbol bawaan form Backtest beserta aturan bursanya, tombol "Pantau pasar live", dan tiket order manual bila
  tidak ada sesi yang dibuka.
- Tick dasar: kamus lama di `get_row_size` (BTC, ETH, HYPE, SOL) tetap menang. Coin lain memakai `tickSize` dari
  `exchangeInfo` publik yang disimpan saat coin ditambahkan; bila Binance tidak bisa dihubungi, diperkirakan
  dari jumlah desimal candle lokal sesudah unduhan dan ditandai "perkiraan".
- Logika TPO, Volume Profile, Aggression, dan Footprint tidak diubah. `GLASS_STYLE` tidak diubah.
- 20 tes baru. Suite penuh: 3.735 lulus, 1 dilewati.

### Status verifikasi

TESTED_IN_SANDBOX untuk unduhan dan tampilan: di browser sandbox ETHUSDT ditambahkan, dipakai, 133.920 candle
1 menit (2026-10-01 s.d. 2027-01-01) diunduh sungguhan dari data.binance.vision, lalu chart Research menampilkan
ETHUSDT. TESTED_WITH_MOCK untuk pemeriksaan simbol: `fapi.binance.com` menolak sandbox (HTTP 451), jadi
`exchangeInfo` hanya diuji dengan jawaban tiruan; di browser yang teruji adalah jalur "belum bisa diperiksa".
Belum dicek di Mac pemilik.

### Yang TIDAK dilakukan

Tidak ada pengujian strategi baru; hitungan pengujian tetap 2.646. Holdout tidak dibuka. Tidak ada order
terkirim. Tidak ada indikator baru.

### Batasan

- Transaksi (aggTrades) untuk Footprint dan Delta VP tidak diunduh otomatis; unduh dari tab Data.
- Tab Seasonal dan Machine Learning masih menghitung BTCUSDT.
- Mesin TPO, VP, dan Footprint memakai baris bilangan bulat (minimal 1 satuan harga). Coin berharga kecil
  (di bawah kira-kira 200) profilnya kasar; dialog menampilkan peringatannya per coin. Mengubahnya berarti
  menyentuh inti TPO milik pemilik (NEEDS_OWNER_DECISION).
- Menguji strategi di coin baru menambah hitungan pengujian, dan tanggal holdout tetap terkunci untuk semua coin.
- Pantau pasar live hanya satu proses: memulai untuk coin lain menghentikan yang sedang berjalan.
- Sesi strategi yang sudah ada tetap memakai simbol sesinya sendiri, bukan coin aktif.

## Chart live: riwayat, profil rentang, posisi Berjarak (3 Jan 2027)

Permintaan pemilik (3 Jan 2027, 01.51 sampai 01.59 WITA): melihat candle hari sebelumnya di chart live dengan
panel hari seperti Research; menghapus Volume Profile bawaan chart live; profil rentang di chart live seperti
Simulasi; mode Berjarak jangan "peot/menciut" dan posisi tiap bagian (awal atau akhir session) bisa dipilih untuk
Volume Profile + Delta, Footprint, dan TPO, di Simulasi dan live, tanpa bertumpuk.

### Yang selesai

- **Berjarak**: "Lebar jarak" sekarang lebar TIAP bagian (dulu dibagi untuk semua bagian, itu sebab profil
  terjepit). Tiga pilihan posisi muncul saat Berjarak dipilih: Volume Profile + Delta (bawaan Awal), TPO (bawaan
  Akhir), Footprint session (bawaan Akhir). Param baru `gap_lanes_end`, `gap_tpo_end`, `gap_fp_end`. Berlaku di
  dock Simulasi dan dock live. Bagian di Awal ditempel di tepi kiri bila awal session di luar layar.
- **Profil harian bawaan chart live dihapus** (saklar, sub tab Harian, dan teks level di pojok chart).
  Kartu Umum tinggal sub tab Level dan Simpan.
- **Profil rentang di chart live**: tombol "Profil rentang", seret di chart, dihitung ulang tiap candle 1 menit
  tutup, tidak ikut disimpan.
- **Mode Riwayat**: navigator tanggal Research dipasang di halaman Execution. Memilih hari membuka candle tanggal
  itu dari parquet 1 menit lewat `sim_view.build` (jalur yang sama dengan chart Bebas, jadi kunci holdout ikut).
  Lencana "Riwayat: ..." dan tombol "Kembali ke live".
- **Perbaikan bug** yang ditemukan saat uji browser: pemangkasan candle lama di `NumoraLive.update` menghitung
  slot kosong mode Berjarak sebagai candle, sehingga candle asli terbuang (chart 316 candle padahal Python
  mengirim 361) dan seretan profil rentang di session terakhir terbaca batal. Sekarang `trimCount` hanya
  menghitung candle asli.

### Status verifikasi

- Tes: lihat angka suite di badan PR. Tes baru: `test_execution_history.py` (7), tes `trimCount` dan tata letak
  ruang awal/akhir di `test_execution_dock.py`, tes posisi di tes Simulasi.
- Uji browser di sandbox (sesi demo, Chromium): posisi Berjarak berganti lewat dock di chart live dan Simulasi;
  profil rentang terbentuk di chart live dan di mode Riwayat; mode Riwayat menampilkan 6 Jan 2025 (96 candle
  15 menit) lalu kembali ke live; timeframe 1 menit dengan Berjarak.
- Belum teruji: di Mac pemilik dengan stream Binance asli; tanggal holdout di browser (hanya di tes unit).

### Yang TIDAK dilakukan

- Tidak ada pengujian strategi baru (hitungan tetap 2.646), holdout tidak dibuka, tidak ada order terkirim.
- Rumus TPO, Volume Profile, Aggression, dan Footprint tidak diubah. `GLASS_STYLE` tidak diubah.

### Batasan

- Mode Riwayat tidak menampilkan ekuitas, penanda trade, garis posisi, dan footprint per candle.
- Mode Riwayat butuh parquet 1 menit yang sudah diunduh; hari ini belum ada di parquet.
- Profil rentang tidak disimpan. Rentang yang dibuat di mode lain tetap tercantum sebagai "di luar layar" sampai
  dihapus.
- Footprint di dalam profil session chart live tetap dari candle 1 menit, bukan dari transaksi.

## Temuan riset BTCUSDT perpetual

Sumber: penelitian harian dan 1 jam, data 2020 sampai 25 Des 2026 (2.551 session harian, 61.222 candle 1 jam),
biaya 0,1% pulang pergi. Latih 2020–2023 (1.461 session), validasi 1 Jan 2024–30 Apr 2026 (851),
holdout 1 Mei–25 Des 2026 (239). Penelitian dijalankan di luar kode aplikasi; skripnya tidak ada di repo.

- Arah candle tidak terprediksi setelah biaya. Dari 289 kelompok GMM harian, 73 filter tunggal, dan 2.243
  pasangan filter, tidak ada yang bertahan di holdout. Tiga pasangan lolos latih dan validasi, sedangkan yang
  diharapkan dari kebetulan saja sekitar 2,3. Tiga model klasifikasi: AUC holdout 0,45–0,51.
- Yang terprediksi: besar range, volatilitas, sisi yang tersentuh, dan level yang tersentuh. Nama hari sangat
  menentukan range (Sabtu sekitar 0,6 kali hari kerja).
- Kandidat sementara: breakout high atau low, Senin–Jumat, setelah session dengan range <= 0,653 kali median
  20 session sebelumnya, keluar di close. Net per trade +0,47% (latih), +0,50% (validasi), +0,45% (holdout);
  total 249 trade, t 2,58 gabungan; holdout hanya 18 trade. Belum layak dipakai: perlu uji maju 2027.
- Gagal: "close di bawah VAL lalu long" net +0,42% (latih), +0,34% (validasi), −0,95% (holdout).
- 1 jam: tidak ada setup yang menutup biaya 0,1%.
- Ukuran baris profil yang tetap membuat fitur profil tidak sebanding antar tahun.

Prediksi Volatilitas (1.090 session uji sejak 2024, dihitung maju, data sampai 26 Des 2026):

| Model | R2 range | Meleset rata-rata (poin persen) | Dipakai |
|---|---|---|---|
| Rata-rata hari yang sama 52 minggu (tanpa ML) | 0,21 | 1,49 | pembanding |
| HAR biasa | 0,21 | 1,43 | tidak |
| HAR-X | 0,45 | 1,27 | ya |
| LightGBM | 0,46 | 1,25 | ya |
| Gabungan HAR-X + LightGBM | 0,47 | 1,24 | ya, angka utama |
| HMM + nama hari | 0,41 | - | tidak |
| DTW (session mirip) | 0,44 | - | tidak |
| GARCH, GJR, EGARCH | 0,13–0,14 | - | tidak |

Area harga (jarak terjauh dari harga awal session): area dalam 50% berisi 50% session, area luar 90% berisi
91%. Model ini menebak besar gerakan, bukan arah.

## Catatan holdout dan jumlah pengujian

- Holdout 1 Mei–25 Des 2026 SUDAH dibuka satu kali pada penelitian arah di atas (Des 2026), setelah aturan
  dipilih dari latih dan validasi. Hasilnya tercatat di atas. Sejak itu holdout terkunci.
- Uji Prediksi Volatilitas 2024–2026 mencakup Mei–Des 2026 dan sudah dilihat berulang kali saat memilih
  model (sekitar 15 varian model dan gabungan). Jadi untuk model volatilitas periode itu bukan lagi holdout
  murni. Bukti baru untuk semua temuan hanya bisa datang dari data sesudah 25 Des 2026.
- Hitungan pengujian arah: 289 + 73 + 2.243 aturan harian, 3 model klasifikasi, 5 keluarga setup 1 jam.
- Sejak M4 (29 Des 2026) hitungan pengujian ada di `research/test_tracker.jsonl`, bukan di bagian ini. Riset
  lama dimasukkan sebagai empat catatan `legacy`: arah harian 2.605, klasifikasi arah 3, setup 1 jam 5,
  prediksi volatilitas 15 (perkiraan). Total awal 2.628.
- M2 (29 Des 2026): uji paritas indikator memakai candle 1 Jan 2020–30 Apr 2026 saja dan hanya membandingkan
  nilai indikator. Tidak ada strategi yang diuji, hitungan pengujian tidak bertambah, holdout tidak dibuka.
- M3 (29 Des 2026): angka deskriptif ATR dibanding biaya memakai candle 1 Jan 2024–30 Apr 2026 saja. Tidak ada
  strategi yang diuji, hitungan pengujian tidak bertambah, holdout tidak dibuka.
- M4 (29 Des 2026): dua pengujian strategi dijalankan (T000005 dan T000006), keduanya pada data sampai 30 Apr
  2026. Hitungan di tracker naik dari 2.628 menjadi 2.630. Holdout tidak dibuka.
- M5 (29 Des 2026): satu penilaian model volatilitas dijalankan pada data sampai 30 Apr 2026, dicatat sebagai
  lima `model_eval` (T000007–T000011). Hitungan di tracker naik dari 2.630 menjadi 2.635; kelompok prediksi
  volatilitas naik dari 15 menjadi 20. Holdout tidak dibuka.
- M6 bagian 1 (29 Des 2026): tidak ada pengujian strategi. Dua catatan `parity` (T000012, T000013; perintah
  yang sama terjalankan dua kali) pada data sampai 30 Apr 2026 dengan hitungan 0. Total hitungan tetap 2.635.
  Holdout tidak dibuka. `replay_bars` dan `load_bars` menolak candle yang menyentuh holdout. Catatan: candle
  pemanasan sesi paper bisa berasal dari periode holdout (lihat asumsi M6); belum ada sesi paper yang dijalankan.
- M7 bagian 1 dan 2 (29 Des 2026): tidak ada pengujian strategi; hitungan di repo tetap 2.635 (T000014 dan
  T000015 dari mesin pemilik menunggu PR #25). Holdout tidak dibuka. Profil dan delta di chart live dihitung
  dari candle sesi paper atau demo, bukan dari store data riset.
- M7 bagian 3 (30 Des 2026): tidak ada pengujian strategi; hitungan tetap 2.635. Holdout tidak dibuka.
  Footprint dihitung dari transaksi sesi paper atau demo. Imbalance tidak diuji sebagai sinyal.
- M6 bagian 2 (30 Des 2026): tidak ada pengujian strategi dan tidak ada sesi testnet yang dijalankan;
  hitungan di repo tetap 2.635. Holdout tidak dibuka. Sesi testnet baru di mesin pemilik akan menambah 1
  pengujian jenis `paper` per sesi.
- M6 bagian 3 (30 Des 2026): tidak ada pengujian strategi dan tidak ada sesi testnet yang dijalankan. Holdout
  tidak dibuka. Koreksi angka: `research/test_tracker.jsonl` di repo kini berisi 15 catatan dengan jumlah
  hitungan 2.636 (2.635 ditambah 1 sesi paper pemilik, T000015, yang masuk lewat PR #25); angka 2.635 di
  catatan sebelumnya ditulis sebelum catatan itu masuk.
- M8 (30 Des 2026): tidak ada pengujian strategi; halaman Strategy hanya membaca tracker. Hitungan tetap
  2.636 (15 catatan). Holdout tidak dibuka; catatan yang menyentuh holdout tidak ditampilkan halaman.
- M9 tier 1 (30 Des 2026): satu pengujian strategi dijalankan, walk-forward `tsmom` (T000016), pada data 1 Jan
  2020 sampai 30 Apr 2026. Hitungan naik dari 2.636 menjadi 2.637 (16 catatan); keluarga `setup 1 jam` dari 6
  menjadi 7. Holdout tidak dibuka. GARCH dan meta-labeling tidak dijalankan pada data asli.
- Arsip dan tab Risk (30 Des 2026 siang): tidak ada pengujian strategi. Tiga catatan lama (T000005, T000006,
  T000016) dijalankan ulang hanya untuk membuat arsip; hasilnya cocok persis dengan catatan dan tracker tidak
  ditambah (tetap 16 catatan, 2.637). Monte Carlo mengacak trade yang sudah tercatat dan tidak dihitung
  sebagai pengujian; ia tidak boleh dipakai untuk memilih strategi atau parameter. Holdout tidak dibuka.
- Pembanding acak dan meta-labeling (30 Des 2026 siang): tiga pengujian strategi dijalankan (T000017,
  T000018, T000019) pada data 1 Jan 2020 sampai 30 Apr 2026. Hitungan naik dari 2.637 menjadi 2.640 (19
  catatan); keluarga `setup 1 jam` dari 7 menjadi 9, `pembanding acak` dari 1 menjadi 2. Holdout tidak dibuka.
- Funding, Wasserstein, PBO (30 Des 2026 sore): tidak ada pengujian strategi; hitungan tetap 2.640 (19
  catatan). Data funding yang diunduh berakhir 30 Apr 2026 16.00 UTC; `sync_funding.py` menolak rentang holdout.
  Holdout tidak dibuka. Ringkasan funding per tahun adalah angka deskriptif, bukan hasil strategi.
- Volatilitas ML di Execution dan take profit bursa (30 Des 2026 sore): tidak ada pengujian strategi dan tidak
  ada sesi testnet; hitungan tetap 2.640. Tampilan ML menolak tanggal holdout. Satu berkas perkiraan buatan
  dipakai untuk uji tampilan lalu dihapus; tidak ada angka darinya yang dipakai untuk menilai apa pun.
- Funding historis dan meta-labeling rancangan kedua (30 Des 2026 malam): empat pengujian strategi dijalankan
  (T000020 sampai T000023) pada data 1 Jan 2020 sampai 30 Apr 2026. Hitungan naik dari 2.640 menjadi 2.644 (23
  catatan); keluarga `setup 1 jam` dari 9 menjadi 13. Matriks return grid (105 backtest jendela uji tambahan
  per perintah) dan PBO adalah diagnostik dan tidak menambah hitungan; melaporkan satu kolom matriks itu sebagai
  hasil berarti menambah pengujian. Holdout tidak dibuka.
- Portofolio dan Kemiripan profil (30 Des 2026 malam): tidak ada pengujian strategi; hitungan tetap 2.644 (23
  catatan). Arsip kemiripan profil berakhir 30 Apr 2026. Rata-rata jarak per nama hari dan persentil adalah
  angka deskriptif, bukan hasil strategi. Holdout tidak dibuka.
- Testnet penolakan dan harga terlewati (30 Des 2026 malam): tidak ada pengujian strategi, tidak ada sesi
  testnet, tidak ada order; hitungan tetap 2.644. Holdout tidak dibuka.
- Tindak lanjut 19.21 WITA (30 Des 2026 malam): arsip kemiripan profil dibangun ulang dengan k = 20 pada
  rentang yang sama (berakhir 30 Apr 2026); bukan pengujian. Hitungan tetap 2.644. Holdout tidak dibuka.
- Sesi testnet pertama (30 Des 2026 malam): pemilik menjalankan sesi `tn1` di Binance Demo Trading (uang
  simulasi). Tracker mencatat T000024 (`paper`, `futures_testnet`); hitungan naik dari 2.644 menjadi 2.645 (24
  catatan). Sesi uang simulasi dihitung sebagai satu pengujian strategi `donchian_breakout`. Holdout tidak dibuka.
- Risk: kotak keterangan, Kesimpulan, tata letak (30 Des 2026 malam): tidak ada pengujian strategi; Monte Carlo
  bukan pengujian. Hitungan tetap 2.645. Holdout tidak dibuka.
- Hasil sesi `tn1` (30 Des 2026 malam): 0 order, 0 trade. Hitungan sinyal Donchian 15 menit memakai data 1 Mei
  2025 sampai 30 Apr 2026 dan hanya menghitung kemunculan sinyal; bukan pengujian. Hitungan tetap 2.645. Holdout
  tidak dibuka.
- Sesi testnet kedua (30 Des 2026 malam): pemilik menjalankan sesi `tn2` (`donchian_breakout` 5 menit) di
  Binance Demo Trading (uang simulasi). Tracker mencatat T000025; hitungan naik dari 2.645 menjadi 2.646 (25
  catatan). Holdout tidak dibuka.
- Execution: kotak posisi, label PnL, zoom roda mouse (30 Des 2026 malam): perubahan tampilan saja, tidak ada pengujian
  strategi. Hitungan tetap 2.646. Holdout tidak dibuka.
- Risk: batang sebaran hasil akhir (31 Des 2026 dini hari): Monte Carlo mengacak trade arsip, bukan pengujian.
  Hitungan tetap 2.646. Holdout tidak dibuka.
- Strategy: sub-tab Simulasi (31 Des 2026 dini hari): menggambar trade arsip dan indikator, bukan pengujian.
  Hitungan tetap 2.646. Holdout tidak dibuka; catatan dan candle di holdout tidak dibaca oleh sub-tab ini.
- Kit skrip indikator (31 Des 2026 pagi): skrip hanya menggambar di chart Simulasi, bukan pengujian. Tidak ada
  strategi yang dijalankan. Hitungan tetap 2.646. Holdout tidak dibuka.
- Halaman Backtesting & Optimization (1 Jan 2027 dini hari): lima pengujian `donchian_breakout` dijalankan di
  sandbox untuk memeriksa halaman lalu dibuang (rinciannya di bagian halaman itu). Tracker tidak berubah;
  hitungan tetap 2.646 sampai pemilik memutuskan apakah lima pengujian itu dihitung. Holdout tidak dibuka.
- Kotak profil rentang dan gamma per strike (1 Jan 2027 pagi): hanya tampilan, tidak ada strategi yang
  dijalankan. Hitungan tetap 2.646. Holdout tidak dibuka; data opsi dibaca lewat pemeriksaan holdout yang sama.
- Tombol unduh gamma opsi dan funding (1 Jan 2027 siang): hanya unduhan data di luar holdout, tidak ada strategi
  yang dijalankan. Hitungan tetap 2.646. Holdout tidak dibuka: rentang yang menyentuhnya ditolak, "Unduh semua"
  melompatinya, dan `holdout.parquet` tidak dibaca oleh riwayat unduhan.
- Halaman Trade Evaluation (1 Jan 2027 siang): hanya laporan atas trade yang sudah terjadi (sesi engine atau
  berkas akun asli). Tidak ada strategi yang dijalankan dan tidak ada data pasar yang dibaca. Hitungan tetap
  2.646. Holdout tidak dibuka. Nilai p di halaman itu tidak dikoreksi dan bukan catatan pengujian.
- Snapshot trade di Trade Evaluation (1 Jan 2027 malam): hanya tampilan atas trade yang sudah terjadi. Tidak ada
  strategi yang dijalankan. Hitungan tetap 2.646. Holdout tidak dibuka: candle store untuk akun asli dibaca lewat
  pemeriksaan holdout yang sama dengan chart Simulasi, sehingga hari di dalam holdout ditolak.
- Audit gap penyelesaian (1 Jan 2027 malam): hanya membaca kode, tes, tracker, dan berkas sesi di Mac pemilik.
  Tidak ada strategi yang dijalankan, tidak ada order, tidak ada perintah jaringan dari Mac. Hitungan tetap 2.646
  (25 catatan). Holdout tidak dibuka; berkas funding di Mac hanya dilihat nama dan ukurannya. Lima pelaksanaan
  PR #61 kini didaftar satu per satu (X1 sampai X5) beserta usul aturan klasifikasi; tracker belum disentuh.

## Keputusan

- 29 Des 2026: versi Python terendah yang didukung adalah 3.12 (kode UI lama sudah memakai sintaks f-string
  3.12). Pengembangan tetap di 3.14. CI menguji keduanya. Mesin pemilik memakai Python 3.12.12 (dikonfirmasi 29 Des).
- 29 Des 2026: M0 ditumpuk di atas PR #10. Reflex tetap 0.9.11. CI memakai Python 3.14.
- 29 Des 2026: kode lama tidak diformat ulang. Utangnya dicatat per file di `pyproject.toml`: 116 file
  dengan pengecualian lint, 118 file dikecualikan dari pemeriksaan format (saat M0 dibuat; menjadi 104 dan
  107 setelah kode Hyperliquid dihapus), 7 modul dengan error mypy
  diabaikan, 9 modul lama boleh tanpa type hints. File baru di folder mana pun diperiksa penuh (ruff aturan
  E, F, W, I, B, UP, panjang baris 120; format; mypy dengan type hints wajib di lapisan kalkulasi, kecuali
  file tes). Batas coverage 60%.
- 29 Des 2026: mypy hanya memeriksa `_quant_core_calculation`. Lapisan UI belum diperiksa tipenya.
- 29 Des 2026: `config.json` dikeluarkan dari git dan kunci di dokumen keamanan disamarkan.
- 29 Des 2026 (pemilik): riwayat git dibiarkan, tidak dibersihkan. Kunci lama tetap terbaca di riwayat repo
  publik ini, jadi kunci itu dianggap bocor selamanya dan tidak boleh dipakai lagi.
- 29 Des 2026 (pemilik): Hyperliquid belum dipakai. Fokus Binance. Kunci Hyperliquid lama dicabut, tidak
  diganti. Bila nanti Hyperliquid dipakai, buat API wallet baru dan simpan hanya di environment variable.
- 29 Des 2026 (pemilik): kode terkait Hyperliquid dihapus. Yang dihapus: paket `numora_quant/exchange/`
  (terminal lama, tidak dimuat aplikasi dan sebagian tidak bisa diimpor), `numora_quant/canvas.py` dan
  `canvas_chart.py`, logo `assets/HYPE.png`, variabel Hyperliquid di `.env.example`, cabang pembulatan menit
  khusus Hyperliquid di `parquete_manager.py`, dan kode yang dikomentari di `numora_quant.py`. Di sidebar,
  logo diganti lambang sementara "NQ" dan judul dashboard menjadi "Numora Terminal".
- 29 Des 2026 (M1, asumsi yang perlu dikonfirmasi pemilik): pasar utama futures USD-M; koneksi WebSocket
  ditunda ke M6 (M1 hanya alamat dan pembaca pesan); format file store lama dipertahankan termasuk zona
  `Asia/Makassar`; `BinanceAPI` lama dan pengunduh di UI belum dipindah ke client baru (tidak ada yang
  ditulis ulang); data testnet tidak pernah ditulis ke store utama; halaman klines 1000 candle.
- 29 Des 2026 (pemilik): kolom `datetime` di file store tetap berzona `Asia/Makassar`, tidak dimigrasi ke UTC.
  Nama file dan batas hari tetap memakai tanggal UTC. Kode membaca kolom itu sebagai instan (sadar zona).
- 29 Des 2026 (pemilik): pengunduh di UI dipindah ke `sync_klines`. Dikerjakan di branch
  `feat/m1-ui-downloader-sync`: hanya klines; aggTrades tetap di kode lama. Tes tingkat aplikasi (endpoint,
  rxconfig) ditaruh di folder `tests/` di akar repo.
- 29 Des 2026: folder `_components/Navigation` diganti nama menjadi `_components/navigation` dan impornya
  dikembalikan ke huruf kecil. Di M0 impor diubah ke `Navigation` agar lulus di Linux, tetapi di macOS pemilik
  foldernya bernama `navigation`, sehingga `reflex run` gagal (`ModuleNotFoundError`). Pelajaran: di macOS
  nama folder tidak membedakan besar-kecil huruf untuk git, tetapi impor Python membedakan.
- 29 Des 2026 (M2, asumsi yang perlu dikonfirmasi pemilik): "lanjut" diartikan mulai M2 tanpa menunggu
  persetujuan rencana, karena M2 hampir seluruhnya file baru; M2 ditumpuk di atas branch pemindahan pengunduh
  UI; indikator baru tidak didaftarkan ke `FEATURE_REGISTRY` supaya daftar centang UI tidak berubah; `vwap`
  anchor "day" dan `session_stats` memakai hari UTC (= session 08.00 WITA).
- 29 Des 2026 (M2): indikator yang dipakai live wajib terdaftar lewat `register_incremental` dan lulus uji
  paritas pada batas 1e-9. Simpangan baku bergulir memakai `rolling_mean_std`, bukan `rolling().std()`.
  Backtest (M4) mengambil fitur dari fungsi batch yang terdaftar di registry inkremental, supaya angkanya
  sama dengan live.
- 29 Des 2026 (pemilik): indikator baru M2 belum dimunculkan di daftar centang UI; ditambahkan belakangan.
- 29 Des 2026 (M3, asumsi yang perlu dikonfirmasi pemilik): "lanjut dulu apa yang harus diselesaikan"
  diartikan mulai M3; M3 ditumpuk di atas branch M2; seluruh angka bawaan `RiskConfig`; mode satu arah (tidak
  boleh ada posisi berlawanan di simbol yang sama); batas rugi harian dihitung dari ekuitas termasuk posisi
  terbuka dan terkunci sampai session berikutnya; kill switch tidak menutup posisi, hanya menolak order pembuka.
- 29 Des 2026 (M3): setiap order wajib lewat `RiskEngine.evaluate`. Order pembuka tanpa stop ditolak. Ukuran
  dibulatkan ke bawah dan ditolak bila di bawah minimum bursa, tidak pernah dibulatkan ke atas. Order
  pengurang posisi tidak pernah diblokir. Aturan ukuran order bursa diambil dari `exchangeInfo`, tidak ditulis
  tetap di kode.
- 29 Des 2026 (pemilik): ambang checklist kelayakan M4 (30 dan 100 trade, p terkoreksi di bawah 0,05, minimal
  2/3 tahun positif) disetujui SEMENTARA, supaya aplikasi jadi lebih dulu. Boleh ditinjau lagi nanti.
- 29 Des 2026 (M5): lihat "Keputusan dan asumsi M5" di bagian M5.
- 29 Des 2026 (M6): lihat "Keputusan dan asumsi M6" di bagian M6. Ringkasnya: M6 dibagi dua (order testnet
  ditunda), tidak ada mode LIVE, folder sesi di `runtime/live/` memuat keadaan risk engine, live engine
  memakai fungsi strategi yang sama dengan backtest dan dijaga tes paritas.
- 29 Des 2026 (M7, pemilik): chart live memakai TradingView Lightweight Charts; Plotly tetap untuk chart
  riset. Rincian lain di "Keputusan dan asumsi M7".
- 30 Des 2026 (M6 bagian 2): lihat "Keputusan dan asumsi M6 bagian 2". Ringkasnya: order testnet adalah
  cermin akun paper, client bertanda tangan hanya bisa menuju alamat testnet, order tidak pernah dikirim ulang
  bila nasibnya tidak diketahui, semua keraguan menghentikan cermin.
- 30 Des 2026 (M6 bagian 3): lihat "Keputusan dan asumsi M6 bagian 3". Ringkasnya: order stop di bursa aktif
  sebagai bawaan mode testnet, memakai harga stop akun paper, take profit tidak dipasang di bursa, dan semua
  keraguan tentang order stop menghentikan cermin.
- 30 Des 2026 (19.21 WITA): meta-labeling dihentikan setelah dua rancangan (T000018, T000019, T000022,
  T000023); tidak ada rancangan ketiga pada data sampai 30 Apr 2026. Sesi testnet dijalankan pemilik di Mac
  sendiri. Posisi yatim, posisi yang berbeda dari catatan, dan order pihak lain tetap hanya menghentikan
  cermin. Order stop boleh dibatalkan tepat sebelum order penutup bila bursa menolak -2022. Order stop atau
  take profit yang terpicu tetapi belum selesai langsung ditutup.
- 1 Jan 2027 (11.51 WITA, pemilik): gamma exposure cukup di chart Simulasi, tidak dibawa ke tab Research.
  Tata letak gamma per strike yang sekarang (kolom di kanan chart) dipertahankan.
- 1 Jan 2027 (asumsi, menunggu konfirmasi pemilik): Trade Evaluation untuk akun asli memakai impor berkas
  riwayat trade, bukan API key.
- 28 Des 2026: HAR biasa, HMM, DTW, dan GARCH dikeluarkan dari halaman Prediksi Volatilitas.
- GMM dan HMM memakai range dan volume yang sudah dinormalisasi terhadap nama hari.

- 2 Jan 2027, 09.03 WITA (pemilik): "uang asli, tolong segera dibuat ordernya, aku memberikan kamu izin". Izin
  ini berlaku untuk tiket order MANUAL di halaman Execution saja. Engine sesi, strategi, dan skrip otomatis tetap
  tidak boleh mengirim order sungguhan tanpa izin baru. Mode uang asli hanya hidup bila pemilik menyetel
  `NUMORA_REAL_MONEY=1` dan kunci akun asli di terminalnya sendiri; kunci tidak pernah diminta atau disimpan.

## Utang dan risiko yang diketahui

- KEAMANAN: repo ini publik dan kunci rahasia Hyperliquid pernah ter-commit (`config.json` dan dokumen
  keamanan), masih terbaca di riwayat git. Pemeriksaan 29 Des 2026 lewat API publik Hyperliquid (tanpa
  menandatangani apa pun): kunci itu bukan kunci dompet utama; alamatnya tidak terdaftar sebagai API wallet
  di mainnet maupun testnet (`userRole` = missing); akun tidak punya API wallet aktif (`extraAgents` kosong).
  Jadi saat diperiksa kunci itu tidak bisa dipakai untuk trading. Jangan pernah menyetujui (approve) alamat
  kunci itu lagi dan jangan mengirim dana ke alamatnya.
- Folder `futures/1m` punya dua tata letak: berkas harian dari `sync_klines` dan berkas tahunan (`2026.parquet`)
  dari pemuat chart Research saat membuka hari yang masih berjalan. Kode yang menghitung per hari wajib memakai
  `parquet_store.daily_files`, bukan `glob("*.parquet")`. Menyatukan tata letaknya belum dikerjakan.
- Lint kode lama saat M0 dibuat: 381 pasangan file dan aturan ruff yang dikecualikan; 101 error mypy di 15
  file (8 di antaranya file UI yang ikut terbaca lewat impor). Coverage `_quant_core_calculation` 65%.
- Lima file cadangan bernama spasi (`... backup.py`) dikecualikan dari lint; salah satunya memakai nama yang
  tidak terdefinisi.
- Sisa penyebutan setelah kode Hyperliquid dihapus: label ticker "HYPE" di `assets/chart.js`,
  `numora_quant/chart.js`, dan `numora_quant/_components/chart/numora_chart_cmp.py` (komponen chart contoh
  yang tidak dipakai aplikasi); satu file cadangan; dokumen `docs/blueprint/` yang masih memuat rencana lama.
  Simbol Binance `HYPEUSDT` (tabel ukuran tick TPO dan Volume Profile, simbol bawaan pengunduh) tidak diubah.
- Menu sidebar Dashboard (`/terminal/`) dan User Info (`/terminal/user`) menuju halaman yang belum ada
  (sudah begitu sebelum penghapusan). Judul "Numora Terminal" baru terlihat setelah halaman dashboard dibuat.
- `numora_quant/_components/card/portofolio_card_cmp.py` tidak lagi dipakai siapa pun setelah terminal lama
  dihapus.
- Delapan file `.DS_Store` terlacak di git (sisa macOS, tidak berbahaya).
- Sekitar 390 MB data Parquet terlacak di git (2.848 file: futures 1 menit sampai 1 Mei 2026 sekitar 250 MB,
  aggtrades 2 hari sekitar 86 MB, spot 1 menit sekitar 53 MB). Data sesudah 1 Mei 2026 hanya ada di mesin
  pemilik. Riwayat git terkompresi sekitar 295 MB, jadi setiap clone dan setiap jalan CI mengunduh sebesar itu.
- `state_auto_setters` di `rxconfig.py` sudah usang di Reflex 0.9 dan akan dihapus di 1.0.
- Isi PR #8, #9, #10 sudah di `main` tetapi belum direview baris per baris.
- Status unduhan (`JobBoard`) hanya ada di memori satu proses backend.
- Docker, pre-commit, pemindai rahasia, dan lockfile dependensi belum ada.
- M6: live engine menghitung ulang sinyal pada seluruh riwayat tiap candle strategi (8–19 ms). Cukup untuk
  timeframe menit; strategi inkremental murni belum ada. Replay rentang panjang jadi lambat.
- M6: `journal.jsonl` tumbuh terus dan tidak dirotasi; `bars.jsonl` dibaca seluruhnya saat `--resume`.
- M6: stream hanya satu simbol. Kline untuk engine; aggTrade (sejak M7 bagian 3) hanya untuk Footprint di
  layar. Depth dan stream akun belum ada.
- M7: candle dasar 1 menit disimpan (`base.jsonl`) dan dipakai profil serta chart timeframe kecil; di bawah 1
  menit belum bisa (butuh aggTrade). `base.jsonl` tumbuh sekitar 1.440 baris per hari dan tidak dirotasi;
  layar membaca seluruh file tiap kali file itu berubah.
- M7: kode UI halaman Execution tanpa tes otomatis. Judul templat tetap "Dashboard" bila URL halaman dibuka
  langsung (perilaku lama templat, judul baru berganti saat menu samping diklik).
- M7: belum ada indikator garis (EMA, Donchian, VWAP, dan sejenisnya) dan belum ada delta kumulatif di chart
  live. Aggression hanya di tab Research. Footprint chart live (bagian 3) hanya terisi selama sesi hidup;
  `flow.jsonl` tidak dirotasi dan ukurannya di pasar asli belum diukur.
- M6 bagian 2 dan 3: belum ada user data stream; order dikirim sekitar satu candle dasar setelah sinyal dan
  order stop terpicu baru dikenali saat pencocokan berikutnya. Take profit tidak dipasang di bursa.
  `orders.jsonl` tidak dirotasi. Belum pernah diuji ke server Binance, termasuk Algo Order API di Demo Trading.
  Koreksi 1 Jan 2027 (butir di atas dibiarkan sebagai riwayat): order masuk dan order stop lewat Algo Order API
  SUDAH terbukti di Demo Trading (sesi `tn2`). Pengiriman order saat candle mulai (PR #46) dan take profit di
  bursa sudah dibangun tetapi baru diuji dengan bursa tiruan. User data stream tetap belum ada.

## Langkah berikutnya

1. Pemilik: buka halaman API di aplikasi Hyperliquid dan pastikan tidak ada API wallet yang tersisa.
2. Pemilik: review dan merge PR pemindahan pengunduh UI, lalu coba tombol Data Downloader di mesin sendiri.
3. Pemilik, di mesin sendiri (verifikasi yang tidak bisa dilakukan sandbox):
   `python scripts/sync_binance.py --market futures --tf 1m` lalu
   `python scripts/sync_binance.py --market futures --tf 1m --check`. Laporkan bila muncul HTTP 451 atau gap.
4. Pemilik: review dan merge PR M2, lalu jalankan di mesin sendiri
   `python scripts/check_feature_parity.py --start 2026-03-01 --end 2026-03-31` dan laporkan baris terakhirnya.
5. Selesai (29 Des 2026): PR M3 dan perbaikan Python 3.12 sudah di-merge; `risk_check.py` berjalan di mesin
   pemilik terhadap server Binance asli.
6. Pemilik: setujui atau ubah angka bawaan `RiskConfig` (tabel di `docs/RISK_ENGINE.md`), dan sebutkan kisaran
   modal awal (lihat ekuitas terkecil di bagian M3).
7. Pemilik: review dan merge PR M4, lalu jalankan di mesin sendiri `python scripts/run_backtest.py --help`
   (cukup `--help`; menjalankan backtest pada data asli menambah hitungan pengujian). Ambang checklist sudah
   disetujui sementara (29 Des). Yang masih terbuka dari M4: apakah satu walk-forward dihitung 1 pengujian.
8. Selesai (29 Des 2026): PR M4 (#19) dan PR M5 (#20) sudah di-merge. Asumsi M5 belum dikonfirmasi.
   Pemilik: review dan merge PR M6 bagian 1, lalu di mesin sendiri: `pip install -r requirements.txt`
   (ada pustaka baru `websockets`), kemudian
   `python scripts/run_live.py --mode parity --strategy donchian_breakout --tf 60 --start 2024-01-01 --end 2024-06-30 --step 0.001 --min-qty 0.001 --min-notional 50`
   (harus `IDENTIK`; hitungan pengujian tidak bertambah), dan sesi paper pendek ke server Binance asli:
   `python scripts/run_live.py --mode paper --session coba1 --strategy donchian_breakout --tf 15 --step 0.001 --min-qty 0.001 --min-notional 50 --max-minutes 30 --hypothesis "Uji sambungan; tidak ada harapan untung"`
   (menambah 1 pengujian jenis `paper`). Laporkan bila muncul HTTP 451, `StreamGapError`, atau sambung ulang
   berulang. Ini verifikasi pertama stream ke server asli.
   Pertanyaan M6 untuk pemilik: (a) bagian 2 (order ke testnet) dikerjakan sekarang atau setelah M7;
   (b) kill switch cukup menolak order baru, atau harus menutup posisi otomatis; (c) candle pemanasan sesi
   paper boleh berasal dari periode holdout atau tidak (lihat asumsi M6).
   Sesi berikutnya (menunggu jawaban a): M7 chart live dan halaman UI di atas `LiveEngine` dan `KlineStream`,
   atau M6 bagian 2.
   Lanjutan M7 (29 Des 2026): pemilik review dan merge PR #22 lalu PR M7. Di mesin sendiri:
   `python scripts/run_live.py --mode demo --strategy random_entry --tf 5 --session demo` di satu terminal,
   `reflex run` di terminal lain, buka `/terminal/execution`. Lalu coba dengan sesi paper asli (lanjutkan
   `coba1` dengan `--resume`, atau sesi baru) dan laporkan bila lencana keadaan atau candle berjalan tidak
   sesuai. Pertanyaan M7: (d) perlu tidak candle dasar 1 menit disimpan supaya chart bisa lebih halus dari
   timeframe sesi; (e) indikator apa yang ingin ada di chart live; (f) setelah ini M7 bagian 2 (tampilan ML
   dan halaman lain), M6 bagian 2 (order testnet), atau M8.
9. Utang M4 yang bisa diambil kapan saja: data funding historis ke store, git sha di tracker, pembanding acak
   dengan kill switch yang tidak mengunci (supaya pemeriksaan mesin mencakup seluruh periode).
10. Pertanyaan untuk pemilik yang belum dijawab: (a) rumus pita VWAP diganti ke varians tertimbang baku atau
   dibiarkan; (b) fungsi `bollinger` dan Aggression z-score lama diganti ke hitungan eksak atau dibiarkan
   untuk chart. Sampai dijawab, keduanya dibiarkan. Indikator baru di daftar centang UI: ditunda (keputusan
   pemilik).
11. M7 bagian 2 (29 Des 2026): pemilik review dan merge PR M7 bagian 2 (juga PR #24 dan #25 yang masih
   terbuka). Di mesin sendiri: lanjutkan `coba1` dengan `--resume` (candle dasar diisi mundur sekali), buka
   `/terminal/execution`, dan laporkan bila profil, level, atau delta tidak sesuai dengan TradingView
   `BINANCE:BTCUSDT.P`. Pertanyaan: (g) tata letak TPO kiri dan Volume Profile di kanannya sudah pas atau mau
   ditumpuk; (h) bawaan tick per baris 200 cocok atau tidak; (i) perlu garis delta kumulatif (CVD) atau
   tidak; (j) berikutnya sisa M7 (tampilan ML), M6 bagian 2 (order testnet), atau M8.
12. M7 bagian 3 (30 Des 2026): pemilik review dan merge PR #26 lalu PR M7 bagian 3 (berurutan). Di mesin
   sendiri: lanjutkan `coba1` dengan `--resume` (stream transaksi ikut terbuka), buka `/terminal/execution`,
   nyalakan saklar Footprint di kartu Order flow. Ini uji pertama stream aggTrade ke server Binance asli;
   laporkan bila terminal menulis `[footprint] stream transaksi berhenti`, bila banyak candle bertanda
   "sebagian", atau bila angka cakupan jauh dari 100%. Laporkan juga ukuran `flow.jsonl` setelah beberapa
   jam. Pertanyaan: (k) bawaan tick footprint 100 dan perbandingan 3 cocok atau tidak; (l) tick per baris
   otomatis (dipilih dari rentang candle) perlu atau cukup petunjuk di chart; (m) tinggi chart 860 piksel
   saat Footprint menyala sudah pas atau tidak; (n) berikutnya CVD, sisa M7 (tampilan ML), M6 bagian 2, atau
   M8.
   Catatan 30 Des 2026: pemilik memberi tahu sudah punya API key Binance. Kuncinya tidak diminta, tidak
   ditempel, dan belum dipakai kode mana pun (semua yang ada memakai data publik). Baru dibutuhkan di M6
   bagian 2 (order ke testnet; testnet memakai kunci testnet terpisah), dibaca dari environment variable di
   mesin pemilik. Pemilik juga menanyakan Monte Carlo: BELUM ada. Yang ada hanya tulisan di halaman Risk
   Management (`_quant_core_visual/_2_strategy/index.py`) dan rencana di `docs/blueprint/` (VaR Monte Carlo,
   simulasi kurva ekuitas). Tidak termasuk urutan milestone M0 sampai M9; perlu keputusan pemilik kapan
   dikerjakan dan untuk apa (acak ulang urutan trade hasil backtest, atau VaR).
13. Tawaran yang belum diputuskan: "Perbarui saat session berjalan" untuk Prediksi Volatilitas, dan area
   volatilitas di Deep Chart.
14. M6 bagian 2 (30 Des 2026): pemilik review dan merge PR #28. Di mesin sendiri (uji pertama ke
   server Binance): buat kunci di Binance Demo Trading (menu API Management), pastikan akun futures demo mode
   One-way dan BTCUSDT tanpa posisi atau order, lalu
   `export BINANCE_TESTNET_API_KEY=...`, `export BINANCE_TESTNET_API_SECRET=...`, dan
   `python scripts/run_live.py --mode testnet --session tn1 --strategy donchian_breakout --tf 15 --max-minutes 120 --hypothesis "Uji pipa order testnet; tidak ada harapan untung"`.
   Laporkan baris `[testnet]` pertama, pesan error bila ada (terutama HTTP 451, kode -2015, kode -4164, atau
   stream yang tidak tersambung), dan isi `orders.jsonl` setelah satu masuk dan satu keluar. Jangan menempel
   kunci ke chat. Pertanyaan: (o) setiap penolakan order menghentikan cermin, sudah sesuai atau terlalu ketat;
   (p) penutupan otomatis posisi yang tidak dipegang akun paper saat `--resume` boleh atau harus minta
   konfirmasi; (q) langkah berikut untuk jalur order: stop di bursa lewat Algo Order API, order saat sinyal
   (tanpa jeda satu candle), dan user data stream, atau pindah ke M8.
15. M6 bagian 3 (30 Des 2026): pemilik review dan merge PR #28 dulu, lalu PR order stop (PR #29). Uji pertama
   ke server Binance memakai perintah butir 14 apa adanya (order stop aktif sebagai bawaan). Laporkan apakah
   baris "[testnet] order stop terpasang di bursa" muncul setelah order masuk terisi. Bila yang muncul "order
   stop ditolak bursa (kode ...)", catat kodenya, hapus file `KILL` sesi itu, dan jalankan sesi baru dengan
   `--no-exchange-stop`. Pertanyaan: (r) order stop aktif sebagai bawaan sudah sesuai atau tidak; (s) harga
   pemicu memakai harga stop akun paper apa adanya, atau jarak yang sama dari harga isi testnet; (t) take
   profit perlu dipasang di bursa juga atau tidak.
16. M8 (30 Des 2026): pemilik review dan merge berurutan PR #28, PR #29, lalu PR M8 (PR #30). Di mesin
   sendiri: `reflex run`, buka `/terminal/strategy_n_risk`, coba tiga sub-tab dan tombol Muat ulang.
   Pertanyaan: (u) catatan `replay` digabung dengan backtest (berlabel) sudah sesuai atau mau dipisah; (v)
   perlu tidak menjalankan `random_entry` dengan walk-forward dan rentang yang sama dengan `donchian_breakout`
   supaya ada perbandingan yang setara (menambah hitungan pengujian); (w) arsip trade dan kurva modal mau
   disimpan per nomor catatan atau tidak, supaya Detail bisa menampilkan chart; (x) berikutnya M9 (Method
   Library), tab Risk dan Monte Carlo, atau sisa M7 (tampilan ML).
17. M9 tier 1 (30 Des 2026): pemilik review dan merge PR #32 (satu PR ke `main`, memuat juga skor komposit).
   Di mesin sendiri: `git pull`, `reflex run`, buka `/terminal/strategy_n_risk`, lihat kolom Peringkat dan
   Skor di Daftar, lalu sub-tab Metode. Pertanyaan: (y) bobot dan rumus skor komposit sudah sesuai atau mau
   diubah; (z) strategi dengan kurang dari 30 trade tanpa nomor peringkat sudah sesuai, atau cukup peringatan;
   (aa) definisi tier 1 sampai 5 sudah sesuai dengan yang dimaksud; (ab) GARCH dimasukkan sebagai pembanding
   di penilaian model volatilitas (menambah catatan pengujian) atau tidak; (ac) meta-labeling dinilai pada
   data asli di atas `tsmom` atau `donchian_breakout` (pengujian baru) atau tidak; (ad) arsip kurva modal per
   catatan dibuat dulu supaya portofolio, PBO, dan chart di Detail bisa dikerjakan; (ae) berikutnya tier 2
   (Wasserstein pada profile), tier 3 (unduh riwayat funding untuk carry/basis), tab Risk dan Monte Carlo,
   atau sisa M7 (tampilan ML).
18. Jawaban pemilik (30 Des 2026 siang): butir 14 sampai 17 sudah dijawab (tabel di bagian "Jawaban pemilik").
   Pemilik: review dan merge PR jawaban pemilik + arsip + tab Risk. Di mesin sendiri: `git pull`, `reflex run`,
   buka `/terminal/strategy_n_risk`, sub-tab Detail (kartu Kurva modal), lalu tab Risk dan tekan "Jalankan
   simulasi". Yang masih terbuka: (o) dijelaskan ulang, menunggu jawaban: saat bursa menolak satu order,
   program berhenti mengirim order ke bursa untuk sesi itu (akun paper tetap jalan) sampai pemilik memeriksa;
   sudah sesuai, atau penolakan ringan cukup dicatat lalu lanjut; (r) konfirmasi tafsir "ditentukan oleh risk
   management" = order stop di bursa tetap aktif sebagai bawaan; (af) replay perlu tampilan angka sendiri atau
   cukup di Riwayat; (ag) portofolio (gabungan strategi) dikerjakan atau menunggu ada strategi yang layak.
19. Pembanding acak dan meta-labeling (30 Des 2026 siang): tiga pengujian selesai, semuanya BELUM LAYAK
   (T000017, T000018, T000019). Pemilik: review dan merge PR-nya sesudah PR arsip. Pertanyaan (ah):
   meta-labeling dihentikan di sini, atau dicoba satu rancangan baru (ambang mengikuti porsi menang strategi
   dasar, atau label yang menimbang besar hasil)? Rancangan baru = pengujian baru yang menambah hitungan
   keluarga `setup 1 jam` (sekarang 9). Pertanyaan (ai): skor komposit menaruh `meta_tsmom` di peringkat 1
   walau 17 dari 21 jendela ujinya kosong; cukup peringatan (sekarang), atau strategi semacam itu diturunkan
   ke bawah / skornya dikali porsi jendela yang berdagang?
20. Funding, Wasserstein, PBO (30 Des 2026 sore): pemilik review dan merge PR-nya sesudah PR #33 dan #34.
   Di mesin sendiri: `git pull` (berkas funding ikut), lalu bila ingin memperbarui: `python
   scripts/sync_funding.py`. Pertanyaan (aj): strategi lama (`tsmom`, `donchian_breakout`) dijalankan ulang
   dengan `--funding historical`? Itu pengujian baru (menambah hitungan keluarga `setup 1 jam`, sekarang 9) dan
   harus ditulis dulu di pra-registrasi. Pertanyaan (ak): return semua kombinasi grid diarsipkan supaya PBO bisa
   dihitung untuk pengujian berikutnya? Pertanyaan (al): Wasserstein diberi tampilan di tab Research (sesi
   paling mirip) atau cukup sebagai fungsi dulu?
21. Volatilitas ML di Execution dan take profit bursa (30 Des 2026 sore): pemilik review dan merge PR-nya
   paling akhir. Di mesin sendiri: `git pull`, `reflex run`, buka `/terminal/execution`, kartu "Indikator chart",
   sub-tab "Volatilitas ML". Agar statusnya "Tersedia", perbarui perkiraan dulu di tab Machine Learning.
   Pertanyaan (am): saat sesi berjalan, penutupan otomatis tetap ada di dua jalur (stop terlewati lalu
   `stop_close` reduceOnly; take profit macet membuat cermin berhenti). Boleh, atau jalur itu juga harus
   berhenti tanpa order seperti posisi yatim? Pertanyaan (an): garis batas ML perlu ikut memperlebar skala harga
   supaya dua-duanya selalu terlihat?
22. Skor, arsip grid + PBO, funding historis, meta-labeling rancangan kedua (30 Des 2026 malam): pertanyaan (o),
   (r), (ag) sampai (am) sudah dijawab pemilik (tabel di bagian itu). Pemilik: merge berurutan PR #33, #34, #35,
   #36, lalu PR ini. Empat pengujian (T000020 sampai T000023) BELUM LAYAK. Pertanyaan (ao): meta-labeling
   berhenti di sini, atau ada rancangan ketiga? Saran: berhenti; dua rancangan pada data yang sama sudah
   menaikkan keluarga `setup 1 jam` ke 13 dan bukti baru hanya bisa datang dari data sesudah 25 Des 2026.
   Pertanyaan (an) dan (af) masih terbuka.
23. Portofolio dan Kemiripan profil (30 Des 2026 malam): pemilik me-merge PR ini sesudah PR #37. Portofolio
   sengaja kosong sampai ada dua strategi LAYAK. Pertanyaan (ap): arsip kemiripan profil menyimpan 5 sesi
   paling mirip per sesi; perlu dinaikkan (misalnya 20) supaya isian k bebas sampai 20? Itu hanya memperbesar
   parquet, bukan pengujian.
24. Testnet penolakan dan harga terlewati (30 Des 2026 malam): pemilik me-merge PR ini paling akhir, lalu
   menjalankan satu sesi testnet di mesin sendiri (`docs/TESTNET.md`) karena sandbox ditolak Binance (HTTP 451).
   Pertanyaan (aq): bila order penutup ditolak -2022 karena order stop masih terpasang, bolehkah stop
   dibatalkan tepat sebelum order penutup dikirim? (ar): posisi bursa yang berbeda dari catatan atau order
   milik pihak lain ikut ditutup, atau tetap berhenti saja? (as): stop atau take profit yang terpicu tetapi
   belum selesai: ditunggu atau ditutup? (at): posisi yatim saat mulai atau `--resume` ikut ditutup? (au):
   masalah baru saat sesi sedang berhenti perlu satu percobaan penutupan?
25. Tindak lanjut 19.21 WITA (30 Des 2026 malam): pertanyaan (ao), (ap), (aq), (ar), (as), (at) sudah dijawab
   pemilik (tabel di bagian itu). Pemilik: merge PR #37, #38, #39, lalu PR ini; sesudah itu jalankan satu sesi
   testnet di Mac (`docs/TESTNET.md`) dan kirim `orders.jsonl` serta keluaran layarnya, supaya hal yang belum
   pasti (kode -2022, kode harga terlewati, status order terpicu) bisa dicek terhadap bursa. Masih terbuka:
   (au) masalah baru saat sesi sedang berhenti perlu satu percobaan penutupan? (an) dan (af).
26. Risk dan sesi testnet pertama (30 Des 2026 malam): pemilik me-merge PR ini, lalu mengirim hasil sesi `tn1`
   (ringkasan layar saat sesi berhenti dan isi `runtime/live/tn1/orders.jsonl`). Dari situ dicek: step 0,0001
   diterima atau tidak, kode penolakan, status order terpicu, dan apakah ada posisi yang tertinggal (Ctrl+C
   tidak menutup posisi). Sesudah itu pemilik memilih arah berikutnya: (A) menuntaskan jalur testnet, (B)
   stream akun, (C) riset carry/basis dari data funding, (D) halaman Dashboard, (E) beres-beres. Masih terbuka:
   (au), (an), (af).
27. Hasil sesi `tn1` (30 Des 2026 malam): pipa order belum teruji karena tidak ada sinyal. Pemilik menjalankan
   sesi yang lebih panjang (8 jam atau lebih) di Mac. Melanjutkan `tn1` dengan `--resume` tidak menambah hitungan
   pengujian, tetapi sinyal yang muncul selama sesi mati hanya tercatat di akun paper dan tidak dikirim ke
   bursa; bila jedanya panjang, sesi baru (`tn2`, +1 pengujian) lebih bersih. Sesudah itu kirim ringkasan layar
   dan `orders.jsonl`.
28. Execution: kotak posisi dan zoom roda mouse (30 Des 2026 malam): pemilik me-merge PR ini, menarik `main`,
   lalu melihat chart Execution saat `tn2` punya posisi, dan menjawab pertanyaan (av) soal menyeret stop. Sesudah `tn2` berhenti, pemilik mengirim ringkasan akhir dan isi
   `runtime/live/tn2/orders.jsonl`; dari situ dicatat hasil `tn2` (penutupan posisi, pembatalan order stop,
   kode -2022, dan selisih harga isi akibat order bursa yang telat sekitar 61 detik dari harga acuan paper).
29. Risk: batang sebaran (31 Des 2026 dini hari): pemilik me-merge PR ini dan menarik `main`. Berikutnya:
   menyelesaikan chart simulasi strategi di sub-tab baru Strategy (cabang `feat/strategy-sim-chart`: trade arsip
   di atas candle, tombol Indikator dengan daftar dan setting mengambang, Volume Profile dan TPO untuk rentang
   yang ditarik dengan mouse). Alat gambar (garis, kotak) sesudah itu. Masih terbuka: (av), (au), (an), (af),
   dan perbaikan order bursa yang telat sekitar satu menit.
30. Strategy: sub-tab Simulasi (31 Des 2026 dini hari): pemilik me-merge PR #44 dulu, lalu PR ini, menarik
   `main`, dan membuka Strategy > Simulasi. Yang perlu dicek pemilik di Mac: chart tampil untuk catatan yang
   candle 1 menitnya ada di store, daftar Indikator, panel setting, dan seret profil rentang. Berikutnya (pilih
   satu): alat gambar (garis, kotak) di chart Simulasi; menyimpan pilihan indikator sebagai setting bernama;
   atau kembali ke jalur testnet (hasil `tn2`, order bursa yang telat sekitar satu menit). Masih terbuka: (av),
   (au), (an), (af).
31. Order saat candle mulai (31 Des 2026 pagi): pemilik me-merge PR ini, menarik `main`, lalu menjalankan sesi
   testnet baru dan mengirim `orders.jsonl`-nya supaya selisih waktu order yang sebenarnya bisa dicatat.
   Jawaban pemilik pagi ini juga menetapkan dua pekerjaan berikutnya, masing-masing PR sendiri: (a) stop dan
   take profit di chart Execution bisa diseret dan BENAR-BENAR mengubah stop sesi (jawaban (av)); (b) pilihan
   indikator di Strategy > Simulasi disimpan sebagai setting bernama, kecuali TPO, VP, Delta VP, dan Footprint
   yang dibiarkan seperti di Research. Masih terbuka: (au), (an), (af), hasil akhir `tn2`.
32. Kit skrip indikator (31 Des 2026 pagi): pemilik me-merge PR #46 dulu, lalu PR ini, menarik `main`, dan
   mencoba menulis satu indikator sendiri (salin contoh dari `features/kit/examples.py` ke berkas baru di
   `features/custom/`, jalankan ulang aplikasi, pasang dari kelompok "Skrip"). Antrean yang belum dikerjakan,
   masing-masing PR sendiri: (a) stop dan take profit di chart Execution bisa diseret dan benar-benar mengubah
   stop sesi; (b) pilihan indikator Simulasi disimpan sebagai setting bernama, kecuali TPO, VP, Delta VP, dan
   Footprint. Pemberitahuan Reflex 0.12.1.post1: DITUNDA; versi tetap 0.9.11 sampai ada PR naik versi tersendiri
   dengan gerbang penuh dan cek browser semua halaman (0.10 dan 0.12 memuat perubahan yang merusak di state dan
   background task). Masih terbuka: (au), (an), (af), hasil akhir `tn2`.
33. Profil rentang tata letak Research dan footprint (31 Des 2026 pagi): pemilik me-merge PR #46, PR #47, lalu PR
   ini, menarik `main`, dan mencoba di Strategy > Simulasi: seret rentang panjang (lebih dari sebulan), buka
   gerigi, nyalakan Footprint segment dan session. Antrean tetap: (a) seret stop/TP di chart Execution
   benar-benar mengubah stop sesi; (b) pilihan indikator Simulasi sebagai setting bernama, kecuali TPO, VP,
   Delta VP, dan Footprint. Bila rentang 3 bulan terasa lambat tiap kali aplikasi dimulai ulang, potongan 24 jam
   bisa disimpan ke parquet (belum dikerjakan). Masih terbuka: (au), (an), (af), hasil akhir `tn2`.
34. Navigator tanggal di Simulasi (31 Des 2026 pagi): pemilik me-merge PR #46, #47, #48, lalu PR ini, menarik
   `main`, dan mencoba di Strategy > Simulasi: klik tab kaca di tepi bawah, pilih tahun, bulan, tanggal. Arah
   berikutnya dari pemilik: Simulasi setara Research dengan chart lightweight; urutan usulan ada di bagian
   "Simulasi setara Research: yang belum" (mulai dari timeframe bebas dalam menit dan profil per session). Antrean
   lama tetap: (a) seret stop/TP di chart Execution benar-benar mengubah stop sesi; (b) pilihan indikator Simulasi
   sebagai setting bernama, kecuali TPO, VP, Delta VP, dan Footprint. Masih terbuka: (au), (an), (af), hasil akhir
   `tn2`.
35. Timeframe bebas dan profil session di Simulasi (31 Des 2026 siang): pemilik me-merge PR #46, #47, #48, #49,
   lalu PR ini, menarik `main`, dan mencoba di Strategy > Simulasi: isi "Timeframe (menit)" (mis. 15) lalu
   Tampilkan; buka setting "Profil session" untuk menyalakan TPO dan footprint. Pertanyaan ke pemilik: apakah
   "Volume Profile harian" dan "TPO harian" yang lama dibuang dari daftar indikator Simulasi. Berikutnya di daftar
   "Simulasi setara Research": nomor 2 (panel setting enam kartu dan setting bernama), menunggu persetujuan.
36. Sumber transaksi, zona imbalance, garis developing di Simulasi (31 Des 2026 malam): pemilik me-merge PR ini,
   menarik `main`, dan mencoba di Strategy > Simulasi pada tanggal yang berkas aggTrades-nya ada (unduh lewat tab
   Download): buka Setting, nyalakan Footprint, "Area di chart", "Developing", "Median"; baca sumber volume di
   legenda. Pertanyaan ke pemilik: (a) apakah langkah 4 (chart per jam dan per menit Research) masih perlu panel
   terpisah, atau cukup zoom dan ganti timeframe; (b) apakah ringkasan aggTrades perlu disimpan ke parquet supaya
   banyak hari terbuka cepat. Antrean lama tetap: seret stop/TP di chart Execution benar-benar mengubah stop
   sesi. Masih terbuka: (au), (an), (af), hasil akhir `tn2`.
37. Ringkasan aggTrades ke parquet (31 Des 2026 malam): pemilik me-merge PR ini, menarik `main`, lalu (tidak wajib)
   menjalankan `python -m numora_quant._quant_core_calculation._1_data_n_research.io.trade_store` sekali.
   Berikutnya: langkah 4 "Simulasi setara Research" (chart per jam dan per menit sebagai PANEL TERPISAH, keputusan
   pemilik); rencananya diajukan dulu. Antrean lama tetap: seret stop/TP di chart Execution benar-benar mengubah
   stop sesi. Masih terbuka: (au), (an), (af), hasil akhir `tn2`.
38. Squeeze Momentum dan OI (31 Des 2026 malam): pemilik me-merge PR #53 lalu PR #54. Jawaban pemilik untuk langkah
   4: session dipilih lewat navigator tanggal kaca ("1 navigator kaca sesuai usulan"), dan setting digabung ke
   panel yang ada supaya tetap enam kartu ("2 tetap aksimalkan 6"); kata mulai ("lanjut langkah 4") BELUM ada.
   Pertanyaan ke pemilik soal OI: (a) mau unduhan OI futures dari arsip (sejak Sep 2020) beserta indikator OI di
   panel sendiri; (b) untuk gamma exposure, mau pengumpul potret opsi yang dijalankan di Mac (Binance `eapi`,
   maju saja), atau sumber lain. Jangan menulis kode OI sebelum dijawab.
39. Panel per jam dan per menit (31 Des 2026 malam): pemilik me-merge PR #53, #54, lalu PR #55, dan mencoba
   kartu "Per jam dan per menit" di Simulasi. Pertanyaan: (a) cukup satu setting untuk tiga chart, atau mau setting
   terpisah per panel; (b) perlu klik candle di panel per jam untuk memilih blok. Berikutnya di sesi yang sama:
   arsip OI futures, lalu riwayat gamma exposure.
40. Arsip open interest (31 Des 2026 malam): pemilik me-merge PR #53, #54, #55, lalu PR arsip OI, menarik `main`,
   menjalankan `python scripts/sync_open_interest.py` sekali (sekitar 2.068 hari, 47 MB), lalu memasang
   "Open interest (futures)" dari tombol Indikator di Simulasi. Pertanyaan: (a) apakah empat kolom rasio long/short
   mau digambar juga (artinya belum punya kamus resmi); (b) apakah empat potret pemulihan 22 Mei 2021 mau
   dikosongkan. Berikutnya di sesi yang sama: riwayat gamma exposure dari arsip opsi.
41. Riwayat gamma exposure (31 Des 2026 malam): pemilik me-merge PR #53 sampai #56 lalu PR riwayat GEX, menarik
   `main`, menjalankan `python scripts/sync_option_gex.py` sekali (147 hari, sekitar 33 MB, 3 menit), lalu di
   Simulasi melompat ke tanggal antara 18 Mei dan 23 Okt 2023 dan memasang "Gamma exposure" dan "Gamma walls" dari
   tombol Indikator. Pertanyaan: (a) mau pengumpul potret opsi maju (REST `eapi`, dijalankan di Mac, tidak bisa
   diuji dari sandbox) supaya riwayat GEX bertambah mulai sekarang; (b) mau wall menurut open interest terbesar
   sebagai ganti atau tambahan wall menurut GEX; (c) tanda net GEX tetap konvensi call positif, put negatif.
   Jangan memakai GEX sebagai sinyal: datanya 5 bulan dan `gamma_exposure` tetap BLOCKED.
42. Potret opsi maju, wall, rasio (1 Jan 2027): pemilik me-merge PR ini, menarik `main`, menjalankan
   `python scripts/sync_option_gex.py` sekali lagi (membangun ulang berkas GEX lama, tanpa unduh), lalu
   `python scripts/collect_option_gex.py` sekali untuk memastikan pengumpul bekerja dari jaringannya, dan bila mau
   membiarkannya berjalan dengan `--every 60`. Berikutnya di sesi yang sama: fitur unduh yang bisa diklik untuk
   open interest, kline, dan aggTrades dengan daftar tanggal yang sudah dan belum terunduh.
43. Unduhan dari aplikasi dan riwayat unduhan (1 Jan 2027): pemilik me-merge PR potret opsi lalu PR ini, menarik
   `main`, membuka tab Data, dan mencoba: klik baris Transaksi di kartu "Riwayat unduhan", buka sub-tab Belum ada,
   klik Unduh pada satu rentang pendek. Pertanyaan: (a) apakah transaksi dan candle di tanggal holdout mau ikut
   ditolak saat diunduh seperti open interest; (b) apakah candle harian, funding, dan arsip opsi mau masuk riwayat.
44. Legenda dirapikan (1 Jan 2027): pemilik menjalankan `python scripts/sync_option_gex.py` di Mac lalu membuka
   lagi 18 Mei 2023 untuk memastikan gamma tampil. Tawaran yang belum dikerjakan: tombol unduh arsip opsi di tab
   Data (sekarang hanya skrip), dan gamma di tab Research.
45. Halaman Backtesting & Optimization (1 Jan 2027): pemilik me-merge PR legenda lalu PR ini, menarik `main`,
   membuka halaman, dan menjalankan satu backtest pendek. Sesudah menguji di Mac, `research/test_tracker.jsonl`
   dan `research/runs/` berubah dan perlu di-commit. Pertanyaan: (a) lima pengujian sandbox yang dibuang mau
   dihitung atau tidak; (b) apakah perlu tombol batal untuk pengujian yang sedang berjalan; (c) apakah perlu
   memilih beberapa strategi sekaligus. Tawaran lama tetap: tombol unduh arsip opsi di tab Data, gamma di Research.
46. Kotak profil rentang dan gamma per strike (1 Jan 2027): pemilik me-merge PR kotak profil rentang lalu PR
   gamma per strike, menarik `main`, membuka Simulasi, lompat ke tanggal di antara 18 Mei dan 23 Okt 2023, dan
   memasang "Gamma per strike". Pertanyaan: apakah kolomnya lebih baik di kiri, dan apakah gamma di Research
   tetap diinginkan.
47. Tombol unduh (1 Jan 2027): pemilik me-merge PR ini sesudah dua PR di butir 46, menarik `main`, membuka tab
   Data, dan mengklik Open interest, Gamma opsi, lalu Funding di baris "Semua:". Yang perlu dilaporkan: apakah
   funding sesudah holdout (dari REST) berhasil dari Mac. Bila mengganggu, funding bisa dibuat melewati bulan
   yang sudah lengkap.
48. Trade Evaluation (1 Jan 2027): pemilik me-merge PR ini, menarik `main`, membuka halaman Trade Evaluation,
   memilih satu sesi Demo Trading, lalu mengimpor satu berkas riwayat trade akun asli. Yang perlu dilaporkan:
   apakah berkas ekspor Binance diterima (bila ditolak, kirim daftar kolom dari pesan galat), dan apakah
   pemilik ingin funding akun asli ikut dihitung (butuh impor riwayat pendapatan) atau tarikan otomatis lewat
   kunci khusus baca.
49. Snapshot trade (1 Jan 2027): pemilik me-merge PR ini, menarik `main`, membuka Trade Evaluation, lalu mengklik
   beberapa baris di tabel trade sesi Demo Trading. Yang perlu dilaporkan: apakah satu chart yang berganti sudah
   cukup atau ingin galeri satu chart per trade, dan apakah stop yang digeser perlu digambar sebagai garis.
50. Audit gap (1 Jan 2027 malam): pemilik (a) menjalankan `docs/OWNER_VERIFICATION.md` bagian 1 dan 2 dan mengirim
   keluarannya; (b) memilih hitungan untuk X1 sampai X5 (usul 3, pilihan lain 5 atau 0) dan menyetujui atau
   mengubah aturan klasifikasi; (c) menyetujui, mengubah urutan, atau mencoret langkah di "Rencana perbaikan
   prioritas"; (d) memutuskan sesi `tn3` (+1 pengujian). Kode tidak diubah sebelum (c) dijawab.
   Pembaruan 1 Jan 2027, 21.19 WITA: (a) selesai, keduanya lulus. (b), (c), (d) masih menunggu.
51. Chart live riwayat dan posisi Berjarak (3 Jan 2027): pemilik me-merge PR pemilih coin lalu PR ini, menarik
   `main`, membuka Execution, dan mencoba: Indikator profil, Berjarak, ganti posisi; tombol Profil rentang;
   navigator tanggal di bawah layar lalu "Kembali ke live". Pertanyaan: (a) apakah mode Riwayat perlu
   menampilkan penanda trade sesi; (b) apakah profil rentang perlu ikut disimpan; (c) baris pecahan TPO/VP untuk
   coin murah; (d) apakah tab Seasonal dan ML perlu ikut coin aktif.
