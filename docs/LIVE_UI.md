# Halaman Execution: chart live sesi paper (M7 bagian 1 dan 2)

Halaman `/terminal/execution` menampilkan sesi paper yang dijalankan `scripts/run_live.py`. Panduan mesinnya
ada di `docs/LIVE_ENGINE.md`. Dokumen ini menjelaskan layarnya: untuk apa, cara membacanya, dan batasannya.

Semua angka di layar adalah akun tiruan. Tidak ada order yang dikirim ke bursa, dan angka di sini bukan bukti
strategi menguntungkan.

## Apa ini dan untuk apa

Sesi paper berjalan di terminal dan menulis folder `runtime/live/<sesi>/`. Halaman Execution membaca folder
itu sekali per detik dan menggambar:

- candle yang sedang berjalan dan candle yang sudah tutup,
- Volume Profile dan TPO per hari, serta volume delta per candle (M7 bagian 2),
- tempat engine masuk dan keluar, serta letak stop posisi yang terbuka,
- keadaan akun tiruan (ekuitas, posisi, biaya),
- aturan risiko mana yang sedang memblokir order,
- kesehatan sesi: masih jalan, diam, atau sudah berhenti.

Halaman ini PENAMPIL. Ia tidak memulai atau menghentikan sesi dan tidak mengirim order. Satu-satunya yang
ditulisnya adalah file `KILL` (tombol darurat).

## Cara mencoba

Dua terminal, dari root repo.

```bash
# Terminal 1: sesi contoh dengan candle BUATAN (tanpa internet, berhenti sendiri setelah 10 menit)
python scripts/run_live.py --mode demo --strategy random_entry --tf 5 --session demo

# Terminal 2
reflex run
```

Buka `http://localhost:3000/terminal/execution` (menu samping: ikon petir). Sesi terbaru terpilih otomatis.

Untuk data pasar sungguhan, ganti terminal 1 dengan sesi paper:

```bash
python scripts/run_live.py --mode paper --session coba1 --strategy donchian_breakout --tf 15 \
    --step 0.001 --min-qty 0.001 --min-notional 50 --max-minutes 120 --hypothesis "..."
```

Pertama kali `reflex run` setelah pembaruan ini, Reflex memasang dua paket npm (`moment`, `react-moment`)
untuk pewaktu satu detik. Butuh internet sekali.

## Isi halaman

| Bagian | Isi |
|---|---|
| Baris atas | Pilihan sesi, tombol muat ulang daftar, lencana keadaan (Berjalan, Diam, Berhenti, Tidak diketahui), lencana DEMO, lencana KILL |
| Chart | Candle, volume, Volume Profile dan TPO per hari, penanda trade, garis posisi, panel ekuitas dan panel delta di bawahnya |
| Kartu Sesi & koneksi | Strategi, simbol, timeframe, sumber candle, catatan tracker, keadaan stream |
| Kartu Akun & posisi | Ekuitas, posisi terbuka, ringkasan trade dan biaya |
| Kartu Risiko & tombol darurat | Boleh buka posisi atau tidak, pemblokir, batas rugi, tombol KILL |
| Kartu Setting chart | Timeframe chart, jumlah candle, saklar volume, ekuitas, penanda, garis |
| Kartu Indikator chart | Saklar Volume Profile, TPO, garis POC/VAH/VAL, volume delta; angka tick per baris dan value area |
| Tabel | Sub tab Trade, Order ditolak, Jurnal; tiap tabel punya panduan baca di atasnya |
| Tentang halaman ini | Ringkasan kegunaan, cara baca, batasan, perintah terminal |

## Cara membaca chart

- Candle paling kanan masih berjalan dan berubah tiap detik sampai tutup. Engine tidak pernah mengambil
  keputusan dari candle itu; keputusan hanya dari candle yang sudah tutup.
- Panah ke atas = masuk LONG, panah ke bawah = masuk SHORT. Titik = keluar, dengan alasan dan hasil bersihnya.
  Kotak = order yang ditolak risk engine.
