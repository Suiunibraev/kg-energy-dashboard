"""Independent test vectors for indices, masks and zonal statistics (brief 6.2)."""

import math

import numpy as np
import pytest
from shapely.geometry import Polygon, box

from app.fieldanalysis.indices import (
    BandMeta, MetadataError, check_band_meta, dilate, dn_to_reflectance, normalized_difference, scl_valid_mask, upsample_nearest,
)
from app.fieldanalysis.zonal import overlap_weights, quality_gate, weighted_quantile, zonal_stats


def test_index_vectors():
    assert normalized_difference(np.array([0.60]), np.array([0.20]))[0] == pytest.approx(0.50)  # NDVI
    assert normalized_difference(np.array([0.45]), np.array([0.15]))[0] == pytest.approx(0.50)  # NDMI
    zero = normalized_difference(np.array([0.0, 0.005]), np.array([0.0, 0.005]))
    assert np.isnan(zero).all()  # zero / near-zero denominators are unavailable
    assert np.isnan(normalized_difference(np.array([np.nan]), np.array([0.2]))).all()
    assert np.isnan(normalized_difference(np.array([1.8]), np.array([0.2]))).all()  # suspect reflectance excluded


def test_reflectance_offset_applied_once_and_nodata_first():
    meta = BandMeta(scale=0.0001, offset=-0.1, nodata=0)
    dn = np.array([0, 1000, 3000, 11000], dtype=np.uint16)
    r = dn_to_reflectance(dn, meta)
    assert np.isnan(r[0])  # DN 0 is NoData, not reflectance -0.1
    assert r[1] == pytest.approx(0.0) and r[2] == pytest.approx(0.2) and r[3] == pytest.approx(1.0)
    # nonzero offset matters for the ratio: applying it changes NDVI
    nir, red = np.array([7000], np.uint16), np.array([3000], np.uint16)
    with_off = normalized_difference(dn_to_reflectance(nir, meta), dn_to_reflectance(red, meta))[0]
    no_off = normalized_difference(dn_to_reflectance(nir, BandMeta(0.0001, 0.0, 0)), dn_to_reflectance(red, BandMeta(0.0001, 0.0, 0)))[0]
    assert with_off == pytest.approx((0.6 - 0.2) / 0.8) and no_off == pytest.approx(0.4)


def test_ambiguous_metadata_rejected():
    with pytest.raises(MetadataError):
        check_band_meta({"scale": 0.0001, "nodata": 0}, "05.11")  # offset missing on a >=04.00 product
    assert check_band_meta({"scale": 0.0001, "nodata": 0}, "03.01").offset == 0.0
    with pytest.raises(MetadataError):
        check_band_meta({"scale": 1.0, "offset": 0, "nodata": 0}, "05.11")
    with pytest.raises(MetadataError):
        check_band_meta(None, "05.11")


def test_mean_of_weighted_pixels_and_ratio_of_means():
    vals = np.array([[0.2, 0.8]])
    w = np.array([[25.0, 75.0]])
    st = zonal_stats(vals, w, field_area_m2=100.0, pixel_area_m2=100.0)
    assert st.mean == pytest.approx(0.65)
    # mean of ratios != ratio of means: pixel A nir .5 red .1 ; pixel B nir .2 red .2
    nir, red = np.array([0.5, 0.2]), np.array([0.1, 0.2])
    mean_of_ratios = normalized_difference(nir, red).mean()
    ratio_of_means = (nir.mean() - red.mean()) / (nir.mean() + red.mean())
    assert mean_of_ratios == pytest.approx((2 / 3 + 0) / 2)
    assert ratio_of_means == pytest.approx(0.4)
    assert abs(mean_of_ratios - ratio_of_means) > 0.05


def test_weighted_stats_definitions():
    x = np.array([[0.1, 0.2, 0.3, 0.4]])
    w = np.array([[1.0, 1.0, 1.0, 7.0]])
    st = zonal_stats(x, w, field_area_m2=20.0, pixel_area_m2=1.0)
    mu = (0.1 + 0.2 + 0.3 + 2.8) / 10
    assert st.mean == pytest.approx(mu)
    assert st.variance == pytest.approx(np.sum(w * (x - mu) ** 2) / 10)
    assert st.median == pytest.approx(0.4)  # cumulative weight reaches 5 at the 4th value
    assert st.p10 == pytest.approx(0.1) and st.p90 == pytest.approx(0.4)
    assert st.valid_area_fraction == pytest.approx(0.5)  # missing footprint stays in the denominator
    assert st.effective_count == pytest.approx(100 / 52)
    assert weighted_quantile(np.array([3.0, 1.0, 2.0]), np.array([1.0, 1.0, 1.0]), 0.5) == 2.0


def test_replicated_20m_mask_adds_no_evidence():
    v20 = np.array([[0.2, 0.6], [0.4, 0.8]])
    w20 = np.full((2, 2), 400.0)
    v10 = upsample_nearest(v20)
    w10 = np.full((4, 4), 100.0)
    s20 = zonal_stats(v20, w20, 1600.0, 400.0)
    s10 = zonal_stats(v10, w10, 1600.0, 100.0)
    assert s10.mean == pytest.approx(s20.mean) and s10.std_dev == pytest.approx(s20.std_dev)
    # four times the "effective count", identical information: n_eff is not independent samples
    assert s10.effective_count == pytest.approx(4 * s20.effective_count)


def test_overlap_weights_exact():
    t = (10.0, 0.0, 0.0, 0.0, -10.0, 100.0)
    poly = box(5, 55, 25, 95)  # 20 x 40 m, half-pixel offsets on x
    w = overlap_weights(poly, t, (10, 10))
    assert w.sum() == pytest.approx(poly.area)
    assert w.max() == pytest.approx(100.0)
    assert w[0, 0] == pytest.approx(25.0)  # pixel x 0-10, y 90-100 overlaps x 5-10, y 90-95
    tri = Polygon([(0, 0), (100, 0), (0, 100)])
    assert overlap_weights(tri, t, (10, 10)).sum() == pytest.approx(5000.0)


def test_scl_mask_and_cloud_buffer():
    scl = np.full((5, 5), 4)
    scl[2, 2] = 9  # cloud
    scl[0, 4] = 11  # snow
    m0 = scl_valid_mask(scl, 0)
    m1 = scl_valid_mask(scl, 1)
    assert not m0[2, 2] and m0[2, 3] and not m0[0, 4]
    assert not m1[2, 3] and not m1[1, 1] and m1[0, 0]
    assert dilate(np.zeros((3, 3), bool), 2).sum() == 0


def test_quality_gate_reasons():
    x = np.full((2, 2), 0.5)
    w = np.full((2, 2), 100.0)
    st = zonal_stats(x, w, 1000.0, 100.0)
    ok, reasons = quality_gate(st, 10)
    assert not ok and "low_valid_area_fraction" in reasons and "too_few_pixels" in reasons
    empty = zonal_stats(np.full((2, 2), np.nan), w, 400.0, 100.0)
    assert quality_gate(empty, 10) == (False, ["no_valid_pixels"])
    assert empty.mean is None
