"""Satellite search: a clear pass is found when the newest passes are cloudy, and "no clear image" is claimed only
when every pass was checked (live test of 2026-12-22, finding 1). Synthetic scenes at a fictional field."""

import datetime as dt

import pytest

from app.fieldanalysis import service
from app.fieldanalysis.providers.http import ProviderError
from app.fieldanalysis.providers.raster import ReadError
from app.fieldanalysis.providers.sentinel import SceneRef

from fa_synthetic import SyntheticReader, make_scene, utm_square_lonlat

FIELD = utm_square_lonlat(470000, 4740000, 400, 200)
EVERYWHERE = (0, 0, 1e7, 1e7)
START, END = "2025-05-10", "2025-07-05"


def day(n):
    """Date of the n-th newest pass (0 = newest); one pass every 3 days."""
    return dt.date(2025, 7, 5) - dt.timedelta(days=3 * n)


class Stac:
    name = "synthetic"

    def __init__(self, count, cloud=None, fail_after=None):
        self.count, self.cloud, self.limits, self.fail_after = count, cloud or {}, [], fail_after

    def search(self, bbox, start, end, limit=60):
        self.limits.append(limit)
        if self.fail_after is not None and len(self.limits) > self.fail_after:
            raise ProviderError("earth-search", "unreachable", "down")
        out = [make_scene(f"P{n:02d}", f"{day(n)}T05:57:31Z", cloud=self.cloud.get(n, 90.0)) for n in range(self.count)]
        return out[:limit]


class NoInventory:
    name = "none"

    def search(self, *a, **k):
        raise ProviderError("earth-search", "unreachable", "down")


class Reader:
    """Cloud over the whole field on every pass, except the passes named in ``clear``."""

    def __init__(self, clear=(), broken=(), broken_bands=()):
        self.clear, self.broken, self.broken_bands, self.reads = set(clear), set(broken), set(broken_bands), []
        self.sunny, self.cloudy = SyntheticReader(), SyntheticReader(cloud_box=EVERYWHERE)

    def __call__(self, href, win, t):
        n, band = int(href.rsplit("/", 2)[-2][1:]), href.rsplit("/", 1)[-1].split(".")[0]
        self.reads.append((n, band))
        if n in self.broken or (n in self.broken_bands and band != "scl"):
            raise ReadError("read_failed", "synthetic failure")
        return (self.sunny if n in self.clear else self.cloudy)(href, win, t)


@pytest.fixture(autouse=True)
def _scenes(monkeypatch):
    real = service.parse_item
    monkeypatch.setattr(service, "parse_item", lambda it: it if isinstance(it, SceneRef) else real(it))


def run(stac, reader, n=6):
    return service.observations(FIELD, START, END, n, stac=stac, inventory=NoInventory(), reader=reader)


def test_clear_pass_older_than_the_newest_six_is_found():
    r = run(Stac(11), Reader(clear={10}))
    assert r["status"] == "ok" and r["latestUsableSceneId"] == "P10"
    assert [o["sceneId"] for o in r["observations"]] == ["P00", "P01", "P02", "P03", "P04", "P05", "P10"]


def test_the_newest_clear_pass_is_chosen_not_the_least_cloudy_tile():
    """The tile's cloud figure covers 110 km; the pass over this field is judged from its own pixels."""
    r = run(Stac(14, cloud={12: 1.0, 7: 80.0}), Reader(clear={7, 12}))
    assert r["latestUsableSceneId"] == "P07"


def test_older_passes_cost_one_small_read_each_and_only_when_needed():
    near = Reader(clear={2})
    run(Stac(11), near)
    assert {n for n, _ in near.reads} == set(range(6))  # a clear pass among the newest: nothing older is read
    far = Reader(clear={10})
    run(Stac(11), far)
    assert [band for n, band in far.reads if 6 <= n <= 9] == ["scl"] * 4  # cloud mask only


def test_no_clear_scene_only_when_every_pass_was_checked():
    r = run(Stac(11), Reader())
    s = r["search"]
    assert r["status"] == "no_clear_scene"
    assert (s["passesFound"], s["passesChecked"], s["allPassesChecked"]) == (11, 11, True)


