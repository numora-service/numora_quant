# Chart simulasi (halaman Strategy, sub-tab Simulasi)

Alamat: `http://localhost:3000/terminal/strategy_n_risk`, tab Strategy, sub-tab **Simulasi**.

Sub-tab ini menggambar trade yang SUDAH tercatat di arsip pengujian di atas candle, supaya terlihat di mana strategi
masuk, di mana stop-nya, dan di mana ia keluar. Cara pakainya meniru TradingView: tombol Indikator membuka daftar,
indikator yang dipilih muncul di chart, dan angkanya (mis. periode) diubah di panel setting yang mengambang.

## Ini bukan pengujian

- Tidak ada strategi yang dijalankan ulang. Trade dibaca dari `research/runs/<nomor catatan>/trades.parquet`.
- Tidak ada yang ditulis ke `research/test_tracker.jsonl`. Jumlah pengujian tidak bertambah.
- Memasang, mengubah, atau menghapus indikator tidak mengubah satu pun trade. Indikator hanya untuk dilihat.
- Catatan yang menyentuh holdout tidak muncul di daftar, dan candle di dalam holdout tidak dibaca.
- Melihat pola di chart lalu menyimpulkan "strategi ini akan untung kalau ditambah indikator X" adalah dugaan,
  bukan bukti. Dugaan itu baru bernilai setelah ditulis di pra-registrasi dan diuji sebagai pengujian baru.

## Cara pakai

1. Pilih catatan di kotak "Catatan pengujian" (mis. `T000023 · meta_impas_donchian · walk-forward · 631 trade · 60 menit`).
2. Pindah trade dengan tombol `‹` dan `›`, atau isi nomor trade lalu tekan **Tampilkan**. Isi tanggal WITA
   (`2024-03-15` atau `2024-03-15 14:00`) lalu tekan **Cari** untuk lompat ke trade pertama sesudah tanggal itu.
3. "Jumlah candle" bebas diisi 50 sampai 2000. Trade terpilih ditaruh di tengah layar.
4. Tekan **Indikator**, ketik untuk mencari, lalu klik nama indikator. Panel setting terbuka; ubah angkanya, tekan
   **Terapkan**. **Bawaan** mengembalikan angka semula. Angka di luar batas ditolak dengan pesan, tidak dibulatkan
   diam-diam.
5. Di kiri atas chart ada satu baris per indikator: ikon mata (sembunyikan atau tampilkan), gerigi (setting), silang
   (hapus). Indikator yang sama boleh dipasang beberapa kali, mis. EMA 20 dan EMA 50.
6. **Profil rentang**: tekan tombolnya (atau pilih "Profil rentang" di daftar), lalu seret di chart dari candle awal
   ke candle akhir. Volume Profile dan TPO dihitung hanya untuk candle di rentang itu, saat mouse dilepas. Seret
   tepi kiri atau kanan untuk memperlebar atau mempersempit; seret pita di dasar rentang untuk memindahnya. Paling
   banyak 8 rentang, masing-masing paling panjang 92 hari. Rentang ikut terhapus saat catatan diganti. Isi dan
   tata letaknya dijelaskan di bagian "Profil rentang" di bawah.
7. Saklar "Zoom roda mouse" mengatur apakah roda mouse men-zoom chart. Tombol perbesar, perkecil, tampilkan semua
   candle, dan muat ulang selalu ada.
8. **Navigator tanggal** (sama dengan yang di tab Research): klik tab kaca kecil di tepi bawah layar
   (`BTCUSDT - tanggal`). Pilih tahun dan bulan di kiri, lalu klik tanggal di kisi kanan atau klik candle di chart
   bulanan di tengah. Chart Simulasi langsung pindah ke hari itu (08.00 WITA sampai 08.00 WITA besoknya). Klik
   tanggal kedua = chart memuat dari tanggal paling awal sampai paling akhir yang dicentang; klik tanggal yang
   sudah dicentang = lepas. Tekan Esc atau klik di luar untuk menutup. Bagian "Navigator tanggal" di bawah
   menjelaskan aturannya.

