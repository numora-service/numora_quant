# Live engine: replay, paper, demo, dan stream data pasar (M6 bagian 1, ditambah M7)

Kode: `numora_quant/_quant_core_calculation/_4_execution_n_paper_trade/`. Perintah: `scripts/run_live.py`.

Tidak ada order sungguhan di bagian ini. Mode `replay`, `paper`, `parity`, dan `demo` tidak membaca API key.
Pengiriman order uang mainan ke testnet (bagian 2, mode `testnet`) dijelaskan di `docs/TESTNET.md`.

## Apa ini dan untuk apa

Backtest (M4) menghitung semua candle sekaligus. Saat live, candle datang satu per satu dan keputusan harus
diambil saat itu juga. Live engine adalah mesin yang bekerja dengan cara kedua itu.

Kegunaannya:

- Memastikan strategi yang lulus backtest berperilaku sama saat dijalankan candle demi candle. Bila hasilnya
  berbeda, berarti ada kebocoran data masa depan atau kesalahan mesin, dan itu ketahuan sebelum uang dipakai.
- Menjalankan strategi di data pasar langsung dengan akun tiruan (paper), untuk melihat apakah sinyal, stop,
  dan aturan risiko bekerja di kondisi nyata: koneksi putus, candle terlambat, komputer mati.
- Menjadi dasar chart live (M7) dan eksekusi testnet (bagian 2). Keduanya memakai mesin yang sama.

Yang TIDAK dilakukan: mencari atau membuktikan keuntungan. Akun paper tidak merasakan antrean order,
likuiditas, atau funding. Hasil paper yang bagus bukan bukti strategi layak.

## Lima mode

Mode kelima, `testnet`, adalah sesi paper yang tiap masuk dan keluarnya juga dikirim sebagai order MARKET ke
Binance Demo Trading. Panduannya terpisah: `docs/TESTNET.md`.

Ada juga mode `watch` (pantau pasar): data pasar langsung TANPA strategi dan tanpa order, hanya untuk
ditampilkan di halaman Execution. Ia bukan pengujian dan tidak menambah hitungan test tracker proyek. Biasanya
dijalankan lewat tombol "Pantau pasar live"; dari terminal: `python scripts/run_live.py --mode watch`.
Penjelasannya di `docs/LIVE_UI.md`.

Semua dari root repo. Angka aturan ukuran order (`--step`, `--min-qty`, `--min-notional`) diambil dari
`python scripts/risk_check.py` di mesin sendiri.

### 1. `parity`: memeriksa mesin

```bash
python scripts/run_live.py --mode parity --strategy donchian_breakout --tf 60 \
    --start 2024-01-01 --end 2024-06-30 --step 0.001 --min-qty 0.001 --min-notional 50
```

Backtest dan live engine diberi candle yang sama, lalu setiap trade, kurva ekuitas, dan penolakan order
dibandingkan sampai angka terakhir. Keluarannya hanya `IDENTIK` atau `BERBEDA` dan jumlah trade. Untung rugi
sengaja tidak dicetak, supaya mode ini tidak bisa dipakai mengintip hasil strategi tanpa tercatat. Di test
tracker dicatat sebagai jenis `parity` dengan hitungan pengujian 0.

### 2. `replay`: strategi dijalankan candle demi candle pada data tersimpan

```bash
python scripts/run_live.py --mode replay --strategy donchian_breakout --tf 60 \
    --start 2024-01-01 --end 2024-06-30 --step 0.001 --min-qty 0.001 --min-notional 50 \
    --hypothesis "..."
```

Candle 1 menit dari parquet store dimasukkan satu per satu. Laporannya sama bentuknya dengan laporan backtest
(`docs/BACKTEST.md`). Ini pengujian strategi: `--hypothesis` wajib, dan dicatat sebagai 1 pengujian jenis
`replay`. Rentang yang menyentuh holdout atau yang candle-nya berlubang ditolak. Replay tidak punya jalur
pembuka holdout; evaluasi final di holdout hanya lewat `run_backtest.py --open-holdout`.

### 3. `paper`: data pasar langsung, akun tiruan

