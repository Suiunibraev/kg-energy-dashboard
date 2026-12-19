# Architecture

DALA (formerly "Kyrgyzstan Water & Energy Intelligence"; repository `kg-energy-dashboard`).
State described: branch `feature/my-land`, commit `8f72ee4` plus uncommitted fixes in the working
tree, 2026-12-18. Facts below come from the code unless marked otherwise.

Contents

1. System overview
2. Technology stack (installed versions)
3. Repository layout
4. Frontend architecture
5. Backend architecture
6. Geo rendering architecture (3D stage and My Land map)
7. My Land: components, state and data flow
8. My Land storage (browser IndexedDB, and the PROPOSED PostGIS schema)
9. Data pipelines
10. Deployment
11. Environment variables (names only)
12. Local development
13. Diagrams
14. Version 2 audit and migration notes (preserved from the v2 architecture document)

---

## 1. System overview

DALA has three runtime parts:

| Part | Folder | Role | Status |
| --- | --- | --- | --- |
| Next.js frontend | `frontend/` | All pages, the 3D terrain story, charts, and the My Land field-mapping workspace (`/my-land`) | IMPLEMENTED (main); My Land IMPLEMENTED on `feature/my-land`, not merged |
| FastAPI backend | `backend/` | Read-only JSON/CSV/PDF API over the shared analytical core `energy_dashboard/` | IMPLEMENTED (main) |
| Legacy Streamlit app | `app.py` at repo root | The original dashboard; same `energy_dashboard/` core | IMPLEMENTED, kept running on Streamlit Community Cloud |

My Land (Phase 1) is **frontend-only**. It adds no backend endpoint and sends no field data to any
server. Field boundaries and attributes are stored in the browser's IndexedDB.

## 2. Technology stack (installed versions)

Frontend versions were read from `frontend/node_modules/<pkg>/package.json` on 2026-12-18.
Python versions are from `pip show` in the development container (Python 3.13.18); production images can
resolve different versions because `backend/requirements.txt` uses ranges and `backend/Dockerfile`
uses `python:3.12-slim`. The Streamlit app pins `runtime.txt` = `python-3.11.9`.

### Frontend

| Package | Installed | Declared | Used by |
| --- | --- | --- | --- |
| next | 16.5.3 | `16.5.3` | whole app (App Router, Turbopack) |
| react / react-dom | 19.3.1 | `19.3.1` | whole app |
| three | 0.187.0 | `^0.187.0` | 3D stage |
| @react-three/fiber / drei | 9.8.2 / 10.7.9 | `^9.8.2` / `^10.7.9` | 3D stage |
| gsap (+ @gsap/react) | 3.15.1 | `^3.15.1` | view transitions (Flip) |
| motion | 15.0.3 | `^15.0.3` | UI animation (also My Land panels) |
| echarts | 6.1.0 | `^6.1.0` | charts |
| tailwindcss (+ @tailwindcss/turbopack) | 4.3.3 | `4.3.3` | CSS |
| typescript | 5.9.3 | `^5` | |
| **maplibre-gl** | **6.22.0** | `^6.22.0` | My Land map (new) |
| **terra-draw** | **1.41.0** | `^1.41.0` | My Land drawing/editing (new) |
| **terra-draw-maplibre-gl-adapter** | **1.5.0** | `^1.5.0` | My Land (new) |
| **geographiclib-geodesic** | **2.2.0** | `^2.2.0` | geodesic area/length (new) |
| **idb** | **8.0.4** | `^8.0.4` | IndexedDB wrapper (new) |
| **vitest** (dev) | **4.1.12** | `^4.1.12` | unit tests (new) |
| **fake-indexeddb** (dev) | **6.2.9** | `^6.2.9` | storage tests (new) |
| **@turf/area**, **@turf/length** (dev) | **7.5.1** | `^7.5.1` | test cross-checks only (new) |

`@turf/kinks` was installed during development and then removed (see DECISIONS.md D-P1-07).
Node runtime: v22.23.5 in the container; `node:22-alpine` in `frontend/Dockerfile`; CI uses Node 22.

### Backend and Python

| Package | Installed (container) | Declared |
| --- | --- | --- |
| fastapi | 0.168.3 | `>=0.115,<1` |
| uvicorn[standard] | 0.54.0 | `>=0.30,<1` |
| pydantic | 2.13.5 | `>=2.7,<3` |
| pandas | 3.0.5 | `>=2.2,<4` |
| numpy | 2.5.3 | `>=2.1,<3` |
| statsmodels | 0.15.0 | `>=0.14,<1` |
| reportlab | 4.5.1 | `>=4.2,<5` |
| requests | 2.34.2 | `>=2.32,<3` |
| streamlit (legacy) | 1.68.0 | `>=1.58,<2` |
| plotly (legacy) | 5.24.1 | `>=5.24,<6` |
| pytest / httpx | 8.4.2 / 0.29.0 | `>=8,<9` / `>=0.27,<1` |
| pyproj (offline fixture tool only) | 3.8.0 (PROJ 9.8.1) | not in any requirements file; `pip install pyproj` |

## 3. Repository layout

My Land additions are marked `[My Land]`. Generated folders (`node_modules`, `.next`, `exports/`) are omitted.

