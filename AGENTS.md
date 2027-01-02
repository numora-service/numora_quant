# AGENTS.md — aturan kerja untuk agen di repo Numora Quant

Baca file ini dan `docs/PROGRESS.md` di awal setiap sesi. Repo ini adalah satu-satunya memori antar sesi:
apa pun yang tidak tertulis di sini atau di `docs/` dianggap tidak diketahui sesi berikutnya.

Pemilik: Surya. Balas dan tulis dokumen dalam Bahasa Indonesia, kalimat sederhana, tanpa klaim berlebihan.

## 1. Awal dan akhir sesi

Awal sesi:
1. Baca `AGENTS.md` dan `docs/PROGRESS.md`, lalu ringkas status ke pemilik.
2. Kerjakan SATU milestone. Jangan memulai milestone berikutnya sebelum yang sekarang lulus semua pemeriksaan.
3. Untuk perubahan besar: tulis rencana (file yang dibuat dan diubah), tunggu persetujuan, baru eksekusi.

Akhir sesi:
1. Semua perintah di bagian 8 lulus.
2. Commit ke branch baru, buka satu PR kecil. Jangan merge tanpa persetujuan pemilik.
3. Perbarui `docs/PROGRESS.md`: apa yang selesai, apa yang gagal, keputusan, dan langkah berikutnya.

## 2. Struktur folder (jangan diubah)

```
numora_quant/
  _quant_core_calculation/        logika murni: tanpa Reflex, tanpa Plotly, tanpa FastAPI
    _1_data_n_research/           io/ (Binance, Parquet), normalize/ (validasi), features/, labelers/, analytics/ (ML;
                                  analytics/ml/ = pembanding, HMM, conformal, penilaian), tests/
    _2_strategy/                  strategi, risk engine, method library
    _3_backtest_n_optimizing/     backtest, walk-forward, test tracker
    _4_execution_n_paper_trade/   live engine, akun paper, stream WebSocket, replay, demo, folder sesi,
                                  session_view (pembaca folder sesi untuk layar), trade_stream dan trade_flow
                                  (transaksi untuk Footprint chart live); adapter order: belum
    _5_evaluation/                Trade Evaluation: trade_log (sesi engine dan impor berkas akun asli),
                                  report (angka), view (isi layar), snapshot (chart satu hari per trade,
                                  kiriman berbentuk sama dengan sim_view). Panduan: docs/TRADE_EVALUATION.md
  _quant_core_visual/             state Reflex, chart Plotly, halaman UI; folder pilar bernama sama
                                  (_4_execution_n_paper_trade = halaman Execution, chart live)
  _components/                    komponen UI bersama (navigation, card, chart, template)
assets/                           lightweight_chart.js (TradingView Lightweight Charts 5.4.0, jangan diedit),
                                  numora_live_chart.js (pembungkus chart live)
docs/                             PROGRESS.md, blueprint/, panduan menambah fitur dan labeler
research/                         test_tracker.jsonl (catatan semua pengujian; hanya ditambah, tidak diedit)
runtime/                          live/<sesi>/ folder sesi live engine; hasil jalan, tidak di-commit
scripts/                          perintah sekali jalan (sync data, paritas, risk check, backtest, penilaian ML,
                                  live engine)
```

Aturan impor:
- `_quant_core_calculation` tidak boleh mengimpor `reflex`, `plotly`, atau apa pun dari `_quant_core_visual`.
- `_quant_core_visual` memakai fungsi dari `_quant_core_calculation`; rumus tidak ditulis ulang di UI.
- Strategi tidak memanggil API exchange langsung, selalu lewat adapter.

Letak milestone: M1 di `_1_data_n_research/io`, M2 di `features`, M3 di `_2_strategy`, M4 di
`_3_backtest_n_optimizing`, M5 di `_1_data_n_research/analytics`, M6 di `_4_execution_n_paper_trade`,
M7 dan M8 di `_quant_core_visual`, M9 di `_2_strategy`.

## 3. Konvensi kode

- Python 3.14 untuk pengembangan, Reflex 0.9.11 (terkunci di `requirements.txt`; jangan naik atau turun versi
  tanpa izin). Kode wajib tetap jalan di Python 3.12 dan 3.13: jangan pakai sintaks khusus 3.13 atau 3.14
  (contoh: `except A, B:` tanpa kurung). CI menjalankan semua gerbang di 3.12 dan 3.14.
- Fungsi dan variabel `snake_case`, class `PascalCase`, state Reflex berakhiran `_State`, konstanta `HURUF_BESAR`.
- Kode baru wajib memakai type hints dan docstring singkat berbahasa Indonesia yang menjelaskan apa dan
  satuannya (persen, log, poin, UTC atau WITA).
