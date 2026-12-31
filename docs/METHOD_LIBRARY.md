# Method Library (M9)

Daftar metode yang dipakai atau direncanakan di Numora Quant: untuk apa, cara membaca keluarannya, batasannya,
data yang dibutuhkan, dan statusnya. Sumbernya satu: `numora_quant/_quant_core_calculation/_2_strategy/methods/catalog.py`.
Layar (sub-tab Metode di `http://localhost:3000/terminal/strategy_n_risk`) dan dokumen ini memakai teks yang sama.

Tidak ada metode di sini yang diklaim menguntungkan. Hasil uji strategi ada di `research/test_tracker.jsonl`
dan di sub-tab Daftar dan Detail.

## Arti status

| Status | Arti |
| --- | --- |
| TERSEDIA | Kodenya ada di repo dan punya tes. Tidak berarti menguntungkan, dan tidak berarti sudah dinilai pada data asli |
| RENCANA | Data sudah ada, kodenya belum ditulis |
| BUTUH DATA | Perlu data publik yang belum ada di parquet store |
| BLOCKED | Perlu data tick, order book, atau opsi. Tetap BLOCKED sampai datanya ada |

Putusan uji (LAYAK atau BELUM LAYAK) hanya ada untuk metode yang berupa strategi, dan berasal dari checklist
di test tracker. Metode lain adalah alat bantu (label, validasi, tebakan volatilitas) yang tidak menghasilkan
trade sendiri. Bila test tracker gagal dibaca, putusan uji ditulis "Tidak diketahui", bukan "Belum pernah
diuji".

## Arti tier

Pembagian tier adalah ASUMSI proyek (prompt induk menyebut "Tier 1 sampai 5" tanpa mendefinisikannya). Makin
tinggi tier, makin banyak data atau aset yang dibutuhkan.

| Tier | Isi | Keterangan | Jumlah metode |
| --- | --- | --- | --- |
| 1 | Satu aset, candle yang sudah ada | Cukup candle 1 menit BTCUSDT yang sudah tersimpan. | 8 |
| 2 | Satu aset, bentuk sesi dan rezim | Data yang sama, tetapi hitungannya lebih berat atau lebih sulit dibaca. | 3 |
| 3 | Butuh data publik tambahan | Butuh data publik di luar candle, misalnya riwayat funding. | 1 |
| 4 | Banyak aset dan portofolio | Butuh candle lebih dari satu aset, atau kurva modal beberapa strategi. | 2 |
| 5 | Tick, order book, dan opsi | Butuh data yang tidak dimiliki proyek. Statusnya BLOCKED sampai data ada. | 3 |

Jumlah: 17 metode. Tersedia 11, rencana 1, butuh data 2, blocked 3.

## Daftar metode

Cara baca: satu baris = satu metode, urut tier. Status menyatakan keadaan kode, bukan mutu hasil.

| Tier | Metode | Kelompok | Status | Yang belum ada |
| --- | --- | --- | --- | --- |
| 1 | Time series momentum (TSMOM) (`tsmom`) | Sinyal | TERSEDIA | - |
| 1 | Triple barrier (label tiga batas) (`triple_barrier`) | Label | TERSEDIA | - |
| 1 | Meta-labeling (`meta_labeling`) | Label | TERSEDIA | - |
| 1 | Purged k-fold dengan embargo (`purged_cv`) | Validasi | TERSEDIA | - |
| 1 | GARCH(1,1) (`garch`) | Volatilitas | TERSEDIA | - |
| 1 | HAR (rata-rata harian, mingguan, bulanan) (`har`) | Volatilitas | TERSEDIA | - |
| 1 | Deflated Sharpe Ratio (`deflated_sharpe`) | Validasi | TERSEDIA | - |
| 1 | Peluang overfitting backtest (PBO) (`pbo`) | Validasi | TERSEDIA | - |
| 2 | Rezim volatilitas (HMM) (`hmm_regime`) | Rezim | TERSEDIA | - |
| 2 | Batas atas range (conformal) (`conformal`) | Volatilitas | TERSEDIA | - |
| 2 | Jarak Wasserstein pada profile (`wasserstein_profile`) | Rezim | TERSEDIA | - |
| 3 | Carry dan basis (funding) (`carry_basis`) | Sinyal | RENCANA | Strategi carry belum ditulis, mesin backtest belum mendukung dua kaki, dan premium index belum diunduh. |
| 4 | Pairs trading dengan Kalman filter (`pairs_kalman`) | Sinyal | BUTUH DATA | Store hanya berisi BTCUSDT, dan mesin backtest belum mendukung dua aset sekaligus. |
| 4 | HRP dan Markowitz (bobot portofolio) (`hrp_markowitz`) | Portofolio | TERSEDIA | - |
| 5 | VPIN (toksisitas aliran order) (`vpin`) | Aliran order | BLOCKED | Store hanya punya aggTrades 2 hari. Tetap BLOCKED sampai riwayat tick tersedia. |
| 5 | Order book imbalance (`order_book_imbalance`) | Aliran order | BLOCKED | Proyek tidak punya riwayat order book. Tetap BLOCKED sampai data ada. |
| 5 | Gamma exposure (`gamma_exposure`) | Aliran order | BLOCKED | Data opsi yang ada hanya arsip Binance 18 Mei sampai 23 Okt 2023 (sekitar 5 bulan, sebagian kecil pasar opsi BTC), dipakai untuk dilihat di chart Simulasi. Terlalu pendek untuk diuji; tetap BLOCKED. |

## Rincian tiap metode

### Time series momentum (TSMOM)

- Tier 1, kelompok Sinyal, status TERSEDIA.
- Kegunaan: Aturan ikut tren paling sederhana: LONG bila return N candle terakhir positif, SHORT bila negatif. Dipakai sebagai strategi acuan ikut tren; strategi tren lain harus lebih baik dari ini.
- Cara baca: Lihat hasil walk-forward di sub-tab Detail: jumlah trade, biaya, hasil bersih, dan putusan checklist. Satu sinyal berarti tanda momentum baru saja berubah.
- Batasan: Saat harga bolak-balik di sekitar titik awal, sinyal sering berganti dan tiap pergantian membayar biaya. Versi ini memakai stop ATR dan satu aset, jadi tidak sama dengan makalah aslinya (banyak aset, tanpa stop, diseimbangkan tiap bulan). Bukti di literatur juga diperdebatkan. Diuji dua kali, keduanya BELUM LAYAK: T000016 tanpa funding (+21,78%, 681 trade) dan T000020 dengan funding historis (+17,94%, 680 trade, funding 357,83 USDT, p terkoreksi 1,0, PBO 0,63).
- Data: Candle futures BTCUSDT (sudah ada).
- Nama strategi: `tsmom` (dipakai di `--strategy`).
- Kode: `numora_quant/_quant_core_calculation/_2_strategy/strategies/tsmom.py`
- Tes: `numora_quant/_quant_core_calculation/_2_strategy/tests/test_strategy_tsmom.py`
- Rujukan: Moskowitz, Ooi, Pedersen (2012), Time series momentum, Journal of Financial Economics 104(2). <https://w4.stern.nyu.edu/facdir/lpederse/papers/TimeSeriesMomentum.pdf>
- Rujukan: Kritik: Huang, Li, Wang, Zhou (2020), Time series momentum: Is it there?, Journal of Financial Economics 135(3). <https://ink.library.smu.edu.sg/lkcsb_research/6521/>

### Triple barrier (label tiga batas)

