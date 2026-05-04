"""
Labeler Registry — plug-and-play system untuk pelabelan candle.

Pola desain identik dengan ``features/registry.py``:
    - ``@register_labeler`` decorator
    - Auto-discovery dari folder ``labelers/custom/`` & ``labelers/_examples/``
    - Plugin entry-point group ``"numora.labelers"``

Konvensi:
    - Default scope = daily (per request user)
    - Default offset boundary = 8h (jam 08:00 WITA)
    - Setiap labeler mengeluarkan minimal 1 kolom kategorikal di output DataFrame
"""
from __future__ import annotations

import importlib
import importlib.util
import pkgutil
from dataclasses import dataclass, field
from typing import Callable, Sequence

import pandas as pd


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------


class LabelerRegistryError(Exception):
    """Base error registry."""


class UnknownLabelerError(LabelerRegistryError):
    """Labeler dengan nama tertentu tidak ditemukan."""


class LabelerMissingColumnError(LabelerRegistryError):
    """DataFrame input tidak punya kolom yang dibutuhkan labeler."""

    def __init__(self, labeler: str, missing: list[str], available: list[str]):
        self.labeler = labeler
        self.missing = missing
        self.available = available
        super().__init__(
            f"Labeler '{labeler}' butuh kolom {missing} yang tidak ada di "
            f"DataFrame. Kolom tersedia: {available}"
        )


# ---------------------------------------------------------------------------
# Spec
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LabelerSpec:
    """Metadata + callable untuk satu labeler.

    Attributes:
        name        : nama unik (snake_case).
        labels      : daftar nama kolom output.
        requires    : kolom input yang wajib ada di df.
        description : deskripsi singkat.
        tier        : tier (A=otomatis rule, B=event-based, C=manual).
        scope       : ``"daily"`` / ``"intraday"`` / ``"any"``.
        default_params: param default untuk apply().
        apply       : callable ``f(df, **params) \u2192 DataFrame``.
        aliases     : nama alternatif (lowercase).
    """

    name: str
    labels: tuple[str, ...]
    requires: tuple[str, ...]
    description: str
    tier: str
    scope: str
    default_params: dict
    apply: Callable[..., pd.DataFrame]
    aliases: tuple[str, ...] = field(default_factory=tuple)

    def validate_input(self, df: pd.DataFrame) -> None:
        missing = [c for c in self.requires if c not in df.columns]
        if missing:
            raise LabelerMissingColumnError(
                self.name, missing, list(df.columns)
            )


# ---------------------------------------------------------------------------
# Registry storage
# ---------------------------------------------------------------------------

LABELER_REGISTRY: dict[str, LabelerSpec] = {}
_ALIAS_INDEX: dict[str, str] = {}


def _key(name: str) -> str:
    return name.strip().lower()


def register_spec(spec: LabelerSpec, *, override: bool = False) -> LabelerSpec:
    k = _key(spec.name)
    if k in LABELER_REGISTRY and not override:
        raise LabelerRegistryError(
            f"Labeler '{spec.name}' sudah terdaftar. Pakai override=True "
            f"untuk replace."
        )
    LABELER_REGISTRY[k] = spec
    _ALIAS_INDEX[k] = k
    for a in spec.aliases:
        _ALIAS_INDEX[_key(a)] = k
    return spec


def register_labeler(
    *,
    name: str,
    labels: Sequence[str],
    requires: Sequence[str] = (),
    description: str = "",
    tier: str = "A",
    scope: str = "daily",
    default_params: dict | None = None,
    aliases: Sequence[str] = (),
    override: bool = False,
):
    """Decorator: daftarkan fungsi sebagai labeler.

    Contoh::

        @register_labeler(
            name="triple_barrier",
            labels=["tb_label"],
            requires=["close"],
            tier="A",
        )
        def triple_barrier(df, *, take_profit=0.02, stop_loss=0.01, n_bar=5):
            ...
    """
    default_params = default_params or {}

    def decorator(fn: Callable) -> Callable:
        spec = LabelerSpec(
            name=name,
            labels=tuple(labels),
            requires=tuple(requires),
            description=description or (fn.__doc__ or "").strip().split("\n")[0],
            tier=tier,
            scope=scope,
            default_params=dict(default_params),
            apply=fn,
            aliases=tuple(aliases),
        )
        register_spec(spec, override=override)
        return fn

    return decorator


