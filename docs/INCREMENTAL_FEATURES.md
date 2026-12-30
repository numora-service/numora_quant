# Indikator inkremental (M2)

Kode: `numora_quant/_quant_core_calculation/_1_data_n_research/features/incremental/`.
Tes: `_1_data_n_research/tests/test_incremental_features.py`.

## Apa ini dan untuk apa

Satu indikator bisa dihitung dengan dua cara:

- Mode batch: satu DataFrame candle dihitung sekaligus. Dipakai riset dan backtest.
- Mode inkremental: satu candle tutup masuk, nilainya diperbarui. Dipakai live engine (M6), karena di pasar
  candle datang satu per satu.

Kalau dua cara itu memberi angka berbeda, hasil backtest tidak mewakili apa yang dilihat strategi saat live.
Uji paritas menjaga agar keduanya sama. Mode inkremental secara konstruksi tidak bisa melihat candle
berikutnya, jadi paritas sekaligus membuktikan mode batch tidak memakai masa depan.

## Cara baca tabel indikator

`Pemanasan` adalah jumlah candle yang perlu masuk dulu sebelum nilainya layak dipakai. `ema`, `atr`, dan `rsi`
tidak pernah lupa titik mulainya sepenuhnya, jadi pemanasannya beberapa kali periode. `vwap` dan
`session_stats` tertulis 0 karena tidak punya jendela, tetapi nilainya baru utuh bila rangkaian dimulai tepat
di awal session; `prev_session_*` baru terisi setelah satu session penuh lewat.

| Nama | Kolom | Parameter bawaan | Pemanasan | Kegunaan |
|---|---|---|---|---|
| `ema` | `ema_9`, `ema_21`, `ema_50` | periods 9, 21, 50 | 250 | Arah rata-rata harga yang lebih cepat mengikuti harga terbaru daripada rata-rata biasa |
| `bollinger` | `bb_mid`, `bb_upper`, `bb_lower`, `bb_width` | period 20, num_dev 2 | 20 | Melihat apakah harga jauh dari rata-ratanya dan seberapa lebar gerak belakangan ini |
| `vwap` | `vwap`, `vwap_upper`, `vwap_lower` | anchor day, num_dev 1 | 0 | Harga wajar hari itu menurut volume; acuan mahal atau murah dalam satu hari |
| `aggression_zscore` | `delta_zscore`, `is_buy_spike`, `is_sell_spike` | lookback 100, ambang 3 | 100 | Menandai candle dengan dorongan beli atau jual agresif jauh di atas kebiasaan belakangan ini |
| `atr` | `tr`, `atr` | period 14 | 140 | Ukuran gerak wajar per candle dalam satuan harga; dasar jarak stop dan ukuran posisi |
| `rsi` | `rsi` | period 14 | 140 | Perbandingan besar kenaikan dan penurunan belakangan ini; mendekati 100 berarti hampir selalu naik |
| `realized_vol` | `log_return`, `realized_vol` | window 60 | 61 | Seberapa besar harga bergoyang belakangan ini; bahan prediksi volatilitas dan filter rezim |
| `donchian` | `dc_upper`, `dc_lower`, `dc_mid` | period 20 | 20 | Batas atas dan bawah gerak belakangan ini; dasar sinyal breakout |
| `session_stats` | `session_open/high/low/median`, `prev_session_high/low/close/median` | mulai 00.00 UTC | 0 | Level acuan per session (08.00 WITA sampai 08.00 WITA esok hari) |

Batasan yang perlu diingat:

- Indikator ini bukan sinyal. Belum ada satu pun yang diuji sebagai strategi; itu pekerjaan M4.
- `donchian` memuat high dan low candle ini sendiri. Untuk breakout, bandingkan close candle ini dengan nilai
  channel candle sebelumnya.
- `realized_vol` bersatuan log per candle, tidak disetahunkan.
- `aggression_zscore` membandingkan delta dengan `lookback` candle terakhir. Ini berbeda dari Aggression di
  chart, yang memakai rata-rata seluruh data yang tampil (melihat masa depan, hanya cocok untuk tampilan).
- `vwap` meniru rumus pita fungsi lama (`_examples/vwap.py`), yang bukan varians tertimbang baku.
- Median session = (High - Low) / 2 + Low. `prev_session_close` adalah close candle terakhir session itu.
- TPO, Volume Profile, dan Footprint tetap mode batch. Mereka belum punya mode inkremental.
- Indikator baru (`atr`, `rsi`, `realized_vol`, `donchian`, `session_stats`) belum muncul di daftar centang UI.

## Cara pakai

```python
from numora_quant._quant_core_calculation._1_data_n_research.features.incremental import Bar, FeaturePipeline

pipeline = FeaturePipeline.from_names(["ema", "atr", "session_stats"], {"atr": {"period": 20}}, timeframe="1m")

frame = pipeline.run(df)                 # putar ulang DataFrame candle (format file store)
values = pipeline.update(bar)            # satu candle tutup -> {"ema_9": ..., "atr": ..., ...}
values = pipeline.update_from_kline(ev)  # pesan kline WebSocket; candle yang belum tutup diabaikan (None)
preview = pipeline.peek(bar)             # nilai untuk candle yang masih berjalan, tanpa mengubah keadaan

saved = json.dumps(pipeline.state_dict())      # simpan keadaan
pipeline.load_state_dict(json.loads(saved))    # pulihkan setelah proses dinyalakan ulang
```