- Tes di `tests/test_<modul>.py` dalam paket pilarnya, memakai data buatan atau file sementara, bukan jaringan.
- Nama folder dan impor harus sama persis huruf besar kecilnya (Linux dan CI membedakannya; macOS tidak).
- Kode lama punya daftar pengecualian per file di `pyproject.toml` (lint, format, mypy). Jangan menambah
  baris ke daftar itu; hapus barisnya bila file sudah dirapikan. Kode lama tidak diformat ulang secara massal.
  File baru di folder mana pun diperiksa penuh. File tes boleh tanpa type hints.
- Analisis berat disimpan ke Parquet agar aplikasi tinggal membaca, bukan menghitung ulang tiap kali.
- Indikator yang dipakai live engine wajib punya mode batch dan mode inkremental yang didaftarkan lewat
  `register_incremental` dan lulus uji paritas (`docs/INCREMENTAL_FEATURES.md`). Simpangan baku bergulir
  memakai `rolling_mean_std`, bukan `rolling().std()` pandas (galatnya menumpuk seiring panjang data).
- Mengubah kolom waktu menjadi angka: lewat `epoch_ms` atau samakan satuannya dulu dengan `.dt.as_unit`.
  `astype("int64")` memberi angka dalam satuan kolom itu (ns, us, atau ms), bukan selalu nanodetik.
- Setiap order (backtest, paper, testnet, live) wajib lewat `RiskEngine.evaluate` (`docs/RISK_ENGINE.md`).
  Order pembuka wajib punya stop. Ukuran dibulatkan ke bawah, tidak pernah ke atas. Order pengurang posisi
  tidak boleh diblokir. Aturan ukuran order bursa diambil dari `exchangeInfo`, tidak ditulis tetap di kode.

## 4. Aturan tetap dari pemilik

- "Move, Don't Rewrite": kode TPO, Volume Profile, Aggression, dan Footprint dipertahankan. Footprint tetap
  fitur penuh. Tampilan baru ditambahkan sebagai pilihan setting, bukan pengganti.
- `GLASS_STYLE` (gaya navigasi bulanan dan tahunan) dan isinya tidak diubah. Per 29 Des 2026 nama ini tidak
  ditemukan di kode terlacak, jadi tanyakan pemilik sebelum menyentuh gaya navigasi tersebut.
- Waktu: nama file dan batas hari memakai UTC; kolom `datetime` di file store berzona Asia/Makassar (keputusan
  pemilik 29 Des 2026) dan selalu dibaca sebagai instan sadar zona; tampilan Asia/Makassar (WITA).
  Satu session = 08.00 WITA sampai 08.00 WITA esok hari. Median session = (High - Low) / 2 + Low. "Session close" berarti akhir session.
- Sumber data utama Binance (BTCUSDT perpetual USD-M).
- Hyperliquid tidak dipakai (keputusan 29 Des 2026). Jangan menambah kode, kunci, atau dependensi Hyperliquid
  tanpa permintaan pemilik.
- Timeframe dipilih bebas dalam menit lewat input angka, bukan tombol tetap. Input angka lain juga bebas.
- Persentase ditampilkan satu warna dengan opacity (makin tinggi makin pekat), bukan merah dan hijau.
- Chart tidak boleh menangkap scroll halaman (`scrollZoom` mati). Pengecualian atas permintaan pemilik (30 Des
  2026): chart live halaman Execution men-zoom dengan roda mouse lewat saklar "Zoom roda mouse" (bawaan nyala).
- Setting dikelompokkan dalam kartu seperti panel Setting di tab Research, paling banyak 6 kartu, bagian
  yang berkaitan masuk sub tab. Tabel dan filter hanya menampilkan fitur per candle yang dicentang.
- Setiap fitur ML menampilkan penjelasan: apa ini, kegunaan, cara baca, batasan. Di atas tiap tabel ada
  panduan baca singkat. Pemilik awam ML: jelaskan dengan bahasa sehari-hari.
- Range dan volume dinormalisasi terhadap nama hari sebelum masuk GMM atau HMM.

## 5. Definition of done

Satu pekerjaan selesai bila semuanya terpenuhi:
1. Kode di tempat yang benar (bagian 2) dengan type hints dan docstring.
2. Unit test untuk logika baru, termasuk tes "tidak memakai masa depan" bila menyangkut prediksi atau sinyal.
3. `ruff check .`, `ruff format --check .`, `mypy`, dan `pytest --cov` lulus di lokal dan di CI.
4. Bila menyentuh UI: dijalankan dan diperiksa di browser, bukan hanya lulus tes.
5. `docs/PROGRESS.md` diperbarui; dokumen terkait ikut diperbarui.

