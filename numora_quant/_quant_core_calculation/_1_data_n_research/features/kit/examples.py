"""Lima skrip contoh. Salin salah satunya ke `features/custom/<nama>.py`, ganti `key`-nya, lalu ubah isinya.

Tiap contoh memperlihatkan kelompok fungsi yang berbeda:

    `contoh_kotak_hari`   timeframe.change, barstate.islast, s.box, s.line, s.label, s.bgcolor, s.plot stepline
    `contoh_kanal`        ta.highest/lowest, s.plot, s.fill antara dua plot, ta.crossover, s.plotshape
    `contoh_zigzag`       ta.pivothigh/pivotlow, s.polyline, s.label
    `contoh_macd`         panel sendiri: s.plot columns berwarna per candle, dua garis, s.hline
    `contoh_rsi`          panel sendiri: s.plot, s.hline, s.fill antara dua hline, s.bgcolor, s.plotshape di tepi

Semuanya hanya untuk dilihat dan belum pernah diuji sebagai sinyal.
"""

from __future__ import annotations

import numpy as np

from . import color, inputs, ta, timeframe
from .script import Script, indicator


@indicator(
    "Contoh: kotak hari",
    use="Membingkai tiap hari (mulai 08.00 WITA) dengan kotak setinggi high sampai low hari itu, menandai harga "
    "buka hari, dan menulis lebar rentangnya.",
    read="Kotak = rentang satu hari. Garis putus-putus = harga buka hari itu. Garis tangga = titik tengah rentang "
    "hari yang sedang berjalan (high berjalan + low berjalan, dibagi 2). Latar abu-abu = Sabtu dan Minggu.",
    limits="Kotak hari yang belum selesai masih melebar. Kotak digambar setelah harinya diketahui, jadi JANGAN "
    "dibaca sebagai level yang sudah ada sejak awal hari; untuk itu pakai garis tangganya.",
    inputs=(
        inputs.bool("labels", True, "Label rentang", tooltip="Tulis lebar rentang tiap hari di atas kotaknya."),
        inputs.bool("weekend", True, "Latar akhir pekan", tooltip="Beri latar abu-abu di Sabtu dan Minggu."),
    ),
    warmup=0,
)
def contoh_kotak_hari(s: Script) -> None:
    hari_baru = timeframe.change(s.bars, "D")  # True di candle pertama tiap hari
    hari = timeframe.period_id(s.bars, "D")  # nomor hari tiap candle
    harian = timeframe.htf(s.bars, "D")  # high dan low hari BERJALAN (sampai candle ini saja)

    # Keluaran per candle: aman, hanya memakai candle sampai candle itu.
    s.plot((harian["high"] + harian["low"]) / 2, "Tengah hari berjalan", color.orange, linewidth=1, style="stepline")
    if s.inputs["weekend"]:
        s.bgcolor(color.where(timeframe.dayofweek(s.bars) >= 6, color.new(color.gray, 90)))

    # Objek gambar: satu kotak per hari. Boleh memakai seluruh candle hari itu.
    for _, candles in s.bars.groupby(hari.to_numpy()):
        awal, akhir = int(candles.index[0]), int(candles.index[-1])
        if not hari_baru.iloc[awal]:
            continue  # hari pertama di tabel terpotong; rentangnya tidak utuh
        atas, bawah = float(candles["high"].max()), float(candles["low"].min())
        naik = float(candles["close"].iloc[-1]) >= float(candles["open"].iloc[0])
        warna = color.teal if naik else color.red
        s.box(awal, atas, akhir, bawah, border_color=warna, bgcolor=color.new(warna, 92))
        buka = float(candles["open"].iloc[0])
        s.line(awal, buka, akhir, buka, color=color.gray, style="dashed")
        if s.inputs["labels"]:
            s.label(awal, atas, f"{atas - bawah:,.0f}", color=color.new(warna, 30), style="label_down", size="small")

    # barstate.islast: label di candle terakhir saja.
    if s.n:
        terakhir = int(np.flatnonzero(s.barstate.islast)[0])
        s.label(terakhir + 2, float(s.close.iloc[terakhir]), "terakhir", color=color.blue, style="label_left")


