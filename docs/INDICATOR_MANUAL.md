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

## Daftar isi referensi

- Deklarasi dan isian: `indicator`, `inputs.int`, `inputs.float`, `inputs.bool`, `run`
- Gambar: `s.plot`, `s.hline`, `s.fill`, `s.bgcolor`, `s.plotshape`, `s.box`, `s.line`, `s.label`, `s.polyline`
- ta: `ta.atr`, `ta.barssince`, `ta.change`, `ta.cross`, `ta.crossover`, `ta.crossunder`, `ta.cum`, `ta.ema`, `ta.highest`, `ta.linreg`, `ta.lowest`, `ta.na`, `ta.nz`, `ta.pivothigh`, `ta.pivotlow`, `ta.rma`, `ta.roc`, `ta.rsi`, `ta.sma`, `ta.stdev`, `ta.tr`, `ta.valuewhen`, `ta.wma`
- barstate: `barstate.isconfirmed`, `barstate.isfirst`, `barstate.ishistory`, `barstate.islast`, `barstate.islastconfirmedhistory`, `barstate.isnew`, `barstate.isrealtime`
- timeframe: `timeframe.change`, `timeframe.dayofweek`, `timeframe.hour`, `timeframe.htf`, `timeframe.in_minutes`, `timeframe.minute`, `timeframe.of`, `timeframe.period_id`, `timeframe.time`, `timeframe.time_close`
- color: `color.new`, `color.rgb`, `color.where`

## Referensi: Deklarasi dan isian

### indicator()

Daftarkan satu fungsi sebagai indikator. Ditulis sebagai dekorator di atas fungsi skrip.

Sintaks:

```python
indicator(name, *, use, read, limits, key=None, overlay=True, inputs=(), warmup=0, repaints=False, group='Skrip')
```

Argumen:

- `name`: Nama di daftar indikator.
- `use`: Kegunaan, satu atau dua kalimat. WAJIB.
- `read`: Cara membaca gambarnya. WAJIB.
- `limits`: Batasannya (apa yang TIDAK bisa disimpulkan). WAJIB.
- `key`: Nama unik di kode. Kosong = nama fungsinya.
- `overlay`: True = digambar di atas candle; False = di panel sendiri di bawah chart.
- `inputs`: Isian yang bisa diubah di panel setting: `inputs.int(...)`, `inputs.float(...)`, `inputs.bool(...)`.
- `warmup`: Jumlah candle SEBELUM layar yang perlu ikut dihitung supaya nilai di candle pertama layar sudah benar (mis. 20 untuk SMA 20). Boleh fungsi `lambda p: p["period"]`.
- `repaints`: True = keluaran per candle skrip ini memang bergantung pada ujung data. Tes tanpa look-ahead dilewati dan namanya diberi tanda di chart. Biarkan False kecuali benar-benar perlu.
- `group`: Kelompok di daftar indikator, bawaan "Skrip".

Hasil: Dekorator. Fungsi skripnya dikembalikan apa adanya.

Contoh:

```python
@indicator(
    "SMA sederhana",
    use="Rata-rata harga tutup N candle terakhir.",
    read="Harga di atas garis dan garis menanjak: tren naik.",
    limits="Selalu terlambat dari harga. Belum pernah diuji sebagai sinyal.",
    inputs=(inputs.int("period", 20, "Periode", minval=2),),
    warmup=lambda p: p["period"],
)
def sma_sederhana(s):
    s.plot(ta.sma(s.close, s.inputs["period"]), "SMA", color.orange)
```

Catatan:

- `use`, `read`, dan `limits` wajib diisi: itu yang tampil di panel setting indikator.
- Skrip `overlay=False` wajib punya paling sedikit satu `s.plot`, supaya panelnya punya sumbu.
- Dua skrip tidak boleh memakai `key` yang sama.

Padanan Pine: `indicator(title, shorttitle, overlay, ...)`

### inputs.int()

Isian bilangan bulat, mis. periode.

Sintaks:

```python
inputs.int(key, defval, title='', *, minval=1, maxval=5000, tooltip='')
```

Argumen:

- `key`: Nama untuk membaca nilainya di skrip: `s.inputs["key"]`.
- `defval`: Nilai bawaan.
- `title`: Nama di panel setting. Kosong = sama dengan `key`.
- `minval`: Batas bawah (termasuk), bawaan 1.
- `maxval`: Batas atas (termasuk), bawaan 5000.
- `tooltip`: Satu kalimat: apa arti angka ini dan apa akibat mengubahnya.

Hasil: Satu `Input` untuk dimasukkan ke `inputs=(...)` pada `@indicator`.

Contoh:

```python
periode = inputs.int("period", 20, "Periode", minval=2, tooltip="Jumlah candle yang dihitung.")
```

Catatan:

- Isian di luar batas ditolak dengan pesan di layar, tidak dibulatkan diam-diam.

Padanan Pine: `input.int(defval, title, minval, maxval, tooltip)`

### inputs.float()

Isian angka desimal, mis. pengali simpangan baku.

Sintaks:

```python
inputs.float(key, defval, title='', *, minval=0.0, maxval=1000000.0, tooltip='')
```

Argumen:

- `key`: Nama untuk membaca nilainya di skrip: `s.inputs["key"]`.
- `defval`: Nilai bawaan.
- `title`: Nama di panel setting. Kosong = sama dengan `key`.
- `minval`: Batas bawah (termasuk), bawaan 0.
- `maxval`: Batas atas (termasuk), bawaan 1.000.000.
- `tooltip`: Satu kalimat penjelasan.

Hasil: Satu `Input` untuk dimasukkan ke `inputs=(...)` pada `@indicator`.

Contoh:

```python
pengali = inputs.float("mult", 2.0, "Pengali", minval=0.1, maxval=10)
```

Catatan:

- Di kotak isian, koma desimal (2,5) dan titik desimal (2.5) sama-sama diterima.

Padanan Pine: `input.float(defval, title, minval, maxval, tooltip)`

### inputs.bool()

Saklar nyala atau mati.

Sintaks:

```python
inputs.bool(key, defval, title='', *, tooltip='')
```

Argumen:

- `key`: Nama untuk membaca nilainya di skrip: `s.inputs["key"]`.
- `defval`: True (nyala) atau False (mati).
- `title`: Nama di panel setting. Kosong = sama dengan `key`.
- `tooltip`: Satu kalimat penjelasan.

Hasil: Satu `Input` untuk dimasukkan ke `inputs=(...)` pada `@indicator`.

Contoh:

```python
tampil_label = inputs.bool("labels", True, "Tampilkan label")
```

Padanan Pine: `input.bool(defval, title, tooltip)`

### run()

Jalankan satu skrip terdaftar pada tabel candle dan kembalikan semua yang digambarnya.

Sintaks:

```python
run(key, bars, params=None, *, now_ms=None, timeframe_minutes=None)
```

Argumen:

- `key`: Nama skrip (`key` pada `@indicator`, bawaan nama fungsinya).
- `bars`: Tabel candle dengan kolom `open_time` (ms) atau `datetime`, `open`, `high`, `low`, `close`, `volume`.
- `params`: Nilai isian, mis. `{"period": 50}`. Kosong = nilai bawaan.
- `now_ms`: Waktu sekarang (ms UTC) untuk `s.barstate`. Kosong = semua candle sudah tutup.
- `timeframe_minutes`: Timeframe tabel dalam menit. Kosong = dibaca dari jarak antar candle.

Hasil: `ScriptResult`: `plots`, `hlines`, `fills`, `bgcolors`, `shapes`, `boxes`, `lines`, `labels`, `polylines`, `notes`. `hasil.frame()` memberi tabel nilai semua plot.

