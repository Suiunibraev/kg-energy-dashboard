# Deployment

*Updated 2026-12-22 against `main` at `d89fe6c`.* Nothing here touches the Streamlit deployment; `app.py`
keeps working as before. Nothing is deployed without the owner's authorization. Vercel builds production
from `main` automatically (observed below), so **a merge to `main` is a production release** of the
frontend. Render is understood to do the same for the API; its deployed commit was not read.

## Live-test fixes (Entry L1, draft, not merged)

**Page first is better; either order is safe.** (A merge starts both, and which finishes first was not measured.) No schema name or engine version changes, only added fields and status values.
An old page shows a new status as plain English words ("no clear scene in checked passes"), also in Russian and Kyrgyz; a new page that gets an old answer without
counts says that there may be images that were not checked. The tested pairs are in REVIEW_HANDOFF Entry L1. After the merge, on
production with a fictional field: run one analysis and read `search.passesFound`, `passesChecked` and `allPassesChecked`, and time
`/soil` three times (KNOWN_ISSUES LT-02). Rollback: revert the merge; nothing is stored on the server.

## After PRs #25 to #32 merged (2026-12-22)

The production status endpoint reports engine `dala-fa-0.2.1`, `"rasterReady":true` and `"weatherSource":"ecmwf"`
(read 03:13 UTC). Remaining steps, all below: the first `weather-ingest` run (by hand, or 21:40 UTC), then one
analysis of a fictional field; the owner's `CDS_API_KEY` secret, then the first `weather-baseline` run.

## What was live on 2026-12-20 (observed read-only, before those merges)