```bash
python scripts/run_live.py --mode paper --session coba1 --strategy donchian_breakout --tf 15 \
    --step 0.001 --min-qty 0.001 --min-notional 50 --max-minutes 120 --hypothesis "..."
```

Urutannya: unduh candle pemanasan lewat REST (bawaan 300 candle strategi), catat sesi ke test tracker (jenis
`paper`, 1 pengujian, dicatat saat mulai dan tanpa hasil), sambung ke WebSocket publik Binance, lalu proses
tiap candle 1 menit yang tutup. Berhenti dengan Ctrl+C atau otomatis lewat `--max-minutes`.

Melanjutkan sesi: jalankan perintah yang sama ditambah `--resume` (tanpa `--hypothesis`). Candle yang terlewat
selama program mati diunduh dan diproses dulu, seolah program tidak pernah mati. Jadi stop yang tersentuh
selama mati tetap tercatat. Melanjutkan sesi bukan pengujian baru.

Dijalankan di mesin pemilik. Environment pengembangan (sandbox) tidak bisa menjangkau Binance dan tidak untuk
proses yang hidup terus.

Sesi yang sedang jalan bisa dilihat di halaman Execution aplikasi (chart live, akun, risiko): `docs/LIVE_UI.md`.

Sejak M7 bagian 3 sesi paper juga membuka stream transaksi (`aggTrade`) di koneksi kedua, hanya untuk
Footprint di chart live. Matikan dengan `--no-footprint`. Stream ini tidak dibuka bila `--heartbeat-seconds 0`.

### 4. `demo`: candle buatan untuk mencoba layar

```bash
python scripts/run_live.py --mode demo --strategy random_entry --tf 5 --session demo
```

Engine dan folder sesinya sama dengan mode paper, tetapi candlenya dibuat sendiri (jalan acak) dan dipercepat
(`--speed`, bawaan 30 kali). Tidak butuh internet. Berhenti sendiri setelah 10 menit (`--max-minutes`).
Gunanya hanya untuk melihat halaman Execution bekerja. Hasilnya tidak punya arti tentang strategi, tidak
masuk `research/test_tracker.jsonl` (catatannya di `<folder sesi>/demo_tracker.jsonl`), dan sesinya tidak bisa
dilanjutkan dengan `--resume`. Rinciannya di `docs/LIVE_UI.md`.

### Argumen yang sering dipakai

| Argumen | Arti |
|---|---|
| `--tf` | Timeframe strategi dalam menit, angka bebas (15, 45, 60, ...) |
| `--base-minutes` | Panjang candle yang masuk ke engine. Bawaan 1. Stop dan take profit diperiksa di candle ini |
| `--param nama=nilai` | Parameter strategi, boleh diulang |
| `--equity` | Saldo awal akun paper (bawaan 10.000 USDT) |
| `--max-hold-bars` | Tutup posisi setelah sekian candle strategi |
| `--max-history` | Jumlah candle strategi terakhir untuk menghitung sinyal (bawaan 5000; 0 = semua) |
| `--warmup-bars` | Candle strategi yang diunduh sebelum sesi paper mulai (bawaan 300) |
| `--record-ws FILE` | Rekam pesan WebSocket mentah ke file, untuk diputar ulang di tes |
| `--heartbeat-seconds` | Jeda penulisan `live.json` untuk chart live (bawaan 1 detik; 0 = tidak ditulis) |
| `--no-footprint` | Jangan buka stream transaksi (`aggTrade`). Footprint di chart live tidak terisi; sesi tetap jalan |
| `--speed`, `--seed`, `--demo-bars` | Khusus mode demo: percepatan waktu, biji pengacak candle, batas jumlah candle |
| `--risk-pct`, `--daily-loss-pct`, `--max-dd-pct`, `--fee-pct`, `--slippage-pct` | Aturan risiko dan biaya; kosong = bawaan `RiskConfig` |

Daftar lengkap: `python scripts/run_live.py --help`.

## Yang terjadi pada tiap candle

Setiap candle dasar yang tutup diproses dengan urutan tetap:

