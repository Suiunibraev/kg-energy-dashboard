# Project context

## What DALA is

DALA is a public, evidence-first intelligence site about water, energy and agriculture in the Kyrgyz
Republic. Its public site is named "Kyrgyzstan Water & Energy Intelligence" (before that the
"Kyrgyzstan Energy Intelligence Dashboard"). The repository is still named `kg-energy-dashboard`, and
by the owner's decision of 2026-12-20 the site keeps that descriptive name and adds "by DALA" (wording in
`frontend/lib/brand.ts`; DECISIONS D-BRAND-01); the DALA name also appears in the My Land workspace, the IndexedDB name (`dala-my-land`), the export schema
(`dala.fields.v1`) and the API schema names (`dala.observation.v2`, `dala.waterbalance.v2`). The meaning
of the name is not recorded in the repository.

*Updated 2026-12-20 against `main` at `e49a6f6`; merge states refreshed 2026-12-22 at `5004c8b`. Earlier versions of this page described Phase 1 only.*

- **Owner:** Suiun (GitHub `Suiunibraev`). Repository: `Suiunibraev/kg-energy-dashboard`.
- **Production:** `https://kg-energy-dashboard.vercel.app` (Vercel frontend, Render API `kg-energy-api`)
  deploys from `main`. On 2026-12-20 the Vercel production deployment was on `e49a6f6` and the API
  reported `engineVersion` `dala-fa-0.2.0` and `waterBalanceSchema` `dala.waterbalance.v2`
  (`docs/DEPLOYMENT.md`). On 2026-12-22 the API reported engine `dala-fa-0.2.1`. The legacy Streamlit app is at `https://kg-energy-dashboard.streamlit.app/`.
- **Merged to `main`:** pull requests #3–#36, #38, #39 and #42 (Phases 0–8 as described below, the engineering tooling, the
  setup and review protocol, the browser-check fixes, the documentation audit, the pilot plan, the mathematics
  verification, the "by DALA" name, ECMWF weather and the ERA5 baseline).
- **Open:** check GitHub; this line is not kept current.
- **Review:** a separate fresh Claude thread per pull request (`docs/TARGET_ENVIRONMENT.md` §1.1).
  ChatGPT was the reviewer until 2026-12-20.

## Purpose and users

| Layer | What it does | Intended users |
| --- | --- | --- |
| Electricity | National balance, demand forecast with scenarios, Energy Security Index, regional supply, PDF briefing | Ministry staff, analysts (from `docs/MINISTRY_ONE_PAGER.md` and README) |
| Water & Agriculture | Modelled Naryn river flow anomalies, April–September growing seasons, Toktogul reports, carry-over to hydropower | Analysts, agricultural audiences |
| My Land | A farmer draws or imports field boundaries on satellite imagery and gets geodesic areas; data stays on their device | Farmers and agronomists |
| Field analysis | For a saved field, on request: Sentinel-2 vegetation and moisture indices, earlier seasons, weather and reference evapotranspiration, 30-day rain (its comparison with past years is withheld, KNOWN_ISSUES WX-12), a soil prior and a root-zone water balance with irrigation scenarios. Estimates, not field-validated | Farmers and agronomists |
| Pilot and evaluation tools (offline) | Capture pilot records with consent and pseudonyms; score forecasts against measurements. No pilot has been run | The field team and engineers |

The site is a transparent planning prototype, not an official methodology or a dispatch system
(README).

## Project rules (apply to all work)

- All data must be real and sourced. Never invent figures, test results or farmer quotes.
- Every number is labelled by kind (measured, modelled, derived, reported, forecast, estimated) and
  availability (live, fallback, snapshot, packaged).
- Keep scope small and honest: unverified or unavailable analysis is shown as "not available yet",
  never as a value.
- Field boundaries are personal data. They stay on the user's device; one is sent to the API only when
  the user agrees to an analysis, and it is not stored or logged. Cloud sync is off by default.
