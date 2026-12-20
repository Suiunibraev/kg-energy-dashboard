# Claude Code prompt for DALA My Land

*Historical record. This is the review brief written for pull request #10 (`fix/my-land-safe-imports`),
which merged on 2026-12-18; the branch instructions below no longer apply. The five failure cases remain
a useful manual checklist for My Land. To run the browser suite today use the runner described in
`docs/TESTING.md` §3 (`SMOKE_SUITE=my-land.e2e.mjs`), which starts and stops its own servers.*

Review and test the current head of `fix/my-land-safe-imports` in `Suiunibraev/kg-energy-dashboard` against `main`. PR #9 already merged. Use a separate worktree if another session has changes. Preserve unrelated work. Read the repository instructions, the latest handoff update, and the diff before changing anything. Keep this work on the fix branch. Do not merge, deploy, edit production data, or begin Phase 2.

## Verify the build

From `frontend`, run `npm ci`, `npm test`, `npm run typecheck`, `npm run lint`, and `npm run build`. Follow `docs/TESTING.md` to start the backend on port 8000 and the production frontend on port 3200. Install the Playwright browsers in your test environment if missing. Run both commands from the repository root with the default CSS and temporary screenshot directories.

```sh
SHOT_DIR="$(mktemp -d)" node frontend/e2e/my-land.e2e.mjs
BROWSER=webkit SHOT_DIR="$(mktemp -d)" node frontend/e2e/my-land.e2e.mjs
```

## Check these failure cases independently

Use fictional fields in disposable browser profiles. Never clear an existing user's storage.

1. Draw and save a four-corner field. Record its area and field count. Export it, import the same file twice and refresh. Verify the preview explains the skip and the count and area never increase. Repeat with a rotated or reversed ring, then with a file containing one duplicate and one new field.
2. Export three fields across two farms. Restore into an empty profile and reload. Check every field's farm, crop, notes and area. Repeat with two farms sharing a name. Confirm an explicit single destination combines farms only after a visible warning.
3. Move a saved field into a new farm. Force the first list read after commit to fail. Verify the warning appears, retry only the read, and check that the original field ID and boundary survived exactly once. Force a write failure separately and confirm no orphan farm or partial batch remains. Check two concurrent imports against IndexedDB.
4. On desktop and a phone-sized touch viewport, drag a corner far enough to change the area, save, reload, and compare exported coordinates. Test undo, redo and cancel. Repeat on Safari and a physical iPhone if available. Record the browser, input method and device for each result. WebKit emulation does not establish an iPhone pass.
5. If network access allows, check real satellite tiles and village search separately. The automated browser suite uses synthetic tiles and search results.

Fix reproducible regressions in scope, add a failing regression test before each fix where feasible, and rerun affected checks. Leave uncertain issues open with precise reproduction steps. Keep location data and secrets out of logs and screenshots.

Return the tested commit, commands and results, observed area and count changes, files changed, remaining risks, and a merge recommendation. Clearly identify blocked or skipped checks. Leave the PR in draft.
