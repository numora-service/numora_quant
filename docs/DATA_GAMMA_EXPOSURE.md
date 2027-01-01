# Riwayat gamma exposure dari opsi BTCUSDT Binance

Gamma exposure (GEX) menaksir seberapa besar pelaku lindung nilai opsi harus membeli atau menjual BTC bila harga
bergerak 1%. Data ini untuk DIPELAJARI di chart. Belum ada strategi yang memakainya, belum ada pengujian, dan ini
bukan klaim bahwa GEX bisa dipakai mencari untung. Metode `gamma_exposure` di Method Library tetap BLOCKED.

## Unduh arsip 2023

Cara termudah: tab Data, kartu Data Downloader, baris "Semua:", klik "Gamma opsi". Itu mengunduh seluruh arsip
dan melewati hari yang sudah ada. Untuk sebagian tanggal, pilih `optionGex` di pilihan jenis data lalu pakai
baris Daily. Kartu "Riwayat unduhan" menunjukkan hari yang sudah dan belum ada, dihitung sampai akhir arsip.
Lewat terminal:

```bash
python scripts/sync_option_gex.py
python scripts/sync_option_gex.py --start 2023-08-01 --end 2023-08-31
python scripts/sync_option_gex.py --refresh
```

Perintah pertama mengunduh seluruh arsip yang ada: 18 Mei sampai 23 Oktober 2023 (UTC), tanpa API key, sekitar
3 menit. Hari yang sudah ada dilewati. `--refresh` mengunduh dan menghitung ulang. Sumbernya arsip resmi
[Binance Vision, folder EOHSummary](https://data.binance.vision/?prefix=data/option/daily/EOHSummary/BTCUSDT/):
satu ZIP per hari UTC, tiap ZIP dicocokkan dengan berkas `.CHECKSUM` (SHA-256) sebelum dibaca.

Berkas GEX yang dibuat versi lama (wall menurut GEX) dihitung ulang otomatis dari tabel kontrak yang sudah ada,
tanpa mengunduh lagi: jalankan perintah pertama sekali lagi dan laporannya menulis `rebuilt`.

## Kumpulkan potret baru (riwayat maju)

Binance tidak menerbitkan riwayat opsi sesudah 23 Okt 2023, jadi riwayat baru hanya bisa dikumpulkan sendiri, satu
potret tiap kali skrip ini dijalankan. Tanpa API key.

```bash
python scripts/collect_option_gex.py
python scripts/collect_option_gex.py --every 60
```

Perintah pertama mengambil satu potret keadaan saat ini lalu selesai. Perintah kedua mengambil satu potret tiap
60 menit sampai dihentikan dengan Ctrl+C (paling pendek 5 menit, karena Binance memperbarui open interest opsi
tiap 5 menit). Tiap potret mencetak satu baris: waktu WITA, jumlah kontrak, net GEX, total GEX, call wall, put wall.
Potret masuk ke dua folder yang sama dengan arsip 2023 dan langsung terbaca indikator di chart.

Yang perlu diketahui:

- Mac harus menyala dan terhubung internet. Jam yang terlewat tetap kosong; tidak ada cara mengisinya belakangan.
- Skrip memakai REST publik `https://eapi.binance.com`: `exchangeInfo` (daftar kontrak), `mark` (harga mark dan
  greeks), `openInterest` (satu panggilan per tanggal kedaluwarsa). Satu potret memakai bobot 6 dari batas 400 per
  menit. Bentuk jawabannya diperiksa 31 Des 2026 terhadap
  [dokumentasi](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-options/api/rest-api/market-data)
  dan terhadap jawaban asli dari jaringan pemilik.
- Cap waktu potret = cap waktu open interest (dibulatkan Binance ke 5 menit). Harga mark dan greeks adalah nilai saat
  permintaan dikirim, jadi bisa sampai 5 menit lebih baru dari open interest.
- Dari sandbox pengembangan REST ini ditolak (HTTP 451), jadi skrip hanya diuji dengan jawaban tiruan yang bentuknya
  disalin dari jawaban asli. Belum pernah dijalankan sungguhan: jalankan sekali di Mac dan lihat barisnya.
- Bila jaringan ditolak Binance, skrip berhenti dengan pesan. Galat lain pada mode `--every` dicetak, potret itu
  dilewati, dan skrip mencoba lagi pada giliran berikutnya.
- Jangan menjalankan dua pengumpul bersamaan.
- Di chart, satu potret hanya dipakai candle yang tutup paling lama 1 jam sesudahnya (atau satu candle untuk
  timeframe di atas 1 jam). Potret yang diambil sesekali tampak sebagai titik atau potongan pendek, bukan garis.

Dua folder ditulis, satu parquet per hari UTC:

| Folder | Isi | Ukuran |
| --- | --- | --- |
| `_offline_data/BTCUSDT/option/eoh/` | tabel kontrak mentah per jam (harga mark, IV, delta, gamma, vega, theta, OI) | 31 MB |
| `_offline_data/BTCUSDT/option/gex_1h/` | GEX per jam hasil hitungan | 1,8 MB |

Holdout (1 Mei sampai 25 Des 2026) terkunci dengan cara yang sama seperti data lain, walau arsip ini tidak
menyentuhnya.

## Batasan yang harus diketahui dulu

1. **Arsip hanya sekitar 5 bulan.** Binance hanya menerbitkan 147 berkas: 18 Mei sampai 23 Okt 2023. Tidak ada
   berkas untuk 8 sampai 18 Sep dan 25 Sep 2023 (12 hari). Sesudah 23 Okt 2023 arsip berhenti.
2. **Tidak ada riwayat sesudah itu.** REST opsi Binance (`eapi`) hanya memberi keadaan saat ini
   ([dokumentasi](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-options/api/rest-api/market-data)).
   Riwayat baru hanya bisa dikumpulkan maju dengan `scripts/collect_option_gex.py` (bagian di atas). Antara
   24 Okt 2023 dan potret pertama yang kamu ambil tidak ada data dan tidak akan pernah ada.
3. **Binance kecil di pasar opsi BTC.** Per 30 sampai 31 Des 2026 Binance memegang sekitar 6% open interest opsi BTC
   di bursa kripto, Deribit sekitar 71 sampai 74%
   ([Basis](https://www.basischarts.com/options/bitcoin-options-open-interest),
   [Coinperps](https://www.coinperps.com/options)). Pangsa tahun 2023 tidak dicek. Jadi angka di sini adalah GEX
   opsi Binance, bukan GEX pasar.
4. **Tanda net GEX adalah konvensi, bukan pengamatan.** Arsip tidak mengatakan siapa memegang sisi mana. Rumus
   memakai anggapan umum dari pasar saham: dealer memegang call dan menjual put. Untuk kripto anggapan itu belum
   terbukti. Total GEX tidak memakai anggapan itu.
5. **Tidak ada zero-gamma level.** Level itu butuh penilaian ulang seluruh rantai opsi di harga lain dengan sebuah
   model; di sini hanya gamma yang sudah dihitung Binance yang dipakai.

## Rumus

Untuk tiap kontrak yang masih hidup pada satu potret:

```
GEX kontrak = gamma x open interest (kontrak) x 1 BTC per kontrak x harga^2 x 0,01
```

Satuan: USDT yang harus diperdagangkan pelaku lindung nilai bila harga bergerak 1%.

- `call_gex` = jumlah GEX semua call, `put_gex` = jumlah GEX semua put (keduanya positif).
- `net_gex` = `call_gex` dikurangi `put_gex`. `total_gex` = `call_gex` ditambah `put_gex`.
- `call_oi_wall` = strike dengan jumlah open interest call terbesar (semua kedaluwarsa yang masih hidup dijumlah
  per strike). `put_oi_wall` sama untuk put. Lihat "Kenapa wall menurut open interest" di bawah.
- `spot` = harga acuan yang dipakai Binance pada potret itu, dibaca dari `openinterest_usdt / openinterest_contracts`
  (median antar kontrak).

Yang diperiksa terhadap sumber:

- Satu kontrak BTC = 1 BTC
  ([spesifikasi kontrak Binance](https://www.binance.com/en-AE/support/faq/detail/cdee5d43b70d4d2386980d41786a8533)),
  dan terukur sama di arsip: nilai USDT dibagi jumlah kontrak identik untuk semua kontrak pada jam yang sama.
- Baris jam `h` adalah potret AKHIR jam itu: harga acuannya paling cocok dengan harga futures pada jam `h+1`
  (selisih 4 sampai 8 bps di tiga hari contoh). Jadi baris jam 00 diberi cap waktu 01.00 UTC.
- Kontrak berakhir 08.00 UTC (16.00 WITA) pada tanggal kedaluwarsanya
  ([aturan pencatatan opsi Binance](https://www.binance.com/en-AE/support/faq/detail/28b922eef0ce41189583dc184cdbd48f)).
  Kontrak yang sudah berakhir pada saat potret dibuang dari hitungan.

Yang dibuang dari hitungan: kontrak tanpa open interest, open interest nol atau negatif, gamma nol atau negatif,
dan kontrak yang sudah berakhir. Tabel mentah di `option/eoh/` tetap menyimpan semuanya.

## Tanpa look-ahead

Candle hanya memakai potret yang cap waktunya SEBELUM candle itu tutup. Candle 60 menit yang buka pukul 10.00
menampilkan potret bercap 10.00 (keadaan saat candle buka), bukan potret 11.00. Candle 15 menit dalam jam yang
sama mengulang potret itu. Jam tanpa potret membuat garis terputus, tidak ditambal. Ada tes untuk ketiganya.
Profil "Gamma per strike" memakai aturan yang sama: candle tanpa potret menulis "candle ini tidak punya potret
opsi", dan ada tes bahwa potret sesudah candle tutup tidak pernah dipakai.

## Cara pakai di chart

Strategy > Simulasi > tombol Indikator > kelompok Order flow:

- **Gamma exposure (opsi Binance).** Panel sendiri. Garis tebal = net GEX, garis putus-putus = total GEX,
  keduanya dalam juta USDT per gerak 1%, dengan garis 0. Saklar "Tampilkan total GEX".
- **Option walls (OI terbesar, opsi Binance).** Dua garis di atas candle: call wall (garis penuh) dan put wall
  (putus-putus). Isian "Jarak terjauh dari harga (%)", bawaan 25: wall yang lebih jauh dari itu tidak digambar
  supaya skala harga tidak melebar sampai candle sulit dibaca. Isi 100 untuk menggambar semuanya.
- **Gamma per strike (opsi Binance).** Profil di sisi kanan panel harga: satu batang mendatar di tiap harga
  strike, dari satu sumbu tegak. Hijau ke kanan = net GEX strike itu positif, merah ke kiri = negatif. Garis
  putus-putus = harga acuan opsi saat potret. Judul di kanan atas menulis waktu potret (WITA), besar batang
  terpanjang (juta USDT per gerak 1%), dan net semua strike. Yang digambar adalah potret candle di bawah kursor;
  tanpa kursor, candle terakhir di layar yang punya potret. Isian: "Jarak strike terjauh dari harga (%)" (bawaan
  15), "Lebar kolom (% lebar chart)" (bawaan 22), saklar "Pisahkan call dan put" (dua batang per strike: GEX call
  ke kanan, GEX put ke kiri; tidak bergantung pada anggapan arah dealer), dan saklar "Lebarkan skala harga" (skala
  harga melebar sampai semua strike terlihat; mati = hanya strike di dalam layar harga yang tampak).

### Beda dengan tampilan situs gamma saham

Situs seperti gexstream menggambar hal yang sama dengan "Gamma per strike": profil per strike pada SATU saat.
Garis "Gamma exposure" di panel bawah adalah jumlah semua batang itu, digambar SEPANJANG waktu. Datanya sama,
sudut pandangnya berbeda. Yang tidak sama dengan situs itu:

- Satuan. Situs saham memakai "saham per gerak 1 dolar". Di sini juta USDT per gerak harga 1%, supaya angka dari
  bulan yang harganya berbeda bisa dibandingkan.
- Sumber. Di sini hanya opsi Binance, sebagian kecil pasar opsi BTC. Bentuk profil di bursa lain bisa berbeda.
- Titik-titik di samping batang pada situs itu tidak ditiru: artinya tidak bisa dipastikan dari gambarnya.

Pilih tanggal di antara 18 Mei dan 23 Okt 2023 lewat "Lompat ke tanggal", atau tanggal yang potretnya sudah kamu
kumpulkan. Di luar itu legenda menulis bahwa data opsi tidak ada dan chart tetap terbuka.

Cara baca menurut teorinya (belum diuji di sini): net GEX positif berarti lindung nilai dealer melawan arah gerak
(jual saat naik, beli saat turun) sehingga gerak cenderung teredam; net negatif berarti lindung nilai searah gerak
sehingga gerak cenderung membesar. Call wall di atas harga dibaca sebagai calon penahan naik, put wall di bawah
harga sebagai calon penahan turun.

## Hasil unduhan nyata (deskripsi data, bukan hasil strategi)

Dijalankan dari sandbox, 31 Des 2026:

| Ukuran | Angka |
| --- | --- |
| Hari terunduh | 147, tanpa berkas 12 |
| Potret per jam | 3.489 (pertama 18 Mei 2023 01.00 UTC, terakhir 24 Okt 2023 00.00 UTC) |
| Jam tanpa potret di tengah | 327 (286 di satu celah sekitar 8 sampai 18 Sep, 24 di 25 Sep, sisanya celah 1 sampai 9 jam) |
| Kontrak yang dihitung per potret | median 184 |
| Open interest | median 3.642 BTC call dan 3.057 BTC put, sekitar 185 juta USDT |
| Net GEX | median +0,37 juta USDT per 1%; persentil 1 sampai 99: -1,53 sampai +3,27 juta; terendah -13,35 juta; tertinggi +6,25 juta |
| Bagian jam dengan net GEX positif | 67,9% |
| Total GEX | median 4,96 juta USDT per 1%; persentil 99: 13,33 juta; tertinggi 20,82 juta |

Yang perlu diketahui saat membaca chart:

- **Angkanya kecil.** Total GEX median sekitar 5 juta USDT per gerak 1%, sedangkan open interest futures BTCUSDT
  pada masa yang sama bernilai median 2,84 miliar USDT (arsip OI). Aliran lindung nilai dari opsi Binance saja
  kecil dibanding pasar futures.
- **Lonjakan menjelang kedaluwarsa.** Gamma kontrak yang strike-nya di dekat harga membesar tajam pada jam-jam
  terakhir. Angka terendah (-13,35 juta) terjadi 1 Sep 2023 pukul 07.00 UTC, satu jam sebelum kontrak strike 26.000
  berakhir saat harga 25.991. Lonjakan seperti itu berasal dari rumus gamma, bukan dari posisi yang bertambah.
- **Kontrak yang sudah berakhir masih tercatat.** Di 21 potret arsip masih mencatat 42 baris kontrak pada atau
  sesudah jam kedaluwarsanya dengan gamma sangat besar. Sebelum dibuang, baris itu membuat total GEX sampai
  120 juta USDT dan net GEX sampai -77 juta. Hitungan sekarang membuangnya.

## Kenapa wall menurut open interest

Dua definisi diukur pada 3.489 potret arsip 2023. Ini ukuran bentuk data, bukan uji sinyal: tidak ada yang diuji
terhadap gerak harga.

| Ukuran | Wall menurut GEX terbesar (dibuang) | Wall menurut open interest terbesar (dipakai) |
| --- | --- | --- |
| Call wall dan put wall di strike yang sama | 53,8% potret | 15,9% potret |
| Call wall pada atau di atas harga | 74,5% | 86,1% |
| Put wall pada atau di bawah harga | 62,9% | 77,1% |
| Jarak median ke harga (call, put) | 1,35%, 1,20% | 10,06%, 4,64% |
| Wall berpindah dibanding potret sebelumnya (call, put) | 5,9%, 6,8% | 0,9%, 3,0% |

Wall menurut GEX hampir selalu jatuh di strike terdekat dengan harga pada kedaluwarsa terdekat, karena gamma
terbesar memang di sana; garisnya mengikuti harga dan pada separuh potret dua wall berimpit. Membatasi ke kontrak
yang sisa umurnya lebih dari 24 atau 72 jam tidak memperbaikinya (berimpit 59,0% dan 56,8%). Wall menurut open
interest lebih jarang pindah dan lebih sering berada di sisi yang diharapkan, jadi itulah yang dipasang.

Batasannya: wall menurut open interest bisa jauh dari harga (put wall berjarak lebih dari 20% pada 14% potret,
terjauh 55%), dan open interest tidak mengatakan siapa yang membeli dan siapa yang menjual. Apakah harga bereaksi
di wall belum pernah diuji.

## Kode

- `io/option_store.py`: `sync_gex` (unduh arsip), `parse_eoh` (baca CSV), `gex_table` (rumus per potret),
  `strike_table` (rumus yang sama, dijumlah per strike; jumlah semua strike = angka `gex_table`), `read_gex` dan
  `read_contracts` (baca), `gex_summary` (ringkasan), `fetch_snapshot`, `append_snapshot`, `collect_snapshot`
  (potret maju).
- `scripts/sync_option_gex.py`: perintah unduh arsip. `scripts/collect_option_gex.py`: pengumpul potret maju.
- `chart_indicators.py`: indikator `gex` dan `gex_walls`. `sim_view.build` menempelkan kolom GEX ke candle hanya
  bila salah satu indikator itu terpasang.
- Indikator `gex_strikes` (jenis `KIND_STRIKES`): `sim_view._gamma_strikes` membaca tabel kontrak, memasangkan
  potret ke candle dengan aturan `metrics_store.align` yang sama, dan mengirim `payload.strikes`;
  `assets/numora_live_chart.js` menggambarnya (`drawStrikeBars`, `drawStrikeLabels`).
- Tes: `_1_data_n_research/tests/test_option_store.py`, `_2_strategy/tests/test_chart_indicators.py`,
  `_3_backtest_n_optimizing/tests/test_sim_view.py`. Semua tanpa jaringan.
