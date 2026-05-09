"""
features/registry.py — Plug-and-play feature catalog.

Filosofi (Tahap 6):
    Tambah indikator baru harus semudah:
        1. Buat file di `features/custom/my_indicator.py`
        2. Tulis fungsi dengan decorator `@register_feature(...)`
        3. Pakai dari mana saja: `load_features(..., features=["my_indicator"])`

API publik:
    - @register_feature(...) → decorator daftar fungsi sebagai feature
    - FeatureSpec / SegmentedFeatureSpec → bentuk entry registry
    - apply_features(df, names, params) → runner
    - list_features(tier=...) → query
    - get_feature(name) → ambil spec by name (or alias)
    - combine_features(names) → topological order + konflik kolom check
    - MissingColumnError → schema kontrak gagal
    - load_plugin_features() → auto-discover folder custom/ + entry-points

Pattern dukungan:
    - Tier 1 (deterministik) → ditangani di normalize.add_deterministic_features
    - Tier 2 (parametric column-wise) → FeatureSpec biasa, callable(df, **params) -> df
    - Tier 3 (segmented; TPO/VP/Footprint) → SegmentedFeatureSpec, callable
      menerima `segments` hasil Segmented_TPO supaya semua segment-based indicator
      bisa share computation (TPO + VP + Footprint dari satu segment pass).

Backward compat:
    `aggression` masih bisa ditemukan via `FEATURE_REGISTRY["aggression"]` —
    decorator menulis ke registry dict yang sama.
"""

from __future__ import annotations

import importlib
import logging
import pkgutil
import sys
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable
logger = logging.getLogger(__name__) 

import pandas as pd




# =============================================================================
#  EXCEPTIONS
# =============================================================================
class FeatureRegistryError(Exception):
    """Base error untuk registry."""


class MissingColumnError(FeatureRegistryError):
    """Apply gagal karena DataFrame kekurangan kolom yang dibutuhkan."""

    def __init__(self, feature: str, missing: list[str], available: list[str]):
        self.feature = feature
        self.missing = missing
        self.available = available
        super().__init__(
            f"Feature '{feature}' butuh kolom {missing} yang tidak ada di DataFrame. "
            f"Kolom tersedia: {available[:12]}{'...' if len(available) > 12 else ''}"
        )


class FeatureConflictError(FeatureRegistryError):
    """Dua atau lebih feature menulis ke kolom output yang sama."""


class UnknownFeatureError(FeatureRegistryError):
    """Nama feature/alias tidak ada di registry."""


# =============================================================================
#  SPEC TYPES
# =============================================================================
@dataclass(frozen=True)
class FeatureSpec:
    """Spec feature column-wise standar.

    apply: f(df, **params) -> df dengan kolom baru
    requires: kolom input yang harus ada
    columns: kolom output yang ditulis (untuk konflik detection)
    aliases: nama alternatif (mis. 'volume_profile' → 'vp')
    description: docstring untuk UI/CLI/help
    tier: 1=deterministik, 2=parametric, 3=segmented (gunakan SegmentedFeatureSpec)
    """

    name: str
    apply: Callable[..., pd.DataFrame]
    columns: list[str] = field(default_factory=list)
    requires: list[str] = field(default_factory=list)
    aliases: list[str] = field(default_factory=list)
    description: str = ""
    tier: int = 2
    default_params: dict = field(default_factory=dict)

    # Segmented? (default False — diisi True oleh subclass)
    @property
    def is_segmented(self) -> bool:
        return False

    def validate_input(self, df: pd.DataFrame) -> None:
        """Raise MissingColumnError kalau kolom requires tidak lengkap."""
        if df is None or df.empty:
            return
        missing = [c for c in self.requires if c not in df.columns]
        if missing:
            raise MissingColumnError(self.name, missing, list(df.columns))


@dataclass(frozen=True)
class SegmentedFeatureSpec(FeatureSpec):
    """Feature yang butuh segmenting TPO terlebih dulu (TPO/VP/Footprint).

    apply: f(df, segments, **params) -> df
        `segments` = list of dict hasil Segmented_TPO (anchor_time, TPO_Poc, …).

    Ini membuat semua indicator segment-based berbagi satu pass Segmented_TPO
    di runner — tidak compute ulang per feature.
    """

    @property
    def is_segmented(self) -> bool:
        return True


# =============================================================================
#  REGISTRY (singleton dict)
# =============================================================================
FEATURE_REGISTRY: dict[str, FeatureSpec] = {}
_ALIAS_INDEX: dict[str, str] = {}


def _index_aliases(spec: FeatureSpec) -> None:
    """Daftar setiap alias → nama kanonik supaya `get_feature(alias)` jalan."""
    for alias in spec.aliases:
        _ALIAS_INDEX[alias.lower()] = spec.name


def register_spec(spec: FeatureSpec, *, override: bool = False) -> FeatureSpec:
    """Daftar spec ke registry. Idempotent kalau override=True."""
    key = spec.name.lower()
    
    if key in FEATURE_REGISTRY and not override:
        raise FeatureRegistryError(
            f"Feature '{spec.name}' sudah terdaftar. Pakai override=True untuk replace."
        )
        
    FEATURE_REGISTRY[key] = spec
    _index_aliases(spec)
    return spec


