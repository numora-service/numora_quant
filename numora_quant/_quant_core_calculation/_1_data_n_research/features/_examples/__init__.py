"""
features/_examples/ — Built-in demo indicators.

Berbeda dengan `features/custom/` (zona milik user), folder ini berisi indikator
contoh yang ship bersama Pilar 1 sebagai bukti hidup bahwa sistem plug-and-play
benar-benar bekerja. Kamu boleh:
    - Pakai langsung di `load_features(features=["vwap", "bollinger", "ema"])`
    - Salin sebagai template untuk indikator kamu sendiri (cukup pindahkan
      file-nya ke `features/custom/<nama_indikator>.py`)

Setiap demo di sini lulus pytest dan terbukti compose dengan TPO/VP/Footprint.
"""
