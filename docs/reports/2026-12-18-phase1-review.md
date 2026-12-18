# Phase 1 (My Land) independent code review — summary

- **Date:** 2026-12-18
- **Scope:** `git diff main...feature/my-land` at commit `8f72ee4` (36 files, +9,948 / −946 at review time).
- **Reviewer:** an independent review agent, read-only (it did not modify the repository).
- **This file:** a sanitised summary of the review notes. Status columns reflect the lead's fixes in
  the working tree after the review (uncommitted at the time of writing; see `docs/KNOWN_ISSUES.md`).

## Tool results at review time

| Check | Result |
| --- | --- |
| `npx tsc --noEmit -p .` | pass (0 errors) |
| `npx eslint` | pass |
| `npx vitest run` | 6 files, 161 tests pass; one warning that `vitest.config.ts` is ESM loaded as CJS |
| `npm ci --dry-run` with the committed lockfile | pass |
| Fresh resolution without lockfile (`npm install --package-lock-only`) | crash (`Cannot read properties of null (reading 'edgesOut')`); same command on `main` succeeds; removing vitest makes it succeed |
| Production build inspection | MapLibre and Terra Draw in one lazy chunk (about 1.25 MB) loaded only by `/my-land`; worker emitted as a self-contained `static/media/maplibre-gl-worker.*.mjs` |
| Independent numeric spot-check with pyproj 3.8 / PROJ | 113 ha test field: area agrees to 1.5e-8 m² (1.3e-14 relative), perimeter to 5e-10 m; ellipsoidal LAEA forward agrees with PROJ to < 1e-9 m at 42.8° N and 60° N; centroid agrees to 5e-9° |

## Findings: must fix before merge

| # | Severity | Finding | Status |
| --- | --- | --- | --- |
| 1 | High | Mobile: the editing toolbar is hidden under the bottom sheet, and the sheet is forced open during register/edit; vertex delete unreachable on touch | Fixed (sheet hidden when the map is not idle or a boundary is edited; not forced open) |
| 2 | Medium-High | Escape while editing a saved boundary leaves the panel in "editing" with the field hidden; failed `startEditing` leaves the panel stuck | Fixed (panel returns to details on map-initiated exit or after 1.5 s without editing) |
| 3 | Medium | Boundary save removes the edited geometry from the map before writing; a storage failure loses the edits; double-submit possible | Fixed (write first with the live geometry, then end editing; busy state) |
| 4 | Medium | Partial failure during save/import leaves an orphan farm or half an import; retry duplicates; one list reload per imported field | Fixed with compensating rollback (not atomic); per-field reload remains (deferred) |
| 5 | Medium | "Adjust boundary" unmounts the registration form and loses typed values | Fixed (form kept mounted, hidden) |
| 6 | Medium | Very complex polygons freeze the page (valid 20,002-vertex polygon: 29.7 s); file read before size check | Fixed (`MAX_FIELD_VERTICES = 5000`, size check before reading, test added) |
| 7 | Medium | Dialog focus jumps to the first control on every re-render; no Tab trap | Fixed (effect runs once; Tab trapped) |
| 8 | Low | Comments refer to files outside the repository; process notes in code; `scripts/export_project_context.py` missing | Fixed (references point to this documentation set; script added) |

## Findings: follow-up