- Tier 1, kelompok Label, status TERSEDIA.
- Kegunaan: Memberi jawaban untuk tiap sinyal: target tercapai dulu (1), stop tersentuh dulu (-1), atau waktu habis (0). Jawaban ini bahan latihan model ML, pengganti label 'naik atau turun N candle lagi'.
- Cara baca: Kolom label berisi 1, -1, atau 0; kolom ret berisi hasil searah sinyal sebelum biaya. Baris dengan resolved False belum diketahui hasilnya dan tidak boleh dipakai melatih.
- Batasan: Label memakai data masa depan, jadi hanya untuk melatih dan menilai, tidak boleh menjadi fitur. Label yang rentangnya tumpang tindih saling membocorkan jawaban; bagi datanya dengan purged k-fold. Hasil belum dipotong biaya.
- Data: Candle (sudah ada) dan daftar sinyal dari strategi apa pun.
- Kode: `numora_quant/_quant_core_calculation/_2_strategy/methods/triple_barrier.py`
- Tes: `numora_quant/_quant_core_calculation/_2_strategy/tests/test_methods_triple_barrier.py`
- Rujukan: López de Prado (2018), Advances in Financial Machine Learning, Wiley, bab 3 bagian 3.4. <https://www.wiley.com/en-us/Advances+in+Financial+Machine+Learning-p-9781119482086>

### Meta-labeling

- Tier 1, kelompok Label, status TERSEDIA. Strategi: `meta_impas_tsmom` (juga `meta_impas_donchian`, `meta_tsmom`, `meta_donchian`).
- Kegunaan: Model kedua yang tidak menebak arah. Arah tetap dari strategi; model kedua hanya menjawab 'sinyal ini diambil atau dilewati'. Tujuannya membuang sinyal yang cenderung gagal.
- Cara baca: Model memberi peluang 'trade ini untung setelah biaya' untuk tiap sinyal strategi dasar. Rancangan pertama (meta_tsmom, meta_donchian) membatalkan sinyal bila peluang di bawah 0,5. Rancangan kedua (meta_impas_tsmom, meta_impas_donchian) memakai ambang titik impas yang dihitung dari hasil latih: rugi rata-rata dibagi (untung rata-rata + rugi rata-rata); menang 3 banding kalah 1 berarti ambang 0,25. Bandingkan dengan strategi dasar pada rentang dan biaya yang sama.
- Batasan: Sudah diuji sekali untuk tiap strategi dasar (T000018 di atas tsmom, T000019 di atas donchian_breakout) dan tidak membantu: model membatalkan hampir semua sinyal, sehingga hanya 43 dan 15 trade yang tersisa dan 17 dari 21 jendela uji tidak berdagang. Penyebabnya: strategi ikut tren hanya menang sekitar 1 dari 4 trade, jadi peluang menang jarang melewati 0,5, padahal hasilnya datang dari sedikit trade besar. Rancangan kedua (ambang titik impas, funding historis) juga BELUM LAYAK: T000022 di atas tsmom +24,23% dari 531 trade (tsmom pada biaya sama, T000020: +17,94% dari 680 trade), T000023 di atas donchian_breakout -6,62% dari 631 trade (dasarnya, T000021: -24,80%). p terkoreksi keduanya 1,0 dan PBO 0,64 dan 0,67, jadi selisih itu belum bisa dibedakan dari kebetulan. Pemilik memutuskan berhenti di sini (30 Des 2026): tidak ada rancangan ketiga pada data ini, karena tiap rancangan baru menambah jumlah pengujian dan bukti baru hanya bisa datang dari data sesudah 25 Des 2026. Strategi dasar yang rugi tidak otomatis menjadi untung.
- Data: Candle (sudah ada), sinyal strategi, dan fitur yang hanya memakai data sampai saat sinyal.
- Kode: `numora_quant/_quant_core_calculation/_2_strategy/methods/triple_barrier.py`
- Kode: `numora_quant/_quant_core_calculation/_2_strategy/methods/purged_cv.py`
- Kode: `numora_quant/_quant_core_calculation/_2_strategy/methods/meta_model.py`
- Kode: `numora_quant/_quant_core_calculation/_2_strategy/strategies/meta_filter.py`
- Tes: `numora_quant/_quant_core_calculation/_2_strategy/tests/test_methods_triple_barrier.py`
- Tes: `numora_quant/_quant_core_calculation/_2_strategy/tests/test_meta_model.py`
- Rujukan: López de Prado (2018), Advances in Financial Machine Learning, Wiley, bab 3 bagian 3.6 dan 3.7. <https://www.wiley.com/en-us/Advances+in+Financial+Machine+Learning-p-9781119482086>
- Rujukan: Joubert (2022), Meta-Labeling: Theory and Framework, Journal of Financial Data Science 4(3). <https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4032018>

### Purged k-fold dengan embargo

- Tier 1, kelompok Validasi, status TERSEDIA.
- Kegunaan: Membagi data latih dan uji untuk model ML tanpa kebocoran: baris latih yang rentang labelnya bersinggungan dengan baris uji dibuang, lalu ada jeda (embargo) sesudah blok uji.
- Cara baca: Hasilnya pasangan nomor baris latih dan uji. overlap_count harus 0: tidak ada label latih yang berbagi candle dengan label uji.
- Batasan: Ini pembagi data untuk memilih model, bukan simulasi trading: data latih bisa berasal dari masa sesudah blok uji. Penilaian akhir tetap harus walk-forward. Makin panjang label, makin banyak baris terbuang.
- Data: Rentang tiap label (dari label_spans).
- Kode: `numora_quant/_quant_core_calculation/_2_strategy/methods/purged_cv.py`
- Tes: `numora_quant/_quant_core_calculation/_2_strategy/tests/test_methods_purged_cv.py`
- Rujukan: López de Prado (2018), Advances in Financial Machine Learning, Wiley, bab 7 bagian 7.4. <https://www.wiley.com/en-us/Advances+in+Financial+Machine+Learning-p-9781119482086>

### GARCH(1,1)

- Tier 1, kelompok Volatilitas, status TERSEDIA.
- Kegunaan: Menebak besar gerak harga periode berikutnya dari gerak terakhir dan tebakan sebelumnya. Dipakai sebagai pembanding wajib: model volatilitas lain harus lebih baik dari ini pada data yang sama.
- Cara baca: Keluarannya varians; akarnya adalah volatilitas per periode dalam satuan return (0,03 berarti 3%). alpha + beta mendekati 1 berarti volatilitas tinggi bertahan lama.
- Batasan: Hanya menebak besar gerak, bukan arah. Baru bereaksi SESUDAH gerak besar terjadi dan menganggap return normal, padahal kripto sering bergerak ekstrem. BELUM dinilai pada data asli proyek dan belum masuk perbandingan di tab ML.
- Data: Deret return dari candle (sudah ada).
- Kode: `numora_quant/_quant_core_calculation/_2_strategy/methods/garch.py`
- Tes: `numora_quant/_quant_core_calculation/_2_strategy/tests/test_methods_garch.py`
- Rujukan: Bollerslev (1986), Generalized autoregressive conditional heteroskedasticity, Journal of Econometrics 31(3). <https://econpapers.repec.org/article/eeeeconom/v_3a31_3ay_3a1986_3ai_3a3_3ap_3a307-327.htm>
- Rujukan: Hansen, Lunde (2005), A forecast comparison of volatility models: does anything beat a GARCH(1,1)?, Journal of Applied Econometrics 20(7). <https://onlinelibrary.wiley.com/doi/10.1002/jae.800>

### HAR (rata-rata harian, mingguan, bulanan)