- No real-world accuracy claim without independent field observations. Synthetic results are labelled
  and never counted as evidence.
- Experimental optimisation and cloud sync stay off by default.
- Nothing is merged or deployed without the owner's authorization.
- No secrets in the repository; configuration by environment variable names (see `docs/ARCHITECTURE.md` §11).
- Branches opened by Claude project threads are named `claude/…` by the platform. (An earlier owner
  request, recorded here on 2026-12-18, asked for branch names without "claude"; the platform does not
  allow that for thread branches.) Commits and pull requests carry no Claude attribution lines.

## Current state in one paragraph

`main` (`e49a6f6`, 2026-12-20) holds a Next.js 16 frontend with a 3D terrain story, charts and the
`/my-land` field workspace (MapLibre GL 6, Terra Draw, geodesic WGS 84 measurement, IndexedDB storage,
GeoJSON import and export, interface in English, Russian and Kyrgyz), and a FastAPI backend serving the
shared `energy_dashboard/` analysis plus field analysis (`backend/app/fieldanalysis/`). An optional
account store (`backend/app/land/`) exists behind a development flag and cannot be deployed yet. Pilot
capture and forecast evaluation are offline tools with no real data. The legacy Streamlit app still runs
from the repository root. Test counts and commands are in `docs/TESTING.md`; per-phase status is in
`docs/DEVELOPMENT_STATUS.md`.

## Phases

| Phase | Name | Status on `main` (2026-12-20) |
| --- | --- | --- |
| 0 | Existing infrastructure | IMPLEMENTED, TESTED |
| 1 | Interactive agricultural mapping (My Land) | IMPLEMENTED, TESTED, deployed |
| 2 | Satellite imagery and vegetation analysis | IMPLEMENTED, TESTED, deployed. Not field-validated |
| 3 | Historical environmental intelligence | IMPLEMENTED, TESTED (same-window history and trend). Not field-validated |
| 4 | Weather and drought monitoring | IMPLEMENTED, TESTED (weather, ET₀, water balance; dry-period percentile withheld, KNOWN_ISSUES WX-12). Not field-validated |
| 5 | Database and user accounts | IMPLEMENTED behind a development flag, off by default. Not deployable: no provider, database or privacy policy chosen |
| 6 | Multilingual accessibility and distribution | IMPLEMENTED for My Land and field analysis. Russian and Kyrgyz are unreviewed drafts |
| 7 | Machine learning and forecasting | Evaluation pipeline IMPLEMENTED. No ground truth, no trained model, no accuracy result |
| 8 | Real-world agricultural validation | Preparation IMPLEMENTED (protocol, capture tools). No field session held |

"Deployed" means the code is on `main`, which production deploys from; see `docs/DEPLOYMENT.md` for what
was actually observed live. Details: `docs/ROADMAP.md`.

## Where to read next

| Question | Document |
| --- | --- |
| Index of every document | `docs/README.md` |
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
| L2A | Sentinel-2 Level-2A surface reflectance; the analytical product used by field analysis |
| SCL | Sentinel-2 L2A scene-classification layer used for cloud masking |
| NDVI / NDMI | Normalised difference vegetation / moisture index from Sentinel-2 L2A (`backend/app/fieldanalysis/indices.py`). An indicator of canopy state, not a measurement of root-zone soil moisture |
| ET₀ / ETc | Reference and crop evapotranspiration (FAO-56 Penman-Monteith; ETc = Kc × ET₀) |
| TAW / RAW | Total and readily available water in the root zone (mm) |
| Depletion | Water missing from the root zone relative to field capacity (mm) |
| Fixture backend | The real API with providers replaced by recorded and synthetic data, for browser tests (`scripts/fieldanalysis/fixture_backend.py`) |
| ПЭС | Regional electricity distribution company territories used in the regional supply data |
| GloFAS | Global Flood Awareness System modelled river discharge (via Open-Meteo) |