```
.
├── app.py                        legacy Streamlit app (kept at root on purpose, see §14)
├── energy_dashboard/             shared analytical core (used by app.py AND the API)
│   ├── data_sources.py           OWID/World Bank loaders, synthetic fallback, regional metrics
│   ├── derived.py                ensure_national_metrics, dry_season_streak
│   ├── forecasting.py            monthly disaggregation, Holt-Winters, SCENARIOS, RANGE_Z
│   ├── policy.py                 security index, rules, briefing, actions, scenarios
│   ├── reporting.py              ReportLab PDF briefing
│   ├── water.py                  GloFAS via Open-Meteo, anomalies, seasons, carry-over, Toktogul
│   └── story.py, ui.py           legacy Streamlit UI only
├── backend/
│   ├── app/main.py               FastAPI app, middleware, routers, /health
│   ├── app/api/                  overview.py, water.py, electricity.py, meta.py, common.py
│   ├── app/models/schemas.py     Pydantic response models (meta envelope)
│   ├── app/services/datasets.py  bundles, TTL cache, memoised forecasts
│   ├── app/calculations/         re-exports energy_dashboard functions
│   ├── app/core/                 config.py (Settings from env), cache.py (TTLCache)
│   ├── tests/                    conftest.py (offline fixture), test_api.py
│   └── Dockerfile, requirements.txt, requirements-dev.txt
├── frontend/
│   ├── app/                      routes: /, /dashboard, /water, /electricity, /methodology, /my-land [My Land]
│   ├── components/               Providers, nav/ (SiteNav [My Land nav item]), stage/ (StageHost…), map/, ui/
│   ├── features/
│   │   ├── my-land/              [My Land] MyLandWorkspace.tsx, parts.tsx, useLand.ts, my-land.css
│   │   │   └── map/              [My Land] LandMap.tsx, basemaps.ts, search.ts, drawStyles.ts, constants.ts, map.css
│   │   ├── water/WaterPage.tsx   ["Analyze a field" entry point added]
│   │   └── …                     Experience, explore/, overview/, analytics/, electricity/, methodology/
│   ├── lib/
│   │   ├── land/                 [My Land] types.ts, repository.ts, geometry.ts, format.ts, coords.ts, geojson.ts
│   │   │   ├── storage/          [My Land] index.ts, indexeddb.ts, memory.ts, validate.ts, errors.ts
│   │   │   └── __tests__/        [My Land] vitest suites + fixtures/geodesic-reference.json
│   │   └── api.ts, store.ts, types.ts, geo.ts, format.ts
│   ├── scene/                    R3F scene: Terrain, Rivers, Markers, CameraRig, presets
│   ├── visualizations/           ECharts wrapper and option builders
│   ├── public/geo/               preprocessed terrain/vector assets (also used by My Land for oblast lines)
│   ├── e2e/my-land.e2e.mjs       [My Land] Playwright end-to-end script (untracked at time of writing)
│   ├── vitest.config.mts         [My Land]
│   └── next.config.ts, package.json, package-lock.json, Dockerfile, eslint.config.mjs
├── data/                         packaged CSVs (GloFAS snapshot, GPPD plants, regional supply, Toktogul)
├── tests/                        core analytics tests
├── tools/geo/build_geo_assets.py one-off geodata preprocessing
├── tools/land/make_geodesic_fixtures.py   [My Land] pyproj reference fixtures generator
├── scripts/dev.sh, scripts/export_project_context.py
├── docs/                         this documentation set (+ docs/reports/, docs/screenshots/)
├── render.yaml, docker-compose.yml, Makefile, package.json, .env.example
└── .github/workflows/ci.yml
```

## 4. Frontend architecture

| Concern | Implementation |
| --- | --- |
| Framework | Next.js App Router; feature components are client components (`"use client"`) |
| Root layout | `app/layout.tsx` → `components/Providers.tsx` renders `<StageHost />` and `<SiteNav />` once around all pages (including `/my-land`) |
| Routes | `/` → `features/Experience.tsx` (Explore ⇄ Overview ⇄ Analytics via `?view=`); `/dashboard`; `/water`; `/electricity`; `/methodology`; **`/my-land` → `features/my-land/MyLandWorkspace.tsx`** |
| Persistent 3D canvas | `components/stage/StageHost.tsx`: one fixed WebGL layer for the session; follows `<StageSlot>` elements; SVG fallback without WebGL |
| Global state | `lib/store.ts` (external store via `useSyncExternalStore`): mode, scenario, horizon, selection, layers, quality, `reducedMotion`, … |
| Data fetching | `lib/api.ts` (`API_BASE = (NEXT_PUBLIC_API_URL ?? "") + "/api/v1"`, 5-minute in-memory cache, `useApi`), hooks in `features/data.ts` |
| Proxy | `next.config.ts` rewrite `/api/v1/:path*` → `${BACKEND_URL}/api/v1/:path*` |
| Charts | ECharts (`visualizations/`) |
| Transitions | GSAP Flip across Explore/Overview/Analytics; Motion for UI |
| Types | `lib/types.ts` mirrors the Pydantic models by hand |