## 6. Larangan keras

- Tidak ada order live tanpa izin eksplisit pemilik pada sesi itu. Mode LIVE nonaktif secara bawaan.
- Tidak ada API key, secret, atau token di kode, log, tes, dokumen, commit, maupun deskripsi PR. Kunci hanya
  dibaca dari environment variable di mesin pemilik. Jangan meminta kunci asli; pakai data publik dan testnet.
- Holdout tidak disentuh kecuali pada evaluasi final. Setiap pembukaan dicatat di `docs/PROGRESS.md`
  (tanggal, apa yang diuji, hasilnya), termasuk bila hasilnya buruk.
- Tidak ada look-ahead: fitur pada waktu t hanya memakai data sampai t, eksekusi paling cepat di t+1.
- Tidak mengklaim profit. Hasil dilaporkan apa adanya beserta jumlah trade, biaya, dan jumlah pengujian.
- Tidak menjalankan proses 24 jam di environment agen. Kode live diuji lewat mock atau replay.
- Tidak menulis ulang riwayat git (force push, filter-repo) dan tidak menghapus file pemilik tanpa izin.

## 7. Aturan riset

- Pembagian data BTCUSDT: latih 2020–2023, validasi 1 Jan 2024–30 Apr 2026, holdout 1 Mei–25 Des 2026.
  Data sesudah 25 Des 2026 adalah uji maju (forward test).
- Biaya bawaan 0,1% pulang pergi; tambahkan slippage dan funding bila relevan.
- Hipotesis, metrik, dan kriteria lulus ditulis sebelum diuji. Setiap pengujian strategi dijalankan lewat
  `scripts/run_backtest.py` (atau `run_strategy` / `run_walk_forward` di `_3_backtest_n_optimizing/runner.py`),
  yang otomatis mencatatnya ke `research/test_tracker.jsonl`. Jangan memanggil `run_backtest` langsung untuk
  menilai strategi, jangan mengedit atau menghapus baris tracker, dan jangan memakai file tracker lain untuk
  menyembunyikan percobaan. Makin banyak yang dicoba, makin besar peluang kebetulan; hitungan itu dipakai
  untuk koreksi pengujian berganda. Pengujian di luar runner (misalnya model ML) dicatat dengan
  `TestTracker.append`.
- Holdout hanya dibuka lewat `--open-holdout --holdout-reason "..."` (`TestTracker.open_holdout`), yang
  mencatat pembukaan sebelum data dibaca. Hanya untuk evaluasi final dan hanya dengan izin pemilik.
- Strategi baru didaftarkan di `_2_strategy/strategies/` mengikuti kontrak sinyal di `base.py`: sinyal di
  baris t hanya boleh memakai data sampai tutup candle t; eksekusi paling cepat di harga buka candle t+1.
  Panduan lengkap: `docs/BACKTEST.md`.
- Halaman Backtesting & Optimization (`_quant_core_visual/_3_backtest_n_optimizing/`) tidak punya jalur hitung
  sendiri: `run_form.build_plan` menyusun argumen dan `run_form.run` memanggil `cli.main`. Setiap klik jalankan
  menambah satu catatan tracker dan satu arsip. Jangan menambah cara membuka holdout, `--rearchive`, atau
  `--no-archive` dari halaman, dan jangan melonggarkan gerbang "Periksa isian" + tanda paham. Tes halaman ini
  wajib memakai tracker dan arsip sementara, bukan `research/`.
- Live engine (`_4_execution_n_paper_trade/engine.py`) memanggil fungsi strategi yang sama pada riwayat candle
  yang sudah tutup, lalu mengeksekusi baris terakhirnya di candle berikutnya. Jangan menulis versi "live" dari
  sebuah strategi. Perubahan aturan eksekusi di mesin backtest wajib diikuti di live engine; tes paritas di
  `test_live_engine.py` menjaga keduanya tetap sama sampai angka terakhir.
- Order live dikirim saat candle dasar berikutnya MULAI (`LiveEngine.on_open`, dipanggil dari pembaruan
  pertama candle itu di `KlineStream.updates`), bukan saat candle itu tutup. Dari candle yang belum tutup
  HANYA harga buka yang boleh dipakai; high, low, close, dan volume-nya belum final dan tidak boleh masuk ke
  keputusan. Replay dan paritas tidak memanggil `on_open`; hasil akun paper harus tetap sama persis
  (`tests/test_order_at_open.py`).
