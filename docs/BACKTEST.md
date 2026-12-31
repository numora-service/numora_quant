# Backtest, walk-forward, dan test tracker (M4)

Dokumen ini untuk pemilik. Bahasanya sengaja sederhana. Kode ada di
`numora_quant/_quant_core_calculation/_3_backtest_n_optimizing/` dan kontrak strategi di
`_2_strategy/strategies/`.

## Apa ini dan untuk apa

| Bagian | Apa itu | Gunanya |
|---|---|---|
| Backtest | Memutar ulang candle masa lalu, satu per satu, seolah-olah strategi berdagang saat itu | Tahu apa yang akan terjadi pada aturan dagang tertentu, termasuk biayanya, sebelum uang sungguhan dipakai |
| Walk-forward | Parameter dipilih di satu potong masa lalu, lalu diuji di potong sesudahnya yang belum pernah dilihat. Diulang bergeser maju | Mencegah hasil yang bagus hanya karena parameternya dicocok-cocokkan ke data yang sama |
| Test tracker | Buku catatan semua pengujian yang pernah dijalankan (`research/test_tracker.jsonl`) | Makin banyak yang dicoba, makin besar peluang salah satunya tampak bagus karena kebetulan. Tanpa hitungan, itu tidak bisa dikoreksi |
| Uji look-ahead | Sinyal dihitung ulang dengan data yang dipotong; hasilnya harus sama | Menangkap strategi yang tanpa sengaja mengintip candle masa depan |
| Checklist | Enam syarat dari aturan proyek, dinilai otomatis | Kesimpulan "LAYAK" atau "BELUM LAYAK" tidak bergantung pada perasaan |

Backtest tidak mengirim order ke mana pun dan tidak butuh API key.

## Cara menjalankan

Angka aturan bursa (`--step`, `--min-qty`, `--min-notional`) diambil dari keluaran
`python scripts/risk_check.py` di mesin sendiri. Angkanya tidak ditulis tetap di kode karena bisa berubah.

Satu backtest dengan satu set parameter:

```bash
python scripts/run_backtest.py --strategy donchian_breakout --tf 60 \
    --start 2024-01-01 --end 2026-04-30 \
    --step 0.001 --min-qty 0.001 --min-notional 50 \
    --hypothesis "Breakout Donchian 60 menit menutup biaya; lulus bila checklist LAYAK"
```

Walk-forward (parameter dipilih otomatis di jendela latih):

```bash
python scripts/run_backtest.py --strategy donchian_breakout --tf 60 --walk-forward \
    --grid entry_period=24,48,96 --grid atr_mult=2,3 --param exit_period=12 \
    --train-days 365 --test-days 90 \
    --start 2020-01-01 --end 2026-04-30 \
    --step 0.001 --min-qty 0.001 --min-notional 50 \
    --family "setup 1 jam" --hypothesis "..."
```

Hal yang perlu diketahui:

- `--tf` adalah menit, angka bebas (15, 45, 60, 240, dan seterusnya). Candle dibentuk dari candle 1 menit
  tersimpan. Candle gabungan yang ada menitnya hilang dibuang, dan jumlahnya dilaporkan.
- `--hypothesis` wajib. Tulis apa yang diharapkan dan kapan dianggap lulus sebelum melihat hasil.
- `--family` mengelompokkan pengujian yang menguji gagasan yang sama. Koreksi dihitung per kelompok.
- Setiap kali perintah ini selesai, satu baris ditambahkan ke `research/test_tracker.jsonl`. Tidak ada pilihan
  untuk menjalankan tanpa mencatat. Commit file itu bersama hasilnya.
- Tanggal yang menyentuh holdout (1 Mei–25 Des 2026) ditolak. Lihat bagian holdout di bawah.
- Daftar lengkap argumen: `python scripts/run_backtest.py --help`.

## Menjalankan dari aplikasi: halaman Backtesting & Optimization

Halaman `/terminal/backtest_n_optimize` menjalankan mesin yang sama dengan `scripts/run_backtest.py`, lewat
klik. Tab Backtest = satu susunan parameter. Tab Optimize = walk-forward dengan grid parameter. Isian kedua tab
sama dan tidak hilang saat pindah tab.

Kartunya enam:

