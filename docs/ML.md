# Machine learning: pembanding, HMM, conformal, dan penilaiannya (M5)

Dokumen ini untuk pemilik. Bahasanya sengaja sederhana. Kode ada di
`numora_quant/_quant_core_calculation/_1_data_n_research/analytics/ml/`. Model lama yang dipakai tab Machine
Learning (`analytics/volatility.py` dan `analytics/day_types.py`) tidak diubah; M5 membungkus dan menilainya.

Semua model di sini menebak BESAR gerakan session berikutnya, bukan arah. Tidak ada trade dan tidak ada biaya
di penilaian ini. Model yang lulus berarti tebakannya lebih tepat, belum berarti menguntungkan.

Satu session = satu hari UTC = 08.00 WITA sampai 07.59 WITA hari berikutnya. Tebakan dibuat saat session
tutup, untuk session berikutnya.

## Isi M5

| Bagian | Kegunaan | Cara baca | Batasan |
|---|---|---|---|
| Pembanding sederhana (naif, rata-rata hari yang sama, EWMA, HAR biasa) | Garis dasar. Model ML baru hanya layak dipakai bila mengalahkan tebakan sederhana | Makin tinggi R2 dan makin kecil "meleset", makin tepat | Bukan untuk dipakai sendiri; hanya alat ukur |
| HAR-X, LightGBM, gabungan | Model yang sudah dipakai tab Machine Learning, sekarang dinilai resmi dan dicatat | Sama seperti di tab: tebakan range besok dan area harga | Hanya besar gerakan. Dilatih ulang tiap awal bulan |
| HMM (rezim tenang atau ramai) | Pasar cenderung bertahan di satu keadaan beberapa hari. HMM menaksir keadaan sekarang dan peluang keadaan itu berlanjut besok | `p_high_next` 0,8 = model menaksir 80% peluang session besok termasuk ramai | Jumlah keadaan ditentukan manusia; perubahan keadaan baru terlihat setelah beberapa hari |
| Conformal (kalibrasi area harga) | Area "90%" seharusnya memuat 90% session. Bila belakangan sering meleset, conformal menggeser batasnya | "isi awal" dan "isi conformal" dibandingkan dengan "janji" | Jaminannya rata-rata; saat pasar berubah mendadak, penyesuaiannya terlambat |
| Uji Diebold-Mariano | Menjawab "apakah model A lebih tepat dari model B, atau hanya kebetulan" | p kecil = selisihnya sulit dijelaskan kebetulan. p dikali jumlah pengujian di kelompoknya | Hanya membandingkan ketepatan, bukan keuntungan |
| Penilaian dan pencatatan | Satu perintah menilai semuanya dan mencatat tiap kandidat ke test tracker | Laporan teks dengan "Cara baca" di tiap bagian | Lihat "Yang perlu diingat" di bawah |

### Pembanding sederhana

- Naif: range besok sama dengan range hari ini.
- Rata-rata hari yang sama: rata-rata 52 kejadian terakhir pada nama hari yang sama dengan session besok. Ini
  kolom "Tanpa ML" di tab Machine Learning.
- EWMA: rata-rata bergerak yang memberi bobot lebih ke hari terbaru (bobot hari terbaru 6%). Tidak tahu nama hari.
- HAR biasa: regresi pada rata-rata range 1, 7, dan 30 session terakhir. Ini pembanding baku di literatur
  volatilitas, tanpa nama hari dan tanpa fitur tambahan.

GARCH tidak dibuat. Alasannya: butuh dependensi baru, dan riset lama (lihat `docs/PROGRESS.md`) mendapati R2-nya
0,13–0,14, di bawah pembanding lain. EWMA mewakili keluarga yang sama dengan lebih sederhana.

### HMM

Aturan pemilik: range wajib dinormalisasi terhadap nama hari lebih dulu, supaya model tidak hanya memisahkan
Sabtu–Minggu dari Senin–Jumat. Yang masuk ke model adalah log range dikurangi rata-rata log range nama hari
yang sama pada minggu-minggu sebelumnya.