- `scripts/run_live.py --mode replay` adalah pengujian strategi (1 pengujian, hipotesis wajib). `--mode paper`
  dicatat 1 pengujian saat sesi dimulai. `--mode parity` adalah pemeriksaan mesin (hitungan 0, tidak mencetak
  untung rugi). Tidak ada mode LIVE di engine sesi; order sungguhan butuh izin eksplisit pemilik. Panduan:
  `docs/LIVE_ENGINE.md`.
- Satu-satunya jalur uang asli adalah tiket order MANUAL di halaman Execution (`manual_orders.py`,
  `io/binance_real.py`; izin pemilik 2 Jan 2027). `RealMoneyClient` hanya bisa dibuat bila `NUMORA_REAL_MONEY=1`.
  Jangan memakainya dari engine sesi, strategi, atau skrip otomatis tanpa izin baru dari pemilik.
- `--mode testnet` adalah sesi paper yang kejadian masuk dan keluarnya dicerminkan sebagai order MARKET ke
  Binance Demo Trading (`exchange_mirror.py`), dicatat 1 pengujian saat mulai. Permintaan bertanda tangan hanya
  lewat `io/binance_signed.py`, yang menolak pasar selain `futures_testnet`; jangan menambah jalan pintas ke
  alamat produksi. Kunci testnet dibaca dari `BINANCE_TESTNET_API_KEY` dan `BINANCE_TESTNET_API_SECRET` (nama
  sengaja berbeda dari kunci akun asli). Order yang nasibnya tidak diketahui tidak dikirim ulang. Panduan:
  `docs/TESTNET.md`.
- Model ML wajib dibandingkan dengan pembanding sederhana (naif, HAR, GARCH) dan dihitung maju (walk-forward).
  Target ML: besar gerakan, range, kuantil risiko, sisi breakout, rezim. Bukan arah murni.
- Sebuah metode baru boleh disebut layak bila: tanpa look-ahead, biaya realistis, trade cukup (di bawah 30
  diberi peringatan), signifikan setelah koreksi pengujian berganda, stabil lintas periode, dan punya tes
  serta dokumentasi. Metode yang butuh data tick atau opsi berstatus BLOCKED sampai datanya ada.
- Detail endpoint, rate limit, dan WebSocket Binance diambil dari dokumentasi resmi terbaru, tidak dikarang.
  Fakta yang dipakai kode dan tautan sumbernya dicatat di `docs/BINANCE.md`; perbarui file itu dan `CHECKED_ON`
  di `io/binance_endpoints.py` setiap kali mengecek ulang.
- Akses Binance lewat `BinanceRestClient` (bobot, 429, 418 sudah ditangani) dan `sync_klines`. Jangan menulis
  pemanggil HTTP baru. Tes tidak boleh memakai jaringan; pakai sesi tiruan di `tests/_binance_fakes.py`.

## 8. Perintah standar

Semua dari root repo.

```bash
pip install -r requirements.txt -r requirements-dev.txt   # pasang
ruff check .                                               # lint
ruff format --check .                                      # format (file lama dikecualikan)
mypy                                                       # type check _quant_core_calculation
pytest --cov                                               # tes dan coverage (batas bawah 60%)
python -c "import numora_quant.numora_quant"               # uji impor aplikasi
reflex run                                                 # jalankan aplikasi, lalu buka http://localhost:3000
python scripts/sync_binance.py --market futures --tf 1m    # unduh candle yang belum ada (sekali jalan)
python scripts/sync_binance.py --market futures --tf 1m --check   # periksa gap dan duplikat data tersimpan
python scripts/check_feature_parity.py --start 2026-03-01 --end 2026-03-31   # paritas indikator batch vs inkremental
python scripts/risk_check.py --side long --equity 1000 --entry 90000 --atr 150   # ukuran posisi dan batas risiko
python scripts/run_backtest.py --strategy donchian_breakout --tf 60 --start 2024-01-01 --end 2026-04-30 \
  --family "setup 1 jam" --hypothesis "..."                # satu backtest; SELALU menambah hitungan pengujian
python scripts/run_backtest.py --strategy donchian_breakout --tf 60 --walk-forward --grid entry_period=24,48,96 \
  --train-days 365 --test-days 90 --start 2020-01-01 --end 2026-04-30 --family "setup 1 jam" --hypothesis "..."
python scripts/ml_evaluate.py --start 2020-01-01 --end 2026-04-30   # nilai model volatilitas; menambah 5 pengujian
python scripts/run_live.py --mode parity --strategy donchian_breakout --tf 60 --start 2024-01-01 --end 2024-06-30 \
  --step 0.001 --min-qty 0.001 --min-notional 50           # live engine vs backtest; hitungan pengujian 0
python scripts/run_live.py --mode replay ... --hypothesis "..."     # replay candle tersimpan; menambah 1 pengujian
python scripts/run_live.py --mode paper --session coba1 ... --hypothesis "..."   # paper di data langsung (mesin pemilik)
python scripts/run_live.py --mode testnet --session tn1 ... --hypothesis "..."   # paper + order uang mainan ke Binance
                                                           # Demo Trading (mesin pemilik, butuh kunci testnet di env)
python scripts/run_live.py --mode demo --strategy random_entry --tf 5 --session demo   # candle BUATAN untuk mencoba
                                                           # halaman Execution; hitungan pengujian 0; berhenti 10 menit
```

