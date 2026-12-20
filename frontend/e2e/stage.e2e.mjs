#!/usr/bin/env node
/**
 * 3D stage lifecycle checks (KNOWN_ISSUES T-05 / K-04), plain Node ESM + Playwright.
 *
 *   cd frontend && npm run build && SMOKE_SUITE=stage.e2e.mjs npm run test:e2e:smoke
 *
 * Env: BASE_URL (default http://localhost:3200), BROWSER=webkit, HEADFUL=1.
 *
 * What it checks: a page without a stage slot (My Land, Methodology) must not load three.js, must not create the
 * 3D terrain canvas, must not fetch the scene's data and must not keep a requestAnimationFrame loop running;
 * pages with a slot (Explore, Electricity) must still get a drawn, animating scene; and moving between the two
 * kinds of page in one session must remove the scene and bring it back.
 *
 * What it does not check: battery, CPU or GPU use on a real phone. It counts animation-frame requests and
 * canvases in a desktop browser engine with software WebGL. Map tiles, styles and search are stubbed to blanks.
 */
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
let playwright;
try {
  playwright = require("playwright");
} catch {
  playwright = require("/opt/node-tools/node_modules/playwright");
}
const { chromium, webkit, devices } = playwright;
const useWebKit = process.env.BROWSER === "webkit";
const BASE = (process.env.BASE_URL || "http://localhost:3200").replace(/\/$/, "");
const LOCAL_ONLY = process.env.E2E_LOCAL_ONLY === "1";
const isLoopback = (u) => ["127.0.0.1", "localhost", "[::1]"].includes(new URL(u).hostname);
if (LOCAL_ONLY && !isLoopback(BASE)) {
  console.error(`E2E_LOCAL_ONLY=1 but BASE_URL is ${BASE}; refusing to run against a non-local site`);
  process.exit(2);
}

const STEP_MS = 60000; // bounds a broken step; software WebGL on a shared runner is slow (KNOWN_ISSUES T-04)
/* react-three-fiber puts the label on the wrapper it renders around its canvas. */
const SCENE = '[aria-label="3D terrain model of Kyrgyzstan"] canvas';
/* Frame requests allowed in the idle window on a page without a slot. The stage host asked for one per frame
   (about 60 a second). Nothing on these pages needs a continuous loop, so the limit only leaves room for a
   late one-off repaint by the map. */
const IDLE_WINDOW_MS = 2000;
const IDLE_MAX_FRAMES = 12;
/* The scene is removed 600 ms after the last slot goes (its fade takes 500 ms). */
const SETTLE_MS = 2500;

const STYLE = { version: 8, sources: {}, layers: [{ id: "bg", type: "background", paint: { "background-color": "#6b7a5a" } }] };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const results = [];
const blocked = [];

async function check(id, name, fn) {
  const fails = [], ev = [];
  const t = { ok: (c, m) => ((c ? ev : fails).push(m), !!c) };
  try {
    await fn(t);
  } catch (e) {
    fails.push(`threw: ${String(e?.message ?? e).split("\n").map((l) => l.trim()).filter(Boolean).slice(0, 8).join(" | ")}`);
  }
  results.push({ id, ok: !fails.length });
  console.log(`${fails.length ? "FAIL" : "PASS"} [${id}] ${name} — ${(fails.length ? fails : ev).join("; ")}`);
}

async function newContext(browser, opts) {
  const ctx = await browser.newContext(opts);
  if (LOCAL_ONLY) {
    await ctx.route((u) => /^https?:$/.test(u.protocol) && !isLoopback(u.href), (r) => {
      blocked.push(new URL(r.request().url()).origin);
      return r.abort("blockedbyclient");
    });
  }
  await ctx.route("https://tiles.maps.eox.at/**", (r) => r.fulfill({ status: 404, body: "" }));
  await ctx.route("https://tiles.openfreemap.org/**", (r) =>
    r.request().url().includes("/styles/") ? r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(STYLE), headers: { "access-control-allow-origin": "*" } }) : r.fulfill({ status: 404, body: "" }));
  await ctx.route("https://nominatim.openstreetmap.org/**", (r) => r.fulfill({ status: 200, contentType: "application/json", body: "[]" }));
  // Count every animation-frame request the page makes, whoever makes it.
  await ctx.addInitScript(() => {
    window.__frames = 0;
    const raf = window.requestAnimationFrame.bind(window);
    window.requestAnimationFrame = (cb) => {
      window.__frames += 1;
      return raf(cb);
    };
  });
  return ctx;
}