| Check | Result |
| --- | --- |
| `curl -s https://kg-energy-dashboard.vercel.app/api/v1/fields/analysis/status` | `"engineVersion":"dala-fa-0.2.0"`, `"waterBalanceSchema":"dala.waterbalance.v2"`, `"experimentalOptimizer":false` |
| `https://kg-energy-dashboard.vercel.app/my-land` | HTTP 200 |
| Vercel production deployment (read through the Vercel connector) | state READY, branch `main`, commit `e49a6f6` (the merge of PR #17) |

This shows that the v2 field-analysis backend is running and reachable through the Vercel rewrite, and
that `shapely` and `pyproj` built on Render (the API imports them at start). The frontend runs `main` at
`e49a6f6`; the API's commit is unknown beyond its version strings. No analysis was run on production: `rasterio` is imported only when a scene
is read, so the satellite path on Render is still unverified (KNOWN_ISSUES FA-06, ENV-04). The v2 rollout
described below is therefore complete as far as the version check in step 2; step 3 has not been done.

### Field analysis run on production (2026-12-20, `main` `b40ddbb`)

One analysis of a fictional field: soil and water balance answered 200; `/observations` and `/history`
answered 500 (`rasterio` could not load in the image, KNOWN_ISSUES PROD-01); `/weather` answered 503
(Open-Meteo quota, PROD-02). So the v2 backend was never fully working on production. PR #24 fixes the
image. Details: REVIEW_HANDOFF Entry F1.

After PR #24 is deployed (backend only; no frontend change, `rasterReady` is additive). **Merging PR #24
is the deploy:** the Render service deploys every commit to `main` automatically. If Render's build fails
the self-check, the build stops and the previous deploy (with the satellite fault) stays live.

1. `curl -s https://kg-energy-dashboard.vercel.app/api/v1/fields/analysis/status` must show
   `"rasterReady":true`. A response without the field is the old image; `false` means the image is broken.
2. Run one analysis of a fictional field on `/my-land` and record the times of `/observations` and
   `/history` (FA-06). Weather may still be unavailable (PROD-02).
3. Rollback: redeploy the previous Render deploy. It is no worse than before the fix (satellite already fails).

Done on 2026-12-20: #24 merged as `26ec3a9`, Render deploy `dep-dcjup4tbedkc73bkkp2g` live about 80 s later,
`"rasterReady":true`, and the analysis ran (HANDOFF "Current state").

### ECMWF weather tiles (PR #29, merged 2026-12-22)

Order: the merge deploys the backend (Render) and the frontend (Vercel); the backend works before any tile
exists, because it falls back to Open-Meteo (`fallbackFrom.reason` `unreachable`). Compatibility: the
response keeps `dala.weather.v1` and only adds optional fields, so an old page still renders ECMWF weather, but
its hard-coded source line says "Weather data by Open-Meteo.com" (wrong attribution) until the browser loads the
new page; Vercel and Render deploy the same merge within minutes, so this affects tabs left open across the
deploy. The new page reads `source.attribution` and falls back to the old wording when an old backend omits it.

1. After the merge, start the first ingest by hand: GitHub → Actions → **weather-ingest** → **Run workflow**
   (or wait for 21:40 UTC). The first run backfills about 62 days (about 2 minutes in the container's test).
   It creates the `weather-data` pre-release; it pushes nothing to any branch, so it deploys nothing.
2. `curl -s https://kg-energy-dashboard.vercel.app/api/v1/fields/analysis/status` must show
   `"weatherSource":"ecmwf"` (the setting) and, after one weather request, `"weatherLast"` with
   `"source":"ecmwf"` and the model run (what that process actually used; a `fallbackReason` says why not).
3. Run one analysis of a fictional field on `/my-land`. The weather section's source line must name ECMWF,
   a model run and the field height it was adjusted to (Copernicus DEM read from Render: new outbound host
   `copernicus-dem-90m.s3.amazonaws.com`); a response with `fallbackFrom` means the tiles were not read (its `reason` says why).
4. Rollback: set `DALA_WEATHER_SOURCE=openmeteo` on the Render service (an owner action), or revert the
   merge. Stale tiles need no action: after 2 days the backend falls back on its own.

## Farmer app (2026-12-22)

The app is not deployed by Vercel or Render. Its analysis needs a backend that accepts `capacitor://localhost`
(`backend/app/core/config.py`; it does not depend on `CORS_ORIGINS`). Order: deploy the backend, then install the
app. Build steps: [`MOBILE_APP.md`](MOBILE_APP.md).

## Local

```bash
bash scripts/dala/bootstrap.sh    # or: pip install -r backend/requirements-dev.txt -r requirements-dev.txt
                                 #     and (cd frontend && npm ci)
npm run dev                      # or: make dev, or ./scripts/dev.sh
```

Web on http://localhost:3000, API docs on http://localhost:8000/docs.
`docker compose up --build` does the same in containers.

## Backend (FastAPI)

Any Python host works. The repo includes a Render Blueprint (`render.yaml`, free plan):

1. In Render, New → Blueprint → pick this repository. It builds `backend/Dockerfile` from the repo root.
2. Set `CORS_ORIGINS` to your Vercel domain if the browser calls the API directly (not needed with the rewrite below).
3. Health check: `/health`. Free instances sleep when idle; the first request after a sleep takes ~30–60 s while upstream data loads.

Alternatives: Fly.io, Railway or Google Cloud Run with the same Dockerfile. The API needs
outbound HTTPS to `raw.githubusercontent.com` (OWID), `api.worldbank.org` and
`flood-api.open-meteo.com`. If any is unreachable it falls back to packaged data and says so in
`/api/v1/status`. Field analysis also needs `earth-search.aws.element84.com`,
`e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com`, `api.open-meteo.com`,
`archive-api.open-meteo.com` and `rest.isric.org`; when one is unreachable the affected section of the
analysis reports "unavailable" and the others continue. There is no fallback data for field analysis.

## Frontend (Vercel)

1. Import the repository in Vercel and set **Root Directory** to `frontend`.
2. Add the environment variable `BACKEND_URL` = your API URL (for example `https://kg-energy-api.onrender.com`).
3. Deploy. The browser calls `/api/v1/*` on the Vercel domain and Next.js forwards it to the backend, so no CORS setup is needed.

## River flow without dry and wet labels (2026-12-22, HY-01)

Neither order breaks a page; **backend first** is better, because the new page repeats the old API's wording until the
backend deploys (second row). If both deploy from `main` by themselves, the page usually finishes first and this lasts
until Render is live. Tested in Chromium on `/water`, `/methodology` and the home story, with the packaged data and no
page errors:

| Page | API | Result |
| --- | --- | --- |
| new | new | no labels, no count |
| new | old (`bb48d7e`) | no labels in charts, readings or figures. Under the charts the old API's text still shows ("Dry/wet = more than 20% below/above", "read it as wetter or drier than usual"), beside the new warning, and the "Full CSV" has no `flow_basis` column |
| old (`bb48d7e`) | new | works as before and still shows its labels. Its "in a row" figure shows a dash |

The new API keeps sending `classification` and `threshold_pct` because without them the old page would say "Seasons
more than 20% below average: none", which is false. Once the new page is live and older tabs have had time to close,
remove the deprecated fields in a small follow-up (KNOWN_ISSUES HY-01). Rollback: redeploy either side alone. The
Streamlit app deploys by itself from `main`.

## Rolling out field analysis v2 (PRs #12–#16, 2026-12-19)

The frontend from PR #12 onward shows water balances only for `dala.waterbalance.v2`; the backend on main
before that answers `dala.waterbalance.v1`. Tested combinations (fixture backend, Chromium):

| Frontend | Backend | Result |
| --- | --- | --- |
| main `aec9887` | main | works (current production) |
| main `aec9887` | v2 | field-analysis e2e 6/6; the old page ignores the new fields (no worse than today) |
| v2 | main (v1) | other sections work; water balance shows "on a different version … try again later" (`service_version`) |
| v2 | v2 | all suites pass |

So either order is safe, and **backend first** avoids the message entirely:

1. Merge in the order in `docs/REVIEW_HANDOFF.md` (latest entry). If Vercel and Render both deploy from
   `main` automatically, the Vercel build usually finishes first and the water balance shows the version
   message until Render is live; nothing wrong is displayed.
2. Check the backend: `curl -s https://<render-host>/api/v1/fields/analysis/status` must show
   `"waterBalanceSchema":"dala.waterbalance.v2"` and `"engineVersion":"dala-fa-0.2.0"`. A v1 backend
   has no `waterBalanceSchema` and shows `dala-fa-0.1.0`.
3. (Since PR #24, first confirm `"rasterReady":true` in the same response.) Then check the site: open `/my-land`, run one analysis, and confirm the "Root-zone water" section shows
   numbers, not "Unavailable".
4. Rollback: redeploy the previous Render image and Vercel deployment together; a v2 page with a v1
   backend degrades to the version message, never to wrong numbers.

The Render build of the new backend dependencies (rasterio, shapely, pyproj) has not been verified
(KNOWN_ISSUES FA-06). Vercel PR previews call the production backend, so until it is v2 they show the
version message in the water-balance section; that is expected.

## Ranges for the watering date and amount (2026-12-22, draft)

No new environment variable, dependency or stored data. `PLAN_SCHEMA` and `ENGINE_VERSION` are unchanged. **Preferred order:
backend first, then the page.** Both mixed states were run with real builds of both sides again after the separate review (REVIEW_HANDOFF Entry U1):

- Old page, new backend: the page does not ask, the answer is as before.
- New page, old backend: the option is refused with 422 and the page asks again without it, so each analysis costs one more
  request until the backend is updated, and the page shows the single date with a line calling it a rough estimate.

Check after release: one analysis with a stated soil water at the start shows a date range or "cannot tell yet".
A result saved on a device before the release keeps its single date until the field is analysed again.
Rollback: revert the merge; either side can be rolled back alone. Load: each range takes more
processor time and memory, so ranges are limited to one at a time to protect memory. In a rush some water balances go out without
a range (`busy`). Ranges have their own place and
queue (`RANGES` in `fields.py`), so they do not use up the places for water balances (DECISIONS D-API-01).

## Engine 0.2.1, longwave limit (PR #27, merged 2026-12-22)

Backend only. The response shape and `dala.waterbalance.v2` are unchanged, so either deployment order works:
the old page reads the new backend and the new backend serves the old page. After Render deploys, `/status`
reports `engineVersion` `dala-fa-0.2.1`; a different value means the backend has not been updated. Values
change only on days with Rs/Rso < 0.3 (flag `rs_rso_below_0.3_limited`). Rollback: revert the merge; nothing
is stored server-side. Pilot snapshots record the engine version, so results from both versions stay
distinguishable. Stale cache: the page's local cache key still names `dala-fa-0.2.0`, so a result a device
cached before the backend update is shown again until that field's inputs change (KNOWN_ISSUES FA-22). Only
overcast days differ, so the effect is small, but it is real until the frontend constant is updated.

Update 2026-12-22 (FA-22): the page now names `dala-fa-0.2.1`, and CI requires the page and backend versions to
match. Either deployment order still works. If the page updates first, an answer from the old backend is shown
when it arrives but is not shown again after the panel is reopened; the grower runs the analysis again.
Exception, if the backend changes over in the middle of one analysis: the page passes the ET₀ from `/weather` to
`/water-balance`, and `/weather` names no engine version, so a balance labelled with the new engine can hold ET₀
from the old one and is kept (KNOWN_ISSUES FA-22).
Rolling back only the backend hides saved results in the same way until both are on one version. Until then the
page calls a recent result out of date, and analyzing again shows it once but does not keep it visible.

## API request limits (2026-12-22)

Backend only; no variable and no order to follow. Old and current pages work with both backends: the responses are
unchanged and the page already handles `busy`. After the deploy, check `/health` and run one analysis of a fictional
field. To roll back, redeploy the previous backend commit.

## Previews and staging (2026-12-20)

There is no deployed staging backend (`docs/TARGET_ENVIRONMENT.md` §4). Behaviour is checked by the CI
browser job against the fixture backend; a Vercel preview is for appearance only. `BACKEND_URL` should be
set for Production only, so a preview cannot reach the production API. As of 2026-12-20 it is still set
for both (KNOWN_ISSUES ENV-01).

### Past-years comparison withheld (KNOWN_ISSUES WX-12)

Either order works, and no variable or migration is needed. New backend with the old page: the page says that no
long-term comparison is available. New page with the old backend: the page ignores a rank or notice that lacks
`baseline.comparable`, also in results saved on a device. Check after both are live: an analysis of a fictional field
shows the 30-day rain and "DALA does not compare this total with past years", and no percentile. Rollback: revert the
merge; the rank and notice, which are not reliable, then return.

### ERA5 past-years baseline (PR #32, merged 2026-12-22)

The backend reads neither the tiles nor Open-Meteo's archive while the comparison is withheld (KNOWN_ISSUES
WX-12), so building, changing or deleting the baseline changes nothing visible.

1. Owner, once: create a free account at https://cds.climate.copernicus.eu, accept the licence on the ERA5
   time-series dataset page, copy the API key from the profile page, and add it as the repository secret
   `CDS_API_KEY` (Settings → Secrets and variables → Actions). Without it the workflow ends with a warning.
2. After the merge: GitHub → Actions → **weather-baseline** → **Run workflow**. A run stops starting tiles
   after 265 minutes and the daily schedule resumes; the Chuy valley tiles come first. A tile that fails is
   skipped with a warning, the run is marked failed, and the tile is tried again on the next run; finished tiles
   are still published (after a failed build step; behaviour after a job time-out has not been seen yet). Requests
   go to Copernicus one at a time; a rejected one is retried after 1, 5 and 15 minutes. The run stops when two tiles
   in a row are refused, or at once when the key, licence or request is refused; the build log gives the reason and
   the time each request took. Finished points are kept in the Actions cache until their tile is published
   (it drops entries unused for 7 days; they are then requested again). Do
   not start extra runs to go faster (KNOWN_ISSUES WX-11). Nothing is submitted after the 265-minute budget, nor while the
   account has another job, also one started by hand on the Copernicus website. It creates the
   `weather-baseline` pre-release and pushes nothing to any branch.
3. Check: the page and API do **not** change when the tiles appear. The backend does not read them while the
   comparison is withheld (KNOWN_ISSUES WX-12): the weather response has `baseline.status` `withheld`.
   Read `crossCheck` in the release's `manifest.json`: it must be `passed`, with the numbers compared.
   Until a cross-check has passed nothing is published: a run whose cross-check failed, or could not reach
   Open-Meteo, ends red and logs why in the build step (KNOWN_ISSUES WX-08). Do not publish by hand.
4. Rollback: delete the `weather-baseline` release (nothing reads it while the comparison is withheld) or revert
   the merge.

## Backend memory and kept answers (2026-12-22)

Backend only (PRs #38 and #42, merged 2026-12-22). Old and current pages work with it: responses are unchanged. `MALLOC_ARENA_MAX=2` comes
with the image, so nothing is set in Render. After the deploy, check `/health`, open the home page twice, run one
analysis of a fictional field, and compare the memory graph in Render with the days before. To roll back, redeploy the
previous backend commit.

**Fields that stretch too far (PR #45, merged 2026-12-22).** Deploy the frontend first. An older page has no text for the new refusal: Russian and
Kyrgyz readers see only the English words "too spread out", without an explanation (English also shows the server's sentence). A newer page with an
older backend never receives the code. A merge starts both deploys, so an old page can meet the new backend for a short time and
in tabs left open; a reload fixes it and nothing is lost.

## Environment variables

See `.env.example` and `docs/ARCHITECTURE.md` §11. No API keys or paid services are required.

Weather (2026-12-20): `DALA_WEATHER_SOURCE` = `ecmwf` (default; Open-Meteo fallback) or `openmeteo`;
`DALA_WEATHER_STORE_URL` overrides where the tiles are read (default: the `weather-data` release of this
repository; https on `github.com` or GitHub's download hosts only). Production can leave both unset.
`DALA_BASELINE_STORE_URL` does the same for the ERA5 baseline tiles (default: the `weather-baseline`
release). The `weather-baseline` workflow also calls `archive-api.open-meteo.com` once per run for its
cross-check (coordinates of one grid point and dates only). The CDS key is a GitHub Actions secret (`CDS_API_KEY`) and is never set on Render or Vercel.

Production must leave these unset: `DALA_EXPERIMENTAL_OPTIMIZER`, `DALA_EXPERIMENTAL_WINTER_WHEAT`, `DALA_LAND_SYNC`,
`NEXT_PUBLIC_LAND_SYNC`, `DALA_ENV`, `DALA_AUTH_TEST_JWKS`. The first four switch on features that are
off by default by the project's rules; the last two are for tests only.

## Accounts and cloud copy (not deployable yet)

The code is on `main` behind a development flag (`docs/ARCHITECTURE.md` §15.2). Deploying it needs
decisions that have not been made: an identity provider, a managed PostgreSQL with PostGIS, a privacy
policy and consent text (KNOWN_ISSUES P5-01). Until then every `/api/v1/land/*` route answers 503.

## My Land (`/my-land`)

Field mapping needs no new service, secret or variable: it runs entirely in the browser and stores fields
in IndexedDB. The browser must be able to reach `tiles.maps.eox.at`, `tiles.openfreemap.org` and
`nominatim.openstreetmap.org`. To use a keyed high-resolution imagery provider instead of EOX, set
`NEXT_PUBLIC_LAND_HIRES_TILES` and `NEXT_PUBLIC_LAND_HIRES_ATTRIBUTION` (optionally
`NEXT_PUBLIC_LAND_HIRES_MAXZOOM`) in Vercel **before** building; these values are visible in the
browser. Install frontend dependencies with `npm ci` (see `docs/KNOWN_ISSUES.md` K-12). Details:
`docs/ARCHITECTURE.md` §10–§11.