Contoh:

```python
hasil = run("sma_sederhana", df, {"period": 50})
print(hasil.frame().tail())      # nilai plot di lima candle terakhir
print(len(hasil.boxes))          # jumlah kotak yang digambar
```

Catatan:

- Ini cara tercepat memeriksa skrip tanpa membuka aplikasi: jalankan di notebook atau di tes.

Padanan Pine: tidak ada padanan (di TradingView skrip dijalankan oleh chart)

## Referensi: Gambar

### s.plot()

Gambar satu deret angka: garis, tangga, batang, area, atau titik.

Sintaks:

```python
s.plot(series, title='', color='#2962FF', *, linewidth=2, style='line', linestyle='solid', histbase=0.0, force_overlay=False)
```

Argumen:

- `series`: Deret angka sepanjang tabel candle (mis. `ta.sma(s.close, 20)`). Satu angka = garis datar.
- `title`: Nama plot. Muncul di keterangan chart dan menjadi nama kolom di `hasil.frame()`. Harus unik dalam satu skrip.
- `color`: Satu warna, atau warna per candle dari `color.where(...)`.
- `linewidth`: Tebal garis 1 sampai 10.
- `style`: `"line"`, `"stepline"` (tangga), `"histogram"`, `"columns"` (batang), `"area"`, `"circles"` (titik).
- `linestyle`: `"solid"`, `"dashed"`, `"dotted"`. Hanya untuk `line` dan `stepline`.
- `histbase`: Nilai dasar batang untuk `histogram` dan `columns`, bawaan 0.
- `force_overlay`: True = digambar di atas candle walau skripnya `overlay=False`.

Hasil: Pegangan plot (`PlotRef`), untuk `s.fill`.

Contoh:

```python
rata = s.plot(ta.sma(s.close, 20), "SMA 20", color.orange)
s.plot(s.close - s.open, "Badan", color.where(s.close >= s.open, color.teal, color.red),
       style="columns")
```

Catatan:

- Candle yang nilainya kosong (NaN) tidak digambar; garis terputus di situ.
- Nilai di candle t hanya boleh memakai candle sampai t. Tes menolak plot yang melihat ke depan.
- Gaya Pine `cross`, `areabr`, `linebr`, `stepline_diamond`, dan `steplinebr` belum ada.

Padanan Pine: `plot(series, title, color, linewidth, style, histbase, force_overlay)`

### s.hline()

Garis mendatar tetap selebar chart, mis. batas 70 dan 30 pada RSI.

Sintaks:

```python
s.hline(price, title='', color='#787B86', *, linestyle='dashed', linewidth=1, force_overlay=False)
```

Argumen:

- `price`: Tinggi garis (satu angka).
- `title`: Tulisan kecil di ujung kanan garis.
- `color`: Warna garis.
- `linestyle`: `"solid"`, `"dashed"` (bawaan), `"dotted"`.
- `linewidth`: Tebal garis 1 sampai 10.
- `force_overlay`: True = digambar di atas candle walau skripnya `overlay=False`.

Hasil: Pegangan garis (`HlineRef`), untuk `s.fill`.

Contoh:

```python
atas = s.hline(70, "Jenuh beli", color.red)
bawah = s.hline(30, "Jenuh jual", color.teal)
s.fill(atas, bawah, color.new(color.purple, 92))
```

Catatan:

- Untuk garis yang tingginya berubah tiap candle pakai `s.plot`; untuk garis antara dua titik pakai `s.line`.

Padanan Pine: `hline(price, title, color, linestyle, linewidth)`

### s.fill()

Warnai daerah di antara dua plot, atau di antara dua garis mendatar.

Sintaks:

```python
s.fill(a, b, color=None, title='')
```

Argumen:

- `a`: Hasil `s.plot(...)` atau `s.hline(...)` yang pertama.
- `b`: Yang kedua, harus sejenis dengan `a` (plot dengan plot, hline dengan hline).
- `color`: Warna isi; pakai warna tembus pandang, mis. `color.new(color.blue, 85)`. Untuk dua plot boleh warna per candle dari `color.where(...)`. Kosong = biru tembus pandang.
- `title`: Nama isi (hanya catatan untukmu).

Hasil: Tidak ada.

Contoh:

```python
atas = s.plot(ta.highest(s.high, 20), "Atas", color.teal)
bawah = s.plot(ta.lowest(s.low, 20), "Bawah", color.red)
s.fill(atas, bawah, color.new(color.blue, 90))
```

Catatan:

- Di candle yang salah satu plot-nya kosong, isi tidak digambar.
- Kedua plot harus berada di panel yang sama.

Padanan Pine: `fill(plot1, plot2, color, title)` dan `fill(hline1, hline2, color, title)`

### s.bgcolor()

Warnai latar di belakang candle tertentu, setinggi panel.

Sintaks:

```python
s.bgcolor(color, *, force_overlay=False)
```

Argumen:

- `color`: Warna per candle dari `color.where(syarat, warna)`. Candle yang syaratnya salah tidak diwarnai. Satu warna = semua candle diwarnai.
- `force_overlay`: True = di panel harga walau skripnya `overlay=False`.

Hasil: Tidak ada.

Contoh:

```python
akhir_pekan = timeframe.dayofweek(s.bars) >= 6
s.bgcolor(color.where(akhir_pekan, color.new(color.gray, 88)))
```

Catatan:

- Pakai warna yang sangat tembus pandang (transp 85 sampai 95) supaya candle tetap terbaca.

Padanan Pine: `bgcolor(color, force_overlay)`

### s.plotshape()

Gambar tanda kecil (segitiga, panah, lingkaran, ...) di tiap candle yang syaratnya benar.

Sintaks:

```python
s.plotshape(when, title='', *, style='triangleup', location='abovebar', color='#2962FF', text='', textcolor='#FFFFFF', size='small', price=None, force_overlay=False)
```

Argumen:

- `when`: Deret benar/salah sepanjang tabel candle; tanda digambar di candle yang True.
- `title`: Nama tanda (hanya catatan untukmu).
- `style`: `"triangleup"`, `"triangledown"`, `"arrowup"`, `"arrowdown"`, `"circle"`, `"square"`, `"diamond"`, `"cross"`, `"xcross"`, `"labelup"`, `"labeldown"`.
- `location`: `"abovebar"` (di atas candle), `"belowbar"` (di bawah candle), `"top"` (tepi atas panel), `"bottom"` (tepi bawah panel), `"absolute"` (di harga `price`).
- `color`: Satu warna atau warna per candle.
- `text`: Tulisan pendek di dekat tanda.
- `textcolor`: Warna tulisan.
- `size`: `"tiny"`, `"small"`, `"normal"`, `"large"`, `"huge"`.
- `price`: Deret tinggi tanda, wajib untuk `location="absolute"`.
- `force_overlay`: True = di panel harga walau skripnya `overlay=False`.

Hasil: Tidak ada.

Contoh:

```python
naik = ta.crossover(s.close, ta.sma(s.close, 20))
s.plotshape(naik, "Potong naik", style="triangleup", location="belowbar", color=color.teal)
```

Catatan:

- `abovebar` dan `belowbar` butuh candle, jadi hanya untuk panel harga (`overlay=True` atau `force_overlay=True`).
- Tanda tidak dibatasi 500: yang dikirim ke chart hanya tanda di candle yang tampil di layar.

Padanan Pine: `plotshape(series, title, style, location, color, text, textcolor, size, force_overlay)`

### s.box()

Gambar satu kotak dari candle `left` sampai candle `right`, antara harga `top` dan `bottom`.

Sintaks:

```python
s.box(left, top, right, bottom, *, border_color='#2962FF', border_width=1, border_style='solid', bgcolor=None, extend='none', xloc='bar_index', text='', text_color='#FFFFFF', text_size='normal', text_halign='center', text_valign='center', force_overlay=False)
```

Argumen:

- `left`: Tepi kiri: nomor candle (bawaan) atau waktu ms bila `xloc="bar_time"`.
- `top`: Harga tepi atas.
- `right`: Tepi kanan: nomor candle atau waktu ms. Boleh melewati candle terakhir.
- `bottom`: Harga tepi bawah.
- `border_color`: Warna garis tepi.
- `border_width`: Tebal garis tepi 1 sampai 10.
- `border_style`: `"solid"`, `"dashed"`, `"dotted"`.
- `bgcolor`: Warna isi. Kosong = biru tembus pandang.
- `extend`: `"none"`, `"left"`, `"right"`, `"both"`: kotak diteruskan sampai tepi chart.
- `xloc`: `"bar_index"` (nomor candle) atau `"bar_time"` (waktu ms UTC).
- `text`: Tulisan di dalam kotak.
- `text_color`: Warna tulisan.
- `text_size`: `"tiny"`, `"small"`, `"normal"`, `"large"`, `"huge"`.
- `text_halign`: `"left"`, `"center"`, `"right"`.
- `text_valign`: `"top"`, `"center"`, `"bottom"`.
- `force_overlay`: True = di panel harga walau skripnya `overlay=False`.

Hasil: Catatan kotak (dict). Boleh diubah sesudahnya, mis. `kotak["right"]`; biasanya tidak perlu.

Contoh:

```python
# Kotak dari candle 10 sampai 30, antara harga tertinggi dan terendah rentang itu.
s.box(10, float(s.high.iloc[10:31].max()), 30, float(s.low.iloc[10:31].min()),
      bgcolor=color.new(color.blue, 88), text="Rentang")
```

Catatan:

- Nomor candle dihitung dari candle pertama yang DIMUAT (0), bukan dari candle pertama di layar.
- Paling banyak 500 kotak; yang lebih lama dibuang.

Padanan Pine: `box.new(left, top, right, bottom, border_color, border_width, border_style, extend, xloc, bgcolor,
text, text_size, text_color, text_halign, text_valign, force_overlay)`

### s.line()

Gambar satu garis lurus dari titik (x1, y1) ke titik (x2, y2).

Sintaks:

```python
s.line(x1, y1, x2, y2, *, color='#2962FF', width=1, style='solid', extend='none', xloc='bar_index', force_overlay=False)
```

Argumen:

- `x1`: Candle titik pertama: nomor candle (bawaan) atau waktu ms bila `xloc="bar_time"`.
- `y1`: Harga titik pertama.
- `x2`: Candle titik kedua. Boleh melewati candle terakhir.
- `y2`: Harga titik kedua.
- `color`: Warna garis.
- `width`: Tebal garis 1 sampai 10.
- `style`: `"solid"`, `"dashed"`, `"dotted"`.
- `extend`: `"none"`, `"left"`, `"right"`, `"both"`: garis diteruskan dengan kemiringan yang sama.
- `xloc`: `"bar_index"` atau `"bar_time"`.
- `force_overlay`: True = di panel harga walau skripnya `overlay=False`.

Hasil: Catatan garis (dict).

Contoh:

```python
# Garis mendatar di harga tutup terakhir, dari 50 candle lalu sampai 10 candle ke depan.
harga = float(s.close.iloc[-1])
s.line(s.last - 50, harga, s.last + 10, harga, color=color.orange, style="dashed")
```

Catatan:

- Gaya panah Pine (`style_arrow_left` dan sejenisnya) belum ada.
- Paling banyak 500 garis; yang lebih lama dibuang.

Padanan Pine: `line.new(x1, y1, x2, y2, xloc, extend, color, style, width, force_overlay)`

### s.label()

Gambar satu label: tulisan di dalam kotak kecil yang menunjuk ke satu titik.

Sintaks:

```python
s.label(x, y, text, *, color='#2962FF', textcolor='#FFFFFF', style='label_down', size='normal', yloc='price', xloc='bar_index', force_overlay=False)
```

Argumen:

- `x`: Candle tempat label: nomor candle (bawaan) atau waktu ms bila `xloc="bar_time"`.
- `y`: Harga yang ditunjuk. Diabaikan bila `yloc` bukan `"price"`.
- `text`: Isi label. Baris baru ditulis `\n`.
- `color`: Warna kotak label.
- `textcolor`: Warna tulisan.
- `style`: `"label_down"` (kotak di atas titik, menunjuk ke bawah), `"label_up"` (kotak di bawah titik), `"label_left"` (kotak di kanan titik), `"label_right"` (kotak di kiri titik), `"label_center"` (kotak tepat di titik), `"none"` (tulisan saja tanpa kotak).
- `size`: `"tiny"`, `"small"`, `"normal"`, `"large"`, `"huge"`.
- `yloc`: `"price"` (di harga `y`), `"abovebar"` (di atas candle), `"belowbar"` (di bawah candle).
- `xloc`: `"bar_index"` atau `"bar_time"`.
- `force_overlay`: True = di panel harga walau skripnya `overlay=False`.

Hasil: Catatan label (dict).

Contoh:

```python
tertinggi = int(s.high.to_numpy().argmax())
s.label(tertinggi, float(s.high.iloc[tertinggi]), f"High {s.high.iloc[tertinggi]:,.1f}",
        color=color.red)
```

Catatan:

- `tooltip` (tulisan saat kursor di atas label) dan `textalign` dari Pine belum ada.
- Paling banyak 500 label; yang lebih lama dibuang.

Padanan Pine: `label.new(x, y, text, xloc, yloc, color, style, textcolor, size, force_overlay)`

### s.polyline()

Gambar garis yang menyambung banyak titik berurutan, mis. zigzag.

Sintaks:

```python
s.polyline(points, *, line_color='#2962FF', fill_color=None, line_style='solid', line_width=1, closed=False, curved=False, xloc='bar_index', force_overlay=False)
```

Argumen:

- `points`: Daftar titik `(x, y)`: x = nomor candle (bawaan) atau waktu ms, y = harga. Minimal dua titik.
- `line_color`: Warna garis.
- `fill_color`: Warna isi bentuk. Kosong = tidak diisi.
- `line_style`: `"solid"`, `"dashed"`, `"dotted"`.
- `line_width`: Tebal garis 1 sampai 10.
- `closed`: True = titik terakhir disambung kembali ke titik pertama.
- `curved`: True = sambungan dilengkungkan.
- `xloc`: `"bar_index"` atau `"bar_time"`.
- `force_overlay`: True = di panel harga walau skripnya `overlay=False`.

Hasil: Catatan polyline (dict).

Contoh:

```python
titik = [(0, float(s.low.iloc[0])), (s.last // 2, float(s.high.max())), (s.last, float(s.low.iloc[-1]))]
s.polyline(titik, line_color=color.yellow, line_width=2)
```

Catatan:

- Titik dipasang sebagai pasangan `(x, y)`, pengganti `chart.point.from_index(x, y)` di Pine.
- Satu polyline paling banyak 10.000 titik; paling banyak 500 polyline per skrip.

Padanan Pine: `polyline.new(points, curved, closed, xloc, line_color, fill_color, line_style, line_width,
force_overlay)`

## Referensi: ta

### ta.atr()

Average True Range (Wilder): rata-rata rentang gerak satu candle, dalam satuan harga.

Sintaks:

```python
ta.atr(df, length=14)
```

Argumen:

- `df`: Tabel candle dengan kolom `high`, `low`, `close`.
- `length`: Periode, bawaan 14.