- Tier 1, kelompok Volatilitas, status TERSEDIA.
- Kegunaan: Menebak range sesi berikutnya dari rata-rata range 1, 5, dan 22 sesi terakhir. Pembanding wajib yang sudah dipakai di penilaian M5.
- Cara baca: Keluarannya tebakan log range sesi berikutnya. Hasil penilaiannya ada di docs/ML.md.
- Batasan: Versi proyek ini memakai range harian (high dibagi low), BUKAN realized volatility dari return 5 menit seperti makalah aslinya. Hanya menebak besar gerak, bukan arah.
- Data: Sesi harian dari candle (sudah ada).
- Kode: `numora_quant/_quant_core_calculation/_1_data_n_research/analytics/ml/baselines.py`
- Tes: `numora_quant/_quant_core_calculation/_1_data_n_research/tests/test_ml_models.py`
- Dokumen: `docs/ML.md`
- Rujukan: Corsi (2009), A Simple Approximate Long-Memory Model of Realized Volatility, Journal of Financial Econometrics 7(2). <https://academic.oup.com/jfec/article/7/2/174/856522>

### Deflated Sharpe Ratio

- Tier 1, kelompok Validasi, status TERSEDIA.
- Kegunaan: Menjawab: seberapa besar peluang Sharpe strategi ini melebihi Sharpe terbaik yang wajar muncul karena kebetulan dari sekian percobaan dalam satu keluarga pengujian. Dengan satu percobaan, patokannya nol. Sudah dihitung di tiap laporan backtest.
- Cara baca: Angka 0 sampai 1. Di atas 0,95 baru meyakinkan. Makin banyak pengujian dalam keluarga yang sama, makin tinggi patokannya dan makin sulit angka ini tinggi.
- Batasan: Yang dihitung adalah jumlah pengujian keluarga itu, bukan seluruh tracker; percobaan yang tidak dicatat membuat angkanya terlalu bagus. Putusan checklist memakai koreksi Bonferroni, bukan angka ini.
- Data: Return harian hasil backtest dan jumlah pengujian keluarganya di tracker (sudah ada).
- Kode: `numora_quant/_quant_core_calculation/_3_backtest_n_optimizing/stats.py`
- Tes: `numora_quant/_quant_core_calculation/_3_backtest_n_optimizing/tests/test_bars_stats_metrics.py`
- Rujukan: Bailey, López de Prado (2014), The Deflated Sharpe Ratio, Journal of Portfolio Management 40(5). <https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2460551>

### Peluang overfitting backtest (PBO)

- Tier 1, kelompok Validasi, status TERSEDIA.
- Kegunaan: Menaksir peluang kombinasi parameter terbaik di data latih ternyata di bawah rata-rata pada data sesudahnya. Pelengkap walk-forward dan Deflated Sharpe. Walk-forward sekarang menyimpan return harian semua kombinasi grid di jendela uji (`grid_returns.parquet`) dan mencatat PBO-nya; angkanya tampil di sub-tab Detail, bagian Signifikansi.
- Cara baca: Angka 0 sampai 1, makin kecil makin baik. Sekitar 0,5 berarti memilih kombinasi terbaik di data latih tidak lebih baik dari menebak; di atas 0,5 berarti pemilihan itu justru merugikan di data sesudahnya. Kemiringan negatif berarti makin bagus di data latih, makin buruk sesudahnya.
- Batasan: Hanya diagnostik: tidak mengubah putusan dan tidak menambah hitungan pengujian. Catatan sampai T000019 tidak menyimpan return semua kombinasi, jadi PBO-nya kosong. Dengan 6 kombinasi dan 8 blok angkanya kasar (70 pembagian). PBO rendah tidak berarti strategi layak setelah biaya: donchian_breakout (T000021) PBO 0,14 tetapi semua kombinasinya rugi. Membuang kombinasi yang kalah membuat angkanya terlalu bagus. Tidak dibuat saat holdout dibuka.
- Data: Return harian tiap kombinasi grid di jendela uji (diarsipkan sejak T000020).
- Kode: `numora_quant/_quant_core_calculation/_3_backtest_n_optimizing/pbo.py`
- Tes: `numora_quant/_quant_core_calculation/_3_backtest_n_optimizing/tests/test_pbo.py`
- Rujukan: Bailey, Borwein, López de Prado, Zhu (2017), The probability of backtest overfitting, Journal of Computational Finance 20(4). <https://doi.org/10.21314/JCF.2016.322>

### Rezim volatilitas (HMM)

- Tier 2, kelompok Rezim, status TERSEDIA.
- Kegunaan: Mengelompokkan sesi menjadi rezim tenang dan ramai dari range yang sudah dinormalkan terhadap nama hari. Dipakai sebagai konteks, misalnya memperlebar stop saat rezim ramai.
- Cara baca: Peluang tiap rezim untuk sesi berikutnya. Hasil penilaiannya ada di docs/ML.md.
- Batasan: Rezim menggambarkan besar gerak, bukan arah. Tanpa normalisasi nama hari, model hanya memisahkan akhir pekan dari hari kerja. Rezim baru terlihat jelas sesudah beberapa sesi berjalan.
- Data: Sesi harian dari candle (sudah ada).
- Kode: `numora_quant/_quant_core_calculation/_1_data_n_research/analytics/ml/hmm.py`
- Tes: `numora_quant/_quant_core_calculation/_1_data_n_research/tests/test_ml_models.py`
- Dokumen: `docs/ML.md`

### Batas atas range (conformal)

- Tier 2, kelompok Volatilitas, status TERSEDIA.
- Kegunaan: Mengubah tebakan range menjadi batas atas dengan tingkat keyakinan tertentu, tanpa menganggap bentuk sebaran tertentu. Berguna untuk jarak stop dan target area harga.
- Cara baca: Batas 90% berarti: dari pengalaman, range sesi berada di bawah batas ini kira-kira 9 dari 10 kali. Cakupan yang benar-benar terjadi ada di docs/ML.md.
- Batasan: Cakupan bisa meleset saat pasar berubah cepat. Hanya besar gerak, bukan arah.
- Data: Tebakan range dan range yang terjadi (sudah ada).
- Kode: `numora_quant/_quant_core_calculation/_1_data_n_research/analytics/ml/conformal.py`
- Tes: `numora_quant/_quant_core_calculation/_1_data_n_research/tests/test_ml_models.py`
- Dokumen: `docs/ML.md`

### Jarak Wasserstein pada profile