@indicator(
    "Contoh: kanal dan tanda potong",
    use="Kanal high tertinggi dan low terendah N candle terakhir dengan isi di antaranya, ditambah tanda saat "
    "harga tutup memotong rata-ratanya.",
    read="Pita atas dan bawah = batas gerak N candle terakhir. Segitiga hijau di bawah candle = harga tutup "
    "memotong rata-rata ke atas; segitiga merah di atas candle = memotong ke bawah.",
    limits="Kanal memakai candle ini juga, jadi harga tidak pernah tutup di luar kanal. Tanda potong belum pernah "
    "diuji sebagai sinyal dan sering muncul berulang saat harga mendatar.",
    inputs=(
        inputs.int("period", 20, "Periode kanal", minval=2, tooltip="Jumlah candle untuk high tertinggi dan low."),
        inputs.int("average", 20, "Periode rata-rata", minval=2, tooltip="Jumlah candle rata-rata harga tutup."),
    ),
    warmup=lambda p: max(p["period"], p["average"]),
)
def contoh_kanal(s: Script) -> None:
    atas = s.plot(ta.highest(s.high, s.inputs["period"]), "Atas", color.teal, linewidth=1)
    bawah = s.plot(ta.lowest(s.low, s.inputs["period"]), "Bawah", color.red, linewidth=1)
    s.fill(atas, bawah, color.new(color.blue, 93))
    rata = ta.sma(s.close, s.inputs["average"])
    s.plot(rata, "Rata-rata", color.orange, linestyle="dashed")
    s.plotshape(ta.crossover(s.close, rata), "Potong naik", style="triangleup", location="belowbar", color=color.teal)
    s.plotshape(
        ta.crossunder(s.close, rata), "Potong turun", style="triangledown", location="abovebar", color=color.red
    )


@indicator(
    "Contoh: zigzag pivot",
    use="Menyambung puncak dan lembah setempat (pivot) dengan garis zigzag.",
    read="Tiap titik zigzag adalah candle yang high-nya (atau low-nya) paling ekstrem di antara N candle di kiri "
    "dan N candle di kanannya. H = puncak, L = lembah.",
    limits="Pivot baru diketahui N candle SETELAH candle-nya, jadi ujung kanan zigzag selalu tertinggal dan titik "
    "terakhir bisa bertambah. Zigzag hanya menjelaskan masa lalu; ia tidak bisa dipakai memutuskan di candle "
    "pivotnya.",
    inputs=(inputs.int("bars", 5, "Candle kiri dan kanan", minval=1, maxval=100, tooltip="Lebar pivot."),),
    warmup=lambda p: 4 * p["bars"],
)
def contoh_zigzag(s: Script) -> None:
    lebar = s.inputs["bars"]
    puncak = ta.pivothigh(s.high, lebar, lebar).to_numpy()  # nilai muncul di candle KONFIRMASI (pivot + lebar)
    lembah = ta.pivotlow(s.low, lebar, lebar).to_numpy()
    titik: list[tuple[int, float, str]] = []
    for konfirmasi in range(s.n):
        for nilai, jenis in ((puncak[konfirmasi], "H"), (lembah[konfirmasi], "L")):
            if np.isnan(nilai):
                continue
            letak = konfirmasi - lebar  # candle pivot yang sebenarnya
            if titik and titik[-1][2] == jenis:
                lebih_ekstrem = nilai > titik[-1][1] if jenis == "H" else nilai < titik[-1][1]
                if lebih_ekstrem:
                    titik[-1] = (letak, float(nilai), jenis)  # dua puncak berurutan: simpan yang lebih tinggi
                continue
            titik.append((letak, float(nilai), jenis))
    if len(titik) >= 2:
        s.polyline([(x, y) for x, y, _ in titik], line_color=color.yellow, line_width=2)
    for x, y, jenis in titik[-60:]:
        gaya = "label_down" if jenis == "H" else "label_up"
        s.label(x, y, jenis, color=color.new(color.red if jenis == "H" else color.teal, 20), style=gaya, size="tiny")


