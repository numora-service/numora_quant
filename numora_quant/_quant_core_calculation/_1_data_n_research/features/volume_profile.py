"""
Volume Profile compute primitives.

Modul ini adalah RE-EXPORT dari fungsi Volume Profile yang sudah ada di
tpovp.py. Tujuannya supaya Pilar 2-5 bisa import lewat path yang sesuai
dengan namanya (volume_profile.py) tanpa harus mengingat tpovp.py.

Logic 100% identik dengan tpovp.py existing.
"""

from .tpovp import (
    generate_volume_profile,
    generate_developing_vp,
)

__all__ = [
    "generate_volume_profile",
    "generate_developing_vp",
]
