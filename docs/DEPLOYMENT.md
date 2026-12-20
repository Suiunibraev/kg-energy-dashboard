# Deployment

Nothing here touches the current Streamlit deployment. `app.py` keeps working as before.

## Local

```bash
pip install -r backend/requirements-dev.txt
npm --prefix frontend install
npm run dev            # or: make dev, or ./scripts/dev.sh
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
`/api/v1/status`.

## Frontend (Vercel)

1. Import the repository in Vercel and set **Root Directory** to `frontend`.
2. Add the environment variable `BACKEND_URL` = your API URL (for example `https://kg-energy-api.onrender.com`).
3. Deploy. The browser calls `/api/v1/*` on the Vercel domain and Next.js forwards it to the backend, so no CORS setup is needed.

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
3. Then check the site: open `/my-land`, run one analysis, and confirm the "Root-zone water" section shows
   numbers, not "Unavailable".
4. Rollback: redeploy the previous Render image and Vercel deployment together; a v2 page with a v1
   backend degrades to the version message, never to wrong numbers.

The Render build of the new backend dependencies (rasterio, shapely, pyproj) has not been verified
(KNOWN_ISSUES FA-06). Vercel PR previews call the production backend, so until it is v2 they show the
version message in the water-balance section; that is expected.

## Previews and staging (2026-12-20)

There is no deployed staging backend (`docs/TARGET_ENVIRONMENT.md` §4). Behaviour is checked by the CI
browser job against the fixture backend; a Vercel preview is for appearance only. `BACKEND_URL` should be
set for Production only, so a preview cannot reach the production API. As of 2026-12-20 it is still set
for both (KNOWN_ISSUES ENV-01).

## Environment variables

See `.env.example`. No API keys or paid services are required.

## My Land (`/my-land`, branch `feature/my-land`)

My Land needs no new service, secret or variable: it runs entirely in the browser and stores fields in
IndexedDB. The browser must be able to reach `tiles.maps.eox.at`, `tiles.openfreemap.org` and
`nominatim.openstreetmap.org`. To use a keyed high-resolution imagery provider instead of EOX, set
`NEXT_PUBLIC_LAND_HIRES_TILES` and `NEXT_PUBLIC_LAND_HIRES_ATTRIBUTION` (optionally
`NEXT_PUBLIC_LAND_HIRES_MAXZOOM`) in Vercel **before** building; these values are visible in the
browser. Install frontend dependencies with `npm ci` (see `docs/KNOWN_ISSUES.md` K-12). Details:
`docs/ARCHITECTURE.md` §10–§11.