1. Keputusan dari candle strategi sebelumnya dieksekusi di harga BUKA candle ini (keluar karena sinyal, keluar
   karena batas waktu, lalu masuk posisi baru). Order masuk lewat `RiskEngine.evaluate`; bila ditolak, alasannya
   dicatat.
2. Stop dan take profit diperiksa terhadap high dan low candle ini. Bila keduanya tersentuh, stop yang
   dianggap kena (pilihan yang merugikan). Bila harga buka sudah melewati stop, stop terisi di harga buka itu.
3. Ekuitas dinilai di harga tutup dan dilaporkan ke risk engine (batas rugi harian, drawdown, kill switch).
4. Candle digabung ke timeframe strategi. Bila candle strategi lengkap, sinyal dihitung dan disimpan untuk
   dieksekusi di candle berikutnya.

Aturan ini sama dengan mesin backtest: sinyal di tutup candle t, eksekusi paling cepat di buka candle t+1,
biaya dan slippage per sisi dari `RiskConfig`. Sinyal dihitung oleh fungsi strategi yang sama dengan backtest
(`_2_strategy/strategies/`), pada riwayat candle yang sudah tutup. Tidak ada rumus strategi yang ditulis ulang.

Candle strategi yang kehilangan satu saja candle dasar tidak dibentuk. Candle dasar yang melompat menghentikan
engine (`EngineGapError`) tanpa mengubah keadaannya; candle yang datang dua kali diabaikan.

## Beda dengan backtest

| Hal | Backtest | Live engine |
|---|---|---|
| Stop dan take profit | Diperiksa per candle strategi | Diperiksa per candle dasar (bawaan 1 menit) |
| Riwayat untuk sinyal | Seluruh data | `--max-history` candle terakhir (bawaan 5000) |
| Hasil | Sekaligus | Bertambah tiap candle |

Akibatnya, replay dengan candle 1 menit boleh menghasilkan angka yang sedikit berbeda dari backtest: stop bisa
kena lebih tepat waktu, dan urutan stop dan take profit di dalam satu candle strategi terlihat. Itu bukan
kesalahan. Angkanya dijamin sama persis hanya bila `--base-minutes` sama dengan `--tf` dan `--max-history 0`;
itulah yang diperiksa mode `parity`.

Catatan untuk `random_entry`: sinyalnya bergantung pada nomor baris, jadi berubah bila riwayat dipotong.
Strategi itu hanya pembanding mesin; pakai `--max-history 0` bila memutarnya.

Catatan untuk `tsmom`: strategi ini butuh paling sedikit `lookback + 2` candle riwayat. Engine menolak
dijalankan bila `--max-history` lebih kecil dari itu (lihat `docs/METHOD_LIBRARY.md`).

## Folder sesi

Tiap sesi paper punya folder `runtime/live/<nama sesi>/` di root repo. Folder `runtime/` tidak ikut di-commit.

| File | Isi |
|---|---|
| `state.json` | Keadaan kecil engine: saldo, posisi, keadaan risk engine, keputusan tertunda. Ditulis ulang tiap candle secara atomik |
| `bars.jsonl` | Candle strategi yang sudah tutup dan ekuitas di tutup candle itu (candle pemanasan tanpa ekuitas) |
| `base.jsonl` | Candle dasar (bawaan 1 menit) yang sudah tutup, termasuk candle pemanasan. Hanya untuk layar (Volume Profile, TPO, dan chart pada timeframe yang bukan kelipatan timeframe sesi); tidak dibaca saat `--resume` dan tidak memengaruhi hasil sesi. Tiap baris juga memuat `equity`: ekuitas engine setelah candle itu diproses (`null` untuk candle pemanasan dan isi mundur), dipakai garis ekuitas pada timeframe kecil. Baris ganda boleh ada; pembaca memakai baris terakhir per waktu. Belum dirotasi |
| `flow.jsonl` | Ringkasan transaksi per candle dasar yang sudah tutup: harga (langkah 1 satuan harga), volume beli agresif, volume jual agresif, jumlah transaksi, nomor aggTrade pertama dan terakhir, tanda `partial`. Hanya untuk Footprint di layar; tidak memengaruhi hasil sesi. Saat `--resume` hanya nomor aggTrade terakhirnya yang dibaca, untuk menambal transaksi yang terlewat. Belum dirotasi |
| `trades.jsonl` | Satu baris per trade tertutup, kolomnya sama dengan tabel trade backtest |
| `journal.jsonl` | Buku harian: mulai, sinyal, order ditolak, masuk, keluar, kill switch, status stream, berhenti |
| `live.json` | Denyut untuk chart live: candle strategi yang sedang berjalan (`forming`), candle dasar yang sedang berjalan (`forming_base`), ringkasan transaksi menit yang sedang berjalan (`forming_flow`) dan keadaan stream transaksi (`flow`), harga terakhir, ekuitas di harga itu, keadaan stream. Ditulis ulang tiap candle dasar tutup dan tiap detik. Hanya untuk ditampilkan; tidak dibaca saat `--resume` |
| `orders.jsonl` | Hanya di sesi testnet: catatan order yang dikirim ke Binance Demo Trading (niat, hasil, penolakan, pencocokan posisi). Dibaca saat `--resume` untuk membangun ulang catatan posisi. Rinciannya di `docs/TESTNET.md` |
| `KILL` | File kosong buatan pemilik (lihat bawah). Di sesi testnet juga dibuat otomatis saat cermin order berhenti |