## Cara membaca chart

| Gambar | Arti |
| --- | --- |
| Kotak hijau atau merah | Satu trade, dari candle masuk sampai candle keluar. Hijau = hasil bersih di atas nol, merah = di bawah nol |
| Garis putus-putus di kotak | Harga stop (dan take profit bila ada) yang tercatat untuk trade itu |
| Panah dan `#nomor` | Candle masuk. Tulisan di candle keluar = alasan keluar dan hasil dalam R |
| Garis strategi | Batas yang dibandingkan strategi dengan harga tutup. Dihitung dengan parameter yang tercatat; pada walk-forward tiap lipatan memakai parameternya sendiri, jadi garis bisa melompat di batas lipatan |
| Batang mendatar per hari | Volume Profile atau TPO hari itu (hari = 08.00 WITA sampai 08.00 WITA) |

Hal yang sering membingungkan:

- Sinyal dihitung saat candle TUTUP, order terisi di harga BUKA candle berikutnya. Karena itu panah masuk ada satu
  candle sesudah candle yang menembus garis.
- Tidak semua tembusan garis menjadi trade. Sinyal bisa ditolak aturan risiko, atau posisi sebelumnya masih terbuka.
- Hasil di kotak adalah hasil bersih: sesudah fee, slippage, dan funding.

## Profil rentang

Tata letaknya mengikuti chart session di tab Research: satu sumbu tegak di dalam rentang, **delta di kiri sumbu**
(hijau = volume candle naik lebih besar, merah = volume candle turun lebih besar) dan **volume total di kanan
sumbu** (abu-abu; lebih terang di dalam value area; baris POC kuning). Garis POC kuning, VAH dan VAL putus-putus.
TPO, bila dinyalakan, digambar di sisi kanan rentang.

Panel setting (gerigi di baris legenda) terbagi dua kelompok:

| Kelompok | Isian | Arti |
| --- | --- | --- |
| Profil | Tick per baris, Value area (%) | Tebal satu baris harga dan besar value area |
| Profil | Volume total (batang kanan), Delta (batang kiri), TPO, Garis POC/VAH/VAL | Saklar gambar |
| Footprint | Footprint segment, Tick per baris segment | Footprint tiap candle chart di dalam rentang |
| Footprint | Footprint session, Tick per baris session | Satu footprint untuk seluruh rentang, di kanan rentang |
| Footprint | Threshold imbalance (%) | Batas imbalance diagonal; 300 = tiga kali lipat |

Cara membaca footprint: tiap baris harga punya dua sel, kiri **Bear** (volume candle 1 menit yang turun) dan kanan
**Bull** (volume candle 1 menit yang naik). Makin pekat selnya makin besar volumenya. Baris kuning = POC. Sel
bergaris tepi = imbalance diagonal (Bull dibanding Bear satu baris di bawahnya, Bear dibanding Bull satu baris di
atasnya). Angka di bawah = delta (Bull dikurangi Bear).

Hal yang perlu diketahui:

- **Tick diperbesar otomatis.** Satu profil paling banyak 800 baris harga. Bila tick yang diminta membuat rentang
  itu lebih dari 800 baris (mis. 200 tick untuk rentang 40 hari), tick dinaikkan ke kelipatan terkecil yang muat,
  dan legenda menulis "dipakai N tick per baris (diminta M: ...)". Sebelum ini rentang seperti itu ditolak dan
  kotaknya kosong.
- **Footprint segment** hanya untuk rentang sampai 300 candle chart, dan baru digambar saat satu candle selebar 14
  piksel atau lebih (perbesar chart). Angka di sel muncul saat selnya cukup lebar dan tinggi. Selama footprint
  per candle tampil, jalur delta dan volume pindah ke kiri luar rentang supaya candle pertama tidak tertutup.
- **Footprint session** menulis angka bila barisnya setinggi 10 piksel atau lebih; bila terlalu tipis, di bawahnya
  ada saran tick yang cukup.