| Kartu | Isinya |
|---|---|
| Pengujian | Strategi, simbol, pasar, timeframe dalam menit (angka bebas), tanggal, hipotesis, keluarga hipotesis |
| Setting | Sub-tab Parameter, Risiko (ekuitas, biaya, slippage, aturan risiko), Funding, Bursa (aturan ukuran order), dan Lipatan (hanya di tab Optimize) |
| Jalankan | Periksa isian, ringkasan, perintah terminal yang setara, centang paham, tombol jalankan |
| Hasil | Putusan checklist, angka utama, enam syarat checklist, tombol "Pakai isian ini" |
| Rincian | Kurva modal, tabel lipatan walk-forward, laporan teks lengkap |
| Riwayat pengujian | Backtest dan walk-forward yang sudah dicatat, terbaru di atas, tombol Lihat |

Urutan pakai:

1. Isi kartu Pengujian. Hipotesis wajib (paling sedikit 15 huruf) dan ditulis sebelum melihat hasil.
2. Di tab Optimize, isi kolom "Nilai yang dicoba" di sub-tab Parameter, dipisah koma (misalnya `20,55`).
   Paling sedikit satu parameter harus punya dua nilai. Kotak "Nilai" yang kosong memakai bawaan strategi.
3. Klik "Periksa isian". Langkah ini tidak membaca candle dan tidak mencatat apa pun. Yang tampil: ringkasan,
   peringatan, jumlah kombinasi dan lipatan, serta perintah terminal yang setara.
4. Centang tanda paham, lalu klik tombol jalankan. Mengubah isian apa pun membatalkan pemeriksaan dan centang.
5. Hasil tampil sesudah selesai. Di sandbox, backtest satu tahun 60 menit selesai dalam beberapa detik dan
   walk-forward tiga tahun dengan 4 kombinasi sekitar 12 detik; di mesin lain bisa berbeda.

Yang perlu diketahui:

- Setiap klik jalankan menambah SATU catatan ke `research/test_tracker.jsonl` dan satu map arsip
  `research/runs/<ID>/`, dan hitungan pengujian naik. Tidak ada pilihan mencoba tanpa mencatat. Kedua berkas
  itu dilacak git: sesudah menguji, commit keduanya (`git add research && git commit`).
- Hanya satu pengujian berjalan pada satu waktu. Klik kedua saat masih berjalan ditolak.
- Aturan bursa (kelipatan jumlah, jumlah paling kecil, nilai order paling kecil) wajib diisi. Isian awalnya
  disalin dari catatan terakhir di tracker yang menyimpan aturan bursa, dan sumbernya ditulis di sub-tab Bursa.
  Angkanya tidak ditulis tetap di kode; ambil yang terbaru dengan `python scripts/risk_check.py`.
- Funding "Riwayat Binance" butuh `python scripts/sync_funding.py` dijalankan lebih dulu. Bila riwayatnya
  tidak ada, pengujian berhenti dengan pesan; funding tidak diam-diam dianggap nol.
- "Pakai isian ini" dan tombol Lihat di Riwayat tidak menjalankan apa pun. "Pakai isian ini" menyalin susunan
  sebuah catatan ke isian dan mengosongkan hipotesis, karena pengujian baru butuh hipotesis baru.
- Catatan yang menyentuh holdout ikut terdaftar di Riwayat tetapi angkanya tidak ditampilkan.

Yang sengaja tidak bisa dilakukan dari halaman:

- Membuka holdout. Tanggal akhir paling jauh 2026-04-30; rentang yang menyentuh 1 Mei–25 Des 2026 ditolak saat
  diperiksa. Pembukaan holdout tetap hanya lewat terminal dengan `--open-holdout` dan izin pemilik.
- `--rearchive`, `--no-archive`, dan `--out`.
- Mengirim order. Halaman ini hanya membaca candle tersimpan.

Kode: `_3_backtest_n_optimizing/run_form.py` (pemeriksaan isian dan penyusunan argumen untuk `cli.main`,
logika murni), `strategy_view.record_view` dan `run_rows`, `risk_view.record_equity_chart`; tampilan di
`_quant_core_visual/_3_backtest_n_optimizing/`. Tes: `tests/test_run_form.py` dan
`_quant_core_visual/_3_backtest_n_optimizing/tests/test_backtest_state.py`.

## Aturan mesin backtest

1. Keputusan diambil saat candle tutup. Order terisi di harga buka candle berikutnya.
2. Harga isi digeser slippage ke arah yang merugikan, lalu dipotong fee. Bawaan: fee 0,05% dan slippage 0,02%
   per sisi (dari `RiskConfig`, sama dengan yang dipakai risk engine).
3. Stop dan take profit diperiksa terhadap high dan low candle. Bila keduanya tersentuh di candle yang sama,
   stop dianggap kena lebih dulu.