@pytest.mark.parametrize("extra, status, complete", [(0, "no_clear_scene", True), (1, "no_clear_scene_in_checked_passes", False)])
def test_the_limit_on_older_passes_is_stated(extra, status, complete, monkeypatch):
    monkeypatch.setattr(service, "MAX_SCREENED_PASSES", 4)
    r = run(Stac(6 + 4 + extra), Reader())
    s = r["search"]
    assert r["status"] == status and s["allPassesChecked"] is complete
    assert (s["passesFound"], s["passesChecked"]) == (10 + extra, 10)


@pytest.mark.parametrize("broken", [{"broken": {1}}, {"broken": {8}}, {"broken_bands": {1}}])
def test_an_unreadable_pass_is_not_counted_as_cloudy(broken):
    r = run(Stac(11), Reader(**broken))
    assert r["status"] == "no_clear_scene_in_checked_passes"
    assert r["search"]["passesChecked"] == 10 and r["search"]["passesFound"] == 11


def test_images_that_cannot_be_read_are_not_reported_as_no_images():
    r = run(Stac(3), Reader(broken={0, 1, 2}))
    assert r["status"] == "scenes_unreadable" and r["search"]["passesChecked"] == 0


def test_no_scene_only_when_the_archive_has_none():
    assert run(Stac(0), Reader())["status"] == "no_scene"


def test_rejected_metadata_is_not_reported_as_no_images():
    class Undescribed(Stac):
        def search(self, *a, **k):
            return [{"id": "no-projection", "properties": {}}]
    r = run(Undescribed(1), Reader())
    assert r["status"] == "scenes_unreadable" and r["search"]["rejected"]


def test_a_cut_off_search_is_repeated_with_a_higher_limit():
    """With 6 requested passes the first search stops at 18 images; an older clear one must not be lost."""
    stac = Stac(19)
    r = run(stac, Reader(clear={18}))
    assert r["latestUsableSceneId"] == "P18" and stac.limits == [18, 60]


def test_a_cut_off_search_that_cannot_be_repeated_is_not_complete():
    r = run(Stac(19, fail_after=1), Reader())
    assert r["status"] == "no_clear_scene_in_checked_passes" and r["search"]["allPassesChecked"] is False


def test_history_says_when_not_every_pass_was_checked():
    h = lambda count, n: service.field_history(FIELD, "2025-06-01", END, 1, n, stac=Stac(count), inventory=NoInventory(), reader=Reader())["seasons"][0]
    assert h(5, 2)["status"] == "no_clear_scene_in_checked_passes"
    assert h(5, 2)["passes"] == {"passesFound": 5, "passesChecked": 2, "allPassesChecked": False}
    assert h(2, 2)["status"] == "no_clear_scene" and h(2, 2)["passes"]["allPassesChecked"] is True


def test_history_unreadable_passes():
    s = service.field_history(FIELD, "2025-06-01", END, 1, 2, stac=Stac(2), inventory=NoInventory(), reader=Reader(broken={0, 1}))["seasons"][0]
    assert s["status"] == "scenes_unreadable"


def test_history_reads_one_tile_per_pass_and_does_not_judge_a_pass_by_a_tile_that_misses_the_field():
    class TwoTiles(Stac):
        def search(self, bbox, start, end, limit=60):
            out = []
            for n in range(self.count):
                for tile in ("43TDH", "43TEH"):
                    out.append(make_scene(f"P{n:02d}", f"{day(n)}T05:57:31Z", tile=tile))
            return out

    class Outside(Reader):
        def __call__(self, href, win, t):
            raise ReadError("outside_tile", "field is outside this tile")

    h = lambda stac, reader: service.field_history(FIELD, "2025-06-01", END, 1, 2, stac=stac, inventory=NoInventory(), reader=reader)["seasons"][0]
    assert h(TwoTiles(1), Outside())["status"] == "scenes_unreadable"
    assert h(Stac(1), Outside())["status"] == "no_scene"
