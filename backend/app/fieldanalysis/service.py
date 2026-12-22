"""FieldAnalysisService: orchestrates providers and pure modules with bounded work.

Privacy rules enforced here:
  * geometry and coordinates are never logged, cached or put in exception messages;
  * provider point queries use a coarse ~1 km point; scene discovery uses a coarse bbox;
  * only public, non-field data is cached in memory (STAC items by tile/month, weather and soil
    by coarse point), with a TTL and a size cap; field results are not cached server-side.
Each section fails independently and returns an explicit unavailable state with a reason.
"""

from __future__ import annotations

import datetime as dt
import logging
import os
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo

from . import ENGINE_VERSION, downscale, drought, ecmwf_daily as ed, era5_daily as e5, history, soil as soilmod, weather as wx
from .fao56 import InputError
from .geometry import Boundary, coarse_bbox, coarse_point, mgrs_tiles_for_bbox, parse_boundary
from .indices import MetadataError
from .providers import dem, ecmwf_store, era5_store, openmeteo
from .providers.http import ProviderError
from .providers.raster import ReadError
from .providers.sentinel import EarthSearchStac, S3Inventory, deduplicate, parse_item, same_pass_groups
from .providers.sentinel import MAX_ITEMS as MAX_SEARCH_ITEMS
from .satellite import analyze_arrays, read_mask_fractions, read_scene
from .zonal import GATE_MIN_VALID_AREA_FRACTION

BISHKEK = ZoneInfo("Asia/Bishkek")
MAX_SCENES = 8
# Looking further back when none of the newest passes is clear. The page waits 90 s for the answer.
MAX_SCREENED_PASSES = 24  # older passes whose cloud mask is read (one small read per tile)
MAX_LOOK_BACK_ANALYSES = 4  # of those, passes analysed in full
LOOK_BACK_UNTIL_S = 45  # no further search or batch is started after this many seconds
# Earlier seasons: the page waits 120 s. After either limit no further image is opened.
HISTORY_UNTIL_S = 80
MAX_FAILED_READS = 4  # images in a row that could not be read: the provider is not answering
# Imaged share of the field at which a tile counts as showing none of it, or all of it.
NOT_IMAGED, FULLY_IMAGED = 0.001, 0.999
MAX_DATE_RANGE_DAYS = 120
MAX_HISTORY_YEARS = 6
WORKERS = 4
_ANALYSIS_SLOTS = threading.BoundedSemaphore(2)  # concurrent heavy analyses per process


class TTLCache:
    """Small in-memory cache for public provider data only (never field geometry or results)."""

    def __init__(self, ttl: float, max_items: int):
        self.ttl, self.max = ttl, max_items
        self._d: OrderedDict = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key):
        with self._lock:
            v = self._d.get(key)
            if v is None or time.monotonic() - v[0] > self.ttl:
                return None
            self._d.move_to_end(key)
            return v[1]

    def put(self, key, value):
        with self._lock:
            self._d[key] = (time.monotonic(), value)
            self._d.move_to_end(key)
            while len(self._d) > self.max:
                self._d.popitem(last=False)

    def clear(self):
        with self._lock:
            self._d.clear()


WEATHER_CACHE = TTLCache(3 * 3600, 128)
BASELINE_CACHE = TTLCache(7 * 24 * 3600, 64)
SOIL_CACHE = TTLCache(30 * 24 * 3600, 256)
# One grid point's ERA5 daily series, packed (2 x ~12.8k doubles, about 0.2 MB): all 16 points of a tile
# are stored after one download, so up to 4 tiles' points. Downloads are serialised (one tile parse, ~11 MB
# peak) are bounded and a failure is remembered for 10 minutes so requests do not each wait for retries.
ERA5_POINT_CACHE = TTLCache(24 * 3600, 64)
ERA5_FAILURES = TTLCache(600, 64)
_ERA5_DOWNLOADS = threading.BoundedSemaphore(2)  # at most two tile parses (~11 MB peak each) at once
_ERA5_TILE_LOCKS: dict = {}
_ERA5_LOCKS_GUARD = threading.Lock()


def _era5_tile_lock(lat0: int, lon0: int) -> threading.Lock:
    with _ERA5_LOCKS_GUARD:  # one lock per tile (60 at most): requests for one tile wait for one download
        return _ERA5_TILE_LOCKS.setdefault((lat0, lon0), threading.Lock())


def today_bishkek() -> str:
    return dt.datetime.now(BISHKEK).date().isoformat()


def _iso(d: str, field_name: str) -> dt.date:
    try:
        return dt.date.fromisoformat(d)
    except (TypeError, ValueError):
        raise InputError("bad_date", f"{field_name} must be YYYY-MM-DD") from None


def _rejected_pass(item: dict) -> tuple | None:
    """The pass (as in ``_pass_key``) and time of an image that was refused; None when it does not say when it was taken."""
    props = item.get("properties") or {}
    when = props.get("datetime")
    if not isinstance(when, str) or not when:
        return None
    return props.get("platform", ""), props.get("s2:datatake_id") or when[:16], when


def _discover(boundary: Boundary, start: str, end: str, limit: int, stac=None, inventory=None, fallback=True) -> tuple[list, dict]:
    bbox = coarse_bbox(boundary.bbox)
    info = {"bbox": bbox, "adapter": None, "errors": []}
    items = None
    for adapter in (stac or EarthSearchStac(), inventory or S3Inventory())[: 2 if fallback else 1]:
        try:
            if isinstance(adapter, S3Inventory) or getattr(adapter, "name", "") == "earth-search-s3-inventory":
                items = adapter.search(mgrs_tiles_for_bbox(boundary.bbox), start, end, limit=limit * 3)
            else:
                items = adapter.search(bbox, start, end, limit=limit * 3)
            info["adapter"] = adapter.name
            break
        except ProviderError as e:
            info["errors"].append({"adapter": adapter.name, "code": e.code})
    if items is None:
        raise ProviderError("earth-search", "unreachable", "all discovery adapters failed")
    scenes, bad = [], []
    for it in items:
        try:
            scenes.append(parse_item(it))
        except MetadataError as e:
            bad.append({"id": it.get("id"), "reason": e.code, "pass": _rejected_pass(it)})
    kept, dropped = deduplicate(scenes)
    # A full answer may have been cut off at the limit; the provider returns the newest images first.
    return kept, {**info, "rejected": bad, "dropped": dropped, "found": len(items), "truncated": len(items) >= limit * 3}