| # | Severity | Finding | Status |
| --- | --- | --- | --- |
| F1 | Medium | Every mouse move re-renders the whole workspace | Fixed (external live store) |
| F2 | Medium | Global 3D stage still loads three.js and a WebGL context on `/my-land` | Deferred (K-04) |
| F3 | Low | About 5 MB of extra static MapLibre files in the build | Accepted (K-28) |
| F4 | Low | Fresh dependency resolution crashes npm | Deferred, documented (K-12); config renamed `.mts` |
| F5 | Medium | Local data can be evicted; persistence request never called | Partly fixed (persistence requested after first save); eviction risk remains (K-02) |
| F6 | Low | `mergeField` writes the current `schemaVersion` | Deferred (K-13) |
| F7 | Low | Failed reload after a successful write reported as failed save | Deferred (K-11) |
| F8 | Low | Tabs do not see each other's changes | Deferred (K-21) |
| F9 | Low | Selecting a field during edit-details drops form edits | Deferred (K-22) |
| F10 | Low | Rejected polygon close gives no feedback | Partly fixed (explanation in the drawing panel); per-click message deferred (K-09) |
| F11 | Low | Keyboard shortcuts only with focus on body or map | Deferred (K-24) |
| F12 | Low | Toolbar overlaps side panels at 1024–1250 px | Fixed (centred between panels) |
| F13 | Low | Desktop layout flash on mobile after hydration | Deferred (K-23) |
| F14 | Low | Crop pre-filled as "wheat" | Fixed ("Choose crop", required) |
| F15 | Low | Two error messages without WebGL 2 | Fixed |
| F16 | Low | Edited imported boundary keeps `source: "imported"` | Deferred (K-14) |
| F17 | Medium-Low | Reduced motion not respected | Partly fixed (Motion follows the setting); map camera deferred (K-05) |
| F18 | Low | No visible focus indicator on the map canvas | Deferred (K-07) |
| F19 | Low | No keyboard method for drawing | Deferred (K-07) |
| F20 | Low | Faint text contrast 3.7–4.0:1 | Deferred (K-08) |
| F21 | Nit | Layers button semantics; popover Escape; `.land-user` role; double-click zoom while drawing | Partly fixed (`aria-expanded`, Escape); others not re-checked |
| F22 | Low | Privacy wording broader than behaviour | Fixed (copy names imagery and search providers) |
| F23 | Low | Nominatim limit enforced per browser, not per application | Deferred (K-06) |
| F24 | Low | EOX licence not linked; non-commercial licence needs a product decision | Licence linked; product decision open (K-01) |
| F25 | Low | EOX labels overlay URL unverified; label errors reported as satellite errors | URL verified 2026-12-18; error attribution deferred (K-25) |
| F26 | Low | Download object URL revoked after 0 ms | Fixed (10 s) |
| F27 | Low | Two very large files | Deferred (K-18) |
| F28 | Nit | Duplicated helpers; Cyrillic names collapse in export filename; two coordinate parsers; unused `raw` | Partly fixed (filename falls back to id; single coordinate parser) |
| F29 | Nit | "Analyze a field" label promises analysis | Not changed (body text says analysis is not available yet) |
| F30 | Nit | Add a PROJ forward fixture for LAEA; tests for `__proto__` keys and string coordinates | Not done |

## Verified as correct by the reviewer

- Mathematics: exact acre constant; signed-area handling; Snyder LAEA terms; equal-area centroid; the
  effect of 8-decimal rounding (≤ 0.2 m² for 1 ha); self-intersection cases; RFC 7946 orientation;
  antimeridian rejection; three independent test references.
- Storage: ordered migrations in the versionchange transaction; blocked/versionchange handling;
  transactions abort on error; cascade delete in one transaction; farm existence checked inside the
  write transaction; in-memory fallback with a UI warning.
- Import safety: no prototype pollution with `__proto__` payloads; strings as coordinates rejected;
  invalid dates and enums dropped with warnings.
- Map lifecycle: clean strict-mode remount; async callbacks guarded; Terra Draw usage matches its typings.
- Security: no user text reaches HTML sinks; marker label uses `textContent`; `rel="noopener"` on
  external links; only Nominatim (search text) and the OpenFreeMap style are fetched by new code.
- Honesty rules: vegetation analysis shown as "Not available yet" with no values; imagery described
  as a background picture, not a measurement; measurements derived at runtime, never stored.
- Regression risk: nav change and Water page CTA are additive; MapLibre is in no other route's chunks.
