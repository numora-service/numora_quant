"""Katalog Method Library (M9): daftar metode, kegunaannya, dan statusnya.

Katalog ini adalah satu-satunya sumber untuk Halaman Metode dan `docs/METHOD_LIBRARY.md`. Isinya teks, bukan
hasil uji. Hasil uji strategi tetap berada di test tracker; layar mengirim putusannya ke sini sebagai argumen,
sehingga modul ini tidak mengimpor mesin backtest.

Status metode:

- TERSEDIA: kodenya ada di repo dan punya tes. Tersedia TIDAK berarti menguntungkan dan tidak berarti sudah
  dinilai pada data asli.
- RENCANA: data sudah ada, kodenya belum ditulis.
- BUTUH DATA: memerlukan data publik yang belum ada di parquet store.
- BLOCKED: memerlukan data tick, order book, atau opsi. Tetap BLOCKED sampai datanya ada.

Tier (pembagian ini asumsi proyek, bukan standar umum): makin tinggi tier, makin banyak data atau aset yang
diperlukan.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import TypedDict

STATUS_AVAILABLE = "TERSEDIA"
STATUS_PLANNED = "RENCANA"
STATUS_NEEDS_DATA = "BUTUH DATA"
STATUS_BLOCKED = "BLOCKED"
STATUSES = (STATUS_AVAILABLE, STATUS_PLANNED, STATUS_NEEDS_DATA, STATUS_BLOCKED)

EMPTY = "-"
NOT_A_STRATEGY = "Bukan strategi"
NOT_TESTED = "Belum pernah diuji"
UNKNOWN_VERDICT = "Tidak diketahui"

TIERS: dict[int, tuple[str, str]] = {
    1: ("Satu aset, candle yang sudah ada", "Cukup candle 1 menit BTCUSDT yang sudah tersimpan."),
    2: ("Satu aset, bentuk sesi dan rezim", "Data yang sama, tetapi hitungannya lebih berat atau lebih sulit dibaca."),
    3: ("Butuh data publik tambahan", "Butuh data publik di luar candle, misalnya riwayat funding."),
    4: ("Banyak aset dan portofolio", "Butuh candle lebih dari satu aset, atau kurva modal beberapa strategi."),
    5: ("Tick, order book, dan opsi", "Butuh data yang tidak dimiliki proyek. Statusnya BLOCKED sampai data ada."),
}

_ROOT = "numora_quant/_quant_core_calculation"
_AFML = "López de Prado (2018), Advances in Financial Machine Learning, Wiley"
_AFML_URL = "https://www.wiley.com/en-us/Advances+in+Financial+Machine+Learning-p-9781119482086"


@dataclass(frozen=True)
class Reference:
    """Satu rujukan utama. `url` adalah halaman yang benar-benar dibuka saat katalog ditulis."""

    text: str
    url: str


@dataclass(frozen=True)
class MethodSpec:
    """Satu metode di katalog.

    Attributes:
        key: Nama pendek unik, huruf kecil dan garis bawah.
        name: Nama untuk layar.
        tier: 1 sampai 5, lihat `TIERS`.
        category: Kelompok kegunaan (Sinyal, Label, Validasi, Volatilitas, Rezim, Portofolio, Aliran order).
        status: Salah satu `STATUSES`.
        purpose: Untuk apa metode ini dipakai.
        reading: Cara membaca keluarannya.
        limits: Batasan dan hal yang sering disalahpahami.
        data: Data yang dibutuhkan.
        blocker: Apa yang belum ada. Wajib diisi bila status bukan TERSEDIA, kosong bila TERSEDIA.
        modules: Letak kode di repo. Wajib ada bila TERSEDIA.
        tests: Letak tes di repo. Wajib ada bila TERSEDIA.
        strategy: Nama di registry strategi bila metode ini berupa strategi yang bisa di-backtest.
        doc: Dokumen yang menjelaskan lebih lanjut.
        references: Rujukan utama.
    """

    key: str
    name: str
    tier: int
    category: str
    status: str
    purpose: str
    reading: str
    limits: str
    data: str
    blocker: str = ""
    modules: tuple[str, ...] = ()
    tests: tuple[str, ...] = ()
    strategy: str = ""
    doc: str = "docs/METHOD_LIBRARY.md"
    references: tuple[Reference, ...] = ()


METHODS: tuple[MethodSpec, ...] = (
    # ------------------------------------------------------------------ tier 1
    MethodSpec(
        key="tsmom",
        name="Time series momentum (TSMOM)",
        tier=1,
        category="Sinyal",
        status=STATUS_AVAILABLE,
        purpose=(
            "Aturan ikut tren paling sederhana: LONG bila return N candle terakhir positif, SHORT bila negatif. "
            "Dipakai sebagai strategi acuan ikut tren; strategi tren lain harus lebih baik dari ini."
        ),
        reading=(
            "Lihat hasil walk-forward di sub-tab Detail: jumlah trade, biaya, hasil bersih, dan putusan checklist. "
            "Satu sinyal berarti tanda momentum baru saja berubah."
        ),
        limits=(
            "Saat harga bolak-balik di sekitar titik awal, sinyal sering berganti dan tiap pergantian membayar "
            "biaya. Versi ini memakai stop ATR dan satu aset, jadi tidak sama dengan makalah aslinya (banyak aset, "
            "tanpa stop, diseimbangkan tiap bulan). Bukti di literatur juga diperdebatkan. Diuji dua kali, "
            "keduanya BELUM LAYAK: T000016 tanpa funding (+21,78%, 681 trade) dan T000020 dengan funding historis "
            "(+17,94%, 680 trade, funding 357,83 USDT, p terkoreksi 1,0, PBO 0,63)."
        ),
        data="Candle futures BTCUSDT (sudah ada).",
        modules=(f"{_ROOT}/_2_strategy/strategies/tsmom.py",),
        tests=(f"{_ROOT}/_2_strategy/tests/test_strategy_tsmom.py",),
        strategy="tsmom",
        references=(
            Reference(
                "Moskowitz, Ooi, Pedersen (2012), Time series momentum, Journal of Financial Economics 104(2)",
                "https://w4.stern.nyu.edu/facdir/lpederse/papers/TimeSeriesMomentum.pdf",
            ),
            Reference(
                "Kritik: Huang, Li, Wang, Zhou (2020), Time series momentum: Is it there?, "
                "Journal of Financial Economics 135(3)",
                "https://ink.library.smu.edu.sg/lkcsb_research/6521/",
            ),
        ),
    ),
    MethodSpec(
        key="triple_barrier",
        name="Triple barrier (label tiga batas)",
        tier=1,
        category="Label",
        status=STATUS_AVAILABLE,
        purpose=(
            "Memberi jawaban untuk tiap sinyal: target tercapai dulu (1), stop tersentuh dulu (-1), atau waktu "
            "habis (0). Jawaban ini bahan latihan model ML, pengganti label 'naik atau turun N candle lagi'."
        ),
        reading=(
            "Kolom label berisi 1, -1, atau 0; kolom ret berisi hasil searah sinyal sebelum biaya. Baris dengan "
            "resolved False belum diketahui hasilnya dan tidak boleh dipakai melatih."
        ),
        limits=(
            "Label memakai data masa depan, jadi hanya untuk melatih dan menilai, tidak boleh menjadi fitur. Label "
            "yang rentangnya tumpang tindih saling membocorkan jawaban; bagi datanya dengan purged k-fold. Hasil "
            "belum dipotong biaya."
        ),
        data="Candle (sudah ada) dan daftar sinyal dari strategi apa pun.",
        modules=(f"{_ROOT}/_2_strategy/methods/triple_barrier.py",),
        tests=(f"{_ROOT}/_2_strategy/tests/test_methods_triple_barrier.py",),
        references=(Reference(f"{_AFML}, bab 3 bagian 3.4", _AFML_URL),),
    ),
    MethodSpec(
        key="meta_labeling",
        name="Meta-labeling",
        tier=1,
        category="Label",
        status=STATUS_AVAILABLE,
        purpose=(
            "Model kedua yang tidak menebak arah. Arah tetap dari strategi; model kedua hanya menjawab 'sinyal ini "
            "diambil atau dilewati'. Tujuannya membuang sinyal yang cenderung gagal."
        ),
        reading=(
            "Model memberi peluang 'trade ini untung setelah biaya' untuk tiap sinyal strategi dasar. Rancangan "
            "pertama (meta_tsmom, meta_donchian) membatalkan sinyal bila peluang di bawah 0,5. Rancangan kedua "
            "(meta_impas_tsmom, meta_impas_donchian) memakai ambang titik impas yang dihitung dari hasil latih: rugi "
            "rata-rata dibagi (untung rata-rata + rugi rata-rata); menang 3 banding kalah 1 berarti ambang 0,25. "
            "Bandingkan dengan strategi dasar pada rentang dan biaya yang sama."
        ),
        limits=(
            "Sudah diuji sekali untuk tiap strategi dasar (T000018 di atas tsmom, T000019 di atas donchian_breakout) "
            "dan tidak membantu: model membatalkan hampir semua sinyal, sehingga hanya 43 dan 15 trade yang tersisa "
            "dan 17 dari 21 jendela uji tidak berdagang. Penyebabnya: strategi ikut tren hanya menang sekitar 1 dari "
            "4 trade, jadi peluang menang jarang melewati 0,5, padahal hasilnya datang dari sedikit trade besar. "
            "Rancangan kedua (ambang titik impas, funding historis) juga BELUM LAYAK: T000022 di atas tsmom +24,23% "
            "dari 531 trade (tsmom pada biaya sama, T000020: +17,94% dari 680 trade), T000023 di atas "
            "donchian_breakout -6,62% dari 631 trade (dasarnya, T000021: -24,80%). p terkoreksi keduanya 1,0 dan PBO "
            "0,64 dan 0,67, jadi selisih itu belum bisa dibedakan dari kebetulan. Pemilik memutuskan berhenti di sini "
            "(30 Des 2026): tidak ada rancangan ketiga pada data ini, karena tiap rancangan baru menambah jumlah "
            "pengujian dan bukti baru hanya bisa datang dari data sesudah 25 Des 2026. Strategi dasar yang rugi "
            "tidak otomatis menjadi untung."
        ),
        data="Candle (sudah ada), sinyal strategi, dan fitur yang hanya memakai data sampai saat sinyal.",
        modules=(
            f"{_ROOT}/_2_strategy/methods/triple_barrier.py",
            f"{_ROOT}/_2_strategy/methods/purged_cv.py",
            f"{_ROOT}/_2_strategy/methods/meta_model.py",
            f"{_ROOT}/_2_strategy/strategies/meta_filter.py",
        ),
        tests=(
            f"{_ROOT}/_2_strategy/tests/test_methods_triple_barrier.py",
            f"{_ROOT}/_2_strategy/tests/test_meta_model.py",
        ),
        strategy="meta_impas_tsmom",
        references=(
            Reference(f"{_AFML}, bab 3 bagian 3.6 dan 3.7", _AFML_URL),
            Reference(
                "Joubert (2022), Meta-Labeling: Theory and Framework, Journal of Financial Data Science 4(3)",
                "https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4032018",
            ),
        ),
    ),
    MethodSpec(
        key="purged_cv",
        name="Purged k-fold dengan embargo",
        tier=1,
        category="Validasi",
        status=STATUS_AVAILABLE,
        purpose=(
            "Membagi data latih dan uji untuk model ML tanpa kebocoran: baris latih yang rentang labelnya "
            "bersinggungan dengan baris uji dibuang, lalu ada jeda (embargo) sesudah blok uji."
        ),
        reading=(
            "Hasilnya pasangan nomor baris latih dan uji. overlap_count harus 0: tidak ada label latih yang "
            "berbagi candle dengan label uji."
        ),
        limits=(
            "Ini pembagi data untuk memilih model, bukan simulasi trading: data latih bisa berasal dari masa "
            "sesudah blok uji. Penilaian akhir tetap harus walk-forward. Makin panjang label, makin banyak baris "
            "terbuang."
        ),
        data="Rentang tiap label (dari label_spans).",
        modules=(f"{_ROOT}/_2_strategy/methods/purged_cv.py",),
        tests=(f"{_ROOT}/_2_strategy/tests/test_methods_purged_cv.py",),
        references=(Reference(f"{_AFML}, bab 7 bagian 7.4", _AFML_URL),),
    ),
    MethodSpec(
        key="garch",
        name="GARCH(1,1)",
        tier=1,
        category="Volatilitas",
        status=STATUS_AVAILABLE,
        purpose=(
            "Menebak besar gerak harga periode berikutnya dari gerak terakhir dan tebakan sebelumnya. Dipakai "
            "sebagai pembanding wajib: model volatilitas lain harus lebih baik dari ini pada data yang sama."
        ),
        reading=(
            "Keluarannya varians; akarnya adalah volatilitas per periode dalam satuan return (0,03 berarti 3%). "
            "alpha + beta mendekati 1 berarti volatilitas tinggi bertahan lama."
        ),
        limits=(
            "Hanya menebak besar gerak, bukan arah. Baru bereaksi SESUDAH gerak besar terjadi dan menganggap return "
            "normal, padahal kripto sering bergerak ekstrem. BELUM dinilai pada data asli proyek dan belum masuk "
            "perbandingan di tab ML."
        ),
        data="Deret return dari candle (sudah ada).",
        modules=(f"{_ROOT}/_2_strategy/methods/garch.py",),
        tests=(f"{_ROOT}/_2_strategy/tests/test_methods_garch.py",),
        references=(
            Reference(
                "Bollerslev (1986), Generalized autoregressive conditional heteroskedasticity, "
                "Journal of Econometrics 31(3)",
                "https://econpapers.repec.org/article/eeeeconom/v_3a31_3ay_3a1986_3ai_3a3_3ap_3a307-327.htm",
            ),
            Reference(
                "Hansen, Lunde (2005), A forecast comparison of volatility models: does anything beat a "
                "GARCH(1,1)?, Journal of Applied Econometrics 20(7)",
                "https://onlinelibrary.wiley.com/doi/10.1002/jae.800",
            ),
        ),
    ),
    MethodSpec(
        key="har",
        name="HAR (rata-rata harian, mingguan, bulanan)",
        tier=1,
        category="Volatilitas",
        status=STATUS_AVAILABLE,
        purpose=(
            "Menebak range sesi berikutnya dari rata-rata range 1, 5, dan 22 sesi terakhir. Pembanding wajib yang "
            "sudah dipakai di penilaian M5."
        ),
        reading="Keluarannya tebakan log range sesi berikutnya. Hasil penilaiannya ada di docs/ML.md.",
        limits=(
            "Versi proyek ini memakai range harian (high dibagi low), BUKAN realized volatility dari return 5 menit "
            "seperti makalah aslinya. Hanya menebak besar gerak, bukan arah."
        ),
        data="Sesi harian dari candle (sudah ada).",
        modules=(f"{_ROOT}/_1_data_n_research/analytics/ml/baselines.py",),
        tests=(f"{_ROOT}/_1_data_n_research/tests/test_ml_models.py",),
        doc="docs/ML.md",
        references=(
            Reference(
                "Corsi (2009), A Simple Approximate Long-Memory Model of Realized Volatility, "
                "Journal of Financial Econometrics 7(2)",
                "https://academic.oup.com/jfec/article/7/2/174/856522",
            ),
        ),
    ),
    MethodSpec(
        key="deflated_sharpe",
        name="Deflated Sharpe Ratio",
        tier=1,
        category="Validasi",
        status=STATUS_AVAILABLE,
        purpose=(
            "Menjawab: seberapa besar peluang Sharpe strategi ini melebihi Sharpe terbaik yang wajar muncul karena "
            "kebetulan dari sekian percobaan dalam satu keluarga pengujian. Dengan satu percobaan, patokannya nol. "
            "Sudah dihitung di tiap laporan backtest."
        ),
        reading=(
            "Angka 0 sampai 1. Di atas 0,95 baru meyakinkan. Makin banyak pengujian dalam keluarga yang sama, makin "
            "tinggi patokannya dan makin sulit angka ini tinggi."
        ),
        limits=(
            "Yang dihitung adalah jumlah pengujian keluarga itu, bukan seluruh tracker; percobaan yang tidak dicatat "
            "membuat angkanya terlalu bagus. Putusan checklist memakai koreksi Bonferroni, bukan angka ini."
        ),
        data="Return harian hasil backtest dan jumlah pengujian keluarganya di tracker (sudah ada).",
        modules=(f"{_ROOT}/_3_backtest_n_optimizing/stats.py",),
        tests=(f"{_ROOT}/_3_backtest_n_optimizing/tests/test_bars_stats_metrics.py",),
        references=(
            Reference(
                "Bailey, López de Prado (2014), The Deflated Sharpe Ratio, Journal of Portfolio Management 40(5)",
                "https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2460551",
            ),
        ),
    ),
    MethodSpec(
        key="pbo",
        name="Peluang overfitting backtest (PBO)",
        tier=1,
        category="Validasi",
        status=STATUS_AVAILABLE,
        purpose=(
            "Menaksir peluang kombinasi parameter terbaik di data latih ternyata di bawah rata-rata pada data "
            "sesudahnya. Pelengkap walk-forward dan Deflated Sharpe. Walk-forward sekarang menyimpan return "
            "harian semua kombinasi grid di jendela uji (`grid_returns.parquet`) dan mencatat PBO-nya; angkanya "
            "tampil di sub-tab Detail, bagian Signifikansi."
        ),
        reading=(
            "Angka 0 sampai 1, makin kecil makin baik. Sekitar 0,5 berarti memilih kombinasi terbaik di data latih "
            "tidak lebih baik dari menebak; di atas 0,5 berarti pemilihan itu justru merugikan di data sesudahnya. "
            "Kemiringan negatif berarti makin bagus di data latih, makin buruk sesudahnya."
        ),
        limits=(
            "Hanya diagnostik: tidak mengubah putusan dan tidak menambah hitungan pengujian. Catatan sampai T000019 "
            "tidak menyimpan return semua kombinasi, jadi PBO-nya kosong. Dengan 6 kombinasi dan 8 blok angkanya "
            "kasar (70 pembagian). PBO rendah tidak berarti strategi layak setelah biaya: donchian_breakout "
            "(T000021) PBO 0,14 tetapi semua kombinasinya rugi. Membuang kombinasi yang kalah membuat angkanya "
            "terlalu bagus. Tidak dibuat saat holdout dibuka."
        ),
        data="Return harian tiap kombinasi grid di jendela uji (diarsipkan sejak T000020).",
        modules=(f"{_ROOT}/_3_backtest_n_optimizing/pbo.py",),
        tests=(f"{_ROOT}/_3_backtest_n_optimizing/tests/test_pbo.py",),
        references=(
            Reference(
                "Bailey, Borwein, López de Prado, Zhu (2017), The probability of backtest overfitting, "
                "Journal of Computational Finance 20(4)",
                "https://doi.org/10.21314/JCF.2016.322",
            ),
        ),
    ),
    # ------------------------------------------------------------------ tier 2
    MethodSpec(
        key="hmm_regime",
        name="Rezim volatilitas (HMM)",
        tier=2,
        category="Rezim",
        status=STATUS_AVAILABLE,
        purpose=(
            "Mengelompokkan sesi menjadi rezim tenang dan ramai dari range yang sudah dinormalkan terhadap nama "
            "hari. Dipakai sebagai konteks, misalnya memperlebar stop saat rezim ramai."
        ),
        reading="Peluang tiap rezim untuk sesi berikutnya. Hasil penilaiannya ada di docs/ML.md.",
        limits=(
            "Rezim menggambarkan besar gerak, bukan arah. Tanpa normalisasi nama hari, model hanya memisahkan "
            "akhir pekan dari hari kerja. Rezim baru terlihat jelas sesudah beberapa sesi berjalan."
        ),
        data="Sesi harian dari candle (sudah ada).",
        modules=(f"{_ROOT}/_1_data_n_research/analytics/ml/hmm.py",),
        tests=(f"{_ROOT}/_1_data_n_research/tests/test_ml_models.py",),
        doc="docs/ML.md",
    ),
    MethodSpec(
        key="conformal",
        name="Batas atas range (conformal)",
        tier=2,
        category="Volatilitas",
        status=STATUS_AVAILABLE,
        purpose=(
            "Mengubah tebakan range menjadi batas atas dengan tingkat keyakinan tertentu, tanpa menganggap bentuk "
            "sebaran tertentu. Berguna untuk jarak stop dan target area harga."
        ),
        reading=(
            "Batas 90% berarti: dari pengalaman, range sesi berada di bawah batas ini kira-kira 9 dari 10 kali. "
            "Cakupan yang benar-benar terjadi ada di docs/ML.md."
        ),
        limits="Cakupan bisa meleset saat pasar berubah cepat. Hanya besar gerak, bukan arah.",
        data="Tebakan range dan range yang terjadi (sudah ada).",
        modules=(f"{_ROOT}/_1_data_n_research/analytics/ml/conformal.py",),
        tests=(f"{_ROOT}/_1_data_n_research/tests/test_ml_models.py",),
        doc="docs/ML.md",
    ),
    MethodSpec(
        key="wasserstein_profile",
        name="Jarak Wasserstein pada profile",
        tier=2,
        category="Rezim",
        status=STATUS_AVAILABLE,
        purpose=(
            "Mengukur seberapa mirip bentuk Volume Profile dua sesi: berapa banyak volume yang harus 'dipindahkan' "
            "dan sejauh apa. Dipakai untuk mencari sesi lampau yang mirip sesi sekarang dan untuk menandai sesi "
            "yang bentuknya tidak biasa. Tampil di Research, tab Machine Learning, halaman Kemiripan profil "
            "(alat penelitian; tidak dipakai di Execution atau Strategy)."
        ),
        reading=(
            "Angka 0 berarti bentuk sama, makin besar makin berbeda (satuannya bagian dari range sesi). Harga "
            "dipetakan ke 0 sampai 1 (low sampai high sesi) dan volume dijumlahkan menjadi 1, sehingga tingkat harga, "
            "lebar range, dan besar volume (termasuk beda akhir pekan dan hari kerja) tidak ikut terukur. "
            "Persentil 0,90 berarti bentuk sesi lebih tidak biasa dari 90% sesi sebelumnya. Halaman itu juga "
            "memberi persentil terhadap sesi bernama hari sama, supaya akhir pekan dibandingkan dengan akhir pekan."
        ),
        limits=(
            "BELUM dinilai sebagai sinyal: arsipnya (2.312 sesi, 1 Jan 2020 sampai 30 Apr 2026) hanya deskriptif "
            "dan tidak menghitung return sesudah sesi mirip. Sesi yang bentuknya mirip belum tentu berlanjut dengan "
            "cara yang sama; ini bukan ramalan arah. Memakainya sebagai sinyal adalah hipotesis tersendiri, dengan "
            "jumlah pengujian dicatat. Volume candle disebar rata di antara low dan high candle, jadi ini pendekatan, "
            "bukan profile dari data tick. TPO belum didukung."
        ),
        data="Candle 1 menit per sesi (sudah ada); arsip Parquet dibuat `scripts/build_profile_similarity.py`.",
        modules=(
            f"{_ROOT}/_2_strategy/methods/wasserstein_profile.py",
            f"{_ROOT}/_1_data_n_research/analytics/ml/profile_similarity.py",
        ),
        tests=(
            f"{_ROOT}/_2_strategy/tests/test_methods_wasserstein_profile.py",
            f"{_ROOT}/_1_data_n_research/tests/test_profile_similarity.py",
        ),
        references=(
            Reference(
                "Peyré, Cuturi (2019), Computational Optimal Transport, Foundations and Trends in Machine Learning",
                "https://arxiv.org/abs/1803.00567",
            ),
            Reference(
                "Horvath, Issa, Muguruza (2021), Clustering Market Regimes using the Wasserstein Distance (pracetak)",
                "https://arxiv.org/abs/2110.11848",
            ),
        ),
    ),
    # ------------------------------------------------------------------ tier 3
    MethodSpec(
        key="carry_basis",
        name="Carry dan basis (funding)",
        tier=3,
        category="Sinyal",
        status=STATUS_PLANNED,
        purpose=(
            "Memanfaatkan selisih harga futures perpetual terhadap spot dan pembayaran funding: posisi yang "
            "menerima funding, atau sinyal dari funding yang ekstrem."
        ),
        reading=(
            "Belum ada keluaran strategi. Yang sudah ada: ringkasan riwayat funding per tahun (docs/DATA_FUNDING.md) "
            "dan biaya funding sesuai riwayat di backtest (`--funding historical`)."
        ),
        limits=(
            "Funding bisa berbalik cepat. Lindung nilai futures terhadap spot butuh modal di dua tempat dan dua "
            "kali biaya, dan mesin backtest belum mendukung dua kaki sekaligus. Pembayaran funding di backtest "
            "memakai harga buka candle, bukan harga mark bursa. tsmom dan donchian_breakout sudah dijalankan ulang "
            "dengan funding historis (T000020, T000021): funding yang dibayar 357,83 dan 240,20 USDT dari modal "
            "10.000 selama lima tahun, keduanya tetap BELUM LAYAK."
        ),
        data=(
            "Riwayat funding rate BTCUSDT 1 Jan 2020 sampai 30 Apr 2026 (sudah ada) dan candle spot (sudah ada). "
            "Premium index belum diunduh."
        ),
        blocker=(
            "Strategi carry belum ditulis, mesin backtest belum mendukung dua kaki, dan premium index belum diunduh."
        ),
        doc="docs/DATA_FUNDING.md",
        references=(
            Reference(
                "Koijen, Moskowitz, Pedersen, Vrugt (2018), Carry, Journal of Financial Economics 127(2)",
                "https://research.cbs.dk/en/publications/carry-2/",
            ),
            Reference(
                "Ackerer, Hugonnier, Jermann (2024), Perpetual Futures Pricing, NBER Working Paper 32936",
                "https://www.nber.org/papers/w32936",
            ),
            Reference(
                "He, Manela, Ross, von Wachter (2022), Fundamentals of Perpetual Futures (pracetak)",
                "https://arxiv.org/abs/2212.06888",
            ),
        ),
    ),
    # ------------------------------------------------------------------ tier 4
    MethodSpec(
        key="pairs_kalman",
        name="Pairs trading dengan Kalman filter",
        tier=4,
        category="Sinyal",
        status=STATUS_NEEDS_DATA,
        purpose=(
            "Memperdagangkan selisih dua aset yang biasanya bergerak bersama: masuk saat selisih melebar, keluar "
            "saat kembali. Kalman filter memperbarui perbandingan kedua aset dari waktu ke waktu."
        ),
        reading="Belum ada keluaran.",
        limits=(
            "Hubungan dua aset bisa putus selamanya; saat itu selisih tidak kembali. Dua aset berarti dua kali "
            "biaya, dan mesin backtest sekarang hanya memegang satu posisi di satu aset."
        ),
        data="Candle minimal dua aset pada rentang yang sama.",
        blocker="Store hanya berisi BTCUSDT, dan mesin backtest belum mendukung dua aset sekaligus.",
        references=(
            Reference(
                "Gatev, Goetzmann, Rouwenhorst (2006), Pairs Trading: Performance of a Relative-Value Arbitrage "
                "Rule, Review of Financial Studies 19(3)",
                "https://doi.org/10.1093/rfs/hhj020",
            ),
            Reference(
                "Elliott, Van Der Hoek, Malcolm (2005), Pairs trading, Quantitative Finance 5(3)",
                "https://www.tandfonline.com/doi/full/10.1080/14697680500149370",
            ),
        ),
    ),
    MethodSpec(
        key="hrp_markowitz",
        name="HRP dan Markowitz (bobot portofolio)",
        tier=4,
        category="Portofolio",
        status=STATUS_AVAILABLE,
        purpose=(
            "Membagi modal antarstrategi yang berputusan LAYAK: sama rata, HRP (mengelompokkan yang geraknya "
            "serupa lalu membagi risiko), atau varians minimum Markowitz tanpa bobot negatif. Tampil di Strategy, "
            "sub-tab Portofolio."
        ),
        reading=(
            "Bobot = porsi modal tiap strategi. Kontribusi risiko = porsi varians, ditaksir dari 30 hari bersama "
            "pertama; kurva gabungan dimulai sesudahnya dari indeks 100. Sekarang sub-tab itu KOSONG: belum ada "
            "strategi LAYAK, dan layar menulis alasan tiap strategi belum ikut."
        ),
        limits=(
            "Butuh minimal dua strategi LAYAK dengan arsip sah dan 32 tanggal bersama. Markowitz peka terhadap "
            "salah taksir; HRP hanya melihat risiko. Korelasi berubah, biaya menyesuaikan bobot tidak dihitung, dan "
            "memilih strategi LAYAK dilakukan dengan pengetahuan sekarang. Tidak membuat strategi yang rugi menjadi "
            "untung. Antaraset belum didukung: store hanya berisi BTCUSDT."
        ),
        data="Kurva modal harian dari arsip tiap strategi (research/runs) pada tanggal yang sama.",
        modules=(
            f"{_ROOT}/_3_backtest_n_optimizing/portfolio.py",
            f"{_ROOT}/_3_backtest_n_optimizing/portfolio_view.py",
        ),
        tests=(f"{_ROOT}/_3_backtest_n_optimizing/tests/test_portfolio.py",),
        doc="docs/PORTFOLIO.md",
        references=(
            Reference(
                "López de Prado (2016), Building Diversified Portfolios that Outperform Out of Sample, "
                "Journal of Portfolio Management 42(4)",
                "https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2708678",
            ),
            Reference(
                "Markowitz (1952), Portfolio Selection, Journal of Finance 7(1)", "https://www.jstor.org/stable/2975974"
            ),
        ),
    ),
    # ------------------------------------------------------------------ tier 5
    MethodSpec(
        key="vpin",
        name="VPIN (toksisitas aliran order)",
        tier=5,
        category="Aliran order",
        status=STATUS_BLOCKED,
        purpose=(
            "Mengukur seberapa berat sebelah volume beli dan jual dalam ember volume yang sama besar, sebagai "
            "tanda pasar sedang berisiko bagi penyedia likuiditas."
        ),
        reading="Belum ada keluaran.",
        limits=(
            "Dikritik: nilainya banyak mengikuti ramainya perdagangan itu sendiri, dan daya ramalnya diperdebatkan."
        ),
        data="Riwayat trade (aggTrades) bertahun-tahun.",
        blocker="Store hanya punya aggTrades 2 hari. Tetap BLOCKED sampai riwayat tick tersedia.",
        references=(
            Reference(
                "Easley, López de Prado, O'Hara (2012), Flow Toxicity and Liquidity in a High-frequency World, "
                "Review of Financial Studies 25(5)",
                "https://academic.oup.com/rfs/article-abstract/25/5/1457/1569929",
            ),
            Reference(
                "Kritik: Andersen, Bondarenko (2014), VPIN and the Flash Crash, Journal of Financial Markets 17",
                "https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1881731",
            ),
        ),
    ),
    MethodSpec(
        key="order_book_imbalance",
        name="Order book imbalance",
        tier=5,
        category="Aliran order",
        status=STATUS_BLOCKED,
        purpose=(
            "Membandingkan perubahan antrean beli dan jual di harga terbaik untuk menjelaskan gerak harga dalam "
            "hitungan detik."
        ),
        reading="Belum ada keluaran.",
        limits=("Hubungannya berlaku pada selang sangat pendek; belum tentu tersisa sesudah biaya dan jeda eksekusi."),
        data="Riwayat order book (antrean bid dan ask).",
        blocker="Proyek tidak punya riwayat order book. Tetap BLOCKED sampai data ada.",
        references=(
            Reference(
                "Cont, Kukanov, Stoikov (2014), The Price Impact of Order Book Events, "
                "Journal of Financial Econometrics 12(1)",
                "https://academic.oup.com/jfec/article-abstract/12/1/47/816163",
            ),
        ),
    ),
    MethodSpec(
        key="gamma_exposure",
        name="Gamma exposure",
        tier=5,
        category="Aliran order",
        status=STATUS_BLOCKED,
        purpose=(
            "Menaksir apakah lindung nilai penjual opsi cenderung meredam atau memperbesar gerak harga di tiap "
            "tingkat harga."
        ),
        reading="Belum ada keluaran.",
        limits="Posisi dealer yang sebenarnya tidak terlihat; angkanya selalu taksiran dari data opsi.",
        data="Data opsi (open interest dan greeks per strike).",
        blocker=(
            "Data opsi yang ada hanya arsip Binance 18 Mei sampai 23 Okt 2023 (sekitar 5 bulan, sebagian kecil pasar "
            "opsi BTC), dipakai untuk dilihat di chart Simulasi. Terlalu pendek untuk diuji; tetap BLOCKED."
        ),
        references=(
            Reference(
                "Baltussen, Da, Lammers, Martens (2021), Hedging Demand and Market Intraday Momentum, "
                "Journal of Financial Economics 142(1)",
                "https://pure.eur.nl/en/publications/hedging-demand-and-market-intraday-momentum/",
            ),
            Reference(
                "Barbon, Buraschi (2020), Gamma Fragility (kertas kerja)",
                "https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3725454",
            ),
        ),
    ),
)


class MethodDetail(TypedDict):
    """Teks satu metode untuk layar."""

    found: bool
    fields: dict[str, str]
    modules: list[str]
    tests: list[str]
    references: list[dict[str, str]]


class CatalogError(ValueError):
    """Katalog metode tidak konsisten."""


def validate_catalog(methods: Iterable[MethodSpec] = METHODS) -> None:
    """Tolak katalog yang isinya saling bertentangan. Dipanggil saat modul dimuat dan oleh tes."""
    seen: set[str] = set()
    for m in methods:
        if not m.key or m.key != m.key.lower() or not m.key.replace("_", "").isalnum():
            raise CatalogError(f"key metode tidak sah: {m.key!r}")
        if m.key in seen:
            raise CatalogError(f"key metode ganda: {m.key}")
        seen.add(m.key)
        if m.tier not in TIERS:
            raise CatalogError(f"{m.key}: tier {m.tier} tidak dikenal")
        if m.status not in STATUSES:
            raise CatalogError(f"{m.key}: status {m.status!r} tidak dikenal")
        for label, text in (("name", m.name), ("category", m.category), ("purpose", m.purpose)):
            if not text.strip():
                raise CatalogError(f"{m.key}: {label} kosong")
        for label, text in (("reading", m.reading), ("limits", m.limits), ("data", m.data)):
            if not text.strip():
                raise CatalogError(f"{m.key}: {label} kosong")
        if m.status == STATUS_AVAILABLE:
            if not m.modules or not m.tests:
                raise CatalogError(f"{m.key}: metode TERSEDIA wajib menyebut letak kode dan tesnya")
            if m.blocker:
                raise CatalogError(f"{m.key}: metode TERSEDIA tidak boleh punya penghalang")
        else:
            if not m.blocker.strip():
                raise CatalogError(f"{m.key}: status {m.status} wajib menyebut apa yang belum ada")
            if m.modules or m.tests or m.strategy:
                raise CatalogError(f"{m.key}: metode yang belum tersedia tidak boleh menunjuk kode")
        if m.tier == 5 and m.status != STATUS_BLOCKED:
            raise CatalogError(f"{m.key}: metode tier 5 (tick, order book, opsi) harus BLOCKED")
        for ref in m.references:
            if not ref.text.strip() or not ref.url.startswith("https://"):
                raise CatalogError(f"{m.key}: rujukan harus punya teks dan URL https")


validate_catalog()


def get_method(key: str) -> MethodSpec:
    for m in METHODS:
        if m.key == key:
            return m
    raise KeyError(f"Metode tidak dikenal: {key!r}")


def method_keys() -> list[str]:
    """Key semua metode, urut tier lalu urutan katalog."""
    return [m.key for m in sorted(METHODS, key=lambda m: m.tier)]


def _verdict(m: MethodSpec, verdicts: Mapping[str, str] | None) -> str:
    """Putusan checklist untuk metode yang berupa strategi. Diambil dari tracker oleh pemanggil.

    `verdicts` kosong (`None`) berarti tracker tidak terbaca: putusannya tidak diketahui, bukan "belum pernah
    diuji". Dua hal itu berbeda dan tidak boleh tertukar di layar.
    """
    if not m.strategy:
        return NOT_A_STRATEGY
    if verdicts is None:
        return UNKNOWN_VERDICT
    return str(verdicts.get(m.strategy) or NOT_TESTED)


def summary_fields() -> dict[str, str]:
    """Hitungan per status untuk ringkasan di atas tabel."""
    counts = {status: sum(1 for m in METHODS if m.status == status) for status in STATUSES}
    return {
        "total": str(len(METHODS)),
        "available": str(counts[STATUS_AVAILABLE]),
        "planned": str(counts[STATUS_PLANNED]),
        "needs_data": str(counts[STATUS_NEEDS_DATA]),
        "blocked": str(counts[STATUS_BLOCKED]),
    }


def tier_rows() -> list[dict[str, str]]:
    """Satu baris per tier: nomor, judul, penjelasan, dan jumlah metode."""
    return [
        {
            "tier": str(tier),
            "title": title,
            "note": note,
            "count": str(sum(1 for m in METHODS if m.tier == tier)),
        }
        for tier, (title, note) in sorted(TIERS.items())
    ]


def method_rows(verdicts: Mapping[str, str] | None) -> list[dict[str, str]]:
    """Baris tabel metode, urut tier lalu urutan katalog. Semua nilai berupa teks siap tampil."""
    rows = []
    for m in sorted(METHODS, key=lambda m: m.tier):
        rows.append(
            {
                "key": m.key,
                "tier": str(m.tier),
                "name": m.name,
                "category": m.category,
                "status": m.status,
                "purpose": m.purpose,
                "verdict": _verdict(m, verdicts),
            }
        )
    return rows


def method_detail(key: str, verdicts: Mapping[str, str] | None) -> MethodDetail:
    """Teks lengkap satu metode. Key yang tidak dikenal menghasilkan tampilan kosong, bukan galat."""
    try:
        m = get_method(key)
    except KeyError:
        return {"found": False, "fields": {}, "modules": [], "tests": [], "references": []}
    title, note = TIERS[m.tier]
    fields = {
        "key": m.key,
        "name": m.name,
        "tier": f"Tier {m.tier}: {title}",
        "tier_note": note,
        "category": m.category,
        "status": m.status,
        "purpose": m.purpose,
        "reading": m.reading,
        "limits": m.limits,
        "data": m.data,
        "blocker": m.blocker,
        "strategy": m.strategy or EMPTY,
        "verdict": _verdict(m, verdicts),
        "doc": m.doc,
    }
    return {
        "found": True,
        "fields": fields,
        "modules": list(m.modules),
        "tests": list(m.tests),
        "references": [{"text": ref.text, "url": ref.url} for ref in m.references],
    }