Hasil: Deret ATR. Kosong sampai ada `length` candle.

Contoh:

```python
stop_long = df["close"] - 2 * ta.atr(df, 14)
```

Catatan:

- Sama persis dengan kolom `atr` dari `batch.atr`.

Padanan Pine: `ta.atr(length)`

### ta.barssince()

Jumlah candle sejak `condition` terakhir kali True. 0 di candle saat ia True.

Sintaks:

```python
ta.barssince(condition)
```

Argumen:

- `condition`: Deret benar/salah.

Hasil: Deret angka. Kosong sebelum `condition` pernah True.

Contoh:

```python
hari_baru = timeframe.change(df, "D")
candle_ke = ta.barssince(hari_baru)   # 0 di candle pertama hari itu, lalu 1, 2, ...
```

Padanan Pine: `ta.barssince(condition)`

### ta.change()

Selisih nilai candle ini dengan `length` candle sebelumnya.

Sintaks:

```python
ta.change(source, length=1)
```

Argumen:

- `source`: Deret angka.
- `length`: Jarak ke belakang, bawaan 1.

Hasil: Deret selisih. `length` baris pertama kosong.

Contoh:

```python
naik = ta.change(df["close"]) > 0
```

Padanan Pine: `ta.change(source, length)`

### ta.cross()

True di candle saat dua deret berpotongan, ke arah mana pun.

Sintaks:

```python
ta.cross(source1, source2)
```

Argumen:

- `source1`: Deret pertama.
- `source2`: Deret kedua, atau satu angka.

Hasil: Deret benar/salah: `crossover` atau `crossunder`.

Contoh:

```python
potong_nol = ta.cross(ta.roc(df["close"], 20), 0)
```

Padanan Pine: `ta.cross(source1, source2)`

### ta.crossover()

True di candle saat `source1` naik memotong `source2`: sekarang di atas, candle sebelumnya di bawah atau sama.

Sintaks:

```python
ta.crossover(source1, source2)
```

Argumen:

- `source1`: Deret pertama.
- `source2`: Deret kedua, atau satu angka (mis. 70).

Hasil: Deret benar/salah. Baris pertama dan baris yang datanya kosong selalu False.

Contoh:

```python
cepat, lambat = ta.ema(df["close"], 20), ta.ema(df["close"], 50)
golden = ta.crossover(cepat, lambat)
```

Padanan Pine: `ta.crossover(source1, source2)`

### ta.crossunder()

True di candle saat `source1` turun memotong `source2`: sekarang di bawah, candle sebelumnya di atas atau sama.

Sintaks:

```python
ta.crossunder(source1, source2)
```

Argumen:

- `source1`: Deret pertama.
- `source2`: Deret kedua, atau satu angka (mis. 30).

Hasil: Deret benar/salah. Baris pertama dan baris yang datanya kosong selalu False.

Contoh:

```python
keluar_jenuh = ta.crossunder(ta.rsi(df["close"], 14), 70)
```

Padanan Pine: `ta.crossunder(source1, source2)`

### ta.cum()

Jumlah berjalan dari candle pertama sampai candle ini. Nilai kosong dihitung 0.

Sintaks:

```python
ta.cum(source)
```

Argumen:

- `source`: Deret angka.

Hasil: Deret jumlah berjalan.

Contoh:

```python
delta = 2 * df["taker_buy_base"] - df["volume"]
cvd = ta.cum(delta)   # cumulative volume delta
```

Catatan:

- Nilainya bergantung pada candle pertama di tabel. Di chart, itu candle pertama yang dimuat, jadi angkanya berubah bila jendela digeser. Yang bermakna adalah bentuk dan selisihnya, bukan angkanya.

Padanan Pine: `ta.cum(source)`

### ta.ema()

Rata-rata eksponensial: candle terbaru berbobot lebih besar. alpha = 2 / (length + 1).

Sintaks:

```python
ta.ema(source, length)
```

Argumen:

- `source`: Deret angka, mis. `df["close"]`.
- `length`: Periode. Makin besar, garis makin halus dan makin lambat.

Hasil: Deret EMA. Sudah berisi sejak candle pertama (nilai awal = nilai pertama `source`), tetapi baru layak dipakai setelah kira-kira 5 x `length` candle.

Contoh:

```python
ema50 = ta.ema(df["close"], 50)
```

Catatan:

- Rumus sama dengan EMA chart (`features/_examples/ema.py`): `ewm(span=length, adjust=False)`.

Padanan Pine: `ta.ema(source, length)`

### ta.highest()

Nilai tertinggi `length` candle terakhir, termasuk candle ini.

Sintaks:

```python
ta.highest(source, length)
```

Argumen:

- `source`: Deret angka, mis. `df["high"]`.
- `length`: Jumlah candle.

Hasil: Deret nilai tertinggi. Kosong sampai ada `length` nilai.

Contoh:

```python
atas = ta.highest(df["high"], 20)
tembus = df["close"] > atas.shift(1)   # bandingkan dengan channel candle SEBELUMNYA
```

Catatan:

- Hasilnya sudah memuat candle ini sendiri, jadi harga tidak pernah bisa di atasnya. Untuk breakout, geser dulu dengan `.shift(1)`.

Padanan Pine: `ta.highest(source, length)`

### ta.linreg()

Nilai garis regresi linear `length` candle terakhir, dibaca di ujung kanannya (candle ini).

Sintaks:

```python
ta.linreg(source, length, offset=0)
```

Argumen:

- `source`: Deret angka, mis. `df["close"]`.
- `length`: Jumlah candle yang dicocokkan dengan garis lurus (minimal 2).
- `offset`: Mundur berapa candle dari ujung kanan garis. 0 (bawaan) = nilai garis di candle ini.

Hasil: Deret nilai garis. Kosong (NaN) sampai ada `length` nilai.

Contoh:

```python
garis = ta.linreg(df["close"], 20)
miring_naik = garis > ta.linreg(df["close"], 20, 1)
```

Catatan:

- Rumusnya kuadrat terkecil biasa: titik potong + kemiringan x (`length` - 1 - `offset`), sama dengan Pine.
- Tiap jendela dihitung sendiri, jadi nilai di candle t tidak berubah saat candle baru masuk.

Padanan Pine: `ta.linreg(source, length, offset)`

### ta.lowest()

Nilai terendah `length` candle terakhir, termasuk candle ini.

Sintaks:

```python
ta.lowest(source, length)
```

Argumen:

- `source`: Deret angka, mis. `df["low"]`.
- `length`: Jumlah candle.

Hasil: Deret nilai terendah. Kosong sampai ada `length` nilai.

Contoh:

```python
bawah = ta.lowest(df["low"], 20)
```

Padanan Pine: `ta.lowest(source, length)`

### ta.na()

True di baris yang nilainya kosong (NaN).

Sintaks:

```python
ta.na(source)
```

Argumen:

- `source`: Deret angka.

Hasil: Deret benar/salah.

Contoh:

```python
belum_siap = ta.na(ta.sma(df["close"], 200))
```

Padanan Pine: `na(x)`

### ta.nz()

Ganti nilai kosong (NaN) dengan `replacement`.

Sintaks:

```python
ta.nz(source, replacement=0.0)
```

Argumen:

- `source`: Deret angka.
- `replacement`: Pengganti nilai kosong, bawaan 0.

Hasil: Deret tanpa nilai kosong.

Contoh:

```python
volume_beli = ta.nz(df["taker_buy_base"])
```

Padanan Pine: `nz(source, replacement)`

### ta.pivothigh()

Puncak: nilai yang lebih tinggi dari `leftbars` candle sebelumnya dan tidak dikalahkan `rightbars` sesudahnya.

Sintaks:

```python
ta.pivothigh(source, leftbars, rightbars)
```

Argumen:

- `source`: Deret angka, biasanya `df["high"]`.
- `leftbars`: Jumlah candle di kiri puncak yang harus lebih rendah.
- `rightbars`: Jumlah candle di kanan puncak yang harus lebih rendah atau sama.

Hasil: Deret yang kosong kecuali di candle KONFIRMASI, yaitu `rightbars` candle SETELAH puncak. Di candle itu isinya harga puncak.

Contoh:

```python
puncak = ta.pivothigh(df["high"], 5, 5)
posisi_konfirmasi = np.flatnonzero(puncak.notna())
posisi_puncak = posisi_konfirmasi - 5      # puncaknya sendiri ada 5 candle sebelum konfirmasi
```

Catatan:

- Puncak baru diketahui setelah `rightbars` candle lewat. Karena itu nilainya ditaruh di candle konfirmasi, bukan di candle puncak: menaruhnya di candle puncak berarti melihat masa depan.
- Puncak datar (beberapa candle sama tinggi): candle pertama yang dihitung.

Padanan Pine: `ta.pivothigh(source, leftbars, rightbars)`

### ta.pivotlow()

Lembah: nilai yang lebih rendah dari `leftbars` candle sebelumnya dan tidak dikalahkan `rightbars` sesudahnya.

Sintaks:

```python
ta.pivotlow(source, leftbars, rightbars)
```

Argumen:

- `source`: Deret angka, biasanya `df["low"]`.
- `leftbars`: Jumlah candle di kiri lembah yang harus lebih tinggi.
- `rightbars`: Jumlah candle di kanan lembah yang harus lebih tinggi atau sama.

Hasil: Deret yang kosong kecuali di candle KONFIRMASI (`rightbars` candle setelah lembah), berisi harga lembah.

Contoh:

```python
lembah = ta.pivotlow(df["low"], 5, 5)
```

Catatan:

- Sama dengan `pivothigh`: lembah baru diketahui setelah `rightbars` candle lewat.

Padanan Pine: `ta.pivotlow(source, leftbars, rightbars)`

### ta.rma()

Perataan Wilder (dipakai RSI dan ATR). alpha = 1 / length.

Sintaks:

```python
ta.rma(source, length)
```

Argumen:

- `source`: Deret angka.
- `length`: Periode.

Hasil: Deret hasil perataan. Nilai pertamanya adalah rata-rata sederhana `length` nilai pertama `source`; sebelum itu kosong.

Contoh:

```python
atr14 = ta.rma(ta.tr(df), 14)   # sama dengan ta.atr(df, 14)
```

Padanan Pine: `ta.rma(source, length)`

### ta.roc()

Perubahan dalam persen terhadap `length` candle sebelumnya: 100 x (sekarang - dulu) / dulu.

Sintaks:

```python
ta.roc(source, length)
```

Argumen:

- `source`: Deret angka.
- `length`: Jarak ke belakang.

Hasil: Deret persen. `length` baris pertama kosong.

Contoh:

```python
momentum = ta.roc(df["close"], 168)
```

Padanan Pine: `ta.roc(source, length)`

### ta.rsi()

Relative Strength Index (Wilder), skala 0 sampai 100.

Sintaks:

```python
ta.rsi(source, length=14)
```

Argumen:

- `source`: Deret angka, biasanya `df["close"]`.
- `length`: Periode, bawaan 14.

Hasil: Deret RSI. Kosong sampai ada `length` perubahan harga. Harga yang diam total memberi 50.

Contoh:

```python
rsi14 = ta.rsi(df["close"], 14)
jenuh_beli = rsi14 > 70
```

Catatan:

- Sama persis dengan kolom `rsi` dari `batch.rsi`.

Padanan Pine: `ta.rsi(source, length)`

### ta.sma()

Rata-rata sederhana `length` candle terakhir, termasuk candle ini.

Sintaks:

```python
ta.sma(source, length)
```

Argumen:

- `source`: Deret angka, mis. `df["close"]`.
- `length`: Jumlah candle yang dirata-rata.

Hasil: Deret rata-rata. Kosong (NaN) sampai ada `length` nilai.

Contoh:

```python
ma20 = ta.sma(df["close"], 20)
```

Catatan:

- Tiap jendela dihitung sendiri (`rolling_mean_std`), jadi hasilnya tidak bergeser oleh galat pembulatan pada data yang sangat panjang.

Padanan Pine: `ta.sma(source, length)`

### ta.stdev()

Simpangan baku `length` candle terakhir.

Sintaks:

```python
ta.stdev(source, length, biased=True)
```

Argumen:

- `source`: Deret angka.
- `length`: Jumlah candle (minimal 2).
- `biased`: True (bawaan, sama dengan Pine) = simpangan baku populasi, dibagi N. False = simpangan baku sampel, dibagi N - 1.

Hasil: Deret simpangan baku. Kosong sampai ada `length` nilai.

Contoh:

```python
tengah = ta.sma(df["close"], 20)
atas = tengah + 2 * ta.stdev(df["close"], 20)
```

Catatan:

- Bollinger Bands bawaan aplikasi ini (`batch.bollinger`) memakai simpangan baku SAMPEL. Untuk angka yang sama dengan itu pakai `biased=False`; untuk angka yang sama dengan TradingView pakai bawaan.

Padanan Pine: `ta.stdev(source, length, biased)`

### ta.tr()

True range tiap candle: terbesar dari high - low, |high - close lalu|, |low - close lalu|.

Sintaks:

```python
ta.tr(df)
```

Argumen:

- `df`: Tabel candle dengan kolom `high`, `low`, `close`.

Hasil: Deret true range. Candle pertama memakai high - low.

Contoh:

```python
rentang = ta.tr(df)
```

Padanan Pine: `ta.tr`

### ta.valuewhen()

Nilai `source` pada saat `condition` terakhir kali True, dibawa terus sampai True berikutnya.

Sintaks:

```python
ta.valuewhen(condition, source, occurrence=0)
```

Argumen:

- `condition`: Deret benar/salah.
- `source`: Deret angka yang nilainya diambil.
- `occurrence`: 0 = kejadian terakhir (bawaan), 1 = kejadian sebelum itu, dan seterusnya.

Hasil: Deret angka. Kosong sebelum ada cukup kejadian.

Contoh:

```python
hari_baru = timeframe.change(df, "D")
buka_hari_ini = ta.valuewhen(hari_baru, df["open"])        # harga buka hari berjalan
buka_kemarin = ta.valuewhen(hari_baru, df["open"], 1)      # harga buka hari sebelumnya
```

Padanan Pine: `ta.valuewhen(condition, source, occurrence)`

### ta.wma()

Rata-rata tertimbang linear: candle ini berbobot `length`, candle sebelumnya `length - 1`, dan seterusnya.

Sintaks:

```python
ta.wma(source, length)
```

Argumen:

- `source`: Deret angka.
- `length`: Jumlah candle.

Hasil: Deret WMA. Kosong sampai ada `length` nilai, dan kosong bila ada nilai kosong di dalam jendela.

Contoh:

```python
wma20 = ta.wma(df["close"], 20)
```

Padanan Pine: `ta.wma(source, length)`

## Referensi: barstate

### barstate.isconfirmed()

True di candle yang sudah tutup.

Sintaks:

```python
barstate.isconfirmed(df, *, now_ms=None, tf=None)
```

Argumen:

- `df`: Tabel candle dengan kolom `open_time` (milidetik) atau `datetime`.
- `now_ms`: Waktu sekarang dalam milidetik (UTC). Kosong = semua candle dianggap sudah tutup, yang benar untuk candle store, riset, dan chart Simulasi.
- `tf`: Timeframe tabel. Kosong = dibaca dari jarak antar candle. Hanya dipakai bila `now_ms` diisi.

