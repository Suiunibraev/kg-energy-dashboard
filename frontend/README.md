# Frontend: DALA (site title "Kyrgyzstan · Water & Energy Intelligence, by DALA")

Next.js (App Router) + React + TypeScript + Tailwind CSS, with React Three Fiber for the 3D terrain,
GSAP (ScrollTrigger, Flip) and Motion for transitions, Apache ECharts for charts, and MapLibre GL with
Terra Draw for the field workspace. Read `AGENTS.md` before writing Next.js code.

```bash
npm ci                                          # not `npm install` (docs/KNOWN_ISSUES.md K-12)
BACKEND_URL=http://127.0.0.1:8000 npm run dev   # needs the FastAPI backend running
npm test && npm run typecheck && npm run lint && npm run build
npm run test:e2e:smoke                          # browser suite against a fixture backend (after a build)
```

| Folder | What lives there |
| --- | --- |
| `app/` | Routes: `/` (Explore ⇄ Overview ⇄ Analytics), `/dashboard`, `/water`, `/electricity`, `/methodology`, `/my-land` |
| `components/` | Navigation, data-status and settings panels, the persistent map stage, map overlays, UI primitives |
| `features/` | Page-level features: story chapters, overview, analytics workspace, water and electricity pages, and `my-land/` (map, field analysis panel, language switcher, optional cloud copy) |
| `scene/` | React Three Fiber scene: terrain shader, rivers, markers, camera rig, story keyframes |
| `visualizations/` | ECharts wrapper and one option builder per analysis |
| `lib/` | API client and cache, app store, projection and geodata helpers, formatting, types; `lib/land/` (geometry, storage, GeoJSON, `analysis/`, `sync/`); `lib/i18n/` (English, Russian, Kyrgyz catalogues) |
| `e2e/` | Playwright scripts (`*.e2e.mjs`) and `run-smoke.mjs`, the runner that starts its own fixture backend |
| `public/geo/` | Preprocessed terrain and vector assets (built by `tools/geo/build_geo_assets.py`) |

See `../docs/ARCHITECTURE.md` for how the persistent map and the view transitions work (§6), My Land
(§7–§8) and field analysis, accounts and languages (§15). Tests: `../docs/TESTING.md`.
