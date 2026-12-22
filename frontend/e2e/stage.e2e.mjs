#!/usr/bin/env node
/**
 * 3D stage lifecycle checks (KNOWN_ISSUES T-05 / K-04), plain Node ESM + Playwright.
 *
 *   cd frontend && npm run build && SMOKE_SUITE=stage.e2e.mjs npm run test:e2e:smoke
 *
 * Env: BASE_URL (default http://localhost:3200), BROWSER=webkit, HEADFUL=1.
 *
 * What it checks: a page without a stage slot (My Land, Methodology) must not download or run three.js, must not
 * create the 3D terrain canvas, must not fetch the scene's data and must not keep a requestAnimationFrame loop
 * running; pages with a slot (Explore, Overview, Electricity, Water) must still get a drawn, animating scene;
 * moving between the two kinds of page in one session must remove the scene and bring it back without page errors
 * or console errors; the map still flies between slots (and jumps under reduced motion); the 2D setting and the
 * no-WebGL fallback still draw the 2D map.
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
/* Frame requests allowed in an idle window on a page without a slot. The stage host asked for one per frame
   (about 60 a second), forever. Other work on the page (the field map finishing its first render on a slow CI
   runner, a late repaint) requests frames in short bursts and then stops: on GitHub's runner 15 requests were once
   counted in the first 2 s after arriving on My Land from Electricity. So a page passes when, within
   IDLE_WINDOWS consecutive windows, one window stays at or under the limit; a perpetual loop never does. */
const IDLE_WINDOW_MS = 2000;
const IDLE_WINDOWS = 5;
const IDLE_MAX_FRAMES = 12;
/* The scene is removed 600 ms after the last slot goes (its fade takes 500 ms). */
const SETTLE_MS = 2500;
const REMOVE_MS = 20000; // bounds the wait for a removal that never comes
/* Upper bound for a chapter text's 0.6 s fade-in to show. Slowest measured: 2.1 s (KNOWN_ISSUES T-09). */
const REVEAL_MS = 20000;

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
  const { initScript, ...contextOpts } = opts ?? {};
  const ctx = await browser.newContext(contextOpts);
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
  // Count every animation-frame request the page makes, whoever makes it, and remember the caller so a failure
  // names the script that keeps asking.
  await ctx.addInitScript(() => {
    window.__frames = 0;
    window.__callers = {};
    const raf = window.requestAnimationFrame.bind(window);
    window.requestAnimationFrame = (cb) => {
      window.__frames += 1;
      const at = (new Error().stack || "").split("\n")[2]?.trim().replace(/^at /, "").slice(0, 160) || "?";
      window.__callers[at] = (window.__callers[at] || 0) + 1;
      return raf(cb);
    };
    // Window scroll and resize listeners currently registered (by any script), so a leak of the story's own
    // listeners shows too, not only ScrollTrigger's. Keyed like the browser: same type, function and capture flag.
    window.__winListeners = { scroll: new Set(), resize: new Set() };
    const ids = new WeakMap();
    let next = 0;
    const idOf = (fn, o) => {
      if (!ids.has(fn)) ids.set(fn, (next += 1));
      return `${ids.get(fn)}:${typeof o === "boolean" ? o : !!(o && o.capture)}`;
    };
    const add = window.addEventListener.bind(window);
    const remove = window.removeEventListener.bind(window);
    window.addEventListener = (type, fn, o) => {
      if (fn && window.__winListeners[type]) window.__winListeners[type].add(idOf(fn, o));
      return add(type, fn, o);
    };
    window.removeEventListener = (type, fn, o) => {
      if (fn && window.__winListeners[type]) window.__winListeners[type].delete(idOf(fn, o));
      return remove(type, fn, o);
    };
    // Media-query listeners registered by scripts: ScrollTrigger's enable() once added a new
    // "(orientation: portrait)" query on every visit to the story and never removed it (fresh-thread review L1).
    window.__orientationQueries = 0;
    const mm = window.matchMedia.bind(window);
    window.matchMedia = (q) => {
      if (/orientation/.test(q)) window.__orientationQueries += 1;
      return mm(q);
    };
  });
  if (initScript) await ctx.addInitScript(initScript);
  return ctx;
}

