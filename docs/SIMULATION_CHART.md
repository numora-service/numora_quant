# Chart simulasi (halaman Strategy, sub-tab Simulasi)

Alamat: `http://localhost:3000/terminal/strategy_n_risk`, tab Strategy, sub-tab **Simulasi**.

Sub-tab ini menggambar trade yang SUDAH tercatat di arsip pengujian di atas candle, supaya terlihat di mana strategi
masuk, di mana stop-nya, dan di mana ia keluar. Cara pakainya meniru TradingView: tombol Indikator membuka daftar,
indikator yang dipilih muncul di chart, dan angkanya (mis. periode) diubah di panel setting yang mengambang.

## Ini bukan pengujian

- Tidak ada strategi yang dijalankan ulang. Trade dibaca dari `research/runs/<nomor catatan>/trades.parquet`.
- Tidak ada yang ditulis ke `research/test_tracker.jsonl`. Jumlah pengujian tidak bertambah.
- Memasang, mengubah, atau menghapus indikator tidak mengubah satu pun trade. Indikator hanya untuk dilihat.
- Catatan yang menyentuh holdout tidak muncul di daftar, dan candle di dalam holdout tidak dibaca.
- Melihat pola di chart lalu menyimpulkan "strategi ini akan untung kalau ditambah indikator X" adalah dugaan,
  bukan bukti. Dugaan itu baru bernilai setelah ditulis di pra-registrasi dan diuji sebagai pengujian baru.

## Dua chart: Bebas dan Pengujian

Saklar **Bebas | Pengujian** ada di atas kendali chart.

| | Pengujian | Bebas |
|---|---|---|
| Isi | Trade arsip satu catatan backtest atau walk-forward di atas candle | Candle saja, tanpa trade |
| Tanggal | Hanya rentang data yang dipakai catatan itu | Tanggal mana pun yang candlenya sudah diunduh |
| Simbol | Milik catatan | Coin aktif dari pemilih coin (kanan atas halaman), pasar futures |
| Timeframe bawaan | Timeframe catatan | 60 menit |
| Panah `‹` `›` | Trade sebelumnya dan berikutnya | Geser satu layar ke kiri atau kanan |
| Tombol Cari | Trade pertama sejak tanggal itu | Layar dimulai dari tanggal itu |
| Garis strategi | Ada (parameter catatan) | Tidak ada |
| Kartu di bawah chart | Trade terpilih dan tabel trade | Layar chart bebas |

Chart **Bebas** dipakai untuk mengamati pasar dan mencoba indikator, skrip, dan profil di tanggal mana pun. Chart
**Pengujian** dipakai untuk memeriksa trade yang sudah tercatat. Keduanya bukan pengujian: tidak ada strategi yang
dijalankan dan hitungan pengujian tidak bertambah.

Aturan chart Bebas:

- Dibuka tanpa tanggal = candle terbaru di store. Chart ini juga bisa dipakai saat belum ada satu pun catatan
  backtest, atau saat berkas tracker tidak terbaca.
- Holdout (1 Mei sampai 25 Des 2026) tetap terkunci. Tanggal di dalamnya ditolak dengan pesan. Layar yang melintasi
  batasnya dipotong di batas itu dan ada keterangannya. Panah geser melompati holdout: dari layar terakhir sebelum
  holdout ke layar pertama sesudahnya, dan sebaliknya. Berkas candle holdout tidak dibaca sama sekali.
- Untuk layar sesudah holdout, riwayat yang dipakai menghitung indikator juga dimulai sesudah holdout. Akibatnya
  indikator berperiode panjang dan level session kemarin bisa belum ada di candle awal layar; ada keterangannya.
- Tanggal yang candlenya belum diunduh ditolak dengan pesan untuk mengunduh dulu.
- Tombol **Tampilkan** memakai jumlah candle dan timeframe yang diisi dan menjaga tepi kanan layar. Timeframe
  dikosongkan = 60 menit.
- Indikator yang terpasang dibawa saat pindah chart. Garis strategi dan profil rentang seretan tidak dibawa. Tiap
  chart mengingat timeframe, jumlah candle, dan tanggalnya sendiri.
- Navigator tanggal dan panel per jam dan per menit bekerja sama seperti di chart Pengujian. Tombol "Session trade
  ini" menjadi "Session terakhir di layar".

Batas chart Bebas: ia tidak bisa mencoba aturan masuk dan keluar. Aturan baru dianggap teruji hanya bila ditulis
sebagai strategi dan dijalankan di halaman Backtest, karena di sana biaya dihitung dan pengujiannya tercatat.

## Cara pakai

Langkah di bawah untuk chart Pengujian; di chart Bebas langkah 1 dan nomor trade tidak ada.

1. Pilih catatan di kotak "Catatan pengujian" (mis. `T000023 · meta_impas_donchian · walk-forward · 631 trade · 60 menit`).
2. Pindah trade dengan tombol `‹` dan `›`, atau isi nomor trade lalu tekan **Tampilkan**. Isi tanggal WITA
   (`2024-03-15` atau `2024-03-15 14:00`) lalu tekan **Cari** untuk lompat ke trade pertama sesudah tanggal itu.
3. "Jumlah candle" bebas diisi 50 sampai 2000. Trade terpilih ditaruh di tengah layar.
4. **Timeframe (menit)** bebas diisi 1 sampai 1440, mis. 15, 45, 30, 60. Isi angkanya lalu tekan **Tampilkan**.
   Kotaknya selalu menampilkan timeframe yang sedang dipakai; dikosongkan = kembali ke timeframe catatan. Aturan
   lengkapnya di bagian "Timeframe bebas" di bawah.
5. Tekan **Indikator**, ketik untuk mencari, lalu klik nama indikator. Panel setting terbuka; ubah angkanya, tekan
   **Terapkan**. **Bawaan** mengembalikan angka semula. Angka di luar batas ditolak dengan pesan, tidak dibulatkan
   diam-diam.
6. Di kiri atas chart ada satu baris per indikator: ikon mata (sembunyikan atau tampilkan), gerigi (setting), silang
   (hapus). Indikator yang sama boleh dipasang beberapa kali, mis. EMA 20 dan EMA 50.
