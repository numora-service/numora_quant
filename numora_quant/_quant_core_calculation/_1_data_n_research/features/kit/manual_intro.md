# Manual Indikator Numora

Manual ini meniru [referensi Pine Script v6](https://www.tradingview.com/pine-script-reference/v6/): tiap fungsi
punya sintaks, argumen, hasil, contoh, catatan, dan padanannya di Pine. Isinya dibangkitkan dari docstring kode
(`features/kit/manual.py`), jadi JANGAN diedit tangan; ubah docstring-nya lalu bangkitkan ulang.

Kit ini untuk membuat indikator yang DILIHAT di chart Simulasi (halaman Strategy > Simulasi). Backtest dan engine
live tidak membacanya, jadi membuat atau mengubah indikator bukan pengujian strategi.

## Mulai cepat

1. Buat berkas baru di `numora_quant/_quant_core_calculation/_1_data_n_research/features/custom/`, mis.
   `sma_ku.py`. Semua berkas di folder itu dimuat otomatis. (Boleh juga menulisnya di bagian bawah
   `features/incremental/batch.py`; `ta`, `barstate`, `timeframe`, `color`, `inputs`, dan `indicator` sudah
   diimpor di sana.)
2. Tulis skripnya:

```python
from numora_quant._quant_core_calculation._1_data_n_research.features.kit import (
    color, indicator, inputs, ta,
)


@indicator(
    "SMA ku",
    use="Rata-rata harga tutup N candle terakhir.",
    read="Harga di atas garis dan garis menanjak: tren naik.",
    limits="Selalu terlambat dari harga. Belum pernah diuji sebagai sinyal.",
    inputs=(inputs.int("period", 20, "Periode", minval=2),),
    warmup=lambda p: p["period"],
)
def sma_ku(s):
    rata = ta.sma(s.close, s.inputs["period"])
    s.plot(rata, "SMA", color.orange)
    s.plotshape(ta.crossover(s.close, rata), style="triangleup", location="belowbar", color=color.teal)
```

3. Jalankan ulang aplikasi, buka Strategy > Simulasi, tekan Indikator, pilih kelompok "Skrip", lalu pilih
   "SMA ku". Isian "Periode" muncul di panel setting indikator itu.

Memeriksa tanpa membuka aplikasi (di notebook atau di tes):

```python
from numora_quant._quant_core_calculation._1_data_n_research.features.kit import run

hasil = run("sma_ku", df, {"period": 50})   # df = tabel candle
print(hasil.frame().tail())                  # nilai tiap plot
print(len(hasil.shapes), hasil.notes)
```

Lima skrip contoh yang siap disalin ada di `features/kit/examples.py` dan muncul di daftar indikator dengan nama
berawalan "Contoh:". Skrip siap pakai (mis. Squeeze Momentum LazyBear, kelompok Momentum) ada di
`features/kit/library.py`; itu juga contoh skrip lengkap yang memakai `ta.linreg` dan warna per candle.

## Beda dengan Pine yang perlu diingat

| Di Pine | Di sini |
| --- | --- |
| Skrip dijalankan sekali per candle; `close` adalah satu angka | Skrip dijalankan SEKALI untuk seluruh tabel; `s.close` adalah deret (satu angka per candle) |
| `close[1]` (nilai candle sebelumnya) | `s.close.shift(1)` |
| `cond ? a : b` | `np.where(cond, a, b)` untuk angka, `color.where(cond, a, b)` untuk warna |
| `if cond` di tiap candle | Hitung deret benar/salah dulu, lalu pakai sebagai syarat: `s.plotshape(cond, ...)`. Untuk objek gambar, ulangi candle yang memenuhi: `for i in np.flatnonzero(cond): s.label(int(i), ...)` |
| `var x = ...` (nilai yang dibawa antar candle) | `ta.valuewhen`, `ta.cum`, `ta.barssince`, atau `groupby(...).cummax()` per periode |
| `na` | `NaN` (`np.nan`); periksa dengan `ta.na(x)`, ganti dengan `ta.nz(x)` |
| `bar_index` | `s.bar_index` (deret 0, 1, 2, ...); candle terakhir = `s.last` |
| `input.int(20, "Periode")` | `inputs.int("period", 20, "Periode")`, dibaca dengan `s.inputs["period"]` |
| `request.security(..., "D", ...)` | `timeframe.htf(s.bars, "D")`; pakai kolom `prev_*` untuk nilai yang sudah final |
| `color.new(color.blue, 80)` | Sama: `color.new(color.blue, 80)` |
| `plot.style_columns`, `line.style_dashed`, `extend.right`, `size.small` | Teks biasa: `"columns"`, `"dashed"`, `"right"`, `"small"`. Salah tulis ditolak dengan pesan yang menyebut pilihan sah |
| `box.new(...)`, `line.new(...)`, `label.new(...)`, `polyline.new(...)` | `s.box(...)`, `s.line(...)`, `s.label(...)`, `s.polyline(...)` |
| Hari mulai 00.00 bursa | Hari mulai 08.00 WITA (= 00.00 UTC), sama dengan seluruh aplikasi |
| `dayofweek`: Minggu = 1 | `timeframe.dayofweek`: Senin = 1, Minggu = 7 |

## Aturan tanpa melihat ke depan

Nilai di candle t hanya boleh memakai candle sampai t. Ini yang membuat gambar di chart sama dengan yang akan
terlihat saat candle itu benar-benar terjadi.

- Keluaran per candle (`s.plot`, `s.fill`, `s.bgcolor`, `s.plotshape`) WAJIB mematuhinya. Tes memotong tabel
  candle di tengah dan menolak skrip yang nilainya berubah.
- Objek gambar (`s.box`, `s.line`, `s.label`, `s.polyline`) boleh bergantung pada ujung data, sama seperti di
  Pine. Kotak "rentang hari ini" misalnya baru utuh setelah harinya selesai. Jangan membacanya sebagai sesuatu
  yang sudah diketahui sejak awal.
- Yang aman: semua fungsi `ta.*`, `shift(angka positif)`, `rolling`, `cummax`/`cummin`/`cumsum`,
  `timeframe.change`, kolom `prev_*` dari `timeframe.htf`.
- Yang melihat ke depan: `shift(-1)`, `transform("max")` per hari, `.max()` seluruh deret untuk nilai plot,
  `barstate.islast` untuk nilai plot, dan menaruh pivot di candle pivotnya (bukan di candle konfirmasi).
- Skrip yang keluaran per candle-nya memang bergantung pada ujung data wajib ditandai `repaints=True` pada
  `@indicator`.

## Data di dalam skrip

Fungsi skrip menerima satu objek, biasanya dinamai `s`.

| Nama | Isi | Padanan Pine |
| --- | --- | --- |
| `s.open`, `s.high`, `s.low`, `s.close`, `s.volume` | Deret angka per candle | `open`, `high`, `low`, `close`, `volume` |
| `s.time` | Waktu buka tiap candle, milidetik UTC | `time` |
| `s.bar_index` | Nomor candle: 0, 1, 2, ... | `bar_index` |
| `s.n`, `s.last` | Jumlah candle dan nomor candle terakhir (satu angka) | `last_bar_index` |
| `s.bars` | Tabel candle lengkap (untuk `timeframe.*`, `ta.atr`, `ta.tr`, dan kolom lain seperti `taker_buy_base`) | - |
| `s.inputs["key"]` | Nilai isian dari panel setting | hasil `input.*` |
| `s.barstate.islast`, `.isfirst`, `.isconfirmed`, `.isnew`, `.ishistory`, `.isrealtime`, `.islastconfirmedhistory` | Deret benar/salah | `barstate.*` |
| `s.timeframe_minutes` | Timeframe chart dalam menit (satu angka) | `timeframe.multiplier` |

Nomor candle dihitung dari candle pertama yang DIMUAT, termasuk candle pemanasan (`warmup`) di kiri layar. Jadi
candle nomor 0 belum tentu candle pertama yang terlihat.
