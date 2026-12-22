# Known issues

*Header updated 2026-12-22 against `main` at `18f664f`.* PRs #25 to #32 merged on 2026-12-22: an entry
that calls one of them a draft, a branch or "pending merge" was written before that. The file began on 2026-12-18 for branch
`feature/my-land`; each later pull request appended a section. Everything described here is on `main`
unless a section names an open pull request. Entries are kept after they are resolved, with the
resolution added, and section numbers are not reordered because other documents cite the ids.

Severity: **High** = blocks a core flow, or a legal/product risk; **Medium** = correctness,
robustness or accessibility gap with limited reach; **Low** = polish, hygiene or scale concern.
Status: **Open**, **Deferred** (known and consciously postponed), **By design**, **Resolved
(pending re-test)**.

Sections, in file order: 1. My Land (K-xx). 2. Resolved in the Phase 1 session. Documentation audit
(DOC-xx, 2026-12-20). 3. Pre-existing issues (water and electricity analytics, backend, process).
5. Accounts and sync (P5-xx). 4. Field analysis (FA-xx). 7. Pilot capture. 8. Evaluation pipeline.
6. Interface languages (P6-xx). Environment and process (ENV-xx). Tooling and accessibility (A11Y-Tx, T-xx).

## 1. Open issues — My Land

### K-01 · High (product/legal) · Satellite imagery is non-commercial and only about 10 m

- **Affected feature:** "Satellite" basemap on `/my-land`.
- **Description:** EOX Sentinel-2 cloudless is licensed CC BY-NC-SA 4.0 (non-commercial). Its resolution is about 10 m, so fields smaller than about 1 ha are hard to see, and imagery above zoom 14 is upsampled.
- **Repro:** open `/my-land`, zoom past 14 on a small plot.
- **Files:** `frontend/features/my-land/map/basemaps.ts` (`EOX_S2_CLOUDLESS`).
- **Likely cause:** deliberate choice (DECISIONS D-P1-01).
- **Proposed solution:** owner decision on commercial use; if commercial or higher resolution is needed, set `NEXT_PUBLIC_LAND_HIRES_*` to a licensed provider (e.g. Esri World Imagery with an ArcGIS Location Platform key).
- **Status:** Deferred (needs a product decision).

### K-02 · Medium · Field data exists only in one browser and can be evicted

- **Affected feature:** saved farms and fields.
- **Description:** data lives in IndexedDB on one device. Safari may delete script-writable storage after 7 days without a visit; other browsers can evict under storage pressure; "clear site data" deletes it. `requestPersistentStorage()` is requested after the first save, but the browser may refuse.
- **Files:** `frontend/lib/land/storage/index.ts`, `frontend/features/my-land/MyLandWorkspace.tsx` (`askPersistence`).
- **Proposed solution:** prompt "Export all" periodically; Phase 5 server storage.
- **Status:** Deferred (by design for Phase 1; documented in the in-app notice).

### K-03 · Medium · Real map providers are not covered by automated tests

- **Affected feature:** imagery, standard map, labels, glyphs, search.
- **Description:** the container blocks EOX, OpenFreeMap and Nominatim, so unit and e2e tests use stubs. Endpoints and CORS were checked manually from a real browser on 2026-12-18; imagery quality, liberty's inner URLs, real glyphs (including Cyrillic labels), Nominatim relevance and 429 handling were not exercised.
- **Proposed solution:** a manual check list or a scheduled smoke test from a networked runner.
- **Status:** Open.

### K-04 · Medium · Global 3D stage still runs on `/my-land`

- **Affected feature:** performance on `/my-land`, especially low-end phones.
- **Description:** `StageHost` (three.js) is mounted in `Providers` on every route. On `/my-land` it downloads three.js and the scene, fetches `/geography`, holds a second WebGL context next to MapLibre's, and runs a rAF loop. QA measured `/my-land` loading 925 KB of JS (transferred), close to the homepage's 969 KB.
- **Files:** `frontend/components/stage/StageHost.tsx`, `frontend/components/Providers.tsx`.
- **Likely cause:** pre-existing architecture (DECISIONS V2-04, D-P1-13).
- **Proposed solution:** mount `Scene` only after a slot has existed, or skip `StageHost` on `/my-land`.
- **Status:** Deferred.
- **Update 2026-12-20:** the 3D stage no longer runs on `/my-land` (three.js, the scene, `/geography`, the second WebGL context and the frame loop are all gone there; see T-05). On `/my-land` the 982,006-byte three.js chunk is no longer downloaded (3,415,459 → 2,428,481 bytes of JS in total, uncompressed response bodies, measured by the pre-check review below; not comparable with the 925 KB transferred figure above). **Status:** IMPLEMENTED and TESTED in draft PR #28; not LIVE VERIFIED.

### K-05 · Medium-Low · Map camera ignores reduced motion

- **Description:** Motion animations follow the site's reduced-motion setting (`MotionConfig`), but MapLibre camera calls pass `essential: true`, so fly-to and fit animations still run.
- **Files:** `frontend/features/my-land/map/LandMap.tsx` (`flyTo`, `fitGeometry`/`fitBbox`, `resetView`).
- **Proposed solution:** pass a reduced-motion prop and use `jumpTo` or `duration: 0`.
- **Status:** Fixed. The camera calls no longer set `essential`, so MapLibre follows the system setting, and the site setting turns camera animation off. MapLibre's own wheel and keyboard easing follows the system setting only. IMPLEMENTED and TESTED in a draft PR (2026-12-22, REVIEW_HANDOFF Entry K1); not LIVE VERIFIED.

### K-06 · Low now, Medium at scale · Nominatim limit is enforced per browser, not per application

- **Description:** the client throttle keeps each browser under 1 request/s; the OSMF policy caps the whole application at 1 request/s.
- **Files:** `frontend/features/my-land/map/search.ts`.
- **Proposed solution:** a caching proxy on the backend, a self-hosted Nominatim, or a commercial geocoder.
- **Status:** Deferred (owner decision on expected volume).

### K-07 · Low (a11y) · No visible focus outline on the map; no keyboard-only drawing

- **Description:** `.land-map .maplibregl-canvas:focus-visible { outline: none }`, so a focused canvas is not visible (WCAG 2.4.7). Drawing needs a pointer; GeoJSON import and coordinate search are partial alternatives. There is no keyboard way to move between vertices when editing.
- **Files:** `frontend/features/my-land/map/map.css`, `LandMap.tsx`.
- **Proposed solution:** visible canvas outline; "add corner at map centre" with a crosshair and Enter.
- **Status:** Partly fixed. The focused map has a 2 px outline, and a field can be drawn with arrows (20 px steps), +/−, Space at a crosshair (or the toolbar button on wide screens) and Enter. **Still open:** moving or deleting one corner of an existing boundary still needs a pointer. Not tried with a screen reader. IMPLEMENTED and TESTED in a draft PR (2026-12-22, REVIEW_HANDOFF Entry K1); not LIVE VERIFIED.

### K-08 · Low (a11y) · Faint text contrast 3.7–4.0:1