- Tier 2, kelompok Rezim, status TERSEDIA.
- Kegunaan: Mengukur seberapa mirip bentuk Volume Profile dua sesi: berapa banyak volume yang harus 'dipindahkan' dan sejauh apa. Dipakai untuk mencari sesi lampau yang mirip sesi sekarang dan untuk menandai sesi yang bentuknya tidak biasa. Tampil di Research, tab Machine Learning, halaman Kemiripan profil (alat penelitian; tidak dipakai di Execution atau Strategy).
- Cara baca: Angka 0 berarti bentuk sama, makin besar makin berbeda (satuannya bagian dari range sesi). Harga dipetakan ke 0 sampai 1 (low sampai high sesi) dan volume dijumlahkan menjadi 1, sehingga tingkat harga, lebar range, dan besar volume (termasuk beda akhir pekan dan hari kerja) tidak ikut terukur. Persentil 0,90 berarti bentuk sesi lebih tidak biasa dari 90% sesi sebelumnya. Halaman itu juga memberi persentil terhadap sesi bernama hari sama, supaya akhir pekan dibandingkan dengan akhir pekan.
- Batasan: BELUM dinilai sebagai sinyal: arsipnya (2.312 sesi, 1 Jan 2020 sampai 30 Apr 2026) hanya deskriptif dan tidak menghitung return sesudah sesi mirip. Sesi yang bentuknya mirip belum tentu berlanjut dengan cara yang sama; ini bukan ramalan arah. Memakainya sebagai sinyal adalah hipotesis tersendiri, dengan jumlah pengujian dicatat. Volume candle disebar rata di antara low dan high candle, jadi ini pendekatan, bukan profile dari data tick. TPO belum didukung.
- Data: Candle 1 menit per sesi (sudah ada); arsip Parquet dibuat `scripts/build_profile_similarity.py`.
- Kode: `numora_quant/_quant_core_calculation/_2_strategy/methods/wasserstein_profile.py`
- Kode: `numora_quant/_quant_core_calculation/_1_data_n_research/analytics/ml/profile_similarity.py`
- Tes: `numora_quant/_quant_core_calculation/_2_strategy/tests/test_methods_wasserstein_profile.py`
- Tes: `numora_quant/_quant_core_calculation/_1_data_n_research/tests/test_profile_similarity.py`
- Panduan tampilan: [PROFILE_SIMILARITY.md](PROFILE_SIMILARITY.md)
- Rujukan: Peyré, Cuturi (2019), Computational Optimal Transport, Foundations and Trends in Machine Learning. <https://arxiv.org/abs/1803.00567>
- Rujukan: Horvath, Issa, Muguruza (2021), Clustering Market Regimes using the Wasserstein Distance (pracetak). <https://arxiv.org/abs/2110.11848>

### Carry dan basis (funding)

- Tier 3, kelompok Sinyal, status RENCANA.
- Kegunaan: Memanfaatkan selisih harga futures perpetual terhadap spot dan pembayaran funding: posisi yang menerima funding, atau sinyal dari funding yang ekstrem.
- Cara baca: Belum ada keluaran strategi. Yang sudah ada: ringkasan riwayat funding per tahun (docs/DATA_FUNDING.md) dan biaya funding sesuai riwayat di backtest (`--funding historical`).
- Batasan: Funding bisa berbalik cepat. Lindung nilai futures terhadap spot butuh modal di dua tempat dan dua kali biaya, dan mesin backtest belum mendukung dua kaki sekaligus. Pembayaran funding di backtest memakai harga buka candle, bukan harga mark bursa. tsmom dan donchian_breakout sudah dijalankan ulang dengan funding historis (T000020, T000021): funding yang dibayar 357,83 dan 240,20 USDT dari modal 10.000 selama lima tahun, keduanya tetap BELUM LAYAK.
- Data: Riwayat funding rate BTCUSDT 1 Jan 2020 sampai 30 Apr 2026 (sudah ada) dan candle spot (sudah ada). Premium index belum diunduh.
- Yang belum ada: Strategi carry belum ditulis, mesin backtest belum mendukung dua kaki, dan premium index belum diunduh.
- Dokumen: `docs/DATA_FUNDING.md`
- Rujukan: Koijen, Moskowitz, Pedersen, Vrugt (2018), Carry, Journal of Financial Economics 127(2). <https://research.cbs.dk/en/publications/carry-2/>
- Rujukan: Ackerer, Hugonnier, Jermann (2024), Perpetual Futures Pricing, NBER Working Paper 32936. <https://www.nber.org/papers/w32936>
- Rujukan: He, Manela, Ross, von Wachter (2022), Fundamentals of Perpetual Futures (pracetak). <https://arxiv.org/abs/2212.06888>

### Pairs trading dengan Kalman filter

- Tier 4, kelompok Sinyal, status BUTUH DATA.
- Kegunaan: Memperdagangkan selisih dua aset yang biasanya bergerak bersama: masuk saat selisih melebar, keluar saat kembali. Kalman filter memperbarui perbandingan kedua aset dari waktu ke waktu.
- Cara baca: Belum ada keluaran.
- Batasan: Hubungan dua aset bisa putus selamanya; saat itu selisih tidak kembali. Dua aset berarti dua kali biaya, dan mesin backtest sekarang hanya memegang satu posisi di satu aset.
- Data: Candle minimal dua aset pada rentang yang sama.
- Yang belum ada: Store hanya berisi BTCUSDT, dan mesin backtest belum mendukung dua aset sekaligus.
- Rujukan: Gatev, Goetzmann, Rouwenhorst (2006), Pairs Trading: Performance of a Relative-Value Arbitrage Rule, Review of Financial Studies 19(3). <https://doi.org/10.1093/rfs/hhj020>
- Rujukan: Elliott, Van Der Hoek, Malcolm (2005), Pairs trading, Quantitative Finance 5(3). <https://www.tandfonline.com/doi/full/10.1080/14697680500149370>

### HRP dan Markowitz (bobot portofolio)

- Tier 4, kelompok Portofolio, status TERSEDIA.
- Kegunaan: Membagi modal antarstrategi yang berputusan LAYAK: sama rata, HRP (mengelompokkan yang geraknya serupa lalu membagi risiko), atau varians minimum Markowitz tanpa bobot negatif. Tampil di Strategy, sub-tab Portofolio.
- Cara baca: Bobot = porsi modal tiap strategi. Kontribusi risiko = porsi varians, ditaksir dari 30 hari bersama pertama; kurva gabungan dimulai sesudahnya dari indeks 100. Sekarang sub-tab itu KOSONG: belum ada strategi LAYAK, dan layar menulis alasan tiap strategi belum ikut.
- Batasan: Butuh minimal dua strategi LAYAK dengan arsip sah dan 32 tanggal bersama. Markowitz peka terhadap salah taksir; HRP hanya melihat risiko. Korelasi berubah, biaya menyesuaikan bobot tidak dihitung, dan memilih strategi LAYAK dilakukan dengan pengetahuan sekarang. Tidak membuat strategi yang rugi menjadi untung. Antaraset belum didukung: store hanya berisi BTCUSDT.
- Data: Kurva modal harian dari arsip tiap strategi (research/runs) pada tanggal yang sama.
- Kode: `numora_quant/_quant_core_calculation/_3_backtest_n_optimizing/portfolio.py`
- Kode: `numora_quant/_quant_core_calculation/_3_backtest_n_optimizing/portfolio_view.py`
- Tes: `numora_quant/_quant_core_calculation/_3_backtest_n_optimizing/tests/test_portfolio.py`
- Dokumen: `docs/PORTFOLIO.md`
- Rujukan: López de Prado (2016), Building Diversified Portfolios that Outperform Out of Sample, Journal of Portfolio Management 42(4). <https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2708678>
- Rujukan: Markowitz (1952), Portfolio Selection, Journal of Finance 7(1). <https://www.jstor.org/stable/2975974>

### VPIN (toksisitas aliran order)

- Tier 5, kelompok Aliran order, status BLOCKED.
- Kegunaan: Mengukur seberapa berat sebelah volume beli dan jual dalam ember volume yang sama besar, sebagai tanda pasar sedang berisiko bagi penyedia likuiditas.
- Cara baca: Belum ada keluaran.
- Batasan: Dikritik: nilainya banyak mengikuti ramainya perdagangan itu sendiri, dan daya ramalnya diperdebatkan.
- Data: Riwayat trade (aggTrades) bertahun-tahun.
- Yang belum ada: Store hanya punya aggTrades 2 hari. Tetap BLOCKED sampai riwayat tick tersedia.
- Rujukan: Easley, López de Prado, O'Hara (2012), Flow Toxicity and Liquidity in a High-frequency World, Review of Financial Studies 25(5). <https://academic.oup.com/rfs/article-abstract/25/5/1457/1569929>
- Rujukan: Kritik: Andersen, Bondarenko (2014), VPIN and the Flash Crash, Journal of Financial Markets 17. <https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1881731>