My Land does not use `lib/api.ts`, the backend, or the global store, except that it reads
`reducedMotion` from `lib/store.ts` (`useApp((s) => s.reducedMotion)`) to configure Motion.

## 5. Backend architecture

Request → router (`backend/app/api/*.py`) → `services/datasets.py` (`national_bundle()`,
`water_bundle()`, `forecast()`) → in-process `TTLCache` → loaders in `energy_dashboard/*` → Pydantic
model with a `meta` envelope (`app/models/schemas.py`). `app/core/config.py` adds the repo root to
`sys.path` so `energy_dashboard` is importable. All routes are GET; CORS allows GET only. There is
no authentication. Details: `docs/API_REFERENCE.md`.

## 6. Geo rendering architecture

The site now has two independent map renderers.

| | 3D stage (existing) | My Land map (new) |
| --- | --- | --- |
| Library | three.js via @react-three/fiber | MapLibre GL JS 6 + Terra Draw |
| Mounted by | `components/Providers.tsx` (`StageHost`), on every route | `MyLandWorkspace` via `next/dynamic(..., { ssr: false })`, only on `/my-land` |
| Data | `public/geo/*` (DEM heightmap, hillshade, masks, Natural Earth vectors) | Raster tiles from EOX, vector style from OpenFreeMap, `public/geo/vectors.json` for oblast lines, fields from IndexedDB |
| Projection | Custom mesh in local units | Web Mercator (EPSG:3857) display; all stored geometry is WGS 84 lon/lat |
| Purpose | Illustrative national story | Measurement-grade field boundaries |

Known interaction: `StageHost` is still mounted on `/my-land`, so that route holds a second WebGL
context and a rAF loop (see KNOWN_ISSUES.md K-04). MapLibre and Terra Draw are in a lazy chunk that
only `/my-land` loads (independent review, inspection of the production build).

### My Land map internals (`features/my-land/map/LandMap.tsx`)

- A plain class `LandMapController` owns the MapLibre `Map`, Terra Draw and all listeners. The React
  component `LandMap` (a `forwardRef`) creates it in one `useEffect([])` and destroys it in the
  cleanup (`draw.stop()`, then `map.remove()`), which keeps React strict-mode double mounting clean.
- **One owned style; `map.setStyle()` is never called.** Basemaps are groups of sources and layers
  inside that style, switched by layer `visibility`. Layer order (bottom to top): `land-bg`
  (background), `sat` (EOX raster), `sat-labels` (EOX labels, off by default), `std-*` (OpenFreeMap
  liberty layers merged in on first use, hidden until selected), `land-anchor-basemap` (insertion
  anchor), `land-admin-*` (Natural Earth country/oblast lines), `land-fields-fill`,
  `land-fields-selected-casing`, `land-fields-outline`, `land-fields-label`, `td-*` (Terra Draw
  adapter layers), `land-active-vertex`.
- Drawing: `TerraDrawPolygonMode` (with `ValidateNotSelfIntersecting` on commit/finish) and
  `TerraDrawModeUndoRedo` for vertex-level undo/redo while drawing.
- Editing: one polygon is loaded into the Terra Draw store and selected with `TerraDrawSelectMode`
  (drag vertices, drag midpoints to insert, right-click or Delete to remove, never below 3 vertices).
  Editing undo/redo is a geometry snapshot stack kept in the controller.
- Touch: coarse pointers get larger handles (vertex radius 9 px vs 5 px, pointer distance 36 vs 20).
- Camera: minZoom 2, maxZoom 19, no pitch, `renderWorldCopies: false`. The side-panel padding lives
  on the MapLibre transform (`LandMapController.syncPadding()` → `map.jumpTo({padding, center})`,
  computed so the picture does not move, and deferred to `moveend` while the camera is animating).
  `getCenter()` is therefore the centre of the visible area, and camera calls (`fitBbox`,
  `fitGeometry`, `resetView`) pass only their own extra margin; MapLibre adds the two (fix QA-2).
- Worker: `setWorkerUrl(new URL("maplibre-gl/dist/maplibre-gl-worker.mjs", import.meta.url).href)`
  so Turbopack emits the worker as a static asset (`/_next/static/media/maplibre-gl-worker.<hash>.mjs`).
- WebGL 2 is required by MapLibre 6. Without it the map reports `onStatus({state:"error"})` and shows
  one plain-text message.

## 7. My Land: components, state and data flow

### Components and modules