- **Description:** `text-faint` (#64748b) on the land panels is below 4.5:1; used for the privacy notice, hints, the info strip and the Nominatim attribution.
- **Status:** Fixed for My Land: `--color-faint` is `#8796ab` while the page is open, 4.7:1 on the palest a panel can be (92 % panel over white). Other pages are unchanged. IMPLEMENTED and TESTED in a draft PR (2026-12-22, REVIEW_HANDOFF Entry K1); not LIVE VERIFIED.

### K-09 · Low (UX) · Crossing points are refused without a per-click message; some valid concave points are refused

- **Description:** while drawing, a point that would make edges cross is ignored (the drawing panel explains this rule, but there is no message at the moment of the click). The check also tests the implied closing edge, so in some concave shapes a point can be refused although the final shape would be valid.
- **Repro:** draw A→B→C, then click D so that C→D crosses A→B (QA check 11, screenshot `11-validation-error.png`).
- **Files:** `LandMap.tsx` (`setupDraw`, `ValidateNotSelfIntersecting`).
- **Workaround:** click a different point, or finish and then edit the boundary.
- **Status:** Partly fixed. A refused click now shows a message. **Still open:** some valid concave points are refused, because the closing edge is checked too. IMPLEMENTED and TESTED in a draft PR (2026-12-22, REVIEW_HANDOFF Entry K1); not LIVE VERIFIED.

### K-10 · Low · Import reloads the lists once per field

- **Description:** each `createField` in `runImport` triggers `listFarms` + `listFields` and a re-render; slow near the 500-feature limit.
- **Files:** `MyLandWorkspace.tsx` (`runImport`), `useLand.ts` (`run`).
- **Proposed solution:** a batch repository method with one transaction and one reload (DECISIONS D-P1-17).
- **Follow-up on `fix/my-land-safe-imports`** The import uses one batch write and one refresh.

### K-11 · Low · A failed list reload after a successful write is reported as a failed save

- **Description:** `useLand.run` awaits `reload()` after the write; if the reload fails, the caller sees an error although the data was saved, and a retry can create a duplicate.
- **Files:** `frontend/features/my-land/useLand.ts`.
- **Proposed solution:** catch reload errors separately.
- **Follow-up on `fix/my-land-safe-imports`** A failed read after commit displays a warning and a retry button. Retrying only reloads the lists.

### K-12 · Medium (developer setup) · `npm install` without the lockfile crashes npm 10

- **Description:** fresh dependency resolution fails with `Cannot read properties of null (reading 'edgesOut')` (npm arborist), triggered by vitest 4's optional peer dependencies in this tree. `npm ci` and installs with the committed lockfile work (CI and Vercel use the lockfile). vitest was added with `--legacy-peer-deps`.
- **Files:** `frontend/package.json`, `frontend/package-lock.json`.
- **Proposed solution:** use `npm ci`; or pin vitest 3.x, add `overrides`, or commit an `.npmrc` with `legacy-peer-deps=true`.
- **Status:** Open (workaround documented).

### K-13 · Low · `mergeField` stamps the current `schemaVersion`

- **Description:** a future schema v2 would relabel an un-migrated v1 record on any patch.
- **Files:** `frontend/lib/land/storage/validate.ts` (`mergeField`).
- **Proposed solution:** keep `existing.schemaVersion`, or refuse patches until migrated.
- **Status:** Open (no effect while only v1 exists).

### K-14 · Low · An edited imported boundary keeps `source: "imported"`

- **Files:** `MyLandWorkspace.tsx` (`saveBoundary`), `lib/land/types.ts` (`FieldBoundary.source`).
- **Proposed solution:** an `"edited"` value or an `editedAt` field (schema change).
- **Status:** Open.

### K-15 · Low · Field labels use Noto Sans (map glyphs), not the site font

- **Description:** WebGL symbol labels cannot use CSS fonts; labels use OpenFreeMap's "Noto Sans Regular" glyphs. Cyrillic field names should render through MapLibre's local fallback, but this is untested.
- **Status:** By design (Cyrillic untested).

### K-16 · Low · MapLibre attribution starts expanded on mobile

- **Description:** it covers about 10 % of the map and the scale bar until the first drag collapses it. Kept for licence visibility.
- **Status:** Open.

### K-17 · Low · Draft outline has low contrast on the light standard map

- **Files:** `frontend/features/my-land/map/drawStyles.ts`.
- **Status:** Open.

### K-18 · Low (maintainability) · Two very large files

- **Description:** `MyLandWorkspace.tsx` (1,247 lines) and `LandMap.tsx` (1,362 lines). Suggested split: `FarmPanel`, `FieldDetails`, `DrawToolbar`, `MobileSheet`, `ImportDialog` and a reducer for the panel state machine; `LandMap` into style, draw and camera modules.
- **Status:** Open.

### K-19 · Medium (process) · Not deployed; CI does not run the new tests

- **Description:** `feature/my-land` has no production deployment. `.github/workflows/ci.yml` runs lint, typecheck and build for the frontend but not `vitest` or the e2e script.
- **Proposed solution:** add `npm test` to the frontend CI job.
- **Follow-up on `fix/my-land-safe-imports`** PR #9 merged. The frontend job now runs Vitest. Browser checks still run separately.
- **Update 2026-12-20:** **Resolved.** My Land is on `main` and production serves it (`docs/DEPLOYMENT.md`). CI runs `npm test` and a `browser` job with the field-analysis suite. The other browser suites are still manual; that remainder is tracked as T-01.

### K-20 · Low · Multi-step writes are rolled back, not atomic

- **Description:** see DECISIONS D-P1-17. A crash between a write and its compensating delete can still leave an empty farm or a partial import.
- **Follow-up on `fix/my-land-safe-imports`** Creating a farm with a field, moving a field to a new farm and importing a batch each use one write transaction. See D-P1-19.

### K-21 · Low · Two open tabs do not see each other's changes

- **Description:** no `BroadcastChannel` or storage event; lists go stale until reload. Errors are handled (`not_found`).
- **Status:** Fixed for farms and fields through `BroadcastChannel`; a field deleted elsewhere closes its panel with a message. When two tabs edit the same field or analysis inputs, the last save wins. IMPLEMENTED and TESTED in a draft PR (2026-12-22, REVIEW_HANDOFF Entry K1); not LIVE VERIFIED.

### K-22 · Low (UX) · Selecting a field on the map while editing details drops unsaved form edits

- **Description:** `onSelect` is blocked while drawing, registering or editing a boundary, but not during `edit-details` or an in-flight `saveDetails`.
- **Files:** `MyLandWorkspace.tsx` (`onSelect`).
- **Status:** Fixed. While details are being edited the list is locked and a map click on another field says why. On phones, closing the sheet keeps the half-filled form. A page reload still loses it. IMPLEMENTED and TESTED in a draft PR (2026-12-22, REVIEW_HANDOFF Entry K1); not LIVE VERIFIED.

### K-23 · Low (UX) · Mobile users can see a brief desktop layout after hydration

- **Description:** `useDesktop` uses `getServerSnapshot = () => true`.
- **Status:** Open.

### K-24 · Low (UX) · Map keyboard shortcuts work only when focus is on the page body or the map

- **Description:** after clicking a toolbar button, Ctrl+Z and Escape stop working until the map is focused again.
- **Files:** `LandMap.tsx` (document `keydown` handler).
- **Status:** Open.

### K-25 · Low (UX) · Label-overlay tile errors are reported as satellite errors

- **Description:** errors from the `sat-labels` source raise the "Satellite imagery is not loading" warning. The overlay URL is now verified, so this is unlikely in practice.
- **Files:** `LandMap.tsx` (`onMapError`).
- **Status:** Open.

### K-26 · Low (UX) · Observations from QA

- The search pin and its label stay on the map after drawing or selecting a field and can cover the field label.
- On mobile, after saving, the sheet collapses to the field name; details need one more tap.
- There is no `maxBounds`, so the user can pan far from Kyrgyzstan.
- Desktop: MapLibre's scale bar sits at the bottom-left of the map and is hidden behind the left panel while the panel is open (metres per pixel are still shown in the bottom strip). Proposed fix: move the scale control or offset it by the left padding.
- The drawing toolbar on phones sits above the attribution; the expanded attribution can still sit behind the sheet summary.
- **Status:** Open (not confirmed as bugs).

### K-27 · Info · Geometry scope limits (by design)

- Holes and multi-polygon fields are not supported (MultiPolygon imports are split into separate fields); rings crossing the antimeridian or containing a pole are rejected; area is on the ellipsoid, not the sloping terrain surface.
- **Status:** By design.

### K-28 · Info · Production build emits about 5 MB of extra MapLibre files

- **Description:** MapLibre's own dynamic `new URL` references make the bundler emit dev and non-worker builds as static media. Deploy size only; users do not download them.
- **Status:** By design (accepted).

### K-29 · Medium (data loss) · A watering typed in the analysis panel was lost on closing it
- **Description:** inputs were stored only when an analysis finished.
- **Status:** Fixed: inputs are saved as they are typed, and "Clear stored analysis" removes them. IMPLEMENTED and TESTED in a draft PR (2026-12-22); not LIVE VERIFIED.

### K-30 · Medium (data loss) · A run with no connection replaced the last saved result with errors
- **Description:** every finished run was stored, even when no section succeeded.
- **Status:** Fixed: a run that brought nothing, or in which some part failed and a part the saved result has would be lost, is not saved over it (`keepsSaved`, check 36). Results are never mixed section by section, so a service that keeps failing keeps the saved result old. IMPLEMENTED and TESTED in a draft PR (2026-12-22).

### K-31 · Low · Saved analysis inputs kept an older crop or planting date after the field was edited
- **Description:** stored panel inputs took priority over the field record, and since K-29 they are stored without a run.
- **Status:** Fixed: the field values the inputs were started from are stored, and a later edit of the field wins. Records written before this have no such note and keep their old behaviour. IMPLEMENTED and TESTED in a draft PR (2026-12-22).

### K-32 · Low (data loss) · An open details form saves every value, so it can undo another tab's change
- **Description:** with the form open in two tabs, saving notes in one puts back the name the other had just changed. Older than the two-tab fixes; found by the separate review of 2026-12-22.
- **Status:** Open. The fix is to save only the values that were changed.

### T-12 · Low (process) · The import dialog stayed open for 60 s in the CI Chromium job
- **Seen:** 2026-12-22, twice: `677b3b5` (check 12 of `field-analysis.e2e.mjs`) and `6327a35` (check 8); 14 of 15 passed each time. `2bb7aef` passed,
  and so did six Chromium jobs run on `52b65f8` (same app code) to sample it. Not reproduced locally: full suite, also on two cores, and 60 imports on one core.
- **Possible cause, not shown to be the CI one:** Import pressed before the field database had opened threw "Storage is still opening", the message
  faded and the dialog stayed (found by the separate review of `2bb7aef`; also on `main`). **Fixed:** the dialog opens only after the stored farms and
  fields are read, which also lets it pick the right farm and find duplicates (`my-land.e2e.mjs` check 44 failed before).
- **If it recurs:** the suite prints the dialog's text, button states and the page messages.

## 2. Resolved in this session

All items below are fixed in the second commit on `feature/my-land`. Unit tests (163), typecheck, lint
and build pass, and the final end-to-end run passed 22/22 (`docs/TESTING.md` §6). Status: **Resolved**.

| ID | Severity | Finding | Fix | Files |
| --- | --- | --- | --- | --- |
| QA-1 | High | Overlay panels, toolbar and mobile sheet rendered in normal flow (unlayered `.land-panel { position: relative }` beat Tailwind's `absolute`); desktop drawing toolbar off-screen | my-land.css rules moved into `@layer components` | `features/my-land/my-land.css` |
| QA-2 | Medium-low | "Show all of Kyrgyzstan" after a search showed the country too small and shifted (centre 71.73015° E, zoom 5.1 instead of 73.05289° E, zoom 5.9) | Panel padding now lives on the MapLibre transform (`map.setPadding` via `syncPadding()`, applied without moving the picture and deferred while the camera is moving); camera calls pass only their own margin, so padding is never doubled | `features/my-land/map/LandMap.tsx` |
| E2E-1 | Medium | (found in re-run) Selecting a saved field after reload did not zoom to it: the padding update cancelled the fit animation | Fit runs two frames after the panel opens; padding changes wait for `moveend` | `MyLandWorkspace.tsx`, `LandMap.tsx` |
| E2E-2 | Medium | (found in re-run) Phones: the compatibility click after the tap that closes a polygon hit the bottom-sheet handle that had just opened under the finger, closing the registration sheet | Sheet handle ignores clicks for 450 ms after the sheet appears or changes state | `MyLandWorkspace.tsx` |
| QA-3 / F10 | Low | Crossing point refused silently | Drawing panel now explains that a point which would cross edges is ignored (no per-click message yet, see K-09) | `MyLandWorkspace.tsx` |
| QA-4 / R-7 | Medium | Dialog focus jumped back to the first control on every re-render; Tab not trapped | Focus effect runs once (`onClose` kept in a ref); Tab is trapped | `features/my-land/parts.tsx` |
| QA-5 | Low | Mobile nav links lacked `aria-current` | Added | `components/nav/SiteNav.tsx` |
| R-1 | High | Mobile: editing toolbar hidden under the bottom sheet; sheet forced open | Sheet hidden whenever the map is not idle or a boundary is being edited; no longer forced open | `MyLandWorkspace.tsx` |
| R-2 | Medium-High | Escape while editing a boundary left the panel stuck in "editing" and the field hidden | Panel returns to details when the map leaves edit mode on its own or editing has not started within 1.5 s | `MyLandWorkspace.tsx` |
| R-3 | Medium | Boundary save discarded the edits before writing; a failed write lost them | Write first using the live edited geometry, then end editing; failure keeps edits; busy state shown | `MyLandWorkspace.tsx` |
| R-4 | Medium | Partial failure left an orphan farm or half an import; retry duplicated | Compensating rollback (new farm deleted if field save fails; failed import deletes what it wrote). Not atomic, see K-20 | `MyLandWorkspace.tsx` |
| R-5 | Medium | "Adjust boundary" discarded the registration form | Form stays mounted (hidden) while adjusting | `MyLandWorkspace.tsx` |
| R-6 | Medium | Very complex polygons froze the page (29.7 s for 20,002 vertices); file read before size check | `file.size` checked against 5 MB before reading; `MAX_FIELD_VERTICES = 5000` (`too_large`); test added (163 unit tests). 1,000/2,500/5,000-point circles validate in 19/23/14 ms | `MyLandWorkspace.tsx`, `lib/land/geometry.ts`, `geometry.test.ts` |
| R-8 | Low | Comments referenced files outside the repo; process notes in code | References now point to docs in this set; dated factual statements | `LandMap.tsx`, `geometry.ts`, `basemaps.ts` |
| F1 | Medium | Every mouse move re-rendered the whole workspace | Pointer/view state in a small external store; only the info strip and compass re-render | `MyLandWorkspace.tsx` |
| F4 (part) | Low | `vitest.config.ts` loaded ESM as CJS (warning) | Renamed to `vitest.config.mts` | `frontend/vitest.config.mts` |
| F5 (part) | Medium | `requestPersistentStorage()` never called | Called once after the first successful save/import | `MyLandWorkspace.tsx` |
| F12 | Low | Toolbar overlapped side panels at 1024–1250 px | Toolbar centred between the side panels | `MyLandWorkspace.tsx` |
| F14 | Low | Crop pre-filled as "wheat" | No default: "Choose crop", required | `parts.tsx` |
| F15 | Low | Two error messages without WebGL 2 | Duplicate overlay removed | `MyLandWorkspace.tsx` |
| F17 (part) | Medium-Low | Reduced motion ignored | Motion animations follow the site setting via `MotionConfig` (camera still not, see K-05) | `MyLandWorkspace.tsx` |
| F21 (part) | Nit | Layers button used `aria-pressed`; popover did not close on Escape | `aria-expanded`; closes on Escape | `MyLandWorkspace.tsx`, `parts.tsx` |
| F22 | Low | Privacy copy broader than behaviour | Copy now says imagery and search providers see the viewed area and the search text | `parts.tsx` |
| F24 (a) | Low | EOX licence not named in attribution | Attribution links CC BY-NC-SA 4.0 | `basemaps.ts` |
| F25 | Low | EOX labels overlay URL unverified | `overlay_bright_3857`, `image/png` verified in a real browser on 2026-12-18 | `basemaps.ts` |
| F26 | Low | Download URL revoked after 0 ms | Revoked after 10 s | `lib/land/geojson.ts` |
| F28 (part) | Nit | Export filename collapsed for non-Latin names; two coordinate parsers | Filename falls back to the field id; `search.ts` delegates to `lib/land/coords.ts` | `MyLandWorkspace.tsx`, `search.ts` |
| — | Nit | `@turf/kinks` dependency unused | Removed | `frontend/package.json` |

## Documentation audit (added 2026-12-20)

Found while checking every document against the code on `main` at `e49a6f6`. None was fixed in code:
that pull request changed documents and `.env.example` only.

### DOC-01 · Low (developer setup) · `scripts/dev.sh` runs `npm install`, which K-12 warns against
- **Description:** when `frontend/node_modules` is missing, `scripts/dev.sh` (and so `npm run dev` and `make dev`) runs `npm install`. K-12 and `docs/TESTING.md` say to use `npm ci` so the lockfile is respected. With the committed lockfile present `npm install` works, but it may rewrite `package-lock.json`. **Proposed solution:** change that line to `npm ci`, or run `bash scripts/dala/bootstrap.sh` first. **Status:** Open.

### DOC-02 · Low (testing) · Two browser suites depend on packages that are not declared
- **Description:** `frontend/e2e/a11y.e2e.mjs` loads `axe-core` and `frontend/e2e/my-land.e2e.mjs` loads `sharp`. Neither is in `frontend/package.json`; both are present only because other packages depend on them (`axe-core` 4.14.1 through the lint plugins, `sharp` through Next.js). An upgrade of those packages could remove them and break the suites without any change to DALA's code. **Proposed solution:** add both as pinned dev dependencies. **Status:** Open.

### DOC-03 · Low (product) · The site did not carry the DALA name
- **Description:** before branch `claude/project-thread-io66sq`, the browser title was "Kyrgyzstan · Water & Energy Intelligence" (`frontend/app/layout.tsx`), the API title was "Kyrgyzstan Water & Energy Intelligence API" (`backend/app/main.py`) and the home link's label used the same name (`frontend/components/nav/SiteNav.tsx`). Only the My Land workspace said DALA. **Proposed solution:** the owner decides the public name and where it appears; then one change with its translations. **Status:** Fixed on branch `claude/project-thread-io66sq` (PR #25, merged 2026-12-22; the live home page contains "by DALA"). The owner chose on 2026-12-20 to keep the name and add "by DALA" (DECISIONS D-BRAND-01). No new Russian or Kyrgyz text was needed: the header, home page and browser titles exist in English only, which remains a gap for Russian and Kyrgyz readers outside My Land.

### DOC-04 · Low (process) · The satellite path has not been exercised on production
- **Description:** on 2026-12-20 production reported engine `dala-fa-0.2.0` and the page loaded, which shows `shapely` and `pyproj` built on Render. `rasterio` is imported only when a scene is read, and no analysis was run on production, so whether satellite reads work and how long they take on the deployed stack is unverified (see also FA-06, ENV-04). **Proposed solution:** with the owner's agreement, run one analysis of a fictional field on production and record the timings. **Status:** Done 2026-12-20 (owner approved): the run found PROD-01 and PROD-02 below. Timings of a working satellite read on production are still to be taken after PROD-01's fix is deployed.

## Production check of field analysis (added 2026-12-20)

One analysis of a fictional field (`narrow_irregular_1p1ha` in `scripts/fieldanalysis/audit_polygons.py`)
was run against production on 2026-12-20, through the API and through the page. Details and timings:
REVIEW_HANDOFF Entry F1.

### PROD-01 · Critical · Every satellite request fails on production
- **Description:** `/observations` and `/history` answered HTTP 500 on production (Render deploy of `main`
  `b40ddbb`). Render's log shows `ImportError: libexpat.so.1: cannot open shared object file` when
  `rasterio` is imported. The `rasterio` 1.5.2 wheel bundles GDAL 3.12.2 but links the system
  `libexpat.so.1`, which `python:3.12-slim` (Debian 13) does not ship. The import happens only when a scene
  is read, so the service started and passed `/health` and `/status`, and no satellite value has ever been
  served from production. Reproduced in the same base image with the same requirements. The page shows
  "Unavailable" for both satellite sections; it shows no wrong numbers. **Fix:** PR #24 installs
  `libexpat1` in `backend/Dockerfile`; the build now runs `python -m app.fieldanalysis.selfcheck` and fails
  if the libraries cannot load; CI job `backend-image` builds the image and checks `rasterReady` in
  `/api/v1/fields/analysis/status`. **Status:** IMPLEMENTED and TESTED in CI (image job red without the fix
  on `ee89aae`, green with it on `350499c`). Not deployed; LIVE VERIFIED only after the owner merges and
  `rasterReady` is `true` on production. *2026-12-20, after merge:* PR #24 merged as `26ec3a9`; Render
  deployed it; `rasterReady` is `true`; `/observations` and `/history` answer 200 on production for the
  fictional field (HANDOFF "Current state"). **Status:** Fixed, LIVE VERIFIED.

### PROD-04 · High · Backend used more memory than it needs (fixed in PR #42, merged 2026-12-22)
- **Description:** measured on a local copy, not on production. The C library kept more memory pools than the service
  needs, and `overlap_weights` built more shapes than it needs.
- **Fix:** `MALLOC_ARENA_MAX=2` in `backend/Dockerfile`, and shapes only for outline pixels (DECISIONS D-PERF-01, D-PERF-02).
- **Remaining:** a backend started outside this image does not get the setting. Days of continuous use were not tested.
  **Status:** IMPLEMENTED and TESTED. Deployed 2026-12-22 (the kept answers of the same pull request were seen live); the memory of the live server was not read, so the effect is not LIVE VERIFIED.

### PROD-02 · High · Weather is unavailable on production when Open-Meteo's free quota is used up
- **Description:** `/weather` answered 503 `rate_limited` three times between 08:35 and 08:42 UTC and 503
  `unreachable` once at 08:47 UTC. Open-Meteo's free tier limits calls per IP address (10,000 a day), and a
  free Render service shares its outgoing addresses with other customers. A direct request from the
  development container (a different, also shared address) got 429 "Daily API request limit exceeded",
  `X-RateLimit-Remaining: 0`, reset at 00:00 UTC. Render's own response headers were not visible, so the
  cause on Render is inferred from the `rate_limited` code, which the backend emits only for HTTP 429.
  Without weather the water balance is skipped ("Weather is unavailable…"); nothing wrong is shown. The
  free tier is also non-commercial only (K-01, FA terms). **Partial fix in PR #24:** a 429 with a
  Retry-After over 10 s is no longer retried, which saves two calls and the 3 s of back-off per request (unit-tested with doubles); it does not
  restore weather. **Proposed solution:** owner decision between a paid Open-Meteo plan (needed for
  commercial use anyway), accepting the outages for now, or self-hosting. **Status:** Open (owner decision). *2026-12-20, free alternatives tested from the development container
  (owner asked for free sources):* ECMWF open data (IFS 0.25°, 15 days, CC BY 4.0, commercial use allowed
  with attribution; on AWS `ecmwf-forecasts`; every variable FAO-56 needs; values read at the test point;
  S3 slows bursts, so cache) and ERA5 on Google Cloud (`gcp-public-data-arco-era5`, hourly from 1940 to about
  six days ago; one global field per chunk, so baselines must be precomputed) both work. NOAA GFS files are
  present (values not read). NOAA GHCN-Daily has about 40 Kyrgyz stations with temperature but little
  recent rainfall. NASA POWER and MET Norway could not be tested (hosts not reachable from this
  environment). Recommendation to the owner: ECMWF for forecast and recent days, ERA5 for the baseline.
  After #24 is live, a quota answer is no longer retried (weather fails in 0.3 s instead of about 3.5 s).
  *Update 2026-12-20 (this branch, owner chose ECMWF):* weather now comes first from daily ECMWF IFS
  open-data tiles for Kyrgyzstan, built by the `weather-ingest` workflow and published as assets of the
  `weather-data` pre-release; the backend downloads one small tile per point and never calls a weather
  service per request. Open-Meteo remains only as a fallback (reported in `fallbackFrom`) and for the
  past-years baseline (WX-02). IMPLEMENTED and TESTED (unit tests; a real ingest run in the container,
  2026-12-20, 70 days, no missing values; that run covered the calculation only: upload, asset names,
  pruning and the backend reading a real release have not run). Not LIVE VERIFIED: the workflow runs only after the merge, and
  its first run must be started by hand (docs/DEPLOYMENT.md). **Status:** Fix implemented, not deployed.
  *Update 2026-12-22:* PR #29 merged and the backend reports `"weatherSource":"ecmwf"`, but `weather-ingest` has not run
  yet, so there are no tiles and weather still comes from Open-Meteo. **Status:** Deployed, waiting for the first ingest.

### WX-01 · Medium · ECMWF daily precipitation has a packing resolution of about 0.2 mm (up to 1 mm)
- **Description:** ECMWF open data packs accumulated precipitation in as few as 12 bits, so a field's
  step can be 2^-12 m = 0.24 mm, and coarser at long leads where totals are larger. A day's amount is the
  difference of two packed values. On the real run of 2026-12-20 the uncertainty (`precip_resolution_mm`
  per day) had a median of 0.18 mm and a maximum of 0.98 mm. Before the fix in this branch, a -0.06 mm
  difference on 2026-12-14 was read as missing and blanked the 7- and 30-day sums (regression test
  `test_packing_step_sets_the_tolerance`). Small rains near the resolution are uncertain, and a 30-day sum
  can be off by a few millimetres in the worst case. **Status:** Documented; resolution reported per day.

### WX-02 · Medium · The past-years comparison still calls Open-Meteo, and its water-balance percentile is withheld
- **Description:** ECMWF open data goes back only to 2023, too short for the 20-year minimum. Until the
  owner picks a baseline source (Copernicus ERA5 directly, a one-off table from Open-Meteo, or none), the
  30-day rainfall percentile still uses Open-Meteo's ERA5 archive (one cached call per point and day, which
  fails when the quota is used up). The water-balance percentile is not shown with ECMWF weather because
  the baseline's ET0 is Open-Meteo's (hourly) and the current one is DALA's daily FAO-56 value (drought.py
  requires one definition for both). **Status:** Open (owner decision asked 2026-12-20).
  *Update 2026-12-20 (owner chose Copernicus ERA5 directly; follow-up to PR #29):* a new workflow
  `weather-baseline` builds daily precipitation and DALA FAO-56 ET0 from ERA5 hourly time series (Climate
  Data Store) for every grid point of the ECMWF tile area, 1991 to the last final year, and publishes them to
  the `weather-baseline` pre-release. With ECMWF weather the backend ranks both the 30-day rainfall and the
  30-day water balance against it; the water balance is compared at the grid cell's height on both sides
  (`baseline.cwb30CompareMm`), the same ET0 function and the same local days. Open-Meteo's archive remains a
  fallback (precipitation percentile only, `baseline.fallbackFrom`). IMPLEMENTED and TESTED (unit tests and
  an offline build from synthetic hourly files). BLOCKED for the real build until the owner creates a free CDS
  account, accepts the ERA5 licence and adds the `CDS_API_KEY` secret (docs/DEPLOYMENT.md); the CSV layout
  (zip, `valid_time`, short names, SI units) is taken from published client code, not from a download of our
  own, and the parser refuses anything else. **Status:** Fix implemented, not deployed.
  *Update 2026-12-22:* PR #32 merged and the backend's status lists the ERA5 baseline provider. **Status:** Deployed;
  no baseline has been built yet (still BLOCKED on the `CDS_API_KEY` secret).
  *Update 2026-12-20 (fresh-thread review of 92523a1, M1):* the per-hour ranges could not tell a mean flux in
  W m⁻² from J m⁻² per hour, nor run-accumulated from hourly precipitation. The builder now refuses a series
  with any day's Rs above 1.1 Rso, a mean Rs/Ra outside 0.3–0.85 or a mean annual P outside 30–3000 mm, and
  compares the first built tile's last year with Open-Meteo's ERA5 (`--crosscheck auto`); a mismatch publishes
  nothing. Until one cross-check has passed, a run that cannot reach Open-Meteo also publishes nothing; the passed
  record is kept in the manifest and later runs need none (WX-08). The page now shows the water-balance rank, why it is
  withheld, and a fallback with its reason, in en/ru/ky (review m3).
  *Update 2026-12-22:* both percentiles are withheld whatever baseline exists, because ECMWF and ERA5 rain are not
  comparable (WX-12). The backend requests neither baseline until a pair is listed.

### WX-08 · Medium · The ERA5 conventions are unverified until the first real build passes its cross-check
- **Description:** the CSV layout, units and accumulation convention are assumed from published client code.
  The plausibility checks catch a radiation units error (W m⁻² vs J m⁻² is 3600×) everywhere, but run-accumulated
  precipitation (6–8× too much) only where the true P is above about 400 mm a year: at dry points (valleys,
  Fergana, the desert edge) it stays inside 30–3000 mm (pre-check of d8f0eb6, F1). A one-hour shift of the
  accumulation window passes them too. The cross-check against Open-Meteo's ERA5 (daily precipitation
  MAE ≤ 1 mm, annual P within 10 % or 10 mm, mean ET₀ ratio 0.8–1.25) is therefore required before anything
  is published (`--crosscheck auto`): until one has passed, a run that cannot reach Open-Meteo publishes
  nothing. Consequence: if Open-Meteo's quota is spent on the runner's address every day, the baseline is never
  published and the page keeps using Open-Meteo's archive with `fallbackFrom` shown (with the
  WX-12 fix deployed, the comparison is withheld and neither baseline is requested). **Proposed solution:**
  after the first successful run, copy the `crossCheck` numbers into MATHEMATICS §15.12. If runs keep ending
  with "required (none has passed yet)" and `not_run`, compare one point by hand and decide with the owner.
  **Status:** Open (needs the CDS key).