Aturan rangkaian:

- Candle yang waktunya sama atau lebih awal dari candle terakhir ditolak (`BarOrderError`).
- Bila ada candle yang terlewat, rangkaian berhenti (`BarGapError`) tanpa mengubah keadaan. Isi dulu candle
  yang hilang, lalu lanjutkan. `on_gap="allow"` hanya untuk memutar ulang data yang memang berlubang;
  jumlah lubangnya dicatat di `pipeline.gaps` dan `pipeline.missing_bars`.
- Nilai dari `peek` jangan dipakai sebagai sinyal; candle belum tutup.
- Keadaan tersimpan hanya bisa dipulihkan ke rangkaian dengan indikator, parameter, dan timeframe yang sama.

## Uji paritas

```bash
python scripts/check_feature_parity.py --start 2026-03-01 --end 2026-03-31
python scripts/check_feature_parity.py --start 2025-01-01 --end 2025-12-31 --indicators atr rsi
```

Cara baca keluarannya: satu baris per kolom. `selisih mutlak` dan `selisih relatif` adalah selisih terbesar
antara batch dan inkremental. `beda` adalah jumlah baris yang melewati batas (termasuk baris yang kosong di
satu mode tetapi terisi di mode lain). Dua nilai dianggap sama bila selisihnya <= 1e-9 + 1e-9 x nilai
terbesar. Kode keluar 0 = semua sama, 2 = ada yang berbeda.

Perintah ini hanya menghitung nilai indikator. Ia tidak menghitung return atau hasil strategi.

Tiga pemeriksaan yang dijalankan tes untuk setiap indikator terdaftar:

1. Paritas: batch sama dengan inkremental (`check_parity`).
2. Tanpa masa depan: batch pada potongan awal data sama dengan awalan batch seluruh data (`check_causality`).
3. Simpan dan pulih: keadaan disimpan sebagai JSON di tengah jalan, dipulihkan, dilanjutkan; hasilnya harus
   sama persis dengan jalan tanpa putus (`check_resume`).

## Kenapa simpangan baku dihitung ulang per jendela

`rolling().std()` pandas dihitung berantai (tambah nilai baru, kurangi nilai lama). Galat pembulatannya
menumpuk seiring panjang data, sehingga hasil suatu baris ikut bergantung pada berapa banyak data sebelumnya.
Pada 3.329.280 candle BTCUSDT 1 menit, simpangan baku 20 close yang sama persis (69.566,1) keluar 0,0057
padahal seharusnya 0; dengan riwayat 1.000 candle saja keluarnya 0. Fungsi `bollinger` lama karena itu meleset
sampai 0,011 dolar di pita pada 114 candle, dan `bb_width` tidak nol di jendela datar.

Karena itu `batch.rolling_mean_std` menghitung tiap jendela sendiri, dan Bollinger, Aggression z-score, serta
realized volatility memakainya. Fungsi lama (`_examples/bollinger.py`, `registry._apply_aggression_zscore`)
tidak diubah dan tetap dipakai chart; selisihnya dengan versi eksak dijaga oleh tes.

## Menambah indikator

1. Tulis fungsi batch `f(df, **params) -> df` di `incremental/batch.py` (atau pakai fungsi batch yang ada).
   Untuk simpangan baku bergulir pakai `rolling_mean_std`, bukan `rolling().std()`.
2. Tulis class turunan `IncrementalIndicator` di `incremental/indicators.py`: isi `STATE` (nama atribut
   keadaan; hanya angka, `None`, list, atau `Window`), `columns`, `warmup`, dan `update(bar)`.
3. Daftarkan dengan `@register_incremental(nama, batch=..., description=..., purpose=...)`. `purpose` ditulis
   dengan bahasa sehari-hari.
4. Tambahkan nama dan parameternya ke daftar `CASES` di `tests/test_incremental_features.py`. Ada tes yang
   gagal bila indikator terdaftar tidak punya kasus di daftar itu.
5. Jalankan `python scripts/check_feature_parity.py` pada data sungguhan sebelum membuka PR.

Untuk indikator yang hanya ingin DILIHAT di chart Simulasi (garis, kotak, label, dan gambar lain), jalur ini
tidak diperlukan: tulis skrip `@indicator` di bagian "INDIKATOR BUATANMU" di `incremental/batch.py` atau di berkas
baru di `features/custom/`. Manualnya `docs/INDICATOR_MANUAL.md`. Skrip semacam itu tidak dibaca backtest maupun
engine live.

Indikator yang dipakai live engine wajib lewat jalur ini. Indikator batch saja (lihat
`docs/CONTRIBUTING_FEATURES.md`) tetap boleh untuk riset dan chart.
