# Tambah Labeler Baru ke Numora Quant

Panduan ringkas menambah labeler kustom ke Pilar 1 — plug-and-play, tanpa
harus edit registry, runner, atau UI.

## Konvensi Waktu Numora

- **1 daily candle = jam 08:00 sampai jam 08:00 hari berikutnya** (boundary
  sesi Asia, offset `8h`)
- Storage tetap UTC. UI tetap Asia/Makassar.
- Resampler default: `numora_resampler(df, "24h", offset="8h", aggression=True)`
- Semua labeler Tier A/B/C menghormati boundary 08:00 ini

## Tier System

| Tier | Tipe                  | Sumber                  | Contoh built-in                  |
|------|-----------------------|-------------------------|----------------------------------|
| A    | Otomatis (rule-based) | dihitung dari OHLCV     | triple_barrier, forward_return, vp_context, volatility_regime |
| B    | Event-based           | CSV `date,label`        | event_calendar                   |
| C    | Manual overlay        | YAML start/end/label    | manual_overlay                   |

Pilih Tier sesuai sumber datanya. Tier A paling banyak dipakai untuk
analytics karena causal & reproducible.

## Tiga Langkah Tambah Labeler

### 1. Buat file di `labelers/custom/`

```python
# numora_quant/_quant_core_calculation/_1_data_n_research/labelers/custom/momentum_burst.py
"""
Momentum Burst labeler — tandai daily candle dengan close-to-close return
> threshold sebagai 'burst', ≤ negatif threshold sebagai 'crash'.
"""
from __future__ import annotations

import pandas as pd

from ..registry import register_labeler


@register_labeler(
    name="momentum_burst",
    labels=["mb_label"],
    requires=["close"],
    description="Burst (+) / crash (-) berdasarkan close-to-close return",
    tier="A",
    scope="daily",
    default_params={"threshold": 0.03},
    aliases=("mb",),
)
def momentum_burst(df: pd.DataFrame, *, threshold: float = 0.03) -> pd.DataFrame:
    out = df.copy()
    ret = out["close"].pct_change()
    label = pd.Series("flat", index=out.index, dtype="object")
    label = label.mask(ret > threshold, "burst")
    label = label.mask(ret < -threshold, "crash")
    label = label.where(ret.notna(), pd.NA)
    out["mb_label"] = label
    return out
```

### 2. Pakai langsung — tidak perlu edit apa-apa lagi

```python
from numora_quant._quant_core_calculation._1_data_n_research.labelers import (
    apply_labelers, labeler_catalog,
)

print(labeler_catalog())  # momentum_burst sudah muncul

labeled = apply_labelers(daily_df, ["momentum_burst", "triple_barrier"])
```

### 3. UI Reflex otomatis menambah checkbox

`labeler_checkbox_grid()` di `_quant_core_visual/.../labeler_picker.py`
membaca dari `labeler_catalog()` — checkbox kamu muncul tanpa edit code UI.

## Signature Pattern

```python
@register_labeler(
    name="<unique_snake_case>",
    labels=["<output_col_1>", "<output_col_2>"],   # nama kolom output
    requires=["<input_col_1>", ...],               # kolom yg WAJIB ada di df
    description="<satu kalimat>",
    tier="A" | "B" | "C",
    scope="daily" | "intraday" | "any",
    default_params={"<param>": <value>, ...},
    aliases=("<alias1>", ...),                     # opsional
    override=False,                                # True kalau mau replace
)
def my_labeler(df: pd.DataFrame, *, param: type = default) -> pd.DataFrame:
    # 1. Hitung label
    # 2. Tambahkan kolom baru ke COPY df (jangan mutate input)
    # 3. Return DataFrame
```

### Aturan output

- Kolom kategorikal (string) → tipe `object` atau `pd.Categorical`
- Kolom numerik integer → `pd.Int64Dtype()` agar bisa NA
- **Wajib** support `pd.NA` untuk row yang label-nya tidak terdefinisi
  (mis. di awal series saat lookback belum cukup)

## Tier B — Event Calendar

CSV format minimal:

```csv
date,label
2024-04-19,halving_day
2024-11-05,fomc
```

Default path: `configs/event_calendar.csv`. Override via params:

```python
apply_labelers(
    df, ["event_calendar"],
    params_overrides={
        "event_calendar": {"path": "/path/to/calendar.csv", "offset_hours": 8}
    },
)
```

Ingat: kolom `date` di CSV diasumsikan jam 00:00 sesuai offset. Bar pukul
2024-04-19 08:00 WITA — 2024-04-20 07:59 WITA semua dapat label `halving_day`.

## Tier C — Manual Overlay (YAML)

```yaml
overlays:
  - start: 2024-11-05   # inclusive
    end:   2024-11-06   # exclusive
    label: us_election
  - start: 2024-12-31
    end:   2025-01-02
    label: year_end_window
```

Default path: `configs/manual_overlay.yaml`. Override pattern sama dengan Tier B.

Pakai Tier C HANYA untuk anotasi yang tidak bisa di-automate (mis. exchange
glitch, news event yang tidak terdeteksi rule). Kalau ada algoritmanya,
prefer Tier A.

## Broadcast Daily → 1m

Kalau label daily mau dipakai sebagai filter strategy di Pilar 2 (yang
berjalan di TF 1m):

```python
from numora_quant._quant_core_calculation._1_data_n_research.labelers import (
    broadcast_label_to_intraday,
)

intraday_with_label = broadcast_label_to_intraday(
    daily_labeled,
    intraday_1m_df,
    label_columns=["vpc_label", "vol_regime"],
    offset_hours=8,    # jam 08:00 WITA
    suffix="_d",       # vpc_label \u2192 vpc_label_d
)
```

Forward-fill berbasis bucket date — semua bar 1m di hari yang sama dapat
label daily yang sama.

## Plugin Entry-Points (paket eksternal)

Kalau labeler kamu ada di package terpisah (mis. `numora_quant_extras`),
register via entry-point di `pyproject.toml`-nya:

```toml
[project.entry-points."numora.labelers"]
my_labeler = "numora_quant_extras.labelers:my_labeler_module"
```

Saat `numora_quant.labelers` di-import, plugin akan ter-load via
`importlib.metadata.entry_points()`.

## Reference Error

| Exception                       | Kapan diraise                                                   |
|---------------------------------|------------------------------------------------------------------|
| `LabelerMissingColumnError`     | df input tidak punya kolom di `requires`                         |
| `UnknownLabelerError`           | Nama labeler tidak terdaftar (typo atau belum di-import)         |
| `LabelerRegistryError`          | Konflik registrasi (nama sudah ada, tanpa `override=True`)       |

## Tips Best-Practice

1. **Causal only** — labeler Tier A boleh look-ahead untuk kebutuhan riset
   historis (triple barrier butuh data future), TAPI dokumentasikan jelas
   di docstring agar user gak salah pakai sebagai feature realtime.
2. **NA-aware** — kolom output harus tahan NA, jangan asal cast ke `int`.
3. **Pure function** — `df` input tidak boleh dimutasi, selalu kerja di copy.
4. **Test minimal** — tambah 1 test pytest di `tests/test_pillar1_tahap7.py`
   yang verifikasi label valid pada dummy data.