def _analyze_pass(boundary: Boundary, group: list, reader=None, with_layers=True) -> tuple[dict | None, list]:
    """For tiles of one pass, analyse the tile that covers most of the field (others recorded)."""
    best, best_cov, notes = None, -1.0, []
    for scene in group:
        try:
            sa, poly = read_scene(scene, boundary, reader) if reader else read_scene(scene, boundary)
            obs = analyze_arrays(scene, boundary, sa, poly, with_layers=with_layers)
            cov = 1.0 - obs["quality"]["nodataFraction"]
            obs["timing"] = {"reads": sa.stats}
            if cov > best_cov:
                if best is not None:
                    notes.append({"id": best["sceneId"], "reason": "same_pass_other_tile_less_coverage"})
                best, best_cov = obs, cov
            else:
                notes.append({"id": scene.id, "reason": "same_pass_other_tile_less_coverage"})
        except (ReadError, MetadataError) as e:
            notes.append({"id": scene.id, "reason": e.code})
    if best is not None and best_cov < 0.999:
        best["flags"].append("field_not_fully_covered_by_one_tile")
    return best, notes


def _screen_pass(boundary: Boundary, group: list, reader=None) -> tuple[float, float, list]:
    """(imaged share, valid share, notes) of the field in one pass from the cloud mask alone, for the tile that
    covers most of the field (the tile ``_analyze_pass`` would use)."""
    best, notes = (0.0, 0.0), []
    for scene in group:
        try:
            shares = read_mask_fractions(scene, boundary, reader) if reader else read_mask_fractions(scene, boundary)
        except (ReadError, MetadataError) as e:
            notes.append({"id": scene.id, "reason": e.code})
            continue
        best = max(best, shares)
        if shares[0] >= FULLY_IMAGED:
            break  # the other tiles repeat the same pixels
    return *best, notes


def _usable(obs: dict | None) -> bool:
    return obs is not None and any(i["status"] == "ok" for i in obs["indices"])


def _imaged(obs: dict | None) -> float:
    return 0.0 if obs is None else 1.0 - obs["quality"]["nodataFraction"]


def _clear_but_refused(obs: dict | None) -> bool:
    """All of the field was clearly visible, but no index passed the other gates. With part of it under cloud the
    cloud may be the cause, so such an image counts as not clear enough."""
    return obs is not None and all(i["status"] != "ok" and i["support"]["validAreaFraction"] >= FULLY_IMAGED for i in obs["indices"])


def _refused_for_shape(obs: dict | None) -> bool:
    """The field is too small or narrow for the pixels: no other date can help."""
    return _clear_but_refused(obs) and all(_SHAPE_REASONS & set(i["reasons"]) for i in obs["indices"])


_SHAPE_REASONS = frozenset({"too_few_pixels", "no_interior_pixels", "mixed_edge_pixels"})
# Notes that do not mean "an image of this field could not be read".
_HARMLESS_NOTES = frozenset({"same_pass_other_tile_less_coverage", "outside_tile"})


def _read_failed(notes: list) -> bool:
    return any(n["reason"] not in _HARMLESS_NOTES for n in notes)


class _PassTally:
    """Counts the passes over the field and how many of them were judged, so that "no clear image" is claimed
    only when every pass was checked."""

    def __init__(self, search: dict):
        self.cut_off = search["truncated"]  # older images may exist beyond the search limit
        self.rejected = search["rejected"]  # images whose description could not be used
        self.found = self.checked = self.seen = 0
        self.refused = False  # a clear image exists, but no reliable value could be taken from it
        self.judged: set = set()
        self.failed_at: list = []  # times of passes that could not be read in full

    def add(self, group: list, imaged: float, notes: list, obs: dict | None = None) -> None:
        """One pass: ``imaged`` is the share of the field its best tile showed; ``notes`` say why other tiles did not."""
        failed = imaged < FULLY_IMAGED and _read_failed(notes)  # a failed tile cannot add to one that shows it all
        if imaged <= NOT_IMAGED and not failed:
            return  # no tile of this pass covers the field
        self.found += 1
        self.seen += imaged > NOT_IMAGED
        self.refused = self.refused or _clear_but_refused(obs)
        if failed:
            self.failed_at.append(group[0].datetime)
        else:
            self.checked += 1
            if imaged >= FULLY_IMAGED:
                self.judged.add(_pass_key(group))

    def not_reached(self, n: int) -> None:
        self.found += n

    @property
    def complete(self) -> bool:
        return self.checked == self.found and not self.cut_off and not self.rejected

    def status_without_clear_pass(self) -> str:
        if self.refused:
            return "clear_scene_not_measurable"
        if self.complete:
            return "no_clear_scene" if self.checked else "no_scene"
        if not self.seen:  # only images that failed are called unreadable, not images left out
            return "scenes_unreadable" if self.failed_at or self.rejected else "unavailable"
        return "no_clear_scene_in_checked_passes"

    def unread_after(self, when: str) -> int:
        """Passes that could not be read and are newer than ``when``, or do not say when they were taken."""
        refused = {b["pass"] and b["pass"][:2] for b in self.rejected if b["pass"] is None or (b["pass"][2] > when and b["pass"][:2] not in self.judged)}
        return sum(t > when for t in self.failed_at) + len(refused)

    def report(self) -> dict:
        return {"passesFound": self.found, "passesChecked": self.checked, "allPassesChecked": self.complete}


def _pass_key(group: list) -> tuple:
    return group[0].platform, group[0].datatake_id or group[0].datetime[:16]


def _passes_newest_first(scenes: list, truncated: bool) -> list:
    groups = sorted(same_pass_groups(scenes).values(), key=lambda g: g[0].datetime, reverse=True)
    # The oldest pass of a cut-off search may lack the tile that covers the field.
    return groups[:-1] if truncated and len(groups) > 1 else groups


