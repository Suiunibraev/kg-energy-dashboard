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