HMM dilatih ulang tiap awal bulan hanya dari session sebelum bulan itu. Peluang yang dipakai adalah yang
dihitung dari data sampai hari itu (filter), bukan yang dihaluskan dengan data sesudahnya. Ditulis dengan
numpy saja, tanpa dependensi baru.

Kolom keluaran `regime_walk_forward`: `z` (range setelah normalisasi), `p_high` (peluang session itu ramai),
`p_high_next` (peluang session berikutnya ramai), `state` (0 = tenang), `stay_high` (peluang ramai bertahan).

### Conformal

Untuk tiap session, selisih antara gerak terjauh yang terjadi dan batas area dikumpulkan dari 250 session
sebelumnya yang hasilnya sudah diketahui. Kuantil selisih itu ditambahkan ke batas hari itu. 100 selisih
pertama hanya dipakai sebagai bahan; session di masa itu tidak dinilai.

## Cara menjalankan

```bash
python scripts/ml_evaluate.py --start 2020-01-01 --end 2026-04-30
```

- Membaca candle 1 menit tersimpan, membentuk tabel session, menghitung semua model maju (tanpa data masa
  depan), menilai session sejak `--eval-from` (bawaan 2024-01-01), lalu mencetak laporan.
- Setiap kali selesai, LIMA baris ditambahkan ke `research/test_tracker.jsonl` (satu per kandidat, jenis
  `model_eval`, kelompok "prediksi volatilitas"). Tidak ada pilihan untuk menjalankan tanpa mencatat. Untuk
  mencoba-coba, pakai data buatan di tes.
- Tanggal yang menyentuh holdout (1 Mei–25 Des 2026) ditolak, kecuali memakai
  `--open-holdout --holdout-reason "..."`, yang dicatat lebih dulu dan wajib disalin ke `docs/PROGRESS.md`.
- Pengaturan bawaan sama dengan tab Machine Learning: `--inner 50 --outer 90 --train-days 730 --weeks 52`.
  Daftar lengkap: `python scripts/ml_evaluate.py --help`. `--out folder` menyimpan semua tebakan ke
  `forecasts.parquet`.

## Hipotesis dan kriteria lulus

Ditulis di kode (`ml/evaluate.py`, `HYPOTHESES`) dan di-commit sebelum penilaian dijalankan pada data asli.

| Kandidat | Dibandingkan dengan | Lulus bila | Perkiraan sebelum diuji |
|---|---|---|---|
| HAR-X | HAR biasa | Kesalahan kuadrat log range lebih kecil; p Diebold-Mariano satu sisi dikali jumlah pengujian di kelompok di bawah 0,05; dan lebih kecil di setiap tahun kalender yang berisi minimal 60 session | lulus |
| LightGBM | HAR biasa | sama | lulus |
| Gabungan HAR-X + LightGBM | HAR biasa | sama | lulus |
| HAR-X + HMM (peluang ramai besok sebagai fitur tambahan) | HAR-X | sama | gagal |
| Conformal area harga | area sebelum dikalibrasi | Untuk area dalam dan luar: isi keseluruhan berjarak paling banyak 3 poin persen dari janji, dan penyimpangan tahunan terbesar (tahun berisi minimal 60 session) tidak lebih besar dari sebelum dikalibrasi | tidak pasti |

Jumlah pengujian: kelompok "prediksi volatilitas" sudah berisi 15 (perkiraan dari riset lama). Penilaian ini
menambah 5, jadi koreksinya memakai 20. Empat pembanding tidak dihitung sebagai pengujian karena bukan
kandidat.

Tahun kalender yang berisi kurang dari 60 session tetap ditampilkan tetapi tidak ikut menentukan, karena
beberapa session saja tidak membuktikan apa-apa.

## Yang perlu diingat