- Rentang yang gagal dihitung tetap digambar sebagai kotak, dan pitanya menulis "tidak digambar: sebabnya".
- Rentang panjang dihitung sekali per potong 24 jam lalu disimpan di memori: 3 bulan pertama kali sekitar 12
  detik, sesudah itu seketika selama aplikasi tidak dimulai ulang.

## Navigator tanggal

Navigator ini komponen yang SAMA dengan milik tab Research (`research_cmp/date_navigator.py`), bukan salinan.
Chart bulanannya Plotly; chart Simulasi tetap lightweight.

- Yang dibuka adalah candle catatan yang sedang dipilih, di timeframe catatan itu, dari 08.00 WITA tanggal paling
  awal sampai 08.00 WITA sesudah tanggal paling akhir. Semua trade arsip di rentang itu ikut digambar, dan kartu
  trade pindah ke trade pertama di rentang itu. Bila tidak ada trade di sana, catatan di bawah chart mengatakannya.
- Kotak "Jumlah candle" tidak dipakai selama chart dibuka dari navigator; jumlahnya mengikuti tanggal. Rentang
  yang lebih panjang dari 2000 candle dipotong ke 2000 candle pertama, dan itu ditulis di catatan bawah chart.
- Tanggal di luar data catatan (termasuk masa holdout) ditolak dengan pesan merah di atas chart; chart yang sedang
  tampil dibiarkan. Chart bulanan di navigator sendiri menampilkan candle harian apa adanya, seperti di Research.
- Tombol **Tampilkan**, panah trade, **Cari**, klik baris tabel, atau ganti catatan mengembalikan chart ke satu
  trade. Memasang, mengubah, dan menghapus indikator atau profil rentang TIDAK keluar dari tanggal yang dipilih.
- Tanggal yang dicentang dipakai bersama dengan tab Research: buka Research sesudah itu, dan chart session di sana
  sudah menunjuk tanggal yang sama. Selama navigator dipakai di Simulasi, chart session Research tidak dihitung
  (hitungannya berat dan tidak tampil di sini), jadi klik tanggal di Simulasi sekitar 1 sampai 3 detik.
- Bukan pengujian: tidak ada strategi yang dijalankan dan hitungan pengujian tidak bertambah.

## Indikator yang tersedia

| Kelompok | Indikator | Letak |
| --- | --- | --- |
| Strategi | Garis strategi | di atas candle |
| Tren | EMA, SMA, VWAP harian | di atas candle |
| Volatilitas | Bollinger Bands, Donchian Channel, ATR, Realized volatility | Bollinger dan Donchian di atas candle; ATR dan volatilitas di panel sendiri |
| Momentum | RSI, Momentum | panel sendiri |
| Order flow | Aggression z-score, Volume delta, Volume | panel sendiri |
| Profil | Volume Profile harian, TPO harian, Profil rentang | di atas candle |
| Level | Level session (high, low, close kemarin, median berjalan) | di atas candle |

Tiap indikator punya tiga keterangan di panel setting: Kegunaan, Cara baca, Batasan. Rumus tidak ditulis ulang:
garis memanggil fungsi batch M2 (yang sama dengan yang dipakai strategi), dan TPO serta Volume Profile dihitung lewat
`Segmented_TPO`, sama dengan tab Research dan chart Execution.

## Batasan

- **Footprint di sini dihitung dari candle 1 menit, bukan dari tiap transaksi.** Data transaksi (aggTrades) hanya
  tersimpan beberapa hari, sedangkan arsip pengujian mencakup bertahun-tahun. Karena itu footprint profil rentang
  memakai `Segmented_TPO` yang sama dengan sumber "candle" di tab Research: sisi Bull dan Bear adalah ARAH candle
  1 menit (naik atau turun), BUKAN pembeli dan penjual agresif. Footprint dari tiap transaksi tetap fitur penuh
  di tab Research (sumber aggTrades) dan chart Execution.
- Footprint hanya ada di dalam profil rentang; tidak ada footprint harian otomatis untuk seluruh layar.
- Volume delta dan Aggression butuh kolom taker buy di candle store. Bila tidak ada, panelnya kosong dan legenda
  menuliskan sebabnya.