def observations(boundary_geojson: dict, start: str, end: str, max_scenes: int = 6, *, stac=None, inventory=None,
                 reader=None, with_layers: bool = True) -> dict:
    t0 = time.perf_counter()
    d0, d1 = _iso(start, "from"), _iso(end, "to")
    if d1 < d0 or (d1 - d0).days > MAX_DATE_RANGE_DAYS:
        raise InputError("date_range", f"date range must be 0-{MAX_DATE_RANGE_DAYS} days")
    if d0 < dt.date(2017, 1, 1):
        raise InputError("date_range", "Sentinel-2 L2A analysis starts in 2017")
    max_scenes = max(1, min(max_scenes, MAX_SCENES))
    b = parse_boundary(boundary_geojson)
    if not _ANALYSIS_SLOTS.acquire(timeout=20):
        raise ProviderError("dala", "busy", "analysis capacity is busy; retry shortly")
    try:
        scenes, search = _discover(b, start, end, max_scenes, stac, inventory)
        groups = _passes_newest_first(scenes, search["truncated"])
        newest = groups[:max_scenes]
        with ThreadPoolExecutor(max_workers=WORKERS) as ex:
            def analyse(gs: list) -> list:
                return list(ex.map(lambda g: _analyze_pass(b, g, reader, with_layers), gs))

            results = list(zip(newest, analyse(newest)))  # (pass, (observation or None, notes))
            screened: list = []  # (pass, imaged share, notes) for older passes judged from the cloud mask
            waiting = groups[max_scenes:]
            provider_down = any(_read_failed(n) for _, (_, n) in results) and not any(o for _, (o, _) in results)
            if not provider_down and not any(_usable(o) or _refused_for_shape(o) for _, (o, _) in results):
                # None of the newest passes is clear (common in winter). Look further back in small batches: read
                # only the cloud mask of each older pass and analyse those that are clear enough, until one is usable.
                if search["truncated"] and search["adapter"] != S3Inventory.name and time.perf_counter() - t0 < LOOK_BACK_UNTIL_S:
                    try:  # not with the S3 fallback, which needs one request per image
                        scenes, search = _discover(b, start, end, MAX_SEARCH_ITEMS // 3, stac, inventory, fallback=False)
                        done = {_pass_key(g) for g in newest}
                        waiting = [g for g in _passes_newest_first(scenes, search["truncated"]) if _pass_key(g) not in done]
                    except ProviderError:
                        pass  # keep the first answer, which is marked as cut off
                analysed = 0
                while waiting and len(screened) + analysed < MAX_SCREENED_PASSES and time.perf_counter() - t0 < LOOK_BACK_UNTIL_S:
                    size = min(WORKERS, MAX_SCREENED_PASSES - len(screened) - analysed)
                    batch, waiting = waiting[:size], waiting[size:]
                    clear, read = [], False
                    for g, (imaged, valid, n) in zip(batch, list(ex.map(lambda g: _screen_pass(b, g, reader), batch))):
                        read = read or imaged > NOT_IMAGED or not _read_failed(n)
                        if valid >= GATE_MIN_VALID_AREA_FRACTION:
                            clear.append(g)
                        else:
                            screened.append((g, imaged, n))
                    now, later = clear[: MAX_LOOK_BACK_ANALYSES - analysed], clear[MAX_LOOK_BACK_ANALYSES - analysed:]
                    analysed += len(now)
                    waiting = later + waiting
                    fresh = list(zip(now, analyse(now)))
                    results += fresh
                    if not read or later or any(_usable(o) for _, (o, _) in fresh):
                        break  # the provider stopped answering, the limit is reached, or a clear image was found
    finally:
        _ANALYSIS_SLOTS.release()
    tally = _PassTally(search)
    for g, (o, n) in results:
        tally.add(g, _imaged(o), n, o)
    for g, imaged, n in screened:
        tally.add(g, imaged, n)
    tally.not_reached(len(waiting))
    obs = sorted((o for _, (o, _) in results if o is not None), key=lambda o: o["acquiredAt"], reverse=True)
    latest = next((o for o in obs if _usable(o)), None)
    return {
        "schema": "dala.observations.v2",
        "fieldAreaHa": b.area_ha,
        "observations": obs,
        "latestUsableSceneId": latest["sceneId"] if latest else None,
        "status": "ok" if latest else tally.status_without_clear_pass(),
        "search": {**search, "from": start, "to": end, "passesAnalysed": len(results), **tally.report(),
                   "newerPassesUnread": tally.unread_after(latest["acquiredAt"]) if latest else 0,
                   "notes": [x for n in [*(n for _, (_, n) in results), *(n for *_, n in screened)] for x in n]},
        "engineVersion": ENGINE_VERSION,
        "timing": {"seconds": time.perf_counter() - t0},
    }


def field_history(boundary_geojson: dict, start: str, end: str, years_back: int = 3, scenes_per_season: int = 3, *,
                  stac=None, inventory=None, reader=None) -> dict:
    t0 = time.perf_counter()
    d0, d1 = _iso(start, "from"), _iso(end, "to")
    if d1 < d0 or (d1 - d0).days > 62:
        raise InputError("date_range", "history window must be 0-62 days")
    years_back = max(1, min(years_back, MAX_HISTORY_YEARS))
    scenes_per_season = max(1, min(scenes_per_season, 3))
    b = parse_boundary(boundary_geojson)
    seasons = []
    reps = {}
    failed_in_a_row = 0

    def stopped() -> bool:
        return failed_in_a_row >= MAX_FAILED_READS or time.perf_counter() - t0 > HISTORY_UNTIL_S

    if not _ANALYSIS_SLOTS.acquire(timeout=20):
        raise ProviderError("dala", "busy", "analysis capacity is busy; retry shortly")
    try:
        for k in range(0, years_back + 1):
            s, e = history.shift_window(start, end, k)
            if dt.date.fromisoformat(s) < dt.date(2017, 1, 1):
                break
            entry = {"year": dt.date.fromisoformat(e).year, "from": s, "to": e, "observations": [], "status": "ok"}
            if stopped():
                entry.update(status="unavailable", reason="not_checked", summary=history.season_summary([]))
                seasons.append(entry)
                continue
            try:
                scenes, _search = _discover(b, s, e, scenes_per_season * 2, stac, inventory)
            except ProviderError as err:
                entry.update(status="unavailable", reason=err.code, summary=history.season_summary([]))
                seasons.append(entry)
                continue
            groups = list(same_pass_groups(scenes).values())
            groups.sort(key=lambda g: (min((x.cloud_cover if x.cloud_cover is not None else 100) for x in g), g[0].datetime))
            best_arrays = None
            tally = _PassTally(_search)
            tried = reached = opened = 0
            for g in groups:
                if tried == scenes_per_season:
                    break
                reached += 1
                seen, notes = None, []
                cut = False
                for scene in g:  # normally one read: a further tile of the pass only if this one misses part of the field
                    cut = opened >= 2 * scenes_per_season or stopped()
                    if cut:
                        break
                    try:
                        sa, poly = read_scene(scene, b, reader) if reader else read_scene(scene, b)
                        o = analyze_arrays(scene, b, sa, poly, with_layers=False)
                    except (ReadError, MetadataError) as err:
                        notes.append({"id": scene.id, "reason": err.code})
                        if err.code not in _HARMLESS_NOTES:
                            opened += 1
                            failed_in_a_row += 1
                        continue
                    opened += 1
                    failed_in_a_row = 0
                    cov = _imaged(o)
                    if cov > NOT_IMAGED and (seen is None or cov > seen[0]):
                        seen = (cov, o, (scene, sa, poly))
                    if cov >= FULLY_IMAGED:
                        break
                if cut and seen is None and not _read_failed(notes):
                    reached -= 1  # nothing is known about this pass
                    break
                if cut:
                    notes.append({"id": g[0].id, "reason": "other_tile_not_read"})
                tally.add(g, seen[0] if seen else 0.0, notes, seen[1] if seen else None)
                if seen is None and not _read_failed(notes):
                    continue  # no tile of this pass shows the field
                tried += 1
                entry["observations"] += [{"sceneId": n["id"], "status": "unavailable", "reason": n["reason"]} for n in notes if n["reason"] not in _HARMLESS_NOTES]
                if seen is None:
                    continue
                _, o, arrays = seen
                entry["observations"].append({k2: o[k2] for k2 in ("sceneId", "acquiredAt", "quality", "indices", "mgrsTile")})
                ndvi = next(i for i in o["indices"] if i["name"] == "NDVI")
                score = ndvi["support"]["validAreaFraction"]
                if best_arrays is None or score > best_arrays[0]:
                    best_arrays = (score, arrays)
            tally.not_reached(len(groups) - reached)
            entry["summary"] = history.season_summary([x for x in entry["observations"] if "indices" in x])
            entry["passes"] = tally.report()
            status = tally.status_without_clear_pass()
            if status == "no_scene":
                entry.update(status="no_scene", reason="The scene archive has no image of this field for this window (Earth Search sentinel-2-c1-l2a has gaps, e.g. 2022 for some tiles).")
            elif not any(v["n"] for v in entry["summary"].values()):
                entry.update(status=status, reason=f"No clear image was found; {tally.checked} of {tally.found} passes were fully checked.")
            if best_arrays:
                reps[entry["year"]] = best_arrays[1]
            seasons.append(entry)
    finally:
        _ANALYSIS_SLOTS.release()
    current_year = seasons[0]["year"] if seasons else None
    changes = []
    if current_year in reps:
        for s in seasons[1:]:
            if s["year"] in reps:
                ch = history.common_mask_change(b, reps[current_year], reps[s["year"]])
                changes.append({"against": s["year"], **ch})
    return {
        "schema": "dala.history.v1",
        "comparison": "same_land",
        "comparisonNote": "Prior crops are unknown, so this compares the same land in the same calendar window, not the same crop or stage.",
        "seasons": seasons,
        "changesVsCurrent": changes,
        "trend": {n: history.trend(seasons, n) for n in ("NDVI", "NDMI")},
        "engineVersion": ENGINE_VERSION,
        "timing": {"seconds": time.perf_counter() - t0},
    }


def _baseline(lat: float, lon: float, ref_day: dt.date, fetch_archive=openmeteo.fetch_archive) -> dict:
    """30-day P and P-ET0 sums ending on the same calendar day in each baseline year 1991..(ref-1)."""
    key = ("baseline", lat, lon, ref_day.strftime("%m-%d"), ref_day.year)
    hit = BASELINE_CACHE.get(key)
    if hit is not None:
        return hit
    last_year = ref_day.year - 1
    resp = fetch_archive(lat, lon, "1991-01-01", f"{last_year}-12-31", daily=("precipitation_sum", "et0_fao_evapotranspiration"))
    t = resp["daily"]["time"]
    idx = {d: i for i, d in enumerate(t)}
    p, e = resp["daily"]["precipitation_sum"], resp["daily"]["et0_fao_evapotranspiration"]
    p30, cwb30 = [], []
    for y in range(1991, last_year + 1):
        try:
            end = ref_day.replace(year=y)
        except ValueError:
            end = ref_day.replace(year=y, day=28)
        days = [(end - dt.timedelta(days=k)).isoformat() for k in range(30)]
        if not all(d in idx for d in days):
            continue
        pv = [p[idx[d]] for d in days]
        ev = [e[idx[d]] for d in days]
        if any(v is None for v in pv + ev):
            continue
        p30.append(sum(pv))
        cwb30.append(sum(a - b for a, b in zip(pv, ev)))
    out = {"years": f"1991-{last_year}", "n": len(p30), "p30": p30, "cwb30": cwb30, "source": "ERA5 via Open-Meteo archive",
           "licence": "CC BY 4.0", "licenceUrl": e5.SOURCE["licenceUrl"]}
    BASELINE_CACHE.put(key, out)
    return out


def _baseline_tile(lat0: int, lon0: int) -> dict:
    """ERA5 baseline tile for one 1-degree tile (manifest re-read after an hour)."""
    man = WEATHER_CACHE.get(("era5-manifest",))
    if man is None or time.time() - man[1] > 3600:
        man = (era5_store.fetch_manifest(), time.time())
        WEATHER_CACHE.put(("era5-manifest",), man)
    return era5_store.fetch_tile(man[0], lat0, lon0)


def _load_era5_points(lat0: int, lon0: int, fetch_baseline) -> list[dict]:
    """Download one baseline tile, check every point and cache them all. Requests for the same tile share one
    download; downloads of different tiles run side by side, two at most."""
    with _era5_tile_lock(lat0, lon0):
        failed = ERA5_FAILURES.get((lat0, lon0))
        if failed is not None:
            raise ProviderError(era5_store.PROVIDER, failed, "baseline tile recently unavailable")
        cached = [ERA5_POINT_CACHE.get(("era5pt", lat0, lon0, k)) for k in range(e5.POINTS_PER_TILE)]
        if all(c is not None for c in cached):  # another request loaded it while this one waited
            return cached
        try:
            with _ERA5_DOWNLOADS:
                tile = fetch_baseline(lat0, lon0)
            n = int(round(1 / ed.GRID_STEP))
            points = [e5.extract_point(tile, j * n + i, round(lat0 + j * ed.GRID_STEP, 2), round(lon0 + i * ed.GRID_STEP, 2))
                      for j in range(n) for i in range(n)]
        except ProviderError as e:
            ERA5_FAILURES.put((lat0, lon0), e.code)
            raise
        except (KeyError, IndexError, ValueError, TypeError, AttributeError):
            ERA5_FAILURES.put((lat0, lon0), "bad_response")
            raise ProviderError(era5_store.PROVIDER, "bad_response", "unexpected baseline content") from None
        for k, pt in enumerate(points):
            ERA5_POINT_CACHE.put(("era5pt", lat0, lon0, k), pt)
        return points


def _baseline_era5(clat: float, clon: float, ref_day: dt.date, fetch_baseline) -> dict:
    """30-day P and P - ET0 (DALA FAO-56 ET0 at the grid cell's height) ending on the same calendar day in
    each ERA5 baseline year 1991..(ref-1). Same output shape as ``_baseline``."""
    glat, glon = ed.nearest_grid(clat, clon)
    lat0, lon0 = ed.tile_origin(clat, clon)
    last_year = ref_day.year - 1  # only years complete before the reference day (no future data)
    key = ("era5", glat, glon, ref_day.strftime("%m-%d"), last_year)
    hit = BASELINE_CACHE.get(key)
    if hit is not None:
        return hit
    k = ed.tile_index(lat0, lon0, glat, glon)
    point = ERA5_POINT_CACHE.get(("era5pt", lat0, lon0, k))
    if point is None:
        point = _load_era5_points(lat0, lon0, fetch_baseline)[k]
    try:
        w = e5.windows(point, 0, ref_day, last_year)
    except (KeyError, IndexError, ValueError, TypeError):
        raise ProviderError(era5_store.PROVIDER, "bad_response", "unexpected baseline content") from None
    used = w["yearsUsed"]
    out = {"years": f"{used[0]}-{used[-1]}" if used else None, "n": len(used), "p30": w["p30"], "cwb30": w["cwb30"],
           "source": "ERA5 (Copernicus Climate Data Store), daily values and FAO-56 ET0 by DALA",
           "attribution": e5.SOURCE["attribution"], "licence": e5.SOURCE["licence"],
           "licenceUrl": e5.SOURCE["licenceUrl"], "citation": e5.SOURCE["citation"]}
    BASELINE_CACHE.put(key, out)
    return out


log = logging.getLogger(__name__)
WEATHER_SOURCES = ("ecmwf", "openmeteo")
# What the last weather request in this process used (no coordinates): shown in /status so an operator can
# see a fallback without reading logs. Empty until the first weather request after a start.
LAST_WEATHER: dict = {}
ECMWF_MAX_RUN_AGE_DAYS = 2  # a store older than this is stale: fall back rather than show old forecasts
ECMWF_SOURCE = {
    "name": "ECMWF IFS HRES open data (0.25 deg), daily tiles built by DALA",
    "url": "https://www.ecmwf.int/en/forecasts/datasets/open-data", "licence": "CC BY 4.0",
    "attribution": "Based on modified ECMWF IFS open data © European Centre for Medium-Range Weather Forecasts (ECMWF), "
                   "CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/); aggregated to local days and adjusted "
                   "to the field's height by DALA",
}


def weather_source() -> str:
    src = os.environ.get("DALA_WEATHER_SOURCE", "ecmwf")
    if src not in WEATHER_SOURCES:
        raise ValueError(f"DALA_WEATHER_SOURCE must be one of {WEATHER_SOURCES}")
    return src


def _store_tile(lat0: int, lon0: int) -> tuple[dict, dict]:
    """Manifest (cached 30 min) and the tile it names (immutable, cached by file name)."""
    man = WEATHER_CACHE.get(("ecmwf-manifest",))
    if man is None or time.time() - man[1] > 1800:
        man = (ecmwf_store.fetch_manifest(), time.time())
        WEATHER_CACHE.put(("ecmwf-manifest",), man)
    manifest = man[0]
    fname = manifest["tiles"].get(ed.tile_name(lat0, lon0))
    tile = WEATHER_CACHE.get(("ecmwf-tile", fname)) if fname else None
    if tile is None:
        tile = ecmwf_store.fetch_tile(manifest, lat0, lon0)
        WEATHER_CACHE.put(("ecmwf-tile", fname), tile)
    return manifest, tile


def _ecmwf_days(clat: float, clon: float, past_days: int, forecast_days: int, today: str, fetch_store) -> tuple[list, dict, dict]:
    """Days today-past_days .. today+forecast_days-1 (forecast_days counts today, as Open-Meteo does).
    A past date the store lacks becomes a day with every value missing, so no window shifts or shrinks."""
    glat, glon = ed.nearest_grid(clat, clon)
    lat0, lon0 = ed.tile_origin(clat, clon)
    manifest, tile = fetch_store(lat0, lon0)
    try:
        recs = {r["date"]: r for r in ed.point_days(tile, glat, glon)}
        elev = tile["elevationM"][ed.tile_index(lat0, lon0, glat, glon)]
        run = dt.datetime.strptime(tile["run"], "%Y%m%d%H").replace(tzinfo=dt.timezone.utc)
    except (KeyError, IndexError, ValueError, TypeError):
        raise ProviderError(ecmwf_store.PROVIDER, "bad_response", "unexpected tile content") from None
    t = dt.date.fromisoformat(today)
    if today not in recs or (t - run.date()).days > ECMWF_MAX_RUN_AGE_DAYS:
        raise ProviderError(ecmwf_store.PROVIDER, "stale", "stored weather does not cover today")
    days, flags = [], []
    for k in range(-past_days, forecast_days):
        d = (t + dt.timedelta(days=k)).isoformat()
        r = recs.get(d)
        if r is None and k >= 0:
            flags.append("forecast_shorter_than_requested")
            break
        kind = "model_past" if d < today else ("today_partial" if d == today else "forecast")
        r = r or {}
        days.append(wx.WeatherDay(
            date=d, kind=kind, tmax=r.get("tmax"), tmin=r.get("tmin"), rh_max=r.get("rh_max"), rh_min=r.get("rh_min"),
            tdew=r.get("tdew"), pressure_kpa=r.get("pressure_kpa"), wind10=r.get("wind10"), rs_mj=r.get("rs_mj"),
            rain_liquid_mm=r.get("rain_liquid_mm"), snow_we_mm=r.get("snow_we_mm"), snow_cm=None,
            precip_mm=r.get("precip_mm"), et0_provider_mm=None, run=r.get("run"), lead_start_h=r.get("leadStartH"),
            precip_resolution_mm=r.get("precipResolutionMm"),
        ))
    if any(d.date < today and d.lead_start_h not in (None, ed.FIRST_LEAD_H) for d in days):
        flags.append("past_days_from_longer_leads")  # a daily run was missed and could not be backfilled
    meta = {"gridLatitude": glat, "gridLongitude": glon, "gridElevationM": elev, "timezone": "Asia/Bishkek",
            "utcOffsetSeconds": ed.UTC_OFFSET_H * 3600,
            "units": {"tmax": "°C", "wind10": "m/s", "rs_mj": "MJ/m²", "pressure_kpa": "kPa", "precip_mm": "mm"}}
    info = {"issueTime": run.isoformat().replace("+00:00", "Z"), "storeGeneratedAt": tile.get("generatedAt"),
            "flags": flags}
    return days, meta, info


def _field_elevation(clat: float, clon: float, given: float | None, fetch_elevation) -> tuple[float | None, str | None]:
    """Field height: the request's value, else the DEM mean around the coarse point (cached); None if unavailable."""
    if given is not None:
        return given, "request"
    key = ("dem", clat, clon)
    hit = SOIL_CACHE.get(key)
    if hit is None:
        try:
            hit = fetch_elevation(clat, clon)
        except ReadError as e:
            log.warning("weather: terrain height unavailable (%s); no elevation correction", e.code)
            return None, None
        SOIL_CACHE.put(key, hit)
    return hit, "Copernicus DEM GLO-90"


def weather_summary(lat: float, lon: float, past_days: int = 45, forecast_days: int = 7, *,
                    fetch_forecast=openmeteo.fetch_forecast, fetch_archive=openmeteo.fetch_archive, fetch_store=None,
                    fetch_elevation=None, fetch_baseline=None,
                    source: str | None = None, today: str | None = None, field_elevation_m: float | None = None) -> dict:
    """Daily weather around a coarse point. ECMWF tiles first (``DALA_WEATHER_SOURCE``, default ecmwf);
    if they are unavailable or stale, Open-Meteo, with the reason in ``fallbackFrom``."""
    clat, clon = coarse_point(lon, lat)[1], coarse_point(lon, lat)[0]
    today = today or today_bishkek()
    source = source or weather_source()
    fallback = None
    if source == "ecmwf":
        try:
            days, meta, info = _ecmwf_days(clat, clon, past_days, forecast_days, today, fetch_store or _store_tile)
        except ProviderError as e:
            fallback = {"source": "ecmwf", "reason": e.code}
            log.warning("weather: ECMWF tiles not used (%s); falling back to Open-Meteo", e.code)
        else:
            # For the water-balance percentile, grid height and ET0 method are alike on both sides (the rain is not:
            # KNOWN_ISSUES WX-12, so today the percentile is withheld): ECMWF days at the grid cell's height against the
            # ERA5 baseline at its grid cell's height, both with DALA's FAO-56 ET0 (dew point first). Computed
            # before the field-height adjustment below, on copies.
            # Same latitude (the grid point's) and the same humidity method (dew point only) as the baseline
            # builder; without a grid height there is no like-for-like value (None, reason given later).
            grid_cwb = None
            if meta["gridElevationM"] is not None:
                grid_days = [wx.WeatherDay(**{f: getattr(d, f) for f in d.__dataclass_fields__ if f != "et0_flags"})
                             for d in days]
                wx.compute_et0(grid_days, meta["gridLatitude"], meta["gridElevationM"], ea_preference=("dewpoint",))
                grid_cwb = {d.date: (None if d.precip_mm is None or d.et0_mm is None else d.precip_mm - d.et0_mm)
                            for d in grid_days}
            fe, fe_src = _field_elevation(clat, clon, field_elevation_m, fetch_elevation or dem.elevation_m)
            grid_elev = meta["gridElevationM"]
            if fe is not None and grid_elev is not None:
                dz = fe - grid_elev
                for d in days:
                    downscale.adjust_day(d, dz)
                meta["fieldElevationM"] = fe
                meta["elevationCorrection"] = {
                    "applied": True, "fieldElevationSource": fe_src, "dzM": dz,
                    "lapseRateKPerKm": downscale.GAMMA_K_PER_M * 1000, "humidity": "relative humidity held constant",
                    "pressure": "hypsometric"}
                if abs(dz) > downscale.LARGE_DZ_M:
                    info["flags"].append("large_elevation_correction")
            else:
                meta["elevationCorrection"] = {"applied": False}
                info["flags"].append("elevation_correction_unavailable")
            LAST_WEATHER.clear()
            LAST_WEATHER.update({"source": "ecmwf", "run": info["issueTime"], "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")})
            # The daily dew point is a time mean of the model's 3-hourly values; the RH extremes from those
            # samples understate the daily range, so dew point comes first (FAO-56 eq. 14; ecmwf_daily docstring).
            et0_elev = meta.get("fieldElevationM", meta["gridElevationM"])
            wx.compute_et0(days, clat, et0_elev if et0_elev is not None else 0.0,
                           ea_preference=("dewpoint", "rh_extremes", "rh_max"))
            return _summarize(  # grid-to-field difference is corrected above, so no elevation flag from _summarize
                days, meta, clat, clon, today, None, fetch_archive, cwb_et0="dala",
                head={"retrievedAt": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                      "issueTime": info["issueTime"],
                      "issueTimeNote": "Run of the ECMWF IFS model. Past days are 6-30 h forecasts from the run issued the "
                                       "day before (12 UTC), or longer leads when a run was missed (flag "
                                       "past_days_from_longer_leads); model values, not station observations.",
                      "storeGeneratedAt": info["storeGeneratedAt"]},
                extra_flags=info["flags"],
                src={**ECMWF_SOURCE, **({"elevationAttribution": dem.ATTRIBUTION} if fe_src == "Copernicus DEM GLO-90" else {})},
                comparison_note="ECMWF open data has no ET0 field, so there is no provider ET0 to compare with.",
                era5=(fetch_baseline or _baseline_tile, grid_cwb))
    key = ("fc", clat, clon, past_days, forecast_days, today)
    resp = WEATHER_CACHE.get(key)
    retrieved = None
    if resp is None:
        try:
            resp = fetch_forecast(clat, clon, past_days=past_days, forecast_days=forecast_days)
        except ProviderError as e:
            LAST_WEATHER.clear()
            LAST_WEATHER.update({"source": "none", "fallbackReason": fallback["reason"] if fallback else None,
                                 "openMeteoReason": e.code, "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")})
            raise
        retrieved = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        resp = {**resp, "_retrieved_at": retrieved}
        WEATHER_CACHE.put(key, resp)
    days, meta = wx.parse_daily(resp, source="forecast", today=today)
    elev = meta["gridElevationM"] if meta["gridElevationM"] is not None else 0.0
    wx.compute_et0(days, clat, elev)
    out = _summarize(
        days, meta, clat, clon, today, field_elevation_m, fetch_archive, cwb_et0="provider",
        head={"retrievedAt": resp.get("_retrieved_at", retrieved), "issueTime": None,
              "issueTimeNote": "Open-Meteo does not return the model run time; data reflect the latest run available at retrieval."},
        extra_flags=[], src={"name": "Open-Meteo forecast API (best-match models)", "url": "https://open-meteo.com/", "licence": "CC BY 4.0",
             "attribution": "Weather data by Open-Meteo.com"})
    if fallback:
        out["fallbackFrom"] = fallback
    LAST_WEATHER.clear()
    LAST_WEATHER.update({"source": "openmeteo", "fallbackReason": fallback["reason"] if fallback else None,
                         "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")})
    return out