- Data 2024 sampai April 2026 sudah pernah dilihat saat model volatilitas dipilih di riset lama. Jadi hasil
  penilaian pada jendela itu bukan bukti yang bersih untuk HAR-X, LightGBM, dan gabungan. Bukti bersih hanya
  bisa datang dari data sesudah 25 Des 2026.
- Session hanya dinilai bila semua model sudah punya tebakan dan conformal sudah punya cukup bahan. Bila
  jendela nilai mulai lebih lambat dari `--eval-from`, laporan menyebutkannya.
- Di M5 tampilan aplikasi tidak diubah. Apa yang disambungkan ke tab Machine Learning di M7 mengikuti bagian
  "Hasil" di bawah.
- Belum ada strategi yang memakai model ini. Memakainya sebagai ukuran posisi atau filter harus diuji lewat
  backtest walk-forward (M4) dan dicatat sebagai pengujian baru.

## Hasil

Dijalankan SATU kali pada 29 Des 2026, setelah kode dan hipotesis di-commit (commit `0deb5e7`):

```
python scripts/ml_evaluate.py --start 2020-01-01 --end 2026-04-30
```

- Data: BTCUSDT perpetual, 3.329.280 candle 1 menit, 0 lubang, 2.312 session lengkap.
- Jendela yang dinilai: 1 Jan 2024 sampai 30 Apr 2026, 851 session (2024: 366, 2025: 365, 2026: 120).
- Holdout (1 Mei–25 Des 2026) TIDAK dibuka.
- Trade: 0. Biaya: tidak ada (ini penilaian ketepatan tebakan, bukan strategi).
- Jumlah pengujian di kelompok "prediksi volatilitas": 20 (15 lama + 5 baru). Catatan tracker T000007–T000011.
- Mesin boosting: LightGBM.

Cara baca: R2 = bagian naik turun range yang tertebak (1 sempurna, 0 setara menebak rata-rata). "Meleset" =
rata-rata selisih tebakan dan kenyataan dalam poin persen range; makin kecil makin baik. "p terkoreksi" = peluang
selisih itu hanya kebetulan, sudah dikali 20 pengujian; di bawah 0,05 dianggap bukan kebetulan.

### Tebakan range

| Model | Peran | R2 | Meleset | Lawan | p terkoreksi | Per tahun (2024 / 2025 / 2026) | Kesimpulan |
|---|---|---|---|---|---|---|---|
| Naif (sama dengan hari ini) | pembanding | -0,269 | 1,94 | - | - | - | - |
| Rata-rata hari yang sama | pembanding | 0,218 | 1,50 | - | - | - | - |
| EWMA | pembanding | 0,101 | 1,55 | - | - | - | - |
| HAR biasa | pembanding | 0,190 | 1,48 | - | - | - | - |
| HAR-X | kandidat | 0,454 | 1,28 | HAR biasa | 2,5e-18 | lebih tepat / lebih tepat / lebih tepat | LULUS |
| LightGBM | kandidat | 0,428 | 1,29 | HAR biasa | 4,0e-20 | lebih tepat / lebih tepat / lebih tepat | LULUS |
| Gabungan HAR-X + LightGBM | kandidat | 0,455 | 1,27 | HAR biasa | 4,2e-22 | lebih tepat / lebih tepat / lebih tepat | LULUS |
| HAR-X + HMM | kandidat | 0,455 | 1,28 | HAR-X | 1,0 | lebih tepat / lebih tepat / TIDAK | GAGAL |

HAR-X + HMM gagal karena dua hal: p terkoreksi 1,0 (p mentah 0,47), dan tidak lebih tepat di tahun 2026.
Kesalahan kuadratnya 0,18406 lawan 0,18412 milik HAR-X: praktis sama.

### Area harga

Cara baca: "isi" = bagian session yang geraknya tidak melewati batas. Idealnya sama dengan janji.
"Penyimpangan tahunan terbesar" = jarak terjauh isi dari janji di antara tahun 2024, 2025, 2026.

