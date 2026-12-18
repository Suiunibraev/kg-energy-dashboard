"""Build the web geography assets used by the 3D terrain and the 2D map.

Run once (or when sources change):  python tools/geo/build_geo_assets.py --raw /tmp/geo
Outputs go to frontend/public/geo/. Everything is derived from open data:

- Elevation: Copernicus DEM GLO-90 (AWS Open Data, s3://copernicus-dem-90m).
- Borders, oblasts, lakes/reservoirs, glaciers, rivers (named): Natural Earth 1:10m (public domain).
- Cropland: ESA WorldCover 2021 v200, class 40 (CC BY 4.0), read from overviews (~300 m).
- Drainage network: derived here from the DEM (priority-flood + D8 flow accumulation). Illustrative.
- Power plants: WRI Global Power Plant Database v1.3 (CC BY 4.0).

The raw Natural Earth GeoJSON files and gppd.csv must already be in --raw (see docs/GEO_DATA.md).
"""

from __future__ import annotations

import argparse
import heapq
import json
import math
import os
from pathlib import Path

import numpy as np
from PIL import Image

os.environ.setdefault("CURL_CA_BUNDLE", os.environ.get("SSL_CERT_FILE", "/etc/ssl/certs/ca-certificates.crt"))
os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
os.environ.setdefault("GDAL_HTTP_MAX_RETRY", "3")

import rasterio  # noqa: E402
from rasterio.enums import Resampling  # noqa: E402
from rasterio.features import rasterize  # noqa: E402
from rasterio.transform import from_bounds  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "frontend" / "public" / "geo"

# Scene extent (lon/lat). Kyrgyzstan spans ~69.25-80.3 E, 39.15-43.27 N.
W, S, E, N = 69.0, 39.0, 80.5, 43.5
STEP = 0.005  # ~450 m analysis grid
GW, GH = int(round((E - W) / STEP)), int(round((N - S) / STEP))  # 2300 x 900
MESH_W, MESH_H = 576, 226  # mesh heightmap (Uint16 metres)
TEX_W, TEX_H = 2048, 802  # colour + data textures


def log(msg: str) -> None:
    print(msg, flush=True)


# ------------------------------------------------------------------ elevation
def read_dem() -> np.ndarray:
    dem = np.full((GH, GW), np.nan, dtype=np.float32)
    per_tile = int(round(1 / STEP))  # 200 px per 1-degree tile
    for lat in range(int(S), int(math.ceil(N))):
        for lon in range(int(W), int(math.ceil(E))):
            name = f"Copernicus_DSM_COG_30_N{lat:02d}_00_E{lon:03d}_00_DEM"
            url = f"/vsicurl/https://copernicus-dem-90m.s3.amazonaws.com/{name}/{name}.tif"
            try:
                with rasterio.open(url) as src:
                    data = src.read(1, out_shape=(per_tile, per_tile), resampling=Resampling.average).astype(np.float32)
            except Exception as exc:  # noqa: BLE001
                log(f"  missing {name}: {exc}")
                continue
            # tile covers lon..lon+1, lat..lat+1 ; row 0 is north
            c0 = int(round((lon - W) / STEP))
            r0 = int(round((N - (lat + 1)) / STEP))
            rs, cs = slice(max(r0, 0), min(r0 + per_tile, GH)), slice(max(c0, 0), min(c0 + per_tile, GW))
            dem[rs, cs] = data[rs.start - r0 : rs.stop - r0, cs.start - c0 : cs.stop - c0]
            log(f"  {name} ok")
    dem = np.where(np.isnan(dem), np.nanmin(dem), dem)
    return dem