- Profil rentang yang lebih panjang dari 24 jam adalah gabungan potongan 24 jam (volume dan TPO tiap baris harga
  dijumlahkan, lalu POC dan value area dihitung dari jumlah itu). Legenda menulis "gabungan N potong 24 jam".
- Profil harian digambar untuk paling banyak 31 hari terakhir di layar.
- Alat gambar (garis, kotak, teks) belum ada.
- Timeframe chart masih mengikuti catatan (mis. 60 menit); belum bisa diisi bebas dalam menit seperti di Research.
  Panel setting enam kartu, footprint per candle dari transaksi, CVD, dan chart per jam atau per menit milik
  Research belum ada di sini (lihat `docs/PROGRESS.md`, "Simulasi setara Research").
- Candle dibaca dari store 1 menit lalu digabung ke timeframe catatan. Candle gabungan yang menitnya tidak lengkap
  tidak digambar, dan jumlahnya ditulis di catatan bawah chart.

## Menambah indikator sendiri

Ada dua cara. Cara yang disarankan sejak 31 Des 2026 adalah **skrip gaya Pine** (`@indicator`), karena bisa
menggambar garis, isi di antara dua garis, tanda, kotak, garis bebas, label, dan polyline, dan tidak perlu menyentuh
berkas katalog. Manualnya: `docs/INDICATOR_MANUAL.md` (ringkasnya juga ada di awal `features/incremental/batch.py`).

```python
# numora_quant/_quant_core_calculation/_1_data_n_research/features/custom/sma_ku.py   (berkas baru)
from numora_quant._quant_core_calculation._1_data_n_research.features.kit import color, indicator, inputs, ta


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

Jalankan ulang aplikasi; "SMA ku" muncul di daftar Indikator, kelompok **Skrip**. Bila skripnya salah, chart tetap
tampil dan baris indikator itu menulis sebabnya ("tidak bisa dihitung: ..."). Lima contoh yang bisa disalin ada di
`features/kit/examples.py` (kotak hari, kanal, zigzag, MACD, RSI berpita).

Cara kedua (lama, hanya garis) tetap berlaku dan dijelaskan di bawah.

### Cara lama: mendaftar di katalog

Cukup satu berkas: `numora_quant/_quant_core_calculation/_2_strategy/chart_indicators.py`. Layar tidak perlu diubah;
setelah didaftarkan, indikatornya langsung muncul di daftar.

Langkah 1: tulis fungsi kecil. Masukannya tabel candle (`bars`) dan angka dari panel setting (`params`). Keluarannya
kamus `{nama garis: deret angka}`. Deret harus sepanjang `bars`.

```python
def _hl2_average(bars: pd.DataFrame, params: Params) -> dict[str, pd.Series]:
    """Rata-rata titik tengah candle, N candle terakhir."""
    middle = (bars["high"] + bars["low"]) / 2          # titik tengah tiap candle
    period = int(params["period"])                      # angka dari panel setting
    return {"HL2": middle.rolling(period).mean()}       # satu garis bernama "HL2"
