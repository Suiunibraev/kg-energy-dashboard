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


@pytest.mark.parametrize("cloud_edge, found", [(470110, True), (470150, False)])  # 65 % and 55 % clear; the limit is 60 %
def test_an_older_pass_is_analysed_from_the_same_clear_share_as_a_newest_one(cloud_edge, found):
    reader = Reader(clear={8})
    reader.sunny = SyntheticReader(cloud_box=(0, 0, cloud_edge, 1e7))
    older = run(Stac(11), reader)
    reader = Reader(clear={0})
    reader.sunny = SyntheticReader(cloud_box=(0, 0, cloud_edge, 1e7))
    newest = run(Stac(1), reader)["observations"][0]["indices"][0]["support"]["validAreaFraction"]
    assert newest == pytest.approx(0.65 if found else 0.55, abs=0.02)
    assert (older["latestUsableSceneId"] == "P08") is found


def test_the_oldest_pass_of_a_cut_off_search_is_not_judged():
    """Its second tile, the one that shows the field, may be what the search cut off."""
    r = service.observations(FIELD, START, END, 6, stac=Tiles(120), inventory=NoInventory(), reader=TileReader())
    assert r["search"]["truncated"] and not r["search"]["allPassesChecked"]
    scenes = [make_scene(f"P{n:02d}{t}", f"{day(n)}T05:57:31Z") for n in range(3) for t in "ab"][:-1]
    assert [g[0].id[:3] for g in service._passes_newest_first(scenes, True)] == ["P00", "P01"]
    assert [g[0].id[:3] for g in service._passes_newest_first(scenes, False)] == ["P00", "P01", "P02"]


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


class Tiles(Stac):
    """Two overlapping tiles for every pass; images are named P<pass>-<tile>."""

    def search(self, bbox, start, end, limit=60):
        self.limits.append(limit)
        return [make_scene(f"P{n:02d}{t}", f"{day(n)}T05:57:31Z", tile=tile) for n in range(self.count) for t, tile in (("a", "43TDH"), ("b", "43TEH"))][:limit]


class TileReader(Reader):
    """``outside``, ``broken`` and ``empty`` name images (P00a); ``empty`` ones hold no data over the field."""

    def __init__(self, outside=(), broken=(), empty=(), clear=()):
        super().__init__()
        self.sets, self.nodata = (set(outside), set(broken), set(empty), set(clear)), SyntheticReader(nodata_box=EVERYWHERE)

    def __call__(self, href, win, t):
        sid, band = href.rsplit("/", 2)[-2], href.rsplit("/", 1)[-1].split(".")[0]
        self.reads.append((sid, band))
        outside, broken, empty, clear = self.sets
        if sid in outside:
            raise ReadError("outside_tile", "field is outside this tile")
        if sid in broken:
            raise ReadError("read_failed", "synthetic failure")
        return (self.nodata if sid in empty else self.sunny if sid in clear else self.cloudy)(href, win, t)


def season(stac, reader, n=2):
    return service.field_history(FIELD, "2025-06-01", END, 1, n, stac=stac, inventory=NoInventory(), reader=reader)["seasons"][0]


def test_history_tries_the_next_tile_only_when_the_first_misses_the_field():
    miss = TileReader(outside={"P00a"}, clear={"P00b"})
    assert season(Tiles(1), miss)["status"] == "ok"
    full = TileReader()
    assert season(Tiles(1), full)["status"] == "no_clear_scene" and len(full.reads) == 10  # two seasons, one image of five bands each
    assert season(Tiles(1), TileReader(outside={"P00a", "P00b"}))["status"] == "no_scene"


def test_history_passes_beside_the_field_do_not_use_up_the_images_of_a_season():
    beside = {f"P{n:02d}{t}" for n in (3, 4) for t in "ab"}  # the first two in the season's order
    s = season(Tiles(5), TileReader(outside=beside, clear={"P02a"}), 3)
    assert s["status"] == "ok" and s["passes"] == {"passesFound": 3, "passesChecked": 3, "allPassesChecked": True}


def test_a_failed_tile_beside_one_that_shows_the_whole_field_does_not_matter():
    r = run(Tiles(3), TileReader(broken={f"P{n:02d}b" for n in range(3)}))
    assert r["status"] == "no_clear_scene" and r["search"]["passesChecked"] == 3
    r = run(Tiles(3), TileReader(broken={"P00b"}, clear={"P01a"}))
    assert r["latestUsableSceneId"].startswith("P01") and r["search"]["newerPassesUnread"] == 0