- Garis putus-putus = harga masuk, stop, dan take profit posisi yang sedang terbuka.
- Panel bawah = ekuitas akun tiruan. Titik terakhirnya dinilai di harga terakhir, jadi ikut bergerak.
- Waktu di sumbu chart dan di tabel memakai WITA.
- Roda mouse tidak men-zoom chart, supaya halaman tetap bisa digulir. Zoom lewat tombol + dan - di pojok
  chart atau dengan menyeret sumbu waktu. Geser chart dengan menyeretnya.

## Indikator: Volume Profile, TPO, volume delta

Ketiganya dihitung dari candle dasar (bawaan 1 menit) yang disimpan sesi di `base.jsonl`. Rumus Volume Profile
dan TPO adalah rumus tab Research (`Segmented_TPO` di `_tpo_compute.py`), dipanggil apa adanya untuk tiap hari;
tidak ada rumus yang ditulis ulang. Satu hari = 08.00 WITA sampai 08.00 WITA berikutnya (00.00 UTC).

| Indikator | Apa itu | Gunanya | Batasan |
|---|---|---|---|
| Volume Profile | Batang mendatar hijau dan merah: volume yang terjadi di tiap baris harga pada hari itu. Hijau = volume dari candle 1 menit yang naik, merah = yang turun | Melihat harga yang paling ramai diperdagangkan (POC) dan rentang tempat sebagian besar volume terjadi (value area) | Volume tiap candle 1 menit dibagi rata ke baris harga yang dilewatinya. Ini perkiraan, bukan data tiap transaksi |
| TPO | Batang mendatar oranye: berapa blok 30 menit yang menyentuh tiap baris harga | Melihat harga yang paling lama dikunjungi, terlepas dari besar volumenya | Blok 30 menit mengikuti jam, bukan awal sesi. Satu warna; huruf per blok tidak digambar |
| Volume delta | Batang di panel sendiri: volume beli agresif dikurangi volume jual agresif per candle chart | Melihat sisi mana yang lebih agresif pada candle itu | Dihitung dari kline Binance (`2 x taker buy - volume`), bukan dari tiap transaksi. Tidak ada garis delta kumulatif |

Cara membaca profil di chart:

- Satu profil per hari, menempel di tepi kiri harinya. Bila keduanya aktif, TPO di kiri dan Volume Profile di
  kanannya; keduanya memakai paling banyak 60% lebar hari.
- Warna tidak dipakai untuk besar kecilnya nilai. Yang dipakai adalah kepekatan: baris POC paling pekat,
  baris di dalam value area agak pekat, sisanya tipis.
- Garis utuh = POC, garis putus-putus = VAH dan VAL. Angka levelnya tampil di pojok kiri atas chart untuk hari
  yang sedang di bawah kursor (tanpa kursor: hari terakhir).
- Garis digambar di tengah baris harga. Angka level yang ditulis adalah batas atas baris, sama dengan tab
  Research.
- Hari terakhir masih berjalan, jadi profilnya berubah tiap candle dasar tutup.
- Tulisan "sebagian" berarti candle dasar hari itu tidak lengkap (sesi mulai di tengah hari atau sempat mati),
  jadi profilnya hanya dari candle yang tersimpan.

Profil dan delta adalah alat baca. Tidak ada yang diuji sebagai sinyal, dan engine tidak memakainya untuk
mengambil keputusan.

## Keadaan sesi

| Lencana | Arti |
|---|---|
| Berjalan | `live.json` ditulis dalam 10 detik terakhir |
| Diam | Sesi mestinya jalan tetapi `live.json` berhenti ditulis lebih dari 10 detik. Proses `run_live` kemungkinan mati atau macet; periksa terminalnya |
| Berhenti | Sesi berhenti dengan rapi; alasannya tampil di kartu Sesi |
| Tidak diketahui | Folder sesi tidak punya `live.json`: sesi dibuat sebelum chart live ada, atau denyut dimatikan (`--heartbeat-seconds 0`) |