def _summarize(days, meta, clat, clon, today, field_elevation_m, fetch_archive, *, cwb_et0: str, head: dict,
               extra_flags: list, src: dict, comparison_note: str | None = None, era5=None) -> dict:
    elev = meta["gridElevationM"] if meta["gridElevationM"] is not None else 0.0
    flags = list(extra_flags)
    if field_elevation_m is not None and abs(field_elevation_m - elev) > 300:
        flags.append("large_grid_to_field_elevation_difference")
    # rolling indicators ending yesterday (last complete local day)
    past = [d for d in days if d.date < today]
    def last(n, attr):
        vals = [getattr(d, attr) for d in past[-n:]] if len(past) >= n else [None]
        return drought.window_sum(vals)
    p7, p30 = last(7, "precip_mm"), last(30, "precip_mm")
    et0_attr = "et0_provider_mm" if cwb_et0 == "provider" else "et0_mm"
    cwb_vals = [None if d.precip_mm is None or getattr(d, et0_attr) is None else d.precip_mm - getattr(d, et0_attr) for d in past[-30:]] if len(past) >= 30 else [None]
    cwb30 = drought.window_sum(cwb_vals)
    indicators = {"p7Mm": p7.value, "p30Mm": p30.value, "cwb30Mm": cwb30.value, "windowEnd": past[-1].date if past else None,
                  "missingDays30": p30.missing, "cwbEt0": cwb_et0}
    baseline = {"status": "unavailable"}
    notice = None
    current_source = drought.ECMWF_IFS if era5 is not None else drought.OPEN_METEO_FORECAST
    # The ERA5 tiles are only ever used with ECMWF weather.
    usable = [b for b in ((drought.ERA5_TILES, drought.ERA5_ARCHIVE) if era5 is not None else (drought.ERA5_ARCHIVE,))
              if drought.precip_comparable(current_source, b)]
    if p30.value is not None and not usable:
        # Not requested either: it could not be used, and it costs provider quota.
        baseline = {"status": "withheld", "reason": "precipitation_sources_differ", "comparable": False,
                    "currentSource": current_source, "baselineSource": "era5"}
    elif p30.value is not None and era5 is not None:
        baseline, notice = _era5_comparison(p30, past, indicators["windowEnd"], clat, clon, fetch_archive, *era5, usable)
    elif p30.value is not None:
        try:
            base = _baseline(clat, clon, dt.date.fromisoformat(indicators["windowEnd"]), fetch_archive)
            enough = base["n"] >= drought.MIN_BASELINE_YEARS  # never rank against a handful of years (WX-07)
            pp = drought.empirical_percentile(p30.value, base["p30"]) if enough else None
            # The baseline's water balance uses Open-Meteo's ET0; a current value built on DALA's own ET0 is not
            # comparable with it (drought.py: one ET0 definition for both), so that percentile is withheld.
            same_et0 = cwb_et0 == "provider"
            pc = drought.empirical_percentile(cwb30.value, base["cwb30"]) if same_et0 and enough and cwb30.value is not None else None
            baseline = {"status": "ok", "years": base["years"], "n": base["n"], "p30Percentile": pp, "cwb30Percentile": pc,
                        "source": base["source"], **_licence(base),
                        "note": "Current window uses the forecast API's model past days; the baseline uses ERA5. Both come from models, at different grids."
                        if same_et0 else "Current window uses ECMWF IFS short-range forecasts; the baseline uses ERA5. Both come from "
                        "models, at different grids. The water-balance percentile is withheld because the baseline's ET0 is "
                        "computed differently."}
            # Every withheld water-balance percentile says why (pre-check of d8f0eb6, F3).
            if not same_et0:
                baseline["cwb30PercentileReason"] = "baseline_et0_definition_differs"
            elif not enough:
                baseline["cwb30PercentileReason"] = "insufficient_baseline_years"
            elif cwb30.value is None:
                baseline["cwb30PercentileReason"] = "current_window_incomplete"
            if not enough:
                baseline["percentileReason"] = "insufficient_baseline_years"
            notice = drought.dry_notice(pp, base["n"], "30-day precipitation")
        except ProviderError as e:
            baseline = {"status": "unavailable", "reason": e.code}
    if baseline["status"] == "ok":
        baseline["comparable"] = True  # the page shows a rank only with this mark
    if any((d.snow_we_mm or 0) > 0 for d in days):
        flags.append("snowfall_in_window")
    if any(d.tmin is not None and d.tmin < 0 for d in days):
        flags.append("freezing_temperatures")
    cmp = wx.compare_et0([d for d in days if d.kind != "forecast"])
    if comparison_note and cmp.get("n") == 0:
        cmp["note"] = comparison_note
    return {
        "schema": wx.WEATHER_SCHEMA,
        "point": {"lat": clat, "lon": clon, "precision": "0.01 deg (~1 km)"},
        "grid": meta, "today": today, **head,
        "days": [d.to_dict() for d in days],
        "et0Comparison": cmp,
        "indicators": indicators, "baseline": baseline, "notice": notice, "flags": flags,
        "source": src,
    }