| Module | Responsibility |
| --- | --- |
| `app/my-land/page.tsx` | Route; page metadata; renders `MyLandWorkspace` |
| `features/my-land/MyLandWorkspace.tsx` | The full-screen workspace: left farm panel, right panel state machine, toolbar, mobile sheet, dialogs, toasts, import/export, search hand-off |
| `features/my-land/parts.tsx` | Presentational parts: `Dialog` (focus trap), `ConfirmDialog`, `FieldForm`, `PlaceSearch`, `DeviceNotice`, `AreaHeadline`, `MeasureTable`, `IssueList`, `IconButton`, `ActionButton` |
| `features/my-land/useLand.ts` | Hook: opens the repository, holds `farms`/`fields`, runs mutations and re-reads lists, derives measurements |
| `features/my-land/map/LandMap.tsx` | Map component and `LandMapController` (see §6) |
| `features/my-land/map/basemaps.ts` | Basemap registry (`getBasemap`), provider constants, `KG_BBOX`, `ADMIN_BOUNDARIES`, keyed-provider env hook |
| `features/my-land/map/search.ts` | `searchPlaces` (Nominatim, throttled, cached, abortable), `parseCoordinates` (delegates to `lib/land/coords.ts`) |
| `features/my-land/map/drawStyles.ts` | Terra Draw styles, land-class colours, handle sizes |
| `lib/land/types.ts` | Shared contracts (`Field`, `Farm`, `FieldDraft`, `FieldMeasurement`, validation types, Phase 2 interfaces) |
| `lib/land/repository.ts` | `LandRepository` interface |
| `lib/land/storage/*` | IndexedDB and in-memory repositories, validation, error mapping, `getLandRepository` |
| `lib/land/geometry.ts` | `validateBoundary`, `measurePolygon`, `measureLine`, `hasSelfIntersection`, LAEA projection |
| `lib/land/format.ts` | `formatArea`, `formatAreaAuto`, `formatLength`, `formatLngLat` |
| `lib/land/coords.ts` | `parseCoordinateQuery` (the single coordinate parser) |
| `lib/land/geojson.ts` | `fieldsToFeatureCollection`, `exportFileName`, `downloadText`, `parseGeoJsonImport` |

### State management

- **Stored data** (`farms`, `fields`) lives in `useLand` state and is always re-read from the
  repository after each mutation, so the UI shows what is actually stored. Measurements are derived
  with `measurePolygon` in a `useMemo` and never stored.
- **Workspace state** is React state in `MyLandWorkspace`: `mode` (`"idle" | "drawing" | "editing"`,
  reported by the map through `onModeChange`), `panel` (`none | register | details(id) |
  edit-details(id) | edit-boundary(id)`), `draft` (validated geometry + issues), `live` (geometry
  while drawing/editing), `history` (`canUndo`/`canRedo`), basemap and layer toggles, `busy`, toasts,
  dialogs. `panelRef` and `savingBoundary` refs let map callbacks compare against current values.
- **High-frequency map state** (pointer position, view centre/zoom/bearing) goes into a small external
  store created by `createLiveStore()` and read with `useSyncExternalStore` by `InfoStrip` and
  `LiveCompass` only, so mouse moves do not re-render the whole workspace.
- **Map state** (Terra Draw store, edit snapshots, camera) is owned by `LandMapController`. React
  passes props through a ref synced in `useLayoutEffect`.

### Workspace rules worth knowing

- Saving a new field: if "+ New farm" was chosen, the farm is created first; if `createField` then
  fails, the new farm is deleted again (compensating rollback, not one IndexedDB transaction).
- Import: a failed import deletes what that import already wrote (the new farm, or the fields created
  in an existing farm). Each `createField` currently triggers a list reload (slow near 500 features).
- Boundary save: the live edited geometry is validated and written first; only after a successful
  write does the map leave edit mode. A failure keeps the edits on the map.
- If the map leaves edit mode on its own (Escape) or editing has not started after 1.5 s, the panel
  returns to the field details.
- The mobile bottom sheet is hidden whenever the map is not idle or a boundary is being edited, so the
  toolbar is reachable.
- `requestPersistentStorage()` is called once, after the first successful save or import.

## 8. My Land storage

### Implemented: browser IndexedDB

| Item | Value |
| --- | --- |
| Database | `dala-my-land`, version `1` (`LAND_DB_NAME`, `LAND_DB_VERSION` in `lib/land/storage/indexeddb.ts`) |
| Store `farms` | keyPath `id` (UUID v4), value `Farm` |
| Store `fields` | keyPath `id`, value `Field` (includes `schemaVersion: 1` and the boundary as a GeoJSON Polygon in lon/lat); index `byFarm` on `farmId` (non-unique) |
| Transactions | One transaction per repository method; validation happens before the transaction; `deleteFarm` deletes the farm and its fields in one transaction over both stores; `createField`/`updateField` check that the farm exists inside the same transaction |
| Migrations | `MIGRATIONS: Record<toVersion, (db, tx) => void>`; the upgrade handler runs every step from `oldVersion + 1` inside the versionchange transaction. To evolve: bump `LAND_DB_VERSION`, add a new step, never edit old ones |
| Errors | Always `LandStorageError` with `code` `validation | not_found | unavailable | blocked | quota | unknown` |
| Fallback | `getLandRepository()` falls back to an in-memory repository (`persistent: false`) when IndexedDB cannot open; the UI shows a warning |
| SSR | On the server, `getLandRepository()` returns a fresh memory repository every call (never cached) |
| Persistence | `requestPersistentStorage()` (`navigator.storage.persist()`) after the first save/import |

The `LandRepository` interface (`lib/land/repository.ts`) is the seam for a server implementation.

### Phase 5 server storage (development flag, branch `claude/phase5-accounts-*`)