async function newPage(ctx) {
  const page = await ctx.newPage();
  page.setDefaultTimeout(STEP_MS);
  // textures: loaded only by the 3D scene. heightmap: the shared terrain loader (lib/geo.ts), which the scene
  // uses and Methodology also uses for its own figures; My Land needs neither.
  const seen = { geography: 0, textures: 0, heightmap: 0, errors: [], console: [], threeChunks: [] };
  page.on("request", (r) => {
    const p = new URL(r.url()).pathname;
    if (p.endsWith("/api/v1/geography")) seen.geography += 1;
    if (p === "/geo/terrain.jpg" || p === "/geo/data.png") seen.textures += 1;
    if (["/geo/meta.json", "/geo/height.bin", "/geo/streams.json"].includes(p)) seen.heightmap += 1;
  });
  page.on("pageerror", (e) => seen.errors.push(String(e.message || e)));
  // Console errors and warnings, minus known noise: stubbed tiles, glyphs and styles answer 404, three.js prints
  // its own deprecation notices, and software WebGL reports driver performance notes ("GPU stall due to ReadPixels").
  const NOISE = [/Failed to load resource/i, /404/, /THREE\./, /preload/i, /GL Driver Message/];
  page.on("console", (m) => {
    if ((m.type() === "error" || m.type() === "warning") && !NOISE.some((re) => re.test(m.text()))) seen.console.push(`${m.type()}: ${m.text().slice(0, 200)}`);
  });
  // three.js is caught by what was downloaded, not only by what ran: a prefetched scene chunk would cost about 1 MB.
  page.on("response", async (r) => {
    if (!new URL(r.url()).pathname.endsWith(".js")) return;
    try {
      if ((await r.text()).includes("WebGLRenderer")) seen.threeChunks.push(new URL(r.url()).pathname);
    } catch { /* body unavailable (redirect, aborted): not a download */ }
  });
  return { page, seen };
}

/** Idle windows until one stays under the limit; returns every window's count and the busiest callers. */
const idleFrames = async (page) => {
  const counts = [];
  for (let i = 0; i < IDLE_WINDOWS; i++) {
    await page.evaluate(() => { window.__callers = {}; });
    const a = await page.evaluate(() => window.__frames);
    await sleep(IDLE_WINDOW_MS);
    counts.push((await page.evaluate(() => window.__frames)) - a);
    if (counts.at(-1) <= IDLE_MAX_FRAMES) return { ok: true, counts };
  }
  const callers = await page.evaluate(() => Object.entries(window.__callers).sort((x, y) => y[1] - x[1]).slice(0, 3));
  return { ok: false, counts, callers };
};

/** State of the stage: is the terrain canvas there, has anything been drawn into it, is three.js loaded. */
const stageState = (page) =>
  page.evaluate((sel) => {
    const c = document.querySelector(sel);
    const host = c?.closest("[data-stage-host]") ?? c?.closest(".fixed"); // .fixed: main before this change had no data attribute
    return {
      scene: !!c,
      three: typeof window.__THREE__ !== "undefined",
      canvases: document.querySelectorAll("canvas").length,
      opacity: host ? Number(getComputedStyle(host).opacity) : null,
      width: c ? c.getBoundingClientRect().width : 0,
    };
  }, SCENE);

/**
 * Scroll the story's first chapter into view and check its text is shown and stays shown. The text's animation is
 * tied to the scroll position (a paused timeline whose progress follows the chapter, features/explore/Story.tsx).
 * A timeline that played on its own instead would end hidden after 1 s, and one that never followed the scroll stays
 * hidden. So the text must appear, and must still be there 2.5 s later, when only a scroll-tied animation shows it.
 */