| Area | Janji | Isi sebelum | Isi sesudah conformal | Penyimpangan tahunan terbesar sebelum | Sesudah |
|---|---|---|---|---|---|
| Area dalam | 50% | 50,4% | 50,4% | 2,5 poin | 3,3 poin |
| Area luar | 90% | 91,0% | 89,3% | 4,0 poin | 4,2 poin |

Per tahun (sebelum -> sesudah conformal):

| Area | 2024 | 2025 | 2026 (Jan–Apr) |
|---|---|---|---|
| Area dalam | 48,6% -> 50,5% | 51,5% -> 49,3% | 52,5% -> 53,3% |
| Area luar | 88,3% -> 89,6% | 94,0% -> 90,1% | 90,0% -> 85,8% |

Conformal area harga: GAGAL. Isi keseluruhan masih dalam batas 3 poin, tetapi penyimpangan tahunan terbesar
naik di kedua area (2,5 -> 3,3 dan 4,0 -> 4,2). Conformal memperbaiki 2024 dan 2025, lalu memperburuk 2026.

### Rezim HMM

- Session yang ditebak "ramai" untuk besok: 46,1% dari 851.
- Range rata-rata saat ditebak tenang 3,13%; saat ditebak ramai 4,69%.
- Peluang ramai bertahan ke besok 95,6% (model terakhir); 73 kali berganti keadaan.

HMM memang memisahkan hari tenang dan ramai, tetapi informasi itu sudah terkandung di HAR-X, sehingga tidak
menambah ketepatan.

### Dibandingkan dengan perkiraan sebelum diuji

| Kandidat | Perkiraan | Hasil |
|---|---|---|
| HAR-X | lulus | LULUS |
| LightGBM | lulus | LULUS |
| Gabungan HAR-X + LightGBM | lulus | LULUS |
| HAR-X + HMM | gagal | GAGAL |
| Conformal area harga | tidak pasti | GAGAL |

### Arti hasil ini dan batasannya

- Tetap dipakai: HAR-X, LightGBM, dan gabungannya (sudah ada di tab Machine Learning). Area harga tetap
  memakai batas sebelum dikalibrasi.
- Tidak dipakai untuk tebakan: HAR-X + HMM dan conformal. Kodenya tetap ada dan teruji, supaya bisa dinilai
  ulang pada data baru. Rezim HMM masih bisa ditampilkan sebagai keterangan "tenang/ramai" di M7, tanpa klaim
  menambah ketepatan.
- Tiga yang lulus dinilai pada data yang sudah pernah dilihat saat model dipilih. Kelulusannya sudah
  diperkirakan dan bukan bukti bersih.
- LightGBM sendirian (R2 0,428) sedikit di bawah HAR-X (0,454), dan gabungan (0,455) hampir sama dengan HAR-X.
  Selisih gabungan terhadap HAR-X tidak diuji, jadi tidak boleh disebut "gabungan lebih baik dari HAR-X".
- Angka ini berbeda dari riset lama (LightGBM 0,46; gabungan 0,47) karena jendelanya berbeda: riset lama
  menilai sampai Des 2026, penilaian ini berhenti di 30 Apr 2026.
- Pembanding resmi kandidat adalah HAR biasa. Menurut kesalahan kuadrat, pembanding terkuat ternyata
  "rata-rata hari yang sama" (0,264 lawan 0,273 milik HAR biasa). Kandidat yang lulus punya kesalahan kuadrat
  0,184–0,193, jauh di bawah keduanya, tetapi uji resmi terhadap "rata-rata hari yang sama" tidak dijalankan
  karena tidak ditulis di hipotesis.
- Tahun 2026 hanya berisi 120 session (Jan–Apr), jadi angka per tahunnya lebih goyah daripada 2024 dan 2025.
- Lulus berarti tebakan besar gerakan lebih tepat, bukan menguntungkan. Belum ada strategi yang memakainya.