Implemented as versioned, reversible migrations in `backend/app/land/migrations/`
(`0001_land_schema`, `0002_row_level_security`; runner `python -m app.land.migrate up|down|status`).
Differences from the proposal below: `app_user` keys on (issuer, subject) from the verified token;
`farm` has `UNIQUE (id, owner_id)` and `field` references `farm (id, owner_id)` so a field can never
point at another owner's farm (plain foreign keys bypass row-level security); timestamps are client
values on import and server `clock_timestamp()` (ms) on edits. The API connects as a login role that
is only a member of `dala_app` and runs each request as `SET LOCAL ROLE dala_app` with
`dala.user_id` set; policies on `farm`/`field` (`FORCE ROW LEVEL SECURITY`) allow only the owner's
rows, and `dala_app` cannot update `owner_id`, `id` or `created_at`.

### PROPOSED: PostgreSQL / PostGIS (original proposal, kept for history)

This schema is a proposal for Phase 5 (accounts). Nothing below exists.

```sql
-- PROPOSED — not implemented.
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TYPE land_class AS ENUM ('agricultural_field','pasture','orchard','greenhouse','other');
CREATE TYPE crop_type  AS ENUM ('wheat','barley','maize','potatoes','cotton','rice','alfalfa','vegetables','grassland','other');
CREATE TYPE irrigation_method AS ENUM ('none','furrow','flood','sprinkler','drip','unknown');
CREATE TYPE boundary_source AS ENUM ('drawn','imported');

CREATE TABLE app_user (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  external_id text UNIQUE NOT NULL,          -- id from the auth provider
  created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE farm (
  id          uuid PRIMARY KEY,               -- client-generated UUID v4 kept on sync
  owner_id    uuid NOT NULL REFERENCES app_user(id) ON DELETE CASCADE,
  name        varchar(120) NOT NULL CHECK (length(btrim(name)) > 0),
  created_at  timestamptz NOT NULL DEFAULT now(),
  updated_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX farm_owner_idx ON farm (owner_id);

CREATE TABLE field (
  id              uuid PRIMARY KEY,
  owner_id        uuid NOT NULL REFERENCES app_user(id) ON DELETE CASCADE,
  farm_id         uuid NOT NULL REFERENCES farm(id) ON DELETE CASCADE,
  name            varchar(120) NOT NULL CHECK (length(btrim(name)) > 0),
  land_class      land_class NOT NULL,
  crop            crop_type NOT NULL,
  planting_date   date,
  irrigation      irrigation_method NOT NULL,
  notes           varchar(2000) NOT NULL DEFAULT '',
  boundary        geometry(Polygon, 4326) NOT NULL
                  CHECK (ST_IsValid(boundary) AND ST_NumInteriorRings(boundary) = 0),
  boundary_source boundary_source NOT NULL,
  area_m2         double precision GENERATED ALWAYS AS (ST_Area(boundary::geography)) STORED,
  schema_version  smallint NOT NULL DEFAULT 1,
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX field_owner_idx    ON field (owner_id);
CREATE INDEX field_farm_idx     ON field (farm_id);
CREATE INDEX field_boundary_gix ON field USING GIST (boundary);
ALTER TABLE farm  ENABLE ROW LEVEL SECURITY;
ALTER TABLE field ENABLE ROW LEVEL SECURITY;
CREATE POLICY farm_owner  ON farm  USING (owner_id = current_setting('app.user_id')::uuid);
CREATE POLICY field_owner ON field USING (owner_id = current_setting('app.user_id')::uuid);
```

Also to consider: enforce `field.owner_id = farm.owner_id` with a composite foreign key
`(farm_id, owner_id) REFERENCES farm(id, owner_id)` and a unique constraint on `farm(id, owner_id)`.
The PROPOSED REST mapping is in `docs/API_REFERENCE.md` §6.2. A `createHttpRepository()` would satisfy
the same `LandRepository` interface. Client-generated UUIDs make an offline-to-server sync idempotent.

### GeoJSON interchange format `dala.fields.v1` (implemented)

RFC 7946 FeatureCollection, `[longitude, latitude]` WGS 84, no `crs` member, one `Polygon` Feature per
field with Feature `id` = field id. Properties: `id, name, farm, farmId, landClass, crop, plantingDate,
irrigation, notes, createdAt, updatedAt`, plus derived `area_ha` (4 dp) and `perimeter_m` (1 dp). A
foreign member `dala: { schema, exportedAt, crs, derivedProperties }` marks the derived values.
Filename `dala-fields-YYYY-MM-DD.geojson` (local date), MIME `application/geo+json`.

## 9. Data pipelines

| Pipeline | When | Steps | Output |
| --- | --- | --- | --- |
| National electricity | First request / warm-up, then every `NATIONAL_CACHE_TTL` (3600 s) | OWID CSV (12 s timeout) → KGZ 2000–2025 → split net imports → interpolate; synthetic fallback 2000–2024 → World Bank fill → derived columns → regional CSV + population | `NationalBundle` |
| Water | First request / warm-up, then every `WATER_CACHE_TTL` (21600 s) | Open-Meteo daily (15 s) → monthly means → if < 120 months or error → packaged snapshot → climatology/anomaly → complete Apr–Sep seasons | `WaterBundle` |
| Forecast | Per (data version, scenario, months, start month) | `forecast_from_month` → Holt-Winters | memoised (`lru_cache(256)`) |
| Geo assets | Manual, offline | `tools/geo/build_geo_assets.py --raw /tmp/geo` (DEM, WorldCover, Natural Earth) | `frontend/public/geo/*` (committed) |
| Geodesic test fixtures [My Land] | Manual, offline | `python3 tools/land/make_geodesic_fixtures.py` (needs `pyproj`) | `frontend/lib/land/__tests__/fixtures/geodesic-reference.json` |
| My Land field data [My Land] | In the browser, on user action | draw or import → `validateBoundary` → repository write (IndexedDB) → re-read → `measurePolygon` for display; export to GeoJSON on request | IndexedDB `dala-my-land`; `.geojson` downloads |
| Map tiles and search [My Land] | In the browser, while viewing | Tiles fetched directly from EOX / OpenFreeMap; search text sent to Nominatim on submit only | Nothing stored except an in-memory search cache |