def resolve_name(name: str) -> str | None:
    return _ALIAS_INDEX.get(_key(name))


def get_labeler(name: str) -> LabelerSpec:
    key = resolve_name(name)
    if key is None:
        raise UnknownLabelerError(
            f"Labeler '{name}' tidak terdaftar. Tersedia: {sorted(LABELER_REGISTRY)}"
        )
    return LABELER_REGISTRY[key]


def list_labelers() -> list[str]:
    return sorted(LABELER_REGISTRY)


def labeler_catalog(*, tier: str | None = None, scope: str | None = None) -> list[dict]:
    out = []
    for spec in LABELER_REGISTRY.values():
        if tier and spec.tier != tier:
            continue
        if scope and spec.scope != scope and spec.scope != "any":
            continue
        out.append(
            {
                "name": spec.name,
                "labels": list(spec.labels),
                "requires": list(spec.requires),
                "description": spec.description,
                "tier": spec.tier,
                "scope": spec.scope,
                "default_params": dict(spec.default_params),
                "aliases": list(spec.aliases),
            }
        )
    return sorted(out, key=lambda x: (x["tier"], x["name"]))


def apply_labelers(
    df: pd.DataFrame,
    names: Sequence[str],
    *,
    params_overrides: dict[str, dict] | None = None,
) -> pd.DataFrame:
    """Panggil sederet labeler pada DataFrame.

    Args:
        df              : Feature_Frame (biasanya daily).
        names           : list nama labeler.
        params_overrides: per-labeler kwargs override.
    """
    overrides = params_overrides or {}
    out = df.copy()
    for raw in names:
        key = resolve_name(raw)
        if key is None:
            continue
        spec = LABELER_REGISTRY[key]
        spec.validate_input(out)
        params = {
            **spec.default_params,
            **overrides.get(spec.name, {}),
            **overrides.get(raw, {}),
        }
        out = spec.apply(out, **params)
    return out


# ---------------------------------------------------------------------------
# Auto-discovery (mirror feature registry pattern)
# ---------------------------------------------------------------------------


def _scan_subpackage(pkg_module) -> None:
    if not hasattr(pkg_module, "__path__"):
        return
    for mod_info in pkgutil.iter_modules(pkg_module.__path__):
        if mod_info.name.startswith("_") and mod_info.name != "__init__":
            # skip dunder (__init__)
            if mod_info.name == "__init__":
                continue
        full = f"{pkg_module.__name__}.{mod_info.name}"
        try:
            importlib.import_module(full)
        except Exception as e:  # pragma: no cover - logging side effect
            print(f"[labelers] gagal load {full}: {e}")


def load_plugin_labelers() -> None:
    """Scan ``labelers/custom/``, ``labelers/_examples/``, dan plugin entry-points."""
    base_pkg = "numora_quant._quant_core_calculation._1_data_n_research.labelers"
    for sub in ("_examples", "custom"):
        try:
            mod = importlib.import_module(f"{base_pkg}.{sub}")
            _scan_subpackage(mod)
        except ModuleNotFoundError:
            pass
    # Plugin entry-points
    try:
        from importlib.metadata import entry_points

        eps = entry_points()
        if hasattr(eps, "select"):
            group = eps.select(group="numora.labelers")
        else:
            group = eps.get("numora.labelers", [])  # type: ignore[attr-defined]
        for ep in group:
            try:
                ep.load()
            except Exception as e:  # pragma: no cover
                print(f"[labelers] gagal load plugin {ep.name}: {e}")
    except Exception:
        pass


__all__ = [
    "LabelerSpec",
    "LabelerRegistryError",
    "UnknownLabelerError",
    "LabelerMissingColumnError",
    "LABELER_REGISTRY",
    "register_spec",
    "register_labeler",
    "resolve_name",
    "get_labeler",
    "list_labelers",
    "labeler_catalog",
    "apply_labelers",
    "load_plugin_labelers",
]
