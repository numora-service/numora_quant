# Kemiripan Profil Sesi (Wasserstein-1)

Alat riset deskriptif di halaman **Research -> tab Machine Learning -> Kemiripan profil**. Tidak masuk ke halaman
Execution atau Strategy, bukan sinyal trading, dan tidak menghitung return atau edge strategi.

## Apa ini dan kegunaannya

Setiap sesi harian (00.00 UTC sampai 23.59 UTC, sama dengan **08.00 WITA sampai 07.59 WITA** esok hari) memiliki
sebaran volume di sepanjang rentang harganya (Volume Profile). Modul ini memetakan harga sesi ke posisi relatif
`0%` (Low sesi) sampai `100%` (High sesi) dan menormalisasi total volume menjadi `1`, lalu mengukur jarak
**Wasserstein-1** (*Earth Mover's Distance*) antar bentuk sesi.

Dengan normalisasi ini, perbedaan tingkat harga BTC antar tahun, perbedaan lebar range, dan perbedaan besar volume
(termasuk akhir pekan vs hari kerja) tidak ikut terukur; yang dibandingkan murni **BENTUK** sebaran volume.

Kegunaan:

- **Sesi lampau paling mirip (`nearest_sessions`)**: menampilkan hingga `k` sesi yang sudah selesai sebelumnya
  dengan bentuk Volume Profile paling dekat dengan sesi terpilih.
- **Skor tidak biasa (`novelty`)**: mengukur jarak Wasserstein-1 bentuk sesi terpilih terhadap profil rata-rata
  `window` sesi sebelumnya, beserta persentilnya terhadap riwayat kausal.
- **Normalisasi nama hari**: melaporkan persentil skor tidak biasa relatif terhadap sesi lampau **bernama hari sama**
  (misalnya Sabtu dibandingkan dengan Sabtu-Sabtu sebelumnya) dan jarak terhadap rata-rata sesi bernama hari sama,
  supaya akhir pekan tidak otomatis tampak aneh hanya karena berbeda dari hari kerja.

## Cara membaca

- **Jarak Wasserstein-1 (`W1`)**: berada di `[0, 1]` (satuan: fraksi range sesi). `0` berarti bentuk identik;
  makin besar berarti tumpukan volume berada di posisi range yang makin berjauhan.
- **Kemiripan (`1 - W1`)**: makin tinggi berarti bentuk makin mirip. Ditampilkan dalam satu warna oranye dengan
  tingkat kepekatan (makin tinggi = makin pekat, tanpa merah/hijau).
- **Persentil sesama nama hari vs semua hari**: nilai `90%` berarti bentuk sesi tersebut lebih menyimpang dari
  `90%` sesi lampau. Bandingkan keduanya; bila persentil sesama nama hari juga tinggi, sesi itu memang tidak biasa
  bahkan untuk nama hari tersebut.
- **Grafik perbandingan profil**: garis oranye tebal adalah sesi terpilih; garis putus-putus adalah `k` sesi lampau
  paling mirip.

## Batasan

- **Bukan ramalan arah harga**: dua sesi yang bentuk profilnya mirip belum tentu diikuti gerak harga yang sama esok
  hari.
- **Bukan pengujian strategi**: halaman ini sengaja tidak menghitung return atau profit dari sesi mirip (hal itu
  membutuhkan hipotesis tertulis dan pra-registrasi terpisah).
- **Range dan volume absolut dibuang**: normalisasi hanya menyisakan bentuk; untuk konteks besar gerakan, lihat
  halaman **Prediksi Volatilitas**.
- **Holdout dijaga**: pembangun menolak rentang yang menyentuh holdout (`1 Mei - 25 Des 2026`). Arsip dibangun
  maksimal sampai `30 Apr 2026`.

## Cara membangun ulang arsip Parquet

Analisis berat ini dihitung sekali lalu disimpan ke
`_offline_data/BTCUSDT/analysis/profile_similarity/` (`sessions.parquet`, `profiles.parquet`, `settings.json`),
sehingga aplikasi tinggal membaca. Jalankan dari akar repo:

```bash
python scripts/build_profile_similarity.py --start 2020-01-01 --end 2026-04-30 --k 20
```

Arsip di repo dibangun dengan `--k 20` (keputusan pemilik 30 Des 2026), jadi isian "Jumlah sesi mirip (k)" di
halaman bisa diisi 1 sampai 20. Tanpa `--k`, skrip menyimpan 5. Menaikkan k hanya menambah panjang daftar sesi
mirip; jarak, persentil, dan lima sesi teratas tidak berubah.

Opsi tambahan (`--bins`, `--window`, `--same-day-window`, `--k`, `--data-dir`, `--out-dir`) dapat dilihat lewat
`python scripts/build_profile_similarity.py --help`. Perintah ini tidak menulis ke `research/test_tracker.jsonl`.

## Letak kode dan tes

- Rumus inti Wasserstein-1: `numora_quant/_quant_core_calculation/_2_strategy/methods/wasserstein_profile.py`
- Pembangun & pembaca Parquet: `numora_quant/_quant_core_calculation/_1_data_n_research/analytics/ml/profile_similarity.py`
- Skrip CLI: `scripts/build_profile_similarity.py`
- Tampilan halaman: `numora_quant/_quant_core_visual/_1_data_n_research/_components/research_cmp/ml_profile_similarity.py`
- Tes: `numora_quant/_quant_core_calculation/_1_data_n_research/tests/test_profile_similarity.py`

## Rujukan

- Peyré, G., & Cuturi, M. (2019). *Computational Optimal Transport*. Foundations and Trends in Machine Learning.
  <https://arxiv.org/abs/1803.00567>
- Horvath, B., Issa, Z., & Muguruza, A. (2021). *Clustering Market Regimes using the Wasserstein Distance*.
  <https://arxiv.org/abs/2110.11848>