### Order book imbalance

- Tier 5, kelompok Aliran order, status BLOCKED.
- Kegunaan: Membandingkan perubahan antrean beli dan jual di harga terbaik untuk menjelaskan gerak harga dalam hitungan detik.
- Cara baca: Belum ada keluaran.
- Batasan: Hubungannya berlaku pada selang sangat pendek; belum tentu tersisa sesudah biaya dan jeda eksekusi.
- Data: Riwayat order book (antrean bid dan ask).
- Yang belum ada: Proyek tidak punya riwayat order book. Tetap BLOCKED sampai data ada.
- Rujukan: Cont, Kukanov, Stoikov (2014), The Price Impact of Order Book Events, Journal of Financial Econometrics 12(1). <https://academic.oup.com/jfec/article-abstract/12/1/47/816163>

### Gamma exposure

- Tier 5, kelompok Aliran order, status BLOCKED.
- Kegunaan: Menaksir apakah lindung nilai penjual opsi cenderung meredam atau memperbesar gerak harga di tiap tingkat harga.
- Cara baca: Belum ada keluaran.
- Batasan: Posisi dealer yang sebenarnya tidak terlihat; angkanya selalu taksiran dari data opsi.
- Data: Data opsi (open interest dan greeks per strike).
- Yang belum ada: Proyek tidak punya data opsi. Tetap BLOCKED sampai data ada.
- Rujukan: Baltussen, Da, Lammers, Martens (2021), Hedging Demand and Market Intraday Momentum, Journal of Financial Economics 142(1). <https://pure.eur.nl/en/publications/hedging-demand-and-market-intraday-momentum/>
- Rujukan: Barbon, Buraschi (2020), Gamma Fragility (kertas kerja). <https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3725454>
## Yang dibuat di M9 tier 1

### Strategi `tsmom`

Aturan saat candle t tutup (`_2_strategy/strategies/tsmom.py`):

1. Momentum = close t dibagi close `lookback` candle sebelumnya, dikurangi 1.
2. LONG saat momentum berubah menjadi positif, SHORT saat berubah menjadi negatif.
3. LONG ditutup saat momentum tidak lagi positif; SHORT ditutup saat tidak lagi negatif.
4. Stop = close t dikurangi (LONG) atau ditambah (SHORT) `atr_mult` x ATR.
5. Setelah terkena stop, tidak masuk lagi sampai tanda momentum berubah.

Parameter bawaan: `lookback` 84, `atr_period` 14, `atr_mult` 3, `allow_short` True. Order terisi di harga buka
candle berikutnya (aturan mesin backtest). Bedanya dengan makalah asli ditulis di docstring modul.

Penjaga masukan: close yang nol, negatif, kosong, atau tak terhingga ditolak (pembagian dengannya memberi
momentum palsu), begitu juga `atr_period` di bawah 1 dan `atr_mult` yang tidak terhingga atau tidak positif.

Riwayat minimal: sinyal candle t memakai tanda momentum t dan t-1, jadi strategi harus melihat paling sedikit
`lookback + 2` candle. Engine live hanya menyimpan `--max-history` candle terakhir (bawaan 5000); bila angka itu
kurang dari yang dibutuhkan (`StrategySpec.history_needed`), engine menolak dijalankan. Tanpa penjaga ini tanda
sebelumnya selalu terbaca "belum ada" dan strategi masuk lagi di tiap candle, termasuk tepat sesudah stop.

### Label dan validasi untuk ML

- `methods/triple_barrier.py`: `triple_barrier` (label 1, -1, 0 dan hasil tiap sinyal), `meta_labels` (1 bila
  target tercapai), `label_spans` (rentang tiap label). Aturan isinya sama dengan mesin backtest: masuk di
  harga buka t+1, stop menang bila stop dan target tersentuh di candle yang sama, gap melewati stop terisi di
  harga buka, gap melewati target terisi di harga target. Tanpa biaya.
- `methods/purged_cv.py`: `purged_kfold` (pembagi latih dan uji dengan purging dan embargo) dan
  `overlap_count` (harus 0).
- Labeler lama `labelers/_examples/triple_barrier.py` tidak diubah.

Cara pakai singkat:

```python
from numora_quant._quant_core_calculation._2_strategy.methods.triple_barrier import (
    triple_barrier, meta_labels, label_spans,
)
from numora_quant._quant_core_calculation._2_strategy.methods.purged_cv import purged_kfold

labels = triple_barrier(bars, signals["side"], width=atr, profit_mult=2.0, stop_mult=1.0, max_bars=48)
y = meta_labels(labels)                    # 1 = sinyal berakhir di target
start, end = label_spans(labels)           # rentang candle tiap label
folds = purged_kfold(start, end, n_splits=5, embargo=48)
```

### GARCH(1,1)

`methods/garch.py`: `fit_garch` (menaksir omega, alpha, beta), `garch_filter` (varians tiap baris dari data
sebelumnya), `garch_forecast` (beberapa langkah ke depan), `walk_forward_garch` (taksir ulang berkala; baris t
hanya memakai data sampai t). Rata-rata return dianggap nol, sebaran normal.

```python
from numora_quant._quant_core_calculation._2_strategy.methods.garch import walk_forward_garch

variance = walk_forward_garch(daily_returns, train=730, refit_every=30)
volatility = variance ** 0.5               # satuan sama dengan return
```

Catatan jujur: pada data tanpa pola volatilitas, alpha bisa keluar 0 dan beta tidak bermakna. GARCH belum
dimasukkan ke penilaian model volatilitas (M5), jadi belum ada angka perbandingannya dengan HAR-X dan LightGBM.

## Hasil uji TSMOM (satu kali, 30 Des 2026)

Hipotesis ditulis di argumen `--hypothesis` sebelum perintah dijalankan dan tersimpan di catatan `T000016`.
Grid ditetapkan sebelum melihat hasil. Hanya satu pengujian TSMOM yang dijalankan; tidak ada percobaan lain
yang dibuang.

- Perintah: `tsmom`, 60 menit, 1 Jan 2020 sampai 30 Apr 2026, walk-forward latih 365 hari dan uji 90 hari, grid
  `lookback` 168, 336, 720 dan `atr_mult` 3, 5 (6 kombinasi), `atr_period` 14, pemilihan menurut return bersih,
  minimal 30 trade di jendela latih.
- Keluarga: `setup 1 jam` (sama dengan Donchian, supaya koreksinya menghitung semua setup 1 jam yang pernah
  dicoba). Jumlah pengujian keluarga ini menjadi 7; seluruh tracker 2.637.
- Hipotesis: rata-rata return bersih per trade di atas nol setelah biaya. Lulus bila p terkoreksi di bawah
  0,05, minimal 30 trade, dan minimal 2/3 periode positif. Perkiraan sebelum diuji: gagal.
- Holdout (1 Mei sampai 25 Des 2026) tidak disentuh.

Cara baca: angka hanya dari jendela UJI. p terkoreksi di bawah 0,05 baru disebut signifikan.