## 10. Deployment

| Component | Target | Configuration | Status for this branch |
| --- | --- | --- | --- |
| Frontend | Vercel, Root Directory `frontend`, env `BACKEND_URL` | `docs/DEPLOYMENT.md` | Production (`https://kg-energy-dashboard.vercel.app`, per the lead) serves `main`. `feature/my-land` is NOT deployed |
| API | Render Blueprint `render.yaml`: one free docker `web` service `kg-energy-api`, `backend/Dockerfile`, health check `/health` | `render.yaml` | Unchanged by My Land |
| Legacy app | Streamlit Community Cloud, `app.py` at root | README | Unchanged |
| Local containers | `docker compose up --build` (`api` :8000, `web` :3000) | `docker-compose.yml` | Unchanged |
| CI | GitHub Actions: backend tests; frontend `npm ci`, lint, `tsc --noEmit`, build | `.github/workflows/ci.yml` | CI does **not** run `vitest` yet |

My Land needs no new server, no secret and no environment variable. The optional
`NEXT_PUBLIC_LAND_HIRES_*` variables are inlined at build time, so they must be set in Vercel before
the build if a keyed imagery provider is adopted. Note that `NEXT_PUBLIC_` values (including any key
inside a tile URL) are visible to every browser.

The production build emits about 5 MB of extra MapLibre files in `static/media` (from MapLibre's own
dynamic `new URL` references). They increase deploy size only; users do not download them
(independent review).

## 11. Environment variables (names only)

| Name | Used by | Where read | Required |
| --- | --- | --- | --- |
| `BACKEND_URL` | Next.js rewrite target | `frontend/next.config.ts`, `scripts/dev.sh`, `docker-compose.yml` | yes in Vercel |
| `NEXT_PUBLIC_API_URL` | Optional direct browser → API base | `frontend/lib/api.ts` | no |
| `NEXT_PUBLIC_LAND_HIRES_TILES` | [My Land] XYZ template of a keyed high-resolution imagery provider | `frontend/features/my-land/map/basemaps.ts` | no (unset: EOX is used) |
| `NEXT_PUBLIC_LAND_HIRES_ATTRIBUTION` | [My Land] HTML attribution for that provider; both must be set | same | no |
| `NEXT_PUBLIC_LAND_HIRES_MAXZOOM` | [My Land] provider max zoom, default 19 | same | no |
| `CORS_ORIGINS` | API CORS list | `backend/app/core/config.py` | no |
| `CORS_ORIGIN_REGEX` | API CORS regex | same | no |
| `NATIONAL_CACHE_TTL` | National cache seconds | same | no |
| `WATER_CACHE_TTL` | Water cache seconds | same | no |
| `WARM_CACHE_ON_STARTUP` | Background warm-up | same | no |
| `PORT` | Container port | `backend/Dockerfile`, `frontend/Dockerfile` | set by host |
| `CURL_CA_BUNDLE`, `SSL_CERT_FILE`, `GDAL_*` | Geo build only | `tools/geo/build_geo_assets.py` | no |

Template: `.env.example` (does not yet list the `NEXT_PUBLIC_LAND_HIRES_*` names).
Test-script variables (not app config): `BASE_URL`, `SHOT_DIR`, `ONLY`, `QA_NO_SHIM`, `HEADFUL` in `frontend/e2e/my-land.e2e.mjs`.

## 12. Local development

```bash
pip install -r backend/requirements-dev.txt     # API + tests
cd frontend && npm ci && cd ..                  # use npm ci, not npm install (see KNOWN_ISSUES K-12)
npm run dev                                      # uvicorn :8000 (--reload) + next dev :3000
# My Land: http://localhost:3000/my-land  (works without the backend; the nav status needs it)
cd frontend && npm test                          # vitest, 163 tests
cd frontend && npm run typecheck && npm run lint
npm run legacy                                   # streamlit run app.py (:8501)
docker compose up --build
```

Map tiles, the OpenFreeMap style and Nominatim are loaded directly by the browser, so local
development needs outbound HTTPS to `tiles.maps.eox.at`, `tiles.openfreemap.org` and
`nominatim.openstreetmap.org`.

## 13. Diagrams

### System context