Setiap kali `run_backtest.py` dijalankan pada data asli, satu baris ditambahkan ke `research/test_tracker.jsonl`;
`ml_evaluate.py` menambah lima (satu per kandidat model, lihat `docs/ML.md`); `run_live.py` menambah satu per
replay dan per sesi paper atau testnet baru, dan satu catatan berhitungan 0 per cek paritas. Mode demo tidak menyentuh
tracker itu.
Untuk mencoba-coba perintahnya tanpa menambah hitungan, pakai data buatan di tes, bukan `--tracker` lain.

## 9. Catatan Reflex 0.9.11

- `on_change` pada `segmented_control` ditulis `lambda v: State.handler(v)`.
- `rx.flex` memakai `spacing=`, bukan `gap="2"`. Kotak pembungkus `rx.plotly` diberi `min_height`.
- Hot reload sering macet setelah kode berubah: matikan lalu jalankan ulang `reflex run`.
- File data yang ditulis aplikasi ke dalam folder project tidak boleh memicu hot reload. Pola yang diabaikan
  ada di `rxconfig.py` (`.parquet`, `.tmp`, `.jsonl`; `.json` sudah bawaan Reflex); tambah polanya bila menulis jenis file baru, dan jaga lewat
  `tests/test_rxconfig.py`. Tanpa itu backend restart di tengah unduhan.
- Pekerjaan lama dari tombol (mis. unduhan) ditulis sebagai `@rx.event(background=True)` dan state hanya
  diubah di dalam `async with self`, supaya tampilan tidak terkunci.
- LightGBM dipakai dengan `n_jobs=1`; tanpa LightGBM, kode jatuh ke scikit-learn.
- Halaman Strategy (M8) hanya PEMBACA: semua teksnya dari `_3_backtest_n_optimizing/strategy_view.py`, yang
  membaca `STRATEGY_REGISTRY` dan test tracker. Tidak ada rumus di state, tidak ada pengujian yang dijalankan
  dari halaman, tidak ada pemilihan hasil terbaik, dan catatan yang menyentuh holdout tidak pernah ditampilkan.
  Daftar diurutkan dengan skor komposit (`composite_score`); strategi rugi mendapat skor 0, strategi dengan
  kurang dari 30 trade diberi peringatan tetapi tetap diberi nomor peringkat, dan skor walk-forward dikali
  bagian jendela uji yang berdagang (`fold_coverage`). Catatan `replay` dipisah: bukan
  hasil historis. Peringkat bukan putusan layak.
  Panduan: `docs/STRATEGY_UI.md`.
- Panel per jam dan per menit di Simulasi (`_sim_tab._drill_card`, chart `numora-sim-hour-chart` dan
  `numora-sim-minute-chart`) TIDAK punya penyusun sendiri: keduanya memanggil `sim_view.build(spans=...)` dengan
  rentang dari `sim_view.block_spans`. Ukuran blok dan pemindahan pilihan blok memakai fungsi Research
  (`drill_block_minutes`, `drill_blocks`, `remap_blocks` di `research_chart_opt.py`); jangan ditulis ulang.
  Timeframe kedua panel ada di kartu Umum panel Setting (tetap enam kartu). Panel hanya dihitung ulang bila
  pilihannya berubah (`_hour_sig`, `_minute_sig`).
- Navigator tanggal kaca (tahun, bulan, chart bulanan Plotly, kisi tanggal) ada di SATU tempat:
  `research_cmp/date_navigator.py`, dipakai tab Research dan sub-tab Simulasi. Jangan disalin; nilai gaya kacanya
  jangan diubah. Halaman lain memakainya dengan `date_navigator(on_pick=<kejadian>)`: `on_pick` dijalankan sesudah
  `Chart_State.Selected_Days` berubah (Simulasi: `Sim_State.open_days` -> `sim_view.build(window=...)`). Halaman
  yang tidak menampilkan chart session Research wajib memanggil `Chart_State.pause_figures` saat dipasang
  (`Session_Figures`, `Hour_Figures`, `Minute_Figures` berat: belasan detik per klik); halaman Research memanggil
  `resume_figures` dan `CalendarViewState.restore_view` di `on_load`.
