"""
Triple Barrier Labeling (Lopez de Prado, "Advances in Financial Machine Learning").

Untuk tiap candle ``t``, lihat horizon ``n_bar`` ke depan dan tentukan barrier
mana yang kena duluan:

    +1 : take-profit barrier (close * (1+TP)) tersentuh duluan
    -1 : stop-loss barrier   (close * (1-SL)) tersentuh duluan
     0 : timeout (n_bar habis tanpa barrier tersentuh)

Output kolom: ``tb_label`` (Int64) dan ``tb_horizon_bar`` (Int64).

Catatan look-ahead: nilai label di bar ``t`` butuh data di [t+1, t+n_bar],
jadi label hanya valid jika dipakai untuk **analytics historis** atau setelah
masa horizon habis. Jangan dipakai sebagai feature realtime tanpa shift.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..registry import register_labeler


@register_labeler(
    name="triple_barrier",
    labels=["tb_label", "tb_horizon_bar"],
    requires=["high", "low", "close"],
    description="Triple-barrier label (+1 TP, -1 SL, 0 timeout)",
    tier="A",
    scope="any",
    default_params={"take_profit": 0.02, "stop_loss": 0.01, "n_bar": 5},
    aliases=("tb",),
    override=True,
)
def triple_barrier(
    df: pd.DataFrame,
    *,
    take_profit: float = 0.02,
    stop_loss: float = 0.01,
    n_bar: int = 5,
) -> pd.DataFrame:
    out = df.copy()
    n = len(out)
    high = out["high"].to_numpy()
    low = out["low"].to_numpy()
    close = out["close"].to_numpy()

    label = np.zeros(n, dtype="int64")
    horizon = np.zeros(n, dtype="int64")

    for i in range(n):
        upper = close[i] * (1 + take_profit)
        lower = close[i] * (1 - stop_loss)
        end = min(i + n_bar, n - 1)
        hit = 0
        bar_used = end - i
        for j in range(i + 1, end + 1):
            tp_hit = high[j] >= upper
            sl_hit = low[j] <= lower
            if tp_hit and sl_hit:
                # Tie-break konservatif: anggap SL kena duluan
                hit = -1
                bar_used = j - i
                break
            if tp_hit:
                hit = 1
                bar_used = j - i
                break
            if sl_hit:
                hit = -1
                bar_used = j - i
                break
        label[i] = hit
        horizon[i] = bar_used

    out["tb_label"] = pd.array(label, dtype="Int64")
    out["tb_horizon_bar"] = pd.array(horizon, dtype="Int64")
    return out
