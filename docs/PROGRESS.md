# PROGRESS — catatan antar sesi Numora Quant

Dibaca di awal sesi bersama `AGENTS.md`, diperbarui di akhir sesi. Tulis apa adanya, termasuk yang gagal.

Pembaruan terakhir: 29 Des 2026 (sesi M0).

## Status milestone

| Milestone | Isi | Status |
|---|---|---|
| M0 | `AGENTS.md`, struktur, CI, `PROGRESS.md` | Selesai di branch `chore/m0-agents-ci`, menunggu review |
| M1 | Binance client (REST, WebSocket, testnet) dan pipeline data | Belum. Sudah ada: REST klines, `ParquetStore`, pengunduh di UI |
| M2 | Fitur dan indikator mode batch dan inkremental, uji paritas | Belum. Sudah ada: fitur batch (TPO, VP, Footprint, Aggression) |
| M3 | Risk engine dasar | Belum |
| M4 | Backtest, walk-forward, test tracker | Belum |
| M5 | ML: pembanding, HAR-X, LightGBM, GMM/HMM, conformal | Sebagian: GMM dan Prediksi Volatilitas sudah ada (PR #10) |
| M6 | WebSocket market data dan live engine (replay, paper, testnet) | Belum |
| M7 | Chart live dan halaman UI | Belum |
| M8 | Strategy List, Detail, perbandingan | Belum |
| M9 | Method Library tier 1, lalu tier berikutnya | Belum |

## Yang sudah ada (jangan ditulis ulang)

PR bertumpuk dan semuanya belum di-merge: #8 ke `main`, #9 di atas #8, #10 di atas #9, PR M0 di atas #10.

- `main`: Pilar 1 tahap 1–7. `load_features()` sebagai pintu tunggal data, registry fitur dan labeler
  (lihat `docs/CONTRIBUTING_FEATURES.md` dan `docs/CONTRIBUTING_LABELERS.md`), `io/binance_api.py` (REST klines
  spot dan futures), `io/parquet_store.py`, resampler, TPO, Volume Profile, Footprint, Aggression.
- PR #8: perbaikan sinkron volume Bear/Bull TPO dengan Footprint.
- PR #9: drill-down chart Research (Volume Profile per jam dan per menit), panel Setting chart, tab Seasonal,
  profil volatilitas.
- PR #10: tab Machine Learning. Tipe candle (GMM, dengan normalisasi nama hari) dan Prediksi Volatilitas
  (HAR-X + LightGBM untuk range, LightGBM kuantil untuk area harga, dihitung maju tiap bulan).
- Folder pilar 2–5 di `_quant_core_visual` hanya halaman kosong; di `_quant_core_calculation` baru `__init__.py`.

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
- Sampai test tracker ada (M4), setiap pengujian baru dicatat manual di bagian ini.

## Keputusan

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
- 28 Des 2026: HAR biasa, HMM, DTW, dan GARCH dikeluarkan dari halaman Prediksi Volatilitas.
- GMM dan HMM memakai range dan volume yang sudah dinormalisasi terhadap nama hari.

## Utang dan risiko yang diketahui

- KEAMANAN: repo ini publik dan kunci rahasia Hyperliquid pernah ter-commit (`config.json` dan dokumen
  keamanan), masih terbaca di riwayat git. Pemeriksaan 29 Des 2026 lewat API publik Hyperliquid (tanpa
  menandatangani apa pun): kunci itu bukan kunci dompet utama; alamatnya tidak terdaftar sebagai API wallet
  di mainnet maupun testnet (`userRole` = missing); akun tidak punya API wallet aktif (`extraAgents` kosong).
  Jadi saat diperiksa kunci itu tidak bisa dipakai untuk trading. Jangan pernah menyetujui (approve) alamat
  kunci itu lagi dan jangan mengirim dana ke alamatnya.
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
- PR #8, #9, #10 belum direview dan belum diperiksa di browser mesin pemilik.
- Docker, pre-commit, pemindai rahasia, dan lockfile dependensi belum ada.

## Langkah berikutnya

1. Pemilik: buka halaman API di aplikasi Hyperliquid dan pastikan tidak ada API wallet yang tersisa.
2. Pemilik: review dan merge berurutan #8, #9, #10, lalu PR M0.
3. Sesi berikutnya, M1: baca dokumentasi resmi Binance terbaru, lalu rencanakan client REST + WebSocket
   (data publik dan testnet, tanpa kunci), pipeline historis ke Parquet, validasi data (gap, duplikat,
   timestamp), dan update inkremental. Pakai ulang `io/binance_api.py` dan `ParquetStore`, jangan menulis ulang.
4. Tawaran yang belum diputuskan: "Perbarui saat session berjalan" untuk Prediksi Volatilitas, dan area
   volatilitas di Deep Chart.