- Sub-tab Simulasi (halaman Strategy) juga PENAMPIL: `sim_view.py` menggambar trade ARSIP di atas candle store;
  strategi tidak dijalankan ulang, tracker tidak ditulis, hitungan pengujian tidak bertambah, dan catatan atau
  candle di holdout tidak dibaca. Indikatornya dari katalog `_2_strategy/chart_indicators.py` (satu-satunya
  sumber daftar; menambah indikator = `register(ChartIndicator(...))`, layar tidak diubah) dan wajib lolos
  `test_lines_never_use_later_candles`. Garis strategi dari `StrategySpec.plots`, yang tidak boleh dipanggil
  backtest maupun engine live. Profil rentang lewat `live_profile.range_profile` (tetap `Segmented_TPO`;
  paling panjang 92 hari; tick diperbesar otomatis lewat `fit_ticks` supaya tidak lebih dari 800 baris).
  Chartnya memakai `assets/numora_live_chart.js` yang sama dengan Execution (`chart_script` di
  `_sim_states.py`); perubahan di berkas JS itu wajib dicek di dua halaman. Zoom roda mouse mengikuti saklar,
  sama dengan Execution. Footprint, Volume Profile, dan delta profil Simulasi (rentang dan session) tetap lewat
  `Segmented_TPO` (`live_profile.range_profile`, `range_footprints`, `footprint_rows`). Sumber volumenya per
  potong 24 jam: transaksi (aggTrades) HANYA bila berkas hari itu ada dan jumlah koinnya cocok dengan volume
  candle (selisih paling banyak 1%, `live_profile.window_trades`); selain itu candle 1 menit, dan Bull/Bear =
  arah candle 1 menit, bukan sisi agresor. Hasilnya membawa `source` (`trades`, `candle`, `mixed`) dan legenda
  WAJIB menuliskannya. Berkas transaksi hanya dibaca lewat `io/trade_store.TradeDays` (dibatasi rentang candle
  yang sudah lolos cek holdout; paling banyak 3 hari diringkas di memori); jangan membaca parquet aggTrades
  langsung dari `sim_view.py` atau kode UI. Ringkasan per (menit, harga, sisi) disimpan di folder tetangga
  `aggtrades_1m/` dan hanya dipakai bila cap sumbernya (versi, ukuran, waktu ubah berkas mentah) cocok; jangan
  menaruh berkas lain di folder `aggtrades/` (folder itu di-glob `*.parquet` oleh kode lain), dan naikkan
  `SUMMARY_VERSION` bila isi ringkasan berubah. Open interest futures hanya dibaca lewat
  `io/metrics_store.read_metrics` (folder `futures/metrics/`, satu parquet per hari UTC; rentang yang menyentuh
  holdout ditolak) dan dipasangkan ke candle lewat `metrics_store.align` (potret terakhir SEBELUM candle tutup,
  lubang tidak ditambal); indikator yang butuh kolom itu didaftarkan di `chart_indicators.METRICS_KEYS`. Arti
  empat kolom rasio di arsip itu sudah dicocokkan dengan REST (tabel di `docs/DATA_OPEN_INTEREST.md`): tiga rasio
  long/short digambar oleh indikator `long_short_ratio`; kolom rasio taker hanya berlaku untuk jendela 5 menit,
  jadi `taker_ratio` dihitung dari kolom taker buy candle, bukan dari arsip. Belum ada yang diuji sebagai sinyal.
  Gamma exposure hanya dihitung di `io/option_store.gex_table` dan dibaca lewat `io/option_store.read_gex` (folder
  `option/gex_1h/`; tabel kontrak mentah di `option/eoh/`); isinya arsip 18 Mei sampai 23 Okt 2023 ditambah potret
  maju yang dikumpulkan `scripts/collect_option_gex.py` (REST `eapi`, hanya `io/option_store.fetch_snapshot`, tanpa
  API key, tidak bisa dijalankan dari sandbox). Wall = strike dengan open interest terbesar (`call_oi_wall`,
  `put_oi_wall`); wall menurut GEX sudah dibuang, jangan dipasang lagi tanpa ukuran baru. Bila `GEX_COLUMNS`
  berubah, berkas lama dihitung ulang dari `option/eoh/` (lihat `_current`). Tanda net GEX adalah konvensi, dan
  `gamma_exposure` tetap BLOCKED: jangan memakainya sebagai sinyal atau menyebutnya GEX pasar. Unduhan dari
  aplikasi (tab Data) lewat `POST /fast_api/download_vision` dan papan tugas `io/sync_service.JobBoard`: candle
  `run_download_job`, transaksi `run_trades_job` (`io/trade_sync.sync_trades`, arsip harian, bentuk berkas sama
  dengan pengunduh lama), open interest `run_metrics_job` (holdout ditolak; tidak ada izin holdout dari aplikasi).
  Riwayat unduhan (tanggal sudah atau belum) hanya dihitung `io/data_coverage` dari nama berkas; jenis data baru
  didaftarkan di `data_coverage.DATASETS`. Indikator yang butuh kolom itu didaftarkan di `chart_indicators.GEX_KEYS`. Zona
  imbalance dihitung `features/footprint.imbalance_zones`
  (lapisan kalkulasi; `tpo_figures.py` mengimpornya), lewat `live_profile.range_zones`. Garis developing memakai
  `Developing_*` hasil `Segmented_TPO` (selalu dari candle 1 menit) dan median dari `session_median`; jangan
  menulis rumus kedua. Timeframe chart Simulasi bebas dalam menit
  (`build(timeframe=...)`, 1 sampai 1440; batas candle lewat `bars_limit`): trade arsip TIDAK dihitung ulang,
  garis strategi tetap dihitung di timeframe catatan dan hanya direntang (`_spread`) bila timeframe chart membagi
  habis timeframe catatan; jangan menghitung garis strategi di timeframe lain. Profil session (`KIND_SESSION`,
  `_session_profiles`) memakai `_profile_body` yang sama dengan profil rentang dan mengirim entri `ranges`
  bertanda `fixed` (tidak bisa diseret); tiap session berhenti di tepi kanan layar (`end_ms`). Isian indikator boleh diberi `ParamSpec.group` supaya
  panel setting terkelompok. Panel Setting enam kartu (`_2_strategy/_sim_settings.py`: Footprint, TPO, Volume
  Profile, Volume Delta, CVD, Umum) menyalin tata letak dock Research (`chart_settings_panel.py`, yang tidak
  diubah) dan HANYA mengatur indikator `session` serta `cvd`; jangan menambah kartu ketujuh, dan jangan memasang
  saklar untuk hal yang belum digambar (tulis "belum tersedia" di kartu Umum). TPO boleh punya tick sendiri
  (`tpo_ticks`): bila berbeda dari `ticks_per_row`, `_session_profiles` mengirim isi kedua ber-id `...t@...`.
  Setting profil session disimpan di browser (`Saved_Profile`, localStorage), seperti Research. Setting indikator
  BERNAMA lewat `sim_presets.py` ke `runtime/settings/sim_indicator_sets.json` (tidak masuk git) dan tidak
  memuat profil (`chart_indicators.PROFILE_KEYS`) maupun garis strategi. CVD (`cvd`) dihitung dari kolom taker
  buy candle, bukan dari arah candle. Potongan tampilan bersama halaman Strategy ada di `_2_strategy/_parts.py`.
  Panduan: `docs/SIMULATION_CHART.md`.