4. Bila harga buka sudah melewati stop (gap), stop terisi di harga buka itu. Ruginya bisa lebih dari rencana.
5. Ukuran posisi tidak ditentukan strategi. Setiap order lewat `RiskEngine` (M3): ukuran dari risiko per trade,
   batas rugi harian, rugi beruntun, leverage, dan kill switch berlaku persis seperti nanti di live.
6. Sinyal masuk yang datang saat masih ada posisi diabaikan dan dihitung. Sinyal yang ditolak risk engine
   juga dihitung per alasan.
7. Posisi yang masih terbuka di candle terakhir ditutup di harga tutupnya, dengan biaya.

## Cara membaca laporan

- Jumlah trade: banyaknya posisi yang sudah ditutup. Di bawah 30 dianggap belum cukup; di bawah 100 diberi
  peringatan.
- Biaya total: fee + slippage + funding dalam USDT. Bandingkan dengan untung rugi kotor: strategi yang untung
  kotornya lebih kecil dari biayanya pasti rugi.
- Rata-rata per trade: persen terhadap ekuitas, dan dalam R. 1 R = jumlah yang direncanakan hilang bila stop
  kena. Trade yang kena stop biasa hasilnya −1 R.
- Profit factor: total untung dibagi total rugi. Di bawah 1 berarti rugi.
- Drawdown terdalam: penurunan terbesar dari puncak ekuitas, dilihat di setiap tutup candle.
- Uji t dan p: p menjawab "seberapa mungkin rata-rata positif ini muncul hanya dari kebetulan". Makin kecil
  makin meyakinkan. Untuk hasil yang rugi, p mendekati 1.
- Jumlah pengujian dan p terkoreksi: p dikalikan jumlah pengujian di kelompoknya (koreksi Bonferroni). Laporan
  juga menampilkan p yang dikalikan seluruh pengujian di tracker sebagai pembanding yang lebih ketat.
- Deflated Sharpe Ratio: peluang Sharpe yang terlihat itu nyata setelah memperhitungkan jumlah percobaan.
  Di atas 0,95 baru meyakinkan.
- Per tahun: hasil dipecah per tahun kalender. Hasil yang hanya datang dari satu tahun tidak stabil.
- Per lipatan (walk-forward): parameter yang terpilih dan hasil di tiap jendela uji.

## Checklist kelayakan

| Syarat | Cara menilainya | Ambang bawaan (asumsi, bisa diubah) |
|---|---|---|
| Tanpa look-ahead | Uji potong data pada tabel sinyal; mesin mengeksekusi di candle berikutnya | harus lulus |
| Biaya realistis | Fee dan slippage yang dipakai | fee minimal 0,05% per sisi, slippage di atas nol |
| Trade cukup | Jumlah trade tertutup | di bawah 30 gagal, 30–99 peringatan |
| Signifikan setelah koreksi | p uji t dikali jumlah pengujian di kelompoknya | di bawah 0,05, dan rata-rata harus positif |
| Stabil lintas periode | Bagian tahun yang hasil bersihnya positif | minimal 3 tahun, minimal 2/3 positif; peringatan bila lebih dari 50% untung dari satu tahun |
| Ada tes dan dokumentasi | Diisi manusia | belum dikonfirmasi = belum layak |

"LAYAK" hanya muncul bila tidak ada yang gagal dan tidak ada yang belum diperiksa. Dua butir terakhir tidak
bisa dinilai mesin, jadi keluaran perintah selalu "BELUM LAYAK" sampai manusia mengonfirmasinya lewat kode
(`has_tests`, `has_docs` di `run_strategy`). Itu disengaja.

## Walk-forward lebih rinci

Contoh dengan latih 365 hari dan uji 90 hari:

```
lipatan 0:  [---- latih 365 hari ----][uji 90]
lipatan 1:           [---- latih 365 hari ----][uji 90]
lipatan 2:                    [---- latih 365 hari ----][uji 90]
```

- Di tiap lipatan semua kombinasi `--grid` dijalankan di jendela latih. Yang nilainya terbaik (bawaan: return
  bersih) dan punya cukup trade (bawaan 30) dipakai di jendela uji. Bila tidak ada yang punya cukup trade,
  lipatan itu tidak berdagang.
- Yang dilaporkan hanya gabungan jendela uji. Ekuitasnya disambung berantai dari lipatan ke lipatan.
- Tiap jendela mulai dengan risk engine baru. Artinya kill switch yang aktif di satu lipatan tidak terbawa ke
  lipatan berikutnya. Di dunia nyata kill switch harus direset manual, jadi ini asumsi yang menguntungkan
  strategi dan perlu diingat saat membaca hasil.
