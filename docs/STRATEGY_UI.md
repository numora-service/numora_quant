# Halaman Strategy: daftar, detail, perbandingan (M8), metode (M9)

Alamat: `http://localhost:3000/terminal/strategy_n_risk` (tab Strategy). Tab Risk di halaman yang sama
menyediakan simulasi Monte Carlo dari trade yang diarsipkan.

Halaman ini membaca tiga sumber dan tidak menulis apa pun:

- daftar strategi terdaftar (`STRATEGY_REGISTRY`),
- catatan pengujian di `research/test_tracker.jsonl`, dan
- arsip per nomor catatan di `research/runs/` bila tersedia.

Membuka halaman tidak menjalankan pengujian dan tidak menambah jumlah pengujian. Candle hanya dibaca oleh sub-tab
Simulasi, untuk digambar (bukan untuk menjalankan strategi). Semua
hasil historis berasal dari catatan tersimpan, bukan pengujian ulang. Angka masa lalu bukan janji hasil ke depan.

## Enam sub-tab

| Sub-tab | Isi | Kegunaan |
| --- | --- | --- |
| Daftar | Satu baris per strategi terdaftar, urut peringkat skor komposit | Melihat strategi apa saja yang ada, sudah diuji berapa kali, dan putusan checklist-nya |
| Detail | Tiga kartu (Strategi, Kondisi uji, Hasil tersimpan), tabel checklist, lipatan walk-forward, riwayat catatan | Memeriksa satu strategi: diuji dengan data, biaya, dan aturan risiko apa, lalu hasilnya |
| Simulasi | Trade arsip satu catatan digambar di atas candle, dengan indikator yang dipilih dari daftar (gaya TradingView) dan profil rentang yang diseret di chart | Melihat di mana strategi masuk, stop, dan keluar. Bukan pengujian. Lihat [panduan chart simulasi](SIMULATION_CHART.md) |
| Bandingkan | Dua strategi pada baris yang sama | Melihat dua hasil berdampingan, dengan peringatan bila kondisi ujinya tidak sama |
| Metode | Katalog Method Library: tabel metode per tier dan tiga kartu rincian metode terpilih | Melihat metode apa yang ada, untuk apa, cara membacanya, batasannya, dan statusnya. Lihat `docs/METHOD_LIBRARY.md` |
| Portofolio | Alasan strategi belum ikut, lalu bobot dan risiko bila syarat terpenuhi | Melihat pembagian modal sama rata, HRP, atau varians minimum. Lihat [panduan Portofolio](PORTFOLIO.md). |

Tombol bulat di kanan atas (Muat ulang) membaca lagi daftar strategi dan catatan pengujian. Halaman tidak
memperbarui diri sendiri.

## Cara membaca angka

- Putusan: hasil checklist tujuh butir yang tersimpan di catatan. `LAYAK` hanya bila tidak ada butir `GAGAL`
  dan tidak ada `PERIKSA MANUAL`. Selain itu `BELUM LAYAK`. Putusan bukan rekomendasi.
- Pengujian: berapa kali strategi itu diuji, termasuk sesi paper. Makin banyak yang dicoba, makin mudah satu
  hasil tampak bagus karena kebetulan.
- Bukti: nomor catatan dan metodenya. Backtest = satu kali jalan dengan parameter tetap. Walk-forward =
  parameter dipilih di data latih lalu dipakai di data uji yang belum dilihat.
- Rentang data: dalam WITA. Ujung kanan tidak ikut ("sampai sebelum").
- Biaya: fee + slippage, ditambah funding bila dihitung, dalam USDT.
- Hasil bersih: perubahan modal setelah biaya, dalam persen.
- Drawdown: penurunan terdalam dari puncak modal.
- R: hasil satu trade dibagi risiko yang dipasang. Rata-rata R di bawah nol berarti rata-rata trade rugi.
- p sebelum koreksi: peluang hasil sebagus ini muncul bila strategi tidak punya keunggulan.
- p terkoreksi: p dikali jumlah pengujian sekeluarga saat catatan dibuat. Baru disebut signifikan bila di bawah
  0,05. Angka ini tidak dihitung ulang walaupun jumlah pengujian sekarang sudah bertambah.
- Teks persentase hasil bersih memakai satu warna. Yang lebih terang = angkanya lebih tinggi di tabel itu.
  Terang bukan tanda layak.
- `-` berarti tidak tercatat. Kosong tidak pernah ditulis sebagai nol.

## Skor komposit dan peringkat