| | Walk-forward TSMOM 60 menit |
| --- | --- |
| Catatan tracker | T000016 |
| Rentang yang dinilai (UTC) | 31 Des 2020 sampai 4 Mar 2026 (21 jendela uji 90 hari) |
| Candle 60 menit | 45.360 |
| Jumlah trade | 681 |
| Ekuitas awal ke akhir | 10.000 ke 12.178,43 (+21,78% dalam 1.890 hari kalender; tracker mencatat 1.889 return harian) |
| Untung rugi kotor (sebelum biaya) | 4.643,19 |
| Biaya total | 2.464,76 (fee 1.760,55; slippage 704,22; funding tidak dihitung) |
| Untung rugi bersih | 2.178,43 |
| Trade menang | 24,8% |
| Rata-rata per trade | 0,033% ekuitas; 0,066 R (median −0,076%) |
| Profit factor | 1,20 |
| Drawdown terdalam | 17,62% |
| Rugi beruntun terpanjang | 13 trade |
| Sharpe harian disetahunkan | 0,47 |
| Uji t return per trade | t = 0,91; p = 0,1826 |
| p terkoreksi | 1,0 (dikali 7 pengujian keluarga) |
| Deflated Sharpe Ratio | 0,373 (di atas 0,95 baru meyakinkan) |
| Sinyal masuk | 875 sampai ke risk engine, 194 ditolak (180 batas rugi beruntun, 13 kill switch, 1 di bawah minimum qty) |
| Kill switch | Aktif 19 Agu 2025 03.59 UTC di satu jendela uji (jendela itu −10,31%) |
| Putusan checklist | BELUM LAYAK |

Per tahun (waktu masuk trade, UTC):

| Tahun | Trade | Bersih (USDT) | Biaya (USDT) |
| --- | --- | --- | --- |
| 2021 | 96 | 1.289,61 | 159,12 |
| 2022 | 164 | −1.097,41 | 430,33 |
| 2023 | 51 | 1.137,14 | 227,37 |
| 2024 | 146 | 614,00 | 539,73 |
| 2025 | 199 | −70,25 | 1.004,87 |
| 2026 (sampai 4 Mar) | 25 | 305,34 | 103,36 |

Arti hasil ini:

- Hipotesis GAGAL, sesuai perkiraan. Hasil bersihnya positif, tetapi p = 0,18 sebelum koreksi dan 1,0 sesudah
  koreksi: hasil sebesar ini masih mudah muncul karena kebetulan. Ini BUKAN bukti strategi ini menguntungkan.
- Butir checklist: tanpa look-ahead lulus, biaya realistis lulus, trade cukup lulus (681), stabil lintas periode
  lulus tipis (4 dari 6 tahun positif, tepat di batas 2/3), signifikan setelah koreksi GAGAL.
- Hasilnya bertumpu pada sedikit trade besar: hanya 1 dari 4 trade yang menang dan median trade rugi. Dua jendela
  uji (Des 2022 dan Des 2023) menyumbang hasil terbesar; 12 dari 21 jendela uji rugi.
- Funding tidak dihitung, padahal posisi terbuka 56% waktu. Hasil sebenarnya akan berbeda, dan untuk posisi
  LONG saat funding positif akan lebih rendah.
- Sejak 2024 biaya membesar (1.004,87 USDT di 2025) dan hasil bersih mengecil.
- Jangan mencoba grid lain "sampai lulus". Tiap percobaan menambah hitungan dan memperberat koreksi.

## Yang tidak dilakukan di M9 tier 1

- GARCH tidak dinilai pada data asli (pemilik, 30 Des 2026: ditunda). Statusnya TERSEDIA dalam arti kodenya ada
  dan dites dengan data buatan.
- Meta-labeling saat itu belum dinilai. Sesudah jawaban pemilik ia diuji; lihat bagian berikutnya.
- Tier 2 sampai 5 hanya dikatalogkan. Yang sudah ada sebelumnya (HMM, conformal dari M5) ditandai TERSEDIA.
- Portofolio (bagian dari M8 di prompt induk) belum ada. Kurva modal per catatan sekarang sudah diarsipkan
  (`research/runs/`), jadi penghalangnya tinggal keputusan pemilik dan belum adanya strategi yang layak.

## Hasil uji 30 Des 2026 siang: pembanding acak dan meta-labeling

Hipotesis ketiganya ditulis dan di-commit lebih dulu (`research/preregistration/2026-12-30.md`, commit
`96ca9d6`), lalu tiap perintah dijalankan satu kali. Holdout tidak dibuka. Funding tidak dihitung. Tidak ada
angka di bawah yang berarti sebuah strategi menguntungkan.

Cara baca: tiap kolom adalah satu catatan tracker. Dua kolom pertama (T000006, T000016) adalah strategi dasar
dari pengujian sebelumnya, ditaruh di sini hanya sebagai pembanding. Rentang, lipatan (21 jendela uji 90 hari,
31 Des 2020 sampai 4 Mar 2026), biaya (fee 0,05% + slippage 0,02% per sisi), modal awal 10.000 USDT, dan aturan
risiko semuanya sama. "p terkoreksi" sudah dikali jumlah pengujian di keluarganya.

| | `donchian_breakout` | `tsmom` | `random_entry` | `meta_tsmom` | `meta_donchian` |
| --- | --- | --- | --- | --- | --- |
| Catatan | T000006 | T000016 | T000017 | T000018 | T000019 |
| Keluarga (jumlah pengujian) | setup 1 jam (6) | setup 1 jam (7) | pembanding acak (2) | setup 1 jam (8) | setup 1 jam (9) |
| Jendela uji yang berdagang | 21 dari 21 | 21 dari 21 | 21 dari 21 | 4 dari 21 | 4 dari 21 |
| Jumlah trade | 637 | 681 | 687 | 43 | 15 |
| Hasil bersih | −20,97% | +21,78% | +2,94% | +5,57% | −0,51% |
| Biaya total (USDT) | 1.974,18 | 2.464,76 | 3.541,63 | 78,52 | 32,09 |
| Trade menang | 29,5% | 24,8% | 39,3% | 32,6% | 33,3% |
| Drawdown terdalam | 24,06% | 17,62% | 19,47% | 4,13% | 3,65% |
| Uji t return per trade (p) | 0,8757 | 0,1826 | 0,4033 | 0,2121 | 0,5772 |
| p terkoreksi (keluarga) | 1,0 | 1,0 | 0,8066 | 1,0 | 1,0 |
| Deflated Sharpe Ratio | 0,011 | 0,373 | 0,392 | 0,323 | 0,048 |
| Putusan checklist | BELUM LAYAK | BELUM LAYAK | BELUM LAYAK | BELUM LAYAK | BELUM LAYAK |

Jumlah pengujian di seluruh tracker sesudah ketiganya: 2.640 (19 catatan).

### Pembanding acak (T000017)

- Parameter sama dengan T000005 (peluang 0,02 per candle, seed 7, stop 2 ATR, tutup setelah 24 candle), satu
  kombinasi, jadi jendela latih tidak memilih apa pun (`--min-train-trades 1`, alasannya di pra-registrasi).
- Hasil: 687 trade, kotor +3.835,30, biaya 3.541,63, bersih +293,67 USDT (+2,94%). p = 0,40: tidak bisa
  dibedakan dari nol. Tiga dari enam tahun positif. Mesin backtest tidak dicurigai.
- Perkiraan "rata-rata per trade negatif sebesar biaya" tidak tepat tandanya: rata-ratanya +0,007% ekuitas per
  trade. Selisih itu jauh di dalam rentang kebetulan (t = 0,24), dan hasil kotornya memang positif pada satu
  urutan acak ini (seed 7). Seed lain akan memberi angka lain; mencobanya adalah pengujian baru.
