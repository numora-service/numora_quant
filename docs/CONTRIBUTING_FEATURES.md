# Tambah Indikator Baru ke Pilar 1 (Plug-and-Play)

> **Tujuan:** Drop file → indikator hidup. Tidak perlu sentuh `api.py`, `registry.py`, atau UI.
>
> Panduan ini untuk indikator mode batch (riset dan chart). Indikator yang akan dipakai live engine juga wajib
> punya mode inkremental dan lulus uji paritas: lihat `docs/INCREMENTAL_FEATURES.md`.
>
> Untuk indikator yang digambar di chart Simulasi (plot, fill, kotak, garis, label, polyline) dengan gaya Pine
> Script, pakai `@indicator` dari `features/kit`: lihat `docs/INDICATOR_MANUAL.md`. Berkasnya ditaruh di folder
> `features/custom/` yang sama.

---

## TL;DR — 3 Langkah

```python
# 1. Buat file: numora_quant/_quant_core_calculation/_1_data_n_research/features/custom/my_rsi.py
import pandas as pd
from numora_quant._quant_core_calculation._1_data_n_research.features.registry import register_feature

@register_feature(
    name="rsi",
    columns=["rsi"],
    requires=["close"],
    description="Relative Strength Index",
    tier=2,
    default_params={"period": 14},
)
def rsi(df: pd.DataFrame, *, period: int = 14) -> pd.DataFrame:
    delta = df["close"].diff()
    up = delta.clip(lower=0).rolling(period).mean()
    down = -delta.clip(upper=0).rolling(period).mean()
    df = df.copy()
    df["rsi"] = 100 - (100 / (1 + up / down))
    return df
```

```python
# 2. Pakai dari mana saja
from numora_quant._quant_core_calculation._1_data_n_research.api import load_features
df = load_features("BTCUSDT", "1h", "2026-04-01", "2026-04-30",
                   features=["rsi"], params={"rsi": {"period": 21}})
print(df["rsi"].head())
```

```python
# 3. (Optional) Tambah figure di chart Research
# UI checkbox sudah otomatis muncul di feature_checkbox_grid()!
```

---

## Anatomi `@register_feature(...)`

| Parameter | Tipe | Deskripsi |
|---|---|---|
| `name` | str | **Wajib.** Nama kanonik (lowercase, snake_case). Dipakai user untuk request. |
| `columns` | list[str] | **Wajib.** Kolom output yang ditulis ke DataFrame. Dipakai untuk konflik detection. |
| `requires` | list[str] | Kolom input yang harus ada. Otomatis dicek → `MissingColumnError` kalau hilang. |
| `aliases` | list[str] | Nama alternatif (mis. `["bb"]` untuk `bollinger`). |
| `description` | str | Untuk UI/docstring/help. |
| `tier` | int | `1`=deterministik, `2`=parametric (default), `3`=segmented. |
| `default_params` | dict | Parameter default; user bisa override via `load_features(..., params={"name": {...}})`. |
| `segmented` | bool | True = butuh `Segmented_TPO` sebagai input. Lihat seksi *Segmented Features*. |
| `override` | bool | Replace existing spec dengan nama sama. Default False. |

---

## Signature Fungsi `apply`

### Tier 2 (column-wise) — paling umum

```python
def my_indicator(df: pd.DataFrame, *, param1=default, param2=default) -> pd.DataFrame:
    df = df.copy()           # WAJIB: jangan mutate input
    df["my_col"] = ...       # tulis ke kolom yang dideklarasikan di `columns=`
    return df
```

**Best practice:**
- Selalu `df.copy()` sebelum modifikasi
- Tulis ke kolom yang **persis** ada di parameter `columns`
- Jangan tulis ke kolom yang tidak dideklarasikan (akan menabrak konflik detection)
- Handle `df.empty` early-return untuk safety

### Tier 3 (segmented) — TPO/VP/Footprint pattern

```python
@register_feature(
    name="my_segment_indicator",
    columns=["mysi_top", "mysi_bottom"],
    requires=["datetime", "high", "low", "close", "volume"],
    tier=3,
    segmented=True,    # ← tandai segmented
)
def my_segment_indicator(df, segments, *, hours_segment=24, **_kw):
    """`segments` = list[dict] hasil Segmented_TPO. Berbagi computation dengan TPO/VP/FP."""
    out = df.copy()
    out["mysi_top"] = pd.NA
    out["mysi_bottom"] = pd.NA
    for seg in segments:
        seg_start = pd.to_datetime(seg["Anchor_Time"], utc=True)
        seg_end = seg_start + pd.Timedelta(hours=hours_segment)
        mask = (out["datetime"] >= seg_start) & (out["datetime"] < seg_end)
        out.loc[mask, "mysi_top"] = seg.get("VP_Vah")
        out.loc[mask, "mysi_bottom"] = seg.get("VP_Val")
    return out
```