Prompt induk meminta Daftar diurutkan dengan skor komposit dan memberi peringatan bila trade kurang dari 30.
Rumus dan bobot di bawah adalah ASUMSI yang bisa diubah pemilik (`SCORE_PARTS` di `strategy_view.py`).

Skor 0 sampai 100 dijumlah dari lima bagian. Tiap bagian dipotong ke 0 sampai 1 lalu dikali bobotnya:

| Bagian | Bobot | Nilai penuh (1) bila | Nol bila |
| --- | --- | --- | --- |
| Sharpe tahunan | 30 | Sharpe 2,0 atau lebih | Sharpe 0 atau minus |
| Hasil tahunan dibanding drawdown terdalam | 25 | hasil setahun 3 kali drawdown terdalam | hasil setahun nol atau minus |
| Periode positif | 20 | semua periode kalender positif | tidak ada periode positif |
| Profit factor | 15 | profit factor 2,0 atau lebih | profit factor 1,0 atau kurang |
| Signifikansi | 10 | p terkoreksi keluarga 0 | p terkoreksi keluarga 1 |

Aturan:

1. Hasil bersih disetahunkan dari hasil bersih dan jumlah hari yang tercatat (bunga majemuk, 365 hari).
2. Strategi yang hasil bersihnya nol atau minus setelah biaya mendapat skor 0, berapa pun nilai bagiannya.
   Tanpa aturan ini strategi yang rugi masih mengumpulkan angka dari periode yang kebetulan positif.
3. Tidak ada skor sebagian. Satu bahan tidak tercatat membuat skor ditulis `-`. Sama halnya bila p terkoreksi
   di luar 0 sampai 1 (catatan rusak), atau jumlah trade bukan bilangan bulat (tanpa nomor peringkat).
4. Peringkat 1 = skor tertinggi. Skor sama diurutkan menurut nama.
5. Strategi dengan kurang dari 30 trade diberi peringatan "Kurang dari 30 trade: angka belum bisa dipegang"
   dan TETAP diberi nomor peringkat (keputusan pemilik 30 Des 2026: cukup peringatan). Baca nomornya dengan
   hati-hati: dengan trade sesedikit itu urutan lebih banyak ditentukan kebetulan. Strategi tanpa nomor
   peringkat (tanpa hasil, tanpa skor, atau jumlah trade tidak tercatat) berada di bawah, urut nama.
   Peringatan kedua, "Hanya X dari N jendela uji berdagang: angka tidak mewakili seluruh rentang", muncul
   bila lebih dari separuh jendela uji walk-forward tidak berdagang.