- Kit skrip indikator (`_1_data_n_research/features/kit/`, gaya Pine Script): `@indicator` mendaftarkan skrip,
  `ta`, `timeframe`, `barstate`, `color`, `inputs` adalah pembantunya, dan `s.plot/hline/fill/bgcolor/plotshape/
  box/line/label/polyline` menggambarnya. Aturannya: (1) kit TIDAK mengimpor `features/incremental` (yang
  mengimpor kit adalah `incremental/batch.py`), supaya tidak ada impor melingkar; (2) keluaran per candle (plot,
  fill, bgcolor, plotshape) hanya memakai candle sampai candle itu, dan `test_example_scripts_never_use_later_candles`
  serta `test_ta_functions_never_use_later_candles` menjaganya; objek gambar (box, line, label, polyline) boleh
  bergantung pada ujung data; skrip yang sengaja melanggar wajib `repaints=True`; (3) `use`, `read`, `limits`
  wajib; (4) `docs/INDICATOR_MANUAL.md` DIBANGKITKAN dari docstring (`python -m
  numora_quant._quant_core_calculation._1_data_n_research.features.kit.manual`), jangan diedit tangan; tes gagal
  bila manual tidak sinkron, bila fungsi publik tidak punya entri, atau bila contoh di manual tidak bisa
  dijalankan; (5) skrip masuk katalog chart sebagai `skrip_<key>` lewat `chart_indicators.sync_scripts()` dan
  hanya untuk DILIHAT di chart Simulasi: backtest, engine live, dan test tracker tidak membacanya; (6) skrip
  pemilik ditaruh di `features/custom/` atau bagian "INDIKATOR BUATANMU" di `incremental/batch.py`. Skrip siap
  pakai bawaan aplikasi (mis. Squeeze Momentum) ditaruh di `kit/library.py`, bukan di `examples.py` (bahan
  salinan) dan bukan di katalog `chart_indicators.py`; tiap skrip di sana wajib punya tes pembanding terhadap
  rumus rujukannya dan ikut `test_example_scripts_never_use_later_candles`.