Kesehatan dinilai dari waktu ubah file `live.json` menurut jam komputer, bukan dari isi filenya. Jadi sesi
demo (yang jamnya buatan) tetap dinilai benar.

## Setting chart

- Timeframe chart: angka menit bebas mulai 1 menit (1, 5, 20, 45, 60, ...). Kosong = timeframe sesi.
  - Kelipatan timeframe sesi (sesi 15 menit: 15, 30, 45, 60, ...) disusun dari candle strategi (`bars.jsonl`).
    Riwayatnya sepanjang sesi.
  - Angka lain (sesi 15 menit: 1, 5, 20, ...) disusun dari candle dasar 1 menit (`base.jsonl`). Riwayatnya
    sepanjang isi file itu. Ekuitas tiap candle = ekuitas yang dicatat engine saat candle dasar terakhir di
    dalamnya tutup (kolom `equity` di `base.jsonl`), jadi garisnya bergerak tiap menit. Candle dasar yang
    tidak punya catatan itu (candle pemanasan, candle isi mundur lewat REST, atau tulisan kode sebelum 29 Des
    2026) memakai catatan candle strategi terakhir yang sudah tutup, sehingga di bagian itu garisnya berbentuk
    tangga. Di candle yang sedang berjalan ekuitas dinilai di harga terakhir, kecuali bila candle dasar yang
    berjalan sedang tidak ada (mis. tepat setelah menit tutup): saat itu dipakai catatan terakhir.
  - Batas candle chart dihitung dari 00.00 UTC tanggal 1 Januari 1970 (sama dengan Binance), bukan dari awal
    hari. Timeframe yang tidak membagi habis 24 jam (mis. 7 atau 11 menit) jadi tidak selalu mulai tepat pukul
    08.00 WITA. Yang membagi habis (1, 5, 15, 20, 45, 60, ...) selalu sejajar.
  - Paling besar 43.200 menit (30 hari). Angka yang tidak bisa dipakai ditolak dengan pesan dan chart tetap di
    nilai sah terakhir.
  - Mengganti timeframe chart TIDAK mengubah strategi: sinyal tetap dihitung di timeframe sesi.
- Jumlah candle: 10 sampai 5000, bawaan 500.
- Saklar Volume, Ekuitas, Penanda trade, Garis posisi.

Kartu Indikator chart:

- Saklar Volume Profile, TPO, Garis POC/VAH/VAL, Volume delta. Semuanya bawaan menyala.
- Tick per baris: angka bebas, bawaan 200. Tinggi satu baris harga = tick dasar simbol x angka ini (BTCUSDT:
  tick dasar 0,1, jadi 200 = 20 USDT). Angka yang membuat baris di bawah 1 satuan harga ditolak (BTCUSDT:
  minimal 10) dan chart tetap memakai nilai sah terakhir.
- Value area: angka bebas 1 sampai 100 persen, bawaan 70. Angka di luar itu ditolak dengan cara yang sama.
- Angka tick yang sah tetapi membuat satu hari lebih dari 800 baris harga: profil tidak digambar dan
  pesannya tampil di atas chart. Perbesar angkanya.

Candle chart yang datanya tidak lengkap (ada candle sesi yang hilang di dalamnya) tidak digambar. Jumlahnya
ditulis di bawah chart.

## Tombol KILL

Tombol di kartu Risiko membuat atau menghapus file `KILL` di folder sesi, sama dengan `touch
runtime/live/<sesi>/KILL`. Selama file ada, engine menolak order pembuka posisi mulai candle berikutnya.
Posisi yang sudah terbuka TIDAK ditutup; stop dan take profit tetap bekerja.

## Cara kerja singkat

```
run_live.py (terminal)  ->  runtime/live/<sesi>/  ->  session_view.load_view  ->  Execution_State  ->  chart
   engine + stream           state.json, bars.jsonl,     (logika murni)           (Reflex, 1x/detik)   (browser)
                             base.jsonl, trades.jsonl,
                             journal.jsonl, live.json, KILL
```