Bila program mati di tengah penulisan, saat dilanjutkan baris `bars.jsonl` dan `trades.jsonl` yang lebih baru
dari `state.json` dibuang lalu candle itu diproses ulang, sehingga tidak ada trade ganda. `journal.jsonl`
tidak dirapikan dan bisa memuat kejadian ganda di sekitar titik mati. Bila jumlah trade di `trades.jsonl`
tidak cocok dengan `state.json` untuk masa yang sudah lewat (file diedit atau terhapus), sesi ditolak dan
tidak ditebak.

Keadaan risk engine (rugi harian, rugi beruntun, kill switch) ikut tersimpan di `state.json`. Jadi mematikan
dan menyalakan program tidak menghapus batas rugi harian.

Melanjutkan sesi dengan strategi, parameter, simbol, timeframe, saldo awal, atau biaya yang berbeda ditolak.
Batas risiko (misalnya risiko per trade) boleh diubah saat melanjutkan.

## Tombol darurat

Buat file kosong bernama `KILL` di folder sesi:

```bash
touch runtime/live/coba1/KILL
```

File yang sama bisa dibuat dan dihapus lewat tombol di halaman Execution.

Selama file itu ada, semua order pembuka posisi ditolak. Posisi yang sudah terbuka TIDAK ditutup otomatis;
stop, take profit, dan sinyal keluar tetap bekerja. Hapus file itu untuk mengizinkan order lagi. Kill switch
karena drawdown hanya bisa dilepas lewat `RiskEngine.reset_kill_switch("RESET")` (lihat `docs/RISK_ENGINE.md`).

## Stream data pasar

`stream.py` membaca stream kline Binance dan hanya meneruskan candle yang sudah tutup, urut, tanpa lubang.

- Candle yang masih berjalan disimpan terpisah (`forming`) untuk chart; tidak pernah dipakai mengambil keputusan.
- Koneksi putus disambung ulang dengan jeda 1, 2, 4, ... sampai 60 detik, ditambah acak sampai 25%.
- Setiap tersambung, candle yang terlewat diambil lewat REST. Candle REST baru dianggap tutup 2 detik setelah
  waktunya, karena jam komputer bisa meleset.
- Lubang yang tidak bisa ditambal menghentikan stream (`StreamGapError`). Lebih baik berhenti daripada trading
  dengan data bolong.
- Tanpa pesan selama 60 detik dianggap koneksi mati dan disambung ulang.
- Koneksi diganti tiap 23 jam, sebelum batas 24 jam dari Binance.
- HTTP 403, 418, atau 451 saat menyambung dianggap penolakan tetap: program berhenti dan tidak mencoba lagi.

Sumber aturan ada di `docs/BINANCE.md`.

### Stream transaksi untuk Footprint

