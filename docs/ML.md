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
- Di M5 tampilan aplikasi tidak diubah. Menyambungkan HMM dan conformal ke tab Machine Learning dikerjakan
  di M7.
- Belum ada strategi yang memakai model ini. Memakainya sebagai ukuran posisi atau filter harus diuji lewat
  backtest walk-forward (M4) dan dicatat sebagai pengujian baru.

## Hasil

Belum dijalankan pada data asli saat dokumen ini di-commit. Hasil ditambahkan di commit berikutnya.