def test_unreadable_is_not_said_of_images_that_were_read():
    """One tile of each pass showed half of the field, the other failed: checked in part, not unreadable."""
    half = TileReader(broken={f"P{n:02d}b" for n in range(3)}, empty={f"P{n:02d}a" for n in range(3)})
    half.nodata = SyntheticReader(nodata_box=(0, 0, 470200, 1e7), cloud_box=(470200, 0, 1e7, 1e7))
    r = run(Tiles(3), half)
    assert r["status"] == "no_clear_scene_in_checked_passes" and r["search"]["passesChecked"] == 0


def test_an_image_without_data_over_the_field_is_not_an_image_of_it():
    empty = {f"P{n:02d}{t}" for n in range(3) for t in "ab"}
    assert run(Tiles(3), TileReader(empty=empty))["status"] == "no_scene"


def test_a_newer_pass_that_could_not_be_read_is_reported():
    r = run(Stac(6), Reader(clear={3, 5}, broken={0, 4}))
    assert r["latestUsableSceneId"] == "P03" and r["search"]["newerPassesUnread"] == 1  # P00; P04 is older
    assert run(Stac(6), Reader(clear={3}))["search"]["newerPassesUnread"] == 0


def test_an_outage_stops_the_look_back():
    down = Reader(broken=set(range(40)))
    stac = Stac(40)
    r = run(stac, down)
    assert r["status"] == "scenes_unreadable" and len(down.reads) == 6 and stac.limits == [18]
    later = Reader(broken=set(range(6, 40)))  # the provider fails after the newest passes were read
    r = run(Stac(40), later)
    assert r["status"] == "no_clear_scene_in_checked_passes"
    assert len([1 for n, _ in later.reads if n >= 6]) == service.WORKERS


def test_the_look_back_stops_at_its_time_limit(monkeypatch):
    clock = iter([0.0, 10.0] + [service.LOOK_BACK_UNTIL_S] * 50)
    monkeypatch.setattr(service.time, "perf_counter", lambda: next(clock))
    r = run(Stac(17), Reader())
    s = r["search"]
    assert r["status"] == "no_clear_scene_in_checked_passes"
    assert (s["passesFound"], s["passesChecked"], s["allPassesChecked"]) == (17, 6 + service.WORKERS, False)


def test_the_look_back_stops_at_the_first_clear_image():
    reader = Reader(clear={8, 20})
    assert run(Stac(30), reader)["latestUsableSceneId"] == "P08"
    assert max(n for n, _ in reader.reads) < 6 + service.WORKERS


def test_at_most_four_older_passes_are_analysed_in_full(monkeypatch):
    monkeypatch.setattr(service, "_usable", lambda o: False)  # clear, but refused by another gate
    reader = Reader(clear=set(range(6, 30)))
    r = run(Stac(17), reader)
    assert len({n for n, band in reader.reads if n >= 6 and band != "scl"}) == service.MAX_LOOK_BACK_ANALYSES
    assert r["search"]["allPassesChecked"] is False


def test_the_repeated_search_never_falls_back_to_one_request_per_image():
    class Inventory(NoInventory):
        name, calls = "earth-search-s3-inventory", 0

        def search(self, *a, **k):
            Inventory.calls += 1
            return []
    r = service.observations(FIELD, START, END, 6, stac=Stac(60, fail_after=1), inventory=Inventory(), reader=Reader())
    assert Inventory.calls == 0 and r["search"]["allPassesChecked"] is False


def test_an_image_without_a_time_is_rejected_not_an_error():
    class Undated(Stac):
        def search(self, *a, **k):
            return [*super().search(*a, **k), {"id": "x", "properties": {"proj:epsg": 32643}}]
    r = run(Undated(3), Reader())
    assert r["status"] == "no_clear_scene_in_checked_passes" and len(r["search"]["rejected"]) == 1


def test_refused_images_are_counted_by_pass():
    def item(minute, second="31", **props):
        return {"id": f"R{minute}{second}", "properties": {"datetime": f"2025-07-05T05:{minute}:{second}Z", "platform": "sentinel-2a", **props}}

    class WithRefused(Stac):
        extra: list = []

        def search(self, *a, **k):
            return [*super().search(*a, **k), *self.extra]

    def unread(*extra):
        stac = WithRefused(3)
        stac.extra = list(extra)
        return run(stac, Reader(clear={0}))["search"]["newerPassesUnread"]  # P00 is shown: 2025-07-05T05:57:31Z

    assert unread(item("57", "49", **{"s2:datatake_id": "DT_2025-07-05T05:57"})) == 0  # another tile of the pass shown
    assert unread(item("58", "10"), item("58", "25")) == 1  # two tiles of one newer pass
    assert unread(item("40")) == 0  # older
    assert unread({"id": "undated", "properties": None}) == 1  # may be newer