6. Untuk walk-forward, skor dikali bagian jendela uji yang berdagang (`fold_coverage`; keputusan pemilik
   30 Des 2026 sore: skor turun, bukan hanya peringatan). Berdagang di semua jendela = skor utuh; berdagang di
   4 dari 21 jendela = skor tinggal 4/21. Alasannya: angka strategi semacam itu hanya mewakili sebagian kecil
   rentang, dan drawdown yang kecil bisa berasal dari tidak adanya posisi. Contoh: `meta_tsmom` (T000018)
   berdagang di 4 dari 21 jendela; skornya turun dari 47,8 ke 9,1 dan peringkatnya dari 1 ke 3, di bawah
   `tsmom` (25,2) dan `random_entry` (14,0). Rincian skor di Detail menulis pengalinya ("dikali 4/21 jendela uji
   yang berdagang"). Backtest tunggal (tanpa lipatan) tidak dikali apa pun.
7. Skor memakai catatan yang sama dengan kolom lain (catatan hasil terakhir). Catatan yang menyentuh holdout
   tidak pernah diberi skor.

Yang perlu diingat: peringkat hanya mengurutkan, tidak menyatakan layak. Peringkat 1 pun bisa BELUM LAYAK.
Skor tidak masuk ke tracker dan tidak mengubah putusan checklist. Membandingkan skor dua strategi yang diuji
dengan metode atau rentang data berbeda tidak setara; sub-tab Bandingkan menampilkan peringatannya.

## Aturan pemilihan bukti

1. Hasil satu strategi adalah catatan TERAKHIR berjenis `backtest` atau `walk_forward`. Catatan `replay`
   dipisah (keputusan pemilik 30 Des 2026): tidak menjadi hasil historis, tidak ikut peringkat, dan tidak ikut
   Bandingkan; ia hanya dihitung dan muncul di Riwayat dengan label Replay. Tidak ada
   pemilihan hasil terbaik. Bila catatan terakhir tidak lengkap, isian yang kosong ditulis `-`; catatan lain
   tidak dipakai sebagai gantinya.
2. Catatan yang menyentuh holdout tidak pernah ditampilkan. Yang ditolak: catatan bertanda
   `touches_holdout = true`, catatan tanpa tanda itu, dan catatan bertanda `false` yang rentang datanya atau
   rentang salah satu lipatannya jelas bersinggungan dengan holdout proyek (1 Mei sampai 25 Des 2026).
   Hitungan pengujiannya tetap dijumlahkan, dan catatannya tetap muncul di Riwayat tanpa angka.
3. Sesi paper, replay, cek paritas mesin, riset lama, dan penilaian model bukan hasil historis strategi. Mereka hanya
   ikut dihitung dan muncul di Riwayat. Hasil sesi paper dan testnet ada di halaman Execution.
4. Bila file catatan rusak atau ada hitungan yang tidak sah, halaman menampilkan pesan dan mengosongkan semua
   angka. Jumlah pengujian parsial tidak pernah ditampilkan.

## Sub-tab Bandingkan

Tabel tidak memuat selisih, skor, peringkat, atau pemenang. Di atas tabel muncul peringatan untuk tiap kondisi uji
yang berbeda atau tidak diketahui: metode pengujian, rentang data, simbol atau pasar, timeframe, modal awal,
aturan risiko, dan tarif biaya. Selama ada peringatan, angka kedua kolom tidak sebanding: bedanya bisa berasal
dari periode atau metode, bukan dari strateginya.

## Batasan

- Portofolio tidak menampilkan angka gabungan sebelum minimal dua strategi berputusan terakhir `LAYAK`
  punya arsip bebas holdout yang sah dan cukup hari bersama. Tabel alasan tetap terlihat ketika belum ada
  yang memenuhi syarat. Bobot memakai 30 hari bersama pertama, kurva baru dimulai setelahnya.
- Kurva modal dan daftar trade hanya ada untuk catatan yang punya arsip. Titiknya harian (UTC), jadi penurunan
  di tengah hari tidak terlihat; angka drawdown resmi tetap yang ada di tabel (dihitung per candle).
- Catatan `replay` hanya muncul di Riwayat. Angka hasilnya belum punya tampilan sendiri di halaman ini.
- Keterangan butir checklist disalin apa adanya dari catatan, jadi angka di dalamnya memakai titik desimal.
- Di layar sempit (ponsel) menu samping memakan sebagian besar lebar; tabel digulir ke samping.

## Letak kode

| Bagian | File |
| --- | --- |
| Logika (murni, tanpa Reflex) | `numora_quant/_quant_core_calculation/_3_backtest_n_optimizing/strategy_view.py` |
| Tes | `numora_quant/_quant_core_calculation/_3_backtest_n_optimizing/tests/test_strategy_view.py` |
| Katalog metode (murni) | `numora_quant/_quant_core_calculation/_2_strategy/methods/catalog.py` |
| State | `numora_quant/_quant_core_visual/_2_strategy/_states.py` |
| Tampilan | `numora_quant/_quant_core_visual/_2_strategy/index.py` |
| Potongan tampilan bersama (kartu, baris, tabel) | `numora_quant/_quant_core_visual/_2_strategy/_parts.py` |
| Sub-tab Simulasi | `sim_view.py` (logika), `_sim_states.py` (state), `_sim_tab.py` (tampilan); lihat `docs/SIMULATION_CHART.md` |

## Menambah hasil

Strategi baru didaftarkan di `STRATEGY_REGISTRY`, lalu diuji dari terminal:

```bash
python scripts/run_backtest.py --strategy donchian_breakout --tf 60 --start 2024-01-01 --end 2026-04-30 \
  --family "setup 1 jam" --hypothesis "..."
```

Setiap kali perintah ini dijalankan, jumlah pengujian bertambah dan p terkoreksi makin berat. Tulis hipotesis
dan kriteria lulusnya sebelum menjalankan.

## Kurva modal

Buka **Strategy › Detail** lalu pilih strategi. Kurva selalu memakai nomor catatan hasil historis terakhir
di Detail. Jika arsip itu belum ada, layar menunjukkan perintah dasar untuk membuatnya. Untuk catatan lama,
sertakan juga aturan bursa yang dulu dipakai, sesuai [panduan arsip ulang](BACKTEST.md). Tidak ada penggantian
dengan hasil lama. Arsip rusak, tidak cocok atau bertanda holdout ditolak.

Grafik atas menunjukkan modal dalam USDT, mulai dari modal awal lalu titik terakhir tiap hari UTC. Waktu
tampil dalam WITA (batas hari pukul 08.00). Untuk walk-forward, hanya jendela uji yang disambung. Grafik
bawah menunjukkan penurunan dari puncak sampai saat itu: dari 100 ke 90 berarti turun 10%. Titik harian
bisa melewatkan penurunan di tengah hari, jadi angka ini bisa berbeda dari penurunan per candle di tabel.

## Tab Risk

Pilih strategi yang punya arsip terakhir. Isi jumlah jalur (100 sampai 100.000, maksimal 20 juta trade
simulasi), metode, panjang blok bila dipakai, dan seed (bilangan bulat tak negatif untuk mengulang acakan).
Tekan **Jalankan simulasi**. Mengubah isian menghapus hasil lama. Jika arsip baru dibuat, tekan **Muat ulang**.

Urutan kartu dari atas ke bawah: **Pengaturan simulasi** (selebar halaman, semua isian dalam satu baris),
**Sebaran kurva modal** (chart, selebar halaman), **Kesimpulan**, **Ringkasan**, lalu **Kegunaan, cara baca,
batasan**. Kotak keterangan yang muncul saat kursor di atas chart berlatar gelap dengan teks terang; ini
berlaku juga untuk kurva modal di sub-tab Detail dan indeks di sub-tab Portofolio.

Monte Carlo mengambil sampel dari hasil bersih trade lama. Tiap jalur sepanjang jumlah trade asli, tetapi
satu trade bisa terambil berkali-kali atau tidak sama sekali. Metode iid mengambil satu trade tiap kali.
Metode blok mengambil beberapa trade berurutan agar sebagian rentetan rugi tetap ada. Jika mencapai ujung
arsip, urutan berlanjut dari awal. Simulasi tidak menjalankan backtest, menulis tracker, menambah jumlah
pengujian, atau mengubah putusan strategi.

Garis putih adalah urutan asli, garis biru nilai tengah tiap nomor trade. Pita P25 sampai P75 memuat
50% tengah dan P5 sampai P95 memuat 90% tengah pada titik itu, bukan jaminan satu jalur akan tetap di dalam
pita. Untuk melihat skenario buruk, periksa P5 hasil akhir dan P95 drawdown. Peluang menyatakan bagian jalur
yang mengalami kejadian tersebut. Tanda `-` berarti batas tidak tercatat, bukan peluang nol.

### Batang sebaran hasil akhir (area hijau dan merah)

Di ujung kanan chart ada batang mendatar yang berbagi sumbu tegak dengan kurva modal, jadi tiap batang sejajar
dengan tempat jalur berakhir. Kegunaannya: melihat ke mana SEMUA jalur berakhir, bukan hanya lima persentilnya.

- **Hijau** = jalur berakhir untung (hasil akhir > 0%). **Merah** = jalur berakhir rugi atau impas (<= 0%).
  Batasnya garis putus-putus merah di 0% (modal awal). Tiap batang murni hijau atau murni merah karena 0%
  selalu menjadi batas batang.
- Panjang batang = bagian jalur yang berakhir di rentang itu; angkanya ditulis di ujung batang. Jumlah semua
  batang 100%. Jumlah batang merah sama dengan baris "Hasil akhir rugi atau impas" di tabel peluang.
- Garis tipis di belakang pita adalah 150 jalur contoh (hijau berakhir untung, merah berakhir rugi), diambil
  merata dari jalur terendah sampai tertinggi menurut hasil akhirnya, supaya perbandingan warnanya mengikuti
  semua jalur. Angka di batang dan di analisis tetap dihitung dari semua jalur.
- Rentang gambar = persentil 0,5 sampai 99,5 hasil akhir. Jalur yang lebih ekstrem tidak dibuang: ia dihitung di
  batang paling ujung areanya, dan bagiannya disebut di baris "Di luar gambar". Jalur contoh yang lebih ekstrem
  terpotong di tepi gambar.
- Batang tidak memunculkan kotak keterangan saat disorot (angkanya sudah tertulis); kotak keterangan tetap
  membaca pita dan urutan asli pada satu nomor trade.

Di bawah chart, **Analisis sebaran hasil akhir** disusun otomatis dengan aturan tetap (`monte_carlo.distribution_rows`):

| Baris | Isi |
| --- | --- |
| Area hijau | Bagian jalur yang berakhir untung, nilai tengah, rata-rata, dan rentang separuh tengahnya. |
| Area merah | Sama, untuk jalur yang berakhir rugi atau impas. |
| Perbandingan | Berapa jalur hijau untuk tiap jalur merah (atau sebaliknya), dan sumbangan tiap area ke rata-rata hasil akhir: bagian jalur dikali rata-rata areanya. Jumlah keduanya = rata-rata semua jalur. |
| Puncak sebaran | Batang terpanjang: rentang hasil akhir yang paling sering terjadi, dan di area mana. |
| Bentuk sebaran | Rata-rata dibanding nilai tengah. Selisih lebih dari 10% lebar separuh tengah (P25 sampai P75) disebut ekor atas atau ekor bawah lebih panjang; selain itu "kira-kira setangkup". |
| Di luar gambar | Muncul hanya bila ada jalur di luar rentang gambar. |

Batasan: luas hijau berbanding merah adalah peluang berakhir untung berbanding rugi BILA trade yang sama datang
dalam urutan lain. Itu bukan peluang untung ke depan dan tidak mengubah putusan kelayakan. Mengacak trade lama
tidak menciptakan keunggulan: rata-rata return per trade tetap sama di semua jalur.

Penurunan dihitung saat tiap trade selesai, jadi kerugian saat posisi masih terbuka tidak terlihat dan angka
biasanya lebih dangkal daripada penurunan per candle. Jalur terus berjalan sesudah melewati batas kill switch.
Aturan risiko tidak diterapkan ulang. Simulasi tidak memodelkan perubahan pasar di masa depan. Terutama bila
trade kurang dari 30, angka belum bisa dipegang. Ini bukan bukti strategi untung.

### Kartu Kesimpulan

Kegunaan: membaca hasil simulasi dalam beberapa kalimat tanpa harus menafsirkan tabel. Kalimatnya disusun dari
angka tabel Ringkasan dengan aturan tetap (`monte_carlo.conclusion`), jadi berubah mengikuti strategi, metode,
jumlah jalur, panjang blok, dan seed. Tidak ada model atau acakan tambahan: ringkasan yang sama selalu
menghasilkan kalimat yang sama.

Kalimat inti memakai aturan pertama yang cocok:

| Syarat (hasil akhir) | Kalimat inti |
| --- | --- |
| P95 nol atau negatif | Hampir semua jalur berakhir rugi |
| Peluang rugi atau impas 50% atau lebih | Lebih banyak jalur yang rugi daripada yang untung |
| P5 nol atau negatif | Kebanyakan jalur berakhir positif, tetapi sebagian masih rugi |
| Selain itu | Jalur yang buruk sekalipun (P5) masih berakhir positif |

Kalimat inti selalu ditutup dengan status kelayakan strategi. Bila strategi belum dinyatakan layak, kalimatnya
menyebut bahwa tidak ada angka di kartu ini yang menjadi bukti untung; bila sudah layak, kalimatnya tetap
menyebut bahwa simulasi tidak menjamin hasil ke depan.

Baris di bawahnya:

- **Hasil akhir**: nilai tengah, rentang P5 sampai P95 (sembilan dari sepuluh jalur), dan peluang rugi.
- **Drawdown terdalam**: nilai tengah, P95 (satu dari dua puluh jalur turun sedalam itu atau lebih), dan seberapa
  sering batas kill switch tercapai. Di bawah 5% ditulis "jarang", 50% atau lebih ditulis "lebih sering tercapai
  daripada tidak".
- **Rugi beruntun**: sama, untuk batas rugi beruntun.
- **Urutan asli**: letak drawdown urutan historis di antara jalur simulasi. Persentil 25 atau kurang = lebih
  dangkal daripada kebanyakan jalur (urutan historis kebetulan ringan); 75 atau lebih = lebih dalam (urutan
  historis kebetulan berat); di antaranya = tidak istimewa.
- **Catatan**: peringatan bila trade kurang dari 30, dan batasan metode yang dipakai (iid memutus kaitan
  antartrade; blok hanya menjaga rentetan sepanjang blok).

Batasan: kartu ini hanya membahasakan angka simulasi. Ambang 25, 75, 5%, 50%, dan 30 trade adalah ambang
pembacaan, bukan hasil pengujian. Kartu ini bukan rekomendasi, tidak mengubah putusan strategi, dan tidak
menambah jumlah pengujian. Tidak ada warna merah atau hijau di kartu ini.