- Walk-forward dicatat sebagai 1 pengujian, karena pemilihan parameternya tidak pernah melihat jendela uji.
  Jumlah kombinasi dan jumlah backtest di jendela latih tetap dicatat (`n_configs`, `n_train_runs`).
  Menjalankan walk-forward lagi dengan grid lain adalah pengujian baru dan menambah hitungan.
- Pencarian parameter biasa tanpa walk-forward sengaja tidak disediakan.

### Matriks return grid dan PBO

Sejak 30 Des 2026 sore, walk-forward juga menjalankan SEMUA kombinasi `--grid` di tiap jendela uji (bukan hanya
yang terpilih) dan menyimpan return hariannya. Kegunaannya satu: menghitung Probability of Backtest Overfitting
(PBO, `pbo.py`), yang butuh return semua kombinasi pada rentang waktu yang sama.

- Cara kerja PBO: rentang uji dibagi 8 blok waktu. Untuk tiap cara memilih 4 blok (70 cara), kombinasi dengan
  Sharpe terbaik di 4 blok itu dicari, lalu dilihat peringkatnya di 4 blok sisanya. PBO = bagian dari 70 cara
  itu di mana sang juara jatuh ke separuh bawah.
- Cara baca: dekat 0 = kombinasi yang unggul di satu separuh waktu cenderung tetap unggul di separuh lain. Sekitar
  0,5 atau lebih = memilih parameter terbaik tidak lebih baik dari menebak, jadi hasil "parameter terbaik" mudah
  hanya kebetulan.
- Batasan: grid kecil (mis. 6 kombinasi) membuat angkanya kasar; kombinasi yang mirip satu sama lain membuat PBO
  tampak lebih buruk dari yang sebenarnya; PBO rendah tidak berarti strategi untung setelah biaya. PBO di sini
  DIAGNOSTIK: dicatat di isian `pbo` catatan dan tampil di laporan serta Strategy Detail, tetapi tidak mengubah
  putusan checklist.
- PBO kosong (bukan nol) bila grid hanya satu kombinasi, atau ada kombinasi yang sama sekali tidak berdagang di
  salah satu separuh sehingga Sharpe-nya tidak terdefinisi. Sebabnya ditulis di `pbo.reason`.
- Matriks itu tidak dipakai memilih parameter dan tidak mengubah hasil yang dilaporkan (tes memeriksa hasil
  dengan dan tanpa matriks sama persis). Walk-forward tetap dicatat sebagai 1 pengujian; backtest tambahannya
  dicatat di `n_grid_runs`. Tetapi melaporkan hasil satu kolom matriks sebagai hasil strategi berarti memilih
  setelah melihat data uji, dan harus dihitung sebagai pengujian sebanyak jumlah kombinasi.
- Saat holdout dibuka (`--open-holdout`), matriks tidak dibuat: hanya kombinasi terpilih yang boleh menyentuh
  holdout. Matikan secara manual dengan `--no-grid-returns` (catatan lalu tidak punya isian `pbo`).

## Test tracker

File `research/test_tracker.jsonl`: satu baris JSON per catatan, hanya ditambah, tidak pernah diubah.
Isi tiap baris: nomor, waktu, jenis, kelompok hipotesis, hipotesis, parameter, rentang data, jumlah trade,
biaya, metrik, p, checklist, dan apakah menyentuh holdout.

- Baris yang rusak menghentikan perintah. Melewatinya berarti jumlah pengujian terhitung kurang.
- Pengujian sebelum M4 dimasukkan sebagai catatan `legacy` dari `docs/PROGRESS.md`, supaya hitungannya tidak
  mulai dari nol.
- Mengedit atau menghapus baris secara manual merusak tujuan file ini.
- Sejak M5 ada jenis catatan `model_eval`: penilaian ketepatan model ML (tanpa trade, tanpa biaya). Tiap
  kandidat model dihitung 1 pengujian di kelompoknya. Lihat `docs/ML.md`.
- Sejak M6 ada tiga jenis dari live engine (`docs/LIVE_ENGINE.md`): `replay` (strategi dijalankan candle demi
  candle pada data tersimpan; 1 pengujian, isinya sama dengan catatan `backtest`), `paper` (sesi akun tiruan di
  data langsung; 1 pengujian, dicatat saat sesi dimulai dan tanpa hasil, hasilnya ada di folder sesi), dan
  `parity` (pemeriksaan mesin live engine terhadap backtest; hitungan 0, hanya memuat sama atau tidak dan
  jumlah trade).