async function newPage(ctx) {
  const page = await ctx.newPage();
  page.setDefaultTimeout(STEP_MS);
  // textures: loaded only by the 3D scene. heightmap: the shared terrain loader (lib/geo.ts), which the scene
  // uses and Methodology also uses for its own figures; My Land needs neither.
  const seen = { geography: 0, textures: 0, heightmap: 0, errors: [] };
  page.on("request", (r) => {
    const p = new URL(r.url()).pathname;
    if (p.endsWith("/api/v1/geography")) seen.geography += 1;
    if (p === "/geo/terrain.jpg" || p === "/geo/data.png") seen.textures += 1;
    if (["/geo/meta.json", "/geo/height.bin", "/geo/streams.json"].includes(p)) seen.heightmap += 1;
  });
  page.on("pageerror", (e) => seen.errors.push(String(e.message || e)));
  return { page, seen };
}

const framesIn = async (page, ms) => {
  const a = await page.evaluate(() => window.__frames);
  await sleep(ms);
  return (await page.evaluate(() => window.__frames)) - a;
};

/** State of the stage: is the terrain canvas there, has anything been drawn into it, is three.js loaded. */
const stageState = (page) =>
  page.evaluate((sel) => {
    const c = document.querySelector(sel);
    const host = c?.closest("[data-stage-host]");
    return {
      scene: !!c,
      three: typeof window.__THREE__ !== "undefined",
      canvases: document.querySelectorAll("canvas").length,
      opacity: host ? Number(getComputedStyle(host).opacity) : null,
      width: c ? c.getBoundingClientRect().width : 0,
    };
  }, SCENE);

/** No slot: nothing of the 3D stage may exist or run. */
async function expectNoStage(t, page, seen, where, { fresh, heightmap = false, frames: countFrames = true }) {
  const s = await stageState(page);
  t.ok(!s.scene, `${where}: no terrain canvas (found ${s.scene ? 1 : 0}; ${s.canvases} canvas(es) on the page)`);
  if (countFrames) {
    const frames = await framesIn(page, IDLE_WINDOW_MS);
    t.ok(frames <= IDLE_MAX_FRAMES, `${where}: ${frames} animation-frame requests in ${IDLE_WINDOW_MS} ms idle (limit ${IDLE_MAX_FRAMES})`);
  }
  if (fresh) {
    t.ok(!s.three, `${where}: three.js not loaded`);
    t.ok(seen.geography === 0, `${where}: ${seen.geography} request(s) for /api/v1/geography`);
    t.ok(seen.textures === 0, `${where}: ${seen.textures} request(s) for the scene's terrain textures`);
    if (!heightmap) t.ok(seen.heightmap === 0, `${where}: ${seen.heightmap} request(s) for the terrain height data`);
  }
  t.ok(!seen.errors.length, `${where}: ${seen.errors.length} page error(s) ${seen.errors.slice(0, 2).join(" | ")}`);
}

/** A slot is showing: the scene must be there, visible and redrawing. */
async function expectStage(t, page, where) {
  await page.locator(SCENE).waitFor({ state: "attached" });
  await page.waitForFunction((sel) => {
    const c = document.querySelector(sel);
    const host = c?.closest("[data-stage-host]");
    return !!host && Number(getComputedStyle(host).opacity) > 0.99;
  }, SCENE);
  const s = await stageState(page);
  t.ok(s.scene && s.three, `${where}: terrain canvas present, three.js loaded`);
  t.ok(s.opacity > 0.99 && s.width > 100, `${where}: stage visible (opacity ${s.opacity}, canvas ${Math.round(s.width)} px wide)`);
  // The scene redraws only while its render loop runs; count frames drawn by WebGL, not frame requests.
  const drawn = await page.evaluate(async (sel) => {
    const c = document.querySelector(sel);
    const gl = c.getContext("webgl2") || c.getContext("webgl");
    if (!gl) return -1;
    let n = 0;
    const clear = gl.clear.bind(gl);
    gl.clear = (...a) => {
      n += 1;
      return clear(...a);
    };
    await new Promise((r) => setTimeout(r, 5000));
    gl.clear = clear;
    return n;
  }, SCENE);
  // A stopped loop draws 0 times. Software WebGL on a shared CI runner can be slow, so only 2 draws in 5 s are required.
  t.ok(drawn >= 2, `${where}: scene redrew ${drawn} time(s) in 5 s`);
}