async function revealWorks(page) {
  await page.locator("[data-chapter] [data-reveal]").first().waitFor({ state: "attached" });
  // Put the top of the chapter that holds the first text at 10 % of the viewport: well inside the "hold" part of
  // its timeline (progress about 0.3 on desktop and phone), where the text is fully shown.
  await page.evaluate(() => {
    const sec = document.querySelector("[data-chapter] [data-reveal]").closest("[data-chapter]");
    window.scrollTo(0, sec.getBoundingClientRect().top + window.scrollY - window.innerHeight * 0.1);
  });
  // Wait for the fade itself, not a fixed 2.5 s: after a return the map is rebuilt with software WebGL and one
  // frame alone took 1.8 s (KNOWN_ISSUES T-09). Without the animation the text stays hidden and this times out.
  const started = Date.now();
  const shown = await page.waitForFunction(
    () => Number(getComputedStyle(document.querySelector("[data-chapter] [data-reveal]")).opacity) > 0.5,
    null, { timeout: REVEAL_MS, polling: 100 },
  ).then(() => true, (e) => { if (e?.name === "TimeoutError") return false; throw e; });
  const ms = Date.now() - started;
  // Read it again later: a timeline that played on its own has faded in and out by then.
  if (shown) await sleep(2500);
  const stays = shown && await page.evaluate(() => Number(getComputedStyle(document.querySelector("[data-chapter] [data-reveal]")).opacity) > 0.5);
  console.log(`[reveal] ${shown ? `shown ${ms} ms after the scroll${stays ? "" : ", then hidden again"}` : `NOT shown in ${ms} ms`}`);
  return stays;
}

/** No slot: nothing of the 3D stage may exist or run. */
async function expectNoStage(t, page, seen, where, { fresh, heightmap = false, frames: countFrames = true }) {
  // The removal waits for the page's own timer, which a slow frame holds up; so wait for it, not only SETTLE_MS (T-10).
  const started = Date.now();
  const gone = await page.locator(SCENE).waitFor({ state: "detached", timeout: REMOVE_MS }).then(() => true, (e) => { if (e?.name === "TimeoutError") return false; throw e; });
  console.log(`[scene] ${where}: ${gone ? "gone" : "STILL THERE"} ${Date.now() - started} ms after the ${SETTLE_MS} ms settle`);
  const s = await stageState(page);
  t.ok(!s.scene, `${where}: no terrain canvas (found ${s.scene ? 1 : 0}; ${s.canvases} canvas(es) on the page)`);
  if (countFrames) {
    const f = await idleFrames(page);
    t.ok(f.ok, `${where}: animation-frame requests per ${IDLE_WINDOW_MS} ms idle window [${f.counts.join(", ")}] (limit ${IDLE_MAX_FRAMES} in one of ${IDLE_WINDOWS})${f.ok ? "" : `; busiest callers ${JSON.stringify(f.callers)}`}`);
  }
  if (fresh) {
    t.ok(!s.three, `${where}: three.js not run`);
    t.ok(seen.threeChunks.length === 0, `${where}: ${seen.threeChunks.length} downloaded script(s) contain three.js ${seen.threeChunks.join(" ")}`);
    t.ok(seen.geography === 0, `${where}: ${seen.geography} request(s) for /api/v1/geography`);
    t.ok(seen.textures === 0, `${where}: ${seen.textures} request(s) for the scene's terrain textures`);
    if (!heightmap) t.ok(seen.heightmap === 0, `${where}: ${seen.heightmap} request(s) for the terrain height data`);
  }
  t.ok(!seen.errors.length, `${where}: ${seen.errors.length} page error(s) ${seen.errors.slice(0, 2).join(" | ")}`);
  t.ok(!seen.console.length, `${where}: ${seen.console.length} console error(s) or warning(s) ${seen.console.slice(0, 2).join(" | ")}`);
}