```mermaid
flowchart LR
  user([Browser user])
  subgraph Vercel["Vercel (frontend/)"]
    next["Next.js 16 app\nStageHost + pages"]
    myland["/my-land workspace\nMapLibre + Terra Draw"]
    geo["/geo static assets"]
  end
  idb[("IndexedDB\ndala-my-land\n(on the user's device)")]
  subgraph Render["Render (backend/Dockerfile)"]
    api["FastAPI /api/v1\n+ TTL cache"]
    core["energy_dashboard/"]
    pkg[("data/*.csv")]
  end
  subgraph Ext["Public upstreams (no keys)"]
    owid["OWID energy CSV"]
    wb["World Bank API"]
    om["Open-Meteo Flood API (GloFAS)"]
  end
  subgraph MapProv["Map providers (browser direct, no keys)"]
    eox["EOX tiles\nS2 cloudless 2025 + labels"]
    ofm["OpenFreeMap liberty\nstyle, tiles, glyphs"]
    nom["Nominatim search"]
  end
  streamlit["Streamlit Cloud\napp.py (legacy)"]
  user -->|HTTPS| next
  user --> myland
  myland --> idb
  myland --> eox
  myland --> ofm
  myland -->|search text on submit| nom
  myland --> geo
  next -->|rewrite /api/v1/*| api
  next --> geo
  api --> core --> pkg
  core --> owid
  core --> wb
  core --> om
  streamlit --> core
```

### My Land components and data flow

```mermaid
flowchart TB
  page["app/my-land/page.tsx"] --> ws["MyLandWorkspace"]
  ws --> parts["parts.tsx\nFieldForm, PlaceSearch, Dialog, DeviceNotice"]
  ws --> useLand["useLand()"]
  ws -->|next/dynamic ssr:false| lm["LandMap (forwardRef)"]
  lm --> ctrl["LandMapController"]
  ctrl --> ml["maplibre-gl Map"]
  ctrl --> td["TerraDraw + MapLibre adapter"]
  ctrl --> bm["basemaps.ts getBasemap()"]
  ctrl -->|onPointer / onView| live["live store\n(useSyncExternalStore)"]
  live --> info["InfoStrip, LiveCompass"]
  ctrl -->|onDrawFinish / onDraftChange / onModeChange| ws
  parts -->|query| search["search.ts searchPlaces()"]
  search --> coords["lib/land/coords.ts\nparseCoordinateQuery"]
  search -->|if not coordinates| nom[("Nominatim")]
  ws --> geom["lib/land/geometry.ts\nvalidateBoundary, measurePolygon"]
  ws --> gj["lib/land/geojson.ts\nimport / export"]
  useLand --> repo["getLandRepository()"]
  repo --> idbRepo["createIndexedDbRepository()"]
  repo -.fallback.-> mem["createMemoryRepository()"]
  idbRepo --> idb[("IndexedDB dala-my-land")]
  useLand --> geom
```

### Workspace state machine (`panel` × map `mode`)

```mermaid
stateDiagram-v2
  [*] --> Idle
  Idle: Idle (panel none, mode idle)
  Drawing: Drawing (mode drawing)
  Register: Register (panel register)
  DraftEdit: Adjusting draft (panel register, mode editing)
  Details: Details (panel details)
  EditDetails: Edit details (panel edit-details)
  EditBoundary: Edit boundary (panel edit-boundary, mode editing)

  Idle --> Drawing: Add field
  Drawing --> Register: polygon finished (onDrawFinish)
  Drawing --> Idle: Cancel / Escape
  Register --> DraftEdit: Adjust boundary
  DraftEdit --> Register: Done editing (form kept)
  Register --> Details: Save succeeded
  Register --> Register: Save failed (error shown, new farm rolled back)
  Register --> Idle: Cancel (draft deleted)
  Idle --> Details: select field (list or map)
  Details --> Idle: close / click empty map / delete confirmed
  Details --> EditDetails: Edit details
  EditDetails --> Details: Save / Cancel
  Details --> EditBoundary: Edit boundary
  EditBoundary --> Details: Save succeeded
  EditBoundary --> EditBoundary: Save failed (edits kept on map)
  EditBoundary --> Details: Cancel / Escape / not started within 1.5 s
```

## 14. Version 2 audit and migration notes

This section preserves the content of the earlier "Version 2 architecture and migration notes".
Version 2 replaced the Streamlit interface with a Next.js frontend and a FastAPI backend. The
analysis itself is unchanged: both the new API and the legacy Streamlit app import the same
`energy_dashboard/` package, so every number comes from the same code.

### 14.1 Audit of the existing app (v2, "Phase 1" of the v2 rebuild)

