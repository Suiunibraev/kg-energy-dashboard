"""Pixel overlap areas: the sums along the outline against an all-pixels reference written here. SYNTHETIC shapes."""

import math

import numpy as np
import pytest
import shapely
from shapely import affinity
from shapely.geometry import MultiPolygon, Polygon

from app.fieldanalysis import zonal
from app.fieldanalysis.zonal import overlap_weights

X, Y = 470_000.0, 4_726_000.0  # UTM-sized coordinates, where rounding is as coarse as in use


def reference(poly, transform, shape):
    """Intersects every pixel of the grid with the polygon, one shape per pixel."""
    a, _, c, _, e, f = transform
    cols, rows = np.meshgrid(np.arange(shape[1]), np.arange(shape[0]))
    x0, y0 = c + a * cols, f + e * rows
    area = shapely.area(shapely.intersection(shapely.box(x0, y0 + e, x0 + a, y0), poly))
    area[area < 1e-6 * a * -e] = 0.0
    return area


def grid(res=10.0, n=130, x=X - 200, y=Y + 1100):
    return (res, 0.0, x, 0.0, -res, y), (n, n)


def check(poly, transform, shape):
    got, want = overlap_weights(poly, transform, shape), reference(poly, transform, shape)
    np.testing.assert_allclose(got, want, rtol=0, atol=1e-6 * transform[0] ** 2)
    return got


def star(rng, radius, n):
    t = np.sort(rng.uniform(0, 2 * math.pi, n))
    r = radius * rng.uniform(0.3, 1.0, n)
    return Polygon(np.column_stack([X + 450 + r * np.cos(t), Y + 450 + r * np.sin(t)]))


@pytest.mark.parametrize("seed", range(4))
def test_random_fields_match_the_reference(seed):
    rng = np.random.default_rng(seed)
    checked = 0
    for _ in range(40):
        poly = star(rng, rng.choice([8, 40, 150, 400]), rng.integers(3, 40))
        if poly.is_valid and poly.area > 1:
            for res in (10.0, 20.0):
                w = check(poly, *grid(res))
                assert w.sum() == pytest.approx(poly.area, rel=1e-6)
            checked += 1
    assert checked >= 20


@pytest.mark.parametrize("dx,dy", [(0, 0), (5, 0), (0, -5), (1e-7, 1e-7), (-1e-7, 3), (3.3, 7.7)])
def test_edges_on_and_beside_grid_lines(dx, dy):
    square = affinity.translate(shapely.box(X, Y, X + 300, Y + 200), dx, dy)
    w = check(square, *grid())
    assert w.sum() == pytest.approx(60_000, rel=1e-6)


def test_shapes_that_could_hide_from_the_outline_mask():
    thin = shapely.box(X + 3, Y + 1, X + 5, Y + 400)  # narrower than a pixel: no pixel centre inside
    inside_one = shapely.box(X + 2, Y + 2, X + 6, Y + 5)
    corner_touch = Polygon([(X, Y), (X + 100, Y + 100), (X, Y + 100)])  # diagonal through pixel corners
    holed = Polygon(shapely.box(X, Y, X + 300, Y + 300).exterior, [shapely.box(X + 95, Y + 90, X + 150, Y + 155).exterior])
    for poly in (thin, inside_one, corner_touch, holed):
        w = check(poly, *grid())
        assert w.sum() == pytest.approx(poly.area, rel=1e-6)


def test_field_partly_or_wholly_outside_the_grid():
    field = shapely.box(X - 400, Y + 900, X + 33, Y + 1300)
    w = check(field, *grid())
    assert 0 < w.sum() < field.area
    assert overlap_weights(affinity.translate(field, 1e5, 0), *grid()).sum() == 0
    # the grid lies wholly inside the field, so no outline crosses it
    assert (overlap_weights(shapely.box(X - 5000, Y - 5000, X + 5000, Y + 5000), *grid()) == 100).all()


def test_most_vertices_allowed():
    t = np.linspace(0, 2 * math.pi, 2001)[:-1]
    circle = Polygon(np.column_stack([X + 450 + 400 * np.cos(t), Y + 450 + 400 * np.sin(t)]))
    check(circle, *grid())


def test_no_shape_operation_per_pixel(monkeypatch):
    """The cost of a shape operation depends on the whole field, so none may be made for each pixel."""
    field = star(np.random.default_rng(3), 400, 30)
    want = reference(field, *grid())
    for name in ("intersection", "box", "contains_xy"):
        monkeypatch.setattr(shapely, name, lambda *a, **k: pytest.fail("shape operation"))
    np.testing.assert_allclose(overlap_weights(field, *grid()), want, rtol=0, atol=1e-4)


def test_edges_added_in_groups_give_the_same_areas(monkeypatch):
    field = star(np.random.default_rng(4), 400, 39)
    want = overlap_weights(field, *grid())
    monkeypatch.setattr(zonal, "EDGES_AT_ONCE", 1)
    np.testing.assert_allclose(overlap_weights(field, *grid()), want, rtol=0, atol=1e-9)


@pytest.mark.parametrize("outer", [False, True])
@pytest.mark.parametrize("hole", [False, True])
def test_the_drawing_direction_does_not_matter(outer, hole):
    ring = [(X, Y), (X + 203, Y), (X + 203, Y + 157), (X, Y + 157)]
    inner = [(X + 41, Y + 38), (X + 99, Y + 38), (X + 70, Y + 90)]
    field = Polygon(ring[::-1] if outer else ring, [inner[::-1] if hole else inner])
    assert check(field, *grid()).sum() == pytest.approx(203 * 157 - 58 * 52 / 2, rel=1e-9)


def test_the_callers_polygon_is_not_prepared():
    """The first point queries on one prepared polygon from several threads at once can abort the process (GEOS)."""
    field = star(np.random.default_rng(1), 400, 30)
    overlap_weights(field, *grid())
    assert not shapely.is_prepared(field)


def test_a_field_in_two_parts_matches_the_reference():
    ring = Polygon([(X, Y), (X + 203, Y), (X + 203, Y + 157), (X, Y + 157)], [[(X + 41, Y + 38), (X + 99, Y + 38), (X + 70, Y + 90)]])
    both = MultiPolygon([ring, affinity.translate(ring, 311.5, 204.2)])
    assert check(both, *grid()).sum() == pytest.approx(both.area, rel=1e-6)