### WX-11 · Medium · The ERA5 build sent four requests at once and Copernicus rejected some
- **Description:** in the first real run (2026-12-22, run 50966847623) the owner saw requests rejected as too many in
  a short time. The builder sent four at once (`--workers 4`) and retried a rejection only after 30 and 60 s, then
  gave up the whole tile and went straight on to the next one. ECMWF asks users to "submit requests sequentially"
  and may suspend accounts that do not comply (forum.ecmwf.int/t/15481); no numeric limit was found. The owner had
  the run cancelled after 59 minutes: no tile (16 points) was finished, and the log shows one dropped connection
  and three HTTP 502 answers from the service. **Fix:** nothing is submitted while the account has a queued or running
  job, whoever started it; a job is polled again after a lost connection, and deleted when the builder gives up on
  it; retries after 1, 5 and 15 minutes, also between tiles; stop after two refused tiles in a row or at once on a
  refused key, licence or request; no submission after 265 minutes and about 20 more for the last job; the
  service's reason in the log, never the key; finished points kept until their tile is published. TESTED through the
  real client library with a fake service only. **Not known:** how long one request takes (now logged), so how many
  daily runs the 960 points need. **Remaining:** a job started by hand on the same account delays the build, and one
  that never ends blocks it (the log says so; delete it on the Copernicus website). **Status:** Fix implemented, not
  merged.

### WX-10 · Low · The daily Rs ≤ 1.1 Rso limit may refuse whole mountain tiles
- **Description:** one day above the limit in about 12,800 refuses the point, so the whole tile, and every run
  retries it (fresh-thread re-review of bc3ac40, R1). Only one real point was measured (max Rs/Rso 1.045,
  MATHEMATICS §15.12); high mountain cells were not. The effect is a visible fallback, never wrong numbers.
  The cross-check also uses Open-Meteo's free API, once per new year range; its terms are non-commercial
  (DATA_SOURCES). **Proposed solution:** after the first build, compare the failed tiles with the Kyrgyz tiles;
  if mountain tiles fail on a few days, limit the share of days above 1.1 Rso instead of the maximum.
  **Status:** Open (needs the first build).