## Arsip hasil per catatan

Sesudah catatan ditulis, `run_backtest.py` menyimpan arsip di `research/runs/<ID>/` dan mencetak satu baris
`Arsip: research/runs/T0000xx`. Lewati dengan `--no-archive`. Arsip dipakai untuk grafik kurva modal di Strategy
Detail, Monte Carlo (daftar trade), dan portofolio atau PBO (return harian). Arsip ikut di-commit, jadi isinya
dibuat kecil:

- `trades.parquet`: semua kolom trade dari mesin; walk-forward menambah kolom `fold`.
- `equity.parquet`: titik awal (waktu mulai, ekuitas awal) lalu ekuitas terakhir tiap hari UTC (`time_ms`,
  `equity`). Untuk walk-forward, waktu mulai adalah awal jendela uji pertama.
- `meta.json`: nomor, strategi, jenis, jumlah trade, ekuitas awal dan akhir, biaya total, return bersih, tanda
  holdout, versi skema, sha256 tiap parquet, dan waktu dibuat.
- `grid_returns.parquet` (hanya walk-forward yang membuat matriks grid): return harian semua kombinasi di tiap
  jendela uji. Kolom `fold`, `time_ms` (awal hari UTC), lalu `c000`, `c001`, dan seterusnya; parameter tiap kolom
  ada di `meta.json` bagian `grid`. Arsip lama tanpa berkas ini tetap sah. `--rearchive` membangun ulang matriks
  bila catatannya punya isian `pbo`, dan menolak menyimpan bila PBO hasil ulang berbeda dari catatan.

Arsip ditulis ke folder sementara lalu di-rename, dan isinya harus cocok dengan catatannya: jumlah trade sama
persis; ekuitas akhir, biaya, dan return bersih paling beda selisih pembulatan float. Arsip yang sudah ada tidak
ditimpa. Saat dibaca (`archive.load_run`), sha256, skema, dan kolom diperiksa; arsip yang menyentuh holdout hanya
dibaca dengan `allow_holdout=True`. Bila arsip gagal disimpan (termasuk disk penuh), kode keluarnya 1 dan
catatannya tetap berlaku; pesannya menyebut nomor catatan dan perintah `--rearchive` untuk mengulang.

- Waktu isi diperiksa saat simpan dan saat baca: `touches_holdout` harus `true`/`false` persis, semua `time_ms`
  kurva dan `signal_time`/`entry_time`/`exit_time` trade harus di dalam `[data_start, data_end)` catatan, dan
  arsip bertanda `false` tidak boleh bersinggungan dengan holdout proyek (`check_range` dengan `PROJECT_HOLDOUT`).
- Folder tujuan hanya ditimpa bila berisi tiga berkas arsip saja; folder dengan berkas lain, file biasa, atau
  tracker di dalamnya ditolak. Bila penggantian gagal di langkah akhir, arsip lama dipulihkan.
- Skema 2 (sekarang) menyimpan `data_start`/`data_end` di `meta.json`. Arsip skema 1 ditolak saat dibaca; buat
  ulang dengan `--rearchive ID --overwrite-archive`.

Sejak arsip ada, catatan baru juga menyimpan isian yang dibutuhkan untuk mengulang pengujian: `filters`,
`max_hold_bars`, `load_start`/`load_end` (rentang muat), `train_days`/`test_days`/`step_days`/`anchored`
(walk-forward), serta `git_commit` dan `git_dirty` (kosong bila git tidak bisa dibaca).

### Arsip untuk catatan lama: `--rearchive`

    python scripts/run_backtest.py --rearchive T000016 --step 0.001 --min-qty 0.001 --min-notional 50

Ini REPRODUKSI, bukan pengujian baru: pengujiannya dijalankan ulang dengan isian catatan, tidak ada catatan baru
yang ditulis, dan hitungan pengujian tidak bertambah. Hasilnya dicocokkan dengan catatan, yaitu angka ringkas di
atas, penolakan risk engine, dan untuk walk-forward juga parameter terpilih dan jumlah trade per lipatan. Bila ada
satu saja yang tidak cocok, perintah gagal (kode 2), perbedaannya dicetak, dan tidak ada yang disimpan.

Strategi, parameter atau grid, lipatan, risiko, biaya, funding, ekuitas awal, dan timeframe diambil dari catatan;
mengisinya di baris perintah ditolak. Catatan lama tidak menyimpan semua isian, jadi untuk catatan lama:

- Aturan bursa wajib diisi seperti jalur biasa (`--filters-file`, atau `--step --min-qty --min-notional`;
  `--tick` bawaan 0.1). `--max-hold-bars` bawaan kosong, sama seperti jalur biasa.
- Rentang muat backtest = `data_start` sampai sehari sebelum `data_end`. Rentang muat walk-forward = awal latih
  lipatan pertama sampai sehari sebelum akhir uji lipatan terakhir; data sesudahnya tidak memengaruhi hasil
  karena sinyal tidak memakai masa depan. `--start`/`--end` bisa menimpanya, tetapi awal data harus tetap sama
  dengan catatan (ATR dan indikator lain bergantung pada titik awal data), akhir data backtest harus sama dengan
  `data_end`, dan data walk-forward harus mencakup sampai akhir uji lipatan terakhir. `--no-archive` ditolak.
- Lipatan dibangun dari tanggal per lipatan di catatan, dengan akhir latih = awal uji (CLI tidak punya jeda).
- Versi kode dan isi data store tidak tercatat di catatan lama. Bila salah satunya berubah, reproduksi tidak
  cocok dan arsip tidak dibuat.

Catatan yang menyentuh holdout tidak bisa dibuat ulang lewat `--rearchive`. Arsip yang sudah ada hanya diganti
dengan `--overwrite-archive`.

## Holdout

Holdout (1 Mei–25 Des 2026) dijaga di tiga tempat: saat membaca candle, di mesin backtest, dan di walk-forward.
Tanpa izin, ketiganya menolak dengan pesan yang jelas.

Izin hanya bisa didapat dari `TestTracker.open_holdout`, yang menulis catatan pembukaan lebih dulu baru memberi
izin. Dari perintah:

```bash
python scripts/run_backtest.py ... --start 2026-05-01 --end 2026-12-25 \
    --open-holdout --holdout-reason "Evaluasi final strategi X setelah lolos validasi"
```

Lakukan hanya untuk evaluasi final, satu kali per strategi, dan salin hasilnya ke `docs/PROGRESS.md`.
Pembukaan tetap tercatat walaupun pengujiannya kemudian gagal jalan.

## Menambah strategi

Strategi adalah fungsi murni `(candle, parameter) -> tabel sinyal`, didaftarkan dengan `register_strategy`.
Contoh: `_2_strategy/strategies/reference.py`. Tabel sinyal punya satu baris per candle:

| Kolom | Isi |
|---|---|
| `side` | 1 = buka LONG, −1 = buka SHORT, 0 = tidak ada |
| `stop` | Harga stop loss; wajib ada saat `side` bukan 0 |
| `take_profit` | Harga ambil untung; boleh kosong |
| `exit_long`, `exit_short` | True = tutup posisi yang sedang terbuka |

Baris t hanya boleh memakai data sampai candle t. Pakai fungsi batch dari registry indikator (M2) supaya
nilainya sama dengan yang nanti dihitung live. Setiap strategi terdaftar otomatis ikut tes look-ahead.

Dua strategi yang ada sekarang hanya acuan untuk menguji mesin, bukan rekomendasi:

- `donchian_breakout`: masuk searah saat harga tutup menembus level tertinggi atau terendah N candle terakhir.
- `random_entry`: masuk acak. Pembanding: tanpa keunggulan, hasil bersihnya harus mendekati minus biaya.

Ditambah sesudah M4 (lihat `docs/METHOD_LIBRARY.md`): `tsmom`, lalu `meta_tsmom` dan `meta_donchian` (sinyal
strategi dasar disaring model). `random_entry` juga sudah dijalankan walk-forward pada rentang yang sama dengan
strategi lain (T000017: 687 trade, +2,94%, p = 0,40), jadi ada pembanding acak yang setara.

## Batasan yang perlu diketahui

- Tidak dimodelkan: order terisi sebagian, antrean order limit, likuidasi, dan dampak order sendiri ke harga.
- Funding tidak dihitung secara bawaan (`--funding none`). Sejak 30 Des 2026 sore tersedia `--funding historical`
  (tarif dan waktu sebenarnya dari store, lihat [DATA_FUNDING.md](DATA_FUNDING.md)) dan `--funding fixed
  --funding-pct` (satu tarif tetap). Semua catatan sampai T000019 dijalankan TANPA funding; posisi yang dipegang
  lama di futures tampak sedikit lebih baik atau lebih buruk dari kenyataan. Pembayaran dihitung dari harga buka
  candle, bukan harga mark bursa.
- Urutan gerak harga di dalam satu candle tidak diketahui. Stop didahulukan dari take profit (merugikan
  strategi); take profit terisi tepat di harganya lalu digeser slippage.