7. **Profil rentang**: tekan tombolnya (atau pilih "Profil rentang" di daftar), lalu seret di chart dari candle awal
   ke candle akhir. Volume Profile dan TPO dihitung hanya untuk candle di rentang itu, saat mouse dilepas. Seret
   tepi kiri atau kanan untuk memperlebar atau mempersempit; seret garis biru di dasar rentang untuk memindahnya.
   Sesudah ditaruh, rentang tidak punya latar: yang tampak hanya dua garis putus-putus setinggi profilnya, pegangan
   kecil di tengahnya, dan garis tipis di dasar panel. Bingkai penuh dan batang judul muncul saat kursor ada di
   pegangan itu. Tepi hanya bisa dipegang setinggi profilnya, jadi menggeser chart di atas atau di bawah profil
   tidak ikut menyeret rentang. Paling banyak 8 rentang, masing-masing paling panjang 92 hari. Rentang ikut terhapus saat catatan diganti. Isi dan
   tata letaknya dijelaskan di bagian "Profil rentang" di bawah.
8. Saklar "Zoom roda mouse" mengatur apakah roda mouse men-zoom chart. Tombol perbesar, perkecil, tampilkan semua
   candle, dan muat ulang selalu ada.
9. **Navigator tanggal** (sama dengan yang di tab Research): klik tab kaca kecil di tepi bawah layar
   (`BTCUSDT - tanggal`). Pilih tahun dan bulan di kiri, lalu klik tanggal di kisi kanan atau klik candle di chart
   bulanan di tengah. Chart Simulasi langsung pindah ke hari itu (08.00 WITA sampai 08.00 WITA besoknya). Klik
   tanggal kedua = chart memuat dari tanggal paling awal sampai paling akhir yang dicentang; klik tanggal yang
   sudah dicentang = lepas. Tekan Esc atau klik di luar untuk menutup. Bagian "Navigator tanggal" di bawah
   menjelaskan aturannya.

## Cara membaca chart

| Gambar | Arti |
| --- | --- |
| Kotak hijau atau merah | Satu trade, dari candle masuk sampai candle keluar. Hijau = hasil bersih di atas nol, merah = di bawah nol |
| Garis putus-putus di kotak | Harga stop (dan take profit bila ada) yang tercatat untuk trade itu |
| Panah dan `#nomor` | Candle masuk. Tulisan di candle keluar = alasan keluar dan hasil dalam R |
| Garis strategi | Batas yang dibandingkan strategi dengan harga tutup. Dihitung dengan parameter yang tercatat; pada walk-forward tiap lipatan memakai parameternya sendiri, jadi garis bisa melompat di batas lipatan |
| Batang mendatar per hari | Volume Profile atau TPO hari itu (hari = 08.00 WITA sampai 08.00 WITA) |

Hal yang sering membingungkan:

- Sinyal dihitung saat candle TUTUP, order terisi di harga BUKA candle berikutnya. Karena itu panah masuk ada satu
  candle sesudah candle yang menembus garis.
- Tidak semua tembusan garis menjadi trade. Sinyal bisa ditolak aturan risiko, atau posisi sebelumnya masih terbuka.
- Hasil di kotak adalah hasil bersih: sesudah fee, slippage, dan funding.

## Legenda di kiri atas chart

- Baris pertama: waktu candle di bawah kursor, lalu O H L C. Angka O H L C **hijau bila candle itu naik, merah bila
  turun** (aturan yang sama dengan warna candle). Volume, delta, dan ekuitas tetap abu-abu. Berlaku di chart
  Simulasi, panel per jam dan per menit, dan chart Execution.
- Satu baris per indikator: nama dengan **angka settingnya** (mis. `EMA 20`, `Garis strategi donchian_breakout 24
  12 14 2`), lalu nilainya di candle bawah kursor. Angka garis strategi adalah parameter lipatan terakhir yang
  tampil di layar.
- Keterangan panjang (sumber volume, jumlah session, lipatan yang dipakai) tidak ditulis di chart. Diamkan kursor
  di atas nama indikator untuk membacanya. Kalimat "legenda menulis ..." di bagian lain dokumen ini merujuk ke
  keterangan itu.
- Hanya indikator yang TIDAK digambar yang menulis sebabnya, berwarna oranye (mis. data opsi belum diunduh).
- Panah kecil di bawah daftar melipat daftar indikator menjadi "N indikator" supaya chart lega. Indikator dan
  settingnya tidak berubah.

## Profil rentang

Tata letaknya mengikuti chart session di tab Research: satu sumbu tegak di dalam rentang, **delta di kiri sumbu**
(hijau = volume candle naik lebih besar, merah = volume candle turun lebih besar) dan **volume total di kanan
sumbu** (abu-abu; lebih terang di dalam value area; baris POC kuning). Garis POC kuning, VAH dan VAL putus-putus.
TPO, bila dinyalakan, digambar di sisi kanan rentang.

Panel setting (gerigi di baris legenda) terbagi dua kelompok:

| Kelompok | Isian | Arti |
| --- | --- | --- |
| Profil | Tick per baris, Value area (%) | Tebal satu baris harga dan besar value area |
| Profil | Volume total (batang kanan), Delta (batang kiri), TPO, Garis POC/VAH/VAL | Saklar gambar |
| Footprint | Footprint segment, Tick per baris segment | Footprint tiap candle chart di dalam rentang |
| Footprint | Footprint session, Tick per baris session | Satu footprint untuk seluruh rentang, di kanan rentang |
| Footprint | Threshold imbalance (%) | Batas imbalance diagonal; 300 = tiga kali lipat |

Cara membaca footprint: tiap baris harga punya dua sel, kiri **Bear** (volume candle 1 menit yang turun) dan kanan
**Bull** (volume candle 1 menit yang naik). Makin pekat selnya makin besar volumenya. Baris kuning = POC. Sel
bergaris tepi = imbalance diagonal (Bull dibanding Bear satu baris di bawahnya, Bear dibanding Bull satu baris di
atasnya). Angka di bawah = delta (Bull dikurangi Bear).

Hal yang perlu diketahui:

- **Tick diperbesar otomatis.** Satu profil paling banyak 800 baris harga. Bila tick yang diminta membuat rentang
  itu lebih dari 800 baris (mis. 200 tick untuk rentang 40 hari), tick dinaikkan ke kelipatan terkecil yang muat,
  dan legenda menulis "dipakai N tick per baris (diminta M: ...)". Sebelum ini rentang seperti itu ditolak dan
  kotaknya kosong.
- **Footprint segment** hanya untuk rentang sampai 300 candle chart, dan baru digambar saat satu candle selebar 14
  piksel atau lebih (perbesar chart). Angka di sel muncul saat selnya cukup lebar dan tinggi. Selama footprint
  per candle tampil, jalur delta dan volume pindah ke kiri luar rentang supaya candle pertama tidak tertutup.
- **Footprint session** menulis angka bila barisnya setinggi 10 piksel atau lebih; bila terlalu tipis, di bawahnya
  ada saran tick yang cukup.