const browser = await (useWebKit ? webkit : chromium).launch({
  headless: !process.env.HEADFUL,
  args: useWebKit ? [] : ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"],
});
const PHONE = { ...devices[useWebKit ? "iPhone 13" : "Pixel 7"], deviceScaleFactor: 1 }; // emulation, not a physical phone
const DESKTOP = { viewport: { width: 1280, height: 800 }, deviceScaleFactor: 1 };

try {
  await check(1, "My Land opened directly on a phone-sized screen has no 3D stage", async (t) => {
    const ctx = await newContext(browser, PHONE);
    const { page, seen } = await newPage(ctx);
    await page.goto(BASE + "/my-land", { waitUntil: "load" });
    await page.locator(".maplibregl-canvas").waitFor();
    await sleep(SETTLE_MS);
    await expectNoStage(t, page, seen, "/my-land", { fresh: true });
    t.ok((await page.locator(".maplibregl-canvas").count()) === 1, "the field map canvas is still there");
    await ctx.close();
  });

  await check(2, "Methodology (no slot) has no 3D stage", async (t) => {
    const ctx = await newContext(browser, DESKTOP);
    const { page, seen } = await newPage(ctx);
    await page.goto(BASE + "/methodology", { waitUntil: "load" });
    await sleep(SETTLE_MS);
    // Methodology draws its own figures from the shared height data, so only the scene's own loads are checked.
    await expectNoStage(t, page, seen, "/methodology", { fresh: true, heightmap: true });
    await ctx.close();
  });

  await check(3, "Pages with a slot still get the scene; leaving removes it and returning restores it", async (t) => {
    const ctx = await newContext(browser, DESKTOP);
    const { page, seen } = await newPage(ctx);
    const nav = page.getByRole("navigation", { name: "Main", exact: true });
    await page.goto(BASE + "/electricity", { waitUntil: "load" });
    await expectStage(t, page, "/electricity (direct)");

    await nav.getByRole("link", { name: "My Land" }).click();
    await page.waitForURL("**/my-land");
    await page.locator(".maplibregl-canvas").waitFor();
    await sleep(SETTLE_MS);
    await expectNoStage(t, page, seen, "/my-land (after /electricity)", { fresh: false });

    await nav.getByRole("link", { name: "Electricity" }).click();
    await page.waitForURL("**/electricity");
    await expectStage(t, page, "/electricity (after /my-land)");

    // A scene created a second time in one session must also come down cleanly (its labels once threw here).
    await nav.getByRole("link", { name: "Methodology" }).click();
    await page.waitForURL("**/methodology");
    await sleep(SETTLE_MS);
    await expectNoStage(t, page, seen, "/methodology (after the second /electricity)", { fresh: false });
    await ctx.close();
  });

  await check(4, "Leaving the story page for My Land removes the scene without an error", async (t) => {
    const ctx = await newContext(browser, DESKTOP);
    const { page, seen } = await newPage(ctx);
    const nav = page.getByRole("navigation", { name: "Main", exact: true });
    // Start elsewhere so the story's scene is the second one created in this session.
    await page.goto(BASE + "/?view=overview", { waitUntil: "load" });
    await expectStage(t, page, "/?view=overview");
    await nav.getByRole("link", { name: "My Land" }).click();
    await page.waitForURL("**/my-land");
    await sleep(SETTLE_MS);
    await nav.getByRole("link", { name: "Explore" }).click();
    await page.waitForURL((u) => u.pathname === "/");
    await expectStage(t, page, "/ (story)");
    await nav.getByRole("link", { name: "My Land" }).click();
    await page.waitForURL("**/my-land");
    await page.locator(".maplibregl-canvas").waitFor();
    await sleep(SETTLE_MS);
    /* Frames are not counted here: the story's scroll animations (GSAP ScrollTrigger) keep their own loop running
       after the story page closes. That is not the 3D stage; it is recorded as KNOWN_ISSUES T-06. */
    await expectNoStage(t, page, seen, "/my-land (after /)", { fresh: false, frames: false });
    t.ok((await page.locator(".maplibregl-canvas").count()) === 1, "the field map canvas is there");
    await ctx.close();
  });

  await check(5, "No request left the machine", async (t) => {
    t.ok(!LOCAL_ONLY || blocked.length === 0, LOCAL_ONLY ? `${blocked.length} blocked external request(s) ${[...new Set(blocked)].join(", ")}` : "not enforced (E2E_LOCAL_ONLY unset)");
  });
} finally {
  await browser.close();
}

const failed = results.filter((r) => !r.ok).length;
console.log(`\n${results.length - failed}/${results.length} checks passed (${useWebKit ? "Playwright WebKit" : "Chromium"}, software WebGL, emulated screens)`);
process.exit(failed ? 1 : 0);
