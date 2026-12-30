"""Pemisahan periode label, termasuk tepi rentang dan jeda dalam candle."""

from __future__ import annotations

import numpy as np
import pytest

from numora_quant._quant_core_calculation._2_strategy.methods.purged_cv import overlap_count, purged_kfold


@pytest.mark.parametrize("seed", [0, 11, 35])
@pytest.mark.parametrize("embargo", [0, 5, 19])
def test_purged_random(seed: int, embargo: int) -> None:
    rng = np.random.default_rng(seed)
    start = rng.integers(0, 500, size=83)
    end = start + rng.integers(0, 40, size=len(start))
    folds = purged_kfold(start, end, embargo=embargo)
    assert len(folds) == 5
    seen = np.concatenate([test for _, test in folds])
    np.testing.assert_array_equal(seen, np.argsort(start, kind="stable"))
    for train, test in folds:
        assert overlap_count(train, test, start, end) == 0
        left, right = start[test].min(), end[test].max()
        expected = []
        for i in range(len(start)):
            if start[i] <= right and end[i] >= left:
                continue
            if right < start[i] <= right + embargo:
                continue
            expected.append(i)
        assert sorted(train) == expected


def test_closed_intervals_and_embargo() -> None:
    """Uji [5, 12]: singkirkan yang berakhir di 5 atau mulai di 12, lalu jeda sampai 14."""
    start = np.array([15, 1, 3, 5, 9, 12, 14, 2, 8])
    end = np.array([15, 4, 5, 12, 9, 12, 15, 4, 8])
    train, test = purged_kfold(start, end, n_splits=3, embargo=2)[1]
    assert test.tolist() == [3, 8, 4]
    assert sorted(train) == [0, 1, 7]
    assert overlap_count(np.array([0, 1, 2, 5, 6, 7]), test, start, end) == 2


def test_all_overlap() -> None:
    start = np.array([1, 1, 1])
    end = np.array([1, 3, 5])
    for train, test in purged_kfold(start, end, n_splits=3):
        assert len(train) == 0 and len(test) == 1
        assert overlap_count(train, test, start, end) == 0


@pytest.mark.parametrize(
    "start,end,k,gap",
    [
        ([0, 1], [1, 2], 1, 0),
        ([0, 1], [1, 2], 3, 0),
        ([0, 1], [1, 2], 2, -1),
        ([0, 1], [1], 2, 0),
        ([0, 1], [1, 0], 2, 0),
        ([], [], 2, 0),
        ([-1, 1], [0, 1], 2, 0),
    ],
)
def test_invalid_inputs(start: list[int], end: list[int], k: int, gap: int) -> None:
    with pytest.raises(ValueError):
        purged_kfold(np.array(start), np.array(end), n_splits=k, embargo=gap)
