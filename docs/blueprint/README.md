# 📚 Numora Quant — Blueprint Index

Dokumen perencanaan untuk pengembangan Numora Quant secara terstruktur.

| # | File | Status | Isi |
|---|---|---|---|
| 00 | [00_SECURITY_MIGRATION.md](./00_SECURITY_MIGRATION.md) | ✅ | Wajib dikerjakan duluan: rotasi key + pindah ke `.env` |
| 01 | [01_MASTER_BLUEPRINT.md](./01_MASTER_BLUEPRINT.md) | ✅ | Arsitektur 5 pilar, kontrak data, folder structure |
| 02 | [02_PILAR_1_DATA_RESEARCH.md](./02_PILAR_1_DATA_RESEARCH.md) | ✅ | Detail Pilar 1 (Data Engineering & Research) |
| 03 | [03_PILAR_2_5_ROADMAP.md](./03_PILAR_2_5_ROADMAP.md) | ✅ | Ringkasan Pilar 2 sampai 5 |
| 04 | 04_PILAR_2_STRATEGY_RISK.md | 🔜 | Detail strategi + risk (akan dibuat saat Pilar 1 dimulai) |
| 05 | 05_PILAR_3_BACKTEST.md | 🔜 | |
| 06 | 06_PILAR_4_EXECUTION.md | 🔜 | |
| 07 | 07_PILAR_5_EVALUATION.md | 🔜 | |

## Cara Pakai
1. Baca **00 → 01 → 02 → 03** secara berurutan.
2. Diskusikan tiap blueprint, beri masukan.
3. Setelah Pilar 1 disepakati, baru buat detail untuk Pilar 2.

## Konvensi
- File numbered → urut konseptual.
- Blueprint **tidak berisi kode produksi**, hanya struktur, interface, dan contoh signature.
- Implementasi konkret masuk ke source tree setelah blueprint disetujui.