def register_feature(
    *,
    name: str,
    columns: list[str],
    requires: list[str] | None = None,
    aliases: list[str] | None = None,
    description: str = "",
    tier: int = 2,
    default_params: dict | None = None,
    segmented: bool = False,
    override: bool = False,
):
    """Decorator: tandai fungsi `apply` sebagai feature.

    Contoh:
        @register_feature(
            name="vwap",
            columns=["vwap", "vwap_upper", "vwap_lower"],
            requires=["close", "volume", "high", "low"],
            description="Volume-Weighted Average Price + bands",
            tier=2,
        )
        def vwap_apply(df, *, anchor="day", num_dev=1.0):
            ...
            return df
    """
    requires = requires or []
    aliases = aliases or []
    default_params = default_params or {}

    def decorator(fn: Callable[..., pd.DataFrame]) -> Callable[..., pd.DataFrame]:
        cls = SegmentedFeatureSpec if segmented else FeatureSpec
        spec = cls(
            name=name,
            apply=fn,
            columns=list(columns),
            requires=list(requires),
            aliases=list(aliases),
            description=description or (fn.__doc__ or "").strip().split("\n")[0],
            tier=tier,
            default_params=dict(default_params),
        )
        register_spec(spec, override=override)
        # Attach metadata ke fungsi (memudahkan introspeksi di test)
        fn.__feature_spec__ = spec  # type: ignore[attr-defined]
        return fn

    return decorator


# =============================================================================
#  RESOLVERS
# =============================================================================
def resolve_name(name: str) -> str:
    """Cari nama kanonik (case-insensitive + alias)."""
    if not isinstance(name, str):
        raise TypeError(f"feature name harus str, dapat {type(name).__name__}")
    key = name.lower()
    if key in FEATURE_REGISTRY:
        return key
    if key in _ALIAS_INDEX:
        return _ALIAS_INDEX[key]
    raise UnknownFeatureError(
        f"Feature '{name}' tidak terdaftar. Tersedia: {sorted(FEATURE_REGISTRY)}"
    )


def get_feature(name: str) -> FeatureSpec:
    """Ambil spec by nama/alias. Raise UnknownFeatureError kalau tidak ada."""
    return FEATURE_REGISTRY[resolve_name(name)]


def list_features(
    tier: int | None = None,
    segmented: bool | None = None,
) -> list[str]:
    """Daftar feature yang terdaftar; filter optional by tier/segmented."""
    out = []
    for key, spec in FEATURE_REGISTRY.items():
        if tier is not None and spec.tier != tier:
            continue
        if segmented is not None and spec.is_segmented != segmented:
            continue
        out.append(key)
    return sorted(out)


def feature_catalog() -> list[dict[str, Any]]:
    """Snapshot data registry — cocok untuk UI auto-generate."""
    return [
        {
            "name": s.name,
            "tier": s.tier,
            "segmented": s.is_segmented,
            "columns": list(s.columns),
            "requires": list(s.requires),
            "aliases": list(s.aliases),
            "description": s.description,
            "default_params": dict(s.default_params),
        }
        for s in sorted(FEATURE_REGISTRY.values(), key=lambda x: (x.tier, x.name))
    ]


# =============================================================================
#  COMBINE / VALIDATION
# =============================================================================
def combine_features(
    names: Iterable[str],
    *,
    raise_on_conflict: bool = True,
) -> list[FeatureSpec]:
    """Resolve list nama → list FeatureSpec, deteksi konflik kolom output.

    Args:
        names: ['vwap', 'bb', 'aggression'] (alias OK)
        raise_on_conflict: kalau True, raise FeatureConflictError saat 2 feature
                           menulis ke kolom yang sama (selain segment-based
                           shared output yg sengaja seperti vp_poc).

    Returns:
        list FeatureSpec (urut sesuai input).
    """
    specs = [get_feature(n) for n in names]
    # cek kolom output saling tabrakan
    seen: dict[str, str] = {}
    for spec in specs:
        for col in spec.columns:
            if col in seen and seen[col] != spec.name:
                if raise_on_conflict:
                    raise FeatureConflictError(
                        f"Kolom '{col}' diklaim oleh '{seen[col]}' DAN '{spec.name}'."
                    )
            seen[col] = spec.name
    return specs