- `live.json` adalah denyut: ditulis engine tiap candle dasar tutup dan tiap `--heartbeat-seconds` (bawaan 1
  detik). Isinya candle strategi yang sedang berjalan, harga terakhir, ekuitas bila dinilai di harga itu, dan
  keadaan stream. Hanya untuk ditampilkan.
- `session_view.py` (di `_quant_core_calculation`, tanpa Reflex) membaca folder, menggabung candle ke
  timeframe chart, menyusun penanda, dan memformat angka. Status risiko dihitung `RiskEngine.status()` dari
  keadaan tersimpan; rumusnya tidak ditulis ulang. File hanya diurai ulang bila berubah.
- `live_profile.py` (logika murni) memotong candle dasar per hari lalu memanggil `Segmented_TPO`. Hasil tiap
  hari disimpan di ingatan, jadi hari yang sudah lewat tidak dihitung ulang; hanya hari berjalan yang dihitung
  lagi saat candle dasar baru masuk.
- `_states.py` mengirim data penuh ke chart saat sesi, timeframe, jumlah candle, atau saklar berubah. Selain
  itu hanya 4 candle terakhir yang dikirim tiap detik. Profil hanya dikirim ulang saat isinya berubah (sekali
  per candle dasar).
- Profil digambar langsung di kanvas chart lewat primitive Lightweight Charts, di belakang candle.
- `assets/numora_live_chart.js` membungkus TradingView Lightweight Charts 5.4.0 (`assets/lightweight_chart.js`,
  disajikan dari aplikasi sendiri, tanpa CDN).

Chart riset (TPO, Volume Profile, Footprint, Aggression) tetap Plotly dan tidak diubah.

## Mode demo

`--mode demo` menjalankan engine yang sama dengan mode paper, tetapi candlenya dibuat sendiri (jalan acak)
dan dipercepat. Gunanya hanya untuk melihat layar bekerja tanpa internet.

| Argumen | Arti |
|---|---|
| `--speed` | Percepatan waktu. Bawaan 30: satu candle 1 menit selesai dalam 2 detik |
| `--seed` | Biji pengacak candle. Biji sama menghasilkan candle yang sama |
| `--max-minutes` | Lama sesi dalam menit nyata. Bawaan 10 untuk demo |
| `--demo-bars` | Berhenti setelah sekian candle dasar buatan (dipakai tes) |

Sesi demo tidak menambah hitungan pengujian: catatannya ditulis ke `<folder sesi>/demo_tracker.jsonl`, bukan
ke `research/test_tracker.jsonl`. Sesi demo tidak bisa dilanjutkan dengan `--resume`. Hasil sesi demo tidak
punya arti apa pun tentang strategi.

## Batasan

- Timeframe chart yang bukan kelipatan timeframe sesi butuh `base.jsonl`. Sesi lama yang belum punya file itu
  hanya bisa ditampilkan pada timeframe sesi dan kelipatannya sampai dilanjutkan dengan `--resume` (sesi demo
  tidak bisa dilanjutkan; mulai demo baru).
- Candle yang sedang berjalan pada timeframe dari candle dasar butuh `forming_base` di `live.json`. Proses sesi
  yang masih memakai kode lama tidak menulisnya: chart tetap tampil tetapi baru bertambah tiap menit tutup, dan
  layar memberi catatan untuk menjalankan ulang sesinya.
- Timeframe terkecil = candle dasar sesi (bawaan 1 menit). Chart per detik atau per transaksi belum ada karena
  stream hanya kline.
- Sesi yang dibuat sebelum M7 bagian 2 tidak punya `base.jsonl`. Saat dilanjutkan dengan `--resume`, candle
  dasarnya diunduh ulang lewat REST, paling banyak 10.080 candle terakhir (7 hari candle 1 menit). Hari yang
  lebih lama tidak punya profil. Bila unduhan gagal, sesi tetap jalan dan profil baru terisi dari candle
  setelah itu.
