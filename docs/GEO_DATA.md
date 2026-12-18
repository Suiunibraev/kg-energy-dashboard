# Geographic data

The 3D terrain and map layers are preprocessed into small static files in
`frontend/public/geo/` (about 1.7 MB in total), so the browser never downloads raw datasets.

| File | Content | Source and licence |
| --- | --- | --- |
| `height.bin` | 576 × 226 Uint16 elevation grid (m), 69.0–80.5°E, 39.0–43.5°N | Copernicus DEM GLO-90 (© DLR e.V. 2010–2014 and © Airbus Defence and Space GmbH 2014–2018, provided under COPERNICUS by the EU and ESA), read from the AWS Open Data bucket and averaged to ~450 m |
| `terrain.jpg` | Hillshade with a restrained elevation tint, country highlighted | Derived from the DEM |
| `data.png` | RGBA masks: R country, G glaciers, B cropland fraction, A lakes (Toktogul = 255) | Natural Earth 1:10m (public domain); ESA WorldCover 2021 v200 class 40 (CC BY 4.0) |
| `vectors.json` | Country, neighbours, oblasts, lakes and reservoirs, the Naryn and Syr Darya | Natural Earth 1:10m (public domain), simplified |
| `streams.json` | Drainage lines with upstream area ≥ 120 km² | Derived from the DEM (priority-flood + D8 flow accumulation). Illustrative, not a surveyed river map |
| `meta.json` | Bounds, sizes, elevation range, summit positions, attribution | — |
| `data/power_plants_gppd.csv` | 8 plants in Kyrgyzstan | WRI Global Power Plant Database v1.3 (CC BY 4.0) |

## Rebuilding

```bash
mkdir -p /tmp/geo && cd /tmp/geo
B=https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson
for f in ne_10m_admin_0_countries ne_10m_admin_1_states_provinces ne_10m_rivers_lake_centerlines ne_10m_lakes ne_10m_glaciated_areas; do curl -sLO $B/$f.geojson; done
pip install rasterio pillow numpy
python tools/geo/build_geo_assets.py --raw /tmp/geo
```

The script reads the DEM and WorldCover tiles over HTTP (cloud-optimised GeoTIFF overviews), so
it downloads only what it needs. It caches the rasters as `.npy` files in the raw folder.

## Accuracy notes

- Averaging to ~450 m lowers the highest summits (the model peaks at 7,224 m; Jengish Chokusu is 7,439 m).
- Relief is exaggerated ×3.2 in the 3D view.
- Natural Earth glaciers are generalised; the snow shading above ~4,000 m is illustrative.
- The supply arcs show 2024 delivered electricity by distribution area. Their routes are not the transmission grid.
