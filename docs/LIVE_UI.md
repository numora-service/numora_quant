# Halaman Execution: chart live sesi paper (M7 bagian 1, 2, dan 3)

Halaman `/terminal/execution` menampilkan sesi paper yang dijalankan `scripts/run_live.py`. Panduan mesinnya
ada di `docs/LIVE_ENGINE.md`. Dokumen ini menjelaskan layarnya: untuk apa, cara membacanya, dan batasannya.

Semua angka di layar adalah akun tiruan. Tidak ada order yang dikirim ke bursa, dan angka di sini bukan bukti
strategi menguntungkan.

## Apa ini dan untuk apa

Sesi paper berjalan di terminal dan menulis folder `runtime/live/<sesi>/`. Halaman Execution membaca folder
itu sekali per detik dan menggambar:

- candle yang sedang berjalan dan candle yang sudah tutup,
- Volume Profile dan TPO per hari, serta volume delta per candle (M7 bagian 2),
- Footprint per candle dari tiap transaksi (M7 bagian 3),
- tempat engine masuk dan keluar, serta letak stop posisi yang terbuka,
- keadaan akun tiruan (ekuitas, posisi, biaya),
- aturan risiko mana yang sedang memblokir order,
- kesehatan sesi: masih jalan, diam, atau sudah berhenti.

Halaman ini PENAMPIL. Ia tidak memulai atau menghentikan sesi strategi (paper, testnet) dan tidak mengirim
order. Yang bisa dilakukannya hanya dua: menulis file `KILL` (tombol darurat), dan memulai atau menghentikan
proses "Pantau pasar live" (di bawah), yang hanya menampilkan pasar.

## Pemilih coin

Di kanan atas setiap halaman ada pilihan **Coin** dan tombol **Kelola coin**.

| | |
|---|---|
| Apa itu | Satu coin aktif untuk seluruh aplikasi, disimpan di `runtime/app/coins.json` |
| Gunanya | Chart Research, chart Bebas Simulasi, form Backtest, tombol Pantau pasar live, dan tiket order manual (bila tidak ada sesi yang dibuka) memakai coin itu |
| Cara pakai | Kelola coin, ketik simbol seperti di Binance (misalnya ETHUSDT), Tambah, lalu Pakai. Candle 1 menit futures coin itu diunduh ke parquet sejak bulan di isian "Unduh sejak", halaman dimuat ulang, dan kemajuan unduhan tampil di bawah pemilih. Sesudah tertulis "Selesai", tekan "Muat ulang halaman" |
| Cara baca | Baris tiap coin menampilkan rentang tanggal candle lokal, jumlah hari, ukuran berkas, dan tick dasar. "perkiraan dari candle" berarti tick belum diperiksa ke Binance |
| Batasan | Transaksi (aggTrades) untuk Footprint dan Delta VP tidak diunduh otomatis, unduh dari tab Data. Tab Seasonal dan Machine Learning masih BTCUSDT. TPO dan VP memakai baris minimal 1 satuan harga, jadi coin berharga kecil profilnya kasar. Menguji strategi di coin baru menambah hitungan pengujian; tanggal holdout terkunci untuk semua coin. Sesi strategi yang sudah ada tetap memakai simbolnya sendiri |

## Pantau pasar live (tombol)

Tombol hijau **Pantau pasar live** di sebelah pilihan sesi. Satu klik, tanpa terminal.

| | |
|---|---|
| Apa itu | Proses kecil yang menyambung ke data publik Binance (coin aktif dari pemilih coin di kanan atas halaman, pasar futures, tanpa API key; tombolnya menyebut nama coin itu) dan menulis sesi bernama `pasar`. Halaman langsung memilih sesi itu begitu candle pertamanya masuk |
| Gunanya | Melihat pasar SAAT INI di chart Execution: candle 1 menit yang sedang berjalan, Volume Profile, TPO, volume delta, dan Footprint. Timeframe chart bebas diatur dalam menit di setting chart |
| Cara baca | Lencana "Berjalan" = data masih masuk. Lencana "Pantau pasar: tanpa strategi, tanpa order" = ini bukan sesi strategi. Kartu akun menampilkan akun tiruan yang tidak pernah dipakai (ekuitas tetap, tanpa posisi); abaikan |
| Batasan | Tidak ada strategi, posisi, atau order, dan BUKAN pengujian: tidak dicatat di test tracker proyek (catatannya di `runtime/live/pasar/watch_tracker.jsonl`). Riwayat hanya 3 hari terakhir dan diunduh ulang tiap tombol ditekan (beberapa detik). Footprint baru terisi sejak tombol ditekan. Butuh internet ke Binance; bila ditolak atau putus sebelum mulai, alasannya tampil di bawah tombol. Proses berhenti bila tombol **Hentikan pantau** ditekan atau komputer mati; menutup tab browser atau menghentikan `reflex run` TIDAK menghentikannya |

Cara kerjanya: tombol menjalankan perintah yang sama dengan yang bisa diketik sendiri,

```bash
python scripts/run_live.py --mode watch
```