Keuntungan: `Segmented_TPO` dihitung **sekali** untuk semua feature segmented dalam satu call `load_features()`.

---

## Folder Struktur

```
numora_quant/_quant_core_calculation/_1_data_n_research/features/
├── _examples/             ← demo built-in (jangan diedit)
│   ├── vwap.py
│   ├── bollinger.py
│   └── ema.py
├── custom/                ← ZONA KAMU — drop file di sini
│   └── my_rsi.py
├── _tpo_compute.py        ← logika TPO/VP/Footprint (jangan diubah)
├── segmented.py           ← TPO/VP/FP sebagai SegmentedFeatureSpec
├── registry.py            ← engine plug-and-play
└── ...
```

**Aturan emas:** Hanya tambah file di `custom/`. Folder lain di-maintain oleh tim core.

---

## Plugin Eksternal (Python Package)

Bisa share indikator antar repo lewat entry-point Python:

```toml
# pyproject.toml paket eksternal
[project.entry-points."numora.features"]
my_pack = "my_package.indicators:register_all"
```

```python
# my_package/indicators.py
from numora_quant._quant_core_calculation._1_data_n_research.features.registry import register_feature

@register_feature(name="my_external", ...)
def my_external(df, ...): ...

def register_all():
    """Tidak perlu isi — decorator di atas sudah register saat module di-import."""
    pass
```

`pip install my-package` → otomatis tersedia di `load_features()`.

---

## Kombinasi Indikator (`combine_features`)

```python
from numora_quant._quant_core_calculation._1_data_n_research.features.registry import combine_features

# Validasi sebelum dipakai (deteksi konflik kolom)
specs = combine_features(["vwap", "bollinger", "rsi", "tpo", "footprint"])
# → raise FeatureConflictError kalau dua feature klaim kolom yang sama
```

Atau langsung lewat `load_features()`:

```python
df = load_features("BTCUSDT", "1h", start, end,
                   features=["vwap", "bollinger", "rsi", "tpo", "footprint"],
                   params={
                       "rsi": {"period": 21},
                       "vwap": {"anchor": "session"},
                       "bollinger": {"period": 50, "num_dev": 2.5},
                       "tpo": {"hours_segment": 12},
                   })
```

---

## Cek & Debug

```python
from numora_quant._quant_core_calculation._1_data_n_research.features import (
    list_features, feature_catalog, get_feature
)

list_features()                  # ['aggression', 'bollinger', 'ema', 'footprint', 'tpo', 'vp', 'vwap', ...]
list_features(tier=2)            # cuma column-wise
list_features(segmented=True)    # cuma TPO/VP/Footprint

feature_catalog()                # snapshot lengkap (cocok untuk UI auto-generate)

spec = get_feature("rsi")
spec.requires                    # ['close']
spec.columns                     # ['rsi']
spec.default_params              # {'period': 14}
```

---

## Error Reference

| Error | Kapan | Solusi |
|---|---|---|
| `UnknownFeatureError` | Nama feature tidak di registry | Cek typo, panggil `list_features()` |
| `MissingColumnError` | DataFrame kekurangan kolom `requires` | Cek `requires=` decorator atau seed data lengkap |
| `FeatureConflictError` | Dua feature klaim kolom output yang sama | Rename salah satu kolom output, atau pakai `raise_on_conflict=False` |
| `FeatureRegistryError` | Daftar dua feature dgn nama sama | Pakai `override=True` atau ganti nama |

---

## Checklist Sebelum PR

- [ ] File ada di `features/custom/<nama_indikator>.py`
- [ ] Decorator `@register_feature(...)` lengkap (`name`, `columns`, `requires`)
- [ ] Fungsi pure (tidak mutate input, return df copy)
- [ ] Handle `df.empty` di awal
- [ ] Tambah test di `tests/test_custom_<nama>.py` (kalau di repo utama)
- [ ] Run `pytest numora_quant/_quant_core_calculation/_1_data_n_research/tests/` → semua hijau

---

**Pertanyaan?** Lihat contoh hidup di `features/_examples/vwap.py`, `bollinger.py`, `ema.py`.