| Area | Module | What it does | Where it lives in v2 |
| --- | --- | --- | --- |
| National electricity | `energy_dashboard/data_sources.py` | Loads OWID (live) with a packaged fallback, merges World Bank access and population, derives gap, residual, hydro share | Unchanged, served by `GET /electricity/balance` |
| Regional electricity | `data_sources.py` + `data/regional_useful_supply_2024.csv` | Official 2024 useful supply by ПЭС, population mapping, per-capita and share | `GET /electricity/regions` |
| Monthly history and forecast | `energy_dashboard/forecasting.py` | Annual → monthly with fixed weights, Holt-Winters, scenario multipliers, `forecast_from_month` | `GET /electricity/forecast` |
| Security index, rules, actions | `energy_dashboard/policy.py` | 35/20/20/25 index, policy thresholds, briefing text, scenario comparison | `GET /electricity/risk` |
| PDF briefing | `energy_dashboard/reporting.py` | ReportLab executive briefing | `GET /electricity/briefing.pdf` (disabled on fallback data, as before) |
| Water | `energy_dashboard/water.py` | GloFAS via Open-Meteo with snapshot fallback, anomalies, growing seasons, carry-over correlation, Toktogul reports | `GET /water/flow`, `/water/seasons`, `/water/carryover`, `/water/reservoirs` |
| Helpers in `app.py` | `ensure_national_metrics`, `dry_season_streak` | Derived columns, dry-season streak | Moved unchanged to `energy_dashboard/derived.py`; `app.py` now imports them |
| Streamlit UI | `app.py`, `ui.py`, `story.py` | Pages, Plotly charts, CSS scroll scene | Legacy only. Replaced by the Next.js frontend |

No formula, threshold, weight or data source was changed in v2. The only code moved was the two
helpers above, verbatim.

### 14.2 Why the Streamlit app stays at the repository root

The v2 brief suggested a `/legacy` folder. The Streamlit app stays at the repository root on
purpose: Streamlit Community Cloud runs `app.py` from the root, so moving it would break the
Streamlit deployment. It can be moved once the new deployment is verified and the Streamlit app is
retired.

### 14.3 API (v2)

All routes are under `/api/v1`. OpenAPI docs at `/docs`. Full reference: `docs/API_REFERENCE.md`.

| Route | Returns |
| --- | --- |
| `GET /overview` | Headline indicators with period and kind |
| `GET /water/flow` | Monthly modelled flow, same-month normal, p10–p90, anomaly |
| `GET /water/seasons` | April–September means, anomaly, dry/wet class, streak |
| `GET /water/reservoirs` | Toktogul volumes quoted by officials, with links |
| `GET /water/carryover` | Previous-summer flow vs hydropower, r, n, fit line |
| `GET /electricity/balance` | Annual production, use, mix, trade, gap, residual |
| `GET /electricity/forecast?scenario=&months=` | Estimated history + forecast with range and peaks |
| `GET /electricity/risk?scenario=` | Index, components, rules, briefing, actions, scenario comparison |
| `GET /electricity/briefing.pdf?scenario=` | Executive PDF (503 while fallback data is in use) |
| `GET /electricity/regions` | 2024 regional supply with derived per-capita and share |
| `GET /geography` | Power plants (WRI GPPD), GloFAS cell, Toktogul summary |
| `GET /status`, `GET /sources` | Per-source state, reporting periods, cache times; source catalogue |
| `GET /exports/{dataset}.csv` | `national`, `regional`, `river-flow`, `growing-seasons`, `toktogul` |

Every analytical response has `meta`: `sources`, `units`, `reporting_period`, `retrieved_at`,
`method`, `kind` (measured / modelled / derived / reported / forecast / mixed / estimated) and
`availability` (live / fallback / snapshot / packaged / unavailable). The UI shows these next to each chart.

Caching: national data for 1 h, river flow for 6 h (configurable), warmed in the background at
startup. Forecasts are memoised per (data version, scenario, months, start month).

### 14.4 Frontend (v2)

**Persistent map.** `components/stage/StageHost.tsx` renders one fixed WebGL canvas for the whole
session. Pages place `<StageSlot preset="…">` elements where the map should appear; the host tracks
the active slot's rectangle every frame and eases between slots, so the map travels from full screen
(story) to a grid cell (Overview), an inset (Analytics) or a page section (Water, Electricity). When
no slot is visible the render loop stops drawing.

**Scene.** `scene/` draws the Copernicus DEM as a displaced mesh with a custom shader (baked
hillshade, contour lines from elevation, graticule, glacier/cropland/water masks from a data texture),
a DEM-derived drainage network with animated flow, the Naryn trace (Natural Earth), Toktogul, WRI
power plants, oblast outlines and supply arcs. Every layer is a 0–1 intensity blended per frame.

**Story.** Scroll position maps directly to a continuous progress value between chapter centres (no
scroll hijacking). The camera follows a Catmull-Rom path through seven keyframes and layer
intensities interpolate between chapter states, so scrolling back reverses everything.

**View switching.** Explore, Overview and Analytics are one component tree. Shared elements carry the
same `data-flip-id` in every layout; GSAP Flip records them before the switch and animates them into
their new positions. Scenario, horizon, year range, selected analysis and map selection live in one
store and survive every switch.

**Fallbacks.** No WebGL, or "2D map" in Settings, swaps the canvas for an SVG map drawn from the same
vectors over the same hillshade. Reduced motion removes camera easing, flowing rivers and number
animation. Charts and pages work without the 3D map.

### 14.5 Changes in behaviour introduced by v2

- Nothing in the model changed. The Security Index, thresholds, scenarios and forecast are identical.
- The 3D model and its animations are new. Every visual is labelled as measured, modelled, reported,
  derived, forecast or illustrative (`components/ui` `KindBadge`).
- New derived views, computed in the browser from API data: the seasonal heatmap, the Sankey of annual
  flows, and "Other generation" = production − hydro − fossil (labelled derived).