def read_cropland() -> np.ndarray:
    """Fraction of cropland (WorldCover class 40) on the analysis grid."""
    crop = np.zeros((GH, GW), dtype=np.float32)
    per = int(round(3 / STEP))  # 600 px per 3-degree tile
    for lat in range(36, 45, 3):
        for lon in range(69, 81, 3):
            if lat + 3 <= S or lat >= N or lon + 3 <= W or lon >= E:
                continue
            name = f"ESA_WorldCover_10m_2021_v200_N{lat:02d}E{lon:03d}_Map.tif"
            url = f"/vsicurl/https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/{name}"
            try:
                with rasterio.open(url) as src:
                    # Read 4x finer than the target and average the class-40 mask for a fraction.
                    data = src.read(1, out_shape=(per * 4, per * 4), resampling=Resampling.nearest)
            except Exception as exc:  # noqa: BLE001
                log(f"  missing {name}: {exc}")
                continue
            mask = (data == 40).astype(np.float32).reshape(per, 4, per, 4).mean(axis=(1, 3))
            c0 = int(round((lon - W) / STEP))
            r0 = int(round((N - (lat + 3)) / STEP))
            rs, cs = slice(max(r0, 0), min(r0 + per, GH)), slice(max(c0, 0), min(c0 + per, GW))
            crop[rs, cs] = mask[rs.start - r0 : rs.stop - r0, cs.start - c0 : cs.stop - c0]
            log(f"  {name} ok")
    return crop


# ------------------------------------------------------------------ vectors
def load(raw: Path, name: str) -> dict:
    return json.loads((raw / f"{name}.geojson").read_text())


def bbox_hit(geom: dict) -> bool:
    def walk(c):
        if c and isinstance(c[0], (int, float)):
            yield c
        else:
            for x in c:
                yield from walk(x)

    return any(W - 1 <= p[0] <= E + 1 and S - 1 <= p[1] <= N + 1 for p in walk(geom["coordinates"]))


def grid_transform(w: int, h: int):
    return from_bounds(W, S, E, N, w, h)


def burn(geoms: list[dict], w: int = GW, h: int = GH, value: int = 1) -> np.ndarray:
    if not geoms:
        return np.zeros((h, w), dtype=np.uint8)
    return rasterize([(g, value) for g in geoms], out_shape=(h, w), transform=grid_transform(w, h), fill=0, dtype="uint8", all_touched=False)


def simplify_line(points: list[tuple[float, float]], tol: float) -> list[tuple[float, float]]:
    """Douglas-Peucker."""
    if len(points) < 3:
        return points
    pts = np.asarray(points)
    keep = np.zeros(len(pts), bool)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        if b <= a + 1:
            continue
        seg = pts[b] - pts[a]
        norm = np.hypot(*seg) or 1e-12
        v = pts[a + 1 : b] - pts[a]
        d = np.abs(seg[0] * v[:, 1] - seg[1] * v[:, 0]) / norm
        i = int(np.argmax(d))
        if d[i] > tol:
            keep[a + 1 + i] = True
            stack += [(a, a + 1 + i), (a + 1 + i, b)]
    return [tuple(p) for p in pts[keep]]


def round_coords(geom, nd=4):
    if isinstance(geom, (list, tuple)):
        if geom and isinstance(geom[0], (int, float)):
            return [round(geom[0], nd), round(geom[1], nd)]
        return [round_coords(g, nd) for g in geom]
    return geom


def simplify_geom(geom: dict, tol: float) -> dict:
    def ring(r):
        s = simplify_line([tuple(p[:2]) for p in r], tol)
        return s if len(s) >= 4 else [tuple(p[:2]) for p in r]

    if geom["type"] == "Polygon":
        coords = [ring(r) for r in geom["coordinates"]]
    elif geom["type"] == "MultiPolygon":
        coords = [[ring(r) for r in poly] for poly in geom["coordinates"]]
    elif geom["type"] == "LineString":
        coords = simplify_line([tuple(p[:2]) for p in geom["coordinates"]], tol)
    elif geom["type"] == "MultiLineString":
        coords = [simplify_line([tuple(p[:2]) for p in ln], tol) for ln in geom["coordinates"]]
    else:
        coords = geom["coordinates"]
    return {"type": geom["type"], "coordinates": round_coords(coords)}


# ------------------------------------------------------------------ hydrology
D8 = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


