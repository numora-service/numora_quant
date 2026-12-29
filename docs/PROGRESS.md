# PROGRESS — catatan antar sesi Numora Quant

Dibaca di awal sesi bersama `AGENTS.md`, diperbarui di akhir sesi. Tulis apa adanya, termasuk yang gagal.

Pembaruan terakhir: 29 Des 2026 (sesi M1).

## Status milestone

| Milestone | Isi | Status |
|---|---|---|
| M0 | `AGENTS.md`, struktur, CI, `PROGRESS.md` | Selesai, sudah di `main` |
| M1 | Binance client (REST, WebSocket, testnet) dan pipeline data | Selesai, sudah di `main` (PR #13). Pemindahan pengunduh UI ke `sync_klines` di branch `feat/m1-ui-downloader-sync`, menunggu review. REST futures dan testnet belum diuji ke server asli (lihat bawah) |
| M2 | Fitur dan indikator mode batch dan inkremental, uji paritas | Belum. Sudah ada: fitur batch (TPO, VP, Footprint, Aggression) |
| M3 | Risk engine dasar | Belum |
| M4 | Backtest, walk-forward, test tracker | Belum |
| M5 | ML: pembanding, HAR-X, LightGBM, GMM/HMM, conformal | Sebagian: GMM dan Prediksi Volatilitas sudah ada (PR #10) |
| M6 | WebSocket market data dan live engine (replay, paper, testnet) | Belum |
| M7 | Chart live dan halaman UI | Belum |
| M8 | Strategy List, Detail, perbandingan | Belum |
| M9 | Method Library tier 1, lalu tier berikutnya | Belum |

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
- Isi PR #8, #9, #10 sudah di `main` tetapi belum direview baris per baris.
- Status unduhan (`JobBoard`) hanya ada di memori satu proses backend.
- Docker, pre-commit, pemindai rahasia, dan lockfile dependensi belum ada.

## Langkah berikutnya

1. Pemilik: buka halaman API di aplikasi Hyperliquid dan pastikan tidak ada API wallet yang tersisa.
2. Pemilik: review dan merge PR pemindahan pengunduh UI, lalu coba tombol Data Downloader di mesin sendiri.
3. Pemilik, di mesin sendiri (verifikasi yang tidak bisa dilakukan sandbox):
   `python scripts/sync_binance.py --market futures --tf 1m` lalu
   `python scripts/sync_binance.py --market futures --tf 1m --check`. Laporkan bila muncul HTTP 451 atau gap.
4. Sesi berikutnya, M2: fitur dan indikator mode batch dan inkremental dengan uji paritas. Pakai fitur batch
   yang sudah ada (TPO, VP, Footprint, Aggression) sebagai acuan, jangan menulis ulang.
5. Tawaran yang belum diputuskan: "Perbarui saat session berjalan" untuk Prediksi Volatilitas, dan area
   volatilitas di Deep Chart.