@indicator(
    "Contoh: MACD",
    overlay=False,
    use="Selisih dua rata-rata eksponensial (cepat dan lambat) beserta garis sinyalnya, di panel sendiri.",
    read="Batang = MACD dikurangi sinyal: hijau saat di atas nol, merah saat di bawah nol; warna pekat = batang "
    "membesar, warna pudar = mengecil. Garis biru = MACD, garis jingga = sinyal.",
    limits="Turunan dari harga tutup, jadi selalu terlambat. Perpotongan MACD dan sinyal belum pernah diuji di "
    "proyek ini.",
    inputs=(
        inputs.int("fast", 12, "Cepat", minval=2, tooltip="Periode rata-rata cepat."),
        inputs.int("slow", 26, "Lambat", minval=3, tooltip="Periode rata-rata lambat."),
        inputs.int("signal", 9, "Sinyal", minval=2, tooltip="Periode perataan garis sinyal."),
    ),
    warmup=lambda p: 5 * max(p["fast"], p["slow"]) + 5 * p["signal"],
)
def contoh_macd(s: Script) -> None:
    macd = ta.ema(s.close, s.inputs["fast"]) - ta.ema(s.close, s.inputs["slow"])
    sinyal = ta.ema(macd, s.inputs["signal"])
    batang = macd - sinyal
    membesar = batang.abs() >= batang.abs().shift(1)  # dibanding candle SEBELUMNYA: tidak melihat ke depan
    hijau = color.where(membesar, color.teal, color.new(color.teal, 55))
    merah = color.where(membesar, color.red, color.new(color.red, 55))
    s.plot(batang, "Histogram", hijau.where(batang >= 0, merah), style="columns")
    s.plot(macd, "MACD", color.blue, linewidth=1)
    s.plot(sinyal, "Sinyal", color.orange, linewidth=1)
    s.hline(0, "", color.gray, linestyle="dotted")


@indicator(
    "Contoh: RSI berpita",
    overlay=False,
    use="RSI Wilder di panel sendiri, dengan pita 30 sampai 70 dan penanda saat RSI keluar dari daerah ekstrem.",
    read="Di atas 70: kenaikan N candle terakhir jauh lebih besar dari penurunannya. Di bawah 30: sebaliknya. "
    "Latar merah atau hijau = RSI sedang di luar pita. Titik di tepi panel = candle saat RSI kembali masuk pita.",
    limits="RSI bisa bertahan lama di luar pita saat tren kuat; keluar pita bukan tanda berbalik. Belum pernah "
    "diuji sebagai sinyal di proyek ini.",
    inputs=(
        inputs.int("period", 14, "Periode", minval=2, tooltip="Jumlah candle perataan Wilder."),
        inputs.int("upper", 70, "Batas atas", minval=50, maxval=100, tooltip="Garis jenuh beli."),
        inputs.int("lower", 30, "Batas bawah", minval=0, maxval=50, tooltip="Garis jenuh jual."),
    ),
    warmup=lambda p: 10 * p["period"],
)
def contoh_rsi(s: Script) -> None:
    rsi = ta.rsi(s.close, s.inputs["period"])
    atas_nilai, bawah_nilai = s.inputs["upper"], s.inputs["lower"]
    s.plot(rsi, "RSI", color.purple)
    atas = s.hline(atas_nilai, "Jenuh beli", color.red)
    bawah = s.hline(bawah_nilai, "Jenuh jual", color.teal)
    s.hline(50, "", color.gray, linestyle="dotted")
    s.fill(atas, bawah, color.new(color.purple, 93))
    s.bgcolor(color.where(rsi > atas_nilai, color.new(color.red, 88)))
    s.bgcolor(color.where(rsi < bawah_nilai, color.new(color.teal, 88)))
    s.plotshape(ta.crossunder(rsi, atas_nilai), "Turun dari atas", style="circle", location="top", color=color.red)
    s.plotshape(ta.crossover(rsi, bawah_nilai), "Naik dari bawah", style="circle", location="bottom", color=color.teal)


__all__ = ["contoh_kanal", "contoh_kotak_hari", "contoh_macd", "contoh_rsi", "contoh_zigzag"]