def test_a_field_too_narrow_for_the_pixels_is_not_called_cloudy():
    strip = utm_square_lonlat(470003, 4740003, 12, 200)
    reader = Reader(clear=set(range(16)))
    r = service.observations(strip, START, END, 6, stac=Stac(16), inventory=NoInventory(), reader=reader)
    assert r["status"] == "clear_scene_not_measurable" and r["latestUsableSceneId"] is None
    assert {n for n, _ in reader.reads} == set(range(6))  # no other date can help
    s = service.field_history(strip, "2025-06-01", END, 1, 2, stac=Stac(2), inventory=NoInventory(), reader=reader)["seasons"][0]
    assert s["status"] == "clear_scene_not_measurable"


def test_cloud_over_part_of_a_small_field_is_not_blamed_on_the_field():
    plot = utm_square_lonlat(470009.455, 4740014.376, 30, 30)
    reader = Reader()
    reader.sunny = SyntheticReader(cloud_box=(0, 0, 470005.27, 1e7))
    run_plot = lambda clear: service.observations(plot, START, END, 6, stac=Stac(4), inventory=NoInventory(), reader=clear)
    reader.clear = {2}
    partly = run_plot(reader)
    assert 0.6 <= partly["observations"][2]["indices"][0]["support"]["validAreaFraction"] < 0.999
    assert partly["status"] == "no_clear_scene"
    assert run_plot(Reader(clear={2}))["status"] == "ok"


class ThreeTiles(Stac):
    def search(self, bbox, start, end, limit=60):
        return [make_scene(f"P{n:02d}{t}", f"{day(n)}T05:57:31Z", tile=f"43T{t}") for n in range(self.count) for t in "abc"]


@pytest.mark.parametrize("kind", ["broken", "empty"])
def test_history_limits_hold_between_the_tiles_of_one_pass(kind):
    names = {f"P{n:02d}{t}" for n in range(9) for t in "abc"}
    reader = TileReader(**{kind: names})
    s = service.field_history(FIELD, "2025-06-01", END, 1, 1, stac=ThreeTiles(4), inventory=NoInventory(), reader=reader)["seasons"]
    images = {(k, sid) for k, (sid, _) in enumerate(reader.reads) if reader.reads[k][1] == "scl"}
    assert len(images) == 4  # two images in each of two seasons; four failures in a row are not reached before that
    assert s[0]["status"] == ("scenes_unreadable" if kind == "broken" else "unavailable")


def test_a_newer_pass_shown_only_in_part_can_still_hide_a_clear_image():
    class Refused(Stac):
        def search(self, *a, **k):
            return [*super().search(*a, **k), {"id": "R", "properties": {"datetime": "2025-07-05T05:57:40Z", "platform": "sentinel-2a", "s2:datatake_id": "DT_2025-07-05T05:57"}}]
    reader = Reader(clear={1})
    reader.cloudy = SyntheticReader(nodata_box=(0, 0, 470200, 1e7), cloud_box=(470200, 0, 1e7, 1e7))
    r = run(Refused(3), reader)
    assert r["latestUsableSceneId"] == "P01" and r["search"]["newerPassesUnread"] == 1


def test_history_stops_when_the_provider_does_not_answer():
    down = TileReader(broken={f"P{n:02d}{t}" for n in range(9) for t in "ab"})
    r = service.field_history(FIELD, "2025-06-01", END, 3, 2, stac=Tiles(4), inventory=NoInventory(), reader=down)
    assert len(down.reads) == service.MAX_FAILED_READS
    assert [s["status"] for s in r["seasons"]] == ["scenes_unreadable"] + ["unavailable"] * 3


def test_history_stops_at_its_time_limit(monkeypatch):
    clock = iter([0.0] + [1.0] * 4 + [service.HISTORY_UNTIL_S + 1.0] * 50)
    monkeypatch.setattr(service.time, "perf_counter", lambda: next(clock))
    r = service.field_history(FIELD, "2025-06-01", END, 2, 2, stac=Stac(4), inventory=NoInventory(), reader=Reader())
    assert [s["status"] for s in r["seasons"]] == ["no_clear_scene_in_checked_passes", "unavailable", "unavailable"]


def test_history_opens_at_most_twice_the_images_asked_for():
    empty = TileReader(empty={f"P{n:02d}{t}" for n in range(9) for t in "ab"})
    s = service.field_history(FIELD, "2025-06-01", END, 1, 2, stac=Tiles(6), inventory=NoInventory(), reader=empty)["seasons"]
    assert len(empty.reads) == 2 * 4 * 5  # two seasons, four images of five bands
    assert s[0]["status"] == "unavailable"  # nothing was seen, and not everything was opened


def test_the_repeated_search_respects_the_time_limit(monkeypatch):
    clock = iter([0.0] + [service.LOOK_BACK_UNTIL_S] * 50)
    monkeypatch.setattr(service.time, "perf_counter", lambda: next(clock))
    stac = Stac(40)
    run(stac, Reader())
    assert stac.limits == [18]