### WX-09 · Low (owner action) · Weather workflows: tag-pinned actions and an unprotected `main`
- **Description:** fresh-thread review of 92523a1, m5. The `weather-baseline` publish job has
  `contents: write`, which could push to `main` (no ruleset); every workflow in the repository pins actions by
  tag (`@v4`, `@v5`), not by commit; `workflow_dispatch` on a non-default branch runs that branch's workflow
  with the CDS secret (only people with write access can start it). The build job has `contents: read`, keeps
  no credentials and installs hash-pinned packages; the publish job checks out no code and checks file names.
  **Proposed solution (owner):** a ruleset on `main` that blocks `github-actions[bot]` (repository settings,
  Suiun's decision), and pinning all actions to commit SHAs in one repository-wide change. **Status:** Open.

### WX-03 · Low · Scheduled GitHub workflows stop after 60 days without repository activity
- **Description:** GitHub disables `schedule` triggers in public repositories after 60 days with no
  commits. The tiles would then go stale; after 2 days the backend falls back to Open-Meteo (`fallbackFrom`
  reason `stale`, logged as a warning and shown in `/status` `weatherLast.fallbackReason`). **Proposed
  solution:** re-enable the workflow in the Actions tab if it happens; the weekly review of `main` can read
  `weatherLast` on production. **Status:** Open (watch).

### WX-05 · Medium · The elevation correction uses a fixed lapse rate, which is wrong under valley inversions
- **Description:** ECMWF grid cells sit up to ~440 m above Kyrgyz valley towns (Bishkek's cell 1203 m, the
  town ~770 m), so their raw temperatures read 1-3 K too cold (fresh-thread review of PR #29, F1). DALA now
  adjusts Tmax/Tmin by 6.5 K/km, pressure hypsometrically and dew point at constant RH to the field's height
  (MATHEMATICS §15.11). On clear, calm winter nights cold air pools in basins (inversions), and the real valley
  is colder than the cell, so the correction then makes Tmin too warm. The method is not checked against
  station observations. **Status:** Open (needs station data; FA-01).
  *Update 2026-12-22 (checked against 11 stations, February 2024 to December 2026, analysis outside the repository):*
  over the ten stations below 2,100 m the correction lowers the mean absolute error of 3-hourly temperature from 4.2 to
  2.2 °C, and it helps at all nine stations more than 100 m from their cell's height. December–February night lows get
  worse at Naryn (4.2 to 5.6 °C), Toktogul (3.3 to 4.7) and Bishkek (2.4 to 2.7) and better at Jalal-Abad and the
  Issyk-Kul stations. Lapse rates tuned on the other stations were not reliably better, so 6.5 K/km stays. Naryn and Toktogul are
  too warm even before the correction. **Status:** Open (known local error; no better rule shown).

### WX-06 · Low · ERA5 baseline days use hourly temperature samples, not period extremes
- **Description:** the ERA5 time-series dataset has hourly 2 m temperature but not the maximum and minimum
  since the previous hour, so a baseline day's Tmax/Tmin are extremes of 25 hourly samples. The current
  window's IFS values use the period extremes (`mx2t3`/`mn2t3`). Hourly samples narrow the daily range a little,
  which lowers ET0 a little in the baseline, so the water-balance percentile is biased slightly towards wet.
  The size has not been measured (it needs the real ERA5 download). ERA5 (reanalysis) and IFS HRES
  (forecast) are also different model versions, and the two grid heights come from different model terrains
  (they enter only clear-sky radiation, an estimated 0.2 mm per 30 days per 100 m in July). **Proposed solution:** after the first real build, compare
  ERA5 and IFS daily ET0 over the dates both cover (2023 onwards) and record the mean difference.
  **Status:** Open.

### WX-12 · High · Rain was ranked against past years from a different weather model, so the dry-period notice could be wrong
- **Description:** the 30-day rain (ECMWF, or Open-Meteo's forecast) was ranked against ERA5's past years. Checked
  against nine Kyrgyz stations, ECMWF gives 1.0–4.0 times the gauge rain and ERA5 1.3–5.0 times, by a different
  factor in each place (MATHEMATICS §15.6). ECMWF is relatively drier than ERA5 at eight of them, which makes dry
  periods appear; at Naryn it is wetter, which could hide one. At Talas the dry-period notice would have appeared on 59 % of 134 dates,
  against 23 % when ERA5 is compared with itself. Open-Meteo's forecast was not measured; it is
  withheld as a precaution. The new ERA5 tiles use the nearest cell and would probably have
  made Bishkek worse. **Fix:** no rank, no notice and no baseline request unless the pair of sources is listed as
  comparable; none is. The page gives the 30-day total and says why it is not compared. **Status:** Fix implemented and
  tested, not deployed. **To bring the rank back:** make both sides comparable (for example a ratio per cell and
  season over dates both models cover, or a baseline from ECMWF's own past forecasts once 20 years exist), show on
  held-out dates that the notice appears about as often as intended, then list the pair in `COMPARABLE_PRECIP`.
  DALA's ERA5 tiles and Open-Meteo's ERA5 archive are listed separately, because they can use different cells.

### WX-07 · Low · With Open-Meteo weather, or the archive fallback, the rainfall percentile is given for any number of years
- **Description:** the ERA5-tile path gives no percentile below 20 baseline years (`insufficient_baseline_years`,
  recurring mistake 6). The older Open-Meteo archive path (Open-Meteo weather, or the fallback when the ERA5
  tiles are missing) still ranks against any n > 0; only the dry-period notice requires 20 years. The archive
  normally returns 35 years, so this has not been seen. Found by the pre-check of 00d24a7 (F4).
  **Proposed solution:** apply the same 20-year rule in `_summarize`. **Status:** Open.
  *Update 2026-12-20 (same branch, after the second pre-check):* the rule now applies on every path; below 20
  years both percentiles are null with `percentileReason` `insufficient_baseline_years`
  (`test_open_meteo_weather_with_few_years_gives_no_percentile`, `test_fallback_archive_with_few_years_…`).
  **Status:** Fix implemented and merged (PR #32, 2026-12-22); not checked on production.

### WX-04 · Low (testing) · Browser suites still exercise the Open-Meteo path
- **Description:** the fixture backend serves recorded Open-Meteo responses, so the browser suites test
  the page with Open-Meteo-shaped weather. The ECMWF response has the same fields (plus optional ones), and
  the service path is covered by unit tests with synthetic tiles. **Status:** Open.

### PROD-03 · Low (UX) · A server error is shown as "http 500 (Internal Server Error)"
- **Description:** when the API fails without a coded reason, the section reads "Unavailable: http 500
  (Internal Server Error)". It is honest but technical for a farmer, and untranslated in Russian and
  Kyrgyz. **Proposed solution:** map `http_5xx` to a plain sentence in all three languages. **Status:** Open.

### DOC-06 · Low (process) · The self-review loop is a written rule, not an enforced one
- **Description:** `CLAUDE.md` requires every thread to run the suites, the `dala-review` skill and the `dala-reviewer` pre-check before reporting. Nothing checks that a thread did. CI enforces only what it runs: the test suites, the skill validator and the Markdown link check. A reviewer started by the implementing thread shares its model, and can share its blind spots (ENV-02). No scheduled review of `main` exists. **Proposed solution:** the fresh-thread review per pull request (`docs/TARGET_ENVIRONMENT.md` §1.1) stays the independent step; a scheduled weekly review of `main` can be added if the owner wants one. **Status:** Open.

### DOC-05 · Note · Documents written on 2026-12-18 use an older set of status words
- **Description:** `VERIFIED` in those documents means "an automated test or recorded check is cited", never field validation. The words now in use are in `docs/SKILLS.md`. Old entries are kept as written; `docs/README.md` explains the difference. **Status:** By design.

## Live test of the deployed site (added 2026-12-22)

Found by using https://kg-energy-dashboard.vercel.app on `main` `64a6f23` with one fictional field. All fixes below are in one
draft pull request (REVIEW_HANDOFF Entry L1), **IMPLEMENTED and TESTED, not LIVE VERIFIED**.

### LT-01 · High · "No clear image" was said when one existed
- **Description:** `/observations` read only the newest 6 passes and then answered `no_clear_scene`. For 7 Nov to 22 Dec 2026 it
  said that no pass was clear, while the earlier-seasons table used a clear image of 8 Nov from the same window: 6 of 11 passes
  had been checked. Reproduced from the container against live Earth Search. **Cause:** the pass limit was applied before looking
  at the clouds, and the answer did not say that passes were left out. `/history` had the same fault: it reads 1 to 3 images per
  season, chosen by the cloud cover of the whole tile, and said `no_clear_scene` if they failed.
- **Fix:** if none of the newest passes is usable, older ones are looked at in batches of four, newest first: the 20 m cloud mask
  of each, then the full analysis of those that are clear enough, until one gives a usable image. `no_clear_scene` needs
  every pass found to be read, a search that was not cut off and no unreadable image. Otherwise the status is
  `no_clear_scene_in_checked_passes`, or `scenes_unreadable` when images failed to read and none showed the field. An image that shows the whole field clearly but is refused by the other
  quality gates gives `clear_scene_not_measurable` (it was called "none clear" before); a field too small or narrow for the pixels starts
  no look-back. `search` and each season carry the counts. If a pass newer than the image shown could not be read, the page says so (`newerPassesUnread`).
  `/history` opens a further tile of a pass only when the first misses part of the field, and says how many of how many it checked.
  It opens at most twice the images asked for per season and stops after four failed reads in a row or 80 s. Seasons not
  reached are `unavailable`, also when only the current season's images fail to read: the price of not pressing a provider that
  does not answer.
- **Cost:** nothing more when a newest pass is clear. Otherwise at most one more search, the masks of 24 older passes (one read per
  overlapping tile until one covers the field) and 4 full analyses of five reads per tile. No search or batch starts after 45 s, a batch in which
  nothing could be read ends the look-back, and there is none when the newest passes already failed to read. One live run from the
  container: 6.2 s against 4.7 s before (measured before the batches were added).
- **On a busy server:** a request may first wait up to 60 s for a place (#38), and the 45 s above count from when the work starts. Waiting and
  look-back together can pass the page's 90 s, and the page then says that the data service took too long to answer. Not measured under load.
- **Remaining limits, all stated in the answer:** at most about 30 passes are judged (the page asks for 45 days; a 120-day window can
  hold about 59); a cut-off S3 fallback is not searched again. A field half outside the satellite's swath is still told that no image was
  clear enough. A read that has already started is not interrupted, so a stalled
  provider can still hold one of the two analysis slots after the page has given up (90 s). Memory on Render was not measured.

### LT-02 · Medium · Soil data is slow and sometimes fails
- **Description:** on the live site `/soil` failed twice after about 42 s and answered once after 33 s; without soil there is no
  water balance unless the grower types soil values. **Measured from the container (2026-12-22):** two points, 4.4 and 7.4 s for the
  mean, Q0.05 and Q0.95, then 1.6 and 2.1 s for the mean alone (run second, so provider caching may have helped). Later the same
  day another thread got no answer in 45 s at one point, neither for the mean alone nor for the full request.
- **Status:** **Open, no fix.** Asking for the mean alone was tried in PR #41 and taken back: it was not shown to end the time-outs, and
  the planned ranges for watering dates need Q0.05 and Q0.95. Next step: time `/soil` on production. A stored copy of SoilGrids for
  Kyrgyzstan would remove the dependency (larger work, owner decision).

### LT-03 · Medium · A value out of range failed the whole water balance without naming the field
- **Description:** an irrigation efficiency of 7 was sent and came back as "invalid request". **Fix:** `INPUT_LIMITS`
  (`frontend/lib/land/analysis/payload.ts`) marks the box, says the allowed range and stops the analysis before consent. This
  covers waterings of more than 300 mm, also when two on one day add up to more, and a planned watering of 0.
  `test_schema_contract.py` posts each limit, and values outside it, to `/water-balance`. Some lower ends are stricter than the
  service's (efficiency, flow, soil depth, field capacity). The largest depletion depends on the soil, so the service still
  checks that one and its message names it.

### LT-04 · Medium · The briefing said that the wet year improves an index that does not change
- **Description:** "The wet-year case improves the index to 39.0/100", the same as the dry year. The numbers are right: the reserve
  margin is below -20 % in all three cases (-26.5, -23.6 and -22.0 %), where that part of the index gives 0 of 25 points. **Fix:**
  the wording only (`scenario_impact_analysis`): equal indexes are called equal, with the reason and the three balances.
  **Limit:** the index still cannot tell the cases apart below that margin; changing it is a product decision.

### LT-05 · Medium · The Water page said that field analysis was not available
- **Fix:** the sentence now points to My Land.

### LT-06 · Low · Indicators were hidden in a scroll box on short windows
- **Description:** at 1024 × 768 only 198 of 368 px of the indicator list was visible, without a hint. **Fix:** the page grows instead.

### LT-07 · Low · The busiest month lay outside the 12 months named beside it
- **Description:** "Demand over the next 12 months" named December 2027, from the 18-month chart. **Fix:** the peaks come from the first
  12 forecast months, in `/electricity/forecast` and in the Streamlit app.

### LT-08 · Low (accessibility) · Every empty number box was announced as "Not a number"
- **Fix:** the message exists only while the value is wrong and is linked with `aria-describedby`. Checked through the accessible
  names in Chromium; not with a real screen reader.

### LT-09 · Low · Display faults: ET₀ comparison "over 0 days", overlapping map labels, credits behind the phone sheet
- **Fix:** the comparison and its line appear only when Open-Meteo's own ET₀ exists; a label that would cover a more important one
  is hidden (`frontend/lib/declutter.ts`); the credits sit above the sheet, which is now opaque. **Limit:** on a phone some
  plant names are hidden until the map is zoomed or turned; the charts and tables still list them.

### LT-10 · Low (UX) · Seen in the same test, not changed
- Navigation labels wrap to two lines at 1024 px, the phone sheet repeats "My Land" and "Add field", and the Methodology source
  table does not list the field-analysis sources. **Status:** Open.

### LT-11 · Low (testing) · The My Land suite read the map while it was still moving, once
- **Description:** on 2026-12-22 `my-land.e2e.mjs` check 8 failed once ("map focused: … zoom 10.6", expected above 13) while two other test
  suites were running on the same four cores; the next run on its own passed 22/22 (zoom 16.2). `settle()` treats a map that did not
  change for 0.8 s as still, so a stalled frame loop can end the wait early. That is the likely cause from the code, not reproduced on
  purpose. This suite does not run in CI. **Proposed solution:** wait for MapLibre's own `isMoving()` to be false. **Status:** Open.

### LT-13 · Low (testing) · A click in the My Land suite passes its 15 s limit on a busy computer
- **Description:** `my-land.e2e.mjs` check 2, the click on "Analytics", failed at its limit while the stage suite ran beside it; `main` `d89fe6c` failed the
  same way in 2 of 2 such runs. Measured by the reviewer of PR #41: 2.6 to 6.2 s on a quiet computer on both versions; with 3 of 4 cores busy 8.5 s on
  average on `main` and 9.3 s at `ccfb7a1`, 6 clicks each, too few to call a difference. The cause of the slow click is not known. **Until then:** run this
  suite on its own; do not raise the limit without measurements. This suite does not run in CI. **Status:** Open.

### LT-12 · Medium · A value typed right after opening the analysis form could be replaced
- **Description:** the form could be used before the inputs saved on the device were read; when they arrived they replaced what had been
  typed, without a word. Older than PR #41; found because check 9 of `field-analysis.e2e.mjs` failed in CI, on Chromium at `238646b` and on
  both engines at `fba432d`. **Fix:** the form and its button stay locked until the saved inputs are read. **Status:** TESTED: with the store held busy
  for 2 s the typed value was lost on the old form and is kept now (Chromium, WebKit). The lock made a silent browser store worse: the form stayed
  locked for good (separate review, F2). After 5 s (`STORAGE_WAIT_MS`) the form now unlocks with its default values and says that saved analyses
  could not be read (check 10). The first version of that limit (`83de9d8`) lost data: when storage was only slow, the next analysis replaced the saved
  record, recorded waterings included (re-check, R1). **Rule now:** nothing is written over a saved record that the form has not read. A late record fills an
  untouched form; if the form is in use, the record is kept, the new analysis is not saved, and the page says so. A save that succeeds late takes its
  message back (R2). A first save that still waits for
  storage is one step in the database, so deleting the field or clearing removes it too (R4, check 14; at `ccfb7a1` one analysis stayed on the device), and
  a second analysis in the same form replaces the first (check 15). TESTED with slow storage (checks 11, 12, 14 and 15, Chromium and WebKit). Two tabs open on the same field still overwrite each other, as before.

## 3. Pre-existing issues (water and electricity analytics, backend, process)

These predate My Land and are unchanged. IDs follow the existing-system audit of 2026-12-18.

| ID | Sev. | Issue | Affected feature | Status |
| --- | --- | --- | --- | --- |
| D1 | High | National fallback is a synthetic formula series (2000–2024), not real data; electricity endpoints keep serving it, labelled `availability: "fallback"`; only the PDF is blocked | Balance, forecast, risk, overview | Mitigated (labelled) |
| D2 | High | River flow is modelled GloFAS for one grid cell, not gauged; relative anomalies can also be wrong in sign and size (HY-01) | Water page | Documented |
| D4 | High | Monthly electricity history is synthetic (annual totals × fixed weights) | Forecast, Security Index | Documented |
| D7 | High | Toktogul volumes: only 4 press-quoted values are shown; ICWC bulletins print more (HY-02) | Water page | Documented |
| D3 | Medium | GloFAS baseline limited to 1997–2024 and includes the evaluated years | Flow anomaly | Documented |
| D5 | Medium | Forecast range (±1.64 σ) uncalibrated and constant width | Forecast chart | Partly documented |
| D6 | Medium | Forecast anchored to January after the last data year; long extrapolation to today | Forecast | Documented |
| D8 | Medium | Security Index weights/thresholds are planning assumptions | Risk | Documented |
| D9 | Medium | Hydro multiplier does not enter the index; scenario scores can be identical | Risk scenarios | Partly documented |
| D10 | Medium | Only net imports available; residual ≈ 0 by construction | Balance | Documented |
| D12 | Medium | Regional data: one year, ПЭС areas ≠ oblasts; silent year substitution | Regions | Mostly documented |
| D11, D13–D16 | Low | Unflagged interpolation; descriptive carry-over correlation; unweighted season mean; two definitions of "dry" (D15, ended by HY-01); snapshot provenance | Various | Open/Documented |
| B1 | Medium | `next_12_months_twh` sums fewer than 12 months when `months < 12` | `/electricity/forecast` | Open |
| B2 | Medium | Summer peak falls back to the minimum month when no Jun–Aug month is in the horizon | `/electricity/forecast` | Open |
| B3 | Medium | Cache refresh is synchronous; a transient upstream failure caches fallback for a full TTL | All endpoints | Open |
| B4–B11 | Low | In-process cache only, cold starts; uncached CSV reads; unhandled 500 paths; `data_mode` reflects OWID only; `retrieved_at` is load time; no auth or per-visitor rate limit (request size and concurrent work are limited since 2026-12-22, DECISIONS D-API-01), CORS allows any `*.vercel.app`; `restriction_note` holds a URL; hard-coded Toktogul coordinates | API | Open/Documented |
| F1 (site) | Medium | Methodology PDF link stays active in fallback mode and returns a 503 body | Methodology | Open |
| F2–F6 (site) | Low | Hand-maintained TS types; per-tab cache; real-GPU performance not profiled; unused `/exports` index; no frontend unit tests in CI | Frontend | Open |
| T1 | Medium | Core tests are not network-isolated (`tests/test_data_contract.py` calls OWID/World Bank live) | Tests | Open |
| T2–T6 | Low | Holt-Winters output pinned to statsmodels version; untested paths; Python versions diverge (3.11/3.12/3.13); docs drift (README still describes branch `v2-redesign`); two UIs maintained in parallel | Process | Open |

Full descriptions and evidence for D, B, F (site) and T items: see the existing-system audit
reproduced in `docs/MATHEMATICS.md` (formulas and limitations), `docs/API_REFERENCE.md` (endpoint
behaviour) and `docs/DATA_SOURCES.md` (source limitations).


### HY-01 · High (accuracy) · Dry and wet labels on modelled river flow were often wrong (found and fixed 2026-12-22)
- **Issue:** the site applied "more than 20 % below or above the 1997–2024 average" to GloFAS flow and called the
  seasons dry or wet. The same rule on the official April–September Toktogul inflow, compiled from the bulletins of the
  Interstate Commission for Water Coordination (`www.cawater-info.net/library/rus/icwc/`), gives another class in 8 of
  29 seasons (95 % range 15–46 %): 1998, 2007, 2016, 2020, 2021, 2022, 2025 and 2026. 2003 has no official value.
  Five of the last eight seasons were wrong, and "8 below-average seasons in a row" is 2 in the official record.
- **The count depends on the 20 % limit:** 10 seasons differ at 10 % and 15 %, 7 at 19 %, 6 at 25 % and 9 at 30 %. Two
  seasons sit at the edge in the official record: 1997 (−20.3 %) and 2016 (+19.6 %). At every limit tried the labels are
  wrong for at least 6 of 29, so the conclusion does not rest on the limit.
- **Not reproducible from this repository:** the official values are not committed because their reuse terms were not
  checked. Read on 2026-12-22: bulletins no. 22 to 121 (`NN-ru.pdf`), inflow to Toktogul summed over April to September,
  against the mean of 1997–2024. 1997 and 1998 come from
  gauge 16936 of the open CA-discharge set (`zenodo.org/records/8147591`), because the bulletins start later. Every "8 of 29" in these documents and in the code
  rests on this calculation. The fresh-thread review of PR #44 repeated it with its own script and got the same 8.
- **Cause:** not known. GloFAS gives about 32 % of the official inflow in 1997–2018 and about 26 % in 2019–2026.
- **Fixed on the branch of REVIEW_HANDOFF Entry H1:** labels, colours and count removed; warning added (D-HY-01). This
  also ends the two definitions of "dry" (D15).
- **Merged** as #44 on 2026-12-22. The new API and the new page text were read on production the same day.
- **Open:** (1) `classification`, `threshold_pct` and `dry_season_streak` (always null) stay in the API for older pages;
  remove them, `SEASON_THRESHOLD_PCT` and their two tests after the new page is live. (2) The size of the modelled
  differences is still likely too low for recent years; the page warns but does not correct it. (3) Monthly differences
  use the same model and were not checked against official values. (4) Showing official inflow waits for its reuse terms.

### HY-02 · Medium (accuracy) · The site said that regular Toktogul volumes are not public, but they are (found 2026-12-22)
- **Issue:** the pages said that only a few public volume figures exist and that regular figures had been restricted
  since May 2025. The bulletins named in HY-01 go on printing the volume: no. 113 gives 11,374 million m³ for 1 October
  2025 and no. 121 gives 11,400 for 1 October 2026. The claim is older than PR #44, which does not change it.
- **Where:** `frontend/features/analyses.tsx` (reservoir reading), `features/explore/Story.tsx`,
  `components/map/MapOverlay.tsx`, `app.py`, `backend/app/api/water.py` (reservoirs note), and D7 above.
- **Status:** wording corrected in the pull request of REVIEW_HANDOFF Entry H2. Open: showing the volumes themselves waits for the bulletins' reuse terms.

## 5. Phase 5 accounts and sync (development flag, added 2026-12-18)

### P5-01 · High (product/privacy) · Not deployable yet
- **Description:** no managed database, no identity provider, no privacy policy or data-processing terms. Everything was tested on a disposable local PostgreSQL 16 + PostGIS 3.4 cluster with locally generated test identities. **Status:** Open (owner decision: provider, hosting, policy).

### P5-02 · Medium · Browser sign-in not exercised against a real provider
- **Description:** the OIDC authorization-code + PKCE adapter (`lib/land/sync/oidc.ts`) is unit-tested with a fake provider only. Token audience/claims of a real provider (e.g. access token vs ID token) must be checked. **Status:** Open.

### P5-03 · Medium · Copy only, no two-way sync
- **Description:** the opt-in flow copies device → account and the HTTP repository can work against the account, but the app does not switch repositories or merge changes between devices; differing records are reported as conflicts and left alone. **Status:** By design for this increment.

### P5-04 · Low · One connection per request
- **Description:** no connection pool; fine for a development flag, not for production load. **Status:** Open.

### P5-05 · Low · Sign-out is per tab
- **Description:** the session lives in sessionStorage; "Sign out" clears it but does not end the provider session (no RP-initiated logout yet). On a shared device the user should also sign out at the provider. **Status:** Open.

### P5-06 · Medium · Copies over 500 farms or with lost responses were mishandled (found 2026-12-19, fixed)
- **Description:** one request could carry more than 500 farms or ids (refused by the API); a lost response dropped created records from the undo receipt; undo deleted records edited after the copy. **Fix:** chunked requests, pre-copy id read and in-flight ids, version-guarded undo. **Status:** Resolved (pending review).

### P5-07 · Low · Cloud sync dialog is English only
- **Description:** the Phase 5 dialog (including the new "kept" message) is not in the Phase 6 catalogues because the branches are separate. **Status:** Open; translate when #13 and #14 are combined.

## 4. Field analysis (Phases 2–4, branch `claude/project-thread-1o3852`, added 2026-12-18)

### FA-01 · High (product) · No field validation
- **Description:** soil-water, irrigation and index outputs have not been compared with measurements on any farm. The UI says so in the panel header.
- **Proposed solution:** pilot protocol in `docs/reports/fieldanalysis/VALIDATION.md` §8. **Status:** Open.

### FA-02 · High (product) · Winter wheat is not supported
- **Description:** winter wheat needs vernalisation and degree-day staging; the planner refuses it (`unsupported_crop`), as well as rice, alfalfa, orchards, pasture and greenhouse crops. **Status:** Open.
- **Update 2026-12-22 (PR #36, merged):** an experimental stage model exists in the backend, off by default (MATHEMATICS §15.7a, DECISIONS D-FA-16). IMPLEMENTED, TESTED, not FIELD VALIDATED. Growers still cannot use it. Open before it could be offered:
  1. **Parameters:** none is from a Kyrgyz variety. Published ranges put flowering 3 to 4 weeks apart in Chuy and more in Naryn. Needs observed heading or flowering dates for local varieties (for example from Sommer et al. 2013 or the pilot).
  2. **Temperatures since sowing:** the weather endpoint gives at most 92 past days, less than an autumn sowing needs in spring. The caller must supply the series, or an observed flowering date.
  3. **Page:** no input for winter wheat, no texts for its reasons, no en/ru/ky strings.
  4. **Winter:** snow storage, melt and frozen soil are not modelled, so after a winter rest the balance starts at spring growth from a new observation or named scenarios.
  5. **Cold spring weeks:** the rule for a return to winter rest uses development stage 0.5, which has no source. In Naryn it still ends the balance after a cold week in early May (REVIEW_HANDOFF WW1, Q1).
  6. **Temperature source:** ERA5 and ERA5-Land give central flowering dates 8 to 17 days apart in the same season (MATHEMATICS §15.7a). Choose and check one source before use.
  7. **Pilot records:** a frozen winter wheat forecast is marked only by its crop name; score it apart from the other crops (the evaluation does not separate them yet). The forecast-file check covers the inputs inside `winterWheat` since PR #37: dates, flowering date, and a latitude of at most one decimal. The API itself accepts a finer latitude, so a page that sends it must round first.
- **Status:** Open; rice, alfalfa, orchards, pasture and greenhouse crops unchanged.

### FA-23 · Low · A vanishingly small field area gives HTTP 500
- **Description:** `areaHa` 5e-324 passes the `> 0` check and overflows a division, for every crop. Found 2026-12-22 (REVIEW_HANDOFF WW1, Q4); older than that pull request. **Fix:** a realistic minimum area at the API. **Status:** Open.

### FA-03 · Medium · Open-Meteo free API and EOX basemap are non-commercial
- **Description:** the free Open-Meteo API is for non-commercial use; commercial use needs a paid plan. Same for EOX (K-01). **Status:** Deferred (owner decision).

### FA-04 · Medium · One tile per pass, no seam mosaicking
- **Description:** when a field straddles two MGRS tiles, the tile covering most of the field is analysed and the flag `field_not_fully_covered_by_one_tile` is shown; the valid-area gate then often blocks the index. **Status:** Open.

### FA-05 · Medium · Earth Search Collection 1 archive gaps
- **Description:** `sentinel-2-c1-l2a` has no items for tile 43TDH in 2017 and 2022, few in 2018. History shows `no_scene` for those years. The older `sentinel-2-l2a` collection could fill gaps but has different offsets; not used. **Status:** Open.

### FA-06 · Medium · Deployed timing untested
- **Description:** history took about 30 s live in the container. Vercel's proxy to an external backend allows 120 s; a sleeping Render free instance adds a cold start. Not measured on the deployed stack. **Status:** Open. *2026-12-20:* still unmeasured: the production run failed before any scene was read (PROD-01). *After #24 (production, 2026-12-20):* `/observations` 4.0 s (repeat 3.6 s), `/history` 5 years × 2 scenes 12.0 s, whole page 17 s, on a warm instance; a cold start added about 33 s to the first request of the morning. **Status:** Measured once on production; not under load. Locally, against live Earth Search, `/observations` (up to 4 scenes) and `/history` (1 year back, 1 scene per season, smaller than the page's request) each took about 3 s for a 1.4 ha fictional field.

### FA-07 · Medium · SoilGrids basis assumption and coarse resolution
- **Description:** retention values are assumed to refer to fine earth and are reduced by coarse fragments (unverified); 250 m model values; the REST service is labelled beta by ISRIC and may be unavailable. Manual soil values are offered. **Status:** Open.

### FA-08 · Low · ERA5 drizzle at the demo point
- **Description:** recorded ERA5 summer days show light rain on most days, likely reanalysis drizzle bias; P7/P30 can be overstated. A field rain gauge is the suggested measurement. **Status:** Open.

### FA-09 · Low · Model run time unknown
- **Description:** Open-Meteo does not return the forecast model run time; the panel shows the retrieval time instead. **Status:** By design for Open-Meteo; ECMWF tiles report the run (`issueTime`), shown in the panel (2026-12-20).

### FA-10 · Low · WebKit / Safari untested
- **Description:** the WebKit binary cannot be downloaded in the container; the analysis panel was tested in Chromium (desktop and Pixel 7 emulation) only. **Status:** Open.

### FA-11 · Low · Single crop coefficient only
- **Description:** no dual Kc (no separate soil evaporation), linear root growth, runoff and capillary rise default to 0. Early-season water use after rain is therefore approximate. **Status:** Deferred.
- **2026-12-20:** quantified in MATHEMATICS §19.3 (M1-P1): FAO-56 Annex 7 gives K_c,ini ≈ 0.48 instead of 0.30 for maize furrow-irrigated every 10 days at ET₀ 4 mm/d, about 22 mm over the initial stage. Still Deferred until pilot readings can show the benefit.

### FA-13 · Low · Example 38 gap explained (added and closed in audit 2)
- **Description:** the engine differed from the printed FAO-56 Example 38 column by up to 0.75 mm (day 10). Cause: the table's day-10 irrigation is a full refill of the unrounded 27.46 mm depletion, printed as 27. With that, all days are within 0.505 mm (display rounding). **Status:** Resolved; check `ex38_day10_full_refill_explains_largest_gap` in `run_audit.py`.

### FA-14 · Low · Water-balance response is about 130 KB
- **Description:** replay rows for three scenarios over the season dominate the body; slow on 2G/3G. Proposed: send replay only for the last 14 days unless asked. **Status:** Open.

### FA-15 · Medium · Constrained scheduler trusts forecast rain
- **Description:** the experimental scheduler minimises water using forecast rain; when the rain fails its plan can be worse than greedy refill (4 vs 2 stress days in the wheat case). It is disabled and not in the UI. **Status:** By design until a risk-aware version exists.

### FA-16 · Medium · Live providers not re-verified with the new request
- **Description:** the frontend now asks for 8 forecast days (today + 7). Fixture and unit tests pass; the live Open-Meteo call was not repeated because the container blocks it. **Status:** Open (check in the owner's browser or after deploy).

### FA-17 · Medium · Implausible soil capacity was accepted silently (found and fixed 2026-12-18)
- **Description:** the boundary-case matrix found that θFC 0.150 / θWP 0.149 (a likely typing error) gave status "ok", TAW ≈ 1–2 mm and daily refill amounts with no warning. **Fix:** a rooted layer with θFC − θWP < 0.02 m³/m³ adds flag `implausibly_low_water_holding_capacity`, reason `soil_capacity_implausible`, and withholds the single amount; the panel explains it. **Status:** Resolved (pending review). Threshold is a judgement (below FAO-56 Table 19 sand 0.05–0.11 with room for stony layers); see MATHEMATICS §15.8.

### FA-18 · High · Daily pump limit ignored water already applied that day (found 2026-12-19, fixed)
- **Description:** the 24-hour check looked at each planned event alone, so 25 mm recorded + 25 mm planned on one day at 10 L/s on 2 ha (34.7 h) was shown as deliverable. **Fix:** per calendar date, recorded + additional water; generated schedules and the optimiser use what is left. **Status:** Resolved (pending review). **Assumption:** recorded water used the same supply; if it came from another source the check is conservative.

### FA-19 · Medium · Planned watering outside the modelled days vanished (found 2026-12-19, fixed)
- **Description:** events after the season end (or after a missing weather day) were dropped silently while a single amount was still offered. **Fix:** `excludedEvents` with reasons, comparison marked incomplete, single amount withheld. **Status:** Resolved (pending review).

### FA-20 · High (deployment) · New page could not read the old backend's water balance (found 2026-12-19, fixed)
- **Description:** a v2 frontend with the v1 backend on main showed "incomplete result". **Fix:** version checked first, explained as `service_version`; v1 is never rendered; `/status` reports `waterBalanceSchema`; contract test. **Status:** Resolved (pending review). Rollout steps in `docs/DEPLOYMENT.md`.

### FA-24 · Medium · Limits of the ranges for the watering date and amount (2026-12-22, open)
- **Not calibrated:** nothing shows how often the real date falls inside a range. Needs pilot readings (MATHEMATICS §15.13).
- **Shared rain bias is left out:** ECMWF rain was 1.3–1.8 times the gauges at valley stations, so real shortages may come earlier than the range says (MATHEMATICS §15.13, Limits). Applying a correction needs an owner decision.
- **Depends on `/soil` requesting SoilGrids Q0.05 and Q0.95.** Without them the page shows no range for a mapped soil. `test_soil_request_asks_for_the_low_and_high_map_values` fails if they are dropped.
- **The late end can move by up to about 3 days** between seeds when few runs reach it; the seed is fixed, so a user does not see it move for equal inputs.
- **Saved results** from before the change, answers from an older backend and maps without low and high values show the single date, called a rough estimate.
- **Very small efficiency values** (below about 1e-305) make the answer infinite: without ranges some still end in HTTP 500, as on `main`.
- **Entries typed while saved inputs are still loading are lost** (a moment after the panel opens; seen by an automated test in WebKit). Fixed by the form lock of PR #41 (LT-12). **Status:** Open for the other points.

### FA-21 · Medium · Overcast days raised ET₀ through a negative net longwave term (found 2026-12-20, fixed)
- **Description:** FAO-56 eq. 39 was applied with Rs/Rso limited above only. Below 0.26 the cloud factor is negative and Rnl < 0, which adds energy and raises ET₀ (0.15–0.30 mm/d on synthetic overcast days; MATHEMATICS §19.2, M1-03). **Fix:** Rs/Rso limited to 0.3–1.0 (ASCE-EWRI 2005 eq. 18), flag `rs_rso_below_0.3_limited`, regression tests in `backend/tests/test_fa_math_verification.py`, engine `dala-fa-0.2.1`. **Status:** Resolved (pending review).

### FA-22 · Low · Results saved by an older engine (fixed); overcast-day flag has no UI text (open)
- **Description:** `frontend/lib/land/analysis/payload.ts` builds its local cache key with `ANALYSIS_MODEL_VERSION = "dala-fa-0.2.0"`. After the backend moves to 0.2.1, a result cached on a device before the change is shown again until the field's inputs change. Only overcast days differ (FA-21). The file was left alone because other work is changing My Land at the same time. **Fix:** set the constant to the backend's engine version in the next frontend change, or read it from `/status`. **Status:** Open.
- **Also (fresh-thread review, 2026-12-20):** the flag `rs_rso_below_0.3_limited` reaches the response in `et0_flags` but has no UI text, so a user does not see that ET₀ was limited on a heavily overcast day. Same frontend PR.
- **Update 2026-12-22:** the cache key is fixed: the page names `dala-fa-0.2.1`, `test_schema_contract.py` fails when it differs from the backend's `ENGINE_VERSION`, and a saved result whose satellite, history or water-balance section names another engine version is not shown again. TESTED. Limit: `/weather` returns no engine version, so two results saved during an update are not caught: one with only weather in it, and one whose weather came from the old backend and whose water balance came from the new one (the page passes ET₀ from the first to the second; found from the code, not reproduced, and only possible while the backend changes over during one analysis). A later backend change could add `engineVersion` to `/weather`. The page also says that hidden results are out of date (it said that nothing had left the device; review of PR #34, TESTED). **Still open:** that `/weather` limit, and the UI text for `rs_rso_below_0.3_limited`.

### FA-12 · Low · Container cannot reach several providers
- **Description:** Open-Meteo, SoilGrids and the Earth Search STAC API are blocked in the development container; they were exercised through recorded fixtures (captured live in the owner's browser) and, for Sentinel-2, through the reachable S3 bucket. **Status:** By design (environment), documented in TESTING.md.

## Farmer app (test build, added 2026-12-22)

### APP-01 · High · Never compiled or run on an iPhone
- **Description:** the Xcode project was generated on Linux. Compiling, speed, drawing by finger, location and storage in the app are unknown. The browser suite serves the files from `http://127.0.0.1`; the app's own address is only imitated. **Proposed solution:** `docs/MOBILE_APP.md`, phone check list. **Status:** Open, needs the owner's Mac and iPhone.

### APP-02 · High · Watering typed without an analysis is lost, and an offline analysis replaces the last good result
- **Description:** also on the website. Inputs in the analysis panel are stored only when an analysis runs. A run in which every section fails is stored over the previous result (`AnalysisPanel.tsx`, `start`). Reproduced 2026-12-22 on `6c8cd30` in Chromium with the network blocked. **Status:** Fixed by #47, which this branch contains (REVIEW_HANDOFF Entry K1). TESTED in the packaged app files with no connection on Chromium and Playwright WebKit (farmer-app suite, check 6); not on a phone.

### APP-03 · Medium · Export in the app is not confirmed on an iPhone
- **Description:** a download link does nothing inside the app, although the page said "Exported" (found by reading Capacitor's source). Export now writes a temporary file, opens the phone's share window, and says "Exported" only when the farmer finished there. TESTED through the real Capacitor library with stand-ins for the phone's functions. A second tap while the share window is opening does nothing; before, it failed and removed the file being shared. **Status:** Open until check 10 of `docs/MOBILE_APP.md` passes. The new Russian and Kyrgyz message is a draft (P6-01).

### APP-04 · Medium · No map background without a connection
- **Description:** field outlines and region borders appear on an empty background, with "Satellite imagery is not loading". The imagery licence (K-01) does not settle whether pictures may be stored on a phone. **Status:** Open.

### APP-05 · Low · Some text says "this browser"
- **Description:** privacy and consent texts were written for the website, in three languages. One message says to clear site data in the browser settings, which an app does not have. **Status:** Open; change together with the native-speaker review (P6-01).

### APP-06 · Medium · Fields in the phone's web storage may be cleared by iOS
- **Description:** [Capacitor's storage guide](https://capacitorjs.com/docs/guides/storage) says iOS may reclaim IndexedDB when space is low. **Proposed solution:** store fields in a native database before farmers rely on the app. **Status:** Open.

### APP-07 · Medium · Cloud copy cannot work from the app
- **Description:** cloud copy is off everywhere. If it is enabled later, the app could add records but not change or delete them: the API's cross-origin rules allow only GET and POST, and the website avoids them by using its own address. Sign-in would also not return to the app. The farmer app build refuses `NEXT_PUBLIC_LAND_SYNC=1`. **Proposed solution:** design app sign-in (a system sign-in sheet or a universal link) and allow the needed methods for the app's origin only. **Status:** Open.

### APP-08 · Medium · A phone backup may contain the fields
- **Description:** the app says fields are saved only on this device. iPhone backups normally include app data, and nothing here excludes it, so a copy may go to iCloud or a computer. Not tested. Excluding it would remove what may be the farmer's only copy (APP-03). **Proposed solution:** test it (`docs/MOBILE_APP.md`, check 9), then say so in the app in three languages. **Status:** Open; settle before anyone but the owner uses the app.

### APP-10 · Low · The app's privacy file covers only what the app reads on the phone
- **Description:** `mobile/ios/App/App/PrivacyInfo.xcprivacy` gives the reason Apple asks for when an app reads file dates (`C617.1`, required by the [Filesystem plugin](https://capacitorjs.com/docs/apis/filesystem)). It does not list collected data. The app sends a field's outline to DALA after consent, so decide what to declare before an upload to App Store Connect. Not checked in Xcode. **Status:** Open; not needed for a build put on a phone by cable.

### APP-09 · Low · The packaged page has no Content-Security-Policy
- **Description:** the website has none either, but in the app injected script could also reach Capacitor's built-in functions. No way to inject script was found. **Proposed solution:** a policy that allows only DALA and the map and search services. **Status:** Open.

## 7. Pilot data capture (Phase 8, branch `claude/phase8-pilot-1797620000`, added 2026-12-18)

| ID | Severity | Status | Issue |
| --- | --- | --- | --- |
| P8-01 | High | Open | No field data. Everything is preparation and a synthetic dry run; it must not be cited as validation. |
| P8-02 | High | Open | Consent exists in English only. Kyrgyz and Russian consent must be written or reviewed by a native speaker before use; not machine-translated on purpose. |
| P8-03 | Medium | Open | Store is local JSONL, single writer, unencrypted at rest. Keep it on an encrypted device; concurrent writers are not supported. |
| P8-04 | Medium | Open | Location rounded to 0.01° (~1 km). For an isolated plot this may still identify the farm; consider 0.05° for anonymised reuse. |
| P8-05 | Medium | Open | No sensor chosen; calibration guidance is generic. Uncalibrated readings are accepted with a warning and should be used for timing/trend only. |
| P8-06 | Low | Open | The late-snapshot rule checks soil-moisture outcomes only and allows a 1 h grace period. |
| P8-07 | Low | Open | Free-text contact detection is a regex (phone/e-mail); it will not catch a name. Field teams must not write names. |

## 8. Evaluation pipeline (Phase 7, branch `claude/phase7-evaluation-1797630000`, added 2026-12-18)

| ID | Severity | Status | Issue |
| --- | --- | --- | --- |
| P7-01 | High | Open | No ground truth. All results so far are synthetic and say nothing about DALA's accuracy. |
| P7-02 | Medium | Open | Target treats one sensor depth as representative of the whole root zone and reuses the snapshot's soil values; layered or shallow-sensor setups will be biased. |
| P7-03 | Medium | Open | With 2–3 fields, metrics have wide uncertainty; no confidence intervals on the metrics themselves yet (bootstrap by field is the next step). |
| P7-04 | Low | Open | Public in-situ soil-moisture data (e.g. ISMN) not searched; a labelled hindcast could use it. |
| P7-05 | Low | By design | The synthetic test's forecaster sits in the "dala_fao56" slot but is a generator with an injected error, not DALA. |
| P7-06 | High | Fixed 2026-12-19 | Unmatched or mixed synthetic/real records could mark a report "evidence ready" and a custom label replaced the data label (morning review finding 3). |
| P7-07 | High | Fixed 2026-12-19 | Later corrections changed past persistence baselines and training outcomes (finding 4, evaluation part). |
| P7-09 | High | Fixed 2026-12-19 | Readiness counted raw test rows, so a report could be "scored" and adequate with zero compared rows (review round 2). |
| P7-10 | Medium | Fixed 2026-12-19 | The 10-day persistence limit used whole days and accepted readings up to 263 h old. |
| P7-08 | Medium | Open | Eligibility thresholds (2 fields, 30 test pairs, 5 issue dates, n ≥ 10 per group, 3 fields for leave-one-out) are judgement calls. |

| P8-08 | High | Resolved (pending review) | Later corrections changed what the store reported as known in the past (found 2026-12-19). Observations now keep versions; `effective_observations(as_of=…)`. |
| P8-09 | Medium | Resolved (pending review) | There was no way to record a consent withdrawal (only a field on the participant that could not be changed). New `Withdrawal` record. |
| P7-11 | High | Resolved (pending review) 2026-12-20 | Fix: `build_pairs` skips readings with irrigation between issue and reading (`irrigation_after_issue`) and readings after irrigation the forecast could not have known (`irrigation_unknown_at_issue`, review finding M1); re-dated events keep their duration (M2); METHOD §3 rule 10, D-P7-07. Original issue: the frozen forecast is the no-additional-irrigation branch and `build_pairs` does not read irrigation observations, so irrigation applied after the issue time would be scored as forecast error. Score such pairs separately or replay them as a labelled hindcast before any real run (found while planning, 2026-12-20; `docs/pilot/PILOT_PLAN.md` §7). |
| P7-12 | Low | Open | Training pairs (`Pair.as_known_at`) are filtered on the latest outcome time; a correction that moves a reading across an irrigation start on the same comparison date can let an earlier version into training (fresh-thread review of `eb1dff1`). Pairs lost to the irrigation rules are not yet reported by lead, so the dry-down bias of the kept set is not visible. |
| P7-13 | Medium | Resolved (pending review) 2026-12-20 | "Known at issue" was read from the pilot store, but the forecast used only its own request's `irrigationLog`, so water missing from the request was scored as DALA error and water in it but entered late lost a pair; a depth corrected after issue was scored too (second fresh-thread review of `a973889`). Fix: METHOD §3 rule 10 (P7-13 part), D-P7-08. Fresh-thread review of #31 (`4211255`): M1 the log's depth was not compared with the store's (fixed: `irrigation_depth_differs_from_forecast_inputs`, `irrigation_depth_unverifiable`); L1 a request without `irrigationLog` fell back to store times (fixed: `irrigation_log_missing_from_inputs`). Not fixed: the skip label `lead_0_same_day` also covers a before-noon reading on the issue day (lead −1), behaviour correct, label imprecise; logged water with no store record is scored and only counted in the audit (review L2); with `stageOverride` the replay start has no lower bound, which can only skip extra pairs (review I1); with a log, a record corrected after issue to the depth the log already had is still skipped as corrected (conservative). |
| P8-11 | Medium | Resolved (pending review) 2026-12-22 | The web page could not save a forecast for `pilot.py snapshot`. Fix: "Save forecast file" under the water result (`dala.forecast.export.v1`) and `snapshot --forecast`; the 24-hour limit is a judgement (D-P8-10). |
| P8-12 | Low | Resolved (pending review) 2026-12-22 | No record shape for soil moisture measured directly on a core. Fix: `Observation.core` holds the weighings and must give the recorded value (D-P8-09). |
| P8-13 | High | Open, needs a lawyer | The consent draft must meet the Digital Code, which replaced the 2008 law in February 2026. Read 2026-12-22 from an unofficial copy (the official site was not readable): consent must be provable, not written as such; 11 gaps listed in `docs/pilot/CONSENT_LAW_REVIEW.md`, draft v0.2 answers what it can. Remaining: check against the official text, the lawyer's questions, and the owner's blanks (responsible person, contact, end date, recipients). |
| P8-14 | Low | Open | Consent can be withdrawn only as a whole: `Withdrawal` has no field for a single point, while consent draft v0.2 lets a grower stop one of the four (2026-12-22). Until then note it and stop recording that kind by hand. |
| P8-15 | High before real use | Open | `pilot.py export` includes growers who declined point 4 (use in a report) and growers who withdrew; the data dictionary says the store respects every tick. Needs two exports: one grower's own records, and a report export limited to consenting, active growers. Export files are also readable by other users of the computer (found by the security pre-check of PR #37, 2026-12-22). |
| P8-16 | Low | Open | Typed notes reach the CSV exports unchanged, so a cell starting with `=` could run as a formula in a spreadsheet; the field area is kept at full precision and, with the 1 km position, could single out one plot (extends P8-04) (security pre-check of PR #37, 2026-12-22). |
| P8-17 | Medium | Resolved (pending review) 2026-12-22 | A forecast file frozen under the wrong field was stored with only a warning, scored against that field, and could not be taken back (re-check of `effc76a` on PR #37, R1). Fix: a doubtful match is refused unless `--same-field` is given, and `pilot.py retract` leaves a snapshot out of scoring and is counted in the reports. Two fields with the same crop, planting date and nearly the same area still cannot be told apart. |
| P8-18 | Low | Open | `pilot.py snapshot --request --response` does not compare the forecast with the field record, so a forecast for another crop, area or planting date is stored without a warning (pre-check of PR #37, 2026-12-22; older than that PR). Use `--forecast` files in the pilot. |
| P8-10 | Low | Open | A correction's time is when it is recorded (1 h tolerance). A correction typed late on paper and entered days later counts from the entry, which is the safe direction for evaluation. |

## 6. Interface languages (Phase 6, branch `claude/phase6-i18n-1797612127`, added 2026-12-18)

### P6-01 · High (product) · Russian and Kyrgyz texts are unreviewed drafts
- **Description:** written by Claude without native review; agronomy terms (field capacity, wilting point, depletion) are the most likely to be wrong or unnatural. The UI shows a "draft" marker. **Proposed solution:** native Kyrgyz and Russian reviewers with farming knowledge go through `docs/i18n/GLOSSARY.md`, then the catalogues. **Status:** Open (needs people).

### P6-02 · Medium · Some analysis sentences stay English
- **Description:** sentences generated by the server (out-of-season reasons, provider notices, soil caveats, sensitivity "measurement" hints, payload validation details) and licence attributions are English in every language. The ru/ky analysis panel says so. **Proposed solution:** server returns codes plus parameters; the browser renders them. **Status:** Open.

### P6-03 · Low · Date pickers follow the browser language
- **Description:** `<input type="date">` shows `mm/dd/yyyy` in an English browser even when the page is Kyrgyz. Values are stored as ISO and unaffected. **Status:** By design (native control); revisit if growers find it confusing.

### P6-04 · Medium (accessibility) · Text sizes are in px
- **Description:** most text uses Tailwind `text-[13px]`-style sizes, so the browser's *font size* setting does not enlarge them; page zoom does (200 % checked, e2e 9). WCAG 1.4.4 is met through zoom, but Android "font size" users get no enlargement. **Proposed solution:** move to rem-based sizes. **Status:** Open.

### P6-05 · Low · Only My Land and field analysis are translated
- **Description:** site navigation, Explore, Water, Electricity and Methodology pages remain English. **Status:** Deferred (outside the farmer-facing flow).

### P6-06 · Medium · Not tested in Safari, on real phones or with a screen reader
- **Description:** all browser checks ran in Chromium in the container (WebKit download blocked, FA-10). Screen-reader output was not listened to; only labels were checked programmatically. **Status:** Open.

### P6-08 · Medium · Number entry accepted malformed groups (found 2026-12-19, fixed)
- **Description:** "1 2" became 12 and "1 2,3 4" became 12.34; English "1,234.56" was refused. **Fix:** strict, locale-aware parser; inputs show unformatted values. **Status:** Resolved (pending review). English users cannot type "1,234" (ambiguous); they get the "not a number" marker and can type 1234 or 1.234.

### P6-09 · Low · Kyrgyz decimal point in Chromium (found 2026-12-19, fixed)
- **Description:** `Intl` in Chromium has no Kyrgyz number data and formatted "12.5". **Fix:** Russian number pattern for Kyrgyz. **Status:** Resolved (pending native review of whether this matches Kyrgyz usage everywhere).

### P6-07 · Low (accessibility) · `--color-faint` fails contrast for text
- **Description:** #64748b on the dark surfaces is 3.38–3.98 : 1. The analysis panel no longer uses it for text (axe clean), but other pages (Explore, Water, Electricity) still do. **Proposed solution:** lighten the token to ≥ #7c8aa0 or reserve it for borders. **Status:** Open (not changed globally to avoid restyling pages outside this phase).
- **Update 2026-12-20 (PR #28):** the accessibility suite never saw the home page's opening section: under its fixed clock, GSAP with ScrollTrigger registered left the opening hidden (opacity 0) whenever axe scanned. Without ScrollTrigger (T-07) the opening is shown, and axe flagged two `text-faint` labels there at 4.19 : 1 (the period under each headline number in `features/MetricItem.tsx`, which Overview and Analytics use too, and the terrain caption in `features/explore/Story.tsx`). Both now use `text-muted` (#94a3b8). The token itself is unchanged; other `text-faint` text remains. Other `text-faint` text in the story chapters (shown only when scrolled to) is still not scanned. **Status:** those two labels IMPLEMENTED and TESTED (axe, 27 states, 0 serious or critical); the issue stays Open.


## Environment and process (added 2026-12-20)

### ENV-01 · Medium (process, privacy) · Vercel previews call the production backend
- **Description:** `BACKEND_URL` is one value for Production and Preview (read from the Vercel project settings on 2026-12-20; the value itself was not read). A preview of unreviewed code therefore sends requests to production. **Proposed solution:** the owner restricts the variable to Production; previews then show the "unavailable" state for API sections. **Status:** Open, needs the owner.

### ENV-02 · Low (process) · The independent reviewer is the same model family as the implementer
- **Description:** a fresh thread is independent of the implementation's context, not of the model. **Mitigation:** reference values from a method that does not call the code under review; people for translations, field accuracy and release. **Status:** By design.

### ENV-03 · Low (process) · A fresh cloud thread starts without project packages
- **Description:** observed 2026-12-20: no backend packages, no `frontend/node_modules`, WebKit could not launch (system libraries). `bash scripts/dala/bootstrap.sh` fixes all three in about a minute. Whether the environment's setup script can run it at start (it must run inside the checkout) is **unverified**. **Status:** Open.

### ENV-04 · Low (process) · No deployed staging backend
- **Description:** see D-ENV-02. The Render build of native dependencies (FA-06) is first exercised in production. **Status:** Deferred.

### ENV-05 · Note · Skill discovery observed once (updates T-03)
- **Description:** on 2026-12-20 a session that restarted on a checkout containing `.claude/skills/` (branch `claude/project-thread-dtvg9k` at `2698d73`) listed all eight `dala-` skills, and invoking `dala-math` loaded the skill file; following it, `scripts/dala/irrigation_check.py` gave 100 m³, 125 m³, 12.5 h feasible, and 34.72 h not feasible (exit 1), matching the hand calculation. The same session did not list them before the restart. **Not shown:** a brand-new thread started from `main`; the other seven skills were listed but not invoked. **Status:** T-03 partly resolved.

## Tooling and accessibility observations (added 2026-12-19, PR #17)

### A11Y-T1 · Medium (accessibility) · Consent dialog does not take or keep keyboard focus
- **Description:** the analysis consent `alertdialog` is `aria-modal="true"`, but on opening focus stays on the "Analyze field" button behind it, and Tab leaves the dialog after "Don't send" into the page navigation. Reproduced on `1ce757f` (Chromium, Pixel 7 emulation, fixture backend). The axe scan does not detect this. **Proposed solution:** focus the dialog on open, trap Tab, restore focus on close (as the My Land confirm dialog does); add the check to `a11y.e2e.mjs`. **Status:** Open (product change, needs the owner's decision).

### A11Y-T2 · Low · Small touch targets in the analysis panel on phones
- **Description:** measured at Pixel 7 size: consent checkbox 13×13 px (label row 20 px high), close button 32×32, language select 54×28, dialog buttons 40 px high. **Proposed solution:** at least 24×24 (WCAG 2.2 AA), preferably 44×44. **Status:** Open.

### A11Y-T3 · Low · Consent dialog has no `aria-describedby`
- **Status:** Open.

### T-01 · Low (process) · Only one browser suite runs in CI
- **Description:** `field-analysis` runs in CI (Chromium and WebKit). `my-land`, `i18n`, `a11y` and `stress` are still manual (`my-land` takes about 10 minutes). **Proposed solution:** a nightly job. **Status:** Open.

### T-02 · Low (process) · WebKit in CI is not Safari
- **Description:** Playwright WebKit on Linux with device emulation. Safari, iOS and physical phones remain unverified. **Status:** Open.

### T-03 · Low (process) · Skill discovery by Claude Code not yet observed
- **Description:** the eight skills were validated statically and followed by hand; a session started on a checkout that contains them has not yet been observed to list them. Three attempts in the authoring session failed (`Unknown skill`; a subagent saw none; the CLI is not signed in inside the container). **Status:** Open (one follow-up check in `docs/reports/tooling-2026-12-19/REPORT.md` §3).

### T-04 · Medium (process) · Chromium browser job in CI failed once in five runs
- **Description:** on `80351dd` (documents only) checks 5 and 6 of the field-analysis suite timed out (a click, then a screenshot, 20 s each) on a run that was about twice as slow from the start; four other runs of the same code passed. Root cause not established: the timed-out locator was not printed, and the artifact could not be fetched from the development container. **Done:** failures now print Playwright's call log; check 5 always closes its context and saves a screenshot. No timeout raised. **Next:** on the next failure read the named locator and the screenshot; if it is renderer starvation under software WebGL, consider running the outage check without the map canvas. **Status:** Open.
- **Update 2026-12-20 (PR #19):** cause found. The map is WebGL drawn in software on the runner; the phone context rendered at pixel ratio 2.6 and the first page stayed open, so screenshots took 9 to 16 s and some clicks up to 19.7 s against a 20 s limit (2 of 6 runs of unchanged code failed). Fixed in the suite: phone context at pixel ratio 1, first page closed after check 4, step limit 60 s. After the fix the slowest step in 12 hosted runs was 11.0 s and all 12 passed. No assertion changed. Details: REVIEW_HANDOFF Entry T3. **Status:** Fixed in PR #19, pending merge; keep watching the failure rate.
- **Update 2026-12-20:** PR #19 merged. Status: Resolved, with the failure rate still to be watched (`docs/TARGET_ENVIRONMENT.md` asks for 20 consecutive green runs before any required check).

### T-09 · Low (process) · The stage suite gave a chapter's text a fixed 2.5 s to appear
- **Description:** on 2026-12-22 `stage.e2e.mjs` check 4 failed once in the WebKit job ("/ (after two more returns): a chapter's text
  fades in when scrolled to", run 50989927161 on `b5b3c5f`, a commit that changed documents only; the commit before passed).
  `revealWorks` slept 2.5 s and read the opacity once. **Measured** in the container (Playwright WebKit, 36 reveals, idle and
  under CPU load): the text showed after 0.01–2.1 s, the slowest after a return, when one frame alone took 1.8 s because
  the map is rebuilt with software WebGL; the page never scrolled away. A 3 s stall put in on purpose gives the same
  failure. So a frame stall is the likely cause; the runner's own frame times were not recorded. **Fix:** wait for the text to show, at most 20 s, and print the time. With
  scroll events blocked on purpose the check still fails. *Correction, same day (separate review of `d77bfc2`):* that first
  version accepted a text that appears and then hides again, which the 2.5 s sleep had caught. The check now also needs the
  text to be there 2.5 s after it appeared; a story changed on purpose to play by itself passes before and fails after. The product is unchanged. **Status:** Fix implemented and tested.

### T-10 · Low (process) · The stage suite gave the 3D scene a fixed 2.5 s to be removed
- **Description:** on 2026-12-22 `stage.e2e.mjs` check 4 failed twice in the Chromium job ("/my-land (after /): no terrain canvas (found 1)"), on
  `main` `23a815b` and on `d75c328`; neither changed the frontend. The page removes the scene 600 ms after its last slot, by a timer that a slow
  frame holds up. **Measured** in the container: gone before the 2.5 s were over without load; with eight busy processes on four cores it
  was once still there and went 408 ms later. **Fix:** wait for the removal, at most 20 s, and print the time. A scene that is never removed still
  fails. The product is unchanged. **Status:** Fix implemented and tested.

### T-08 · Medium (process) · Browser suites chose a file before the page had hydrated
- **Description:** on 2026-12-20 the Chromium browser job failed on PR #27's head `b517ade` (run 50642196394,
  attempt 1, job 156264673630): field-analysis checks 1 to 4 timed out, the first one waiting for the import
  dialog; checks 5 to 7 passed. That head's `frontend/` is identical to `main` `26ec3a9`, and the same job passed
  on four sibling heads, so the pull request did not cause it. **Most likely cause (inferred, not observed on
  the runner):** `/my-land` is rendered on the server, so the hidden file input exists before React attaches
  its change handler. The suites called `setInputFiles` right after `DOMContentLoaded`; a file set before
  hydration fires an event nobody handles, the dialog never opens, and the checks that share the page fail
  after it. This fits the log (the first failure is the dialog after `setInputFiles` on the first page; checks 5
  and 6 open new pages and pass) and was reproduced locally only under an artificial delay: with every app
  script delayed by 1.5 s the unfixed suite fails 0/7, checks 1 to 4 with the same messages as the job (locally
  every new page is slow, so 5 and 6 fail too; on the runner only the first, cold load lost the race). The job
  log has no hydration timing, the run's screenshots could not be downloaded, and a page error on the first load
  was not ruled out (the suite does not print page errors for a failed check).
- **Fix:** `frontend/e2e/lib/choose-file.mjs` waits until React has attached its props to the input, then sets
  the file, and prints how long it waited (0.16 to 0.22 s in the local container, 1.6 s with the 1.5 s delay);
  all five suites use it. `frontend/lib/e2eChooseFile.test.ts` (unit
  tests, in CI) fails if a suite calls `setInputFiles` directly. `E2E_SLOW_JS_MS=1500 npm run test:e2e:smoke`
  reproduces the slow case (7/7 with the wait). Not a product defect a person can reach: the import button only
  works after hydration.
- **Re-run:** after the local reproduction, the integrating thread re-ran the failed job once (attempt 2, job
  156272644571, same commit): it passed. So one failure in two attempts on `b517ade`; the rate on GitHub's
  runners is otherwise unmeasured.
- **Fresh-thread review of `316d84b` (2026-12-20): no blocking finding.** It reproduced the failure on `main` with
  its own 1.5 s hold on the app's scripts (0/7 on Chromium and on Playwright WebKit) and 7/7 with the fix; CPU
  throttling ×8 did not reproduce it. So the trigger is the app's scripts arriving late after
  `DOMContentLoaded`, not a slow CPU. React replays a change event once `hydrateRoot` has run, so the risky
  window ends before the input gets its props: the time `chooseFile` prints is an upper bound on that window,
  not a measure of how close a run came. Figures from the runner's logs on this pull request: Chromium 0.15 to
  0.26 s; WebKit's first load 2.9 s and 5.1 s (two runs).
- **Status:** Fix applied, reviewed. The failure rate on GitHub's runners is still unmeasured.

### T-06 · Low (process) · Language suite check 6b failed once in two runs
- **Description:** on 2026-12-20 (`cd58552`, whose page is identical to `main` `b40ddbb`), `i18n.e2e.mjs`
  check 6b failed with "Russian shows 12,5" and passed on the next run of the same build. The check reads
  the Russian input's value once, right after the dialog appears, without waiting; a re-render that has not
  yet applied the stored value or the Russian number format would explain it. Not confirmed whether the page
  can briefly show another value. This suite does not run in CI. **Proposed solution:** reproduce with
  repeated runs; if it is timing, wait for the expected value (`expect.poll`) and check that the page never
  shows a wrong value. **Status:** Open.
- **Also seen, recorded by PR #25 (2026-12-20; one entry kept for the two reports of the same check):** the fresh-thread review of PR #25 ran `frontend/e2e/i18n.e2e.mjs` and saw check 6b fail on unchanged `main` `b40ddbb` and on the combined tree, on a different assertion each run ("English shows 0.8 / 12.5" on `main`, "Russian shows 12,5" on the combined tree). Both are in the part of 6b that runs after a language switch. On 2026-12-20 the same suite passed 12/12 once on the PR #25 branch after `main` (with #22 and #23) was merged into it, so that run did not reproduce it. CI does not run this suite (T-01). Cause unknown; per `CLAUDE.md` "Known recurring mistakes" item 7, a longer time limit or a retry is not a fix. **Proposed solution:** run 6b repeatedly with `DEBUG=pw:api`, print the failing step, and find whether the panel is read before the new language's values are rendered. **Status:** Open.
- **Cause found, 2026-12-22:** a failing run read `""`. `getByLabel` matches the words anywhere in a label, so
  "Planned net depth in mm" also matched; that box exists before the saved inputs are read, and `.first()` then read
  it instead of the watering. **Fix:** the check asks for the exact label, which waits for the watering row.
  **Status:** Fixed in a draft PR (Entry K1).

### T-11 · Low (process) · Stress suite once reported three requests still running
- **Description:** on 2026-12-22 one run (seed 7) ended with observations, weather and soil requests counted as in
  flight after everything was closed; its last step was a reload. It passed in the run before and in the next six.
  Shown separately: Playwright goes on counting an intercepted request that was in flight at a page reload, though the
  reload ended it. Not shown: that this is what happened in the failing run, or why the request had not been cancelled.
- **Proposed solution:** log each request's step when it fails again. The check was left unchanged.
- **Status:** Open.

### T-05 · Low (product, performance) · My Land loads the 3D terrain scene invisibly and animates every frame
- **Description:** `components/stage/StageHost.tsx` is mounted on every page. On `/my-land` (no stage slot) it still mounts the full-screen 3D scene with opacity 0 and runs a `requestAnimationFrame` loop forever (60 requests per second; about 23 % of one core for an idle page under software rendering; the hidden scene added roughly 10 to 25 % to page-load CPU in a one-core measurement). Found while diagnosing T-04. Not measured on a real GPU or phone. **Status:** Open; product change, needs the owner's go-ahead.
- **Update 2026-12-20 (owner approved the fix; branch `claude/project-thread-983zhv`, draft PR):** fixed in `components/stage/StageHost.tsx`. With no slot the host renders an empty layer: no scene, no WebGL context, no three.js download, no `/api/v1/geography` or terrain-texture request, and its own frame loop stops at once. The scene is created when a slot appears and removed 600 ms after the last slot goes. Measured with `frontend/e2e/stage.e2e.mjs` (Chromium, software WebGL, emulated Pixel 7 at pixel ratio 1): `/my-land` opened directly made 120 to 121 animation-frame requests in 2 s on `main` `b40ddbb`, and 0 with the fix (1 in Playwright WebKit). Two related defects were found and fixed in the same change: (a) on `main`, after visiting a page without a slot and coming back, the 3D map stayed frozen (its render loop never restarted; the test counted 0 redraws in 3 s on `/electricity` and `/`); (b) removing the scene could throw `removeChild … not a child of this node` from drei's `<Html>` labels, because a label mounted before the canvas connected was attached to one parent and later removed from another (seen 6 times in 20 page changes in one scripted run, each time when a scene that had been created a second time in the session was removed; on `main` the scene was never removed except when the quality setting changes to 2D, which was not tested). Labels now live in an element the scene owns (`labelLayer`). Not measured: battery, CPU or GPU on a real phone. **Status:** IMPLEMENTED and TESTED in draft PR #28 (Chromium and Playwright WebKit); not LIVE VERIFIED.
- **Update 2026-12-22 (PR #28 merged; production check, reported by the thread that wrote #28; Playwright Chromium, software WebGL, emulated sizes; between about 03:11 and 03:17 UTC, serving `cef9545` or a later merge):** `/my-land` opened directly at phone size had no terrain scene, no three.js download and 0 animation-frame requests in five 2 s windows. **Status:** Fixed, LIVE VERIFIED in emulated Chromium only; WebKit, a real phone and battery use not checked.

### T-07 · Low (product, performance) · The story page's scroll animations keep a frame loop running after the visitor leaves
- **Description:** `features/explore/Story.tsx` registers GSAP ScrollTrigger. Once registered, ScrollTrigger keeps its own `requestAnimationFrame` loop (`_rafBugFix`, a workaround for repaint bugs in some browsers) and GSAP's ticker running for the rest of the session, even after the story page is closed: about 120 animation-frame requests per 2 s were counted on `/methodology` after visiting `/` (Chromium, 2026-12-20, found while fixing T-05). Each callback does almost nothing, but the loop keeps the page from going idle. A visitor who opens My Land from the home page is affected; one who opens `/my-land` directly is not. Not measured on a phone. **Proposed solution:** disable ScrollTrigger when the story unmounts (`ScrollTrigger.disable()` / `enable()` on mount) or load it only on the story page, then extend `e2e/stage.e2e.mjs` check 4 to count frames. **Status:** Open; product change to the story page, needs the owner's go-ahead.
- **Numbering (2026-12-20, refresh on `main` `26ec3a9`):** first written as T-06; `main` gave T-06 to the language-suite check 6b when PR #24 merged, so this is T-07. The comment at `frontend/e2e/stage.e2e.mjs` line 289 still says T-06 (code was not touched in the refresh); correct it with the next change to that file. (Corrected in the T-07 fix below.)
- **Update 2026-12-20 (PR #28; the owner chose to fix it there):** fixed in `features/explore/Story.tsx`: ScrollTrigger is enabled only while the story is open and disabled when it closes, which also lets GSAP's ticker go to sleep. `e2e/stage.e2e.mjs` check 4 now counts frames on My Land after the story: 128 per 2 s in five consecutive windows before the fix (120 from ScrollTrigger's loop, 8 from its scroll handler), within the limit after it in Chromium and Playwright WebKit. The same check verifies the story's scroll animation on the first visit and after returning; a build that never re-enables ScrollTrigger fails it. Not measured on a real phone. **Status:** IMPLEMENTED and TESTED in draft PR #28; not LIVE VERIFIED.
- **Update 2026-12-20 (fresh-thread review of `b89dee2`, findings L1 and L2):** L1: every `ScrollTrigger.enable()` re-added its global listeners (an "(orientation: portrait)" media query, gsap event handlers), so they piled up with each return to the story. ScrollTrigger is no longer used: the chapter texts are paused GSAP timelines whose progress follows the chapter's position on scroll and resize (`features/explore/chapterProgress.ts`, same start, end, 0.6 s duration and "expo" ease as ScrollTrigger's scrub, which retargeted one tween where this starts a new one per scroll frame; hand-worked unit tests), and every listener and tween is removed when the story closes. Check 4 counts the orientation queries and the window scroll and resize listeners across two more round trips: orientation queries 3 → 5 on `b89dee2`; a build that keeps the story's own scroll listeners fails too (5 → 7); all unchanged on the fix. L2: the first story visit in check 4 follows `/?view=overview`, which mounts the story briefly, so it is not a first mount; the check now also loads `/` cold in its own page, and the earlier assertion is named "after Overview". **Status:** IMPLEMENTED and TESTED in draft PR #28 (Chromium and Playwright WebKit); not LIVE VERIFIED.
- **Update 2026-12-20 (fresh-thread re-review of `257f6df`, H1, High):** under reduced motion no chapter text was shown (11 of 11 hidden on desktop, all 6 displayed on phone). The motion preference is applied after the story mounts; the timelines built for full motion set every text to its hidden start, and `useGSAP` with `dependencies` but no `revertOnUpdate` does not revert on update, so the hidden state stayed. On `main` the texts stayed readable only because ScrollTrigger kept moving them (reduced motion was not honoured there either). Fixed with `revertOnUpdate: true` plus killing the progress tweens in the context's cleanup; under reduced motion the texts are now static and shown. Stage check 5 loads the story with reduced motion on desktop and phone and requires every displayed chapter text at opacity 1 and visible: it fails on `257f6df` (0 shown) and passes on the fix in Chromium and Playwright WebKit. Switching the setting while the story is open uses the same path but is not tested on its own. **Status:** IMPLEMENTED and TESTED in draft PR #28.
- **Update 2026-12-22 (PR #28 merged; same production check as T-05):** going from the home page to My Land on desktop left no scene and 0 frames; with reduced motion the home page showed 11 of 11 chapter texts on desktop and 6 of 6 on phone. **Status:** Fixed, LIVE VERIFIED in emulated Chromium only.
