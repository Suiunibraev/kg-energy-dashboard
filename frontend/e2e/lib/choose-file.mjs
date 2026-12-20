/* Choosing a file in the browser suites (KNOWN_ISSUES T-08).

   The My Land page is rendered on the server, so its hidden file input is in the HTML before React has
   hydrated it. A file set in that gap fires a change event that nobody listens to: the import dialog never
   opens and the step times out. Locally hydration finishes within about 0.3 s of DOMContentLoaded; on a slow
   CI runner it can lose the race. chooseFile waits until React has attached its props to the input, which is
   when the change handler exists, and only then sets the file. */

const FILE_INPUT = 'input[type="file"]';

/** Wait until React has hydrated the page's file input, then choose `file` in it. */
export async function chooseFile(page, file, { timeout } = {}) {
  const input = page.locator(FILE_INPUT);
  await input.waitFor({ state: "attached", timeout });
  await page.waitForFunction(
    (sel) => {
      const el = document.querySelector(sel);
      return !!el && Object.keys(el).some((k) => k.startsWith("__reactProps"));
    },
    FILE_INPUT,
    { timeout },
  );
  await input.setInputFiles(file);
}

/** Regression aid: E2E_SLOW_JS_MS=<ms> delays every script of the app by that long, which widens the gap
    between DOMContentLoaded and hydration the way a slow runner does. Off unless the variable is set. */
export async function slowScripts(ctx) {
  const ms = Number(process.env.E2E_SLOW_JS_MS || 0);
  if (!(ms > 0)) return;
  await ctx.route("**/_next/static/**/*.js", async (route) => {
    await new Promise((done) => setTimeout(done, ms));
    await route.continue();
  });
}