/** A slot is showing: the scene must be there, visible and redrawing. */
async function expectStage(t, page, where) {
  await page.locator(SCENE).waitFor({ state: "attached" });
  await page.waitForFunction((sel) => {
    const c = document.querySelector(sel);
    const host = c?.closest("[data-stage-host]") ?? c?.closest(".fixed"); // .fixed: main before this change had no data attribute
    return !!host && Number(getComputedStyle(host).opacity) > 0.99;
  }, SCENE);
  t.ok(true, `${where}: stage faded in`);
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
  // Read after the redraw window, so a fade still running from the previous page has finished.
  const s = await stageState(page);
  t.ok(s.scene && s.three, `${where}: terrain canvas present, three.js loaded`);
  t.ok(s.opacity > 0.99 && s.width > 100, `${where}: stage visible (opacity ${s.opacity}, canvas ${Math.round(s.width)} px wide)`);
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

    // Back within the 600 ms linger: the same scene is kept, and only one terrain canvas exists.
    await nav.getByRole("link", { name: "My Land" }).click();
    await page.waitForURL("**/my-land");
    await sleep(200);
    await nav.getByRole("link", { name: "Electricity" }).click();
    await page.waitForURL("**/electricity");
    await expectStage(t, page, "/electricity (back after 200 ms)");
    t.ok((await page.locator(SCENE).count()) === 1, `one terrain canvas after a quick return (found ${await page.locator(SCENE).count()})`);

    // A scene created a second time in one session must also come down cleanly (its labels once threw here).
    await nav.getByRole("link", { name: "Methodology" }).click();
    await page.waitForURL("**/methodology");
    await sleep(SETTLE_MS);
    await expectNoStage(t, page, seen, "/methodology (after the second /electricity)", { fresh: false });
    await ctx.close();
  });

  await check(4, "Leaving the story for My Land removes the scene and every frame loop; the story still animates on return", async (t) => {
    const ctx = await newContext(browser, DESKTOP);
    const { page, seen } = await newPage(ctx);
    const nav = page.getByRole("navigation", { name: "Main", exact: true });
    // A cold load of the story first, in its own page: the scroll animation must work on a true first mount.
    {
      const cold = await newPage(ctx);
      await cold.page.goto(BASE + "/", { waitUntil: "load" });
      t.ok(await revealWorks(cold.page), "/ (cold load): a chapter's text fades in when scrolled to");
      t.ok(!cold.seen.errors.length, `/ (cold load): ${cold.seen.errors.length} page error(s)`);
      await cold.page.close();
    }
    // Start elsewhere so the story's scene is the second one created in this session.
    await page.goto(BASE + "/?view=overview", { waitUntil: "load" });
    await expectStage(t, page, "/?view=overview");
    await nav.getByRole("link", { name: "My Land" }).click();
    await page.waitForURL("**/my-land");
    await sleep(SETTLE_MS);
    await nav.getByRole("link", { name: "Explore" }).click();
    await page.waitForURL((u) => u.pathname === "/");
    await expectStage(t, page, "/ (story)");
    // Not the story's first mount: /?view=overview mounts the story briefly before switching views.
    t.ok(await revealWorks(page), "/ (after Overview): a chapter's text fades in when scrolled to");
    await page.evaluate(() => window.scrollTo(0, 0));
    await nav.getByRole("link", { name: "My Land" }).click();
    await page.waitForURL("**/my-land");
    await page.locator(".maplibregl-canvas").waitFor();
    await sleep(SETTLE_MS);
    // Frames are counted too: the story's scroll animations (then GSAP ScrollTrigger) once kept their own loop
    // running after the story closed (KNOWN_ISSUES T-07).
    await expectNoStage(t, page, seen, "/my-land (after /)", { fresh: false });
    t.ok((await page.locator(".maplibregl-canvas").count()) === 1, "the field map canvas is there");

    // Back to the story: its scroll animations must work again.
    await nav.getByRole("link", { name: "Explore" }).click();
    await page.waitForURL((u) => u.pathname === "/");
    t.ok(await revealWorks(page), "/ (again): a chapter's text fades in when scrolled to");
    // Two more round trips: nothing the story registers may pile up per visit.
    const probe = () => page.evaluate(() => ({
      queries: window.__orientationQueries,
      scroll: window.__winListeners?.scroll.size,
      resize: window.__winListeners?.resize.size,
    }));
    const before = await probe();
    for (let i = 0; i < 2; i += 1) {
      await page.evaluate(() => window.scrollTo(0, 0));
      await nav.getByRole("link", { name: "My Land" }).click();
      await page.waitForURL("**/my-land");
      await sleep(500);
      await nav.getByRole("link", { name: "Explore" }).click();
      await page.waitForURL((u) => u.pathname === "/");
      await sleep(500);
    }
    const after = await probe();
    // The counters must exist (recurring mistake 11: refuse what cannot be verified), then stay the same per visit.
    for (const k of ["queries", "scroll", "resize"]) {
      t.ok(Number.isInteger(before[k]) && Number.isInteger(after[k]) && after[k] === before[k],
        `/ (two more returns): ${k === "queries" ? "orientation media queries registered" : `window ${k} listeners registered`} ${before[k]} before, ${after[k]} after (must not grow per visit)`);
    }
    t.ok(await revealWorks(page), "/ (after two more returns): a chapter's text fades in when scrolled to");
    await ctx.close();
  });

  /** Host positions sampled once per frame for 1.2 s after moving from Electricity to Water. */
  const flight = async (ctx) => {
    const { page, seen } = await newPage(ctx);
    const nav = page.getByRole("navigation", { name: "Main", exact: true });
    await page.goto(BASE + "/electricity", { waitUntil: "load" });
    await page.locator(SCENE).waitFor({ state: "attached" });
    await sleep(1500);
    /* Until 2.5 s after the new page is shown, record the frames where the map is somewhere other than the slot it
       follows by more than 100 px. A flight starts its first frame at the old slot (here about 570 px away) and
       eases over 950 ms, so at least one frame is off; with reduced motion the map is placed on the active slot
       in its first frame, so none is. A layout shift on the new page moves the slot by less than that (33 px
       seen) and lags the map by at most a frame, so it is not counted. Software WebGL on a shared runner can draw
       only a few frames a second, so the test asks for one off frame, not many. */
    const sampling = page.evaluate(() => new Promise((resolve) => {
      const t0 = performance.now();
      let off = 0;
      let first = 0;
      let lastOff = 0;
      let arrived = 0; // the route change itself can take seconds under software rendering
      let seenNew = false;
      const step = (now) => {
        const host = document.querySelector("[data-stage-host]")?.getBoundingClientRect();
        const slot = document.querySelector("[data-stage-slot]")?.getBoundingClientRect();
        // The sampler and the map's own loop run in the same frame in either order, so the first frame that sees
        // the new slot may still show the map at the old one: that frame is skipped.
        if (slot && location.pathname === "/water" && !seenNew) { seenNew = true; requestAnimationFrame(step); return; }
        if (host && slot && seenNew && Math.max(Math.abs(host.left - slot.left), Math.abs(host.top - slot.top), Math.abs(host.width - slot.width)) > 100) {
          off += 1;
          first ||= now;
          lastOff = now;
        }
        if (!arrived && location.pathname === "/water") arrived = now;
        if ((arrived && now - arrived > 2500) || now - t0 > 20000) resolve({ off, span: Math.round(lastOff - first) });
        else requestAnimationFrame(step);
      };
      requestAnimationFrame(step);
    }));
    await nav.getByRole("link", { name: "Water & Agriculture" }).click();
    const positions = await sampling;
    await page.waitForURL("**/water");
    return { page, seen, off: positions };
  };

  await check(5, "The map still flies from one slot to the next, and jumps under reduced motion; the story text stays shown", async (t) => {
    const ctx = await newContext(browser, DESKTOP);
    const { page, seen, off } = await flight(ctx);
    t.ok(off.off >= 1, `${off.off} frame(s) with the map more than 100 px from its slot while moving to /water, over ${off.span} ms (a flight has at least 1)`);
    await expectStage(t, page, "/water");
    t.ok(!seen.errors.length && !seen.console.length, `page errors ${seen.errors.length}, console errors ${seen.console.length}`);
    await ctx.close();
    const rctx = await newContext(browser, { ...DESKTOP, reducedMotion: "reduce" });
    const r = await flight(rctx);
    t.ok(r.off.off === 0, `reduced motion: ${r.off.off} frame(s) with the map more than 100 px from its slot (a jump has none)`);
    await rctx.close();
    // The story's chapter texts under reduced motion: all shown, at every chapter (fresh-thread re-review of
    // 257f6df, H1: the motion preference is read after the story mounts, and the hidden start state of the
    // scroll animation stayed behind, so no chapter text was visible). Desktop and phone layouts.
    for (const [label, size] of [["desktop", DESKTOP], ["phone", PHONE]]) {
      const c = await newContext(browser, { ...size, reducedMotion: "reduce" });
      const { page: p } = await newPage(c);
      await p.goto(BASE + "/", { waitUntil: "load" });
      await p.locator("[data-chapter] [data-reveal]").first().waitFor({ state: "attached" });
      await sleep(1500); // the preference is applied in an effect after mount
      const n = await p.locator("[data-chapter]").count();
      const hidden = [];
      let shown = 0;
      for (let i = 0; i < n; i += 1) {
        await p.evaluate((k) => document.querySelectorAll("[data-chapter]")[k].scrollIntoView(), i);
        await sleep(300);
        const states = await p.evaluate((k) => Array.from(document.querySelectorAll("[data-chapter]")[k].querySelectorAll("[data-reveal]"))
          .filter((el) => getComputedStyle(el).display !== "none")
          .map((el) => `${Number(getComputedStyle(el).opacity).toFixed(2)}/${getComputedStyle(el).visibility}`), i);
        for (const st of states) {
          if (st === "1.00/visible") shown += 1;
          else hidden.push(`chapter ${i}: ${st}`);
        }
      }
      t.ok(shown > 0 && hidden.length === 0,
        `reduced motion, story (${label}): ${shown} chapter text(s) fully shown, ${hidden.length} not${hidden.length ? ` (${hidden.slice(0, 4).join(", ")})` : ""}`);
      await c.close();
    }
  });

  await check(6, "The 2D setting draws the 2D map on slot pages and nothing on My Land", async (t) => {
    const ctx = await newContext(browser, { ...DESKTOP, initScript: () => localStorage.setItem("kg.prefs", JSON.stringify({ quality: "2d", reducedMotion: false })) });
    let { page, seen } = await newPage(ctx);
    await page.goto(BASE + "/my-land", { waitUntil: "load" });
    await sleep(SETTLE_MS);
    t.ok((await page.locator("[data-stage-host] svg").count()) === 0, "/my-land: no 2D map in the stage layer");
    t.ok(seen.geography === 0, `/my-land: ${seen.geography} request(s) for /api/v1/geography`);
    await page.close();
    ({ page, seen } = await newPage(ctx));
    await page.goto(BASE + "/electricity", { waitUntil: "load" });
    await page.locator("[data-stage-host] svg").first().waitFor();
    t.ok((await page.locator(SCENE).count()) === 0, "/electricity: no terrain canvas in 2D mode");
    t.ok(seen.geography >= 1, `/electricity: 2D map asked for /api/v1/geography (${seen.geography})`);
    t.ok(!seen.errors.length, `page errors ${seen.errors.length}`);
    await ctx.close();
  });

  await check(7, "Without WebGL the slot pages show the 2D map and say why", async (t) => {
    const ctx = await newContext(browser, { ...DESKTOP, initScript: () => {
      const get = HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext = function (type, ...a) { return /webgl/i.test(type) ? null : get.call(this, type, ...a); };
    } });
    const { page, seen } = await newPage(ctx);
    await page.goto(BASE + "/electricity", { waitUntil: "load" });
    await page.getByText("WebGL unavailable").waitFor();
    await page.locator("[data-stage-host] svg").first().waitFor({ state: "attached" });
    t.ok((await page.locator(SCENE).count()) === 0, "no terrain canvas");
    t.ok((await page.locator("[data-stage-host] svg").count()) > 0, "2D map drawn");
    t.ok(!seen.errors.length, `page errors ${seen.errors.length} ${seen.errors.slice(0, 1).join("")}`);
    await ctx.close();
  });

  /* Live test of 2026-12-22, findings 5, 6 and 9. */
  await check(9, "Short desktop windows show every indicator; map labels do not overlap; the Water page is current", async (t) => {
    for (const [width, height] of [[1024, 768], [1440, 789], [1440, 900]]) {
      const ctx = await newContext(browser, { ...DESKTOP, viewport: { width, height } });
      const { page } = await newPage(ctx);
      await page.goto(BASE + "/?view=overview", { waitUntil: "load" });
      await page.locator('aside[aria-label="Indicators"] [data-flip-id^="m-"]').nth(4).waitFor();
      const cut = await page.evaluate(() => {
        const aside = document.querySelector('aside[aria-label="Indicators"]');
        const scrolls = [...aside.querySelectorAll("*")].filter((e) => /auto|scroll|hidden/.test(getComputedStyle(e).overflowY) && e.scrollHeight > e.clientHeight + 1 && !e.matches(".truncate"));
        const box = aside.getBoundingClientRect();
        const out = [...aside.querySelectorAll("[data-flip-id]")].filter((e) => e.getBoundingClientRect().bottom > box.bottom + 1);
        return { scrolls: scrolls.length, out: out.length, n: aside.querySelectorAll('[data-flip-id^="m-"]').length };
      });
      t.ok(cut.n === 5 && cut.scrolls === 0 && cut.out === 0, `${width}x${height}: ${cut.n} indicators, ${cut.scrolls} hidden scroll areas, ${cut.out} outside the panel`);
      await ctx.close();
    }
    for (const viewport of [{ width: 375, height: 812 }, { width: 1440, height: 900 }]) {
      const ctx = await newContext(browser, { ...DESKTOP, viewport });
      const { page } = await newPage(ctx);
      await page.goto(BASE + "/electricity", { waitUntil: "load" });
      await page.locator(SCENE).first().waitFor();
      await page.waitForFunction(() => { // every label is there (they arrive in groups) and has finished fading in
        const now = [...document.querySelectorAll(".geo-label")].map((e) => `${e.textContent}:${Number(e.style.opacity).toFixed(2)}`).join("|");
        const settled = now === window.__labels && (now.match(/GWh:0\.[1-9]|GWh:1/g) ?? []).length > 5;
        window.__labels = now;
        return settled;
      }, null, { polling: 1000 });
      const overlaps = () => page.evaluate(() => {
        const L = [...document.querySelectorAll(".geo-label")].filter((e) => Number(e.style.opacity) > 0.05 && getComputedStyle(e).visibility === "visible").map((e) => [e.textContent, e.getBoundingClientRect()]).filter(([, r]) => r.width > 0);
        const pairs = [];
        L.forEach(([a, r], i) => L.slice(i + 1).forEach(([b, q]) => { if (r.left < q.right - 2 && q.left < r.right - 2 && r.top < q.bottom - 2 && q.top < r.bottom - 2) pairs.push(`${a} / ${b}`); }));
        return { shown: L.length, pairs };
      });
      let o = await overlaps();
      for (let i = 0; i < 20 && o.pairs.length; i += 1) { await sleep(500); o = await overlaps(); } // the camera is still arriving
      t.ok(o.shown > 5 && o.pairs.length === 0, `${viewport.width} px: ${o.shown} labels shown, overlapping: ${o.pairs.slice(0, 3).join(", ") || "none"}`);
      await ctx.close();
    }
    const ctx = await newContext(browser, DESKTOP);
    const { page } = await newPage(ctx);
    await page.goto(BASE + "/water", { waitUntil: "load" });
    await page.getByText("Find your land on satellite imagery").waitFor({ state: "attached" });
    t.ok((await page.getByText(/planned and not available yet/).count()) === 0, "/water: does not call the field analysis unavailable");
    await ctx.close();
  });

  await check(8, "No request left the machine", async (t) => {
    t.ok(!LOCAL_ONLY || blocked.length === 0, LOCAL_ONLY ? `${blocked.length} blocked external request(s) ${[...new Set(blocked)].join(", ")}` : "not enforced (E2E_LOCAL_ONLY unset)");
  });
} finally {
  await browser.close();
}

const failed = results.filter((r) => !r.ok).length;
console.log(`\n${results.length - failed}/${results.length} checks passed (${useWebKit ? "Playwright WebKit" : "Chromium"}, software WebGL, emulated screens)`);
process.exit(failed ? 1 : 0);