def _licence(base: dict) -> dict:
    """Licence name, link and citation of a baseline, for the page's credit line (review of 92523a1, m4)."""
    return {k: base[k] for k in ("licence", "licenceUrl", "citation") if base.get(k)}


def _era5_comparison(p30, past, window_end: str, clat: float, clon: float, fetch_archive, fetch_baseline,
                     grid_cwb: dict | None, usable: list[str]) -> tuple[dict, dict | None]:
    """Baseline section for the ECMWF path: ERA5 baseline with both percentiles; if the ERA5 tiles are not
    available, the Open-Meteo ERA5 archive with the precipitation percentile only (``fallbackFrom``).
    Only the baselines in ``usable`` (listed as comparable with ECMWF) are requested."""
    ref = dt.date.fromisoformat(window_end)
    base, fallback = None, None
    if drought.ERA5_TILES in usable:
        try:
            base = _baseline_era5(clat, clon, ref, fetch_baseline)
        except ProviderError as e:
            if drought.ERA5_ARCHIVE not in usable:
                log.warning("weather: ERA5 baseline not used (%s); no other comparable baseline", e.code)
                return {"status": "unavailable", "reason": e.code}, None
            log.warning("weather: ERA5 baseline not used (%s); falling back to the Open-Meteo archive", e.code)
            fallback = {"source": "era5", "reason": e.code}
    if base is None:
        came_from = {"fallbackFrom": fallback} if fallback else {}
        try:
            base = _baseline(clat, clon, ref, fetch_archive)
        except ProviderError as e2:
            return {"status": "unavailable", "reason": e2.code, **came_from}, None
        pp = drought.empirical_percentile(p30.value, base["p30"]) if base["n"] >= drought.MIN_BASELINE_YEARS else None
        return {"status": "ok", "years": base["years"], "n": base["n"], "p30Percentile": pp, "cwb30Percentile": None,
                "cwb30PercentileReason": "baseline_et0_definition_differs", "source": base["source"],
                **_licence(base), **came_from,
                **({} if pp is not None else {"percentileReason": "insufficient_baseline_years"}),
                "note": "Current window uses ECMWF IFS short-range forecasts; the baseline uses ERA5. Both come from "
                        "models, at different grids. The water-balance percentile is withheld because the baseline's "
                        "ET0 is computed differently."}, drought.dry_notice(pp, base["n"], "30-day precipitation")
    cwb_cmp = drought.window_sum([grid_cwb.get(d.date) for d in past[-30:]] if grid_cwb is not None and len(past) >= 30
                                 else [None])
    enough = base["n"] >= drought.MIN_BASELINE_YEARS  # no ranking against a handful of years (recurring mistake 6)
    pp = drought.empirical_percentile(p30.value, base["p30"]) if enough else None
    pc = drought.empirical_percentile(cwb_cmp.value, base["cwb30"]) if enough and cwb_cmp.value is not None else None
    out = {"status": "ok", "years": base["years"], "n": base["n"], "p30Percentile": pp, "cwb30Percentile": pc,
           "cwb30CompareMm": cwb_cmp.value, "source": base["source"], "attribution": base["attribution"],
           **_licence(base),
           "note": "Current window uses ECMWF IFS short-range forecasts; the baseline uses ERA5 reanalysis. Both are "
                   "model values for a 0.25° grid cell, and the water-balance percentile uses DALA's FAO-56 ET0 at the "
                   "grid cell's height on both sides (cwb30CompareMm), not the field-height value above."}
    if not enough:
        out["percentileReason"] = "insufficient_baseline_years"
        out["cwb30PercentileReason"] = "insufficient_baseline_years"
    elif grid_cwb is None:
        out["cwb30PercentileReason"] = "grid_elevation_missing"
    elif cwb_cmp.value is None:
        out["cwb30PercentileReason"] = "current_window_incomplete"
    return out, drought.dry_notice(pp, base["n"], "30-day precipitation")


