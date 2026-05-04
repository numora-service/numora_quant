"""Feature engineering modules untuk Pilar 1.

CATATAN MIGRASI (lihat docs/blueprint/02_PILAR_1_DATA_RESEARCH.md):
File-file di folder ini di-COPY dari lokasi lama tanpa mengubah satu baris pun
isi fungsinya. Tujuannya supaya output existing TPO/VP/Aggression/Footprint
tetap identik. Pemisahan compute-vs-visual akan dilakukan di tahap berikutnya.

Lokasi asal:
    numora_quant/_quant_core_visual/_1_data_n_research/_components/
        research_cmp/research_cmp_helper/{TPO,tpovp,Aggression,PriceLevel,TPO_hist}.py

Modul tersedia:
    - tpo                : TPO + Volume Profile + Footprint compute & figure helpers
    - tpovp              : TPO + Volume Profile compute (lebih ringkas)
    - aggression         : delta & spike detection
    - price_level        : row size, price bins, value area
    - tpo_historical     : versi historis (multi-day TPO)
"""