- Rentang yang gagal dihitung tetap digambar sebagai kotak, dan pitanya menulis "tidak digambar: sebabnya".
- Rentang panjang dihitung sekali per potong 24 jam lalu disimpan di memori: 3 bulan pertama kali sekitar 12
  detik, sesudah itu seketika selama aplikasi tidak dimulai ulang.

## Timeframe bebas

Chart digambar dari candle 1 menit di store, jadi timeframe-nya boleh berapa menit saja (1 sampai 1440).

- **Trade arsip tidak berubah.** Trade tetap hasil pengujian di timeframe catatan (mis. 60 menit). Di timeframe
  lain, kotak dan penanda trade ditaruh di candle yang memuat waktu masuk dan keluarnya. Ini bukan pengujian ulang
  di timeframe baru, dan hitungan pengujian tidak bertambah.
- **Indikator dan skrip** dihitung di timeframe chart (EMA 20 di chart 15 menit = EMA 20 candle 15 menit).
- **Garis strategi** selalu dihitung di timeframe catatan, karena itulah yang dipakai pengujian. Bila timeframe
  chart membagi habis timeframe catatan (catatan 60 menit: 1, 5, 15, 30, dan seterusnya), nilainya direntang ke
  candle yang lebih kecil sehingga garisnya berbentuk tangga per jam, dan legenda menulis "dihitung di timeframe
  catatan (60 menit)". Bila tidak membagi habis (45, 7, 240), garis strategi tidak digambar dan legenda menulis
  sebabnya.
- **Batas jumlah candle mengikuti timeframe**, karena yang dibatasi adalah candle 1 menit yang dibaca (sekitar 83
  hari): 2000 candle sampai timeframe 60 menit, 500 candle di 240 menit, 83 candle di 1440 menit. Batasnya ditulis
  di label kotak "Jumlah candle". Bila isian melebihi batas, jumlahnya dikecilkan ke batas dan itu ditulis di
  catatan bawah chart.
- Mengganti timeframe saat chart dibuka dari navigator tanggal tetap di tanggal itu. Timeframe pilihanmu ikut saat
  catatan diganti.
- Profil rentang yang sudah diseret ikut menyesuaikan ke candle terdekat di timeframe baru, jadi ujungnya bisa
  bergeser kurang dari satu candle lama.
- Timeframe besar (240 menit ke atas) dengan banyak candle memuat puluhan hari; pertama kali dibuka sekitar 10
  detik di sandbox, sesudah itu cepat karena hitungannya disimpan sementara.

## Profil session

Indikator **Profil session (tata letak Research)** terpasang sejak catatan dibuka. Ia menggambar profil untuk TIAP
session di layar secara otomatis (session = 08.00 WITA sampai 08.00 WITA esok hari), tanpa perlu menyeret rentang
satu per satu. Hitungan dan tata letaknya sama dengan profil rentang, lewat `Segmented_TPO`:

- dari garis tegak di awal tiap session: batang ke kanan = volume total, batang ke kiri = delta;
- TPO di sisi kanan session (nyalakan di setting);
- footprint segment (tiap candle) dan footprint session (seluruh session), dinyalakan di setting;
- garis POC, VAH, VAL.

Aturannya:

- Setting-nya satu untuk semua session dan diatur di panel **Indikator profil** (lihat bagian "Panel Indikator profil"); gerigi di
  legenda profil session membuka panel yang sama. Cara baca tiap bagian sama dengan bagian "Profil rentang".
- TPO boleh memakai tick per baris sendiri. Bila berbeda dari tick Volume Profile, TPO digambar sebagai profil
  kedua di sisi kanan session dengan garis POC, VAH, VAL miliknya sendiri.
- Session tidak bisa diseret; batasnya garis putus-putus tipis di awal hari. Profil rentang yang kamu seret
  sendiri tetap bisa dipasang bersamaan.
- Session di tepi kanan layar dihitung hanya sampai candle terakhir di layar, jadi belum tentu satu hari penuh.
  Session di tepi kiri dihitung dari awal harinya walau sebagian candle-nya di luar layar.
- Paling banyak 31 session terakhir di layar. Footprint segment hanya untuk session yang berisi sampai 300 candle
  chart (mis. timeframe 5 menit ke atas untuk satu hari penuh).
- Profil terbaca bila satu session berisi cukup banyak candle. Di timeframe 240 menit satu session hanya 6
  candle, dan di 1440 menit hanya 1 candle, jadi profilnya sangat sempit.
- Sumber volume (delta, footprint, Volume Profile) ditulis di legenda: transaksi (aggTrades) untuk session yang
  berkas hariannya ada, candle 1 menit untuk session lain (lihat "Sumber volume: transaksi atau candle").
