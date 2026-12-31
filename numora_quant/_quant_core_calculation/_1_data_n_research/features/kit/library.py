"""Skrip siap pakai: indikator umum yang sudah ditulis dengan kit, langsung muncul di daftar Indikator.

Berbeda dengan `examples.py` (bahan salinan untuk belajar), skrip di sini dipakai apa adanya. Menambah satu
skrip = satu fungsi ber-`@indicator` di berkas ini, dengan `use`, `read`, dan `limits` yang jujur.

Semuanya hanya untuk DILIHAT di chart Simulasi dan belum pernah diuji sebagai sinyal.
"""

from __future__ import annotations

from . import color, inputs, ta
from .script import Script, indicator

SQUEEZE_ON = color.white  # di TradingView hitam; latar chart aplikasi ini gelap, jadi hitam tidak terlihat
SQUEEZE_OFF = color.gray
SQUEEZE_NONE = color.blue


@indicator(
    "Squeeze Momentum (LazyBear)",
    key="squeeze_momentum",
    overlay=False,
    group="Momentum",
    use="Menandai saat volatilitas menyempit (Bollinger Bands masuk ke dalam Keltner Channel, disebut squeeze) "
    "dan memperlihatkan arah serta besar momentum, di panel sendiri. Ini Squeeze Momentum Indicator buatan "
    "LazyBear yang populer di TradingView, turunan TTM Squeeze John Carter.",
    read="Titik di garis nol: PUTIH = sedang squeeze (Bollinger Bands di dalam Keltner Channel, pasar sempit); "
    "ABU-ABU = squeeze lepas (Bollinger Bands keluar dari Keltner Channel); BIRU = bukan keduanya. Di "
    "TradingView titik squeeze berwarna hitam; di sini putih karena latar chart gelap. Batang = momentum: hijau "
    "terang = di atas nol dan naik; hijau tua = di atas nol tetapi turun; merah = di bawah nol dan turun; merah "
    "tua = di bawah nol tetapi naik. Cara pakai menurut pembuatnya: tunggu titik abu-abu pertama sesudah "
    "deretan titik putih, lalu lihat batang ada di atas atau di bawah nol.",
    limits="Squeeze hanya berkata pasar sedang sempit, BUKAN ke mana harga akan pergi, dan arah batang saat "
    "squeeze lepas bisa berbalik. Momentum dihitung dari harga yang sudah lewat, jadi selalu terlambat. Pengali "
    "BB bawaan 1,5 mengikuti hitungan skrip yang tampil di TradingView (di sana kotak isian menulis 2,0 tetapi "
    "hitungannya memakai pengali KC, salah ketik yang diakui pembuatnya); isi 2,0 untuk versi perbaikannya. "
    "Belum pernah diuji sebagai sinyal di proyek ini.",
    inputs=(
        inputs.int("bb_length", 20, "Periode BB", minval=2, tooltip="Jumlah candle Bollinger Bands."),
        inputs.float(
            "bb_mult",
            1.5,
            "Pengali BB",
            minval=0.1,
            maxval=10.0,
            tooltip="Lebar Bollinger Bands dalam simpangan baku. 1,5 = sama dengan hitungan di TradingView; "
            "2,0 = versi perbaikan pembuatnya (squeeze lebih jarang).",
        ),
        inputs.int("kc_length", 20, "Periode KC", minval=2, tooltip="Jumlah candle Keltner Channel dan momentum."),
        inputs.float(
            "kc_mult",
            1.5,
            "Pengali KC",
            minval=0.1,
            maxval=10.0,
            tooltip="Lebar Keltner Channel dalam rata-rata rentang candle.",
        ),
        inputs.bool(
            "true_range",
            True,
            "Pakai true range",
            tooltip="Nyala = rentang candle memperhitungkan harga tutup sebelumnya. Mati = high dikurangi low.",
        ),
    ),
    warmup=lambda p: 2 * max(p["bb_length"], p["kc_length"]) + 1,
)
def squeeze_momentum(s: Script) -> None:
    periode_bb, periode_kc = s.inputs["bb_length"], s.inputs["kc_length"]

    # Bollinger Bands: rata-rata harga tutup, ditambah dan dikurangi sekian simpangan baku.
    tengah_bb = ta.sma(s.close, periode_bb)
    lebar_bb = s.inputs["bb_mult"] * ta.stdev(s.close, periode_bb)
    atas_bb, bawah_bb = tengah_bb + lebar_bb, tengah_bb - lebar_bb

    # Keltner Channel: rata-rata harga tutup, ditambah dan dikurangi sekian rata-rata rentang candle.
    tengah_kc = ta.sma(s.close, periode_kc)
    rentang = ta.tr(s.bars) if s.inputs["true_range"] else s.high - s.low
    lebar_kc = s.inputs["kc_mult"] * ta.sma(rentang, periode_kc)
    atas_kc, bawah_kc = tengah_kc + lebar_kc, tengah_kc - lebar_kc

    squeeze = (bawah_bb > bawah_kc) & (atas_bb < atas_kc)  # BB di dalam KC
    lepas = (bawah_bb < bawah_kc) & (atas_bb > atas_kc)  # BB di luar KC

    # Momentum: jarak harga tutup dari titik tengahnya, dihaluskan dengan garis regresi linear.
    tengah_rentang = (ta.highest(s.high, periode_kc) + ta.lowest(s.low, periode_kc)) / 2
    momentum = ta.linreg(s.close - (tengah_rentang + tengah_kc) / 2, periode_kc, 0)
    lalu = ta.nz(momentum.shift(1))  # dibanding candle SEBELUMNYA: tidak melihat ke depan
    hijau = color.where(momentum > lalu, color.lime, color.green)
    merah = color.where(momentum < lalu, color.red, color.maroon)
    s.plot(momentum, "Momentum", hijau.where(momentum > 0, merah), style="columns")

    # Titik di garis nol. Selama pita belum bisa dihitung (awal data), titik tidak digambar.
    warna = color.where(squeeze, SQUEEZE_ON, SQUEEZE_OFF).where(squeeze | lepas, SQUEEZE_NONE)
    siap = atas_bb.notna() & atas_kc.notna()
    s.plot((momentum * 0.0).where(siap), "Squeeze", warna, linewidth=1, style="circles")


__all__ = ["squeeze_momentum"]