Hasil: Deret benar/salah: waktu tutup candle (buka + satu timeframe) tidak lebih dari `now_ms`.

Contoh:

```python
sah = barstate.isconfirmed(df)
sinyal = ta.crossover(df["close"], ta.sma(df["close"], 20)) & sah
```

Catatan:

- Sinyal sebaiknya hanya dibaca di candle yang sudah tutup. High, low, dan close candle berjalan masih berubah.

Padanan Pine: `barstate.isconfirmed`

### barstate.isfirst()

True hanya di candle pertama tabel.

Sintaks:

```python
barstate.isfirst(df)
```

Argumen:

- `df`: Tabel candle.

Hasil: Deret benar/salah.

Contoh:

```python
awal = barstate.isfirst(df)
```

Catatan:

- "Candle pertama" adalah candle pertama yang dimuat, bukan candle pertama sejarah pasar. Di chart ia bergeser bila jendela digeser.

Padanan Pine: `barstate.isfirst`

### barstate.ishistory()

True di candle riwayat, yaitu candle yang sudah tutup.

Sintaks:

```python
barstate.ishistory(df, *, now_ms=None, tf=None)
```

Argumen:

- `df`: Tabel candle.
- `now_ms`: Waktu sekarang dalam milidetik (UTC). Kosong = semua candle adalah riwayat.
- `tf`: Timeframe tabel. Kosong = dibaca dari jarak antar candle.

Hasil: Deret benar/salah, sama dengan `isconfirmed`.

Contoh:

```python
riwayat = barstate.ishistory(df)
```

Padanan Pine: `barstate.ishistory`

### barstate.islast()

True hanya di candle terakhir tabel.

Sintaks:

```python
barstate.islast(df)
```

Argumen:

- `df`: Tabel candle.

Hasil: Deret benar/salah.

Contoh:

```python
posisi = int(np.flatnonzero(barstate.islast(df))[0])   # sama dengan len(df) - 1
s.label(posisi, float(df["close"].iloc[-1]), "harga terakhir")
```

Catatan:

- HANYA untuk gambar (label atau garis di candle terakhir). Jangan dipakai untuk nilai plot atau sinyal: candle mana yang "terakhir" baru diketahui setelah data berakhir, jadi itu melihat ke depan. Skrip yang plot-nya bergantung pada `islast` ditolak oleh tes.

Padanan Pine: `barstate.islast`

### barstate.islastconfirmedhistory()

True hanya di candle tutup yang terakhir.

Sintaks:

```python
barstate.islastconfirmedhistory(df, *, now_ms=None, tf=None)
```

Argumen:

- `df`: Tabel candle.
- `now_ms`: Waktu sekarang dalam milidetik (UTC). Kosong = candle terakhir tabel.
- `tf`: Timeframe tabel. Kosong = dibaca dari jarak antar candle.

Hasil: Deret benar/salah. Semua False bila belum ada candle yang tutup.

Contoh:

```python
akhir = barstate.islastconfirmedhistory(df)
```

Catatan:

- Sama dengan `islast`: hanya untuk gambar, bukan untuk nilai plot atau sinyal.

Padanan Pine: `barstate.islastconfirmedhistory`

### barstate.isnew()

True di semua candle.

Sintaks:

```python
barstate.isnew(df)
```

Argumen:

- `df`: Tabel candle.

Hasil: Deret yang seluruhnya True.

Contoh:

```python
baru = barstate.isnew(df)
```

Catatan:

- Di Pine, `isnew` membedakan pembaruan pertama candle berjalan dari pembaruan berikutnya. Di sini tiap candle dihitung sekali per perhitungan, jadi semuanya "baru". Fungsi ini ada supaya skrip Pine bisa disalin tanpa membuang barisnya.

Padanan Pine: `barstate.isnew`

### barstate.isrealtime()

True di candle yang masih berjalan (belum tutup).

Sintaks:

```python
barstate.isrealtime(df, *, now_ms=None, tf=None)
```

Argumen:

- `df`: Tabel candle.
- `now_ms`: Waktu sekarang dalam milidetik (UTC). Kosong = tidak ada candle berjalan, semua False.
- `tf`: Timeframe tabel. Kosong = dibaca dari jarak antar candle.

Hasil: Deret benar/salah, kebalikan `isconfirmed`.

Contoh:

```python
berjalan = barstate.isrealtime(df, now_ms=1_767_225_600_000, tf=60)
```

Padanan Pine: `barstate.isrealtime`

## Referensi: timeframe

### timeframe.change()

True di candle pertama tiap periode `tf` yang baru.

Sintaks:

```python
timeframe.change(df, tf, *, start_utc_hour=0)
```

Argumen:

- `df`: Tabel candle dengan kolom `open_time` (milidetik) atau `datetime`.
- `tf`: Timeframe yang pergantiannya dicari, mis. `"D"` (hari baru), `240`, `"W"`, `"M"`.
- `start_utc_hour`: Jam UTC awal hari, bawaan 0 (= 08.00 WITA).

Hasil: Deret benar/salah. Candle pertama tabel hanya True bila waktunya tepat di awal periode (mis. tepat 08.00 WITA untuk `"D"`); kalau tabel mulai di tengah periode, candle pertamanya False.

Contoh:

```python
hari_baru = timeframe.change(df, "D")
buka_hari = ta.valuewhen(hari_baru, df["open"])   # harga buka hari berjalan, dibawa sepanjang hari
```

Catatan:

- Hanya memakai waktu candle ini dan candle sebelumnya, jadi tidak melihat ke depan.
- `tf` sebaiknya lebih besar dari timeframe tabel. Kalau sama atau lebih kecil, hampir semua candle True.

Padanan Pine: `timeframe.change(timeframe)`

### timeframe.dayofweek()

Hari tiap candle sebagai angka: Senin = 1 sampai Minggu = 7.

Sintaks:

```python
timeframe.dayofweek(df, *, start_utc_hour=0)
```

Argumen:

- `df`: Tabel candle dengan kolom `open_time` (milidetik) atau `datetime`.
- `start_utc_hour`: Jam UTC awal hari, bawaan 0 (= 08.00 WITA).

Hasil: Deret bilangan bulat 1 sampai 7.

Contoh:

```python
akhir_pekan = timeframe.dayofweek(df) >= 6   # Sabtu dan Minggu
```

Catatan:

- Hari mengikuti hari aplikasi: mulai 08.00 WITA. Candle Senin 07.00 WITA masih dihitung hari Minggu.

Padanan Pine: `dayofweek` (di Pine Minggu = 1; di sini Senin = 1)

### timeframe.hour()

Jam buka tiap candle (0 sampai 23) di zona waktu `tz`.

Sintaks:

```python
timeframe.hour(df, tz='Asia/Makassar')
```

Argumen:

- `df`: Tabel candle dengan kolom `open_time` (milidetik) atau `datetime`.
- `tz`: Zona waktu, bawaan `"Asia/Makassar"` (WITA). Untuk UTC tulis `"UTC"`.

Hasil: Deret bilangan bulat 0 sampai 23.

Contoh:

```python
sesi_asia = timeframe.hour(df).between(8, 15)   # 08.00 sampai 15.59 WITA
```

Padanan Pine: `hour(time, timezone)`

### timeframe.htf()

Candle timeframe lebih besar, disejajarkan ke tiap candle tabel, TANPA melihat ke depan.

Sintaks:

```python
timeframe.htf(df, tf, *, start_utc_hour=0)
```

Argumen:

- `df`: Tabel candle dengan kolom waktu, `open`, `high`, `low`, `close`, dan `volume`.
- `tf`: Timeframe besar, mis. `"D"`, `240`, `"W"`.
- `start_utc_hour`: Jam UTC awal hari, bawaan 0 (= 08.00 WITA).

Hasil: Tabel sepanjang `df` dengan dua kelompok kolom. `open`, `high`, `low`, `close`, `volume` = candle besar yang SEDANG BERJALAN, dihitung sampai candle ini saja (high dan low masih bisa berubah). `prev_open`, `prev_high`, `prev_low`, `prev_close`, `prev_volume` = candle besar terakhir yang SUDAH SELESAI (nilainya tetap).

Contoh:

```python
harian = timeframe.htf(df, "D")
di_atas_high_kemarin = df["close"] > harian["prev_high"]
rentang_hari_ini = harian["high"] - harian["low"]
```

Catatan:

- Untuk keputusan, pakai kolom `prev_*`: nilainya sudah final saat candle ini berjalan.
- `prev_*` kosong di periode pertama tabel, dan kosong bila periode tepat sebelumnya tidak ada di data.
- Periode pertama tabel bisa terpotong (tabel mulai di tengah periode); nilainya dihitung dari candle yang ada saja.

Padanan Pine: `request.security(syminfo.tickerid, timeframe, ...)` dengan `lookahead` mati

### timeframe.in_minutes()

Panjang satu timeframe dalam menit.

Sintaks:

```python
timeframe.in_minutes(tf)
```

Argumen:

- `tf`: Timeframe, mis. `60`, `"15"`, `"4h"`, `"D"`, `"W"`.

Hasil: Jumlah menit. `"D"` = 1440, `"W"` = 10080.

Contoh:

```python
timeframe.in_minutes("4h")   # 240
```

Catatan:

- `"M"` (bulan) ditolak karena panjang bulan tidak tetap.

Padanan Pine: `timeframe.in_seconds(timeframe)` (di sini satuannya menit)

### timeframe.minute()

Menit buka tiap candle (0 sampai 59).

Sintaks:

```python
timeframe.minute(df)
```

Argumen:

- `df`: Tabel candle dengan kolom `open_time` (milidetik) atau `datetime`.

Hasil: Deret bilangan bulat 0 sampai 59.

Contoh:

```python
tepat_jam = timeframe.minute(df) == 0
```

Padanan Pine: `minute(time)`

### timeframe.of()

Timeframe tabel candle itu sendiri dalam menit, dibaca dari jarak antar candle.

Sintaks:

```python
timeframe.of(df)
```

Argumen:

- `df`: Tabel candle dengan kolom `open_time` (milidetik) atau `datetime`.

Hasil: Jarak antar candle yang paling sering muncul, dalam menit.

Contoh:

```python
menit = timeframe.of(df)   # 60 untuk candle 1 jam
```

Catatan:

- Butuh paling sedikit dua candle. Lubang di data tidak mengganggu selama sebagian besar candle berjarak normal.

Padanan Pine: `timeframe.period` (di sini hasilnya angka menit)

### timeframe.period_id()

Nomor periode `tf` tempat tiap candle berada. Candle dalam periode yang sama bernomor sama.

Sintaks:

```python
timeframe.period_id(df, tf, *, start_utc_hour=0)
```

Argumen:

- `df`: Tabel candle dengan kolom `open_time` (milidetik) atau `datetime`.
- `tf`: Timeframe periode, mis. `"D"`, `240`, `"W"`, `"M"`.
- `start_utc_hour`: Jam UTC awal hari, bawaan 0 (= 08.00 WITA).

Hasil: Deret bilangan bulat yang naik seiring waktu. Cocok dipakai di `groupby`.

Contoh:

```python
hari = timeframe.period_id(df, "D")
high_hari_berjalan = df["high"].groupby(hari).cummax()   # tertinggi hari itu SAMPAI candle ini
```

Catatan:

- `cummax`, `cummin`, `cumsum`, dan `cumcount` per periode aman. `transform("max")` TIDAK aman: ia menaruh nilai akhir periode di semua candle periode itu, termasuk yang lebih awal (melihat ke depan).
- Untuk `"D"`, hasilnya sama dengan `batch.session_ids`.
- Timeframe menit yang tidak membagi habis 1440 (mis. 45) dihitung dari epoch UTC, sama dengan cara aplikasi menggabung candle, jadi tidak selalu mulai tepat di awal hari.

Padanan Pine: tidak ada padanan langsung (setara `time(timeframe)`)

### timeframe.time()

Waktu buka tiap candle dalam milidetik sejak epoch (UTC).

Sintaks:

```python
timeframe.time(df)
```

Argumen:

- `df`: Tabel candle dengan kolom `open_time` (milidetik) atau `datetime`.

Hasil: Deret bilangan bulat milidetik.

Contoh:

```python
awal = int(timeframe.time(df).iloc[0])
```

Padanan Pine: `time`

### timeframe.time_close()

Waktu tutup tiap candle dalam milidetik sejak epoch (UTC): waktu buka ditambah satu timeframe.

Sintaks:

```python
timeframe.time_close(df, tf=None)
```

Argumen:

- `df`: Tabel candle dengan kolom `open_time` (milidetik) atau `datetime`.
- `tf`: Timeframe tabel. Kosong = dibaca dari jarak antar candle (`timeframe.of`).

Hasil: Deret bilangan bulat milidetik.

Contoh:

```python
tutup = timeframe.time_close(df, 60)
```

Padanan Pine: `time_close`

## Referensi: color

### color.new()

Warna yang sama dengan tingkat tembus pandang baru.

Sintaks:

```python
color.new(color, transp)
```

Argumen:

- `color`: Warna asal, mis. `color.blue` atau `"#2962FF"`.
- `transp`: Tembus pandang 0 (pekat) sampai 100 (tidak terlihat), sama dengan Pine.

Hasil: Teks warna `"rgba(r,g,b,a)"`.

Contoh:

```python
latar = color.new(color.blue, 85)   # biru yang hampir tembus pandang, cocok untuk isi kotak
```

Catatan:

- Untuk isi kotak, `fill`, dan `bgcolor` pakai transp 80 sampai 95 supaya candle di belakangnya tetap terbaca.

Padanan Pine: `color.new(color, transp)`

### color.rgb()

Warna dari angka merah, hijau, biru (0 sampai 255) dan tingkat tembus pandang.

Sintaks:

```python
color.rgb(red_, green_, blue_, transp=0)
```

Argumen:

- `red_`: Merah, 0 sampai 255.
- `green_`: Hijau, 0 sampai 255.
- `blue_`: Biru, 0 sampai 255.
- `transp`: Tembus pandang 0 (pekat) sampai 100 (tidak terlihat), sama dengan Pine.

Hasil: Teks warna `"rgba(r,g,b,a)"`.

Contoh:

```python
jingga_pudar = color.rgb(255, 152, 0, 70)
```

Padanan Pine: `color.rgb(red, green, blue, transp)`

### color.where()

Warna per candle: `yes` di candle yang syaratnya benar, `no` di candle lainnya.

Sintaks:

```python
color.where(condition, yes, no=None)
```

Argumen:

- `condition`: Deret benar/salah sepanjang tabel candle.
- `yes`: Warna saat syarat benar.
- `no`: Warna saat syarat salah. Kosong (`None`) = tidak digambar di candle itu, sama dengan `na` di Pine.

Hasil: Deret warna per candle. Bisa diisi ke `color=` pada `s.plot`, `s.plotshape`, `s.fill`, dan ke `s.bgcolor`.

Contoh:

```python
warna = color.where(df["close"] >= df["open"], color.teal, color.red)
latar = color.where(df["volume"] > 1000, color.new(color.orange, 85))   # hanya candle bervolume besar
```