- Sesi yang sudah berhenti dan tidak dilanjutkan tidak akan pernah punya profil.
- Profil paling banyak 31 hari terakhir, dan satu hari paling banyak 800 baris harga.
- Volume Profile adalah perkiraan dari candle 1 menit, bukan dari tiap transaksi. Hijau dan merah adalah arah
  candle 1 menit, bukan sisi agresor.
- Volume delta butuh angka taker buy. Sesi lama yang candle strateginya tidak menyimpan angka itu tidak punya
  batang delta untuk candle tersebut.
- Satu keanehan mesin TPO lama diteruskan apa adanya: pada profil yang hampir rata, VAH bisa jatuh satu baris
  di atas baris tertinggi.
- `base.jsonl` tumbuh terus (sekitar 1.440 baris per hari) dan belum dirotasi.
- Volume Profile, TPO, dan delta di chart live belum punya Footprint dan Aggression; keduanya tetap hanya di
  tab Research.
- Sesi yang dimulai sebelum pembaruan ini (misalnya `coba1`) tidak punya `live.json`: keadaannya "Tidak
  diketahui" dan tidak ada candle berjalan. Lanjutkan sesinya dengan `--resume` memakai kode baru supaya
  denyutnya ditulis.
- Halaman membaca folder sesi sekali per detik; ini bukan aliran tick. Candle berjalan diperbarui paling
  cepat tiap detik.
- Biaya memperbarui chart naik mengikuti panjang riwayat, karena itu jumlah candle dibatasi 5000. Kecepatan
  belum diukur dengan angka.
- Tombol KILL tidak menutup posisi.
- Pustaka chart (sekitar 200 kB) dimuat di semua halaman, bukan hanya halaman Execution.
- Belum ada indikator garis di chart live (EMA, Donchian, VWAP, dan sejenisnya).
- Halaman belum diuji dengan sesi paper yang tersambung ke server Binance asli; di lingkungan pengembangan
  hanya diuji dengan sesi demo.
- Tampilan tab Machine Learning (M5) belum diubah di sesi ini.

## Atribusi

Chart live memakai TradingView Lightweight Charts (lisensi Apache-2.0), hak cipta TradingView, Inc.,
https://www.tradingview.com/. Logo TradingView ditampilkan di chart dan tautannya ada di kartu "Tentang
halaman ini", sesuai syarat atribusi pustaka itu. Isi NOTICE pustakanya disalin di
`assets/lightweight_chart.NOTICE.txt`.

## Tes

- `_4_execution_n_paper_trade/tests/test_session_view.py`: penggabungan candle, candle berjalan, penanda,
  garis posisi, kesehatan sesi, file KILL, order ditolak, teks kartu, daftar sesi, cache, dan penolakan nama
  sesi yang menunjuk ke luar folder.
- `test_live_profile.py`: profil harian dibandingkan dengan `Segmented_TPO` yang dipanggil langsung, potongan
  per hari, hari sebagian, hari berjalan, baris ganda dan baris rusak, batas hari dan baris, penolakan angka.
- `test_session_view.py` juga: profil di view, jangkar ke candle chart, sidik profil, sesi tanpa `base.jsonl`,
  angka yang ditolak, delta.
- `test_live_cli.py`: isi `live.json`, denyut di antara candle, mode demo dari ujung ke ujung, `base.jsonl`
  ditulis dan diisi mundur saat `--resume`, gagal unduh dan gagal tulis tidak menghentikan sesi.
- `test_aggregator.py`, `test_stream.py`, `test_journal.py`: candle berjalan, keterangan stream, tulis
  `live.json` dan `base.jsonl`.
- `tests/test_rxconfig.py`: `live.json` dan `demo_tracker.jsonl` tidak memicu hot reload.

Layar diperiksa di browser dengan sesi demo (29 Des 2026): chart, candle berjalan, zoom lewat tombol, roda
mouse menggulir halaman, timeframe 15 dan 60 diterima dan 7 ditolak, saklar, tombol KILL, sub tab tabel,
pindah halaman lalu kembali. Kode UI sendiri tidak punya tes otomatis.