# =============================================================================
#  RUNNER (column-wise features only — segmented punya jalur khusus di api.py)
# =============================================================================
def apply_features(
    df: pd.DataFrame,
    feature_names: list[str],
    params_overrides: dict[str, dict] | None = None,
    *,
    skip_segmented: bool = True,
) -> pd.DataFrame:
    """Apply daftar feature column-wise ke df secara berurutan.

    Args:
        df: DataFrame dasar.
        feature_names: daftar nama feature (alias OK).
        params_overrides: per-feature kwargs override (mis. {"vwap": {"anchor": "session"}})
        skip_segmented: True (default) → lewati feature segmented; runner segmented
                        ditangani di api.py supaya share Segmented_TPO pass.

    Returns:
        df copy dengan kolom-kolom feature ditulis sesuai spec.columns.

    Raises:
        UnknownFeatureError, MissingColumnError.
    """
    if df is None or df.empty:
        return df.copy() if df is not None else df
    out = df.copy()
    overrides = params_overrides or {}

    for raw in feature_names:
        try:
            spec = get_feature(raw)
        except UnknownFeatureError:
            logger.warning("apply_features: feature '%s' tidak dikenal — di-skip", raw)
            continue

        if spec.is_segmented and skip_segmented:
            continue

        spec.validate_input(out)
        params = {**spec.default_params, **overrides.get(spec.name, {}), **overrides.get(raw, {})}
        out = spec.apply(out, **params)
    return out


# =============================================================================
#  AUTO-DISCOVERY
# =============================================================================
_DISCOVERED = False


def load_plugin_features(*, force: bool = False) -> list[str]:
    """Auto-discover feature dari:
        1. Folder `features/custom/` (paket internal — drop-in)
        2. Sub-paket `features._examples` (demo)
        3. Entry-point group `numora.features` (paket eksternal)

    Cukup dipanggil sekali (idempotent). Aman dipanggil lebih dari sekali —
    decorator pakai override=False jadi double-register tidak terjadi karena
    kita guard via _DISCOVERED.

    Returns:
        list nama feature baru yang berhasil terdaftar pada panggilan ini.
    """
    global _DISCOVERED
    if _DISCOVERED and not force:
        return []

    before = set(FEATURE_REGISTRY.keys())

    # 1) Internal folders: features.custom + features._examples
    for pkg_name in (
        "numora_quant._quant_core_calculation._1_data_n_research.features.custom",
        "numora_quant._quant_core_calculation._1_data_n_research.features._examples",
    ):
        try:
            pkg = importlib.import_module(pkg_name)
        except ModuleNotFoundError:
            continue
        if not hasattr(pkg, "__path__"):
            continue
        for _finder, modname, _ispkg in pkgutil.iter_modules(pkg.__path__):
            full = f"{pkg_name}.{modname}"
            try:
                importlib.import_module(full)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Gagal import plugin feature %s: %s", full, exc)

    # 2) Entry points (Python plugin protocol)
    try:
        from importlib.metadata import entry_points

        eps = entry_points()
        # python 3.10+ format: select(group=...). 3.9 format: dict
        if hasattr(eps, "select"):
            group = eps.select(group="numora.features")
        else:  # pragma: no cover
            group = eps.get("numora.features", [])  # type: ignore[attr-defined]
        for ep in group:
            try:
                ep.load()
            except Exception as exc:  # noqa: BLE001
                logger.warning("Gagal load entry-point %s: %s", ep, exc)
    except Exception as exc:  # noqa: BLE001
        logger.debug("entry_points discovery skipped: %s", exc)

    _DISCOVERED = True
    after = set(FEATURE_REGISTRY.keys())
    return sorted(after - before)


# =============================================================================
#  BUILT-IN: AGGRESSION (sebelumnya manual; sekarang pakai decorator)
# =============================================================================
@register_feature(
    name="aggression",
    columns=["delta_zscore", "is_buy_spike", "is_sell_spike"],
    requires=["taker_buy_base_asset_volume", "volume"],
    description="Rolling z-score taker buy delta — spike buy/sell aggression",
    tier=2,
    default_params={"lookback": 100, "spike_threshold": 3.0},
    override=True,
)


def _apply_aggression_zscore(
    df: pd.DataFrame,
    *,
    lookback: int = 100,
    spike_threshold: float = 3.0,
) -> pd.DataFrame:
    """Wrapper di atas Aggression existing — TIDAK mengubah logika asli."""
    df = df.copy()

    if "delta" not in df.columns:
        if "taker_buy_base_asset_volume" in df.columns and "volume" in df.columns:
            df["taker_sell_vol"] = df["volume"] - df["taker_buy_base_asset_volume"]
            df["delta"] = df["taker_buy_base_asset_volume"] - df["taker_sell_vol"]

    if "delta" not in df.columns:
        df["delta_zscore"] = pd.NA
        df["is_buy_spike"] = False
        df["is_sell_spike"] = False
        return df

    rolling = df["delta"].rolling(window=lookback, min_periods=max(10, lookback // 4))
    mean = rolling.mean()
    std = rolling.std()

    df["delta_zscore"] = (df["delta"] - mean) / std.replace(0, pd.NA)
    df["is_buy_spike"] = df["delta_zscore"] >= spike_threshold
    df["is_sell_spike"] = df["delta_zscore"] <= -spike_threshold
    return df


__all__ = [
    "FeatureSpec",
    "SegmentedFeatureSpec",
    "FEATURE_REGISTRY",
    "register_feature",
    "register_spec",
    "get_feature",
    "list_features",
    "feature_catalog",
    "apply_features",
    "combine_features",
    "load_plugin_features",
    "MissingColumnError",
    "FeatureConflictError",
    "UnknownFeatureError",
    "FeatureRegistryError",
]