Padanan Pine: `condition ? color1 : color2`

## Tabel Pine ke Numora

| Pine | Numora |
| --- | --- |
| `indicator(title, shorttitle, overlay, ...)` | `indicator` |
| `input.int(defval, title, minval, maxval, tooltip)` | `inputs.int` |
| `input.float(defval, title, minval, maxval, tooltip)` | `inputs.float` |
| `input.bool(defval, title, tooltip)` | `inputs.bool` |
| tidak ada padanan (di TradingView skrip dijalankan oleh chart) | `run` |
| `plot(series, title, color, linewidth, style, histbase, force_overlay)` | `s.plot` |
| `hline(price, title, color, linestyle, linewidth)` | `s.hline` |
| `fill(plot1, plot2, color, title)` dan `fill(hline1, hline2, color, title)` | `s.fill` |
| `bgcolor(color, force_overlay)` | `s.bgcolor` |
| `plotshape(series, title, style, location, color, text, textcolor, size, force_overlay)` | `s.plotshape` |
| `box.new(left, top, right, bottom, border_color, border_width, border_style, extend, xloc, bgcolor,
text, text_size, text_color, text_halign, text_valign, force_overlay)` | `s.box` |
| `line.new(x1, y1, x2, y2, xloc, extend, color, style, width, force_overlay)` | `s.line` |
| `label.new(x, y, text, xloc, yloc, color, style, textcolor, size, force_overlay)` | `s.label` |
| `polyline.new(points, curved, closed, xloc, line_color, fill_color, line_style, line_width,
force_overlay)` | `s.polyline` |
| `ta.atr(length)` | `ta.atr` |
| `ta.barssince(condition)` | `ta.barssince` |
| `ta.change(source, length)` | `ta.change` |
| `ta.cross(source1, source2)` | `ta.cross` |
| `ta.crossover(source1, source2)` | `ta.crossover` |
| `ta.crossunder(source1, source2)` | `ta.crossunder` |
| `ta.cum(source)` | `ta.cum` |
| `ta.ema(source, length)` | `ta.ema` |
| `ta.highest(source, length)` | `ta.highest` |
| `ta.linreg(source, length, offset)` | `ta.linreg` |
| `ta.lowest(source, length)` | `ta.lowest` |
| `na(x)` | `ta.na` |
| `nz(source, replacement)` | `ta.nz` |
| `ta.pivothigh(source, leftbars, rightbars)` | `ta.pivothigh` |
| `ta.pivotlow(source, leftbars, rightbars)` | `ta.pivotlow` |
| `ta.rma(source, length)` | `ta.rma` |
| `ta.roc(source, length)` | `ta.roc` |
| `ta.rsi(source, length)` | `ta.rsi` |
| `ta.sma(source, length)` | `ta.sma` |
| `ta.stdev(source, length, biased)` | `ta.stdev` |
| `ta.tr` | `ta.tr` |
| `ta.valuewhen(condition, source, occurrence)` | `ta.valuewhen` |
| `ta.wma(source, length)` | `ta.wma` |
| `barstate.isconfirmed` | `barstate.isconfirmed` |
| `barstate.isfirst` | `barstate.isfirst` |
| `barstate.ishistory` | `barstate.ishistory` |
| `barstate.islast` | `barstate.islast` |
| `barstate.islastconfirmedhistory` | `barstate.islastconfirmedhistory` |
| `barstate.isnew` | `barstate.isnew` |
| `barstate.isrealtime` | `barstate.isrealtime` |
| `timeframe.change(timeframe)` | `timeframe.change` |
| `dayofweek` (di Pine Minggu = 1; di sini Senin = 1) | `timeframe.dayofweek` |
| `hour(time, timezone)` | `timeframe.hour` |
| `request.security(syminfo.tickerid, timeframe, ...)` dengan `lookahead` mati | `timeframe.htf` |
| `timeframe.in_seconds(timeframe)` (di sini satuannya menit) | `timeframe.in_minutes` |
| `minute(time)` | `timeframe.minute` |
| `timeframe.period` (di sini hasilnya angka menit) | `timeframe.of` |
| tidak ada padanan langsung (setara `time(timeframe)`) | `timeframe.period_id` |
| `time` | `timeframe.time` |
| `time_close` | `timeframe.time_close` |
| `color.new(color, transp)` | `color.new` |
| `color.rgb(red, green, blue, transp)` | `color.rgb` |
| `condition ? color1 : color2` | `color.where` |

## Warna siap pakai

`color.aqua`, `color.black`, `color.blue`, `color.fuchsia`, `color.gray`, `color.green`, `color.lime`,
`color.maroon`, `color.navy`, `color.olive`, `color.orange`, `color.purple`, `color.red`, `color.silver`,
`color.teal`, `color.white`, `color.yellow`. Warna juga boleh ditulis langsung: `"#2962FF"` atau
`"rgba(41,98,255,0.5)"`.

## Pilihan gaya

| Untuk | Pilihan |
| --- | --- |
| `style` pada `s.plot` | `"line"`, `"stepline"`, `"histogram"`, `"columns"`, `"area"`, `"circles"` |
| Gaya garis (`linestyle`, `style` pada `s.line`, `border_style`, `line_style`) | `"solid"`, `"dashed"`, `"dotted"` |
| `extend` | `"none"`, `"left"`, `"right"`, `"both"` |
| `xloc` | `"bar_index"`, `"bar_time"` |
| `style` pada `s.plotshape` | `"triangleup"`, `"triangledown"`, `"arrowup"`, `"arrowdown"`, `"circle"`, `"square"`, `"diamond"`, `"cross"`, `"xcross"`, `"labelup"`, `"labeldown"` |
| `location` pada `s.plotshape` | `"abovebar"`, `"belowbar"`, `"top"`, `"bottom"`, `"absolute"` |
| `size`, `text_size` | `"tiny"`, `"small"`, `"normal"`, `"large"`, `"huge"` |
| `style` pada `s.label` | `"label_down"`, `"label_up"`, `"label_left"`, `"label_right"`, `"label_center"`, `"none"` |
| `yloc` pada `s.label` | `"price"`, `"abovebar"`, `"belowbar"` |

## Yang belum ada

Supaya tidak dicari-cari: bagian Pine berikut belum dibuat.

- `barcolor` (mewarnai candle), `plotchar`, `plotarrow`, `plotcandle`, `plotbar`.
- `table` (tabel di sudut chart) dan `linefill`.
- `tooltip` pada label, `textalign`, dan gaya garis panah.
- `alert` dan `alertcondition`, serta semua `strategy.*` (strategi diuji lewat backtest, bukan lewat skrip chart).
- `request.security` untuk simbol lain. Timeframe lebih besar dari simbol yang sama: `timeframe.htf`.
- `input.string`, `input.color`, `input.source`, `input.timeframe`. Yang ada: `inputs.int`, `inputs.float`,
  `inputs.bool`.
- Menghapus atau mengubah objek gambar setelah dibuat (`box.delete`, `line.set_xy1`, ...). Skrip dijalankan
  ulang dari awal tiap kali chart dimuat, jadi cukup gambar keadaan akhirnya.
- Menggambar dengan mouse (garis atau kotak manual).
- Skrip baru tampil di chart Simulasi. Chart live di halaman Execution belum menampilkannya.

## Batas

- Paling banyak 500 objek per jenis (`box`, `line`, `label`, `polyline`) per skrip. Yang lebih lama dibuang dan ada catatannya di bawah chart.
- Paling banyak 64 plot dan 64 hline per skrip.
- Skrip `overlay=False` wajib punya paling sedikit satu `s.plot` di panelnya.
