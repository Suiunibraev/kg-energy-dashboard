# Project context

## What DALA is

DALA is a public, evidence-first intelligence site about water, energy and agriculture in the Kyrgyz
Republic. It was previously called "Kyrgyzstan Water & Energy Intelligence" (and before that the
"Kyrgyzstan Energy Intelligence Dashboard"). The repository is still named `kg-energy-dashboard`, and
the site title in `frontend/app/layout.tsx` still reads "Kyrgyzstan · Water & Energy Intelligence";
the DALA name currently appears in the My Land workspace ("DALA · Field mapping"), the IndexedDB name
(`dala-my-land`) and the export schema (`dala.fields.v1`). The meaning of the name is not recorded in
the repository.

- **Owner:** Suiun (GitHub `Suiunibraev`). Repository: `Suiunibraev/kg-energy-dashboard`.
- **Production:** `https://kg-energy-dashboard.vercel.app` serves `main` (per the lead engineer). The
  legacy Streamlit app is at `https://kg-energy-dashboard.streamlit.app/` (README).
- **Current work:** Phase 1 "My Land" on branch `feature/my-land` (not merged, not deployed).

## Purpose and users

| Layer | What it does | Intended users |
| --- | --- | --- |
| Electricity | National balance, demand forecast with scenarios, Energy Security Index, regional supply, PDF briefing | Ministry staff, analysts (from `docs/MINISTRY_ONE_PAGER.md` and README) |
| Water & Agriculture | Modelled Naryn river flow anomalies, April–September growing seasons, Toktogul reports, carry-over to hydropower | Analysts, agricultural audiences |
| My Land (Phase 1) | A farmer draws or imports field boundaries on satellite imagery and gets geodesic areas; data stays on their device | Farmers and agronomists |

The site is a transparent planning prototype, not an official methodology or a dispatch system
(README).

## Project rules (apply to all work)

- All data must be real and sourced. Never invent figures, test results or farmer quotes.
- Every number is labelled by kind (measured, modelled, derived, reported, forecast, estimated) and
  availability (live, fallback, snapshot, packaged).
- Keep scope small and honest: unverified or unavailable analysis is shown as "not available yet",
  never as a value.
- Field boundaries are personal data: in Phase 1 they never leave the user's device.
- No secrets in the repository; configuration by environment variable names (see `docs/ARCHITECTURE.md` §11).
- Branch names must not contain "claude" (owner's request).

## Current state in one paragraph

`main` (commit `1c04758`) holds version 2: a Next.js 16 frontend with a 3D terrain story and charts,
and a FastAPI backend serving the shared `energy_dashboard/` analysis; the legacy Streamlit app still
runs from the repo root. Branch `feature/my-land` adds Phase 1, a full-screen field-mapping workspace
at `/my-land` built with MapLibre GL 6 and Terra Draw, with geodesic WGS 84 measurement
(GeographicLib), browser-local IndexedDB storage, GeoJSON import/export and Nominatim search. It is
IMPLEMENTED: 163 unit tests, typecheck, lint and build pass; the first browser QA run (on `8f72ee4`)
passed 20 of 22 checks, both failures and all "must fix" review findings are fixed in the working
tree, and the e2e re-run result is recorded in `docs/TESTING.md` §6. It awaits owner acceptance.

## Phases

| Phase | Name | Status |
| --- | --- | --- |
| 0 | Existing infrastructure | IMPLEMENTED |
| 1 | Interactive agricultural mapping | IMPLEMENTED, pending owner acceptance |
| 2 | Satellite imagery and vegetation analysis | NOT STARTED (interfaces only) |
| 3 | Historical environmental intelligence | NOT STARTED |
| 4 | Weather and drought monitoring | NOT STARTED |
| 5 | Database and user accounts | NOT STARTED |
| 6 | Multilingual accessibility and distribution | NOT STARTED |
| 7 | Machine learning and forecasting | NOT STARTED |
| 8 | Real-world agricultural validation | NOT STARTED |

Details: `docs/ROADMAP.md`.

## Where to read next

| Question | Document |
| --- | --- |
| Full handoff for a new engineer or reviewer | `docs/HANDOFF.md` |
| How it is built | `docs/ARCHITECTURE.md` |
| What exists and how it was verified | `docs/DEVELOPMENT_STATUS.md` |
| Why it was built this way | `docs/DECISIONS.md` |
| Formulas and tolerances | `docs/MATHEMATICS.md` |
| Data and map providers, licences | `docs/DATA_SOURCES.md` |
| API endpoints (implemented and proposed) | `docs/API_REFERENCE.md` |
| How to test, and results | `docs/TESTING.md` |
| Open problems | `docs/KNOWN_ISSUES.md` |
| History | `docs/CHANGELOG.md` |
| Deployment steps | `docs/DEPLOYMENT.md` |
| 3D geodata | `docs/GEO_DATA.md` |

## Glossary

| Term | Meaning |
| --- | --- |
| Field | One land parcel with a single polygon boundary and attributes (`Field` in `lib/land/types.ts`) |
| Farm | A named group of fields |
| Boundary | GeoJSON Polygon, `[longitude, latitude]` WGS 84, closed, counter-clockwise exterior, no holes |
| Geodesic area | Area on the WGS 84 ellipsoid with edges as geodesics (GeographicLib) |
| Basemap | Background map (satellite mosaic or standard map); visual only, never measurement data |
| L2A | Sentinel-2 Level-2A surface reflectance; the planned Phase 2 analytical product |
| SCL | Sentinel-2 L2A scene-classification layer used for cloud masking |
| NDVI / NDMI | Normalised difference vegetation / moisture index (Phase 2, not implemented) |
| ПЭС | Regional electricity distribution company territories used in the regional supply data |
| GloFAS | Global Flood Awareness System modelled river discharge (via Open-Meteo) |