`trade_stream.py` membaca stream `aggTrade` di koneksi terpisah dan `trade_flow.FlowBuilder` menumpuknya per
candle dasar. Bedanya dengan stream kline: data ini hanya untuk layar, jadi tidak ada yang boleh menghentikan
sesi.

- Putus disambung ulang dengan jeda yang sama. Transaksi yang terlewat diambil lewat REST `aggTrades` mulai
  dari nomor terakhir, paling banyak 20 halaman (bobot 400) per sambung ulang.
- Lubang yang tidak tertambal TIDAK menghentikan apa pun: dicatat di jurnal (`flow_gap`) dan menit yang kena
  ditandai `partial`.
- Menit pertama setelah stream tersambung di sesi baru ditandai `partial` (transaksi sebelum tersambung tidak
  ada).
- Menit ditutup saat transaksi menit berikutnya datang, atau lewat jam bila 2 detik setelah menit berakhir
  belum ada transaksi baru. Penutupan lewat jam hanya berlaku saat stream utuh: selama koneksi putus atau
  tambalan belum selesai, menit dibiarkan terbuka supaya transaksi tambalan untuk menit itu tidak terbuang.
  Transaksi yang tetap datang setelah menitnya ditulis dibuang dan dihitung (`late`).
- Saat sesi berhenti, menit yang sedang ditumpuk ditulis juga. Bila menit itu belum berakhir (atau stream
  sedang tidak utuh), barisnya diberi `open: true` dan layar menandainya "sebagian".
- Saat `--resume`, baris terakhir `flow.jsonl` dilanjutkan: transaksi sesudah nomor aggTrade terakhirnya
  ditambal lewat REST, digabung ke menit yang sama, lalu menit itu ditulis ulang (baris terakhir untuk satu
  menit yang dipakai layar). Baris rusak di file itu dilewati; bila jalur Footprint gagal disiapkan, sesi jalan
  tanpa Footprint.
- `flow.jsonl` yang gagal ditulis tidak menghentikan sesi: dicatat sekali (`flow_write_failed`) dan jumlah menit
  yang hilang muncul di `live.json` (`flow.unsaved`) dan di catatan kartu.
- Penolakan tetap (HTTP 403, 418, 451) atau kegagalan lain pada stream ini hanya mematikan Footprint
  (`flow_stopped` di jurnal). Engine, stop, dan akun paper tetap berjalan.
- Mode demo membuat transaksi buatan yang jumlah volumenya sama dengan candle buatannya.

## Cara membaca keluaran sesi paper

```
PAPER | donchian_breakout | BTCUSDT futures | 15 menit | sesi 'coba1'
Catatan tracker : T000014 (1 pengujian). Pemanasan: 300 candle strategi.
[stream] tersambung ke wss://fstream.binance.com/market/ws/btcusdt@kline_1m. Satu baris muncul tiap candle 15 menit tutup (waktu UTC); kalau sepi di antaranya, itu wajar.
2027-01-02 03:15 candle tutup di 94180.20; ekuitas 10000.00; posisi tidak ada
2027-01-02 03:15 MASUK LONG qty 0.021 di 94210.50 (stop 93800.00, biaya 0.9892)
2027-01-02 03:30 candle tutup di 94305.00; ekuitas 10000.99; posisi LONG qty 0.021
2027-01-02 04:07 KELUAR LONG karena STOP di 93781.24; bersih -9.9871 (biaya 2.3613)
2027-01-02 05:00 ORDER DITOLAK risk engine: DAILY_LOSS_LIMIT
[stream] reconnect: {'reason': 'tidak ada pesan', 'delay': 1.1}
```

(Contoh bentuk baris, bukan hasil nyata.) Waktu dalam UTC. Baris `candle tutup` muncul tiap candle strategi
tutup, jadi layar yang diam lebih lama dari satu timeframe berarti ada masalah. Bila baris `[stream] tersambung`
tidak muncul dalam sekitar 10 detik, koneksi belum terbuka; lihat `journal.jsonl` di folder sesi. Alasan keluar: `STOP`, `STOP_GAP` (harga buka sudah
melewati stop), `TAKE_PROFIT`, `SIGNAL`, `TIME` (batas `--max-hold-bars`), `END`. Saat berhenti dicetak
ringkasan: jumlah candle, jumlah trade, biaya, hasil bersih, ekuitas, posisi yang masih terbuka, dan order yang
ditolak. Posisi terbuka tidak ditutup saat berhenti.