- Yang berguna dari angka ini: masuk acak dengan stop dan batas rugi yang sama bisa berakhir +2,94% atau
  −5,77% (T000005) hanya karena kebetulan. Hasil `tsmom` (+21,78%, p = 0,18) lebih tinggi dari pembanding ini,
  tetapi keduanya sama-sama tidak signifikan, jadi selisihnya belum menjadi bukti.

### Meta-labeling (T000018 dan T000019)

Apa yang diuji: sinyal masuk strategi dasar disaring oleh regresi logistik yang menaksir peluang "trade ini
untung setelah biaya". Di bawah 0,5 sinyal dibatalkan. Model dilatih ulang tiap 720 candle hanya dari trade
yang sudah selesai sebelum saat keputusan, dan baru aktif setelah ada 100 label. Parameter model tetap, tidak
ikut dipilih. Grid strategi dasarnya sama dengan T000016 dan T000006.

Hasil:

- Hipotesis keduanya GAGAL, sesuai perkiraan.
- `meta_tsmom`: 43 trade, +5,57%, p = 0,21. Tetapi 37 dari 43 trade itu terjadi di dua jendela uji pertama
  (31 Des 2020 sampai 28 Jun 2021), saat model untuk kombinasi yang terpilih (lookback 720, stop 3 ATR) belum
  punya 100 label dan meneruskan semua sinyal; penolakan pertamanya baru 18 Jun 2021. Jadi angka +5,57% itu
  hampir seluruhnya hasil `tsmom` biasa selama enam bulan pertama, bukan hasil saringan.
- `meta_donchian`: 15 trade, −0,51%, p = 0,58. Di bawah 30 trade, jadi butir "trade cukup" ikut gagal.
- Sesudah model aktif, hampir semua sinyal dibatalkan. Hitungan sinyal pada seluruh data 2020 sampai Apr 2026
  (diagnostik hitungan, bukan pengujian kinerja): `tsmom` lookback 720 / stop 3 ATR: 773 sinyal dasar, 102
  diteruskan saat pemanasan, 9 diterima model, 662 dibatalkan. `donchian_breakout` entry 48 / stop 2 ATR:
  2.509 sinyal, 134 saat pemanasan, 48 diterima, 2.327 dibatalkan. Kombinasi lain serupa (9 sampai 108 diterima).
- Akibatnya jendela latih berikutnya punya kurang dari 30 trade, walk-forward tidak memilih parameter, dan 17
  dari 21 jendela uji tidak berdagang sama sekali.

Mengapa begitu (penjelasan sederhana): kedua strategi dasar adalah ikut tren. Dari label yang dipakai melatih
model, hanya 23% sampai 35% trade yang untung setelah biaya; hasilnya datang dari sedikit trade yang besar.
Model ditanya "apakah trade ini untung", dan jawaban jujurnya hampir selalu "kemungkinan besar tidak", jadi
peluangnya jarang melewati 0,5 dan sinyal dibuang, termasuk sinyal yang kemudian menjadi trade besar. Label
"untung atau tidak" tidak melihat besar hasilnya.

Arti untuk keputusan pemilik (jawaban 5, "uji keduanya, yang bagus aku pilih"):

- Tidak ada yang bisa dipilih. Dalam bentuk yang diuji, saringan ini tidak memperbaiki `tsmom` maupun
  `donchian_breakout`; ia hanya membuat strategi hampir berhenti berdagang.
- Drawdown yang kecil (4,13% dan 3,65%) bukan kelebihan: itu akibat hampir tidak ada posisi.
- Perbaikan yang masuk akal (ambang disetel ke porsi menang strategi dasar, atau label yang menimbang besar
  hasil dalam R) adalah rancangan baru. Tiap rancangan yang dijalankan menambah hitungan keluarga `setup 1 jam`
  (sekarang 9) dan memperberat koreksi. Belum dikerjakan; menunggu keputusan pemilik.

## Tier 2 dan data funding (30 Des 2026 sore)

Tiga hal ditambahkan sebagai kode dan tes. Tidak ada yang dijalankan sebagai pengujian pada data asli, jadi
tidak ada angka kinerja di sini dan hitungan tracker tidak bertambah.

### Jarak Wasserstein pada Volume Profile (`wasserstein_profile.py`)

Kegunaan: menjawab "sesi lampau mana yang bentuk sebaran volumenya paling mirip sesi ini" dan "seberapa tidak
biasa bentuk sesi ini".

```python
from numora_quant._quant_core_calculation._2_strategy.methods import wasserstein_profile as wp

profiles = wp.session_profiles_from_candles(candles_1m)      # satu profile per sesi (hari UTC = 08.00 WITA)
mirip = wp.nearest_sessions(profiles[:-1], profiles[-1], k=5)  # lima sesi lampau paling mirip
aneh = wp.novelty(profiles[:-1], profiles[-1], window=20)      # jarak ke rata-rata 20 sesi sebelumnya
```

Cara baca: jarak 0 = bentuk sama; makin besar makin berbeda. Persentil 0,90 = lebih tidak biasa dari 90% sesi
sebelumnya. Harga dipetakan ke 0 sampai 1 dan volume dijumlahkan menjadi 1, sehingga beda tingkat harga, lebar
range, dan besar volume (termasuk akhir pekan terhadap hari kerja) tidak ikut terukur. Hanya sesi sebelum
tanggal sasaran yang dipakai.

Batasan: bukan ramalan arah. Volume candle disebar rata di antara low dan high candle (pendekatan, bukan data
tick). Tampilannya ada di Research, tab Machine Learning, halaman Kemiripan profil (lihat PROFILE_SIMILARITY.md). Memakainya sebagai sinyal adalah hipotesis baru yang harus ditulis dulu dan
dicatat di tracker.

### PBO (`pbo.py`)

Kegunaan: menaksir peluang bahwa kombinasi parameter yang terbaik di data latih ternyata di bawah nilai tengah
pada data sesudahnya.

```python
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.pbo import compute_pbo

hasil = compute_pbo(returns, n_blocks=8)   # returns: baris = periode, kolom = SEMUA kombinasi yang dicoba
hasil.pbo, hasil.degradation_slope, hasil.n_combinations
```

Cara baca: 0 sampai 1, makin kecil makin baik; sekitar 0,5 = memilih yang terbaik di data latih tidak lebih
baik dari menebak. Batasan: arsip per catatan hanya menyimpan kurva modal kombinasi yang terpilih, bukan semua
kombinasi grid, jadi PBO untuk T000005, T000006, dan T000016 BELUM bisa dihitung. Sejak T000020 return semua
kombinasi grid diarsipkan dan PBO dicatat otomatis (lihat `docs/BACKTEST.md`, "Matriks return grid dan PBO").

### Riwayat funding dan biaya funding di backtest

Rinciannya di [DATA_FUNDING.md](DATA_FUNDING.md). Store berisi 6.936 kejadian funding BTCUSDT (1 Jan 2020
sampai 30 Apr 2026, tiap 8 jam, tanpa lubang yang terdeteksi). Angka deskriptif (bukan hasil strategi):

| Tahun | Kejadian | Setahun (sederhana) | Bagian tarif positif |
| --- | --- | --- | --- |
| 2020 | 1.098 | 17,19% | 85,7% |
| 2021 | 1.095 | 30,61% | 92,7% |
| 2022 | 1.095 | 4,16% | 77,9% |
| 2023 | 1.095 | 7,87% | 89,9% |
| 2024 | 1.098 | 11,92% | 91,6% |
| 2025 | 1.095 | 5,13% | 87,1% |
| 2026 (sampai 30 Apr) | 360 | 0,38% | 55,8% |
| Semua | 6.936 | 12,17% | 85,8% |