- Drawdown dan batas rugi harian diperiksa di tutup candle, bukan di setiap perubahan harga di dalam candle.
- Aturan ukuran order bursa hari ini dipakai untuk seluruh sejarah. Aturan lama bisa berbeda.
- Timeframe yang tidak membagi habis 1.440 menit (misalnya 45) tidak sejajar dengan awal hari 08.00 WITA.
- Uji look-ahead hanya memeriksa titik potong yang dicoba. Lulus uji bukan bukti mutlak.
- Hasil backtest adalah simulasi masa lalu. Ini bukan janji hasil di masa depan.

## Pengujian yang dijalankan di M4

Hipotesis di bawah ditulis dan di-commit sebelum perintahnya dijalankan. Hasilnya ditambahkan sesudahnya, apa
adanya. Semua memakai BTCUSDT futures, ekuitas awal 10.000 USDT (asumsi), aturan risiko bawaan `RiskConfig`,
fee 0,05% dan slippage 0,02% per sisi, funding tidak dihitung, dan aturan bursa hasil pembacaan pemilik pada
29 Des 2026 (step 0,001, minimum qty 0,001, minimum notional 50). Holdout tidak dibuka.

### Pengujian 1: pembanding acak (memeriksa mesin, bukan mencari untung)

- Perintah: `random_entry`, 60 menit, 1 Jan 2024–30 Apr 2026, parameter bawaan, `--max-hold-bars 24`.
- Kelompok: `pembanding acak`.
- Hipotesis: masuk acak tidak punya keunggulan, jadi rata-rata hasil bersih per trade negatif dan kira-kira
  sebesar biaya. Bila hasilnya untung secara meyakinkan (p di bawah 0,05), mesin backtest dicurigai salah.
- Kriteria lulus sebagai strategi: checklist LAYAK. Perkiraan sebelum diuji: gagal.

### Pengujian 2: walk-forward breakout Donchian 60 menit

- Perintah: `donchian_breakout`, 60 menit, 1 Jan 2020–30 Apr 2026, walk-forward latih 365 hari dan uji 90 hari,
  grid `entry_period` 24, 48, 96 dan `atr_mult` 2, 3 (6 kombinasi), `exit_period` 12, pemilihan menurut return
  bersih, minimal 30 trade di jendela latih.
- Kelompok: `setup 1 jam` (sama dengan 5 keluarga setup 1 jam di riset lama, supaya koreksinya ikut
  menghitung yang sudah pernah dicoba).
- Hipotesis: breakout Donchian 60 menit dengan parameter pilihan walk-forward menghasilkan rata-rata return
  bersih per trade di atas nol setelah biaya.
- Kriteria lulus: p terkoreksi di bawah 0,05, minimal 30 trade, minimal 2/3 tahun positif.
- Perkiraan sebelum diuji: gagal, karena riset lama tidak menemukan setup 1 jam yang menutup biaya 0,1%.

### Hasil

Dijalankan 29 Des 2026, masing-masing satu kali, sesudah hipotesis di atas di-commit (commit `72b277d`).
Keduanya gagal, sesuai perkiraan. Tidak ada angka di bawah yang berarti strategi ini menguntungkan. Semua
angka juga tersimpan di `research/test_tracker.jsonl` (catatan `T000005` dan `T000006`).

| | Pengujian 1: masuk acak | Pengujian 2: walk-forward Donchian |
|---|---|---|
| Catatan tracker | T000005 | T000006 |
| Rentang yang dinilai (UTC) | 1 Jan 2024–30 Apr 2026 | 31 Des 2020–4 Mar 2026 (21 jendela uji 90 hari) |
| Candle 60 menit | 20.424 | 45.360 |
| Jumlah trade | 72 | 637 |
| Ekuitas awal ke akhir | 10.000 ke 9.423,35 (−5,77%) | 10.000 ke 7.902,80 (−20,97%) |
| Untung rugi kotor (sebelum biaya) | −251,43 | −123,03 |
| Biaya total | 325,21 (fee 232,30; slippage 92,92) | 1.974,18 (fee 1.410,13; slippage 564,05) |
| Untung rugi bersih | −576,65 | −2.097,20 |
| Trade menang | 37,5% | 29,5% |
| Rata-rata per trade | −0,081% ekuitas (−0,163 R) | −0,034% ekuitas (−0,071 R) |
| Profit factor | 0,72 | 0,86 |
| Drawdown terdalam | 10,42% | 24,06% |
| Uji t return per trade | t = −1,16; p = 0,8745 | t = −1,15; p = 0,8757 |
| Jumlah pengujian di kelompok | 1 | 6 (5 dari riset lama + 1) |
| Jumlah pengujian di seluruh tracker | 2.629 | 2.630 |
| p terkoreksi (kelompok) | 0,8745 | 1,0000 |
| Deflated Sharpe Ratio | 0,085 | 0,011 |
| Sinyal ditolak risk engine | 343 dari 415 (semua `KILL_SWITCH`) | 0 dari 637 |
| Kill switch | aktif 19 Jun 2024 17.59 UTC | tidak aktif di lipatan mana pun |
| Checklist | gagal: signifikan, stabil (hanya 1 tahun); peringatan: trade sedikit | gagal: signifikan, stabil (3 dari 7 tahun positif) |
| Kesimpulan | BELUM LAYAK | BELUM LAYAK |

