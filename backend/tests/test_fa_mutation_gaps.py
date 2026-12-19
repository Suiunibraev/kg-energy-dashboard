"""Tests added after a mutation run (2026-12-18): each one fails for a deliberate one-line bug that the
earlier suite did not detect. See docs/reports/fieldanalysis/audit2/MUTATION.md."""
from __future__ import annotations

import numpy as np
import pytest

from app.fieldanalysis.drought import empirical_percentile
from app.fieldanalysis.indices import scl_valid_mask
from app.fieldanalysis.stats import median, theil_sen
from app.fieldanalysis.waterbalance import ks


def test_ks_is_one_up_to_raw_and_linear_to_taw():
    taw, raw = 100.0, 50.0
    assert ks(0.0, taw, raw) == 1.0
    assert ks(49.9, taw, raw) == 1.0  # just below RAW: no stress
    assert ks(50.0, taw, raw) == 1.0  # at RAW: no stress (FAO-56 eq. 84 applies for Dr > RAW)
    assert ks(75.0, taw, raw) == pytest.approx(0.5)  # half way from RAW to TAW
    assert ks(100.0, taw, raw) == pytest.approx(0.0)


@pytest.mark.parametrize("cls", [3, 8, 9, 10])  # shadow, cloud medium/high, cirrus: listed here, not read from the code
def test_cloud_classes_are_never_valid_and_buffer_their_neighbours(cls):
    scl = np.full((5, 5), 4)
    scl[2, 2] = cls
    m = scl_valid_mask(scl, cloud_buffer_px=0)
    assert not m[2, 2]
    assert m[0, 0]
    buffered = scl_valid_mask(scl, cloud_buffer_px=1)
    assert not buffered[1:4, 1:4].any()  # the cloud pixel and its 8 neighbours are dropped
    assert buffered[0, 0] and buffered[4, 4]


@pytest.mark.parametrize("cls", [0, 1, 2, 6, 7, 11])
def test_other_excluded_classes_are_not_valid(cls):
    assert not scl_valid_mask(np.array([[cls]]), cloud_buffer_px=0)[0, 0]


def test_percentile_counts_ties_as_at_or_below():
    # Empirical non-exceedance: share of baseline years with a value <= the current one.
    assert empirical_percentile(2.0, [1.0, 2.0, 3.0, 4.0]) == pytest.approx(50.0)
    assert empirical_percentile(0.5, [1.0, 2.0, 3.0, 4.0]) == pytest.approx(0.0)
    assert empirical_percentile(4.0, [1.0, 2.0, 3.0, 4.0]) == pytest.approx(100.0)


def test_theil_sen_resists_an_outlier_and_median_is_a_median():
    assert median([1.0, 2.0, 100.0]) == 2.0
    slope, intercept = theil_sen([0, 1, 2, 3, 4], [0.0, 1.0, 2.0, 3.0, 100.0])
    assert slope == pytest.approx(1.0)
    assert intercept == pytest.approx(0.0)