Cara baca: "Setahun" = rata-rata tarif per 8 jam dikali jumlah kejadian setahun, tanpa bunga berbunga. Tarif
positif berarti LONG membayar SHORT. Angka ini adalah biaya memegang LONG (atau penerimaan SHORT) sebelum biaya
lain dan sebelum gerak harga; BUKAN perkiraan hasil strategi carry. Tarifnya turun tajam sejak 2025.

`carry_basis` berstatus RENCANA: data funding sudah ada, strategi belum ditulis, mesin backtest belum
mendukung dua kaki (futures dan spot sekaligus), dan premium index belum diunduh. Strategi yang sudah diuji
(T000005 sampai T000019) BELUM dijalankan ulang dengan `--funding historical`; menjalankannya adalah pengujian
baru yang menambah hitungan keluarga, jadi menunggu keputusan pemilik.

## Hasil uji 30 Des 2026 malam: funding historis dan meta-labeling titik impas

Dasar: jawaban pemilik 30 Des 2026 pukul 18.09 WITA ("coba rancangan baru", "funding historis", "iya" untuk
arsip return grid). Pra-registrasi: `research/preregistration/2026-12-30-b.md`, di-commit dan di-push sebelum
satu pun dijalankan. Tiap perintah dijalankan satu kali, tanpa pengulangan.

Kondisi sama untuk keempatnya: BTCUSDT futures 60 menit, 1 Jan 2020 sampai 30 Apr 2026, walk-forward latih 365
hari dan uji 90 hari (21 jendela uji, 31 Des 2020 sampai sebelum 5 Mar 2026), fee 0,05% dan slippage 0,02% per
sisi, funding historis Binance, modal 10.000 USDT, aturan risiko bawaan. Holdout tidak dibuka.

Cara baca: satu baris = satu pengujian. Biaya = fee + slippage + funding dalam USDT. "p terkoreksi" = p dikali
jumlah pengujian keluarga `setup 1 jam` saat itu (10 sampai 13). PBO = peluang parameter pilihan jendela latih
jatuh di bawah nilai tengah pada data sesudahnya (0,5 = tidak lebih baik dari menebak). Semua jendela uji
berdagang (21 dari 21) di keempat pengujian.

| Catatan | Strategi | Trade | Biaya (funding) | Hasil bersih | Drawdown | p | p terkoreksi | DSR | PBO | Tahun positif | Putusan |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T000020 | `tsmom` | 680 | 2.763,53 (357,83) | +17,94% | 17,75% | 0,2112 | 1,0 | 0,25 | 0,63 | 4 dari 6 | BELUM LAYAK |
| T000021 | `donchian_breakout` | 670 | 2.254,32 (240,20) | −24,80% | 27,70% | 0,9115 | 1,0 | 0,00 | 0,14 | 3 dari 7 | BELUM LAYAK |
| T000022 | `meta_impas_tsmom` | 531 | 2.119,57 (405,47) | +24,23% | 14,08% | 0,1457 | 1,0 | 0,38 | 0,64 | 2 dari 6 | BELUM LAYAK |
| T000023 | `meta_impas_donchian` | 631 | 2.647,37 (363,79) | −6,62% | 17,54% | 0,5926 | 1,0 | 0,03 | 0,67 | 2 dari 7 | BELUM LAYAK |

### Funding historis (T000020 dan T000021)

- `tsmom`: +21,78% tanpa funding (T000016, 681 trade) menjadi +17,94% (680 trade). Funding yang dibayar 357,83
  USDT selama lima tahun, kira-kira 3,6% dari modal awal. Perkiraan "lebih rendah dari T000016" tepat.
- `donchian_breakout`: −20,97% (T000006, 637 trade) menjadi −24,80% (670 trade); funding 240,20 USDT. Kedua
  catatan lama dibuat sebelum aturan ukuran order bursa ikut dicatat, dan jumlah trade Donchian berbeda (637
  dan 670), jadi selisih itu bukan funding saja.
- Funding tidak mengubah putusan mana pun. Untuk strategi yang posisinya berumur jam sampai beberapa hari,
  funding lebih kecil dari fee dan slippage (kira-kira 13% dan 11% dari total biaya).

### Meta-labeling rancangan kedua (T000022 dan T000023)

Kegunaan rancangan: rancangan pertama membuang hampir semua sinyal karena ambang 0,5 tidak menimbang besar
hasil. Rancangan kedua menghitung ambang dari hasil latih: rugi rata-rata dibagi (untung rata-rata + rugi
rata-rata), dalam satuan R. Model, sepuluh fitur, jadwal latih ulang, dan pemanasan tidak diubah.

- Ambang yang terhitung pada data asli: 0,19 sampai 0,29 untuk `tsmom`, 0,21 sampai 0,34 untuk
  `donchian_breakout` (bukan 0,5). Model menolak 31% sampai 47% sinyal `tsmom` dan 20% sampai 42% sinyal
  `donchian_breakout` sesudah pemanasan (hitungan sinyal per kombinasi grid pada seluruh rentang, bukan trade).
- Perkiraan saya "banyak jendela uji kembali kosong" untuk `meta_impas_donchian` SALAH: semua 21 jendela
  berdagang.
- `meta_impas_tsmom` +24,23% dari 531 trade, dibanding `tsmom` +17,94% dari 680 trade pada biaya yang sama.
  Selisih return harian keduanya tidak beda dari nol (t = 0,26, 1.889 hari; hitungan diagnostik dari arsip,
  bukan pengujian di tracker). Hanya 2 dari 6 tahun positif (dasarnya 4 dari 6).
- `meta_impas_donchian` −6,62% dari 631 trade, dibanding `donchian_breakout` −24,80% dari 670 trade. Ruginya
  lebih kecil, tetapi tetap rugi, dan selisih harian t = 1,53 (belum melewati batas 5%, dan tanpa koreksi).
- PBO 0,64 dan 0,67: memilih parameter di jendela latih tidak lebih baik dari menebak. PBO 0,14 pada
  `donchian_breakout` bukan kabar baik: keenam kombinasinya rugi, jadi yang "terbaik" hanya yang ruginya
  paling kecil.
- Kesimpulan: rancangan kedua memperbaiki cacat rancangan pertama (strategi tetap berdagang), tetapi tidak ada
  bukti ia menambah keunggulan. Tidak ada yang lolos checklist. Rancangan ketiga pada data yang sama tidak
  dijalankan tanpa keputusan pemilik.

## Menambah metode

1. Tulis modulnya di `_2_strategy/methods/` (alat bantu) atau `_2_strategy/strategies/` (strategi), dengan tes.
2. Tambahkan satu `MethodSpec` di `catalog.py`. `validate_catalog` menolak metode TERSEDIA tanpa letak kode dan
   tes, metode yang belum tersedia tanpa keterangan penghalang, dan metode tier 5 yang tidak BLOCKED.
3. Rujukan hanya boleh berupa halaman yang benar-benar dibuka. Jangan menulis rujukan dari ingatan.
4. Bila metode itu strategi, uji lewat `scripts/run_backtest.py` dengan hipotesis yang ditulis dulu.

Rujukan di katalog dibuka satu per satu pada 30 Des 2026 (penerbit, SSRN, arXiv, NBER, JSTOR, RePEc, atau
repositori universitas penulis).