def flow_accumulation(dem: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Priority-flood depression filling, then D8 directions and accumulation."""
    h, w = dem.shape
    filled = dem.astype(np.float64).copy()
    closed = np.zeros((h, w), bool)
    heap: list[tuple[float, int, int]] = []
    for r in range(h):
        for c in (0, w - 1):
            heapq.heappush(heap, (filled[r, c], r, c))
            closed[r, c] = True
    for c in range(1, w - 1):
        for r in (0, h - 1):
            heapq.heappush(heap, (filled[r, c], r, c))
            closed[r, c] = True
    eps = 1e-3
    while heap:
        z, r, c = heapq.heappop(heap)
        for dr, dc in D8:
            rr, cc = r + dr, c + dc
            if 0 <= rr < h and 0 <= cc < w and not closed[rr, cc]:
                closed[rr, cc] = True
                if filled[rr, cc] <= z:
                    filled[rr, cc] = z + eps
                heapq.heappush(heap, (filled[rr, cc], rr, cc))
    # D8 steepest descent
    pad = np.pad(filled, 1, constant_values=np.inf)
    best = np.zeros((h, w))
    direction = np.full((h, w), -1, np.int8)
    for k, (dr, dc) in enumerate(D8):
        nb = pad[1 + dr : 1 + dr + h, 1 + dc : 1 + dc + w]
        drop = (filled - nb) / (math.sqrt(2) if dr and dc else 1.0)
        better = drop > best
        best = np.where(better, drop, best)
        direction = np.where(better, k, direction)
    order = np.argsort(-filled, axis=None)
    acc = np.ones(h * w, np.float64)
    dir_flat = direction.ravel()
    drs = np.array([d[0] for d in D8])
    dcs = np.array([d[1] for d in D8])
    for idx in order:
        k = dir_flat[idx]
        if k < 0:
            continue
        r, c = divmod(int(idx), w)
        rr, cc = r + drs[k], c + dcs[k]
        if 0 <= rr < h and 0 <= cc < w:
            acc[rr * w + cc] += acc[idx]
    return acc.reshape(h, w), direction


def trace_streams(acc: np.ndarray, direction: np.ndarray, mask: np.ndarray, threshold: float, step: float, w0: float, n0: float):
    """Turn cells above an accumulation threshold into polylines (head to junction)."""
    h, w = acc.shape
    stream = (acc >= threshold) & mask
    visited = np.zeros_like(stream)
    # upstream stream-neighbour count to find heads
    up = np.zeros((h, w), np.int16)
    rr_all, cc_all = np.nonzero(stream)
    for r, c in zip(rr_all, cc_all):
        k = direction[r, c]
        if k < 0:
            continue
        r2, c2 = r + D8[k][0], c + D8[k][1]
        if 0 <= r2 < h and 0 <= c2 < w and stream[r2, c2]:
            up[r2, c2] += 1
    heads = [(r, c) for r, c in zip(rr_all, cc_all) if up[r, c] == 0]
    # process heads in order of accumulation reached downstream: longer rivers first is not needed
    lines = []
    for r, c in heads:
        pts = []
        accs = []
        while True:
            pts.append((w0 + (c + 0.5) * step, n0 - (r + 0.5) * step))
            accs.append(acc[r, c])
            if visited[r, c]:
                break
            visited[r, c] = True
            k = direction[r, c]
            if k < 0:
                break
            r2, c2 = r + D8[k][0], c + D8[k][1]
            if not (0 <= r2 < h and 0 <= c2 < w) or not stream[r2, c2]:
                break
            r, c = r2, c2
        if len(pts) >= 3:
            lines.append((pts, accs))
    return lines


# ------------------------------------------------------------------ main
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", type=Path, required=True)
    args = ap.parse_args()
    raw = args.raw
    OUT.mkdir(parents=True, exist_ok=True)

    cache_dem = raw / "dem_cache.npy"
    if cache_dem.exists():
        dem = np.load(cache_dem)
    else:
        log("Reading Copernicus DEM GLO-90 ...")
        dem = read_dem()
        np.save(cache_dem, dem)
    cache_crop = raw / "crop_cache.npy"
    if cache_crop.exists():
        crop = np.load(cache_crop)
    else:
        log("Reading ESA WorldCover cropland ...")
        crop = read_cropland()
        np.save(cache_crop, crop)
    log(f"DEM {dem.shape} min {dem.min():.0f} max {dem.max():.0f}")

    countries = load(raw, "ne_10m_admin_0_countries")
    kgz = next(f for f in countries["features"] if f["properties"]["ADM0_A3"] == "KGZ")
    neighbours = [
        f for f in countries["features"]
        if f["properties"]["ADM0_A3"] in {"KAZ", "UZB", "TJK", "CHN"} and bbox_hit(f["geometry"])
    ]
    provinces = [f for f in load(raw, "ne_10m_admin_1_states_provinces")["features"] if f["properties"]["adm0_a3"] == "KGZ"]
    lakes = [f for f in load(raw, "ne_10m_lakes")["features"] if f["geometry"] and bbox_hit(f["geometry"])]
    glaciers = [f for f in load(raw, "ne_10m_glaciated_areas")["features"] if f["geometry"] and bbox_hit(f["geometry"])]
    rivers_ne = [
        f for f in load(raw, "ne_10m_rivers_lake_centerlines")["features"]
        if f["geometry"] and f["properties"].get("name") in {"Naryn", "Syr  Darya"} and bbox_hit(f["geometry"])
    ]

    # ---- masks on the analysis grid
    country = burn([kgz["geometry"]]).astype(bool)
    toktogul = burn([f["geometry"] for f in lakes if f["properties"].get("name_en") == "Toktogul"]).astype(bool)
    other_lakes = burn([f["geometry"] for f in lakes if f["properties"].get("name_en") != "Toktogul"]).astype(bool)
    glacier = burn([f["geometry"] for f in glaciers]).astype(bool)

    # ---- hydrology on a half-resolution grid (0.01 deg)
    log("Flow accumulation ...")
    small = dem.reshape(GH // 2, 2, GW // 2, 2).mean(axis=(1, 3))
    acc, direction = flow_accumulation(small)
    country_small = country.reshape(GH // 2, 2, GW // 2, 2).max(axis=(1, 3))
    # buffer the country mask a little so rivers reach the border
    buf = country_small.copy()
    for _ in range(3):
        b = np.pad(buf, 1)
        buf = buf | b[:-2, 1:-1] | b[2:, 1:-1] | b[1:-1, :-2] | b[1:-1, 2:]
    cell_km2 = (0.01 * 111.32 * math.cos(math.radians(41.25))) * (0.01 * 110.57)
    threshold_cells = 120 / cell_km2  # streams draining at least ~120 km²
    # no channels drawn across lakes and reservoirs
    lakes_small = (toktogul | other_lakes).reshape(GH // 2, 2, GW // 2, 2).max(axis=(1, 3))
    lines = trace_streams(acc, direction, buf & ~lakes_small, threshold_cells, 0.01, W, N)
    streams = []
    for pts, accs in lines:
        simp = simplify_line(pts, 0.006)
        area_km2 = float(max(accs)) * cell_km2
        streams.append({"a": round(area_km2), "c": [[round(x, 3), round(y, 3)] for x, y in simp]})
    streams.sort(key=lambda s: -s["a"])
    log(f"  {len(streams)} stream segments")

    # ---- mesh heightmap (Uint16 metres, row 0 = north)
    mesh = np.array(Image.fromarray(dem).resize((MESH_W, MESH_H), Image.BILINEAR))
    mesh = np.clip(mesh, 0, 65535).astype("<u2")
    (OUT / "height.bin").write_bytes(mesh.tobytes())

    # ---- colour texture: hillshade + restrained hypsometric tint
    tex_dem = np.array(Image.fromarray(dem).resize((TEX_W, TEX_H), Image.BILINEAR)).astype(np.float32)
    dy_m = (N - S) / TEX_H * 110570
    dx_m = (E - W) / TEX_W * 111320 * math.cos(math.radians(41.25))
    gy, gx = np.gradient(tex_dem, dy_m, dx_m)
    slope = np.arctan(np.hypot(gx, gy) * 1.6)
    aspect = np.arctan2(-gx, gy)
    az, alt = math.radians(315), math.radians(42)
    shade = np.sin(alt) * np.cos(slope) + np.cos(alt) * np.sin(slope) * np.cos(az - aspect)
    shade = np.clip(shade, 0, 1)
    elev = np.clip(tex_dem / 6000.0, 0, 1)
    # dark scientific ramp: low basins graphite-blue, mid slate, high pale ice
    stops = np.array([0.0, 0.18, 0.35, 0.55, 0.75, 1.0])
    cols = np.array([
        [18, 26, 33], [27, 38, 44], [40, 52, 58], [62, 74, 82], [120, 136, 146], [214, 226, 234]
    ], np.float32)
    rgb = np.stack([np.interp(elev, stops, cols[:, i]) for i in range(3)], axis=-1)
    light = (0.35 + 0.95 * shade)[..., None]
    rgb = rgb * light
    tex_country = np.array(Image.fromarray(country.astype(np.uint8) * 255).resize((TEX_W, TEX_H), Image.BILINEAR)) / 255.0
    outside = rgb * 0.33
    rgb = rgb * tex_country[..., None] + outside * (1 - tex_country[..., None])
    Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8)).save(OUT / "terrain.jpg", quality=86)

    # ---- data texture: R country, G glacier, B cropland, A water (255 Toktogul, 140 other lakes)
    def to_tex(a: np.ndarray) -> np.ndarray:
        return np.array(Image.fromarray((a * 255).astype(np.uint8)).resize((TEX_W, TEX_H), Image.BILINEAR))

    water = np.where(toktogul, 1.0, np.where(other_lakes, 0.55, 0.0)).astype(np.float32)
    data = np.stack([to_tex(country.astype(np.float32)), to_tex(glacier.astype(np.float32)), to_tex(np.clip(crop * 1.6, 0, 1)), to_tex(water)], axis=-1)
    Image.fromarray(data, "RGBA").save(OUT / "data.png")

    # ---- vectors
    def feat(geom, props, tol):
        return {"type": "Feature", "properties": props, "geometry": simplify_geom(geom, tol)}

    region_name = {"Ysyk-Köl": "Issyk-Kul"}
    vectors = {
        "type": "FeatureCollection",
        "features": [feat(kgz["geometry"], {"kind": "country", "name": "Kyrgyzstan"}, 0.004)]
        + [feat(f["geometry"], {"kind": "neighbour", "name": f["properties"]["NAME"]}, 0.01) for f in neighbours]
        + [
            feat(p["geometry"], {"kind": "region", "name": region_name.get(p["properties"]["name"], p["properties"]["name"]), "iso": p["properties"]["iso_3166_2"]}, 0.004)
            for p in provinces
        ]
        + [feat(f["geometry"], {"kind": "lake", "name": f["properties"]["name_en"], "class": f["properties"]["featurecla"]}, 0.003) for f in lakes]
        + [feat(f["geometry"], {"kind": "river", "name": f["properties"]["name"].replace("  ", " ")}, 0.003) for f in rivers_ne],
    }
    (OUT / "vectors.json").write_text(json.dumps(vectors, separators=(",", ":")))
    (OUT / "streams.json").write_text(json.dumps({"min_area_km2": 120, "streams": streams}, separators=(",", ":")))

    # ---- peaks: DEM maximum near named summits
    def peak(name, lat, lon, rad=0.08):
        r0, c0 = int((N - lat) / STEP), int((lon - W) / STEP)
        k = int(rad / STEP)
        win = dem[max(r0 - k, 0) : r0 + k, max(c0 - k, 0) : c0 + k]
        rr, cc = np.unravel_index(np.argmax(win), win.shape)
        r, c = max(r0 - k, 0) + rr, max(c0 - k, 0) + cc
        return {"name": name, "lat": round(N - (r + 0.5) * STEP, 4), "lon": round(W + (c + 0.5) * STEP, 4), "dem_m": int(dem[r, c])}

    meta = {
        "bounds": [W, S, E, N],
        "mesh": [MESH_W, MESH_H],
        "texture": [TEX_W, TEX_H],
        "elevation_range_m": [int(dem.min()), int(dem.max())],
        "country_max_m": int(dem[country].max()),
        "peaks": [peak("Jengish Chokusu", 42.035, 80.125), peak("Lenin Peak", 39.343, 72.877)],
        "cropland_share_of_country_pct": round(float(crop[country].mean() * 100), 2),
        "glacier_share_of_country_pct": round(float(glacier[country].mean() * 100), 2),
        "attribution": [
            "Elevation: Copernicus DEM GLO-90 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018, provided under COPERNICUS by the European Union and ESA.",
            "Borders, regions, lakes, glaciers, named rivers: Natural Earth (public domain).",
            "Cropland: ESA WorldCover 2021 v200 (CC BY 4.0).",
            "Power plants: WRI Global Power Plant Database v1.3 (CC BY 4.0).",
            "Drainage network: derived from the Copernicus DEM for illustration (not surveyed river courses).",
        ],
    }
    (OUT / "meta.json").write_text(json.dumps(meta, indent=1))
    log(json.dumps({k: meta[k] for k in ("elevation_range_m", "country_max_m", "peaks", "cropland_share_of_country_pct")}))


if __name__ == "__main__":
    main()