- Garis developing, median, dan zona imbalance dinyalakan di panel Indikator profil (lihat "Garis developing, median, dan
  zona imbalance").
- "Volume Profile harian" dan "TPO harian" yang lama masih ada di daftar indikator (profil ditempel di kanan tiap
  hari, gaya chart Execution), tetapi tidak lagi terpasang sejak awal.

## Panel Indikator profil

Tombol **Indikator profil** (dulu bernama Setting) di atas chart membuka panel kaca enam kartu. Tata letaknya menyalin panel setting chart di tab
Research. Lencana hijau di samping tombol menunjukkan bagian yang sedang tampil (Footprint, TPO, VP, Delta, CVD).
Saklar berlaku seketika; angka berlaku saat kotaknya ditinggalkan (klik di luar kotak atau tekan Tab). Angka di
luar batas ditolak dengan pesan oranye di kepala panel, dan kotaknya kembali ke nilai yang berlaku.

| Kartu | Isinya |
| --- | --- |
| Footprint | Show Segment (tiap candle), Show Session (tabel di kanan session), tick per baris masing-masing, threshold imbalance (%), Area di chart (zona imbalance) |
| TPO | Show Session, Developing (POC, VAH, VAL berjalan), Median, Developing Median, tick per baris TPO (boleh beda dari Volume Profile) |
| Volume Profile | Show Session (batang ke kanan), Developing (POC, VAH, VAL berjalan), tick per baris |
| Volume Delta | Show Session (batang ke kiri); tick mengikuti Volume Profile |
| CVD | Tampilkan CVD, Reset per session, dengan kegunaan, cara baca, dan batasannya |
| Umum | Garis POC/VAH/VAL, Garis open session, value area (%), Data transaksi (sumber volume), simpan setting profil, setting indikator bernama |

Empat kartu pertama mengatur indikator "Profil session". Bila profil itu sedang disembunyikan atau sudah dihapus
dari legenda, menyentuh saklar atau angka di panel memasangnya lagi. Profil rentang yang kamu seret tetap diatur
lewat gerigi di kotaknya sendiri.

**Open interest (futures) dan Perubahan open interest.** Garis di panel bawah dari arsip publik Binance (satu
potret tiap 5 menit, mulai 1 Sep 2020). Unduh dulu lewat tab Data (pilih `openInterest` di Data Downloader) atau `python scripts/sync_open_interest.py`; bila arsip
tanggal itu belum ada, legenda menulis perintah itu dan chart tetap terbuka. OI naik = posisi baru dibuka, OI
turun = posisi ditutup atau dilikuidasi; OI tidak mengatakan sisi mana yang masuk. Lubang arsip membuat garis
terputus, tidak ditambal. Rinciannya di [DATA_OPEN_INTEREST.md](DATA_OPEN_INTEREST.md).

**Rasio long/short (futures) dan Rasio taker beli/jual.** Rasio long/short: tiga garis di panel bawah dari arsip
yang sama dengan open interest (trader besar menurut akun, trader besar menurut posisi, semua akun), tiap garis
dengan saklar, dan garis 1. Rasio taker: volume beli agresif dibagi volume jual agresif tiap candle, dihitung dari
candle itu sendiri sehingga benar untuk timeframe berapa pun. Rasio long/short bukan long dibanding short seluruh
pasar (jumlah keduanya selalu sama); ia hanya mengatakan sisi mana yang dipegang lebih banyak akun atau oleh trader
besar. Arti kolomnya dan cara mencocokkannya di [DATA_OPEN_INTEREST.md](DATA_OPEN_INTEREST.md).

**Gamma exposure dan Option walls (opsi Binance).** Taksiran gamma exposure dari opsi BTCUSDT Binance: net GEX dan
total GEX di panel bawah (juta USDT per gerak harga 1%), call wall dan put wall (strike dengan open interest
terbesar) sebagai dua garis di atas candle; wall yang jaraknya lebih dari 25% dari harga tidak digambar (bisa
diubah). Arsip Binance HANYA mencakup 18 Mei sampai 23 Okt 2023; unduh dengan `python scripts/sync_option_gex.py`,
lalu pakai "Lompat ke tanggal" ke rentang itu. Sesudah itu hanya ada potret yang dikumpulkan sendiri dengan
`python scripts/collect_option_gex.py`. Di luar keduanya, legenda menulis bahwa data opsi tidak ada. Tanda net GEX
adalah konvensi (dealer dianggap memegang call dan menjual put), bukan posisi yang teramati, dan Binance hanya
sebagian kecil pasar opsi BTC. Rumus, batasan, dan hasil unduhan nyata di
[DATA_GAMMA_EXPOSURE.md](DATA_GAMMA_EXPOSURE.md).

**Gamma per strike (opsi Binance).** Data yang sama, dilihat per strike pada satu saat: batang mendatar di tiap
harga strike di sisi kanan chart (hijau ke kanan = net positif, merah ke kiri = negatif), seperti tampilan situs
gamma saham. Potretnya mengikuti candle di bawah kursor; tanpa kursor, candle terakhir di layar yang punya potret.
Saklar "Pisahkan call dan put" dan "Lebarkan skala harga" ada di setting indikatornya. Satuannya juta USDT per
gerak harga 1%, bukan "saham per gerak 1 dolar".

**CVD (delta kumulatif).** Candle di panel bawah (sama seperti tab Research, bukan garis): jumlah berjalan volume
beli agresif dikurangi volume jual agresif. Buka = CVD sebelum candle chart itu, tutup = CVD sesudahnya, tinggi dan
rendah = CVD tertinggi dan terendah di dalam candle dari delta tiap candle 1 menit (candle 1 menit tidak lengkap =
tanpa sumbu). Sumbernya kolom taker buy di candle (sisi agresor yang dicatat bursa), jadi ini BUKAN perkiraan dari
arah candle. "Reset per session" nyala = CVD mulai lagi dari nol tiap 08.00 WITA. Candle hijau = pembeli agresif
lebih banyak; harga naik tetapi CVD turun (atau sebaliknya) = gerak harga tidak didukung sisi yang agresif.
Batasan: resolusi sumbunya 1 menit, bukan tiap transaksi; candle tanpa angka taker dihitung nol.

**Garis open session.** Saklar di kartu Umum (bawaan mati): garis putus-putus mendatar di harga buka tiap session
(08.00 WITA) dengan label "Open <harga>". Hijau bila harga penutupan session itu di atas atau sama dengan harga
bukanya, merah bila di bawahnya; di session terakhir yang tampil, penutupan = candle terakhir di layar. Harga buka
diambil dari candle yang mulai tepat di awal session; session yang awalnya tidak ada di data tidak bergaris. Garis
ini tidak butuh profil, jadi boleh dinyalakan tanpa TPO atau Volume Profile. Tombol Simpan juga ada di kepala
panel.

**Simpan setting profil.** Tombol Simpan di kartu Umum menyimpan setting profil session di browser (localStorage),
sama seperti setting chart di tab Research, dan dipakai lagi saat sub-tab dibuka. "Simpan otomatis" menyimpan tiap
perubahan. Reset menghapus simpanan dan mengembalikan angka bawaan.

**Setting indikator bernama.** Isi nama lalu tekan Simpan: indikator yang sedang terpasang beserta angkanya (mis.
EMA 20, EMA 50, RSI 14, CVD, skrip) disimpan dengan nama itu. Klik namanya untuk memuat; tanda silang
menghapusnya. Yang TIDAK ikut disimpan: profil (session, rentang, VP harian, TPO harian) dan garis strategi; saat
sebuah setting dimuat, keduanya dibiarkan seperti yang sedang tampil. Berkasnya
`runtime/settings/sim_indicator_sets.json` di komputermu (tidak masuk git), paling banyak 30 setting. Indikator
yang sudah tidak ada (mis. skrip yang dihapus) dilewati dan disebut di catatan.

Yang ada di panel Research tetapi belum ada di sini: bentuk kotak TPO, warna dan gaya garis kustom, serta zona
imbalance per segment.

Mengubah setting hanya mengubah gambar. Trade arsip tidak berubah dan ini bukan pengujian.

## Sumber volume: transaksi atau candle

Saklar **Data transaksi** (kartu Umum, bawaan nyala) menentukan dari mana sisi Bull dan Bear dihitung untuk Volume
Profile, delta, footprint (segment dan session), dan zona imbalance. Berlaku untuk profil session dan profil
rentang.

- **Transaksi (aggTrades).** Dipakai otomatis untuk tiap potong 24 jam yang berkas hariannya ada di
  `_offline_data/<SIMBOL>/<pasar>/aggtrades/YYYY-MM-DD.parquet` (diunduh lewat tab Download). Bull = pembeli
  agresif, Bear = penjual agresif, harga tiap transaksi dipakai apa adanya.
- **Candle 1 menit.** Dipakai bila berkasnya tidak ada, bila jumlah koin di berkas berbeda lebih dari 1% dari
  volume candle pada jam yang sama (berkas terpotong atau rusak), atau bila saklarnya dimatikan. Bull dan Bear =
  ARAH candle 1 menit (naik atau turun), bukan sisi agresor.
- Legenda profil selalu menulis sumbernya, mis. "sumber volume: transaksi (aggTrades) untuk 1 session, candle 1
  menit untuk session lain". Profil rentang yang lebih panjang dari 24 jam bisa bersumber campuran.
- Berkas transaksi mentah (jutaan baris, sekitar 50 MB sehari) diringkas per menit, harga, dan sisi, lalu
  ringkasannya DISIMPAN ke `_offline_data/<SIMBOL>/<pasar>/aggtrades_1m/YYYY-MM-DD.parquet` (sekitar 4 MB sehari).
  Berkas mentah hanya dibaca sekali; sesudah itu chart membaca ringkasannya (terukur 0,03 sampai 0,06 detik
  sehari, dibanding 0,6 sampai 3 detik dari berkas mentah). Bila berkas mentah diunduh ulang, ringkasannya dibuat
  lagi sendiri. Folder `aggtrades_1m` boleh dihapus kapan saja.
- Meringkas semua hari sekaligus (tidak wajib, cukup sekali):
  `python -m numora_quant._quant_core_calculation._1_data_n_research.io.trade_store`
- Yang TIDAK ikut dipercepat adalah hitungan profilnya sendiri: tiap hari bersumber transaksi butuh sekitar 0,6
  detik (VP dan delta saja) sampai 1,5 detik (semua bagian menyala) saat pertama digambar, lalu diingat selama
  aplikasi berjalan. Layar berisi 31 session ber-aggTrades jadi sekitar 20 sampai 45 detik pada pembukaan pertama.
- CVD tidak berubah oleh saklar ini. Kolom taker buy di candle sudah berisi jumlah transaksi pembeli agresif
  (dicek pada 17 Mar 2026: taker buy candle 112.058,066 = jumlah beli agresif aggTrades 112.058,066), jadi CVD
  dari aggTrades pada resolusi satu candle chart memberi angka yang sama.

## Garis developing, median, dan zona imbalance

Semuanya hanya untuk profil session (bukan profil rentang) dan bawaannya mati.

- **Developing (kartu TPO dan Volume Profile).** Garis berundak POC, VAH, VAL yang "berjalan": nilai di tiap
  candle chart adalah POC, VAH, VAL bila session dihitung hanya sampai candle itu ditutup. Gunanya melihat ke mana
  nilai wajar bergeser sepanjang hari, tanpa memakai data sesudahnya. Garis tebal = POC, putus-putus = VAH dan
  VAL. Ujung kanan garis sama dengan level akhir session.
- **Median (kartu TPO).** Garis mendatar di (High - Low) / 2 + Low session. **Developing Median** = angka yang
  sama dihitung berjalan dari High dan Low sejauh candle itu.
- **Area di chart (kartu Footprint).** Kotak tipis pada baris harga yang imbalance: mulai di blok 30 menit tempat
  imbalance terbentuk, berakhir di blok tempat imbalance itu hilang atau di akhir session. Merah = Bear, hijau =
  Bull. Memakai tick footprint Session dan threshold imbalance. Gunanya melihat level yang pernah didorong satu
  sisi dan apakah harga kembali ke sana.

Batasannya:

- Garis developing Volume Profile selalu dihitung dari candle 1 menit. Pada session yang sumbernya transaksi,
  ujung garisnya bisa sedikit berbeda dari level Volume Profile yang digambar.
- Zona imbalance baru pasti di AKHIR blok 30 menit tempat ia terbentuk, tetapi kotaknya digambar dari awal blok
  itu. Jangan membacanya seolah-olah zona sudah diketahui di awal blok.
- Paling banyak 400 zona per session (yang paling awal). Zona per segment (tiap candle) belum ada.
- Dengan semua garis menyala, labelnya bisa bertumpuk di session yang sempit; matikan yang tidak dipakai.

## Jarak antar session, gaya footprint, developing Bull dan Bear

Ditambahkan 2 Jan 2027. Semuanya bawaan mati, jadi chart yang sudah terpasang tidak berubah sampai saklarnya
dinyalakan. Berlaku untuk profil session di chart Simulasi (Bebas dan Pengujian) dan chart live.

### Profil menyatu atau berjarak (kartu Umum, bagian "Tata letak profil")

- **Menyatu** (bawaan): profil digambar di atas candle, seperti sebelumnya. Tabel footprint session menempel di
  kanan session dan bisa menutup candle session berikutnya.
- **Berjarak**: tiap bagian profil (Volume Profile + Delta, TPO, tabel footprint session) mendapat ruang kosong
  sendiri, sehingga tidak bertumpuk dengan candle maupun dengan bagian lain.
- **Lebar jarak (candle)**: lebar ruang TIAP bagian dalam jumlah candle, 2 sampai 50, bawaan 12 (tabel footprint
  dua kali lebih lebar karena berisi angka). Dulu angka ini dibagi untuk semua bagian, sehingga profil terjepit
  sempit; sejak 3 Jan 2027 tiap bagian mendapat lebar penuh. Karena satuannya candle, lebarnya di layar ikut zoom.
- **Posisi di session** (muncul hanya saat Berjarak dipilih), satu pilihan Awal atau Akhir untuk tiap bagian:
  Volume Profile + Delta (bawaan Awal), TPO (bawaan Akhir), Footprint session (bawaan Akhir). Awal = sebelum
  candle pertama session, Akhir = sesudah candle terakhirnya. Bagian yang mati tidak mengambil ruang.
- Bila awal session sudah tergulir keluar layar, bagian yang di Awal ditempel di tepi kiri layar di atas latar
  gelap supaya tetap terbaca.
- Session terakhir memakai ruang kosong di kanan chart untuk bagian yang di Akhir, dilebarkan otomatis.
- Berlaku sama di chart Simulasi (Bebas dan Pengujian) dan chart live Execution.
- Angka footprint ditulis bila selnya cukup lebar (34 piksel per kolom) dan barisnya cukup tinggi. Bila hanya
  lebarnya yang kurang, di bawah tabel tertulis "perlebar jarak": naikkan Lebar jarak atau zoom chart. Bila
  barisnya yang terlalu tipis, naikkan tick per baris session.

Cara bacanya sama dengan mode menyatu; yang berubah hanya tempat menggambar. Garis POC, VAH, VAL diteruskan sampai
ujung ruang kosong. Garis indikator lain (EMA, garis strategi) melintas lurus di ruang kosong karena di sana tidak
ada candle.

Batasan:

- Jarak hanya tampilan. Tidak ada candle atau waktu yang ditambahkan ke data, dan hitungan indikator tidak berubah.
- Sumbu waktu tidak diberi label di ruang kosong, dan kursor di ruang kosong menunjuk waktu candle terakhir session
  itu.
- Panel per jam dan per menit tidak diberi jarak (satu rentangnya bukan satu session).
- Profil rentang buatan sendiri (tombol Profil rentang) tetap digambar di atas candle.

### Footprint statis atau dinamis (kartu Footprint, bagian "Visual")

- **Statis** (bawaan): tiap sel kotak penuh, besar volume dibaca dari kepekatan warna, baris POC kuning.
- **Dinamis** (gaya TradingView, sama dengan tab Research): lebar sel mengikuti volumenya dibanding sel terbesar,
  Bear tumbuh ke kiri dan Bull ke kanan dari garis tengah, baris POC putih.

Angkanya sama persis; hanya cara gambarnya yang berbeda. Satu pilihan berlaku untuk footprint segment dan session.
Bawaan di sini Statis (tampilan yang sudah ada); di tab Research bawaannya dinamis.

### Developing Bull dan Developing Bear (kartu Volume Profile)

Garis POC, VAH, VAL berjalan yang dihitung dari volume satu sisi saja, dengan hitungan yang sama dengan garis
"Dev Bullish" dan "Dev Bearish" tab Research (`Segmented_TPO(dev_split=True)`). Bull hijau, Bear merah; POC garis
tebal, VAH dan VAL putus-putus. Gunanya melihat di harga mana pembeli dan penjual masing-masing paling aktif
sepanjang session, dan apakah keduanya berpisah atau menumpuk di harga yang sama.

Batasan: selalu dihitung dari candle 1 menit, jadi Bull dan Bear di sini adalah arah candle 1 menit (naik atau
turun), bukan pembeli dan penjual agresif dari data transaksi. Nilai di tiap candle hanya memakai data sampai
candle itu ditutup (tanpa look-ahead). Garis ini alat baca, bukan sinyal yang teruji.

## Navigator tanggal

Navigator ini komponen yang SAMA dengan milik tab Research (`research_cmp/date_navigator.py`), bukan salinan.
Chart bulanannya Plotly; chart Simulasi tetap lightweight.

- Yang dibuka adalah candle catatan yang sedang dipilih, di timeframe yang sedang dipakai, dari 08.00 WITA tanggal paling
  awal sampai 08.00 WITA sesudah tanggal paling akhir. Semua trade arsip di rentang itu ikut digambar, dan kartu
  trade pindah ke trade pertama di rentang itu. Bila tidak ada trade di sana, catatan di bawah chart mengatakannya.
- Kotak "Jumlah candle" tidak dipakai selama chart dibuka dari navigator; jumlahnya mengikuti tanggal. Rentang
  yang lebih panjang dari batas candle timeframe itu (2000 candle sampai 60 menit) dipotong ke candle pertama
  sebanyak batas itu, dan itu ditulis di catatan bawah chart.
- Tanggal di luar data catatan (termasuk masa holdout) ditolak dengan pesan merah di atas chart; chart yang sedang
  tampil dibiarkan. Chart bulanan di navigator sendiri menampilkan candle harian apa adanya, seperti di Research.
- Tombol **Tampilkan** (tanpa mengganti timeframe), panah trade, **Cari**, klik baris tabel, atau ganti catatan
  mengembalikan chart ke satu trade. Mengganti timeframe saja lalu menekan **Tampilkan** tetap di tanggal yang
  dipilih. Memasang, mengubah, dan menghapus indikator atau profil rentang TIDAK keluar dari tanggal yang dipilih.
- Tanggal yang dicentang dipakai bersama dengan tab Research: buka Research sesudah itu, dan chart session di sana
  sudah menunjuk tanggal yang sama. Selama navigator dipakai di Simulasi, chart session Research tidak dihitung
  (hitungannya berat dan tidak tampil di sini), jadi klik tanggal di Simulasi sekitar 1 sampai 3 detik.
- Bukan pengujian: tidak ada strategi yang dijalankan dan hitungan pengujian tidak bertambah.

## Panel per jam dan per menit

Di bawah chart utama ada kartu **Per jam dan per menit (satu session)**. Isinya meniru chart per jam dan per menit
tab Research (`Drill_Charts`), tetapi chartnya lightweight seperti chart Simulasi.

Cara pakai:

1. Pilih session: centang satu tanggal di navigator tanggal (bila beberapa tanggal dicentang, tanggal PERTAMA yang
   diklik yang dipakai, sama dengan Research), atau tekan **Session trade ini** untuk session yang memuat trade
   yang sedang tampil.
2. Panel **Per jam** menggambar session itu dari 08.00 WITA sampai 08.00 WITA berikutnya, satu candle per timeframe
   panel (bawaan 60 menit).
3. Klik nomor blok untuk membukanya di panel **Per menit** (bawaan candle 1 menit). Boleh banyak dan boleh tidak
   berurutan; **Semua** memilih seluruh session, **Hapus** mengosongkan. Ukuran satu blok = timeframe panel per jam,
   paling kecil 15 menit (aturan yang sama dengan Research).
4. Timeframe kedua panel diisi bebas dalam menit (1 sampai 1440) di panel **Indikator profil**, kartu **Umum**, bagian
   "Panel per jam dan per menit". Diterapkan saat kotaknya ditinggalkan. Bila timeframe per jam diganti, blok
   terpilih dipindahkan ke ukuran baru tanpa mengubah rentang waktunya.

Cara baca:

- Indikator dan setting profil sama dengan chart utama: yang dinyalakan di panel Indikator profil (Footprint, TPO, Volume
  Profile, Volume Delta, CVD) dan indikator dari tombol Indikator ikut tergambar di kedua panel. Nyalakan
  **Footprint > Show Segment** untuk melihat volume beli dan jual per harga di tiap candle panel.
- Panel per jam: satu profil untuk seluruh session. Panel per menit: satu profil untuk tiap deret blok yang
  berurutan. Contoh: blok 0, 1, dan 5 menghasilkan dua profil (08.00-10.00 dan 13.00-14.00 WITA); menit di antara
  keduanya tidak ikut dihitung.
- Trade arsip yang ada di session itu tetap digambar sebagai kotak.
- Baris di bawah tiap panel menulis rentang waktu, jumlah candle, dan sumber volume yang dipakai.

Batasan:

- Garis strategi dan profil rentang seretan TIDAK digambar di kedua panel (hanya di chart utama). Garis strategi
  bisa jauh dari harga session itu sehingga candle panel menjadi gepeng.
- Klik candle di panel per jam belum memilih blok (di Research bisa); pakai tombol nomor.
- Footprint tiap candle paling banyak 300 candle per profil. Bila lebih (mis. Semua blok dengan candle 1 menit),
  baris keterangan menulis "footprint segment tidak digambar"; kecilkan pilihan blok atau besarkan timeframe.
- Session di luar data catatan (termasuk masa holdout) ditolak dengan pesan di atas panel.
- Bukan pengujian: tidak ada strategi yang dijalankan dan hitungan pengujian tidak bertambah.

## Indikator yang tersedia

| Kelompok | Indikator | Letak |
| --- | --- | --- |
| Strategi | Garis strategi | di atas candle |
| Tren | EMA, SMA, VWAP harian | di atas candle |
| Volatilitas | Bollinger Bands, Donchian Channel, ATR, Realized volatility | Bollinger dan Donchian di atas candle; ATR dan volatilitas di panel sendiri |
| Momentum | RSI, Momentum, Squeeze Momentum (LazyBear) | panel sendiri |
| Order flow | Aggression z-score, CVD (delta kumulatif), Gamma exposure (opsi Binance), Gamma per strike (opsi Binance), Open interest (futures), Perubahan open interest, Rasio long/short (futures), Rasio taker beli/jual, Volume delta, Volume | panel sendiri |
| Order flow | Option walls (OI terbesar, opsi Binance) | di atas candle |
| Profil | Profil session (tata letak Research), Profil rentang, Volume Profile harian, TPO harian | di atas candle |
| Level | Level session (high, low, close kemarin, median berjalan) | di atas candle |

Tiap indikator punya tiga keterangan di panel setting: Kegunaan, Cara baca, Batasan. Rumus tidak ditulis ulang:
garis memanggil fungsi batch M2 (yang sama dengan yang dipakai strategi), dan TPO serta Volume Profile dihitung lewat
`Segmented_TPO`, sama dengan tab Research dan chart Execution.

## Batasan

- **Footprint dari tiap transaksi hanya untuk tanggal yang berkas aggTrades-nya ada.** Arsip pengujian mencakup
  bertahun-tahun, sedangkan aggTrades biasanya hanya beberapa hari. Di luar tanggal itu footprint, delta, dan
  Volume Profile memakai candle 1 menit: sisi Bull dan Bear adalah ARAH candle 1 menit (naik atau turun), BUKAN
  pembeli dan penjual agresif. Legenda menulis sumber yang dipakai (lihat "Sumber volume: transaksi atau candle").
- Volume delta, CVD, dan Aggression butuh kolom taker buy di candle store. Bila tidak ada, panelnya kosong dan
  legenda menuliskan sebabnya.
- Profil rentang yang lebih panjang dari 24 jam adalah gabungan potongan 24 jam (volume dan TPO tiap baris harga
  dijumlahkan, lalu POC dan value area dihitung dari jumlah itu). Legenda menulis "gabungan N potong 24 jam".
- Profil harian digambar untuk paling banyak 31 hari terakhir di layar.
- Alat gambar (garis, kotak, teks) belum ada.
- Garis strategi hanya digambar bila timeframe chart membagi habis timeframe catatan (lihat "Timeframe bebas").
- Garis developing, median, dan zona imbalance hanya untuk profil session, belum untuk profil rentang.
- Chart per jam atau per menit milik Research belum ada di sini (lihat `docs/PROGRESS.md`, "Simulasi setara
  Research").
- Candle dibaca dari store 1 menit lalu digabung ke timeframe chart. Candle gabungan yang menitnya tidak lengkap
  tidak digambar, dan jumlahnya ditulis di catatan bawah chart.

## Menambah indikator sendiri

Ada dua cara. Cara yang disarankan sejak 31 Des 2026 adalah **skrip gaya Pine** (`@indicator`), karena bisa
menggambar garis, isi di antara dua garis, tanda, kotak, garis bebas, label, dan polyline, dan tidak perlu menyentuh
berkas katalog. Manualnya: `docs/INDICATOR_MANUAL.md` (ringkasnya juga ada di awal `features/incremental/batch.py`).

```python
# numora_quant/_quant_core_calculation/_1_data_n_research/features/custom/sma_ku.py   (berkas baru)
from numora_quant._quant_core_calculation._1_data_n_research.features.kit import color, indicator, inputs, ta


@indicator(
    "SMA ku",
    use="Rata-rata harga tutup N candle terakhir.",
    read="Harga di atas garis dan garis menanjak: tren naik.",
    limits="Selalu terlambat dari harga. Belum pernah diuji sebagai sinyal.",
    inputs=(inputs.int("period", 20, "Periode", minval=2),),
    warmup=lambda p: p["period"],
)
def sma_ku(s):
    rata = ta.sma(s.close, s.inputs["period"])
    s.plot(rata, "SMA", color.orange)
    s.plotshape(ta.crossover(s.close, rata), style="triangleup", location="belowbar", color=color.teal)
```

Jalankan ulang aplikasi; "SMA ku" muncul di daftar Indikator, kelompok **Skrip**. Bila skripnya salah, chart tetap
tampil dan baris indikator itu menulis sebabnya ("tidak bisa dihitung: ..."). Lima contoh yang bisa disalin ada di
`features/kit/examples.py` (kotak hari, kanal, zigzag, MACD, RSI berpita).

Skrip siap pakai (bukan contoh) ada di `features/kit/library.py`. Saat ini satu: **Squeeze Momentum (LazyBear)**,
kelompok Momentum. Titik di garis nol: putih = sedang squeeze (Bollinger Bands di dalam Keltner Channel), abu-abu =
squeeze lepas, biru = bukan keduanya (di TradingView titik squeeze hitam; di sini putih karena latar gelap). Batang
= momentum, empat warna: hijau terang (di atas nol dan naik), hijau tua (di atas nol, turun), merah (di bawah nol
dan turun), merah tua (di bawah nol, naik). Pengali BB bawaan 1,5 mengikuti hitungan skrip yang tampil di
TradingView; 2,0 adalah versi perbaikan pembuatnya.

Cara kedua (lama, hanya garis) tetap berlaku dan dijelaskan di bawah.

### Cara lama: mendaftar di katalog

Cukup satu berkas: `numora_quant/_quant_core_calculation/_2_strategy/chart_indicators.py`. Layar tidak perlu diubah;
setelah didaftarkan, indikatornya langsung muncul di daftar.

Langkah 1: tulis fungsi kecil. Masukannya tabel candle (`bars`) dan angka dari panel setting (`params`). Keluarannya
kamus `{nama garis: deret angka}`. Deret harus sepanjang `bars`.

```python
def _hl2_average(bars: pd.DataFrame, params: Params) -> dict[str, pd.Series]:
    """Rata-rata titik tengah candle, N candle terakhir."""
    middle = (bars["high"] + bars["low"]) / 2          # titik tengah tiap candle
    period = int(params["period"])                      # angka dari panel setting
    return {"HL2": middle.rolling(period).mean()}       # satu garis bernama "HL2"
```

Kolom yang tersedia di `bars`: `open_time` (milidetik UTC), `open`, `high`, `low`, `close`, `volume`,
`taker_buy_base`.

Langkah 2: daftarkan di bagian bawah berkas yang sama.

```python
register(
    ChartIndicator(
        key="hl2_average",                 # nama unik di kode, huruf kecil
        name="Rata-rata HL2",              # nama di daftar
        group="Tren",                      # salah satu dari GROUPS
        use="Rata-rata titik tengah candle N candle terakhir.",
        read="Harga di atas garis: harga sedang di atas rata-rata titik tengahnya.",
        limits="Selalu terlambat dari harga. Belum pernah diuji sebagai sinyal.",
        params=(_period(default=20),),     # satu isian angka: Periode, bawaan 20
        function=_hl2_average,
        warmup=lambda p: int(p["period"]), # candle sebelum layar yang ikut dihitung
    )
)
```

Pilihan lain yang sering dipakai:

| Isian | Arti |
| --- | --- |
| `pane=PANE_OWN` | Digambar di panel sendiri di bawah chart (untuk angka yang bukan harga, mis. RSI) |
| `levels=(Level(70, "70"), Level(30, "30"))` | Garis mendatar tetap di panel sendiri |
| `dashed=("Atas", "Bawah")` | Nama garis yang digambar putus-putus |
| `single=True` | Hanya boleh dipasang sekali |
| `ParamSpec("mult", "Pengali", 2.0, FLOAT, 0.1, 10, "penjelasan")` | Isian desimal dengan batas 0,1 sampai 10 |
| `ParamSpec("show", "Tampilkan", True, BOOL)` | Saklar nyala atau mati |

Tiga aturan yang wajib dipenuhi:

1. **Tidak melihat ke depan.** Nilai di candle t hanya boleh memakai candle sampai t. `rolling`, `ewm`, `shift(n)`
   dengan n positif, dan `cumsum` aman. `shift(-1)`, `.max()` atas seluruh kolom, dan `bfill` TIDAK boleh. Tes
   `test_lines_never_use_later_candles` memeriksa ini untuk semua indikator di katalog.
2. `use`, `read`, dan `limits` wajib diisi, dengan bahasa sehari-hari.
3. `warmup` diisi jumlah candle yang dibutuhkan supaya nilai di candle pertama layar sudah benar (biasanya sama
   dengan periode; untuk EMA dipakai 5 kali periode).

Sesudah menambah, jalankan:

```bash
python -m pytest -q numora_quant/_quant_core_calculation/_2_strategy/tests/test_chart_indicators.py
```

## Menambah garis untuk strategi baru

Strategi yang ingin garisnya tampil mendaftarkan fungsi `plots` saat `register_strategy`. Fungsinya menerima candle
dan parameter strategi, lalu mengembalikan garis yang dibandingkan strategi dengan harga. Contoh dari `tsmom`:

```python
def tsmom_plots(bars, params):
    lookback = int(params["lookback"])
    return {f"Close {lookback} candle lalu": bars["close"].astype(float).shift(lookback)}
```

Nama garis yang memuat kata `LONG` digambar hijau, `SHORT` merah, dan yang diawali `Keluar` putus-putus. `plots` hanya
untuk ditampilkan; backtest dan engine live tidak pernah memanggilnya. Strategi tanpa `plots` (mis. `random_entry`)
tetap bisa dibuka di Simulasi, hanya tanpa garis strategi.

## Letak kode

| Bagian | File |
| --- | --- |
| Katalog indikator (murni) | `numora_quant/_quant_core_calculation/_2_strategy/chart_indicators.py` |
| Kit skrip indikator (murni) | `numora_quant/_quant_core_calculation/_1_data_n_research/features/kit/` |
| Manual skrip indikator | `docs/INDICATOR_MANUAL.md` (dibangkitkan dari docstring kit, jangan diedit tangan) |
| Garis strategi | `plots` di `numora_quant/_quant_core_calculation/_2_strategy/strategies/` |
| Profil rentang dan footprintnya (murni) | `range_profile`, `fit_ticks`, `footprint_rows`, `range_footprints`, `range_zones`, `window_trades` di `numora_quant/_quant_core_calculation/_4_execution_n_paper_trade/live_profile.py` |
| Pembaca berkas transaksi dan ringkasannya (murni) | `TradeDays`, `compact_day`, `summary_path`, `summarize_all` di `numora_quant/_quant_core_calculation/_1_data_n_research/io/trade_store.py` |
| Zona imbalance (murni) | `imbalance_zones` di `numora_quant/_quant_core_calculation/_1_data_n_research/features/footprint.py` |
| Penyusun layar (murni) | `numora_quant/_quant_core_calculation/_3_backtest_n_optimizing/sim_view.py` |
| Jendela tanggal (murni) | `days_window`, `_date_window`, `build(window=)` di `sim_view.py` |
| Navigator tanggal (dipakai Research dan Simulasi) | `numora_quant/_quant_core_visual/_1_data_n_research/_components/research_cmp/date_navigator.py` |
| Setting indikator bernama (murni) | `numora_quant/_quant_core_calculation/_3_backtest_n_optimizing/sim_presets.py` |
| State | `numora_quant/_quant_core_visual/_2_strategy/_sim_states.py` (`open_days`, `set_profile_*`, `save_set`) |
| Tampilan | `numora_quant/_quant_core_visual/_2_strategy/_sim_tab.py` |
| Panel Indikator profil enam kartu | `numora_quant/_quant_core_visual/_2_strategy/_sim_settings.py` |
| Chart di browser | `assets/numora_live_chart.js` (dipakai juga oleh chart Execution) |
| Tes | `test_chart_indicators.py`, `test_sim_view.py`, `test_sim_presets.py`, `test_live_profile.py`, `test_trade_store.py`, `test_strategy_sim.py` |