def soil_prior(lat: float, lon: float, *, fetch=soilmod.fetch) -> dict:
    clon, clat = coarse_point(lon, lat)
    key = ("soil", clat, clon)
    resp = SOIL_CACHE.get(key)
    if resp is None:
        resp = fetch(clat, clon)
        SOIL_CACHE.put(key, resp)
    rows = soilmod.parse(resp)
    variants = {}
    for name, fc_prop in (("fc33", "wv0033"), ("fc10", "wv0010")):
        try:
            layers = soilmod.to_layers(rows, fc_property=fc_prop)
            variants[name] = [{"topM": l.top_m, "bottomM": l.bottom_m, "thetaFc": l.theta_fc, "thetaWp": l.theta_wp} for l in layers]
        except InputError as e:
            variants[name] = {"error": e.code}
    return {
        "schema": "dala.soil.v1", "point": {"lat": clat, "lon": clon}, "rows": rows, "layers": variants,
        "default": "fc33",
        "source": {"name": "ISRIC SoilGrids v2.0", "url": "https://soilgrids.org", "licence": "CC BY 4.0", "resolutionM": 250},
        "caveats": [
            "Modelled at about 250 m; a field can differ substantially.",
            "Field capacity proxy is 33 kPa by default; 10 kPa is shown for comparison (closer for sandy soils).",
            "Retention values are assumed to refer to fine earth and are reduced by the coarse-fragment fraction (assumption, not verified against the product definition).",
            "A soil map cannot tell how wet the soil is today.",
        ],
    }
