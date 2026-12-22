/* Choosing a file in the browser suites (KNOWN_ISSUES T-08).

   The My Land page is rendered on the server, so its hidden file input is in the HTML before React has
   hydrated it. A file set in that gap fires a change event that nobody listens to: the import dialog never
   opens and the step times out. The event is lost only while the app's scripts have not yet run (React
   replays a change event that arrives after hydrateRoot has started), so the trigger is scripts arriving
   late after DOMContentLoaded, not a slow CPU. chooseFile waits until React has attached its props to the
   input and only then sets the file. That is later than strictly needed, so the time it prints is an upper
   bound on the risky window, not a measure of how close a run came. `frontend/lib/e2eChooseFile.test.ts`
   fails if a suite calls setInputFiles directly. */

const FILE_INPUT = 'input[type="file"]';

/** Wait until React has hydrated the page's file input, then choose `file` in it. */
export async function chooseFile(page, file, { timeout } = {}) {
  const input = page.locator(FILE_INPUT);
  const t0 = Date.now();
  await input.waitFor({ state: "attached", timeout });
  try {
    await page.waitForFunction(
      (sel) => {
        const el = document.querySelector(sel);
        return !!el && Object.keys(el).some((k) => k.startsWith("__reactProps"));
      },
      FILE_INPUT,
      { timeout },
    );
  } catch (e) {
    throw new Error(
      `chooseFile: the file input never got React's props (page not hydrated, or React no longer names them __reactProps…) after ${Date.now() - t0} ms: ${String(e.message || e).split("\n")[0]}`,
    );
  }
  console.log(`[choose-file] input hydrated ${Date.now() - t0} ms after chooseFile was called`);
  await input.setInputFiles(file);
}

/** Parse E2E_SLOW_JS_MS: unset or empty means off; anything else must be a positive whole number of ms. */
export function slowScriptsMs(value = process.env.E2E_SLOW_JS_MS) {
  if (value === undefined || value === "") return 0;
  if (!/^[1-9]\d*$/.test(value)) throw new Error(`E2E_SLOW_JS_MS must be a positive whole number of milliseconds, got ${JSON.stringify(value)}`);
  return Number(value);
}

/** Regression aid: E2E_SLOW_JS_MS=<ms> delays every script of the app by that long, which widens the gap
    between DOMContentLoaded and hydration the way late-arriving scripts do. Off unless the variable is set. */
export async function slowScripts(ctx) {
  const ms = slowScriptsMs();
  if (!ms) return;
  console.log(`[choose-file] E2E_SLOW_JS_MS: every app script is delayed by ${ms} ms`);
  await ctx.route("**/_next/static/**/*.js", async (route) => {
    await new Promise((done) => setTimeout(done, ms));
    await route.continue();
  });
}