sebagai proses terpisah. Nomor proses dan keluarannya disimpan di `runtime/watch/pasar.pid` dan
`runtime/watch/pasar.log`. Kodenya: `_4_execution_n_paper_trade/watch.py` (mulai, keadaan, berhenti) dan
`_run_watch` di `cli.py`. Sesi strategi (`coba1`, `tn1`, `tn2`, `demo`, dan lainnya) tidak pernah disentuh;
folder `pasar` hanya dihapus bila memang folder pantau (punya `watch_tracker.jsonl`) dan prosesnya sudah mati.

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
| Chart | Candle, volume, Footprint per candle, penanda trade, garis posisi dan kotak posisi (area stop merah, area take profit hijau, label PnL), panel ekuitas dan panel delta di bawahnya |
| Kartu Sesi & koneksi | Strategi, simbol, timeframe, sumber candle, catatan tracker, keadaan stream |
| Kartu Akun & posisi | Ekuitas, posisi terbuka, ringkasan trade dan biaya. Di sesi testnet ada bagian "Order testnet (uang mainan)": keadaan cermin order, catatan posisi dibanding akun testnet, jumlah order, order stop di bursa (terpasang di harga berapa dan kapan terakhir dipastikan), selisih harga (lihat `docs/TESTNET.md`) |
| Kartu Risiko & tombol darurat | Boleh buka posisi atau tidak, pemblokir, batas rugi, tombol KILL |
| Bar tombol di atas chart | Tombol Indikator, tombol **Profil rentang** (seret di chart), tombol **Indikator profil** (membuka dock enam kartu), tombol **Indikator ML** (membuka panel prediksi volatilitas), tombol zoom. Lencana hijau di samping tombol = bagian yang sedang tampil |
| Baris Setting chart (di atas chart, selalu terlihat) | Timeframe chart, jumlah candle, saklar Volume, Ekuitas, Penanda trade, Garis posisi, Hitung mundur candle, Zoom roda mouse |
| Dock Indikator profil | Enam kartu dengan tata letak dock Simulasi dan Research: Footprint, TPO, Volume Profile, Volume Delta, CVD, Umum (sub tab Level, Simpan) |
| Navigator tanggal (pemicu di bawah layar) | Sama dengan tab Research: pilih tahun, bulan, lalu satu atau beberapa hari untuk membuka mode Riwayat |
| Panel Indikator ML | Perkiraan range sesi berjalan dari keluaran M5/tab ML, batas gerak, rezim HMM bila tersimpan, saklar garis batas gerak |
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
- Roda mouse di atas chart melebarkan dan menyempitkan candle seperti TradingView (saklar "Zoom roda mouse" di
  baris Setting chart, bawaan nyala). Saat kursor di luar chart, roda mouse menggulir halaman seperti biasa.
  Saklar dimatikan: roda mouse selalu menggulir halaman. Zoom juga bisa lewat tombol + dan - di pojok chart atau
  dengan menyeret sumbu waktu. Geser chart dengan menyeretnya.

## Indikator: Volume Profile, TPO, volume delta

Profil harian ringkas bawaan (Volume Profile dan TPO per hari yang menempel di tepi hari) dihapus 3 Jan 2027 atas
permintaan pemilik, karena fungsinya sudah ada di dock Indikator profil. Chart live baru tampil tanpa profil sampai
sebuah saklar di dock itu dinyalakan. Rumus `Segmented_TPO` di `_tpo_compute.py` tidak disentuh. Modul hitung
`live_profile.py` dan tesnya tetap ada: halaman ini masih memakainya untuk memeriksa tick footprint, dan chart
lain (Simulasi, snapshot Trade Evaluation) masih memakainya.

| Indikator | Di mana | Batasan |
|---|---|---|
| Volume Profile, Delta, TPO per session | Dock Indikator profil (profil session tata letak Research) | Dihitung dari candle 1 menit sesi (`base.jsonl`); volume tiap candle 1 menit dibagi rata ke baris harga yang dilewatinya |
| Volume Profile, Delta, TPO rentang bebas | Tombol Profil rentang, lalu seret di chart | Sama, hanya dari candle 1 menit di rentang yang diseret |
| Volume delta per candle | Saklar panel Volume delta | Dihitung dari kline Binance (`2 x taker buy - volume`), bukan dari tiap transaksi |

Pembaruan otomatis: garis indikator ringan digambar ulang tiap detik; profil session, profil rentang, dan skrip
dihitung ulang tiap candle dasar 1 menit tutup, bukan tiap detik. Session yang masih berjalan profilnya berubah
tiap menit.

Profil dan delta adalah alat baca. Tidak ada yang diuji sebagai sinyal, dan engine tidak memakainya untuk
mengambil keputusan.

## Tombol Indikator (semua indikator chart Simulasi)

Tombol **Indikator** ada di pojok kiri atas chart, di samping tombol zoom. Klik, pilih satu indikator dari daftar
(bisa dicari), dan ia langsung terpasang. Daftar dan hitungannya SAMA dengan chart Simulasi: kode yang dipakai
`sim_view.draw_items`, dipanggil dari `live_indicators.py`. Tidak ada rumus baru.

Yang tersedia: EMA, SMA, VWAP harian, ATR, Bollinger Bands, Donchian Channel, realized volatility, momentum, RSI,
Aggression z-score, CVD, rasio taker, level session kemarin, **profil session tata letak Research** (Volume
Profile, TPO, Delta VP, garis developing, zona imbalance), dan semua skrip indikator di folder skrip pemilik.

Tiap indikator terpasang punya satu baris di kiri atas chart: nama dengan angka settingnya, nilai di candle bawah
kursor, lalu tiga ikon.

| Ikon | Fungsi |
| --- | --- |
| Mata | Sembunyikan atau tampilkan lagi tanpa menghapus setting |
| Gerigi | Buka panel setting: angka bebas, tombol Terapkan dan Bawaan, lalu Kegunaan, Cara baca, Batasan |
| X | Hapus dari chart |

Panah kecil di bawah daftar melipat legenda. Indikator berpanel sendiri (RSI, ATR, CVD, dan lain-lain) ditaruh di
bawah panel ekuitas dan volume delta, dan chart bertambah tinggi 90 piksel per panel supaya candle tidak terjepit.
Daftar indikator disimpan di browser, jadi tetap ada setelah halaman dimuat ulang.

Cara kerjanya tiap detik: garis dihitung ulang dari candle yang dimuat dan hanya 4 titik terakhir tiap garis yang
dikirim ke chart (`overlay_tail`), jadi garis ikut bergerak bersama candle berjalan. Profil session dihitung ulang
saat candle dasar 1 menit bertambah. Bila ada skrip yang menggambar (kotak, label, zigzag), chart dibangun ulang
sekali tiap candle dasar bertambah dengan posisi gulir dipertahankan.

Batasan:

- Indikator dihitung dari candle yang dimuat chart (isian "Jumlah candle"). Periode yang lebih panjang dari itu
  belum terisi. Nilai di candle berjalan berubah sampai candle tutup.
- Profil session memakai candle dasar 1 menit sesi (`base.jsonl`). Sesi tanpa candle dasar 1 menit: legenda
  menulis alasannya dan profil tidak digambar. Footprint di dalam profil session butuh arsip transaksi yang
  tidak ada di sesi live; pakai saklar Footprint halaman ini.
- Tidak disertakan: open interest, perubahan OI, rasio long/short, gamma exposure (butuh arsip unduhan), garis
  strategi (butuh catatan pengujian). Profil rentang yang ditarik dengan mouse tersedia sejak 3 Jan 2027 (bagian
  "Profil rentang di chart live"). Profil harian ringkas bawaan sudah dihapus; Volume Profile, Delta, dan TPO
  dipasang lewat dock Indikator profil.
- Paling banyak 20 indikator.
- Ini tampilan saja: tidak ada order, bukan pengujian, dan tidak mengubah keputusan engine.

## Footprint per candle

Footprint memecah satu candle menjadi baris harga. Tiap baris punya dua angka: volume jual agresif (kiri) dan
volume beli agresif (kanan). Sumbernya stream transaksi `aggTrade` Binance, bukan kline, jadi sisi agresornya
diketahui per transaksi. Bawaan mati, karena saat menyala tampilan candle berubah.

| Hal | Isi |
|---|---|
| Apa itu | Isi satu candle per baris harga: jual agresif di kiri (merah), beli agresif di kanan (hijau) |
| Gunanya | Melihat di harga mana pembeli atau penjual menyerang di dalam candle. Bentuk candle dan delta totalnya tidak menunjukkan itu |
| Cara baca | Sel makin pekat = volumenya makin besar dibanding sel terbesar di candle itu. Kotak kuning = baris bervolume terbesar (POC candle). Garis terang di tepi sel dan angka tebal = imbalance diagonal. Angka di bawah candle = delta candle itu. Tulisan "sebagian" di atas candle = transaksinya tidak lengkap |
| Imbalance diagonal | Beli di satu baris minimal sekian kali jual di baris di bawahnya, atau jual di satu baris minimal sekian kali beli di baris di atasnya. Sekian = angka "Imbalance (banding)", bawaan 3. Rumusnya `features.footprint.diagonal_imbalance`, sama dengan Footprint tab Research |
| Batasan | Hanya terisi selama proses sesi hidup dan stream transaksinya tersambung. Candle sebelum sesi dijalankan dengan kode ini tidak punya footprint. Hanya tampilan: engine dan strategi tidak membacanya, dan imbalance belum pernah diuji sebagai sinyal |

Cara memakainya:

- Nyalakan saklar Footprint di dock Indikator profil (kartu Footprint). Chart ditinggikan (520 menjadi 860 piksel) dan menampilkan 12
  candle terakhir, karena sel butuh ruang. Mematikan saklar mengembalikan tampilan biasa.
- Angka volume ditulis bila selnya cukup besar (lebar minimal 26 piksel, tinggi baris minimal 10 piksel). Bila
  belum, baris "Footprint" di pojok kiri atas chart menyebut sebabnya: candle terlalu rapat (pakai tombol +),
  atau baris terlalu tipis. Untuk baris terlalu tipis ia menyebut angka Tick per baris yang perlu diisi; pilihan
  lain adalah menyeret sumbu harga untuk meregangkannya.
- Di bawah 14 piksel per candle footprint tidak digambar sama sekali (candle biasa yang tampil).
- Baris "Footprint" itu juga memuat angka candle di bawah kursor: total beli, total jual, delta, jumlah
  imbalance beli dan jual (dan yang beruntun), serta cakupan.
- Cakupan = volume transaksi yang tersimpan dibagi volume kline candle itu. Candle tutup dengan cakupan di
  bawah 99,5% ditandai "sebagian" (candle berjalan: di bawah 90%, karena kline dan transaksi tidak tiba
  bersamaan). Candle yang menitnya tidak lengkap (stream baru tersambung di tengah menit, atau sempat putus dan
  tidak tertambal) juga ditandai. Candle "sebagian" tetap digambar dari transaksi yang ada, tidak diisi tebakan.
- Bila transaksinya lengkap, delta footprint sama dengan batang di panel volume delta.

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
- Hitung mundur candle (saklar, bawaan menyala): sisa waktu sampai candle yang sedang berjalan tutup, ditulis di
  sumbu harga tepat di bawah label harga terakhir dan sewarna dengannya, seperti TradingView.
  - Mengikuti Timeframe chart: timeframe 15 menit menghitung mundur dari 15:00, timeframe 45 menit dari 45:00.
    Timeframe di atas satu jam ditulis dengan jam (mis. 03:59:55).
  - Hanya tampil selama keadaan sesi Berjalan. Sesi yang berhenti, denyutnya usang, atau candle terakhirnya
    bukan candle saat ini tidak punya hitung mundur.
  - Waktunya dihitung dari jam komputer dan batas candle (00.00 UTC 1 Januari 1970, sama dengan Binance). Bila
    jam komputer meleset, hitung mundur ikut meleset sebesar itu; candle tetap tutup mengikuti data Binance.
  - Tepat setelah candle tutup dan candle baru belum punya transaksi, hitung mundur sudah menghitung candle baru.
- Saklar Volume, Ekuitas, Penanda trade, Garis posisi, Zoom roda mouse.

Kotak posisi (ikut saklar Garis posisi, muncul selama ada posisi terbuka):

- Area merah = dari harga masuk ke stop. Area hijau = dari harga masuk ke take profit. Area mulai di candle
  masuk dan memanjang ke tepi kanan chart; bila candle masuk sudah di luar rentang chart, area mulai dari tepi
  kiri. Strategi tanpa take profit (mis. `donchian_breakout`) hanya punya area merah; take profit tidak dikarang.