- Method Library (M9): katalog di `_2_strategy/methods/catalog.py` adalah satu-satunya sumber untuk sub-tab
  Metode dan `docs/METHOD_LIBRARY.md`. Status TERSEDIA wajib menunjuk kode dan tes yang ada; metode yang butuh
  data tick, order book, atau opsi berstatus BLOCKED. Rujukan hanya halaman yang benar-benar dibuka. Katalog
  tidak mengimpor mesin backtest; putusan uji dikirim layar sebagai argumen. Alat bantu (label, validasi,
  volatilitas) di `_2_strategy/methods/`, strategi di `_2_strategy/strategies/`.
- Chart live (halaman Execution) memakai TradingView Lightweight Charts lewat `assets/numora_live_chart.js`,
  bukan Plotly. Chart riset tetap Plotly. Panduan: `docs/LIVE_UI.md`. Atribusi TradingView (logo di chart dan
  tautan di kartu penjelasan) wajib tetap ada.
- Pewaktu halaman: `rx.moment(interval=1000, on_change=State.tick)` di dalam kotak tersembunyi. Data ke chart
  dikirim dengan `rx.call_script("window.NumoraLive.update(...)", callback=State.chart_ack)`; chart menjawab
  `need_full` bila belum memegang data, lalu state mengirim data penuh.
- Roda mouse di chart live mengikuti saklar "Zoom roda mouse" (`Wheel_Zoom`, bawaan nyala):
  `handleScroll.mouseWheel` dan `handleScale.mouseWheel` = nilai saklar. Chart Plotly tetap tanpa `scrollZoom`.
- Volume Profile dan TPO di chart live dihitung `live_profile.py`, yang memanggil `Segmented_TPO`
  (`_1_data_n_research/features/_tpo_compute.py`) per hari. Jangan menulis rumus TPO atau Volume Profile
  kedua. Sumbernya `base.jsonl` di folder sesi (candle dasar, hanya untuk layar; engine tidak membacanya).
- Timeframe chart live = angka menit bebas mulai 1 menit; jangan dibatasi ke timeframe sesi. Kelipatan
  timeframe sesi disusun dari `bars.jsonl`, angka lain dari `base.jsonl` (`session_view.chart_source`).
  Validasi isiannya ada di `session_view.pick_chart_minutes`, bukan di kode UI.
- Besar kecil nilai profil ditunjukkan dengan kepekatan, bukan dengan warna merah dan hijau.
- Footprint di chart live: stream `aggTrade` (`trade_stream.py`) -> ringkasan per candle dasar di `flow.jsonl`
  -> footprint per candle chart (`trade_flow.py`). HANYA untuk layar: engine dan strategi tidak boleh
  membacanya, dan kegagalan apa pun di jalur ini tidak boleh menghentikan sesi (lubang dicatat, candlenya
  ditandai `partial`, tidak diisi tebakan). Rumus dipakai ulang, jangan ditulis kedua kalinya: baris harga
  sama dengan `_tpo_compute`, imbalance lewat `features.footprint.diagonal_imbalance` (dipindah dari
  `figures/tpo_figures.py`, dipakai juga oleh Footprint tab Research), metrik lewat
  `extract_footprint_metrics`. Merah dan hijau di footprint adalah SISI (jual dan beli agresif); besar
  volumenya tetap ditunjukkan kepekatan.
- Kartu halaman Execution sudah 6 (batas pemilik). Setting baru masuk ke kartu yang ada, bukan kartu baru.
- Nama yang datang dari browser dan dipakai sebagai nama folder (mis. nama sesi) wajib lewat
  `session_view.session_dir`, supaya tidak bisa menunjuk ke luar folder sesi.
- Teks tombol `segmented_control` muncul dua kali di DOM. Saat memeriksa di browser, cari dengan "mengandung"
  dan klik tombolnya (elemen `button`), bukan labelnya.
- `reflex run` di sandbox mengubah `reflex.lock/` (versi paket berbeda dari mesin pemilik). Jangan ikut
  di-commit; kembalikan dengan `git checkout reflex.lock`.
