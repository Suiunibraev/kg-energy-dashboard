# Decisions

Architecture and product decisions, newest phase last. Each entry records the problem, the
alternatives, the choice, why, its limits and trade-offs, and how to migrate away from it later.

- Entries V2-xx were made during the version 2 rebuild (PR #7, merged 2026-12-18). They are
  reconstructed from the earlier `docs/ARCHITECTURE.md`, `docs/DEPLOYMENT.md` and `docs/GEO_DATA.md`.
- Entries D-P1-xx were made for Phase 1 "My Land" on branch `feature/my-land` (2026-12-18). Phase 1
  merged as PRs #9 and #10 on 2026-12-18.
- Later sections cover Phases 2–8 and the engineering environment. All of that work has merged to `main`
  except the entries marked as belonging to an open pull request. A decision is not validation: none of
  these choices has been checked against field observations.

Decision status values: **Accepted** (in effect), **Accepted, revisit** (in effect with a known
trigger for review), **Superseded**.

---

## Version 2 decisions (earlier)

### V2-01. One shared analytical core for the API and the legacy app — Accepted

- **Problem:** v2 replaced the Streamlit interface; numbers had to stay identical.
- **Alternatives:** port the analysis into the backend; keep two copies.
- **Choice:** both `backend/` (through `backend/app/calculations/`) and `app.py` import `energy_dashboard/`.
- **Rationale:** one implementation, so API and legacy app cannot drift; parity tests in `backend/tests/test_api.py` check it.
- **Limitations:** `backend/app/core/config.py` must add the repo root to `sys.path`; the Docker image copies `energy_dashboard/` and `data/`.
- **Migration:** when the Streamlit app is retired, `energy_dashboard/` can move under `backend/`.

### V2-02. Keep the Streamlit app at the repository root — Accepted, revisit

- **Problem:** the v2 brief suggested moving the legacy app to `/legacy`.
- **Alternatives:** move it now; delete it.
- **Choice:** keep `app.py` at the root.
- **Rationale:** Streamlit Community Cloud runs `app.py` from the root; moving it would break that deployment on merge.
- **Trade-off:** two user interfaces are maintained in parallel.
- **Migration:** move or delete once the Next.js deployment is verified and the Streamlit app is retired.

### V2-03. Next.js frontend on Vercel, FastAPI on Render, same-origin rewrite — Accepted

- **Problem:** host a static-heavy frontend and a Python API without CORS complexity.
- **Choice:** Vercel project with Root Directory `frontend` and `BACKEND_URL`; Render Blueprint (`render.yaml`, free plan); Next.js rewrites `/api/v1/*` to the backend.
- **Rationale:** the browser stays same-origin; no keys or paid services needed.
- **Limitations:** Render free instances sleep (first request after idle takes about 30–60 s, per `docs/DEPLOYMENT.md`).

### V2-04. One persistent WebGL canvas that follows page slots — Accepted

- **Problem:** the 3D model should travel between pages and layouts without reloading.
- **Choice:** `components/stage/StageHost.tsx` renders one fixed canvas for the session; pages place `<StageSlot>` elements.
- **Limitations:** the host is mounted on every route, including `/my-land` (see D-P1-13 and KNOWN_ISSUES K-04).

### V2-05. Every analytical response carries a `meta` envelope — Accepted

- **Choice:** `sources, units, reporting_period, retrieved_at, method, kind, availability` on every analytical payload; the UI labels every visual (measured, modelled, reported, derived, forecast, illustrative).
- **Rationale:** the project rule that every number is sourced and labelled.

### V2-06. Geodata preprocessed offline into small static files — Accepted

- **Choice:** `tools/geo/build_geo_assets.py` converts DEM, WorldCover and Natural Earth into about 1.7 MB in `frontend/public/geo/`.
- **Rationale:** the browser never downloads raw datasets. My Land reuses `vectors.json` for oblast outlines (D-P1-01 context).

---

## Phase 5 decisions (accounts and sync, development flag)

### D-P5-01. Local-only stays the default; sync is opt-in, off, fail-closed — Accepted
- The IndexedDB repository is unchanged. Sync needs a server flag, a database, an OIDC issuer and a browser flag; any missing piece gives `sync_unavailable` and the UI says so.

### D-P5-02. Standards-based identity (OIDC JWT + JWKS), no passwords in DALA — Accepted
- Tokens verified for signature (RS256/ES256 only; `none` refused), issuer, audience, expiry (30 s leeway) and subject. Test identities only via an inline JWKS that is refused unless `DALA_ENV` is development/test (unset counts as production).

### D-P5-03. Isolation in the database, not only in the API — Accepted
- Row-level security with a non-owner role, composite owner foreign keys, column-level update revokes; tested with direct SQL as the application role.

### D-P5-04. Copy, not move; backup first; undo by receipt — Accepted
- The device copy is never modified. A GeoJSON backup must be downloaded before copying; the receipt lists created ids so "undo" deletes exactly those. Notes are excluded unless ticked; analysis data is never included.

### D-P5-05. Undo removes only unchanged records of this copy; partial undo is reported — Accepted (2026-12-19)
- A record whose `updatedAt` differs from the copied one is kept, and a farm that still has other fields is kept; both are listed to the user. Chosen over refusing the whole undo (old 409), so an undo can always finish and be repeated safely.

## Phase 1 decisions (My Land)

### D-P1-01. Satellite basemap: EOX Sentinel-2 cloudless 2025, with an optional keyed high-resolution hook — Accepted, revisit

- **Problem:** farmers find and trace their fields by eye on imagery. Phase 1 must ship without accounts, keys or billing, and drawing on top of the imagery must be allowed.
- **Alternatives considered:**
  - **Esri World Imagery** through an ArcGIS Location Platform API key. Sub-metre imagery in many places and a free allowance of about 2 million basemap tiles per month (figure from the geospatial engineer's review of Esri's offer; re-check current terms). Needs an Esri account, a key in the client, and acceptance of Esri terms.
  - **Mapbox Satellite / MapTiler Satellite.** Good resolution, free tiers, but keys and accounts; MapTiler also requires its logo.
  - **Google Maps satellite.** Direct tile access is not permitted; the Map Tiles API needs a key and session tokens and its terms restrict overlays and derived data. Rejected.
  - **EOX Sentinel-2 cloudless.** Keyless, CORS-open, and the same Sentinel-2 source planned for Phase 2 analysis.
- **Choice:** EOX Sentinel-2 cloudless 2025 as the default "Satellite" basemap. `basemaps.ts` reads `NEXT_PUBLIC_LAND_HIRES_TILES` and `NEXT_PUBLIC_LAND_HIRES_ATTRIBUTION` (optional `NEXT_PUBLIC_LAND_HIRES_MAXZOOM`); when both are set at build time, that XYZ provider replaces EOX. Nothing keyed ships.
- **Rationale:** no key, no account, no cost; what users trace matches what Phase 2 would analyse.
- **Limitations:** about 10 m resolution (fields under about 1 ha are hard to see; upsampled above zoom 14); a yearly mosaic, not current imagery; **licence CC BY-NC-SA 4.0 is non-commercial only**.
- **Trade-offs:** zero cost and zero setup against resolution and commercial freedom.
- **Migration:** set the `NEXT_PUBLIC_LAND_HIRES_*` variables in Vercel and rebuild (no code change), after accepting the provider's terms. A key in a `NEXT_PUBLIC_` variable is visible to every browser, so use the provider's referrer restrictions. **Revisit before any commercial use** (owner decision, HANDOFF §N).

### D-P1-02. Standard map: OpenFreeMap "liberty" — Accepted

- **Problem:** a street/terrain map is needed for orientation (villages, roads) next to imagery.
- **Alternatives:** MapTiler/Mapbox/Stadia vector styles (keys); self-hosted OpenMapTiles (infrastructure).
- **Choice:** OpenFreeMap liberty style, keyless.
- **Rationale:** no key, no published rate limit, OSM data with proper attribution.
- **Limitations:** a free community service without an SLA; field labels depend on its glyph endpoint.
- **Migration:** any MapLibre style URL can replace it in `OPENFREEMAP_LIBERTY` (`basemaps.ts`).

### D-P1-03. One owned MapLibre style with swappable basemap groups — Accepted

- **Problem:** `map.setStyle()` removes Terra Draw's layers and loses in-progress drawings.
- **Alternatives:** `setStyle` with `transformStyle` carry-over; two map instances.
- **Choice:** the map keeps one style it owns. Basemaps are groups of sources/layers switched by `visibility`; the liberty style is fetched once and merged in with `std-` prefixed ids below an anchor layer.
- **Rationale:** drafts, edits and fields survive basemap switches unchanged (tested); later switches need no network request.
- **Trade-offs:** merging a third-party style is more code than `setStyle`; the merge depends on liberty's structure (sprite, glyphs).
- **Migration:** a new basemap is a new registry entry in `basemaps.ts`.

### D-P1-04. Terra Draw for drawing and editing — Accepted

- **Problem:** polygon drawing and vertex editing on MapLibre 6, on mouse and touch.
- **Alternatives:** `@mapbox/mapbox-gl-draw` (built for Mapbox GL JS; used with MapLibre through compatibility workarounds); a custom drawing layer.
- **Choice:** `terra-draw` 1.41.0 with `terra-draw-maplibre-gl-adapter` 1.5.0.
- **Rationale:** an adapter made for MapLibre; built-in polygon and select modes, validation hooks (`ValidateNotSelfIntersecting`), mode-level undo/redo, and pointer/touch handling with configurable handle sizes.
- **Limitations:** Terra Draw's session-level undo deselects on replay, so editing undo/redo is a snapshot stack in `LandMapController`; the drawing-time crossing check can refuse a point in some concave shapes (KNOWN_ISSUES K-09).

### D-P1-05. Geodesic area on the WGS 84 ellipsoid with GeographicLib — Accepted

- **Problem:** field area must be correct to well below the uncertainty of the drawn boundary.
- **Alternatives:** Turf `@turf/area` (sphere of radius 6 371 008.8 m); planar area in a projected CRS (UTM zone or Web Mercator); planar shoelace on raw degrees (meaningless).
- **Choice:** `geographiclib-geodesic` 2.2.0, `Geodesic.WGS84.Polygon(false)`, absolute value of the signed area; perimeter as the sum of geodesic distances.
- **Rationale:** Karney's algorithm is accurate to machine precision on the ellipsoid; Turf differs by −0.17 % at 42.8° N (measured), which is 0.19 ha on a 113 ha field; Web Mercator areas are wrong by a factor of about 1.8 at Kyrgyz latitudes; UTM needs zone handling.
- **Limitations:** area is on the ellipsoid, not the sloping ground surface (a 10° slope adds about 1.5 %).
- **Migration:** PostGIS `ST_Area(geography)` (PROPOSED for Phase 5) uses the same algorithm; compare against the same fixtures.

### D-P1-06. Centroid in an ellipsoidal Lambert azimuthal equal-area projection — Accepted

- **Problem:** a centroid on a curved surface is not uniquely defined; it is used for the details panel and label placement.
- **Alternatives:** arithmetic mean of vertices (biased by vertex density); centroid in lon/lat degrees (distorted); spherical LAEA (not exactly equal-area on the ellipsoid).
- **Choice:** area-weighted planar centroid in an ellipsoidal LAEA centred on the bounding-box centre (Snyder 1987), projected back.
- **Rationale:** equal-area, so each part of the field keeps its true weight; matches PROJ to 5e-9° (review).
- **Limitations:** the centroid of a concave field can lie outside it (map labels then use the middle of the widest chord).

### D-P1-07. Own self-intersection test instead of `@turf/kinks` — Accepted

- **Problem:** invalid (crossing) boundaries must be rejected before saving.
- **Alternatives:** `@turf/kinks`.
- **Choice:** `hasSelfIntersection` in `geometry.ts`: proper crossings, a vertex touching a non-adjacent edge, collinear overlaps and fold-back spikes; sweep over edges sorted by minimum longitude.
- **Rationale:** `@turf/kinks` returns "no intersection" for collinear overlaps (zero denominator) and skips adjacent edges, so it misses spikes. The dependency was removed.
- **Limitations:** O(n²) worst case; capped by `MAX_FIELD_VERTICES = 5000` (validation of a 5,000-point circle took 14 ms). It runs on raw lon/lat, which is valid at field scale; antimeridian-crossing rings are rejected.

### D-P1-08. Browser-local IndexedDB behind a `LandRepository` interface — Accepted, revisit at Phase 5

- **Problem:** fields must persist across visits, but there are no accounts, and farm boundaries are personal data.
- **Alternatives:** PostgreSQL/PostGIS behind the FastAPI backend now; `localStorage`; files only (export/import).
- **Choice:** IndexedDB database `dala-my-land` (via `idb` 8.0.4) behind `LandRepository`; in-memory fallback when IndexedDB is unavailable.
- **Rationale:** privacy (boundaries never leave the device), no infrastructure, no authentication needed, works offline once loaded; `localStorage` is synchronous and small.
- **Limitations:** data is per browser and device, with no sync or backup except GeoJSON export; browsers can evict it (Safari after 7 days without a visit); `requestPersistentStorage()` reduces but does not remove that risk.
- **Trade-offs:** no infrastructure and strong privacy against durability and multi-device use.
- **Migration:** implement `createHttpRepository()` against the PROPOSED PostGIS schema and REST routes (`docs/ARCHITECTURE.md` §8, `docs/API_REFERENCE.md` §6.2); client-generated UUIDs make a one-time upload idempotent.

### D-P1-09. GeoJSON (RFC 7946) as the interchange format — Accepted

- **Choice:** export a FeatureCollection `dala.fields.v1` (lon/lat WGS 84, no `crs` member, CCW exteriors, derived `area_ha`/`perimeter_m` flagged in a foreign member); import FeatureCollection, Feature, Polygon, MultiPolygon (split) and GeometryCollection, up to 5 MB and 500 features.
- **Alternatives:** Shapefile, KML, GeoPackage (heavier parsers; possible later).
- **Rationale:** readable by QGIS and most GIS tools, no dependency needed, matches the internal model.
- **Limitations:** other CRSs are rejected with an explanation (no reprojection); holes are rejected.

### D-P1-10. Place search: Nominatim on submit, coordinates parsed locally — Accepted, revisit at scale

- **Choice:** `searchPlaces` calls Nominatim only when the user submits, at most 1 request/s per browser, cached and abortable, limited to Kyrgyzstan; anything that parses as a coordinate (`lib/land/coords.ts`, the single parser) is handled locally with no request.
- **Alternatives:** commercial geocoders (keys); Photon; autocomplete (forbidden by the Nominatim usage policy).
- **Rationale:** keyless and policy-compliant per user.
- **Limitations:** the OSMF limit applies to the whole application; at scale a caching proxy or a self-hosted/commercial geocoder is needed (KNOWN_ISSUES K-06).

### D-P1-11. No satellite analysis in Phase 1; interfaces only — Accepted

- **Choice:** `types.ts` defines `SatelliteObservation`, `VegetationIndex`, `ObservationQuality` and `FieldAnalysisService`; nothing implements them. The UI says vegetation analysis is "not available yet" and shows no values.
- **Rationale:** the project rule against invented or unverified numbers; analysis needs a provider decision and backend compute (Phase 2).

### D-P1-12. `/my-land` as a separate full-screen workspace — Accepted

- **Alternatives:** embed the map in the Water page; a modal.
- **Choice:** its own route with a full-screen map, side panels on desktop and a bottom sheet on mobile; the Water page links to it ("Analyze a field"); the main nav has a "My Land" item.
- **Rationale:** drawing needs the whole screen, especially on phones; it keeps MapLibre out of other routes' bundles.
- **Note:** the review suggested the button label "Map your field" would describe Phase 1 more accurately than "Analyze a field" (not changed).

### D-P1-13. Leave `StageHost` untouched — Accepted, revisit

- **Choice:** the global 3D stage keeps running on `/my-land`.
- **Rationale:** changing the pre-existing architecture was outside Phase 1 scope and risked regressions on every other page.
- **Trade-off:** a second WebGL context, three.js download and a rAF loop on `/my-land` (KNOWN_ISSUES K-04).
- **Migration:** mount the 3D `Scene` only after a slot has existed, or skip `StageHost` on `/my-land`.

### D-STAGE-01. Create the 3D scene only while a page has a stage slot (2026-12-20) — Accepted, supersedes D-P1-13

- **Problem:** the stage host mounted the full 3D scene on every page and animated it while invisible (KNOWN_ISSUES T-05, K-04), which costs CPU and battery on My Land.
- **Choice:** `StageHost` renders nothing inside its layer until a `<StageSlot>` exists, and removes the scene 600 ms after the last slot goes (the fade takes 500 ms; the margin lets a slot that is replaced by the next page keep the same scene). Its own frame loop runs only while a slot exists. The owner approved the fix on 2026-12-20.
- **Rejected:** skipping `StageHost` on `/my-land` only (Methodology has the same problem and any future page would too); keeping the scene mounted with its loop paused (it would still download three.js and hold a second WebGL context next to MapLibre's).
- **Trade-off:** coming back to a page with a slot after more than 600 ms on a page without one rebuilds the scene (three.js stays cached; the terrain data is cached by `lib/geo.ts`; the textures come from the browser cache). The rebuilt scene's camera is expected to start from its preset rather than where the visitor left it (not separately tested).
- **Consequence:** the scene must be safe to unmount, so its HTML labels are given an element the scene owns (`labelLayer` in `scene/runtime.ts`).

### D-P1-14. Vitest for unit tests and a Playwright script for end-to-end checks — Accepted

- **Choice:** `vitest` 4.1.12 (`frontend/vitest.config.mts`, Node environment, `fake-indexeddb` for storage); a plain Node ESM Playwright script `frontend/e2e/my-land.e2e.mjs` that stubs external providers.
- **Rationale:** fast, ESM-native tests for pure modules; the e2e script runs against a production build without network access.
- **Limitations:** vitest 4 was installed with `--legacy-peer-deps`, and `npm install` without the lockfile crashes npm 10 (KNOWN_ISSUES K-12); CI does not run vitest or the e2e script yet; the e2e script depends on a Playwright install outside `package.json`.

### D-P1-15. MapLibre worker URL via `new URL(..., import.meta.url)` — Accepted

- **Problem:** MapLibre 6 is ESM-only and loads its worker relative to its own module, which fails under Turbopack ("Worker failed to load").
- **Choice:** `setWorkerUrl(new URL("maplibre-gl/dist/maplibre-gl-worker.mjs", import.meta.url).href)` at the top of `LandMap.tsx`.
- **Rationale:** Turbopack treats it as an asset reference and emits a same-origin, self-contained worker file (verified in the production build by the reviewer).
- **Limitations:** if an `assetPrefix` or CDN on another origin is added, module-worker CORS must be rechecked.

### D-P1-16. Branch name `feature/my-land` — Accepted

- **Choice:** the owner asked for branch names without "claude"; the Phase 1 branch is `feature/my-land`.

### D-P1-17. Compensating rollback instead of one IndexedDB transaction for multi-step writes — Accepted, revisit

- **Problem (review finding 4):** saving a field with a new farm, and importing many fields, are several writes; a failure part-way left orphans and caused duplicates on retry.
- **Alternatives:** a repository method that writes a farm and its fields in one `readwrite` transaction.
- **Choice:** the workspace deletes what it already wrote when a later step fails (a new farm, or the fields created by this import).
- **Rationale:** no change to the `LandRepository` contract late in the phase.
- **Limitations:** not atomic: a crash between the write and the rollback can still leave an orphan; each imported field triggers a list reload.
- **Migration:** add `createFields(farm, drafts[])` to `LandRepository` with a single transaction (and one reload).

### D-P1-18. Limit boundary complexity to 5,000 vertices and imports to 5 MB / 500 features — Accepted

- **Problem (review finding 6):** a valid 20,002-vertex polygon took 29.7 s to validate on the main thread; the file was read before the size check.
- **Choice:** `MAX_FIELD_VERTICES = 5000` (`too_large`), `IMPORT_MAX_BYTES` = 5 MB checked on `file.size` before reading, `IMPORT_MAX_FEATURES = 500`.
- **Rationale:** real field outlines have tens to a few thousand corners.
- **Migration:** move import parsing to a Web Worker if larger files are needed.

### D-P1-19. Commit related writes together and keep imports additive

Supersedes D-P1-17 on `fix/my-land-safe-imports`. A failed refresh after moving a field could trigger deletion of the destination farm and its field. IndexedDB now writes both stores in one transaction. The memory fallback prepares all records before changing either collection. The UI can retry a failed read separately.

Import checks the latest saved fields inside the write transaction. A matching local field ID from a recognised DALA backup or an identical ring, regardless of start corner or direction, skips the incoming field. Existing details win. Partial overlap and approximate boundaries are outside this rule. Foreign IDs serve as hints and are never assigned as storage keys. A boundary changed after a cross-device restore may import again if the original ID no longer matches.

The default preserves distinct source farms. It first matches local IDs, then unambiguous names and otherwise creates new farms. An explicit destination can combine groups. This approach reads all saved boundaries per batch, which is a tradeoff for small browser-local collections. No schema change or automatic cleanup of existing duplicates is involved.


## River-flow decision (2026-12-22)

### D-HY-01. Modelled river flow is shown as numbers, without dry or wet labels — Accepted (2026-12-22)
- **Problem:** the ±20 % rule applied to GloFAS put 8 of 29 seasons in a different class than the same rule applied to
  official inflow (KNOWN_ISSUES HY-01). Calling every season "near normal" would have missed 6.
- **Decision:** show the modelled values and their difference from the model's own average, with a sentence that they
  can differ from official inflow. No class, no alarm colour, no count of seasons. The owner told the project to go
  ahead with this recommendation.
- **Not chosen:** rescaling the model (still 6 wrong; a correction fitted to a step in 2019 gives 3, but its date came
  from the same data), and showing official inflow instead, which needs its reuse terms checked first.

## Mathematics decisions (2026-12-20, PR #27)

### D-MATH-01. Follow FAO-56 as printed, with the ASCE-EWRI lower limit on Rs/Rso — Accepted (2026-12-20)
- **Problem:** FAO-56 prints rounded constants (4098, 5.26, 0.665e-3, 900, 0.34) and limits Rs/Rso only above; below 0.26 eq. 39 gives a negative net longwave loss.
- **Alternatives:** unrounded physical constants; FAO-56 exactly as printed including the missing lower limit; ASCE-EWRI (2005) standardized form.
- **Choice:** FAO-56 as printed (so DALA's ET₀ is the standard's ET₀ and comparable with Open-Meteo's and others'), plus the ASCE-EWRI limit 0.3 ≤ Rs/Rso, which keeps the empirical cloud factor inside the range it was fitted for.
- **Limits:** results on heavily overcast days differ from a strict FAO-56 implementation by up to a few tenths of a mm/day; flagged per day.
- **Migration:** a change of constants needs a new engine version and a note in MATHEMATICS §19.

### D-MATH-02. Model upgrades wait for evidence that they help — Accepted (2026-12-20)
- **Problem:** the owner asked for more complex mathematics; the project rule is complexity only for a measurable benefit.
- **Choice:** the six simplifications in MATHEMATICS §19.3 are PROPOSED with their computed size. M1-P1 (K_c,ini from the wetting interval) and M1-P2 (uncertainty ranges in the response) come first, once pilot soil-moisture readings exist to show a reduction in error or a calibrated range.
- **Why:** none of the upgrades can be shown to improve accuracy without field observations; adding them now would add untestable parameters.

## Phases 2–4 decisions (field analysis, 2026-12-18)

### D-FA-01. Sentinel-2 source: Element 84 Earth Search `sentinel-2-c1-l2a`, read on the backend — Accepted
- **Alternatives:** Copernicus Data Space (account, quotas), Microsoft Planetary Computer (SAS tokens), Sentinel Hub (paid), browser-side COG reads (CORS, exposes nothing but costs phone data and CPU).
- **Choice:** Earth Search STAC search, S3 inventory listing as fallback, windowed HTTP range reads of public COGs with rasterio on the FastAPI backend. No account, no key, no cost.
- **Limitations:** archive gaps in Collection 1 (KNOWN_ISSUES FA-05); free public service without an SLA.

### D-FA-02. Separate NDVI and NDMI results at native resolution — Accepted
- NDVI at 10 m, NDMI at 20 m, each with its own status, reasons and statistics; nothing resampled except the SCL mask to 10 m (2×2 replication). A 20 m mask replicated to 10 m adds no evidence, so pixel-count gates count native pixels.

### D-FA-03. Blocking quality gates with reason codes — Accepted
- Values are withheld, not shown with a warning, when coverage, pixel support, interior share or registration sensitivity fail (MATHEMATICS §15.3). Small fields under about 0.25 ha will usually be refused; this is preferred to a misleading number.

### D-FA-04. Explicit consent per analysis; only geometry, dates and agronomic inputs leave — Accepted
- Saving, opening and editing stay local (Phase 1 promise kept). Analysis sends one field's boundary to DALA; DALA forwards only a ~1 km rounded box/point to providers. Names, notes, farm and ids are never sent (API forbids extra fields). Results are stored only in the browser.

### D-FA-05. FAO-56 single crop coefficient, daily balance, no single answer when soil water is unknown — Accepted
- Dual Kc and AquaCrop-style models were considered; rejected for now because inputs (soil evaporation layer, canopy cover) are not available per field. When today's soil water is unknown the planner shows three named scenarios and no prescription.

### D-FA-06. Weather from Open-Meteo, baseline from ERA5 via Open-Meteo archive — Accepted, revisit for commercial use
- Free, keyless, daily variables needed for Penman–Monteith. DALA recomputes ET₀ and shows both. Non-commercial terms (FA-03).

### D-FA-07. Soil prior from ISRIC SoilGrids with manual override — Accepted
- Only free gridded retention data covering Kyrgyzstan found; 33 kPa default, 10 kPa shown. Manual values recommended whenever a texture test exists.

### D-FA-09. Time convention v2 for the water balance — Accepted (audit 2)
- **Problem:** v1 mixed "end of yesterday" and "now", let future rows change past states through the Kc climate mean, and silently bridged weather gaps.
- **Choice:** Bishkek local days; current depletion = start of today; today is a partial projected day; projection = today + 7 future days; the initial observation describes the start of its date and may not be after today; history start..yesterday must be complete (`incomplete_history` otherwise, no current state); projection gaps give `partial_projection` and no single amount; Kc climate means are trailing (≤ 30 days).
- **Alternatives:** fill gaps with climatology (rejected: invents states); treat today as observed (rejected: tonight's estimate is not a morning measurement).

### D-FA-10. Refuse instead of clamp or repair — Accepted (audit 2)
- Areas > 500 ha, overlapping or gapped soil layers, theta below WP, schedules outside the horizon, reserved names, contradictory rain readings and rain-fed fields with irrigation are refused with a code and a plain message. Same-date irrigation entries are summed (two applications); rain readings are replacements, so two different values for one day are refused.

### D-FA-11. Constrained scheduler is experimental and off — Accepted (audit 2)
- Exact on a 5 mm grid (Pareto DP, brute-force verified) with a terminal requirement. Off unless the server sets `DALA_EXPERIMENTAL_OPTIMIZER=1` and the request asks. Not shown to growers because it trusts forecast rain (FA-15). Never called "optimal" without "on the grid".

### D-FA-12. Pump hours are checked per calendar date, sharing the day with recorded water — Accepted (2026-12-19)
- Recorded water on a date is assumed to come from the same supply (stated in `deliveryAssumptions`). The per-event cap applies to the new event alone. A date whose recorded water already exceeds 24 h gets no additional water; the recorded water itself is history and is not flagged. Hours over several days may exceed 24 in total. Shown capacities round down.

### D-FA-20. Farmers see a range for the watering date and amount, or "cannot tell yet" — Accepted (owner, 2026-12-22)
- **Choice:** the owner chose ranges over a single date. The page gives the middle 80 % of repeated calculations in plain words with the planner's own value as "best estimate", and no percentage, because the ranges are not calibrated. When every projected day is possible it says it cannot tell yet, names the paired moisture reading that helps, and folds the single-estimate table away.
- **Design:** an optional, separately versioned block, so either side can be released or rolled back alone; computed on the server from the same request; engine and `PLAN_SCHEMA` unchanged. The spread is centred on SoilGrids' mean, the value DALA already uses, not its median.
- **Tradeoff:** "cannot tell yet" will be common, for example when the last full watering was weeks ago. Several input ranges are judgements (marked J in MATHEMATICS §15.13). A known wet bias of the rain is stated, not corrected, because correcting it would have to change the planner as well. Revisit when pilot readings show how often the real date falls inside.

### D-FA-13. Events outside the modelled days are reported, never simulated — Accepted (2026-12-19)
- Chosen over rejecting the request: the grower still sees the rest of the comparison, and each excluded event with its reason. The season is never extended to include an event.

### D-FA-14. A version mismatch is refused, not adapted — Accepted (2026-12-19)
- The v2 page does not render `dala.waterbalance.v1`: v1 lacks the per-day pump limit and the excluded-event report, so an adapter would show advice the review found unsafe. A mismatch shows its own message and the other sections still work. Backend first is the preferred rollout; either order is safe.

### D-FA-15. Look back with the cloud mask only, and count what was checked — Accepted (2026-12-22)
- Chosen over analysing every pass (five reads each, up to about 30 passes) and over a longer first list for everyone: the usual case, a clear recent pass, costs nothing more. The limits are 24 older passes, 4 further analyses and 45 s, in batches of four that stop at the first usable image or when the provider stops answering. A claim about "all" passes is made only when all were judged; otherwise the answer gives the counts. Tile-wide cloud cover from the catalogue is not used to skip passes, because a small field can be clear under a cloudy tile.

### D-FA-08. Fixture backend for browser tests — Accepted
- `scripts/fieldanalysis/fixture_backend.py` runs the real API with providers replaced by recorded responses and synthetic scenes, so the UI is tested offline and deterministically; the browser clock is frozen at 2025-08-16 to match the recorded weather.

### D-FA-16. Winter wheat stages come from temperature, experimental and off — Proposed (2026-12-22)
- **Choice:** WOFOST-type development stage with the published responses of Rezaei et al. 2018, three parameter sets for the published range, and FAO-56 Kc, p and roots driven by that stage (MATHEMATICS §15.7a). Server flag `DALA_EXPERIMENTAL_WINTER_WHEAT=1` plus `winterWheat` in the request; never a single prescription.
- **Alternatives:** the fixed Table 11 calendar (FAO-56 itself says it changes with winter length); APSIM's stage model (its cultivar sums could not be read from the available document); CropSyst values for Kyrgyz varieties (Sommer et al. 2013; table not reliably readable, other equations).
- **The balance does not cross the winter:** a snow and frozen-soil model would add parameters with no local evidence. A new observation in spring is simpler and safer. A six-day cold run that begins before DVS 0.5 returns the crop to its winter rest (stricter than the source, so a mild spell in Osh cannot start the balance too early); a later one does not. The limit 0.5 is a judgement without a source; in Naryn it falls at the end of May, so a cold week in early May there still asks the grower for a new observation. A six-day cold run from 1 August of the harvest year ends an unripe crop (`did_not_ripen`), also a judgement.
- **Engine version unchanged:** 300 seeded requests for the three existing crops give the same results as `main`, so saved results stay valid. Change it if the feature is ever offered on the page and its numbers change.

## Phase 8 decisions (pilot capture, 2026-12-18)

### D-P8-01 Append-only records with corrections — Accepted
Problem: field records get mistyped, repeated and remembered late. Alternatives: editable rows; append-only
log. Choice: append-only JSONL; a `Correction` points at the original; identical repeats are ignored and
conflicting repeats refused. Why: an evaluation must be able to show what was known when. Trade-off: the
file only grows; deletion for withdrawal is the one rewrite (atomic, logged). Migration: load the JSONL into
a database table with the same columns.

### D-P8-02 Contacts in a separate file — Accepted
Names and phones never enter records or exports; a 0600 contacts file in a different folder maps them to
ids. Deleting a participant removes both. Trade-off: two files to back up.

### D-P8-03 Location minimised to 0.01°, no boundary — Accepted, revisit
Enough for weather and soil lookups (both ~1 km or coarser), not enough to outline the plot. Revisit for
anonymised reuse (P8-04).

### D-P8-04 Predictions frozen before outcomes — Accepted
A snapshot stores the request hash, engine version, issue time and daily predicted depletion. Snapshots
stored late with outcomes already present are refused. Why: otherwise Phase 7 would score hindcasts as
forecasts.

### D-P8-05 No machine-translated consent — Accepted
The English consent is the master draft. Kyrgyz and Russian versions need a native speaker; until then the
form is used only with an in-person translator.

### D-P8-06 Irrigation depth must be labelled gross or net — Accepted
Found in the self-review math pass. Flow × time and meters give gross water; DALA's balance uses net. The
record requires `depth_basis`; conversion to net needs a measured or assumed efficiency, recorded with the
comparison, never silently applied at capture.

### D-P8-09 A core reading stores its weighings, and the value must follow from them — Proposed (2026-12-22)
Problem: a core has no sensor and no calibration, and mass-based moisture is easily mistaken for volumetric.
Alternatives: a new `calibration.method` "core" (hides the inputs, nothing to check); a separate record kind (every
reader of soil moisture would need to know it). Choice: an optional `core` object on a soil-moisture observation,
instead of a calibration; the record is refused when the value does not follow from the weighings. Trade-off: a wrong
weight means retracting and re-entering. Migration: additive to `dala.pilot.v1`; older records load unchanged, but an
older copy of the tools refuses a store that contains the new fields.

### D-P8-10 The web page saves a forecast file; nothing is sent — Proposed (2026-12-22)
Problem: `pilot.py snapshot` needs the exact request and response, which only the page has. Alternatives: rebuild the
request later (would not be what was forecast); post it to a server (sends more than needed and needs a store).
Choice: a download on the device. The file's issue time is used, because that is when the forecast was made, and it must
be frozen within 24 hours (a judgement: long enough to carry a file from the field to a laptop the same day). `frozen_at` keeps the time of freezing. Trade-off: the file can be edited and the phone's
clock can be wrong; both are only partly caught.

### D-P8-11 A wrongly stored forecast is retracted, not deleted — Proposed (2026-12-22)
Problem: a file frozen under the wrong field was scored and could not be taken back. Alternatives: allow retraction only
before a later reading exists (a mistake found later would stay in the scores); delete the snapshot (loses the history).
Choice: retraction at any time with a reason, the snapshot kept, and the count reported, with those made after a later
reading separate. One late retraction makes every comparison descriptive only, because dropping known misses improves the
score. This is strict: an honest mistake found late also costs the evidence status. A second score that includes the
retracted forecasts could show whether it mattered; it is not built. Trade-off: someone could still drop a bad forecast; the reports show that it happened, not why, and a
reading that was never entered cannot be counted. An older `pilot.py` refuses a store that holds a retraction, so update
every computer that reads the store first.

## Documentation decisions (2026-12-20)

Placed here, away from the end of the file, to keep clear of the entries another open pull request adds there.

### D-DOC-01. Reference documents are edited in place; records are append-only — Accepted (2026-12-20)
- **Problem:** every document was treated as append-only, so the ones a newcomer reads first (README, project context, architecture, API reference, roadmap, status) still described Phase 1 on a branch after Phases 2–8 had merged, and the API reference said the service was GET-only with no field-analysis endpoints. **Alternatives:** keep appending dated notes everywhere (the current state stays buried); rewrite everything, including the logs (loses the history reviews depend on). **Choice:** two kinds, listed in `docs/README.md`. Reference documents describe today's code and are corrected in place, with a dated "updated" line. Records (`HANDOFF` below its "Current state" section, `REVIEW_HANDOFF`, `CHANGELOG`, `DECISIONS`, dated sections of `TESTING` and `KNOWN_ISSUES`, `reports/`) keep earlier entries as written and are corrected by a new entry.
- **Limit:** a reference document is only as current as its last check; the "updated" line says which commit that was. **Trade-off:** a reference document no longer shows its own history, which stays in git. **Revisit:** if the status tables drift again, generate them from one source file.

## Phase 7 decisions (evaluation, 2026-12-18)

### D-P7-01 Score depletion, not a learned model — Accepted
The brief allows no farmer-facing ML and there is no ground truth. The pipeline scores the existing
FAO-56 forecast against simple baselines first; a learned correction is only considered after real
baselines exist.

### D-P7-02 Fractional depletion × TAW as the target — Accepted, revisit
Uses the snapshot's own soil values so the comparison tests dynamics, not the soil prior. Revisit when
multi-depth profiles or site-measured FC/WP exist.

### D-P7-03 Purge, don't reassign, straddling pairs; seal the final period — Accepted
Prevents test outcomes leaking into training; the open-once seal prevents tuning on the final period.

### D-P7-04 Forecasts and hindcasts never pooled — Accepted
A replay knows the outcome period's weather; it is labelled HINDCAST and reported separately.

### D-P7-05 Evidence status comes from matched real pairs only — Accepted (2026-12-19)
Synthetic and real records are never evaluated together. A report is evidence ready only with matched,
calibrated real pairs from ≥ 2 fields, ≥ 30 test pairs and ≥ 5 issue dates. The data label is always first;
a custom label can only be appended. Training and scoring use the version of each outcome known at the time.

### D-P7-06 The comparison verdict comes from compared rows; three verdicts stay separate — Accepted (2026-12-19)
Input eligibility (audit), split adequacy (compared rows and training size) and metric availability (n ≥ 10)
are reported separately. "Scored" and an evidence label need an eligible comparison, not just an eligible
input. Thresholds were not loosened and no baseline is substituted when persistence is missing.

### D-P7-07 Readings taken after post-issue irrigation are excluded, not rescored — Proposed (2026-12-20)
The frozen forecast is the no-additional-irrigation branch, so a reading after the grower irrigated measured a
different scenario and would have been scored as a large DALA error (KNOWN_ISSUES P7-11, found while planning
the pilot). Alternatives: (a) exclude such pairs (chosen: smallest change, no new model run, same pairs for every
model); (b) replay the water balance with the recorded irrigation (better use of data, but it is a hindcast
with information unknown at issue time and must be labelled and reported apart); (c) freeze a forecast that
includes the grower's planned irrigation (needs a plan the grower does not usually have). Cost: fewer pairs on
often-irrigated fields, and the dry-down pairs kept are those where the model's drying rate is tested, not its
response to water. Revisit with (b) after the pilot if too few pairs remain.

### D-P7-08 What a frozen forecast knew is read from its own request — Proposed (2026-12-20)
The store says when a record was written; the request says what the model was actually given. Where the request
carries `irrigationLog`, that decides, by local date and by depth: the store's net depth on a logged date (gross
records times the request's `efficiency`) must be within max(5 mm, 20 % of the logged value), or the pair is
skipped; a gross record with no efficiency cannot be checked and is skipped. A request without `irrigationLog`
is treated as unknown and readings after recorded water are skipped; store availability is no longer used
(revised after the fresh-thread review of #31; the first version compared dates only and fell back to store
times). A depth change after issue beyond max(5 mm, 20 %) also skips the pair: 5 mm is about one day of crop
water use in mid-season and 20 % covers ordinary gauge and timing error; both are judgements to revisit with
pilot data. Alternative not taken: treat a missing log as an empty one, as the API does; rejected because a
hand-built snapshot request may simply have left it out.

### D-PROC-01 Stacked PRs are planned for sequential merging — Accepted (2026-12-19)
PRs #13, #14 and #15 were siblings off #12 and each appended to the same docs, so every merge made the others
conflict. From now on: one consolidated PR for related phases, or a linear chain; the remaining merge order is
simulated locally and tested as a whole before anything is called merge-ready. Conventions: `CLAUDE.md`.

### D-P8-07 Corrections are versions with an availability time — Accepted (2026-12-19)
Any view of the past (baselines, training data) is rebuilt from what was recorded by then. A correction is
available from `corrected_at`, which must be its recording time; backdating is refused. Withdrawal is its own
record; deleting data is a separate, explicit step.

## Performance decisions (2026-12-22)

### D-PERF-01. Two allocator pools, set in the image — Accepted
- **Problem:** glibc gives threads separate memory pools, up to 8 per core, which is more than this service needs.
- **Alternatives:** restart the process on a schedule (interrupts analyses); another allocator such as jemalloc (one more
  library in the image); one long-lived thread pool (a larger change to the service, and other libraries start threads too).
- **Choice:** `ENV MALLOC_ARENA_MAX=2` in `backend/Dockerfile`, so it travels with the code and not with a hosting setting.
- **Trade-off:** threads share pools and may wait for each other. The same local workload took about 4% longer (one run each).

### D-PERF-02. Shapes only for outline pixels — Accepted, replaced by D-PERF-04
- **Problem:** the exact overlap of every pixel with the field was computed as a shape, ten or more times per scene.
- **Choice:** a pixel the outline does not cross is wholly inside or outside, which its centre decides; only the others are
  intersected. The areas stay exact, so results and `ENGINE_VERSION` do not change. The point query uses a private copy
  of the polygon, because the first queries on one prepared polygon from several threads can abort the process.
- **Alternatives:** process rows in batches (less memory, same time); a rasterised mask (faster, but not exact at edges).

### D-PERF-03. Keep finished dashboard answers in the process for 10 minutes — Accepted
- **Problem:** the same public answers were recalculated for every visit, although their data reloads every 1 to 6 hours.
- **Choice:** an ASGI middleware with a fixed list of public GET paths; an answer is dropped after 10 minutes or when a
  dataset reloads. Field analysis and account routes never pass through it. At most 64 answers of 256 KB.
- **Trade-off:** data can be up to 10 minutes older than before, and `generated_at` in `/status` is the time the kept
  answer was made. `retrieved_at` still states when the data was loaded.
- **Alternative:** `Cache-Control` for Vercel's edge cache. It would also save the request itself, but Vercel's behaviour
  for a proxied backend was not checked.

### D-PERF-04. Pixel overlap summed along the outline — Accepted (PR #45, merged), replaces D-PERF-02
- **Problem:** D-PERF-02 still made one shape operation for each pixel on the outline, which is slow for detailed outlines.
- **Choice:** sum the covered area of each pixel from the pieces of the outline (Green's theorem, MATHEMATICS §15.2). No shape
  operations and no point queries. Edges are handled in groups to use less memory.
- **`ENGINE_VERSION` stays 0.2.1:** weights differ from the earlier ones by at most 10⁻⁹ of a pixel in 12,816 random cases, and by up to
  3·10⁻⁸ on very detailed outlines, where the earlier method was the less exact one. A result can change visibly only at an exact tie: when
  exactly half (or a tenth) of the area lies below a median (or P10), the neighbouring value can be taken (8 of the 12,816 cases, all on outlines
  snapped to a 5 or 10 m grid), and when exactly 60% of the area is valid, the quality gate can go either way (shown with made-up
  cases). A field drawn in longitude and latitude practically never lands on such a tie.
- **Alternatives:** cut the field into blocks before the shape operations (still slower for detailed outlines).

### D-PERF-05. Analyse only fields that fit one satellite read — Accepted (PR #45, merged)
- **Problem:** a satellite read has a limit of 160,000 pixels at 10 m, about 16 km² of box around the field. A field above it was accepted, every
  read was refused, and the page then said that there was no image. Fields are also limited in extent, as they are in area.
- **Choice:** `parse_boundary` refuses such a field at once (`too_spread_out`), measured on the grid of each UTM zone that may cover it, and any
  field whose box is more than 10 km from corner to corner. A square 500 ha field has 3.2 km and a box of 5 to 10 km².
- **Trade-off:** satellite observations and earlier seasons are refused for such a field, with a message in three languages. Weather, soil and
  the water balance do not use the outline and go on working. Long diagonal strips are the likely case; they can be drawn as parts.
- **Alternatives:** a larger read limit (more memory for each analysis); a limit on the length of the outline (tried first, harder to explain).

## Phase 6 decisions (interface languages, 2026-12-18)

### D-P6-01. Own typed catalogues instead of an i18n library — Accepted
- **Alternatives:** next-intl, i18next, react-intl. **Why:** two screens, three languages, no routing by locale needed, and TypeScript can check completeness and parameter lists of plain objects. No new dependency; ICU plurals and number/date formats come from `Intl`.

### D-P6-02. Locale kept on the device, not in the URL — Accepted
- **Why:** My Land is a single static page whose data is local; a `/ky/my-land` route would add server work for no gain. The choice is in `localStorage` (no cookie, nothing sent). Trade-off: the first paint is English for a moment before hydration; shared links do not carry the language.

### D-P6-03. Kyrgyz dates are numeric — Accepted
- **Why:** Chromium's ICU data has no Kyrgyz month names and falls back to English inside Kyrgyz sentences. `dd.mm.yyyy` is common on Kyrgyz documents and needs no translation.

### D-P6-04. Server sentences stay English for now; device sentences are matched by text — Accepted (temporary)
- **Why:** moving every server message to codes touches the API contract under review in PR #12. Fixed device sentences (skip reasons, crop notes) are matched by exact English text so results stored before Phase 6 also display translated.

### D-P6-05. Number entry is strict and locale-aware — Accepted (2026-12-19)
- A value is accepted only when it has one reading. In Russian and Kyrgyz a comma is always the decimal sign; in English "1,234" could be either, so it is refused rather than guessed. Groups must be exactly three digits. Stored values are shown without grouping so that the shown text always parses back to the same number.


### D-ENV-01. Independent review is a fresh Claude thread — Accepted (2026-12-20)
- **Problem:** the owner stopped using ChatGPT, which was the independent reviewer. **Alternatives:** no independent review (self-review only); a subagent of the implementing thread (inherits or is briefed by the implementer's view); another vendor's model (needs a paid plan). **Choice:** a separate thread per pull request, given the commit, the request and the acceptance checks, not the implementer's conclusions. **Limit:** same model family, so shared blind spots are possible; it is reported as a fresh-thread review, not external validation. **Revisit** if an outside reviewer (a person or another model) becomes available.

### D-ENV-02. Staging is the CI browser job plus an isolated Vercel preview — Accepted, revisit (2026-12-20)
- **Why:** a deployed staging backend and database cost money and the owner has declined a card. **Limit:** the Render build, cold starts, live providers from the server and a real rollback are not exercised before production. **Revisit** before the first real farmer's data is stored on a server or the first database migration.

### D-ENV-03. Monitoring, PostGIS and automatic model routing are deferred — Accepted, revisit (2026-12-20)
- **Why:** no users yet, no measured problem they solve. **Triggers:** monitoring when the first pilot grower is invited; PostGIS when the pilot and its spending are approved; routing only after a measured comparison.

### D-ENV-04. No required checks on `main` until the browser job is reliable — Recommended to the owner (2026-12-20)
- **Why:** a required check that fails at random (T-04) blocks merges. **Condition:** the fix, then 20 consecutive green runs of both browser jobs (0.8^20 ≈ 0.012 if the failure rate were still one in five). Settings are in `docs/TARGET_ENVIRONMENT.md` §3.2. Not applied: branch protection is the owner's to change.

### D-ENV-05. The readiness report never installs, and "skipped" is never "ready" — Accepted (2026-12-20)
- **Why:** a report that repairs what it finds hides the state a new session really starts in. `bootstrap.sh` installs; `check_environment.py` only observes. Chromium is required and WebKit is a warning locally, because CI runs WebKit on every pull request.

### D-ENV-06. Role files without a fixed model — Accepted (2026-12-20, owner's request)
- **Problem:** the roles in `docs/TARGET_ENVIRONMENT.md` §1 existed only as a table. **Alternatives:** no files (first choice in revision 2, to avoid routing); files with a model per role (proposed in a separate setup blueprint). **Choice:** eight files in `.claude/agents/` that inherit the thread's model. **Why:** the owner asked for the roles; leaving the model out keeps D-ENV-03. **Limits:** a review role started by the implementing thread is a pre-check, not the independent review (D-ENV-01); "read-only" roles keep the shell. Loading by Claude Code is unverified.

### D-TOOL-01. Browser test in CI reuses the field-analysis suite against fixtures — Accepted (2026-12-19)
- **Why:** it already covers one full journey, the privacy case and the outage case in about 3 minutes; a second framework would duplicate it. The longer suites stay manual until a nightly job is decided. Playwright is pinned exactly (1.63.0) so the browser builds are reproducible.

### D-TOOL-02. The smoke runner refuses anything that is not loopback — Accepted (2026-12-19)
- **Why:** Vercel previews call the production backend, so a test pointed at a deployed site could send test geometry to production. The runner checks the built rewrite, binds to 127.0.0.1, passes no credentials and blocks unstubbed hosts.

### D-TOOL-03. Skills hold guidance; scripts and tests hold calculations — Accepted (2026-12-19)
- **Why:** prose cannot be executed or regress-tested. Shared rules live once in `docs/SKILLS.md`; skills grant no tools and need no plugin.

### D-TOOL-04. Browser checks render phones at pixel ratio 1 and allow 60 s per step — Accepted (2026-12-20)
The CI browser draws WebGL in software, where cost grows with pixel count. The phone check asserts layout in CSS
pixels, so it keeps the phone viewport, user agent and touch but not the 2.6 to 3 pixel ratio. The step limit is
a failure bound, not an assertion; 60 s leaves about five times the slowest step measured on the hosted runner.
Alternative rejected: retrying failed jobs, which hides the cause. Evidence: REVIEW_HANDOFF Entry T3.

### D-BRAND-01. The public name stays "Kyrgyzstan Water & Energy Intelligence", with "by DALA" added — Accepted (owner, 2026-12-20)
Asked to choose between "DALA" with a water, farming and energy tagline, "DALA" with an agricultural tagline, and
the existing name with "by DALA", the owner chose the third. The wording lives in `frontend/lib/brand.ts` (browser
titles, header logo, home page headline); the API title (`backend/app/main.py`) and the legacy Streamlit titles
(`app.py`) repeat it. The name is not translated: those surfaces are English only and DALA is a proper noun, so no
new Russian or Kyrgyz text was written. Tradeoff accepted: DALA remains a secondary label on the public site while
the repository, schemas and My Land use it as the product name. Evidence: REVIEW_HANDOFF Entry B1.

## Production check decisions (2026-12-20, PR #24, open)

### D-APP-01. The farmer app is My Land packaged with Capacitor, iPhone first — Accepted (owner, 2026-12-22)
- **Problem:** farmers need the field tools as an app that works with no signal. The owner wants iPhone first.
- **Alternatives:** a web page saved to the Home Screen (no App Store listing, installed through a browser menu);
  React Native (native maps with offline areas, but the screens are rewritten); SwiftUI (best iPhone feel, rewritten,
  and nothing carries over to Android).
- **Choice:** Capacitor, with the page files inside the app and the API unchanged, so the map, drawing, area and
  language code stays in one place and can become the Android app. React Native is the fallback if the map or
  drawing is too slow on a real phone.
- **Seam:** `frontend/farmer-app` is its own Next.js project that imports the website's screens. Exporting the
  whole website instead would have put the energy pages in the app.
- **Consequences:** Apple may refuse an app that is only "a repackaged website", so store submission waits for real
  app functions. Installed apps update slowly: once farmers have the app, a new response version must keep serving the old one
  or tell them to update. National web traffic in November 2026 was about 75 % Android ([StatCounter](https://gs.statcounter.com/os-market-share/mobile/kyrgyzstan), not a figure
  for farmers), so the website keeps My Land until an Android version exists.

### D-PROD-01. Check native libraries when the image is built, not when a user asks — Accepted
- **Problem:** `rasterio` is imported lazily, so an image without one of its system libraries started, passed
  `/health` and failed every satellite request (KNOWN_ISSUES PROD-01).
- **Alternatives:** import `rasterio` at start-up (the service would crash-loop and Render would keep the
  previous deploy, but nothing would say why); a check at start-up only; a check in the build plus CI.
- **Choice:** `RUN python -m app.fieldanalysis.selfcheck` in `backend/Dockerfile`, the same check in CI job
  `backend-image`, and `rasterReady` in `/status` for a post-deploy check.
- **Limits:** offline; proves the libraries load and read a local GeoTIFF, not that Earth Search or S3 are
  reachable from Render. Adds about 20 s to CI and one second to the image build.
- **Migration:** if the image moves to a GDAL base image or another host, keep the build-time check.

## My Land decisions (2026-12-22, draft PR)

### D-LAND-01. Keyboard drawing places corners at a crosshair — Proposed
Arrows move the map in 20 px steps and Space places a corner; Enter still finishes. The corner is sent to Terra Draw as
pointer events, so it passes the same checks as a click. A separate keyboard drawing engine was rejected.

### D-LAND-02. A run that fetches nothing does not replace a saved result — Proposed
Results from different runs are never mixed section by section. The old result is kept when a run brought nothing, or when a
part failed and a part the old one has would be lost.

### D-LAND-03. A tab that is behind refuses to save, instead of merging — Proposed
Every guarded write carries a new token. A form writes only over a token it was shown, and never re-creates a removed record.
Merging watering rows was rejected: two tabs can change the same row, and a wrong merge loses water silently.

### D-LAND-04. An older result stays visible, marked, after an input changes — Proposed
Chosen by the coordinator for the offline case. Shown only when today's field and engine version still match the inputs the
result was computed from.

## API limits (2026-12-22)

### D-API-01. Bound each kind of work, and wait on the event loop — Accepted

- **Goal:** the size limit and the limit on analyses apply before any work starts, and quick pages stay quick.
- **Alternatives:** more worker threads (more memory); a separate job queue (another service to run
  and pay for); refuse without waiting (a third grower at the same moment would always be refused).
- **Choice:** count the body before parsing; give satellite, lookup and water-balance requests separate places to run
  and to wait, and drop a waiting request when its visitor leaves. A started one keeps its place until it ends,
  and a free place is given without first asking whether the visitor is still there.
- **Trade-off:** in a rush some growers see "busy, try again in a minute" instead of a long wait.
- **Ranges (D-FA-20, 2026-12-22):** one at a time, 24 waiting, 5 s, after the balance has given its place back. A refused
  range leaves the balance as it is.
- **Limits:** counted per process. With more than one process each has its own places. Not
  per visitor: many phones share one address.

## Weather source decisions (2026-12-20)

### D-WX-02. ERA5 past-years baseline built in GitHub Actions from the Climate Data Store — Accepted (owner chose ERA5 directly, 2026-12-20)
- **Problem:** the dry-period comparison needs at least 20 past years of the same quantities, with the same ET0
  definition as the current window (drought.py). ECMWF open data starts in 2023; Open-Meteo's archive is
  quota-limited, non-commercial and uses a different ET0 (KNOWN_ISSUES WX-02).
- **Alternatives:** a one-off table from Open-Meteo (non-commercial terms, same ET0 mismatch); the ARCO-ERA5
  Zarr store on Google Cloud (chunked one hour by the whole globe, so 35 years for one point means terabytes);
  calling the CDS per request (minutes of queueing per point, and an account key on the backend); no baseline.
- **Choice:** `.github/workflows/weather-baseline.yml` runs `scripts/weather/era5_baseline.py`, which asks the
  CDS dataset `reanalysis-era5-single-levels-timeseries` for one point at a time (hourly 2 m temperature and dew
  point, 10 m wind, surface pressure, precipitation, solar radiation), forms Asia/Bishkek local days and ET0 with
  the backend's own functions (`era5_daily.py` imports `weather.compute_et0`) and writes one tile per 1°×1° tile
  to the `weather-baseline` pre-release. The backend downloads a tile once (requests for one tile share a download; at most two downloads run at once),
  checks every point (count, coordinates, finite and plausible values) and keeps all 16 points packed (about
  0.2 MB each, up to 64 points); a failure is remembered for 10 minutes; it falls back to Open-Meteo's archive,
  saying so. The download runs in Actions, so no host is added to any
  allow-list and the CDS key never reaches the backend.
- **Like with like:** the water-balance percentile compares P − ET0 at the grid cell's height (ECMWF, before
  the field-height adjustment) with P − ET0 at the ERA5 grid cell's height; the field-height value stays the one
  shown. ERA5's grid height (used only for clear-sky radiation) is inverted from its mean surface pressure (FAO-56
  eq. 7).
- **Robustness (pre-checks of 00d24a7 and b78c144):** a failing tile is skipped, the run turns red and the tile is
  retried next run; tiles are written under a temporary name and renamed when complete; the manifest is rewritten
  after every tile and the publish job runs after a failed build step too (behaviour after a job timeout is not
  verified); only tiles the manifest names are uploaded; a lost manifest is rebuilt from the release's asset
  names and republished even when nothing needs building; the prune keeps the previous manifest's files for one more run and removes nothing
  without one; only well-named files are uploaded; the key is sent only to the CDS host.
- **Request rate (2026-12-22, first real run):** requests were sent four at a time and some were rejected. ECMWF asks
  for sequential requests and may suspend accounts (forum.ecmwf.int/t/15481; it publishes no number), so the builder
  now sends one at a time, waits minutes after a rejection and stops when the service keeps refusing. Slower, but the
  build is resumable and runs once a year after the first time. About an hour of that run at four at once finished no
  tile, so finished points are now also kept between runs (Actions cache), not only finished tiles.
- **Limits:** the first build takes several runs (960 points); the CDS time-series service is labelled
  experimental; hourly temperature samples (WX-06); a separate release because the daily publish step prunes
  every asset its manifest does not name.
- **Guarding the first build (fresh-thread review of 92523a1, M1):** the CSV layout is assumed from client code,
  so the build checks physical plausibility of every converted series (Rs ≤ 1.1 Rso each day, mean Rs/Ra
  0.3–0.85, annual P 30–3000 mm) and compares one point with Open-Meteo's copy of the same reanalysis. The
  plausibility limits alone do not refuse run-accumulated precipitation at dry points (pre-check of d8f0eb6,
  F1), so the comparison is required until one has passed (`--crosscheck auto`); its record is then kept in
  the manifest, because the conventions are the same for every tile and run. A mismatch always stops the run.
  Trade-off: if Open-Meteo's free quota is always spent on the runner's shared address, nothing is published
  and the page keeps the visible Open-Meteo fallback; publishing unchecked tiles was judged worse.

### D-WX-03. Rain is ranked against past years only when both come from comparable sources — Accepted (implemented on the coordinator's request; the owner can reverse it by not merging)
- **Problem:** ECMWF and ERA5 rain differ by a factor that changes from place to place, so ranking one against the
  other can show a difference between models as a dry period: at Talas the notice would have appeared on 59 % of dates,
  against 23 % like for like (KNOWN_ISSUES WX-12, MATHEMATICS §15.6).
- **Alternatives:** keep the rank with a caveat (a farmer reads the notice, not the caveat); one national factor (the
  ratio runs from 0.38 to 1.37); a factor per cell and season (possible, needs its own validation); hide only the
  notice (the rank misleads in the same way).
- **Choice:** the backend withholds both ranks and the notice unless the pair is in `drought.COMPARABLE_PRECIP`
  (empty), and does not request a baseline it cannot use. The page shows a rank only with `baseline.comparable`, so older
  backends and saved results are covered too. The ERA5 tiles and Open-Meteo's ERA5 archive are listed separately; a
  fallback to an unlisted one gives `unavailable`, not a rank. The ranking code and its tests are kept.
- **Trade-off:** farmers lose the dry-period information until a comparable baseline exists, also in places such as
  Jalal-Abad where the two models are close.

### D-WX-01. ECMWF open data, aggregated once a day in GitHub Actions and published as release assets — Accepted (owner chose ECMWF)
- **Problem:** Open-Meteo's free quota is per IP address, and Render's shared addresses use it up, so
  production weather fails (KNOWN_ISSUES PROD-02); its free tier is also non-commercial.
- **Alternatives:** a paid Open-Meteo plan ($29–99 a month, owner declined spending); reading ECMWF GRIB
  fields per request (a 60-day window needs several thousand byte-range reads of global fields, far too
  slow for one request); a git data branch (every push starts a Vercel preview build; a push to `main`
  redeploys Render); a database or object store (needs an account or money).
- **Choice:** `.github/workflows/weather-ingest.yml` runs `scripts/weather/ecmwf_ingest.py` daily on the
  12 UTC run, crops to Kyrgyzstan, computes local daily values and uploads sixty 1°×1° JSON tiles and a
  manifest to the `weather-data` pre-release. The backend downloads one tile (~80 KB) per point, cached for
  the day, and falls back to Open-Meteo, saying so, when the tiles are unavailable or more than 2 days old.
- **Elevation (added after the fresh-thread review):** daily values are brought to the field's height with a
  6.5 K/km lapse rate, hypsometric pressure and constant relative humidity, using the request's height or the
  Copernicus DEM GLO-90 (D-WX-01 limits: inversions, WX-05). Alternatives were a per-day lapse rate from the
  model's levels (not in the open-data surface set we read) or no correction (valleys 1-3 K too cold).
- **Security:** the build job has a read-only token and no stored git credentials; only the publish job can
  write, and it checks out no code, installs nothing and runs no action, only `gh run download` and
  `gh release` (a ruleset on `main` would be the only hard guarantee: owner decision); ingest dependencies are pinned by hash; every
  redirect target of a store download is checked against the allow-list; tile names are checked against
  their scheme (pre-check review of PR #29).
- **Limits:** depends on GitHub Actions schedules (WX-03) and release downloads (no SLA); forecasts are one
  model, at 0.25° (~25 km), with no station observations; the past-years baseline is still open (WX-02).
- **Migration:** the tile format is versioned (`dala.ecmwf-daily.v1`); moving to another store only changes
  `DALA_WEATHER_STORE_URL` and the publish step.