- Label di garis masuk = untung rugi berjalan dalam USDT dan persen dari nilai posisi saat masuk (harga masuk x
  qty). Angkanya sama dengan baris belum direalisasi di kartu Akun & posisi (ekuitas dikurangi kas), jadi sudah
  memuat biaya masuk dan belum memuat biaya keluar. Hijau bila untung atau impas, merah bila rugi.
- Label Stop dan Target = hasil bila posisi keluar tepat di harga itu: (harga keluar - harga masuk) x qty x arah,
  sebelum biaya keluar dan tanpa slippage. Hasil nyata saat stop kena biasanya sedikit lebih buruk.
- Stop dan take profit ikut menentukan rentang sumbu harga, supaya areanya tidak terpotong.
- Di sesi testnet angka ini milik akun paper sesi, bukan PnL akun Binance Demo Trading; harga isi di bursa bisa
  berbeda beberapa bps (lihat bagian "Order testnet" di kartu Akun).
- Angka dan teks label dihitung di Python (`session_view._position_box`); JavaScript hanya menggambar.

## Dock Indikator profil

Tombol **Indikator profil** di atas chart membuka dock kaca di tepi bawah layar. Tata letaknya sama dengan dock
Simulasi dan panel chart tab Research, supaya satu cara pakai berlaku di ketiga tempat. Saklar berlaku seketika;
angka berlaku saat kotaknya ditinggalkan. Angka di luar batas ditolak dengan pesan oranye di kepala dock.

| Kartu | Isinya |
| --- | --- |
| Footprint | Footprint per candle (saklar, tick per baris, banding imbalance), tabel footprint session (Show Session, tick, threshold imbalance), dan Gaya (Statis atau Dinamis) |
| TPO | Show Session, Developing, Median, Developing Median, tick per baris TPO |
| Volume Profile | Show Session, Developing, Developing Bull, Developing Bear, tick per baris |
| Volume Delta | Show Session (batang ke kiri) dan saklar panel Volume delta di bawah chart |
| CVD | Tampilkan CVD (candle di panel bawah), Reset per session, dengan kegunaan, cara baca, dan batasannya |
| Umum | Sub tab Level (tata letak profil Menyatu atau Berjarak, garis POC/VAH/VAL, garis open session, value area, data transaksi), Simpan |

Catatan isi:

- Profil session (TPO, Volume Profile, Volume Delta, footprint session) adalah indikator "Profil session (tata
  letak Research)" yang sama dengan chart Simulasi. Di chart live semua bagiannya mulai dari mati; saklar pertama
  yang dinyalakan memasang indikatornya. Profil butuh candle 1 menit sesi (`base.jsonl`).
- Profil harian ringkas bawaan (sub tab Harian) dihapus 3 Jan 2027 atas permintaan pemilik, karena sudah ada
  di Indikator profil. Chart live baru tampil tanpa profil sampai sebuah saklar di dock ini dinyalakan.
- Footprint per candle: tick per baris bawaan 100, terpisah dari tick profil; banding imbalance 1 sampai 100,
  boleh desimal (2,5), bawaan 3. Candle yang menjadi lebih dari 400 baris harga dilewati dan jumlahnya disebut di
  catatan kartu. Dihitung untuk paling banyak 300 candle chart terakhir.
- Isian angka hanya menerima deretan angka 0 sampai 9, paling banyak 9 digit.
- Tabel footprint session tersedia lewat saklar Show Session di kartu Footprint (dihitung dari candle 1 menit).

### CVD sebagai candle

CVD (delta kumulatif) digambar sebagai candle di panel sendiri, sama seperti tab Research, bukan garis. Tiap
candle CVD mencakup satu candle chart:

- Buka = CVD sebelum candle itu; tutup = CVD sesudahnya (sama dengan angka garis CVD yang lama).
- Tinggi dan rendah = CVD tertinggi dan terendah di dalam candle, dihitung dari delta tiap candle 1 menit. Bila
  candle 1 menit untuk candle itu tidak lengkap, sumbu tidak dikarang: tinggi dan rendah = buka dan tutup.
- Hijau = tutup di atas atau sama dengan buka (pembeli agresif lebih banyak di candle itu); merah = sebaliknya.
- "Reset per session" nyala = CVD mulai lagi dari nol tiap 08.00 WITA.
- Batasan: sumbernya kolom taker buy di candle, resolusi sumbunya 1 menit, bukan tiap transaksi.

### Garis open session

Saklar "Garis open session" (kartu Umum, sub tab Level; bawaan mati) menggambar garis putus-putus mendatar di harga
buka tiap session (08.00 WITA), dari candle pertama session itu sampai akhir session, dengan label "Open <harga>"
di ujung kanan.

- Warna mengikuti posisi harga penutupan: hijau bila penutupan session itu di atas atau sama dengan harga bukanya,
  merah bila di bawahnya. Untuk session yang sedang berjalan, penutupan = harga saat ini, jadi warnanya bisa
  berganti tiap detik.
- Harga buka = harga buka candle yang mulai tepat di awal session (candle chart, atau candle 1 menit bila timeframe
  chart tidak sejajar). Session yang awalnya tidak ada di data (mis. sesi live baru dimulai siang hari) tidak
  bergaris, supaya garis tidak pernah berisi harga selain harga buka session yang sebenarnya.
- Garis ini tidak butuh profil: boleh dinyalakan sendiri tanpa TPO atau Volume Profile.

### Jarak antar session, gaya footprint, developing Bull dan Bear

Ketiganya sama dengan dock Simulasi (penjelasan lengkap di `docs/SIMULATION_CHART.md`, bagian dengan judul yang
sama) dan bawaannya mati:

- **Tata letak profil** (kartu Umum, sub tab Level): Menyatu atau Berjarak, dan Lebar jarak (2 sampai 50 candle,
  bawaan 12, berlaku per bagian). Berjarak = tiap bagian profil mendapat ruang kosong sendiri, jadi tidak ada yang
  bertumpuk dengan candle atau dengan bagian lain. Saat Berjarak dipilih muncul tiga pilihan posisi: Volume
  Profile + Delta (bawaan Awal), TPO (bawaan Akhir), Footprint session (bawaan Akhir). Awal = sebelum candle
  pertama session, Akhir = sesudah candle terakhirnya. Session yang sedang berjalan memakai ruang
  kosong di kanan chart untuk bagian yang di Akhir; tombol "Tampilkan semua" dan "Ke candle terakhir" mempertahankan ruang itu. Saat candle
  pertama session baru masuk, ruang kosong untuk session yang baru selesai disisipkan tanpa memuat ulang chart.
- **Show Session** di kartu Footprint: tabel footprint session (Bear dan Bull per baris harga) kini tersedia di
  chart live, dengan tick per baris session dan threshold imbalance sendiri.
- **Gaya** di kartu Footprint: Statis atau Dinamis, berlaku untuk footprint per candle dan tabel footprint session.
- **Developing Bull** dan **Developing Bear** di kartu Volume Profile.

Batasan di chart live: tabel footprint session dan garis developing Bull dan Bear dihitung dari candle 1 menit
sesi, jadi Bull dan Bear adalah arah candle 1 menit, bukan pembeli dan penjual agresif. Footprint segment dari
candle 1 menit dan zona imbalance belum ada di chart live.

### Profil rentang di chart live

