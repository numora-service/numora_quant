# Riwayat gamma exposure dari opsi BTCUSDT Binance

Gamma exposure (GEX) menaksir seberapa besar pelaku lindung nilai opsi harus membeli atau menjual BTC bila harga
bergerak 1%. Data ini untuk DIPELAJARI di chart. Belum ada strategi yang memakainya, belum ada pengujian, dan ini
bukan klaim bahwa GEX bisa dipakai mencari untung. Metode `gamma_exposure` di Method Library tetap BLOCKED.

## Unduh

```bash
python scripts/sync_option_gex.py
python scripts/sync_option_gex.py --start 2023-08-01 --end 2023-08-31
python scripts/sync_option_gex.py --refresh
```

Perintah pertama mengunduh seluruh arsip yang ada: 18 Mei sampai 23 Oktober 2023 (UTC), tanpa API key, sekitar
3 menit. Hari yang sudah ada dilewati. `--refresh` mengunduh dan menghitung ulang. Sumbernya arsip resmi
[Binance Vision, folder EOHSummary](https://data.binance.vision/?prefix=data/option/daily/EOHSummary/BTCUSDT/):
satu ZIP per hari UTC, tiap ZIP dicocokkan dengan berkas `.CHECKSUM` (SHA-256) sebelum dibaca.

Dua folder ditulis, satu parquet per hari UTC:

| Folder | Isi | Ukuran |
| --- | --- | --- |
| `_offline_data/BTCUSDT/option/eoh/` | tabel kontrak mentah per jam (harga mark, IV, delta, gamma, vega, theta, OI) | 31 MB |
| `_offline_data/BTCUSDT/option/gex_1h/` | GEX per jam hasil hitungan | 1,8 MB |

Holdout (1 Mei sampai 25 Des 2026) terkunci dengan cara yang sama seperti data lain, walau arsip ini tidak
menyentuhnya.

## Batasan yang harus diketahui dulu

1. **Hanya sekitar 5 bulan.** Binance hanya menerbitkan 147 berkas: 18 Mei sampai 23 Okt 2023. Tidak ada berkas
   untuk 8 sampai 18 Sep dan 25 Sep 2023 (12 hari). Sesudah 23 Okt 2023 arsip berhenti.
2. **Tidak ada riwayat sesudah itu.** REST opsi Binance (`eapi`) hanya memberi keadaan saat ini
   ([dokumentasi](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-options/api/rest-api/market-data)).
   Riwayat baru hanya bisa dikumpulkan maju, dari potret yang diambil sendiri mulai sekarang. Itu belum dibuat.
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
- `call_wall` = strike dengan jumlah GEX call terbesar (semua kedaluwarsa dijumlah per strike). `put_wall` sama
  untuk put.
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

## Cara pakai di chart

Strategy > Simulasi > tombol Indikator > kelompok Order flow:

- **Gamma exposure (opsi Binance, 2023).** Panel sendiri. Garis tebal = net GEX, garis putus-putus = total GEX,
  keduanya dalam juta USDT per gerak 1%, dengan garis 0. Saklar "Tampilkan total GEX".
- **Gamma walls (opsi Binance, 2023).** Dua garis di atas candle: call wall (garis penuh) dan put wall (putus-putus).

Pilih tanggal di antara 18 Mei dan 23 Okt 2023 lewat "Lompat ke tanggal". Di luar rentang itu legenda menulis bahwa
arsip tidak ada dan chart tetap terbuka.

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
- **Dua wall sering di strike yang sama.** Pada 53,8% potret, call wall dan put wall jatuh di strike yang sama,
  yaitu strike terdekat dengan harga pada kedaluwarsa terdekat (gamma call dan put di strike yang sama memang
  sama). Jarak median wall ke harga hanya 1,35% (call) dan 1,2% (put). Call wall di atas harga pada 74,5% potret,
  put wall di bawah harga pada 62,9%. Jadi wall di sini lebih sering mengikuti harga daripada menjadi batas yang
  jauh. Wall menurut open interest terbesar akan lebih jauh dan lebih jarang pindah (jarak median 10% untuk call,
  4,6% untuk put), tetapi itu ukuran lain dan belum dipasang.

## Kode

- `io/option_store.py`: `sync_gex` (unduh), `parse_eoh` (baca CSV), `gex_table` (rumus), `read_gex` dan
  `read_contracts` (baca), `gex_summary` (ringkasan).
- `scripts/sync_option_gex.py`: perintah unduh.
- `chart_indicators.py`: indikator `gex` dan `gex_walls`. `sim_view.build` menempelkan kolom GEX ke candle hanya
  bila salah satu indikator itu terpasang.
- Tes: `_1_data_n_research/tests/test_option_store.py`, `_2_strategy/tests/test_chart_indicators.py`,
  `_3_backtest_n_optimizing/tests/test_sim_view.py`. Semua tanpa jaringan.