```

Kolom yang tersedia di `bars`: `open_time` (milidetik UTC), `open`, `high`, `low`, `close`, `volume`,
`taker_buy_base`.

Langkah 2: daftarkan di bagian bawah berkas yang sama.

```python
register(
    ChartIndicator(
        key="hl2_average",                 # nama unik di kode, huruf kecil
        name="Rata-rata HL2",              # nama di daftar
        group="Tren",                      # salah satu dari GROUPS
        use="Rata-rata titik tengah candle N candle terakhir.",
        read="Harga di atas garis: harga sedang di atas rata-rata titik tengahnya.",
        limits="Selalu terlambat dari harga. Belum pernah diuji sebagai sinyal.",
        params=(_period(default=20),),     # satu isian angka: Periode, bawaan 20
        function=_hl2_average,
        warmup=lambda p: int(p["period"]), # candle sebelum layar yang ikut dihitung
    )
)
```

Pilihan lain yang sering dipakai:

| Isian | Arti |
| --- | --- |
| `pane=PANE_OWN` | Digambar di panel sendiri di bawah chart (untuk angka yang bukan harga, mis. RSI) |
| `levels=(Level(70, "70"), Level(30, "30"))` | Garis mendatar tetap di panel sendiri |
| `dashed=("Atas", "Bawah")` | Nama garis yang digambar putus-putus |
| `single=True` | Hanya boleh dipasang sekali |
| `ParamSpec("mult", "Pengali", 2.0, FLOAT, 0.1, 10, "penjelasan")` | Isian desimal dengan batas 0,1 sampai 10 |
| `ParamSpec("show", "Tampilkan", True, BOOL)` | Saklar nyala atau mati |

Tiga aturan yang wajib dipenuhi:

1. **Tidak melihat ke depan.** Nilai di candle t hanya boleh memakai candle sampai t. `rolling`, `ewm`, `shift(n)`
   dengan n positif, dan `cumsum` aman. `shift(-1)`, `.max()` atas seluruh kolom, dan `bfill` TIDAK boleh. Tes
   `test_lines_never_use_later_candles` memeriksa ini untuk semua indikator di katalog.
2. `use`, `read`, dan `limits` wajib diisi, dengan bahasa sehari-hari.
3. `warmup` diisi jumlah candle yang dibutuhkan supaya nilai di candle pertama layar sudah benar (biasanya sama
   dengan periode; untuk EMA dipakai 5 kali periode).

Sesudah menambah, jalankan:

```bash
python -m pytest -q numora_quant/_quant_core_calculation/_2_strategy/tests/test_chart_indicators.py
```

## Menambah garis untuk strategi baru

Strategi yang ingin garisnya tampil mendaftarkan fungsi `plots` saat `register_strategy`. Fungsinya menerima candle
dan parameter strategi, lalu mengembalikan garis yang dibandingkan strategi dengan harga. Contoh dari `tsmom`:

```python
def tsmom_plots(bars, params):
    lookback = int(params["lookback"])
    return {f"Close {lookback} candle lalu": bars["close"].astype(float).shift(lookback)}
```

Nama garis yang memuat kata `LONG` digambar hijau, `SHORT` merah, dan yang diawali `Keluar` putus-putus. `plots` hanya
untuk ditampilkan; backtest dan engine live tidak pernah memanggilnya. Strategi tanpa `plots` (mis. `random_entry`)
tetap bisa dibuka di Simulasi, hanya tanpa garis strategi.

## Letak kode

| Bagian | File |
| --- | --- |
| Katalog indikator (murni) | `numora_quant/_quant_core_calculation/_2_strategy/chart_indicators.py` |
| Kit skrip indikator (murni) | `numora_quant/_quant_core_calculation/_1_data_n_research/features/kit/` |
| Manual skrip indikator | `docs/INDICATOR_MANUAL.md` (dibangkitkan dari docstring kit, jangan diedit tangan) |
| Garis strategi | `plots` di `numora_quant/_quant_core_calculation/_2_strategy/strategies/` |
| Profil rentang dan footprintnya (murni) | `range_profile`, `fit_ticks`, `footprint_rows`, `range_footprints` di `numora_quant/_quant_core_calculation/_4_execution_n_paper_trade/live_profile.py` |
| Penyusun layar (murni) | `numora_quant/_quant_core_calculation/_3_backtest_n_optimizing/sim_view.py` |
| Jendela tanggal (murni) | `days_window`, `_date_window`, `build(window=)` di `sim_view.py` |
| Navigator tanggal (dipakai Research dan Simulasi) | `numora_quant/_quant_core_visual/_1_data_n_research/_components/research_cmp/date_navigator.py` |
| State | `numora_quant/_quant_core_visual/_2_strategy/_sim_states.py` (`open_days`) |
| Tampilan | `numora_quant/_quant_core_visual/_2_strategy/_sim_tab.py` |
| Chart di browser | `assets/numora_live_chart.js` (dipakai juga oleh chart Execution) |
| Tes | `test_chart_indicators.py`, `test_sim_view.py`, `test_live_profile.py`, `test_strategy_sim.py` |