Sama dengan chart Simulasi: tekan tombol **Profil rentang** di atas chart (tombol berubah menjadi "Seret di chart
(klik untuk batal)"), lalu seret dari candle awal sampai candle akhir. Volume Profile, Delta, TPO, dan garis
POC/VAH/VAL dihitung hanya dari candle 1 menit di rentang itu. Setelannya lewat ikon roda gigi di legenda.

- Ikut pembaruan live: dihitung ulang tiap candle 1 menit tutup, bukan tiap detik.
- Tidak ikut disimpan di browser maupun di simpanan bernama, karena terikat pada tanggal yang diseret.
- Rentang yang tanggalnya tidak ada di layar tetap tercantum di legenda dengan catatan "di luar layar".

### Mode Riwayat (melihat hari sebelumnya)

Chart live sendiri menampilkan N candle terakhir sesi (isian "Jumlah candle", bawaan 500, paling banyak 5.000).
Untuk tanggal yang lebih lama, klik pemicu navigator tanggal di bawah layar (sama dengan tab Research), pilih
tahun, bulan, lalu satu atau beberapa hari.

- Chart berganti ke candle tanggal itu dari parquet 1 menit yang sudah diunduh untuk simbol sesi (atau coin
  aktif bila tidak ada sesi). Lencana "Riwayat: ..." muncul di atas chart dan chart berhenti mengikuti candle
  live. Tombol **Kembali ke live** mengembalikannya.
- Indikator, profil session, mode Berjarak, timeframe chart, dan alat Profil rentang tetap berlaku.
- Tidak ditampilkan di mode Riwayat: ekuitas, penanda trade, garis posisi, dan footprint per candle.
- Tanggal holdout ditolak dengan pesan, sama seperti chart Bebas di Simulasi. Tanggal yang parquet-nya belum
  diunduh juga ditolak dengan pesan. Hari ini belum ada di parquet; untuk hari ini pakai chart live.
- Di timeframe 1 menit paling banyak 2.000 candle per tampilan.
- Ini tampilan saja: tidak ada strategi yang dijalankan, bukan pengujian, hitungan pengujian tidak bertambah.

### Simpan

Sub tab Simpan di kartu Umum (dan tombol Simpan di kepala dock) mengikuti pola tab Research:

- **Simpan otomatis** (bawaan menyala): tiap perubahan saklar, angka, dan indikator langsung disimpan di browser
  (localStorage) dan dipakai lagi saat halaman dibuka.
- **Simpan**: menyimpan keadaan saat ini sekali, untuk yang mematikan Simpan otomatis.
- **Reset**: saklar dan angka kembali ke bawaan, profil session dan CVD dilepas, simpanan browser dihapus.
  Indikator lain dari tombol Indikator tidak dihapus.
- **Simpanan bernama**: ketik nama lalu Simpan. Seluruh saklar, angka, dan indikator terpasang disimpan dengan nama
  itu di `runtime/settings/live_chart_sets.json` (per komputer, tidak ikut git). Klik namanya untuk memuat, tanda
  silang untuk menghapus. Paling banyak 30 simpanan.

Candle chart yang datanya tidak lengkap (ada candle sesi yang hilang di dalamnya) tidak digambar. Jumlahnya
ditulis di bawah chart.

## Tombol KILL

Tombol di kartu Risiko membuat atau menghapus file `KILL` di folder sesi, sama dengan `touch
runtime/live/<sesi>/KILL`. Selama file ada, engine menolak order pembuka posisi mulai candle berikutnya.
Posisi yang sudah terbuka TIDAK ditutup; stop dan take profit tetap bekerja.

## Tiket order manual

Tombol "Tiket order manual" di bawah chart membuka tiga kartu: Tiket order, Posisi & saldo, dan Order.

Kegunaan: mengirim order Long atau Short sendiri dari layar Numora ke Binance USD-M Futures, seperti panel order
Binance. Ini alat kirim order, bukan saran masuk pasar: semua strategi Numora masih berstatus BELUM LAYAK.

Cara pakai:

1. Pilih akun tujuan: "Demo Trading (uang mainan)" atau "Akun asli (uang sungguhan)".
2. Isi simbol, jenis (Market atau Limit), satuan ukuran (koin atau USDT), dan ukuran. Desimal memakai titik
   (`0.002`); koma ditolak supaya tidak salah baca. Untuk Limit isi harga, dan nyalakan "Post only" bila order
   tidak boleh langsung terisi.
3. Klik "Tinjau Long" atau "Tinjau Short". Layar menampilkan ringkasan: arah, ukuran setelah dibulatkan ke
   aturan bursa, taksiran nilai, dan nomor order.
4. Klik "Kirim order ke Demo Trading" atau "Kirim order ke AKUN ASLI" (tombol merah). Tinjauan berlaku 60
   detik dan batal bila isian diubah.
5. Kartu Posisi & saldo dan kartu Order dibaca ulang setelah tiap aksi, atau lewat tombol "Muat ulang". Tidak
   ada pembaruan otomatis tiap detik.

Stop loss dan take profit:

- Bersama order Market: isi "Stop loss (harga)" dan/atau "Take profit (harga)" di kartu Tiket order sebelum
  klik Tinjau. Keduanya opsional. Layar tinjau menampilkan taksiran rugi dan untung. Begitu order market terisi,
  Numora memasang keduanya di bursa.
- Untuk posisi yang sudah ada (termasuk hasil order Limit): isi bagian "Stop loss & take profit posisi" di kartu
  Posisi & saldo, lalu klik "Pasang / ganti SL & TP". Kolom kosong berarti tidak diubah. Mengganti = order lama
  dibatalkan lalu order baru dipasang (bursa tidak mendukung ubah harga).
- Long: stop loss di bawah harga sekarang, take profit di atas. Short kebalikannya. Pemicu di sisi yang salah
  ditolak sebelum dikirim karena akan langsung terpicu.
- Tab "SL / TP" di kartu Order memuat order bersyarat yang menunggu, dengan tombol "Batalkan" per baris dan
  "Batalkan semua SL / TP".
- Keduanya order bersyarat Binance (`STOP_MARKET` dan `TAKE_PROFIT_MARKET`, `closePosition=true`): tinggal di
  bursa, jadi tetap bekerja walau Numora atau komputer mati. Saat harga terakhir (last price) menyentuh pemicu,
  SELURUH posisi simbol itu ditutup dengan order market, jadi harga isi bisa meleset dari pemicu.
- Bila pemasangan gagal, hasilnya ditampilkan merah dengan kalimat "posisi terbuka tanpa pelindung". Numora
  tidak mengirim ulang; pasang lagi dari kartu Posisi setelah klik Muat ulang.
- "Tutup posisi (market)" ikut membatalkan stop loss dan take profit yang tersisa. Bila posisi tertutup karena
  salah satunya terpicu, pasangannya bisa masih tertinggal: kartu Posisi menampilkan peringatan, dan order itu
  perlu dibatalkan di tab SL / TP supaya tidak menutup posisi berikutnya.

Kunci API tidak pernah diketik di layar dan tidak disimpan di state halaman. Kunci dibaca dari environment
variable di terminal yang menjalankan `reflex run`:

| Akun | Variabel |
| --- | --- |
| Demo Trading | `BINANCE_TESTNET_API_KEY`, `BINANCE_TESTNET_API_SECRET` |
| Akun asli | `NUMORA_REAL_MONEY=1`, `BINANCE_API_KEY`, `BINANCE_API_SECRET` |

Tanpa `NUMORA_REAL_MONEY=1` pilihan akun asli tidak muncul dan client uang asli menolak dibuat. Buat kunci akun
asli dengan izin Futures saja, tanpa izin penarikan, dan batasi ke alamat IP sendiri.

Pengaman:

- Dua langkah: tinjau dulu, baru kirim. Tidak ada tombol yang langsung mengirim.
- Batas nilai per order, bawaan 500 USDT (bisa diubah di layar atau lewat `NUMORA_MAX_ORDER_USDT`). Ini pagar
  salah ketik, bukan saran ukuran. Order reduce only dan tutup posisi tidak dibatasi.
- Ukuran dibulatkan ke bawah ke kelipatan bursa; harga limit beli dibulatkan ke bawah dan jual ke atas. Order di
  bawah ukuran atau nilai minimum bursa ditolak sebelum dikirim.
- Tiap order ditulis dulu ke `runtime/manual/<akun>/orders.jsonl` (niat), baru dikirim satu kali. Bila jawaban
  bursa tidak jelas (jaringan putus), Numora menanyakan nasib order itu satu kali lewat nomor order dan TIDAK
  pernah mengirim ulang. Periksa Binance sebelum mengirim lagi.
- Tombol KILL di kartu Posisi & saldo membuat `runtime/manual/KILL`. Selama file ada, order pembuka posisi
  ditahan. Order reduce only, tutup posisi, batalkan order, serta pasang dan batalkan stop loss/take profit
  tetap bisa. Posisi yang terbuka TIDAK ditutup
  otomatis.
- "Tutup posisi (market)" meminta konfirmasi kedua, lalu mengirim order market reduce only sebesar posisi.

Batasan versi ini:

- Hanya mode posisi One-way. Akun Hedge Mode ditolak dengan pesan.
- Hanya Market dan Limit (GTC atau post only), ditambah stop loss dan take profit penutup seluruh posisi. Belum
  ada stop loss sebagian posisi, trailing stop, atau pemicu mark price.
- Stop loss dan take profit dari tiket hanya untuk order Market pembuka posisi. Untuk Limit, pasang dari kartu
  Posisi setelah order terisi; sampai saat itu posisi tanpa pelindung.
- Belum dipastikan dari dokumentasi Binance: apakah order `closePosition` batal sendiri saat posisi ditutup
  dengan cara lain, dan apakah bursa menolak dua order `closePosition` sejenis. Numora membatalkan sendiri order
  lama dan menampilkan sisa order di tab SL / TP.
- Leverage dan jenis margin mengikuti setelan akun di Binance; Numora tidak mengubahnya.
- Nilai order market hanya taksiran dari mark price; harga isian sebenarnya ditentukan pasar.
- Tiket ini terpisah dari sesi `run_live`: risk engine sesi (batas rugi harian, drawdown) TIDAK memeriksa order
  manual, dan order manual tidak masuk test tracker maupun halaman Evaluation.
- Belum pernah dijalankan terhadap server Binance (sandbox pengembang diblokir HTTP 451). Yang sudah diuji:
  tes unit dengan transport tiruan dan uji browser dengan bursa tiruan (2 Jan 2027). Coba Demo Trading dulu,
  lalu order terkecil di akun asli.

## Cara kerja singkat

```
run_live.py (terminal)  ->  runtime/live/<sesi>/  ->  session_view.load_view  ->  Execution_State  ->  chart
   engine + stream           state.json, bars.jsonl,     (logika murni)           (Reflex, 1x/detik)   (browser)
                             base.jsonl, flow.jsonl,
                             trades.jsonl, journal.jsonl,
                             live.json, KILL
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
- Footprint: proses sesi membuka koneksi kedua untuk stream `aggTrade` (`trade_stream.py`), menumpuk transaksi
  menjadi ringkasan per candle dasar (harga, volume beli agresif, volume jual agresif) pada langkah 1 satuan
  harga, lalu menulisnya ke `flow.jsonl` tiap menit tutup. Menit yang sedang berjalan ikut di `live.json`
  (`forming_flow`). Layar menggabung ringkasan itu menjadi footprint per candle chart pada tinggi baris pilihan
  (`trade_flow.py`, logika murni). Candle yang sudah tutup disimpan di ingatan; hanya candle berjalan yang
  dihitung ulang. Karena disimpan per menit pada langkah kecil, tick per baris, perbandingan imbalance, dan
  timeframe chart bisa diganti tanpa menjalankan ulang sesi.
- Footprint digambar lewat primitive kedua, di depan candle: kolom candle ditutup latar, sel digambar, lalu
  candle tipis digambar ulang di celah tengah. Saat pengaturan footprint berganti semua footprint dikirim ulang;
  selain itu hanya footprint 4 candle terakhir, dan hanya bila isinya berubah.
- Stream transaksi terpisah dari stream kline dan hanya untuk layar. Bila ia putus, gagal, atau berlubang,
  sesi dan engine tetap jalan; lubangnya dicatat di jurnal dan candlenya ditandai "sebagian".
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

- Tombol "Pantau pasar live" belum pernah dijalankan terhadap server Binance asli dari lingkungan pembuatnya
  (Binance menolak lokasi itu, HTTP 451). Yang teruji: mesin pantau dengan koneksi tiruan, dan tombol mulai
  serta berhenti di browser dengan candle buatan. Uji pertama ke Binance dilakukan pemilik.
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
- Footprint hanya ada sejak sesi dijalankan dengan kode M7 bagian 3 dan tanpa `--no-footprint`. Riwayat
  sebelum itu tidak diisi mundur (REST aggTrade hanya menyimpan 48 jam dan bobotnya 20 per permintaan). Sesi
  lama perlu dilanjutkan dengan `--resume`.
- Transaksi yang hilang di tengah satu koneksi tidak terdeteksi dari nomornya, karena dokumentasi Binance tidak
  menjamin nomor aggTrade naik tepat 1. Yang menangkapnya adalah cakupan volume terhadap kline.
- Lubang setelah sambung ulang ditambal lewat REST paling banyak 20 halaman (20.000 transaksi); sisanya menjadi
  candle "sebagian".
- Footprint terkecil = candle dasar sesi (bawaan 1 menit), dan baris terkecil 1 satuan harga.
- Footprint di chart live adalah tampilan per candle. Fitur Footprint tab Research (kolom fitur per candle
  untuk penelitian) tidak diubah dan tidak diisi dari sini. Belum ada delta kumulatif (CVD). Aggression tetap
  hanya di tab Research.
- `flow.jsonl` tumbuh terus dan belum dirotasi. Di sesi demo sekitar 1 kB per menit; untuk pasar asli belum
  diukur. Saat halaman dibuka paling banyak 24 MB terakhir yang dibaca.
- Footprint belum pernah diuji dengan stream Binance asli; di lingkungan pengembangan hanya dengan transaksi
  buatan sesi demo dan koneksi tiruan di tes.
- `flow.jsonl` dianggap file yang hanya ditambah. Pembaca mengenali file yang diganti, mengecil, atau berubah
  tanpa bertambah besar, dan mencocokkan 256 byte terakhir sebelum posisi bacanya. Tulis ulang di tengah file
  yang terjadi bersamaan dengan penambahan baris, di luar 256 byte itu, tidak terdeteksi sampai halaman dibuka
  ulang.
- Transaksi yang tiba setelah menitnya ditulis (terlambat lebih dari 2 detik) dibuang dan hanya dihitung di
  keterangan stream.
- Cakupan di atas 100% (volume transaksi melebihi volume kline) tidak ditandai "sebagian".
- Setelah `--resume`, nomor transaksi pertama menit yang dilanjutkan dan waktu transaksi terakhir di keterangan
  stream kosong sampai transaksi baru pertama masuk. Hanya keterangan; footprint tidak terpengaruh.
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

## Indikator ML: prediksi volatilitas sesi ini

Tombol **Indikator ML** di atas chart membuka panel ini (dulu sub tab "Volatilitas ML" di kartu "Indikator
chart"). Lencana "Batas gerak" di samping tombol menyala bila garis batas geraknya sedang digambar.
Pembacaannya dilakukan fungsi murni di `_4_execution_n_paper_trade/ml_view.py` dari berkas yang sudah
tersimpan di `_offline_data/<SYMBOL>/analysis/vol/`: `forecasts.parquet` (keluaran M5) dicek lebih dulu,
lalu jatuh ke `result.parquet` (keluaran tab Machine Learning). Halaman tidak pernah melatih ulang model
dan tidak memakai jaringan.

| Hal | Isi |
|---|---|
| Kegunaan | Memperkirakan BESAR rentang gerak harga (tinggi dikurangi rendah) untuk SATU sesi yang sedang berjalan (08.00 WITA sampai 08.00 WITA esok hari / 00.00 UTC), bukan arah naik atau turun |
| Cara baca | Tebakan range = gabungan HAR-X + LightGBM dalam % dan satuan harga dari harga buka sesi. "Sudah X% dari tebakan" membandingkan rentang yang sudah terjadi di sesi ini terhadap tebakan. Batas atas gerak (90%) memakai batas awal sebelum kalibrasi conformal. Rezim HMM menampilkan Tenang/Ramai beserta peluangnya bila kolomnya tersedia di berkas (bila tidak, ditampilkan `-`). Saklar "Garis batas gerak (bukan target)" (bawaan mati) menggambar dua garis putus-putus mendatar (harga buka +/- batas atas gerak 90%) sebagai pengingat batas besar gerak, BUKAN target harga atau sinyal beli/jual |
| Batasan | Tidak menebak arah harga. Hanya menampilkan SATU sesi berjalan; tidak menampilkan metrik evaluasi atau deret historis, dan menolak menampilkan angka untuk tanggal di rentang holdout (1 Mei-25 Des 2026). Bila berkas tidak ada, rusak, atau perkiraannya bukan untuk sesi berjalan ("perkiraan usang"), angka tidak ditampilkan dan garis tidak digambar. Kalibrasi conformal gagal lulus penilaian M5 sehingga batas awal yang tetap dipakai. Kejutan berita tetap bisa menembus batas |

## Tes

Catatan tampilan (uji browser 30 Des 2026): garis batas memakai cara gambar yang sama dengan garis posisi
(garis harga putus-putus), jadi tidak ikut memperlebar skala harga. Bila satu batas berada di luar rentang harga
yang sedang tampil, garis itu tidak terlihat sampai chart digeser atau skala harga ditarik; angkanya tetap ada di
baris "Batas atas gerak (90%)".

- `_4_execution_n_paper_trade/tests/test_manual_orders.py`: pembulatan ukuran dan harga, batas nilai, koma
  ditolak, niat ditulis sebelum kirim, satu kali kirim tanpa kirim ulang, nasib tak jelas, file KILL, Hedge Mode,
  tutup posisi, batal order, dan kunci tidak pernah masuk jurnal.
- `_1_data_n_research/tests/test_binance_real.py`: client uang asli menolak dibuat tanpa `NUMORA_REAL_MONEY=1`,
  hanya pasar futures, alamat produksi, dan client testnet tetap menolak alamat lain.
- `_quant_core_visual/_4_execution_n_paper_trade/tests/test_order_ticket.py`: state tiket (tinjau, kirim, batal,
  tutup, KILL), akun asli tersembunyi tanpa saklar, dan pohon komponen halaman.
- `_4_execution_n_paper_trade/tests/test_ml_view.py`: pembacaan `forecasts.parquet` (M5) dan `result.parquet`
  (tab ML), berkas tidak ada, perkiraan usang, berkas rusak, penolakan tanggal holdout, pergantian sesi tepat
  00.00 UTC (08.00 WITA), hitungan tangan "sudah X% dari tebakan", bukti tanpa look-ahead, serta uji impor
  dan pembangunan pohon komponen halaman Execution.

- `_4_execution_n_paper_trade/tests/test_live_indicators.py`: daftar indikator chart live, garis dibandingkan
  dengan `chart_indicators.compute`, nomor panel, profil session dari candle dasar, hitungan ringan, sesi tanpa
  candle 1 menit, candle tanpa volume taker, sidik candle, dan pembersihan simpanan browser.
- `_quant_core_visual/_4_execution_n_paper_trade/tests/test_execution_indicators.py`: pasang, sembunyikan, atur,
  kembalikan bawaan, hapus; kiriman penuh lalu kiriman ekor; profil session dikirim ulang saat candle dasar
  bertambah; tinggi chart; simpanan browser; indikator yang gagal tidak mematikan candle.
- `_quant_core_visual/_4_execution_n_paper_trade/tests/test_execution_countdown.py`: hitung mundur hanya menyala
  saat sesi berjalan, saklarnya, dan rumus sisa waktu per timeframe (dijalankan lewat node bila terpasang).
- `_4_execution_n_paper_trade/tests/test_session_view.py`: penggabungan candle, candle berjalan, penanda,
  garis posisi, kotak posisi (hitungan tangan PnL, stop, target), kesehatan sesi, file KILL, order ditolak, teks kartu, daftar sesi, cache, dan penolakan nama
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

Footprint (M7 bagian 3):

- `test_trade_flow.py`: penumpukan transaksi per menit, sisi agresor, menit sebagian dan lubang, penggabungan
  ke candle chart, baris harga, imbalance dibandingkan dengan `diagonal_imbalance`, cakupan, batas baris dan
  candle, cache.
- `test_trade_stream.py`, `_1_data_n_research/tests/test_binance_agg_trades.py`: stream aggTrade (sambung
  ulang, penambalan lewat REST, lubang dilaporkan tanpa menghentikan apa pun, penolakan tetap) dan permintaan
  REST `aggTrades`.
- `test_demo_trades.py`: transaksi buatan sesi demo (jumlah volumenya sama dengan candle buatan).
- `test_journal.py`, `test_live_cli.py`, `test_session_view.py`: `flow.jsonl`, `forming_flow`, `--no-footprint`,
  kegagalan stream transaksi tidak menghentikan sesi, footprint di view.

Footprint diperiksa di browser dengan sesi demo (30 Des 2026): saklar nyala dan mati (tinggi chart dan jumlah
candle ikut berganti), sel dan angka, petunjuk tick ikut berganti saat tick diganti, tick 250 dan 500
diterima, `abc`, 5, `²`, dan angka 20 digit ditolak dengan pesan, perbandingan 0,5 dan 1000 ditolak, footprint
bertambah tiap candle baru, roda mouse menggulir halaman, 6 kartu dalam 3 kolom 2 baris. Pemeriksaan diulang
setelah dua putaran tinjauan kode.

Layar diperiksa di browser dengan sesi demo (29 Des 2026): chart, candle berjalan, zoom lewat tombol, roda
mouse menggulir halaman, timeframe 15 dan 60 diterima dan 7 ditolak, saklar, tombol KILL, sub tab tabel,
pindah halaman lalu kembali. Kode UI sendiri tidak punya tes otomatis.