## Batasan yang perlu diketahui

- Belum pernah disambungkan ke server Binance asli. Semua logika stream diuji dengan koneksi tiruan dan
  dengan pustaka `websockets` asli lewat alamat lokal 127.0.0.1. Uji pertama ke Binance dilakukan pemilik.
- Alamat WebSocket testnet memakai jalur `/market` seperti produksi; dokumentasi Binance tidak menyebut jalur
  itu untuk testnet. Belum terverifikasi.
- Order terisi penuh di harga acuan yang digeser slippage. Tidak ada antrean, isi sebagian, atau penolakan
  dari bursa. Funding tidak dihitung.
- Stop diperiksa saat candle 1 menit tutup, bukan saat harga menyentuhnya. Harga isi tetap harga stop (atau
  harga buka bila terlewati), tetapi waktunya bisa terlambat sampai 1 menit.
- Sinyal dihitung ulang pada seluruh riwayat tiap candle strategi tutup, sekitar 10–20 milidetik per keputusan.
  Cukup untuk timeframe menit. Replay rentang panjang butuh beberapa menit.
- Jumlah volume candle gabungan bisa berbeda di angka desimal terakhir dari hasil pandas (urutan
  penjumlahan). Harga buka, tinggi, rendah, dan tutup sama persis.
- Sinyal dari candle pemanasan terakhir tidak dieksekusi: saat sesi mulai sinyal itu sudah basi.
- Candle pemanasan sesi paper bisa berasal dari periode holdout (bila sesi dimulai tidak lama setelah 25 Des
  2026). Candle itu hanya dipakai menghitung indikator; tidak ada trade dan tidak ada hasil yang dinilai di sana.
- Stream transaksi (Footprint) belum pernah disambungkan ke server Binance asli. Nomor aggTrade tidak dijamin
  naik tepat 1 (tidak terdokumentasi), jadi transaksi yang hilang di tengah satu koneksi tidak terdeteksi dari
  nomornya; layar menilainya dari cakupan volume terhadap kline.
- Satu simbol, satu posisi, satu strategi per sesi.
- Tidak ada mode LIVE. Order sungguhan butuh izin eksplisit pemilik dan belum ada kodenya. Mode `testnet`
  hanya bisa menuju alamat Demo Trading.

## Tes

Di `_4_execution_n_paper_trade/tests/`, semuanya tanpa jaringan luar:

- `test_live_engine.py`: live engine dibandingkan dengan mesin backtest pada skenario acak (stop, stop
  terlewati, take profit, sinyal keluar, batas waktu, akhir data, kill switch, order ditolak); simpan lalu
  lanjut di titik mana pun harus sama dengan jalan tanpa putus.
- `test_aggregator.py`, `test_paper.py`: penggabung candle dan akun paper.
- `test_journal.py`: folder sesi, termasuk program mati di tengah penulisan dan saat sesi baru dimulai.
- `test_stream.py`: candle tutup saja, duplikat, lubang, sambung ulang, penolakan tetap, koneksi diam,
  penggantian koneksi; tiga tes memakai pustaka `websockets` asli lewat 127.0.0.1 (termasuk ping dijawab pong).
- `test_replay.py`, `test_live_cli.py`: rekaman pesan dan perintah `run_live.py` dari ujung ke ujung, termasuk
  `live.json` dan mode demo.
- `test_session_view.py`: pembaca folder sesi untuk halaman Execution (lihat `docs/LIVE_UI.md`).
- `test_trade_stream.py`, `test_trade_flow.py`, `test_demo_trades.py`: stream transaksi, penumpukan per menit,
  footprint per candle, dan transaksi buatan mode demo.
- `test_exchange_mirror.py`, `test_testnet_cli.py`: cermin order testnet dan perintah `--mode testnet` dengan
  bursa tiruan (lihat `docs/TESTNET.md`).
