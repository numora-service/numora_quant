# Arsip open interest futures BTCUSDT

Open interest (OI) adalah jumlah kontrak futures yang masih terbuka. Tiap kontrak punya satu pihak long dan satu
pihak short, jadi OI tidak mengatakan sisi mana yang lebih banyak; ia hanya mengatakan apakah posisi bertambah
atau berkurang. Data ini untuk DIPELAJARI di chart. Belum ada strategi yang memakainya, belum ada pengujian, dan
ini bukan klaim bahwa OI bisa dipakai mencari untung.

## Unduh

```bash
python scripts/sync_open_interest.py
python scripts/sync_open_interest.py --start 2024-01-01 --end 2024-03-31
python scripts/sync_open_interest.py --start 2021-05-22 --end 2021-05-22 --refresh
```

Perintah pertama mengunduh 1 September 2020 sampai 30 April 2026 (kedua tanggal UTC termasuk), tanpa API key.
Hari yang sudah ada dilewati, jadi perintah yang sama aman diulang bila koneksi putus. `--refresh` mengunduh ulang.
Sumbernya arsip resmi
[Binance Vision, folder metrics](https://data.binance.vision/?prefix=data/futures/um/daily/metrics/BTCUSDT/):
satu ZIP per hari UTC, berkas pertama 2020-09-01, tiap ZIP dicocokkan dengan berkas `.CHECKSUM` (SHA-256) sebelum
dibaca. REST `GET /futures/data/openInterestHist` tidak dipakai karena
[dokumentasinya](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data)
menyebut hanya data satu bulan terakhir yang tersedia.

Holdout (1 Mei sampai 25 Des 2026) terkunci: rentang yang menyentuhnya ditolak sebelum ada unduhan, kecuali
dengan `--open-holdout` dan `--holdout-reason`, yang mencatat pembukaan lebih dulu. Itu hanya untuk evaluasi final
dengan izin pemilik.

Hasil disimpan per hari di `_offline_data/BTCUSDT/futures/metrics/YYYY-MM-DD.parquet`. Jangan jalankan dua
pengunduh bersamaan.

## Isi berkas

| Kolom | Arti |
| --- | --- |
| `time` | Waktu potret, ms UTC (dari `create_time`). Satu potret tiap 5 menit, 288 per hari bila lengkap. |
| `sum_open_interest` | OI dalam koin (BTC). |
| `sum_open_interest_value` | OI dalam USDT. |
| `count_toptrader_long_short_ratio` | ASUMSI: rasio long/short akun trader besar. |
| `sum_toptrader_long_short_ratio` | ASUMSI: rasio long/short posisi trader besar. |
| `count_long_short_ratio` | ASUMSI: rasio long/short semua akun. |
| `sum_taker_long_short_vol_ratio` | ASUMSI: rasio volume taker beli terhadap jual. |

Nama kolom dipertahankan seperti di arsip. Binance tidak menerbitkan kamus kolom untuk arsip ini; arti empat kolom
rasio hanya disimpulkan dari namanya dan dari endpoint REST yang serupa, jadi keempatnya disimpan tetapi BELUM
digambar. Tanyakan dulu sebelum memakainya.

## Yang ditemukan di berkas asli

- 2020: tiap baris tertulis dua kali. Baris ganda dibuang.
- 2024 ke atas: baris tidak berurutan waktu. Baris diurutkan.
- 22 Mei 2021 04.25 sampai 05.10 UTC: OI tertulis nol (`0E-8`) dan rasio kosong. Nol di sini berarti bursa tidak
  mencatat angka, bukan "semua posisi ditutup", jadi disimpan sebagai kosong (NaN).
- Potret bisa hilang. Yang hilang TIDAK diisi tebakan.

Skrip mencetak ringkasan sesudah unduhan: jumlah potret, potret tanpa OI, potret yang hilang di hari yang ada,
dan hari tanpa berkas.

### Hasil unduhan 31 Desember 2026 (BTCUSDT, 1 Sep 2020 sampai 30 Apr 2026)

Angka ini deskripsi data, bukan hasil strategi.

| Yang dihitung | Angka |
| --- | --- |
| Hari yang punya berkas | 2.068 dari 2.068 (tidak ada hari tanpa berkas) |
| Potret tersimpan | 594.931 dari 595.584 yang seharusnya (653 hilang) |
| Potret tanpa angka OI | 356 |
| Hari dengan OI kurang dari 288 potret | 95 dari 2.068 |
| Potret di luar kelipatan 5 menit | 0 |
| Ukuran folder | sekitar 47 MB |

OI yang kurang per tahun (potret hilang ditambah potret tanpa OI): 2020: 33, 2021: 478, 2022: 1, 2023: 37,
2024: 432, 2025: 28, 2026 (sampai April): 0. Jadi sekitar 0,17% dari seluruh potret.

Anomali yang DIBIARKAN apa adanya: sesudah gangguan 22 Mei 2021, empat potret 05.15 sampai 05.30 UTC berisi
2.772, 4.413, 10.390, lalu 17.850 BTC, padahal sebelum dan sesudahnya sekitar puluhan ribu. Kelihatannya
penghitung bursa sedang pulih, bukan posisi sungguhan. Angka itu tidak dibuang karena membuangnya berarti
menebak; di chart ia tampak sebagai paku ke bawah. Abaikan paku itu saat membaca.

Kolom rasio jauh lebih sering kosong: dua kolom trader besar kosong di sekitar 86.000 potret (14%), rasio taker
di sekitar 31.000 potret (5%).

## Membaca dari kode

```python
from numora_quant._quant_core_calculation._1_data_n_research.io import metrics_store as ms
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.bars import DEFAULT_DATA_DIR
from numora_quant._quant_core_calculation._3_backtest_n_optimizing.holdout import utc_ms

frame = ms.read_metrics(DEFAULT_DATA_DIR, "BTCUSDT", utc_ms(2024, 1, 1), utc_ms(2024, 2, 1))
print(ms.metrics_summary(frame))
```

`read_metrics` memakai awal termasuk dan akhir tidak termasuk, keduanya harus 00.00 UTC. Hari yang belum diunduh
dilewati tanpa galat. Rentang yang menyentuh holdout ditolak.

`align(metrics, open_ms, step_ms)` memasangkan potret ke candle: tiap candle mendapat potret TERAKHIR yang
waktunya sebelum candle itu tutup, dan hanya bila umur potret itu saat candle tutup tidak lebih dari satu candle
(atau 5 menit untuk candle yang lebih pendek). Contoh candle 15 menit yang buka 00.00: yang dipakai potret 00.10;
potret 00.15 milik candle berikutnya. Bila tidak ada potret, nilainya kosong.

ASUMSI tanpa look-ahead: `create_time` dianggap saat potret itu sudah diketahui. Binance tidak menulis berapa lama
jeda terbitnya. Untuk dilihat di chart ini tidak masalah; sebelum OI dipakai sebagai sinyal strategi, jeda itu
harus diukur dulu dari data langsung.

## Di chart Simulasi

Dua indikator di kelompok Order flow (tombol Indikator), masing-masing di panel sendiri, dan ikut tergambar di
panel per jam dan per menit:

- **Open interest (futures)**: garis OI. Saklar "Tampilkan dalam USDT" mati = jumlah koin, yang tidak ikut naik
  turun karena harga.
- **Perubahan open interest**: perubahan OI (koin) dibanding N candle sebelumnya, dalam persen, dengan garis 0.

Cara baca: OI naik berarti ada posisi baru; OI turun berarti posisi ditutup atau dilikuidasi. Harga bergerak
sambil OI naik = gerak itu ditopang posisi baru. Harga bergerak sambil OI turun = gerak itu berasal dari posisi
yang keluar. Batasan: di chart di bawah 5 menit angkanya berulang; lubang arsip membuat garis terputus; hanya
futures. Bila arsip tanggal itu belum diunduh, legenda menulis perintah unduhnya dan chart tetap terbuka.
