# Frontend: Kyrgyzstan Water & Energy Intelligence

Next.js (App Router) + React + TypeScript + Tailwind CSS, with React Three Fiber for the 3D terrain,
GSAP (ScrollTrigger, Flip) and Motion for transitions, and Apache ECharts for charts.

```bash
npm install
BACKEND_URL=http://127.0.0.1:8000 npm run dev   # needs the FastAPI backend running
```

| Folder | What lives there |
| --- | --- |
| `app/` | Routes: `/` (Explore ⇄ Overview ⇄ Analytics), `/dashboard`, `/water`, `/electricity`, `/methodology` |
| `components/` | Navigation, data-status and settings panels, the persistent map stage, map overlays, UI primitives |
| `features/` | Page-level features: story chapters, overview, analytics workspace, water and electricity pages |
| `scene/` | React Three Fiber scene: terrain shader, rivers, markers, camera rig, story keyframes |
| `visualizations/` | ECharts wrapper and one option builder per analysis |
| `lib/` | API client and cache, app store, projection and geodata helpers, formatting, types |
| `public/geo/` | Preprocessed terrain and vector assets (built by `tools/geo/build_geo_assets.py`) |

See `../docs/ARCHITECTURE.md` for how the persistent map and the view transitions work.