Pengujian ketiga (walk-forward `tsmom`, catatan `T000016`, 30 Des 2026) ditulis di `docs/METHOD_LIBRARY.md`:
681 trade, biaya 2.464,76 USDT, hasil bersih +21,78%, p terkoreksi 1,0, putusan BELUM LAYAK.

Catatan pengujian 1 (masuk acak):

- Rugi, seperti yang diharapkan dari strategi tanpa keunggulan. Biaya per trade rata-rata 4,52 USDT; rugi
  kotor per trade 3,49 USDT tidak bisa dibedakan dari nol (72 trade terlalu sedikit untuk itu).
- Drawdown 10% tercapai pada 19 Jun 2024, kill switch mengunci, dan 343 sinyal sesudahnya ditolak. Jadi
  pengujian ini praktis hanya menilai lima setengah bulan pertama, dan semua trade jatuh di tahun 2024.
  Sebagai pemeriksaan mesin hasilnya lemah: ia tidak menemukan untung palsu, tetapi belum membuktikan bahwa
  rata-rata rugi sama dengan biaya. Pemeriksaan yang lebih kuat ada di tes (trade dihitung tangan).
- Ini juga memperlihatkan perilaku kill switch di backtest: sekali aktif, tidak ada yang meresetnya.

Catatan pengujian 2 (walk-forward Donchian):

- Sebelum biaya hasilnya hampir nol (−123 USDT dari 637 trade). Biaya 1.974 USDT yang membuatnya rugi 21%.
  Ini searah dengan riset lama: setup 1 jam tidak menutup biaya 0,1% pulang pergi.
- 126 backtest dijalankan di jendela latih untuk memilih parameter (6 kombinasi kali 21 lipatan). Yang
  dihitung sebagai pengujian hanya 1, karena angka di atas seluruhnya dari jendela uji.
- Jendela uji terakhir berakhir 4 Mar 2026. Sisa data 5 Mar–30 Apr 2026 tidak cukup untuk satu jendela 90
  hari, jadi tidak dinilai.
- Drawdown 24% melebihi batas kill switch 10% karena kill switch direset di awal tiap lipatan dan tidak ada
  lipatan yang drawdown-nya mencapai 10% sendirian (terdalam 9,98%, lipatan mulai 19 Jun 2023). Di akun
  sungguhan kill switch akan aktif jauh lebih awal dan berhenti di sekitar −10%.

Per tahun, pengujian 2 (tahun dari waktu masuk trade, UTC):

| Tahun | Trade | Bersih (USDT) | Rata-rata per trade | Menang | Biaya (USDT) |
|---|---|---|---|---|---|
| 2020 | 1 | −49,65 | −0,496% | 0,0% | 2,42 |
| 2021 | 169 | −1.410,24 | −0,088% | 26,6% | 407,14 |
| 2022 | 91 | −306,91 | −0,038% | 34,1% | 247,32 |
| 2023 | 113 | 36,74 | 0,010% | 25,7% | 546,02 |
| 2024 | 114 | 168,42 | 0,020% | 36,8% | 290,92 |
| 2025 | 129 | −557,29 | −0,051% | 27,1% | 428,50 |
| 2026 | 20 | 21,72 | 0,017% | 30,0% | 51,86 |

Per lipatan, pengujian 2: 9 dari 21 jendela uji berakhir positif. Terbaik +10,11% (mulai 21 Des 2022),
terburuk −6,16% (mulai 31 Mar 2021). Parameter terpilih berganti-ganti antara `entry_period` 48 dan 96 dan
`atr_mult` 2 dan 3; `entry_period` 24 tidak pernah terpilih. Rincian tiap lipatan ada di catatan `T000006`.
