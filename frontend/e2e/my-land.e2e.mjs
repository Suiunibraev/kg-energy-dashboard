#!/usr/bin/env node
/**
 * My Land end-to-end QA script (plain Node ESM + Playwright, Chromium or WebKit).
 *
 *   node frontend/e2e/my-land.e2e.mjs
 *
 * Env:
 *   BASE_URL     default http://localhost:3200 (Next production server; backend on :8000 behind it)
 *   SHOT_DIR     default <repo>/docs/screenshots
 *   BROWSER=webkit  exercise the same editing checks in Playwright WebKit (requires its browser binary)
 *   HEADFUL=1    show the browser
 *   ONLY=1,5,7   run only some checks (later checks depend on state created by earlier ones)
 *
 * External providers are STUBBED with page.route so the run is deterministic and offline:
 *   - tiles.maps.eox.at (Sentinel-2 cloudless raster tiles)  -> generated synthetic JPEG tiles
 *     (green/brown patchwork with "SYNTHETIC TEST TILE z/x/y" written on them)
 *   - tiles.openfreemap.org/styles/liberty                   -> minimal style JSON (background +
 *     a synthetic raster source); fonts/sprites/vector tiles -> 404
 *   - nominatim.openstreetmap.org/search                     -> canned JSON ("Sokuluk")
 * Real imagery, the real OpenFreeMap style and real Nominatim are therefore NOT exercised.
 *
 * All geometry is synthetic (open countryside around 42.80 N, 74.40 E).
 * Exits non-zero when any check fails.
 */
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chooseFile } from "./lib/choose-file.mjs";

const require = createRequire(import.meta.url);
const HERE = path.dirname(fileURLToPath(import.meta.url));
const FRONTEND = path.resolve(HERE, "..");
const REPO = path.resolve(FRONTEND, "..");

let playwright;
try {
  playwright = require("playwright");
} catch {
  playwright = require("/opt/node-tools/node_modules/playwright");
}
const { chromium, webkit, devices } = playwright;
const useWebKit = process.env.BROWSER === "webkit";
const sharp = require("sharp");
const turfArea = require("@turf/area").default ?? require("@turf/area");
const { Geodesic } = require("geographiclib-geodesic");

const BASE = (process.env.BASE_URL || "http://localhost:3200").replace(/\/$/, "");
const SHOTS = process.env.SHOT_DIR || path.join(REPO, "docs", "screenshots");
const TMP = fs.mkdtempSync(path.join(process.env.TMPDIR || "/tmp", "my-land-e2e-"));
const ONLY = process.env.ONLY ? new Set(process.env.ONLY.split(",").map(Number)) : null;
fs.mkdirSync(SHOTS, { recursive: true });

const GL_ARGS = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"];
const DESKTOP = { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, acceptDownloads: true };

/* ───────────────────────── reporting ───────────────────────── */

const results = []; // { id, name, ok, detail }
const notes = {}; // free-form evidence keyed by check id
const consoleByPage = {}; // label -> [messages]
const perf = {};

function record(id, name, ok, detail) {
  results.push({ id, name, ok, detail });
  console.log(`${ok ? "PASS" : "FAIL"} [${id}] ${name}${detail ? ` — ${detail}` : ""}`);
}

/** Run a check: subassertions collected via `t.ok(cond, msg)`; any false or throw → FAIL. */
async function check(id, name, fn) {
  if (ONLY && !ONLY.has(Number(String(id).split(".")[0]))) return;
  const fails = [];
  const evidence = [];
  const t = {
    ok(cond, msg) {
      (cond ? evidence : fails).push(msg);
      return !!cond;
    },
    note(msg) {
      evidence.push(msg);
    },
  };
  try {
    await fn(t);
  } catch (e) {
    const where = String(e && e.stack || "").split("\n").find((l) => l.includes("my-land.e2e.mjs")) || "";
    fails.push(`threw: ${(e && e.message ? e.message : String(e)).split("\n")[0]} ${where.trim().replace(/^at /, "@ ").replace(/.*my-land\.e2e\.mjs/, "line")}`);
  }
  notes[id] = { evidence, fails };
  record(id, name, fails.length === 0, fails.length ? fails.join("; ") : evidence.join("; "));
}

/* ───────────────────────── stubs ───────────────────────── */

const requestLog = []; // { url, host, t }
const tileCache = new Map();

function hash(x, y, z) {
  let h = (x * 374761393 + y * 668265263 + z * 2147483647) | 0;
  h = Math.imul(h ^ (h >>> 13), 1274126177);
  return ((h ^ (h >>> 16)) >>> 0) / 4294967295;
}

/** Synthetic tile: a patchwork aligned to global pixel space so tiles join up, plus a label. */
async function syntheticTile(z, x, y, kind) {
  const key = `${kind}/${z}/${x}/${y}`;
  if (tileCache.has(key)) return tileCache.get(key);
  const sat = ["#4b6630", "#5d7a37", "#6b5434", "#7d6440", "#3f5a2c", "#77733d", "#86704a", "#55703a"];
  const std = ["#d8d2c4", "#cfd8c0", "#d4cbb8", "#c9d1d6", "#dcd5c3"];
  const pal = kind === "sat" ? sat : std;
  const cell = 64; // px in this tile's zoom
  let rects = "";
  for (let i = 0; i < 4; i++)
    for (let j = 0; j < 4; j++) {
      const gx = x * 4 + i, gy = y * 4 + j;
      const c = pal[Math.floor(hash(gx, gy, z) * pal.length)];
      rects += `<rect x="${i * cell}" y="${j * cell}" width="${cell}" height="${cell}" fill="${c}"/>`;
      // furrow texture
      if (kind === "sat" && hash(gx + 7, gy, z) > 0.4) {
        for (let k = 6; k < cell; k += 8) rects += `<line x1="${i * cell}" y1="${j * cell + k}" x2="${i * cell + cell}" y2="${j * cell + k}" stroke="#000" stroke-opacity="0.12" stroke-width="2"/>`;
      }
    }
  const road = kind === "sat" ? "#9a8d70" : "#ffffff";
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256">${rects}
    <line x1="0" y1="${(x * 37) % 256}" x2="256" y2="${(x * 37 + 90) % 256}" stroke="${road}" stroke-width="3" stroke-opacity="0.7"/>
    <rect x="0.5" y="0.5" width="255" height="255" fill="none" stroke="#000" stroke-opacity="0.25"/>
    <text x="8" y="20" font-family="DejaVu Sans, sans-serif" font-size="12" font-weight="bold" fill="#ffd400" stroke="#000" stroke-width="0.6">SYNTHETIC TEST TILE</text>
    <text x="8" y="36" font-family="DejaVu Sans, sans-serif" font-size="12" fill="#ffd400" stroke="#000" stroke-width="0.5">${kind === "sat" ? "stub satellite" : "stub map"} z${z}/${x}/${y}</text>
  </svg>`;
  const buf = kind === "sat" ? await sharp(Buffer.from(svg)).jpeg({ quality: 70 }).toBuffer() : await sharp(Buffer.from(svg)).png().toBuffer();
  tileCache.set(key, buf);
  return buf;
}

const LIBERTY_STUB = {
  version: 8,
  name: "liberty (QA stub)",
  sources: {
    stubraster: {
      type: "raster",
      tiles: ["https://tiles.openfreemap.org/qa-stub/{z}/{x}/{y}.png"],
      tileSize: 256,
      maxzoom: 19,
    },
  },
  layers: [
    { id: "background", type: "background", paint: { "background-color": "#e6e0d2" } },
    { id: "stub-raster", type: "raster", source: "stubraster" },
  ],
};

const NOMINATIM_SOKULUK = [
  {
    place_id: 900001,
    lat: "42.8600",
    lon: "74.3000",
    display_name: "Sokuluk, Sokuluk District, Chüy Region, Kyrgyzstan",
    name: "Sokuluk",
    category: "place",
    type: "village",
    boundingbox: ["42.8400", "42.8800", "74.2700", "74.3300"],
  },
];

/**
 * TEST-ONLY CSS shim for app bug QA-1: `.land-panel { position: relative }` (unlayered CSS in
 * features/my-land/my-land.css) beats Tailwind v4's layered `.absolute` utility, so every overlay
 * panel (right panel, drawing toolbar, mobile sheet, layers popover, collapsed tab) falls into
 * normal flow. Without a shim the drawing toolbar is outside the viewport and the remaining
 * functional checks cannot run. The shim restores the intended positioning; check 20 asserts the
 * as-shipped layout WITHOUT it, and every required screenshot is taken with the shim switched off
 * (as shipped). Only enable the workaround for historical builds with QA_USE_LEGACY_SHIM=1.
 */
const SHIM_CSS = ".land-panel.absolute{position:absolute}";
const USE_SHIM = process.env.QA_USE_LEGACY_SHIM === "1" && !process.env.QA_NO_SHIM;
async function setShim(page, on) {
  if (!USE_SHIM) return;
  await page.evaluate((on) => {
    const el = document.getElementById("qa-css-shim");
    if (el) el.disabled = !on;
  }, on);
  await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
}

async function installStubs(context) {
  if (USE_SHIM) {
    await context.addInitScript((css) => {
      const add = () => {
        if (document.getElementById("qa-css-shim")) return;
        const st = document.createElement("style");
        st.id = "qa-css-shim";
        st.textContent = css;
        document.head.appendChild(st);
      };
      if (document.head) add();
      else document.addEventListener("DOMContentLoaded", add);
    }, SHIM_CSS);
  }
  context.on("request", (r) => {
    try {
      const u = new URL(r.url());
      requestLog.push({ url: r.url(), host: u.host, t: Date.now() });
    } catch {
      /* data: etc */
    }
  });
  await context.route("https://tiles.maps.eox.at/**", async (route) => {
    const m = route.request().url().match(/\/(\d+)\/(\d+)\/(\d+)\.(jpg|png)/);
    if (!m) return route.fulfill({ status: 404, body: "" });
    const [, z, y, x, ext] = m; // EOX WMTS: {z}/{y}/{x}
    if (ext === "png") return route.fulfill({ status: 404, body: "" }); // labels overlay not stubbed
    const body = await syntheticTile(+z, +x, +y, "sat");
    return route.fulfill({ status: 200, contentType: "image/jpeg", body, headers: { "access-control-allow-origin": "*" } });
  });
  await context.route("https://tiles.openfreemap.org/**", async (route) => {
    const url = route.request().url();
    if (url.includes("/styles/liberty")) {
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(LIBERTY_STUB), headers: { "access-control-allow-origin": "*" } });
    }
    const m = url.match(/\/qa-stub\/(\d+)\/(\d+)\/(\d+)\.png/);
    if (m) {
      const body = await syntheticTile(+m[1], +m[2], +m[3], "std");
      return route.fulfill({ status: 200, contentType: "image/png", body, headers: { "access-control-allow-origin": "*" } });
    }
    return route.fulfill({ status: 404, body: "", headers: { "access-control-allow-origin": "*" } }); // fonts, sprites
  });
  await context.route("https://nominatim.openstreetmap.org/**", async (route) => {
    const q = new URL(route.request().url()).searchParams.get("q") || "";
    const body = /sokuluk/i.test(q) ? NOMINATIM_SOKULUK : [];
    return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body), headers: { "access-control-allow-origin": "*" } });
  });
}

/* ───────────────────────── page helpers ───────────────────────── */

/** Attach a fresh console collector for the page under a label (page may be reused). */
function track(page, label) {
  const list = (consoleByPage[label] ||= []);
  const onC = (m) => {
    if (m.type() === "error" || m.type() === "warning") list.push(`[${m.type()}] ${m.text().slice(0, 300)}`);
  };
  const onE = (e) => list.push(`[pageerror] ${String(e.message || e).slice(0, 300)}`);
  page.on("console", onC);
  page.on("pageerror", onE);
  return {
    list,
    pageErrors: () => list.filter((x) => x.startsWith("[pageerror]")),
    stop() {
      page.off("console", onC);
      page.off("pageerror", onE);
    },
  };
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function until(fn, { timeout = 10000, interval = 150, msg = "condition" } = {}) {
  const end = Date.now() + timeout;
  let last;
  while (Date.now() < end) {
    try {
      last = await fn();
      if (last) return last;
    } catch {
      /* retry */
    }
    await sleep(interval);
  }
  throw new Error(`timeout waiting for ${msg}`);
}

/** Screenshot as shipped (shim off). With {fixed:true} also save "<name>-css-fixed.png" (shim on). */
async function shot(page, name, opts = {}) {
  const { fixed, ...rest } = opts;
  const file = path.join(SHOTS, name);
  // Palette PNG (quantised) keeps each @2x screenshot around 1 MB instead of 5-7 MB.
  const save = async (f) => fs.writeFileSync(f, await sharp(await page.screenshot(rest)).png({ palette: true, quality: 90, effort: 8, compressionLevel: 9 }).toBuffer());
  if (fixed && USE_SHIM) await save(file.replace(/\.png$/, "-css-fixed.png"));
  await setShim(page, false);
  await sleep(150);
  await save(file);
  await setShim(page, true);
  return file;
}

const strip = (page) => page.locator('span[aria-live="off"]').first();

function parseLL(text) {
  const m = String(text).match(/([\d.]+)° ([NS]), ([\d.]+)° ([EW])/);
  if (!m) return null;
  return { lat: (m[2] === "S" ? -1 : 1) * +m[1], lon: (m[4] === "W" ? -1 : 1) * +m[3] };
}

async function stripInfo(page) {
  const row = page.locator('span[aria-live="off"]').first().locator("xpath=..");
  const text = await row.innerText();
  const ll = parseLL(text);
  const z = text.match(/Zoom ([\d.]+)/);
  const b = text.match(/Bearing (\d+)°/);
  return { text, ...ll, zoom: z ? +z[1] : null, bearing: b ? +b[1] : null };
}

/** Wait until the map is loaded (info strip shows zoom on desktop / coordinates on mobile). */
async function waitMapReady(page, { mobile = false, timeout = 30000 } = {}) {
  await page.locator("canvas.maplibregl-canvas").waitFor({ state: "attached", timeout });
  await until(async () => (await page.getByText("Loading map", { exact: true }).count()) === 0, { timeout, msg: "loading overlay gone" });
  await until(async () => {
    const t = await stripInfo(page);
    return mobile ? t.lat != null : t.zoom != null;
  }, { timeout, msg: "map view emitted" });
}

/** Move the pointer off the map (onto the info strip) so the strip shows the map centre. */
async function pointerOff(page) {
  const box = await strip(page).boundingBox();
  await page.mouse.move(box.x + 5, box.y + box.height / 2);
  await sleep(120);
}

/** Wait until the camera stops moving (centre + zoom stable for ~400 ms). */
async function settle(page, { timeout = 10000 } = {}) {
  await pointerOff(page);
  let prev = "";
  let stableSince = Date.now();
  const end = Date.now() + timeout;
  while (Date.now() < end) {
    const s = await stripInfo(page);
    const key = `${s.lat}|${s.lon}|${s.zoom}`;
    if (key !== prev) {
      prev = key;
      stableSince = Date.now();
    } else if (Date.now() - stableSince > 800) return s;
    await sleep(100);
  }
  return stripInfo(page);
}

/** Hover two screen points and read the info strip to get a pixel <-> lon/lat linear mapping. */
async function calibrate(page, region) {
  const { x0, y0, x1, y1 } = region;
  const read = async (x, y) => {
    await page.mouse.move(x, y);
    return until(async () => {
      await sleep(80);
      const a = parseLL(await strip(page).innerText());
      await sleep(80);
      const b = parseLL(await strip(page).innerText());
      return a && b && a.lat === b.lat && a.lon === b.lon ? a : null;
    }, { timeout: 5000, msg: "pointer coordinates" });
  };
  const c1 = await read(x0, y0);
  const c2 = await read(x1, y1);
  const bx = (c2.lon - c1.lon) / (x1 - x0);
  const ax = c1.lon - bx * x0;
  const dy = (c2.lat - c1.lat) / (y1 - y0);
  const cy = c1.lat - dy * y0;
  return {
    toPx: ([lon, lat]) => ({ x: (lon - ax) / bx, y: (lat - cy) / dy }),
    toLL: (x, y) => [ax + bx * x, cy + dy * y],
    mPerPx: Math.abs(dy) * 111320,
  };
}

/** Points of a regular polygon around a centre (metres → degrees, local approximation). */
function ringAround([lon, lat], radiusM, n, startDeg = 90) {
  const out = [];
  for (let i = 0; i < n; i++) {
    const a = ((startDeg + (360 / n) * i) * Math.PI) / 180;
    const dx = radiusM * Math.cos(a), dy = radiusM * Math.sin(a);
    out.push([lon + dx / (111320 * Math.cos((lat * Math.PI) / 180)), lat + dy / 110574]);
  }
  return out;
}

function closeRing(pts) {
  return [...pts, pts[0]];
}

function geodesicArea(ring) {
  const p = Geodesic.WGS84.Polygon(false);
  const open = ring[0][0] === ring.at(-1)[0] && ring[0][1] === ring.at(-1)[1] ? ring.slice(0, -1) : ring;
  for (const [lon, lat] of open) p.AddPoint(lat, lon);
  return Math.abs(p.Compute(false, true).area);
}

const num = (s) => Number(String(s).replace(/[^\d.\-]/g, ""));

async function ddValue(scope, key) {
  return (await scope.locator(`dt:text-is("${key}") + dd`).first().innerText()).trim();
}

async function totalRegistered(page) {
  return (await page.locator('.t-label:text-is("Total registered area") + div').first().innerText()).trim();
}

async function captureDownload(page, clickFn) {
  const [dl] = await Promise.all([page.waitForEvent("download", { timeout: 10000 }), clickFn()]);
  const file = path.join(TMP, dl.suggestedFilename());
  await dl.saveAs(file);
  return { name: dl.suggestedFilename(), json: JSON.parse(fs.readFileSync(file, "utf8")), file };
}

/** Count pixels close to any of the given colours inside a clip of a fresh screenshot. */
async function countColour(page, clip, colours, tol = 26) {
  const buf = await page.screenshot({ clip });
  const { data, info } = await sharp(buf).raw().toBuffer({ resolveWithObject: true });
  const rgb = colours.map((h) => [parseInt(h.slice(1, 3), 16), parseInt(h.slice(3, 5), 16), parseInt(h.slice(5, 7), 16)]);
  let n = 0;
  for (let i = 0; i < data.length; i += info.channels) {
    for (const [r, g, b] of rgb) {
      if (Math.abs(data[i] - r) + Math.abs(data[i + 1] - g) + Math.abs(data[i + 2] - b) < tol * 3) {
        n++;
        break;
      }
    }
  }
  return n;
}

/** Visible map region on desktop (between left panel and right panel/controls). */
async function mapRegion(page) {
  const c = await page.locator("canvas.maplibregl-canvas").boundingBox();
  return { x0: c.x + 470, y0: c.y + 170, x1: c.x + 1000, y1: c.y + c.height - 170, canvas: c };
}

async function searchFor(page, q) {
  const box = page.getByLabel("Search a place or coordinates in Kyrgyzstan");
  await box.fill(q);
  await box.press("Enter");
}

/* ───────────────────────── synthetic data ───────────────────────── */

const SITE = [74.4, 42.8]; // lon, lat — open countryside test location (synthetic)
const PENTAGON = ringAround(SITE, 220, 5, 90); // ~420 m across
const IMPORT_A = ringAround([74.418, 42.792], 130, 4, 45);
const IMPORT_B = ringAround([74.43, 42.796], 110, 6, 0);
const IMPORT_FILE = path.join(TMP, "qa-import.geojson");
fs.writeFileSync(
  IMPORT_FILE,
  JSON.stringify(
    {
      type: "FeatureCollection",
      features: [
        { type: "Feature", properties: { name: "South orchard", crop: "barley" }, geometry: { type: "Polygon", coordinates: [closeRing(IMPORT_A)] } },
        { type: "Feature", properties: { name: "East meadow" }, geometry: { type: "Polygon", coordinates: [closeRing(IMPORT_B)] } },
        { type: "Feature", properties: { name: "Irrigation ditch" }, geometry: { type: "LineString", coordinates: [[74.41, 42.79], [74.42, 42.795]] } },
      ],
    },
    null,
    2,
  ),
);
const BAD_FILE = path.join(TMP, "qa-broken.geojson");
fs.writeFileSync(BAD_FILE, '{ "type": "FeatureCollection", "features": [ { oops ');

/* ───────────────────────── run ───────────────────────── */

const browser = await (useWebKit ? webkit : chromium).launch({
  headless: !process.env.HEADFUL, args: useWebKit ? [] : GL_ARGS,
});
const ctx = await browser.newContext(DESKTOP);
await installStubs(ctx);
const page = await ctx.newPage();
page.setDefaultTimeout(15000);

const state = {}; // shared between checks

/* 1 ─ regression on existing pages */
await check(1, "Regression: existing pages load without page errors", async (t) => {
  const visit = async (url, label, extra) => {
    const tr = track(page, label);
    const res = await page.goto(BASE + url, { waitUntil: "domcontentloaded" });
    await page.waitForLoadState("networkidle", { timeout: 20000 }).catch(() => {});
    await sleep(1200);
    t.ok(res && res.status() === 200, `${url} HTTP ${res && res.status()}`);
    if (extra) await extra();
    tr.stop();
    t.ok(tr.pageErrors().length === 0, `${url} page errors: ${tr.pageErrors().length}`);
    return tr;
  };
  await visit("/", "/", async () => {
    const tab = page.getByRole("tab", { name: "Explore" });
    t.ok((await tab.getAttribute("aria-selected")) === "true", "/ opens in Explore view");
    await shot(page, "01-homepage.png");
  });
  await visit("/?view=overview", "/?view=overview", async () => {
    t.ok((await page.getByRole("tab", { name: "Overview" }).getAttribute("aria-selected")) === "true", "/?view=overview shows Overview");
  });
  // Overview through the nav from Explore
  const tr = track(page, "/ (nav → Overview)");
  await page.goto(BASE + "/", { waitUntil: "domcontentloaded" });
  await sleep(800);
  await page.locator('nav[aria-label="Main"]').getByRole("link", { name: "Overview" }).click();
  await until(async () => (await page.getByRole("tab", { name: "Overview" }).getAttribute("aria-selected")) === "true", { msg: "overview via nav" });
  t.ok(page.url().includes("view=overview"), `nav click → ${page.url().replace(BASE, "")}`);
  await sleep(1500);
  await shot(page, "02-overview.png");
  tr.stop();
  t.ok(tr.pageErrors().length === 0, `overview via nav page errors: ${tr.pageErrors().length}`);

  await visit("/water", "/water", async () => {
    const charts = await until(async () => {
      const n = await page.locator("[_echarts_instance_]").count();
      return n > 0 ? n : null;
    }, { timeout: 15000, msg: "echarts on /water" }).catch(() => 0);
    const canvases = await page.locator("canvas").count();
    t.ok(charts > 0, `/water ECharts instances: ${charts}, canvases: ${canvases}`);
    const link = page.getByRole("link", { name: /Analyze a field/ });
    t.ok((await link.count()) === 1, "/water has one 'Analyze a field' link");
    t.ok((await link.getAttribute("href")) === "/my-land", `'Analyze a field' href=${await link.getAttribute("href")}`);
    await link.scrollIntoViewIfNeeded();
    await page.evaluate(() => window.scrollBy(0, -260));
    await sleep(600);
    await shot(page, "12-water-entry-point.png");
  });
  await visit("/electricity", "/electricity");
  await visit("/methodology", "/methodology");
  await visit("/dashboard", "/dashboard", async () => {
    t.ok((await page.getByRole("tab", { name: "Overview" }).getAttribute("aria-selected")) === "true", "/dashboard opens Overview");
  });
});

/* 2 ─ navigation */
await check(2, "Nav: My Land between Overview and Water & Agriculture; active state; view switcher", async (t) => {
  await page.goto(BASE + "/", { waitUntil: "domcontentloaded" });
  await sleep(800);
  const labels = await page.locator('nav[aria-label="Main"] a').allInnerTexts();
  const i = labels.map((s) => s.trim()).indexOf("My Land");
  t.ok(i > 0 && labels[i - 1].trim() === "Overview" && labels[i + 1].trim() === "Water & Agriculture", `desktop nav order: ${labels.map((s) => s.trim()).join(" | ")}`);
  // view switcher
  await page.getByRole("tab", { name: "Analytics" }).click();
  await until(async () => (await page.getByRole("tab", { name: "Analytics" }).getAttribute("aria-selected")) === "true", { msg: "analytics tab" });
  t.ok(page.url().includes("view=analytics"), `Analytics tab → ${page.url().replace(BASE, "")}`);
  await page.getByRole("tab", { name: "Overview" }).click();
  await until(async () => (await page.getByRole("tab", { name: "Overview" }).getAttribute("aria-selected")) === "true", { msg: "overview tab" });
  t.ok(page.url().includes("view=overview"), "Overview tab works");
  await page.getByRole("tab", { name: "Explore" }).click();
  await until(async () => (await page.getByRole("tab", { name: "Explore" }).getAttribute("aria-selected")) === "true", { msg: "explore tab" });
  t.ok(!page.url().includes("view="), "Explore tab works");
  // click My Land
  await page.locator('nav[aria-label="Main"]').getByRole("link", { name: "My Land" }).click();
  await page.waitForURL("**/my-land", { timeout: 15000 });
  t.ok(page.url().endsWith("/my-land"), "clicking My Land navigates to /my-land");
  const cur = await page.locator('nav[aria-label="Main"]').getByRole("link", { name: "My Land" }).getAttribute("aria-current");
  t.ok(cur === "page", `My Land aria-current=${cur}`);
  // mobile menu
  const mctx = await browser.newContext({ ...devices["iPhone 13"] });
  await installStubs(mctx);
  const mp = await mctx.newPage();
  await mp.goto(BASE + "/water", { waitUntil: "domcontentloaded" });
  await mp.getByRole("button", { name: "Menu" }).click();
  const mlabels = (await mp.locator('nav[aria-label="Main mobile"] a').allInnerTexts()).map((s) => s.trim());
  const j = mlabels.indexOf("My Land");
  t.ok(j > 0 && mlabels[j - 1] === "Overview" && mlabels[j + 1] === "Water & Agriculture", `mobile menu order: ${mlabels.join(" | ")}`);
  await mp.locator('nav[aria-label="Main mobile"]').getByRole("link", { name: "My Land" }).click();
  await mp.waitForURL("**/my-land", { timeout: 15000 });
  t.ok(mp.url().endsWith("/my-land"), "mobile menu → /my-land");
  await mp.getByRole("button", { name: "Menu" }).click();
  const mcur = await mp.locator('nav[aria-label="Main mobile"]').getByRole("link", { name: "My Land" }).getAttribute("aria-current");
  notes.mobileAriaCurrent = mcur;
  t.note(`mobile menu My Land aria-current=${mcur} (desktop nav only sets it)`);
  await mctx.close();
});

/* 3 ─ initial state */
const land = track(page, "/my-land");
await check(3, "My Land initial state", async (t) => {
  await page.goto(BASE + "/my-land", { waitUntil: "domcontentloaded" });
  await waitMapReady(page);
  t.ok((await page.locator("canvas.maplibregl-canvas").count()) === 1, "map canvas present");
  t.ok(await page.getByRole("heading", { name: "My Land", level: 1 }).isVisible(), "'My Land' heading");
  t.ok(await page.getByLabel("Search a place or coordinates in Kyrgyzstan").isVisible(), "search box");
  t.ok(await page.getByRole("button", { name: "Add field" }).isEnabled(), "Add field enabled");
  t.ok(await page.getByText("No fields yet.").isVisible(), "empty state text");
  t.ok(await page.getByText(/saved only in this browser on this device/).isVisible(), "device-only notice");
  const total = await totalRegistered(page);
  t.ok(/^0 m²/.test(total), `total area '${total.replace(/\s+/g, " ")}'`);
  const s = await settle(page);
  state.initialView = s;
  t.ok(s.lat != null && s.zoom != null, `info strip: ${s.text.replace(/\s+/g, " ").slice(0, 90)}`);
  const attrib = await page.locator(".maplibregl-ctrl-attrib").innerText();
  t.ok(/Sentinel-2 cloudless/.test(attrib) && /EOX/.test(attrib), `attribution: ${attrib.replace(/\s+/g, " ").slice(0, 120)}`);
  await sleep(800);
  await shot(page, "03-my-land-initial.png");
});

/* 4 ─ search */
await check(4, "Search: Nominatim (stubbed) results + coordinate search without geocoder", async (t) => {
  const before = requestLog.filter((r) => r.host === "nominatim.openstreetmap.org").length;
  await searchFor(page, "Sokuluk");
  const item = page.getByRole("button", { name: /Sokuluk/ }).first();
  await item.waitFor({ timeout: 8000 });
  t.ok(await page.getByText("Search: Nominatim · © OpenStreetMap contributors").isVisible(), "OSM/Nominatim attribution under results");
  const after = requestLog.filter((r) => r.host === "nominatim.openstreetmap.org");
  t.ok(after.length === before + 1, `geocoder requests for 'Sokuluk': ${after.length - before}`);
  const req = after.at(-1);
  t.ok(req && /countrycodes=kg/.test(req.url) && /format=jsonv2/.test(req.url), "request has countrycodes=kg, format=jsonv2");
  await item.click();
  const s = await settle(page);
  t.ok(Math.abs(s.lat - 42.86) < 0.02 && Math.abs(s.lon - 74.3) < 0.02, `after picking result centre=${s.lat},${s.lon} zoom=${s.zoom}`);
  t.ok(s.zoom > 11, `zoomed in (zoom ${s.zoom})`);
  t.ok((await page.locator(".land-pin").count()) === 1, "search marker placed");

  const n0 = requestLog.filter((r) => r.host === "nominatim.openstreetmap.org").length;
  await searchFor(page, "42.80, 74.40");
  const s2 = await (async () => {
    await sleep(300);
    return settle(page);
  })();
  const n1 = requestLog.filter((r) => r.host === "nominatim.openstreetmap.org").length;
  t.ok(n1 === n0, `coordinate search geocoder requests: ${n1 - n0}`);
  t.ok(Math.abs(s2.lat - 42.8) < 0.0005 && Math.abs(s2.lon - 74.4) < 0.0005, `coordinate search centre=${s2.lat},${s2.lon} zoom=${s2.zoom}`);
  state.searchZoom = s2.zoom;
  // clear results list so it does not cover the panel
  await page.getByRole("button", { name: "Clear search" }).click();
  await sleep(1500); // tiles
  await shot(page, "04-satellite-map.png");
});

/* 20 ─ as-shipped layout of overlay panels (no CSS shim) */
await check(20, "Layout (as shipped): right panel, drawing toolbar and mobile sheet are positioned overlays", async (t) => {
  await setShim(page, false);
  await page.getByRole("button", { name: "Add field" }).click();
  const tb = page.getByRole("toolbar", { name: "Drawing tools" });
  await tb.waitFor({ state: "attached" });
  await sleep(600);
  const vp = page.viewportSize();
  const info = await page.evaluate(() => {
    const q = (sel) => {
      const el = document.querySelector(sel);
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return { pos: getComputedStyle(el).position, x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) };
    };
    return {
      toolbar: q('[role="toolbar"][aria-label="Drawing tools"]'),
      right: q('aside.land-panel:not([aria-label])'),
      left: q('aside[aria-label="My Land: farms and fields"]'),
    };
  });
  notes.layoutDesktop = info;
  const tbIn = info.toolbar && info.toolbar.y >= 0 && info.toolbar.y + info.toolbar.h <= vp.height;
  t.ok(info.toolbar && info.toolbar.pos === "absolute", `drawing toolbar position=${info.toolbar && info.toolbar.pos} rect=${JSON.stringify(info.toolbar)}`);
  t.ok(tbIn, `drawing toolbar inside viewport (${vp.width}x${vp.height})`);
  t.ok(info.right && info.right.pos === "absolute" && info.right.x > vp.width / 2, `right panel position=${info.right && info.right.pos} rect=${JSON.stringify(info.right)}`);
  await shot(page, "bug-qa1-desktop-drawing-as-shipped.png");
  await page.keyboard.press("Escape"); // Escape cancels drawing (works even though the toolbar is off-screen)
  await tb.waitFor({ state: "detached", timeout: 5000 });
  await setShim(page, true);
  // mobile sheet
  const mctx = await browser.newContext({ ...devices["iPhone 13"] });
  await installStubs(mctx);
  const mp = await mctx.newPage();
  await mp.goto(BASE + "/my-land", { waitUntil: "domcontentloaded" });
  await waitMapReady(mp, { mobile: true });
  await setShim(mp, false);
  const sheet = await mp.getByRole("region", { name: "My Land panel" }).boundingBox();
  const stripBox = await strip(mp).locator("xpath=..").boundingBox();
  const vpm = mp.viewportSize();
  t.ok(Math.abs(sheet.y + sheet.height - stripBox.y) < 4, `mobile sheet bottom=${Math.round(sheet.y + sheet.height)} should sit on the info strip at y=${Math.round(stripBox.y)} (sheet top=${Math.round(sheet.y)}, viewport ${vpm.height})`);
  await shot(mp, "bug-qa1-mobile-as-shipped.png");
  await mctx.close();
});

/* 5 ─ draw */
await check(5, "Draw a pentagon: toolbar, live area, undo/redo, finish", async (t) => {
  await page.getByRole("button", { name: "Add field" }).click();
  const tb = page.getByRole("toolbar", { name: "Drawing tools" });
  await tb.waitFor();
  t.ok(true, "drawing toolbar visible");
  await sleep(500);
  const cal = await calibrate(page, await mapRegion(page));
  t.note(`calibration ${cal.mPerPx.toFixed(2)} m/px`);
  const px = PENTAGON.map((p) => cal.toPx(p));
  const panel = page.locator('section[aria-label="Drawing a field"]');
  const finish = tb.getByRole("button", { name: "Finish" });
  for (let i = 0; i < 2; i++) {
    await page.mouse.click(px[i].x, px[i].y);
    await sleep(350);
  }
  t.ok(await finish.isDisabled(), "Finish disabled with 2 points");
  t.ok(/Edge length so far: \d/.test(await panel.innerText()), "edge length shown with 2 points");
  for (let i = 2; i < 5; i++) {
    await page.mouse.click(px[i].x, px[i].y);
    await sleep(350);
  }
  const live5 = (await tb.innerText()).replace(/\s+/g, " ");
  const panelHa5 = await panel.locator(".t-num").first().innerText();
  t.ok(/(m²|ha)/.test(live5), `toolbar live area after 5 points: '${live5}'`);
  t.ok(/\d/.test(panelHa5), `right panel live area ${panelHa5} ha`);
  const v5 = await ddValue(panel, "Vertices");
  await shot(page, "05-polygon-drawing.png", { fixed: true });
  // undo / redo
  t.ok(await tb.getByRole("button", { name: "Undo" }).isEnabled(), "Undo enabled");
  await tb.getByRole("button", { name: "Undo" }).click();
  await sleep(300);
  const vU = await ddValue(panel, "Vertices");
  const areaU = await ddValue(panel, "Square metres");
  t.ok(+vU === +v5 - 1, `Undo: vertices ${v5} → ${vU}`);
  t.ok(await tb.getByRole("button", { name: "Redo" }).isEnabled(), "Redo enabled after undo");
  await tb.getByRole("button", { name: "Redo" }).click();
  await sleep(300);
  const vR = await ddValue(panel, "Vertices");
  const areaR = await ddValue(panel, "Square metres");
  t.ok(+vR === +v5, `Redo: vertices ${vU} → ${vR}`);
  t.note(`area after undo ${areaU}, after redo ${areaR}`);
  // finish by clicking the first vertex
  await page.mouse.click(px[0].x, px[0].y);
  const reg = page.locator('section[aria-label="Register field"]');
  await reg.waitFor({ timeout: 5000 });
  t.ok(true, "registration panel shown after clicking first vertex");
  const ha = await reg.locator(".t-num").first().innerText();
  state.regM2 = num(await ddValue(reg, "Square metres"));
  state.regHa = num(await ddValue(reg, "Hectares"));
  state.regVertices = +(await ddValue(reg, "Vertices"));
  t.ok(state.regVertices === 5, `registered polygon vertices: ${state.regVertices}`);
  t.ok(num(ha) > 5 && num(ha) < 25, `area headline ${ha} ha (expected ~11.5 ha for r=220 m pentagon)`);
  t.ok(await reg.getByRole("button", { name: "Save field" }).isEnabled(), "Save enabled");
  t.ok((await reg.locator('[role="alert"]').count()) === 0, "no validation issues");
  await sleep(400);
  await shot(page, "06-completed-field.png", { fixed: true });
});

/* 7 ─ register */
await check(7, "Register field with details and save", async (t) => {
  const reg = page.locator('section[aria-label="Register field"]');
  t.ok((await reg.getByLabel("Farm", { exact: true }).inputValue()) === "__new__", "farm defaults to + New farm");
  await reg.getByLabel("New farm name").fill("Test farm A");
  await reg.getByLabel("Field name").fill("North plot");
  await reg.getByLabel("Land type").selectOption({ label: "Orchard" });
  await reg.getByLabel("Crop").selectOption({ label: "Potatoes" });
  await reg.getByLabel("Irrigation").selectOption({ label: "Drip" });
  await reg.getByLabel("Planting date").fill("2026-04-15");
  await reg.getByLabel("Notes").fill("Synthetic QA test field, not real farm data.");
  await reg.getByRole("button", { name: "Save field" }).click();
  const det = page.locator('section[aria-label="Field North plot"]');
  await det.waitFor({ timeout: 8000 });
  t.ok(true, "details panel for 'North plot'");
  const left = page.locator('aside[aria-label="My Land: farms and fields"]');
  t.ok(await left.getByText("Test farm A").isVisible(), "farm 'Test farm A' in list");
  t.ok(await left.getByRole("button", { name: /North plot/ }).isVisible(), "field 'North plot' in list");
  const leftRow = (await left.getByRole("button", { name: /North plot/ }).innerText()).replace(/\s+/g, " ");
  t.ok(/Potatoes · Orchard/.test(leftRow), `list row: ${leftRow}`);
  const m2 = num(await ddValue(det, "Square metres"));
  t.ok(Math.abs(m2 - state.regM2) <= 1, `details m² ${m2} = registration m² ${state.regM2}`);
  const per = await ddValue(det, "Perimeter");
  const centre = await ddValue(det, "Centre");
  t.ok(/\d/.test(per), `perimeter ${per}`);
  const c = parseLL(centre);
  t.ok(c && Math.abs(c.lat - SITE[1]) < 0.0006 && Math.abs(c.lon - SITE[0]) < 0.0008, `centre ${centre}`);
  t.ok((await ddValue(det, "Crop")) === "Potatoes", "crop Potatoes");
  t.ok((await ddValue(det, "Land type")) === "Orchard", "land type Orchard");
  t.ok((await ddValue(det, "Irrigation")) === "Drip", "irrigation Drip");
  t.ok((await ddValue(det, "Planting date")) === "15 Apr 2026", "planting date (shown in the interface language; stored as 2026-04-15)");
  t.ok((await ddValue(det, "Farm")) === "Test farm A", "farm name");
  t.ok(await det.getByText("Synthetic QA test field").isVisible(), "notes shown");
  const total = (await totalRegistered(page)).replace(/\s+/g, " ");
  t.ok(total.includes(`${(state.regM2 / 1e4).toFixed(2)} ha`) && /1 field/.test(total), `total registered: ${total}`);
  await sleep(500);
  await shot(page, "07-field-info-panel.png", { fixed: true });
});

/* 6 ─ measurement validation (needs the saved field to export) */
await check(6, "Measurement: UI area vs independent geodesic computation of exported polygon", async (t) => {
  const det = page.locator('section[aria-label="Field North plot"]');
  const { json } = await captureDownload(page, () => det.getByRole("button", { name: "GeoJSON" }).click());
  const ring = json.features[0].geometry.coordinates[0];
  state.northRing = ring;
  const turf = turfArea({ type: "Polygon", coordinates: [ring] });
  const geo = geodesicArea(ring);
  const ui = state.regM2;
  const dT = (ui - turf) / turf;
  const dG = (ui - geo) / geo;
  t.ok(Math.abs(dT) < 0.005, `UI ${ui} m² vs @turf/area (sphere) ${turf.toFixed(1)} m² → ${(dT * 100).toFixed(3)}%`);
  t.ok(Math.abs(dG) < 0.0002, `UI vs GeographicLib WGS84 ellipsoid ${geo.toFixed(1)} m² → ${(dG * 100).toFixed(4)}%`);
  t.ok(Math.abs(state.regHa - ui / 1e4) < 0.006, `ha ${state.regHa} consistent with m² ${ui}`);
  const ha = json.features[0].properties.area_ha;
  t.ok(Math.abs(ha - geo / 1e4) < 0.001, `exported area_ha ${ha}`);
  // drawn vs intended: corners should be within ~2 px of targets
  const open = ring.slice(0, -1);
  const intended = turfArea({ type: "Polygon", coordinates: [closeRing(PENTAGON)] });
  t.note(`intended pentagon area ${intended.toFixed(0)} m², drawn ${turf.toFixed(0)} m², vertices ${open.length}`);
});

/* 8 ─ persistence */
await check(8, "Persistence across reload; selecting focuses the field", async (t) => {
  await page.goto(BASE + "/my-land", { waitUntil: "domcontentloaded" });
  await waitMapReady(page);
  const left = page.locator('aside[aria-label="My Land: farms and fields"]');
  const btn = left.getByRole("button", { name: /North plot/ });
  await btn.waitFor({ timeout: 8000 });
  t.ok(true, "field listed after reload");
  const s0 = await settle(page);
  await btn.click();
  const det = page.locator('section[aria-label="Field North plot"]');
  await det.waitFor();
  t.ok(true, "details shown after selecting");
  const s = await settle(page);
  t.ok(s.zoom > 13 && Math.abs(s.lat - SITE[1]) < 0.003 && Math.abs(s.lon - SITE[0]) < 0.003, `map focused: centre ${s.lat},${s.lon} zoom ${s.zoom} (was zoom ${s0.zoom})`);
  t.ok(Math.abs(num(await ddValue(det, "Square metres")) - state.regM2) <= 1, "same area after reload");
});

/* 9 ─ edit details */
await check(9, "Edit details: rename + crop change persist", async (t) => {
  const det = page.locator('section[aria-label="Field North plot"]');
  await det.getByRole("button", { name: "Edit details" }).click();
  const ed = page.locator('section[aria-label="Edit field details"]');
  await ed.waitFor();
  await ed.getByLabel("Field name").fill("North plot (renamed)");
  await ed.getByLabel("Crop").selectOption({ label: "Maize" });
  await ed.getByRole("button", { name: "Save changes" }).click();
  const det2 = page.locator('section[aria-label="Field North plot (renamed)"]');
  await det2.waitFor();
  t.ok((await ddValue(det2, "Crop")) === "Maize", "crop updated in panel");
  await page.reload({ waitUntil: "domcontentloaded" });
  await waitMapReady(page);
  const left = page.locator('aside[aria-label="My Land: farms and fields"]');
  const row = left.getByRole("button", { name: /North plot \(renamed\)/ });
  await row.waitFor({ timeout: 8000 });
  t.ok(/Maize/.test(await row.innerText()), "renamed field with Maize after reload");
  await row.click();
  await det2.waitFor();
  t.ok((await ddValue(det2, "Crop")) === "Maize" && (await ddValue(det2, "Land type")) === "Orchard", "details persisted");
});

/* 10 ─ edit boundary */
await check(10, "Edit boundary: drag vertex outward, live area, save, persist", async (t) => {
  const det = page.locator('section[aria-label="Field North plot (renamed)"]');
  const before = num(await ddValue(det, "Square metres"));
  await det.getByRole("button", { name: "Edit boundary" }).click();
  await page.getByRole("toolbar", { name: "Boundary editing tools" }).waitFor();
  t.ok(await det.getByText("Editing boundary").isVisible(), "panel in editing mode");
  await settle(page);
  const cal = await calibrate(page, await mapRegion(page));
  const v = state.northRing[0]; // top vertex
  const p = cal.toPx(v);
  // direction outward from centre
  const cpx = cal.toPx(SITE);
  const dx = p.x - cpx.x, dy = p.y - cpx.y, len = Math.hypot(dx, dy);
  const target = { x: p.x + (dx / len) * 60, y: p.y + (dy / len) * 60 };
  await page.mouse.move(p.x, p.y);
  await sleep(150);
  await page.mouse.down();
  for (let i = 1; i <= 12; i++) {
    await page.mouse.move(p.x + ((target.x - p.x) * i) / 12, p.y + ((target.y - p.y) * i) / 12);
    await sleep(30);
  }
  await page.mouse.up();
  await sleep(500);
  const live = num(await ddValue(det, "Square metres"));
  t.ok(live > before * 1.03, `live area ${before} → ${live} m² while editing`);
  t.ok(await page.getByRole("toolbar", { name: "Boundary editing tools" }).getByRole("button", { name: "Undo" }).isEnabled(), "Undo enabled after drag");
  await shot(page, "10-edit-boundary-dragged.png");
  await det.getByRole("button", { name: "Save boundary" }).click();
  await page.getByRole("toolbar", { name: "Boundary editing tools" }).waitFor({ state: "detached", timeout: 5000 });
  await sleep(800);
  const toastText = (await page.locator(".land-panel.px-3.py-2").allInnerTexts()).join(" | ");
  t.note(`toast after Save boundary: '${toastText}'`);
  state.boundaryToast = toastText;
  const saved = num(await ddValue(det, "Square metres"));
  t.ok(Math.abs(saved - live) <= 1, `saved area ${saved} m² (= live ${live})`);
  await page.reload({ waitUntil: "domcontentloaded" });
  await waitMapReady(page);
  const left = page.locator('aside[aria-label="My Land: farms and fields"]');
  await left.getByRole("button", { name: /North plot \(renamed\)/ }).click();
  await det.waitFor();
  const after = num(await ddValue(det, "Square metres"));
  t.ok(Math.abs(after - saved) <= 1, `after reload ${after} m²`);
  state.editedM2 = after;
});

/* 10b ─ edit-boundary save reliability (timing between drag end and Save) */
await check("10.2", "Edit boundary repeatability: Save right after a drag persists the dragged shape", async (t) => {
  const det = () => page.locator('section[aria-label="Field North plot (renamed)"]');
  const runs = [];
  const delays = [100, 500, 1500, 100, 500, 1500];
  for (let k = 0; k < delays.length; k++) {
    const before = num(await ddValue(det(), "Square metres"));
    await det().getByRole("button", { name: "Edit boundary" }).click();
    const tb = page.getByRole("toolbar", { name: "Boundary editing tools" });
    await tb.waitFor();
    await settle(page);
    const cal = await calibrate(page, await mapRegion(page));
    // current geometry from an export would be exact; vertex screen positions are re-derived from the
    // original pentagon rotated through vertices 1..4 (vertex 0 was moved by check 10)
    const v = state.northRing[1 + (k % 4)];
    const p = cal.toPx(v);
    const cpx = cal.toPx(SITE);
    const dx = p.x - cpx.x, dy = p.y - cpx.y, len = Math.hypot(dx, dy);
    const sign = k % 2 === 0 ? 1 : -1; // alternate outward / back inward
    const target = { x: p.x + sign * (dx / len) * 25, y: p.y + sign * (dy / len) * 25 };
    await page.mouse.move(p.x, p.y);
    await sleep(150);
    await page.mouse.down();
    for (let i = 1; i <= 8; i++) {
      await page.mouse.move(p.x + ((target.x - p.x) * i) / 8, p.y + ((target.y - p.y) * i) / 8);
      await sleep(30);
    }
    await page.mouse.up();
    // keep the moved vertex as the new reference
    state.northRing[1 + (k % 4)] = cal.toLL(target.x, target.y);
    await sleep(delays[k]);
    const live = num(await ddValue(det(), "Square metres"));
    await det().getByRole("button", { name: "Save boundary" }).click();
    await tb.waitFor({ state: "detached", timeout: 5000 });
    await sleep(1000);
    const toasts = (await page.locator(".land-panel.px-3.py-2").allInnerTexts()).join(" | ");
    const saved = num(await ddValue(det(), "Square metres"));
    runs.push({ delay: delays[k], before, live, saved, ok: live !== before && Math.abs(saved - live) <= 1, toasts });
    await sleep(3500); // let toasts expire
  }
  notes.boundaryRuns = runs;
  for (const r of runs) t.ok(r.ok, `delay ${r.delay} ms: before ${r.before}, live ${r.live}, saved ${r.saved}, toast '${r.toasts}'`);
  // persisted?
  await page.reload({ waitUntil: "domcontentloaded" });
  await waitMapReady(page);
  await page.locator('aside[aria-label="My Land: farms and fields"]').getByRole("button", { name: /North plot \(renamed\)/ }).click();
  const after = num(await ddValue(det(), "Square metres"));
  t.ok(Math.abs(after - runs.at(-1).saved) <= 1, `after reload ${after} m² (last saved ${runs.at(-1).saved})`);
  state.editedM2 = after;
});

/* 11 ─ invalid polygons */
await check(11, "Invalid polygons: bow-tie refused / flagged; Finish disabled with 2 points", async (t) => {
  // close details, move to an empty spot west of the field
  await page.getByRole("button", { name: "Close field panel" }).click();
  await searchFor(page, "42.80, 74.385");
  await page.getByRole("button", { name: "Clear search" }).click();
  await settle(page);
  await page.getByRole("button", { name: "Add field" }).click();
  const tb = page.getByRole("toolbar", { name: "Drawing tools" });
  await tb.waitFor();
  await sleep(300);
  const cal = await calibrate(page, await mapRegion(page));
  const c = cal.toPx([74.385, 42.8]);
  const r = 90;
  const A = { x: c.x - r, y: c.y - r }, B = { x: c.x + r, y: c.y + r }, C = { x: c.x + r, y: c.y - r }, D = { x: c.x - r, y: c.y + r };
  for (const p of [A, B, C]) {
    await page.mouse.click(p.x, p.y);
    await sleep(350);
  }
  const panel = page.locator('section[aria-label="Drawing a field"]');
  await page.mouse.click(D.x, D.y); // C→D crosses A→B
  await sleep(400);
  const vAfterD = +(await ddValue(panel, "Vertices"));
  const tbText = (await tb.innerText()).replace(/\s+/g, " ");
  t.note(`after crossing click: panel vertices=${vAfterD} (includes cursor preview), toolbar '${tbText}'`);
  const alerts = await page.locator('[role="alert"]').allInnerTexts();
  const toastTxt = (await page.locator(".pointer-events-none.absolute.bottom-12").innerText().catch(() => "")).trim();
  t.note(`feedback on refused point: alerts=${JSON.stringify(alerts)} toast='${toastTxt}'`);
  state.bowtieFeedback = { alerts, toastTxt };
  await shot(page, "11-validation-error.png");
  // Finish and look at what was registered
  await tb.getByRole("button", { name: "Finish" }).click();
  const reg = page.locator('section[aria-label="Register field"]');
  await reg.waitFor({ timeout: 5000 });
  const verts = +(await ddValue(reg, "Vertices"));
  const issues = await reg.locator('[role="alert"]').allInnerTexts();
  const saveEnabled = await reg.getByRole("button", { name: "Save field" }).isEnabled();
  const refused = verts === 3 && issues.length === 0;
  const flagged = verts === 4 && issues.some((s) => /cross/i.test(s)) && !saveEnabled;
  t.ok(refused || flagged, refused ? "crossing point was refused while drawing (result is a 3-vertex triangle)" : flagged ? "self-intersection flagged, Save disabled" : `unexpected: vertices=${verts} issues=${JSON.stringify(issues)} saveEnabled=${saveEnabled}`);
  state.bowtie = { verts, issues, saveEnabled };
  await reg.getByRole("button", { name: "Cancel" }).click();
  await reg.waitFor({ state: "detached" });
  // two points only
  await page.getByRole("button", { name: "Add field" }).click();
  await tb.waitFor();
  await page.mouse.click(A.x, A.y);
  await sleep(350);
  await page.mouse.click(C.x, C.y);
  await sleep(350);
  t.ok(await tb.getByRole("button", { name: "Finish" }).isDisabled(), "Finish disabled with only 2 points");
  await page.keyboard.press("Enter");
  await sleep(500);
  t.ok((await page.locator('section[aria-label="Register field"]').count()) === 0, "Enter with 2 points does not create a field");
  await shot(page, "11b-validation-two-points.png");
  await tb.getByRole("button", { name: "Cancel" }).click();
  await tb.waitFor({ state: "detached" });
  t.ok(true, "Cancel leaves drawing mode");
});

/* 12 ─ export */
function assertFc(t, json, label, expectN) {
  t.ok(json.type === "FeatureCollection", `${label}: FeatureCollection`);
  t.ok(json.features.length === expectN, `${label}: ${json.features.length} feature(s)`);
  for (const f of json.features) {
    const g = f.geometry;
    const ring = g.coordinates[0];
    const first = ring[0], last = ring.at(-1);
    t.ok(g.type === "Polygon", `${label}/${f.properties.name}: Polygon`);
    t.ok(ring.every(([lon, lat]) => lon > 73 && lon < 76 && lat > 42 && lat < 43.5), `${label}/${f.properties.name}: lon/lat order`);
    t.ok(first[0] === last[0] && first[1] === last[1] && ring.length >= 4, `${label}/${f.properties.name}: closed ring (${ring.length} positions)`);
    const p = f.properties;
    t.ok(p.name && p.crop && p.landClass && typeof p.area_ha === "number", `${label}/${p.name}: name/crop/landClass/area_ha=${p.area_ha}`);
  }
}
await check(12, "Export: selected field + Export all are valid GeoJSON", async (t) => {
  const left = page.locator('aside[aria-label="My Land: farms and fields"]');
  await left.getByRole("button", { name: /North plot \(renamed\)/ }).click();
  const det = page.locator('section[aria-label="Field North plot (renamed)"]');
  await det.waitFor();
  const one = await captureDownload(page, () => det.getByRole("button", { name: "GeoJSON" }).click());
  t.ok(/\.geojson$/.test(one.name), `file ${one.name}`);
  assertFc(t, one.json, "single", 1);
  const p = one.json.features[0].properties;
  t.ok(p.name === "North plot (renamed)" && p.crop === "maize" && p.landClass === "orchard" && p.irrigation === "drip" && p.farm === "Test farm A", "single: properties match saved field");
  t.ok(Math.abs(p.area_ha - state.editedM2 / 1e4) < 0.001, `single: area_ha ${p.area_ha} matches panel`);
  const all = await captureDownload(page, () => left.getByRole("button", { name: "Export all" }).click());
  t.ok(/^dala-fields-\d{4}-\d{2}-\d{2}\.geojson$/.test(all.name), `file ${all.name}`);
  assertFc(t, all.json, "all", 1);
  state.exportAllFile = all.file;
  const prior = await totalRegistered(page);
  await chooseFile(page, all.file);
  const dup = page.getByRole("dialog");
  await dup.waitFor();
  t.ok(/1 duplicate field skipped/.test(await dup.innerText()), "duplicate warning");
  t.ok((await dup.getByRole("button", { name: /^Import/ }).count()) === 0, "cannot submit a duplicate-only file");
  await dup.getByRole("button", { name: "Cancel" }).click();
  await dup.waitFor({ state: "detached" });
  t.ok((await totalRegistered(page)) === prior, "registered area unchanged after duplicate preview");
});

/* 13 ─ import */
await check(13, "Import: 2 valid + 1 skipped into a new farm; invalid JSON → error toast", async (t) => {
  await page.getByRole("button", { name: "Close field panel" }).click().catch(() => {});
  await chooseFile(page, IMPORT_FILE);
  const dlg = page.getByRole("dialog");
  await dlg.waitFor();
  const txt = (await dlg.innerText()).replace(/\s+/g, " ");
  t.ok(/2 valid fields found/.test(txt) && /1 skipped/.test(txt), `dialog: ${txt.slice(0, 160)}`);
  t.ok(/Feature 3 \(Irrigation ditch\)/.test(txt), "skipped feature named");
  const focusedInDialog = await page.evaluate(() => !!document.activeElement?.closest('[role="dialog"]'));
  t.ok(focusedInDialog, "focus moved into import dialog");
  await dlg.getByLabel("Add to farm").selectOption({ label: "+ New farm…" });
  await dlg.getByLabel("New farm name").fill("Test farm B");
  await dlg.getByRole("button", { name: "Import 2 fields" }).click();
  await dlg.waitFor({ state: "detached" });
  const left = page.locator('aside[aria-label="My Land: farms and fields"]');
  await left.getByRole("button", { name: /South orchard/ }).waitFor();
  t.ok(await left.getByRole("button", { name: /East meadow/ }).isVisible(), "imported fields listed");
  t.ok(await left.getByText("Test farm B").isVisible(), "new farm 'Test farm B'");
  t.ok(/Barley/.test(await left.getByRole("button", { name: /South orchard/ }).innerText()), "crop from file properties (barley) applied");
  const s = await settle(page);
  const all = [...IMPORT_A, ...IMPORT_B];
  // "fits to them": every imported vertex must be on screen in the unobstructed map area
  // (right of the left panel, left of the map controls), and the view must be zoomed in.
  const cal = await calibrate(page, await mapRegion(page));
  await pointerOff(page);
  const cv = await page.locator("canvas.maplibregl-canvas").boundingBox();
  const lp = await page.locator('aside[aria-label="My Land: farms and fields"]').boundingBox();
  const pts = all.map((ll) => cal.toPx(ll));
  const minX = Math.min(...pts.map((p) => p.x)), maxX = Math.max(...pts.map((p) => p.x));
  const minY = Math.min(...pts.map((p) => p.y)), maxY = Math.max(...pts.map((p) => p.y));
  const inView = minX > lp.x + lp.width && maxX < cv.x + cv.width - 60 && minY > cv.y && maxY < cv.y + cv.height;
  t.ok(inView && s.zoom > 13, `map fitted to imports: zoom ${s.zoom}, imported vertices span x ${minX.toFixed(0)}–${maxX.toFixed(0)}, y ${minY.toFixed(0)}–${maxY.toFixed(0)} (unobstructed map x ${(lp.x + lp.width).toFixed(0)}–${(cv.x + cv.width - 60).toFixed(0)})`);
  const total = (await totalRegistered(page)).replace(/\s+/g, " ");
  t.ok(/3 fields/.test(total), `total: ${total}`);
  // Restore the multi-farm backup into an empty browser without changing the original.
  const backup = await captureDownload(page, () => left.getByRole("button", { name: "Export all" }).click());
  const clean = await browser.newContext(DESKTOP);
  try {
    await installStubs(clean);
    const restored = await clean.newPage();
    await restored.goto(BASE + "/my-land", { waitUntil: "domcontentloaded" });
    await waitMapReady(restored);
    await chooseFile(restored, backup.file);
    const preview = restored.getByRole("dialog");
    await preview.waitFor();
    t.ok(await preview.getByLabel("Add to farm").inputValue() === "__keep_farms__", "preserves groups by default");
    await preview.getByRole("button", { name: "Import 3 fields" }).click();
    await preview.waitFor({ state: "detached" });
    await restored.reload({ waitUntil: "domcontentloaded" });
    await waitMapReady(restored);
    await restored.getByRole("button", { name: /South orchard/ }).waitFor();
    for (const [farm, count] of [["Test farm A", 1], ["Test farm B", 2]]) {
      const group = restored.locator('aside[aria-label="My Land: farms and fields"] li').filter({
        has: restored.getByRole("button", { name: "Rename " + farm, exact: true }),
      });
      t.ok((await group.innerText()).replace(/\s+/g, " ").includes(count + " field"), farm + " restored with its own fields");
    }
  } finally {
    await clean.close();
  }
  // zoom out a notch to show both farms, then screenshot
  await page.getByRole("button", { name: "Zoom out" }).click();
  await settle(page);
  await sleep(800);
  await shot(page, "08-saved-farm-management.png", { fixed: true });
  // invalid JSON
  await chooseFile(page, BAD_FILE);
  const toast = page.getByText("The file is not valid JSON, so it cannot be read as GeoJSON.");
  await toast.waitFor({ timeout: 4000 });
  t.ok(true, "invalid JSON → error toast");
  t.ok((await page.getByRole("dialog").count()) === 0, "no import dialog for invalid file");
});

/* 14 ─ delete */
await check(14, "Delete field (cancel then confirm) and delete farm", async (t) => {
  const left = page.locator('aside[aria-label="My Land: farms and fields"]');
  await left.getByRole("button", { name: /East meadow/ }).click();
  const det = page.locator('section[aria-label="Field East meadow"]');
  await det.waitFor();
  await det.getByRole("button", { name: "Delete field" }).click();
  let dlg = page.getByRole("dialog");
  await dlg.waitFor();
  t.ok(/Delete “East meadow”\?/.test(await dlg.innerText()), "confirm dialog title");
  await dlg.getByRole("button", { name: "Keep it" }).click();
  await dlg.waitFor({ state: "detached" });
  t.ok(await left.getByRole("button", { name: /East meadow/ }).isVisible(), "Keep it → field kept");
  await det.getByRole("button", { name: "Delete field" }).click();
  dlg = page.getByRole("dialog");
  await dlg.getByRole("button", { name: "Delete field" }).click();
  await dlg.waitFor({ state: "detached" });
  await until(async () => (await left.getByRole("button", { name: /East meadow/ }).count()) === 0, { msg: "field removed" });
  t.ok(true, "field removed after confirm");
  await page.reload({ waitUntil: "domcontentloaded" });
  await waitMapReady(page);
  await left.getByRole("button", { name: /South orchard/ }).waitFor();
  t.ok((await left.getByRole("button", { name: /East meadow/ }).count()) === 0, "still removed after reload");
  // delete farm B (has South orchard)
  await left.getByRole("button", { name: "Delete Test farm B" }).click();
  dlg = page.getByRole("dialog");
  await dlg.waitFor();
  t.ok(/its 1 field/.test(await dlg.innerText()), "farm dialog mentions its 1 field");
  await dlg.getByRole("button", { name: "Delete farm" }).click();
  await dlg.waitFor({ state: "detached" });
  await until(async () => (await left.getByText("Test farm B").count()) === 0, { msg: "farm removed" });
  t.ok((await left.getByRole("button", { name: /South orchard/ }).count()) === 0, "farm's field removed");
  await page.reload({ waitUntil: "domcontentloaded" });
  await waitMapReady(page);
  await left.getByRole("button", { name: /North plot/ }).waitFor();
  t.ok((await left.getByText("Test farm B").count()) === 0 && (await left.getByRole("button", { name: /South orchard/ }).count()) === 0, "farm deletion persisted");
  t.ok(/1 field/.test(await totalRegistered(page)), "total back to 1 field");
});

/* 15 ─ layers */
await check(15, "Layers: Map ↔ Satellite keeps fields visible; boundaries toggle", async (t) => {
  const left = page.locator('aside[aria-label="My Land: farms and fields"]');
  await left.getByRole("button", { name: /North plot/ }).click();
  await settle(page);
  await page.getByRole("button", { name: "Close field panel" }).click();
  await sleep(600);
  const cal = await calibrate(page, await mapRegion(page));
  await pointerOff(page);
  const c = cal.toPx(SITE);
  const clip = { x: c.x - 170, y: c.y - 170, width: 340, height: 340 };
  const FIELD = ["#7fc79a", "#eef7e8"];
  const satCount = await countColour(page, clip, FIELD);
  t.ok(satCount > 300, `satellite: field outline/fill pixels ${satCount}`);
  await shot(page, "15a-layers-satellite.png");
  const styleReqs0 = requestLog.filter((r) => r.url.includes("/styles/liberty")).length;
  await page.getByRole("button", { name: "Map layers" }).click();
  await page.getByRole("button", { name: "Map", exact: true }).click();
  await until(async () => (await page.getByRole("button", { name: "Map", exact: true }).getAttribute("aria-pressed")) === "true", { msg: "Map pressed" });
  await sleep(1500);
  t.ok(requestLog.filter((r) => r.url.includes("/styles/liberty")).length > styleReqs0, "liberty style requested (stubbed)");
  t.ok(/OpenFreeMap/.test(await page.locator(".maplibregl-ctrl-attrib").innerText()), "attribution switches to OpenFreeMap");
  t.ok(/OpenStreetMap data via OpenFreeMap/.test((await stripInfo(page)).text), "info strip credits OpenFreeMap");
  await page.getByRole("button", { name: "Map layers" }).click(); // close popover for the screenshot
  await sleep(400);
  const stdCount = await countColour(page, clip, FIELD);
  t.ok(stdCount > 300, `standard map: field pixels ${stdCount}`);
  await shot(page, "15b-layers-standard-map.png");
  await page.getByRole("button", { name: "Map layers" }).click();
  await page.getByRole("button", { name: "Satellite" }).click();
  await sleep(1200);
  t.ok((await page.getByRole("button", { name: "Satellite" }).getAttribute("aria-pressed")) === "true", "back to Satellite");
  const box = page.getByLabel("Oblast boundaries");
  t.ok(await box.isChecked(), "oblast boundaries on by default");
  await box.uncheck();
  t.ok(!(await box.isChecked()), "boundaries unchecked");
  await box.check();
  t.ok(await box.isChecked(), "boundaries re-checked (layer visibility change not visually asserted at zoom 15)");
  await page.getByRole("button", { name: "Map layers" }).click();
  await sleep(500);
  const back = await countColour(page, clip, FIELD);
  t.ok(back > 300, `satellite again: field pixels ${back}`);
});

/* 16 ─ map controls */
await check(16, "Controls: zoom in/out, reset north, show all of Kyrgyzstan", async (t) => {
  const z0 = (await settle(page)).zoom;
  await page.getByRole("button", { name: "Zoom in" }).click();
  const z1 = (await settle(page)).zoom;
  t.ok(Math.abs(z1 - z0 - 1) < 0.15, `zoom in ${z0} → ${z1}`);
  await page.getByRole("button", { name: "Zoom out" }).click();
  const z2 = (await settle(page)).zoom;
  t.ok(Math.abs(z2 - z0) < 0.15, `zoom out → ${z2}`);
  // rotate with MapLibre keyboard handler (Shift + Arrow) on the focused canvas
  await page.locator("canvas.maplibregl-canvas").focus();
  for (let i = 0; i < 3; i++) await page.keyboard.press("Shift+ArrowRight");
  await sleep(900);
  const b1 = (await settle(page)).bearing;
  t.ok(b1 !== 0, `rotated with Shift+ArrowRight: bearing ${b1}°`);
  await page.getByRole("button", { name: "Reset north" }).click();
  await sleep(800);
  const b2 = (await settle(page)).bearing;
  t.ok(b2 === 0, `reset north → bearing ${b2}°`);
  await page.getByRole("button", { name: "Show all of Kyrgyzstan" }).click();
  await sleep(300);
  const sEarly = await settle(page);
  await sleep(4000);
  const s = await settle(page);
  t.note(`show-all: first settle zoom ${sEarly.zoom}, after +4 s zoom ${s.zoom}`);
  const iv = state.initialView;
  t.ok(iv && Math.abs(s.zoom - iv.zoom) < 0.25 && Math.abs(s.lat - iv.lat) < 0.1 && Math.abs(s.lon - iv.lon) < 0.1, `reset view → centre ${s.lat},${s.lon} zoom ${s.zoom} (initial whole-country view ${iv && iv.lat},${iv && iv.lon} zoom ${iv && iv.zoom})`);
});

/* 16.2 ─ "Show all of Kyrgyzstan" right after a search fly-to */
await check("16.2", "Controls: 'Show all of Kyrgyzstan' after a coordinate search gives the same whole-country view", async (t) => {
  await searchFor(page, "42.80, 74.40");
  await sleep(500);
  await settle(page);
  await page.getByRole("button", { name: "Clear search" }).click();
  await page.getByRole("button", { name: "Show all of Kyrgyzstan" }).click();
  await sleep(6000); // fly animation is ~5 s under SwiftShader
  const s = await settle(page);
  const iv = state.initialView;
  await shot(page, "bug-qa2-show-all-after-search.png");
  t.ok(iv && Math.abs(s.zoom - iv.zoom) < 0.25 && Math.abs(s.lon - iv.lon) < 0.1, `after search → Show all: centre ${s.lat},${s.lon} zoom ${s.zoom}; initial/expected ${iv && iv.lat},${iv && iv.lon} zoom ${iv && iv.zoom}`);
});

/* 18 ─ keyboard / a11y (desktop, current state) */
await check(18, "Keyboard & accessibility spot checks", async (t) => {
  await page.goto(BASE + "/my-land", { waitUntil: "domcontentloaded" });
  await waitMapReady(page);
  await page.locator("body").click({ position: { x: 2, y: 2 } }).catch(() => {});
  const seen = [];
  for (let i = 0; i < 45; i++) {
    await page.keyboard.press("Tab");
    const d = await page.evaluate(() => {
      const el = document.activeElement;
      if (!el) return "";
      return `${el.tagName}|${el.getAttribute("aria-label") || ""}|${(el.textContent || "").trim().slice(0, 30)}|${el.id}`;
    });
    seen.push(d);
  }
  const searchIdx = seen.findIndex((s) => s.startsWith("INPUT|") && /-q$/.test(s.split("|")[3]));
  const addIdx = seen.findIndex((s) => s.startsWith("BUTTON|") && s.includes("Add field"));
  t.ok(searchIdx >= 0, `Tab reaches search at step ${searchIdx + 1}`);
  t.ok(addIdx >= 0, `Tab reaches Add field at step ${addIdx + 1}`);
  notes.tabOrder = seen;
  // confirm dialog focus + Escape
  const left = page.locator('aside[aria-label="My Land: farms and fields"]');
  await left.getByRole("button", { name: "Delete Test farm A" }).click();
  const dlg = page.getByRole("dialog");
  await dlg.waitFor();
  const inDlg = await page.evaluate(() => !!document.activeElement?.closest('[role="dialog"]'));
  const focusName = await page.evaluate(() => document.activeElement?.getAttribute("aria-label") || document.activeElement?.textContent?.trim());
  t.ok(inDlg, `confirm dialog: initial focus inside (${focusName})`);
  t.ok((await dlg.getAttribute("aria-modal")) === "true" && !!(await dlg.getAttribute("aria-labelledby")), "dialog aria-modal + labelledby");
  // does Tab stay inside? (a full trap is not required by the brief; recorded as evidence)
  for (let i = 0; i < 4; i++) await page.keyboard.press("Tab");
  const stillIn = await page.evaluate(() => !!document.activeElement?.closest('[role="dialog"]'));
  notes.dialogTabTrap = stillIn;
  t.note(`after 4×Tab focus inside dialog: ${stillIn}`);
  await page.keyboard.press("Escape");
  await dlg.waitFor({ state: "detached", timeout: 3000 });
  t.ok(true, "Escape closes confirm dialog");
  t.ok(await left.getByText("Test farm A").isVisible(), "farm not deleted by Escape");
  // import dialog + Escape
  await chooseFile(page, IMPORT_FILE);
  await page.getByRole("dialog").waitFor();
  t.ok(await page.evaluate(() => !!document.activeElement?.closest('[role="dialog"]')), "import dialog: initial focus inside");
  await page.keyboard.press("Escape");
  await page.getByRole("dialog").waitFor({ state: "detached", timeout: 3000 });
  t.ok(true, "Escape closes import dialog");
  // unnamed buttons (with a field selected + layers open to cover more UI)
  await left.getByRole("button", { name: /North plot/ }).click();
  await page.getByRole("button", { name: "Map layers" }).click();
  const unnamed = await page.evaluate(() => {
    const out = [];
    for (const b of document.querySelectorAll('button, [role="button"], a[href]')) {
      const r = b.getBoundingClientRect();
      if (!r.width || !r.height) continue;
      let name = b.getAttribute("aria-label") || "";
      const lb = b.getAttribute("aria-labelledby");
      if (!name && lb) name = lb.split(/\s+/).map((id) => document.getElementById(id)?.textContent || "").join(" ");
      if (!name) name = (b.innerText || b.textContent || "").trim();
      if (!name) name = b.getAttribute("title") || "";
      if (!name.trim()) out.push(b.outerHTML.slice(0, 160));
    }
    return out;
  });
  t.ok(unnamed.length === 0, `unnamed buttons/links on /my-land: ${unnamed.length}${unnamed.length ? " " + unnamed.join(" || ") : ""}`);
  await page.getByRole("button", { name: "Map layers" }).click();
  // empty state screenshot: delete the remaining farm
  await left.getByRole("button", { name: "Delete Test farm A" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete farm" }).click();
  await page.getByRole("dialog").waitFor({ state: "detached" });
  await left.getByText("No fields yet.").waitFor();
  await settle(page);
  await sleep(600);
  await shot(page, "10-empty-state.png");
});
land.stop();

/* 17 ─ mobile */
await check(17, "Mobile (iPhone 13): sheet, tap drawing, registration, overflow, menu", async (t) => {
  const mctx = await browser.newContext({ ...devices["iPhone 13"], acceptDownloads: true });
  await installStubs(mctx);
  const mp = await mctx.newPage();
  const tr = track(mp, "/my-land (iPhone 13)");
  await mp.goto(BASE + "/my-land", { waitUntil: "domcontentloaded" });
  await waitMapReady(mp, { mobile: true });
  const sheet = mp.getByRole("region", { name: "My Land panel" });
  t.ok(await sheet.isVisible(), "bottom sheet visible");
  t.ok(/My Land/.test(await sheet.innerText()) && /0 fields/.test(await sheet.innerText()), `sheet summary: ${(await sheet.innerText()).replace(/\s+/g, " ").slice(0, 60)}`);
  t.ok(await sheet.getByRole("button", { name: "Add field" }).isVisible(), "Add field in sheet summary");
  const overflow0 = await mp.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  t.ok(overflow0 <= 0, `no horizontal overflow (initial): ${overflow0}px`);
  await shot(mp, "09-mobile.png", { fixed: true });
  // go to the test site via coordinate search in the expanded sheet
  await sheet.getByRole("button", { name: "Expand panel" }).tap();
  const q = mp.getByLabel("Search a place or coordinates in Kyrgyzstan");
  await q.fill("42.80, 74.40");
  await q.press("Enter");
  await sleep(2500);
  const cen = parseLL(await strip(mp).innerText());
  t.ok(cen && Math.abs(cen.lat - 42.8) < 0.001 && Math.abs(cen.lon - 74.4) < 0.001, `mobile coordinate search centre ${cen && cen.lat},${cen && cen.lon}`);
  await sheet.getByRole("button", { name: "Add field" }).tap();
  const tb = mp.getByRole("toolbar", { name: "Drawing tools" });
  await tb.waitFor();
  t.ok(true, "drawing toolbar (bottom) visible on mobile");
  // Map region on phone: canvas minus top controls / bottom toolbar
  const cv = await mp.locator("canvas.maplibregl-canvas").boundingBox();
  // Mobile calibration: no hover on touch; derive from the centre + zoom 15 (flyTo target) and padding
  // MapLibre: m/px = C·cos φ / (512·2^z). Padding (top 64, bottom 160, left/right 12) shifts the centre.
  const z = 15;
  const cx = cv.x + 12 + (cv.width - 24) / 2;
  const cy = cv.y + 64 + (cv.height - 64 - 160) / 2;
  const worldPx = 512 * 2 ** z;
  const merc = ([lon, lat]) => [((lon + 180) / 360) * worldPx, ((1 - Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360)) / Math.PI) / 2) * worldPx];
  const c0 = merc([cen.lon, cen.lat]);
  const toPx = (ll) => {
    const m = merc(ll);
    return { x: cx + (m[0] - c0[0]), y: cy + (m[1] - c0[1]) };
  };
  const quad = ringAround([74.4, 42.8], 150, 4, 45).map(toPx);
  t.note(`mobile canvas ${Math.round(cv.width)}x${Math.round(cv.height)}, quad px ${quad.map((p) => `${p.x.toFixed(0)},${p.y.toFixed(0)}`).join(" ")}`);
  for (const p of quad) {
    await mp.touchscreen.tap(p.x, p.y);
    await sleep(450);
  }
  const tbText = (await tb.innerText()).replace(/\s+/g, " ");
  t.ok(await tb.getByRole("button", { name: "Finish" }).isEnabled(), `Finish enabled after 4 taps (toolbar '${tbText}')`);
  await shot(mp, "09b-mobile-drawing.png", { fixed: true });
  await mp.touchscreen.tap(quad[0].x, quad[0].y); // close on first vertex
  let reg = mp.locator('section[aria-label="Register field"]');
  await reg.waitFor({ timeout: 3000 }).catch(() => undefined);
  if (!(await reg.count())) {
    t.note("tapping first vertex did not close the ring; used Finish");
    await tb.getByRole("button", { name: "Finish" }).tap();
  }
  await reg.waitFor({ timeout: 5000 });
  t.ok(await sheet.locator('section[aria-label="Register field"]').isVisible(), "registration form shown in the sheet");
  const verts = +(await ddValue(reg, "Vertices"));
  t.ok(verts === 4, `mobile field vertices ${verts}`);
  await reg.getByLabel("New farm name").fill("Phone farm");
  await reg.getByLabel("Field name").fill("Tap field");
  // Crop has no default (no value is assumed for the farmer); the form requires a choice.
  await reg.getByLabel("Crop").selectOption("barley");
  await shot(mp, "09c-mobile-register.png", { fixed: true });
  const saveBtn = reg.getByRole("button", { name: "Save field" });
  await saveBtn.scrollIntoViewIfNeeded();
  await sleep(500);
  const sb = await saveBtn.boundingBox();
  const hit = await mp.evaluate(({ x, y }) => { const e = document.elementFromPoint(x, y); return e ? e.outerHTML.slice(0, 120) : null; }, { x: sb.x + sb.width / 2, y: sb.y + sb.height / 2 });
  t.note(`Save button box ${JSON.stringify(sb)} element at centre: ${hit}`);
  await saveBtn.tap();
  await mp.getByText("Saved “Tap field” on this device").waitFor({ timeout: 8000 });
  t.ok(true, "save toast shown");
  await sleep(800);
  const sumText = (await sheet.innerText()).replace(/\s+/g, " ").trim();
  if (!(await mp.locator('section[aria-label="Field Tap field"]').count())) {
    notes.mobileSheetCollapsedAfterSave = sumText;
    t.note(`after save the sheet is collapsed to '${sumText.slice(0, 40)}'; expanding it`);
    await sheet.getByRole("button", { name: "Expand panel" }).tap();
  }
  await mp.locator('section[aria-label="Field Tap field"]').waitFor({ timeout: 8000 });
  t.ok(/4 vertices|Vertices/.test(await mp.locator('section[aria-label="Field Tap field"]').innerText()), "field saved; details in sheet");
  const overflow1 = await mp.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  t.ok(overflow1 <= 0, `no horizontal overflow (after save): ${overflow1}px`);
  // collapse sheet and check the saved polygon is drawn
  await sheet.getByRole("button", { name: "Collapse panel" }).tap();
  await sleep(1200);
  const box = { x: quad[3].x - 10, y: quad[0].y - 10, width: quad[1].x - quad[3].x + 20, height: quad[2].y - quad[0].y + 20 };
  const clip = { x: Math.max(0, Math.min(...quad.map((p) => p.x)) - 10), y: Math.max(0, Math.min(...quad.map((p) => p.y)) - 10) };
  clip.width = Math.min(cv.width - clip.x, Math.max(...quad.map((p) => p.x)) - clip.x + 10);
  clip.height = Math.max(...quad.map((p) => p.y)) - clip.y + 10;
  void box;
  const px = await countColour(mp, clip, ["#a3c98b", "#eef7e8"]);
  t.ok(px > 200, `saved field visible on map (field pixels ${px})`);
  await shot(mp, "09d-mobile-saved.png", { fixed: true });
  // nav menu
  await mp.getByRole("button", { name: "Menu" }).tap();
  const items = (await mp.locator('nav[aria-label="Main mobile"] a').allInnerTexts()).map((s) => s.trim());
  t.ok(items.includes("My Land"), `mobile menu: ${items.join(" | ")}`);
  tr.stop();
  t.ok(tr.pageErrors().length === 0, `mobile page errors: ${tr.pageErrors().length}`);
  await mctx.close();
});

/* 19 ─ performance */
await check(19, "Performance sanity: map-ready time, JS transferred", async (t) => {
  const measure = async (url, ready) => {
    const pctx = await browser.newContext(DESKTOP);
    await installStubs(pctx);
    const pp = await pctx.newPage();
    const scripts = new Map();
    pp.on("requestfinished", async (req) => {
      if (req.resourceType() !== "script" && !/\.js(\?|$)/.test(req.url())) return;
      try {
        const sizes = await req.sizes();
        const res = await req.response();
        const body = res ? await res.body().catch(() => null) : null;
        scripts.set(req.url(), { enc: sizes.responseBodySize, dec: body ? body.length : 0 });
      } catch {
        /* ignore */
      }
    });
    const t0 = Date.now();
    await pp.goto(BASE + url, { waitUntil: "commit" });
    let readyMs = null;
    if (ready) {
      await ready(pp);
      readyMs = Date.now() - t0;
    }
    await pp.waitForLoadState("networkidle", { timeout: 20000 }).catch(() => {});
    await sleep(500);
    const enc = [...scripts.values()].reduce((s, v) => s + v.enc, 0);
    const dec = [...scripts.values()].reduce((s, v) => s + v.dec, 0);
    await pctx.close();
    return { readyMs, n: scripts.size, enc, dec };
  };
  const ml = await measure("/my-land", (p) => waitMapReady(p));
  const home = await measure("/", null);
  perf.myLand = ml;
  perf.home = home;
  const kb = (b) => `${(b / 1024).toFixed(0)} KB`;
  t.ok(ml.readyMs != null && ml.readyMs < 15000, `/my-land map ready in ${ml.readyMs} ms (${useWebKit ? "WebKit" : "Chromium"}, local server)`);
  t.note(`/my-land JS: ${ml.n} scripts, ${kb(ml.enc)} transferred (${kb(ml.dec)} decoded)`);
  t.note(`/ JS: ${home.n} scripts, ${kb(home.enc)} transferred (${kb(home.dec)} decoded)`);
});

/* 21–28 ─ open My Land issues and two data losses. Each uses its own context, so they run alone: ONLY=21,…,28 */
async function fresh(options = {}, { prefs } = {}) {
  const context = await browser.newContext({ ...DESKTOP, deviceScaleFactor: 1, ...options });
  await installStubs(context);
  if (prefs) await context.addInitScript((p) => localStorage.setItem("kg.prefs", p), JSON.stringify(prefs));
  const open = async () => {
    const p = await context.newPage();
    p.setDefaultTimeout(15000);
    await p.goto(BASE + "/my-land", { waitUntil: "domcontentloaded" });
    await waitMapReady(p, { mobile: (options.viewport?.width ?? 1440) < 1024 });
    return p;
  };
  return { context, open, page: await open() };
}

const leftPanel = (p) => p.locator('aside[aria-label="My Land: farms and fields"]');

async function importTwo(p) {
  await chooseFile(p, IMPORT_FILE);
  await p.getByRole("dialog").getByRole("button", { name: /^Import 2/ }).click();
  await p.getByRole("dialog").waitFor({ state: "detached" });
  await leftPanel(p).getByRole("button", { name: /South orchard/ }).waitFor();
}

await check(21, "K-07: the focused map is outlined and a field can be drawn with the keyboard alone", async (t) => {
  const { context, page: p } = await fresh();
  await p.getByRole("button", { name: "Add field" }).focus();
  await p.keyboard.press("Enter");
  const tb = p.getByRole("toolbar", { name: "Drawing tools" });
  await tb.waitFor();
  const outline = await p.evaluate(() => {
    const el = document.activeElement;
    const s = getComputedStyle(el);
    return { canvas: el.classList.contains("maplibregl-canvas"), style: s.outlineStyle, width: parseFloat(s.outlineWidth) };
  });
  t.ok(outline.canvas, "keyboard start puts focus on the map");
  t.ok(outline.style !== "none" && outline.width >= 2, `focused map outline: ${outline.width}px ${outline.style}`);
  t.ok(await p.locator("[data-crosshair]").isVisible(), "a mark shows where the corner will go");
  await sleep(400);
  const move = async (key, n) => { for (let i = 0; i < n; i++) await p.keyboard.press(key); await sleep(150); };
  await p.keyboard.press("Space");
  await move("ArrowRight", 8);
  await p.keyboard.press("Space");
  await move("ArrowDown", 6);
  await p.keyboard.press("Space");
  const panel = p.locator('section[aria-label="Drawing a field"]');
  await until(async () => (await ddValue(panel, "Vertices")) === "3", { timeout: 4000, msg: "three corners" });
  t.ok(true, "three corners placed with Space and arrow keys");
  // the button does the same thing as Space, for people who tab to the toolbar
  await p.locator("canvas.maplibregl-canvas").focus();
  await move("ArrowLeft", 8);
  await tb.getByRole("button", { name: "Add corner at the crosshair" }).focus();
  await p.keyboard.press("Enter");
  await until(async () => (await ddValue(panel, "Vertices")) === "4", { timeout: 4000, msg: "fourth corner" });
  await p.locator("canvas.maplibregl-canvas").focus();
  await p.keyboard.press("Enter");
  const reg = p.locator('section[aria-label="Register field"]');
  await reg.waitFor({ timeout: 5000 });
  const n = await ddValue(reg, "Vertices");
  t.ok(n === "4", `Enter finished a field with ${n} corners`);
  await context.close();
});

/** WCAG contrast of an element's text on the palest the land panels can be: 92 % panel over a white map. */
async function contrastOf(locator, over) {
  const rgb = await locator.evaluate((el) => getComputedStyle(el).color.match(/[\d.]+/g).slice(0, 3).map(Number));
  const lum = (c) => c.map((v) => v / 255).map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)).reduce((s, v, i) => s + v * [0.2126, 0.7152, 0.0722][i], 0);
  const [a, b] = [lum(rgb), lum(over)].sort((x, y) => y - x);
  return (a + 0.05) / (b + 0.05);
}
const PALEST_PANEL = [18, 26, 34].map((v) => Math.round(v * 0.92 + 255 * 0.08));
const STRIP = [6, 9, 13];

await check(22, "K-08: faint text on the land panels has at least 4.5:1 contrast", async (t) => {
  const { context, page: p } = await fresh();
  await importTwo(p);
  const measure = async (name, locator, over = PALEST_PANEL) => {
    const c = await contrastOf(locator, over);
    t.ok(c >= 4.5, `${name} ${c.toFixed(2)}:1`);
  };
  await measure("privacy notice", leftPanel(p).getByText("Field boundaries and details are saved only", { exact: false }));
  await measure("info strip", p.locator('span[aria-live="off"]').first().locator("xpath=.."), STRIP);
  await leftPanel(p).getByRole("button", { name: /South orchard/ }).click();
  // the selected row is tinted, which makes the surface paler still
  const TINTED = PALEST_PANEL.map((v, i) => Math.round(v * 0.91 + [163, 201, 139][i] * 0.09));
  await measure("selected row detail", leftPanel(p).getByRole("button", { name: /South orchard/ }).locator("span span").nth(1), TINTED);
  await measure("farm summary", leftPanel(p).locator("li span.t-num").first(), PALEST_PANEL.map((v) => Math.round(v * 0.98 + 255 * 0.02)));
  await measure("field detail term", p.locator('dt:text-is("Land type")').first());
  await context.close();
});

/** Zoom levels the info strip passes through after `act`. An animated camera shows many. */
async function zoomSteps(p, act) {
  await settle(p);
  await p.evaluate(() => {
    const row = document.querySelector('span[aria-live="off"]').parentElement;
    window.__zooms = [];
    window.__mo = new MutationObserver(() => {
      const z = row.textContent.match(/Zoom ([\d.]+)/)?.[1];
      if (z && window.__zooms.at(-1) !== z) window.__zooms.push(z);
    });
    window.__mo.observe(row, { subtree: true, childList: true, characterData: true });
  });
  await act();
  await sleep(2500);
  return p.evaluate(() => (window.__mo.disconnect(), window.__zooms));
}

await check(23, "K-05: the map camera jumps instead of flying when motion is reduced", async (t) => {
  const cases = [
    ["full motion (control)", { reducedMotion: "no-preference" }, undefined, false],
    ["system setting", { reducedMotion: "reduce" }, undefined, true],
    ["site setting", { reducedMotion: "no-preference" }, { quality: "auto", reducedMotion: true }, true],
  ];
  for (const [name, options, prefs, reduced] of cases) {
    const { context, page: p } = await fresh(options, { prefs });
    const actions = [
      ["search", () => searchFor(p, "42.8, 74.4")],
      ["zoom button", () => p.getByRole("button", { name: "Zoom in" }).click()],
      ["show all", () => p.getByRole("button", { name: "Show all of Kyrgyzstan" }).click()],
    ];
    for (const [what, act] of actions) {
      // a button zoom lasts 300 ms, a frame or two on software WebGL: with full motion only the long flights prove animation
      const steps = await zoomSteps(p, act);
      t.ok(reduced ? steps.length === 1 : what === "zoom button" || steps.length > 2, `${name}, ${what}: ${steps.length} zoom value(s)`);
    }
    await context.close();
  }
});

await check(24, "K-09: a refused point says why", async (t) => {
  const { context, page: p } = await fresh();
  await p.getByRole("button", { name: "Add field" }).click();
  await p.getByRole("toolbar", { name: "Drawing tools" }).waitFor();
  await sleep(500);
  const cal = await calibrate(p, await mapRegion(p));
  const c = (await mapRegion(p));
  const [x, y] = [(c.x0 + c.x1) / 2, (c.y0 + c.y1) / 2];
  void cal;
  const msg = p.getByText("That point was not added", { exact: false });
  for (const [dx, dy] of [[-100, -80], [100, 80], [100, -80]]) {
    await p.mouse.click(x + dx, y + dy);
    await sleep(350);
  }
  t.ok((await msg.count()) === 0, "no message for accepted points");
  await p.mouse.click(x - 100, y + 80); // the edge to here would cross the first edge
  await msg.first().waitFor({ timeout: 3000 }).catch(() => {});
  t.ok((await msg.count()) > 0, "message shown for the refused point");
  await p.mouse.move(x + 100, y - 80); // back onto the last corner: the count includes the point under the pointer
  await sleep(350);
  const n = await ddValue(p.locator('section[aria-label="Drawing a field"]'), "Vertices");
  t.ok(n === "3", `still ${n} points`);
  await context.close();
});

await check(25, "K-21: a second tab follows changes made in the first", async (t) => {
  const { context, open, page: a } = await fresh();
  const b = await open();
  await importTwo(a);
  const inB = leftPanel(b).getByRole("button", { name: /South orchard/ });
  await inB.waitFor({ timeout: 5000 }).catch(() => {});
  t.ok((await inB.count()) === 1, "imported field appears in the other tab");
  if ((await inB.count()) === 1) {
    await inB.click();
    await b.getByRole("button", { name: "Edit boundary" }).click();
    await b.getByRole("toolbar", { name: "Boundary editing tools" }).waitFor();
    await leftPanel(a).getByRole("button", { name: /South orchard/ }).click();
    await a.getByRole("button", { name: "Delete field" }).click();
    await a.getByRole("dialog").getByRole("button", { name: "Delete field" }).click();
    await inB.waitFor({ state: "detached", timeout: 5000 }).catch(() => {});
    t.ok((await inB.count()) === 0, "deleted field leaves the other tab");
    await sleep(2000);
    t.ok((await b.getByRole("toolbar", { name: "Boundary editing tools" }).count()) === 0, "its boundary editing ends");
    t.ok((await b.getByText("was deleted in another tab", { exact: false }).count()) > 0, "and the tab says why");
    t.ok(await leftPanel(b).getByRole("button", { name: /East meadow/ }).isEnabled(), "the other field can be opened");
  }
  await context.close();
});

await check(26, "K-22: unsaved edits survive clicking another field", async (t) => {
  const { context, page: p } = await fresh();
  await importTwo(p);
  await leftPanel(p).getByRole("button", { name: /South orchard/ }).click();
  await settle(p);
  await p.getByRole("button", { name: "Edit details" }).click();
  const form = p.locator('section[aria-label="Edit field details"]');
  await form.getByLabel("Field name").fill("Typed but not saved");
  const row = leftPanel(p).getByRole("button", { name: /East meadow/ });
  t.ok(await row.isDisabled(), "other fields are locked in the list while editing");
  // click the middle of the other field on the map
  await p.getByRole("button", { name: "Show all of Kyrgyzstan" }).click();
  await settle(p);
  await searchFor(p, "42.796, 74.43");
  await settle(p);
  const region = await mapRegion(p);
  const cal = await calibrate(p, { ...region, x1: region.x1 - 150 });
  const at = cal.toPx([74.43, 42.796]);
  await p.mouse.click(at.x, at.y);
  await sleep(800);
  const value = (await form.count()) ? await form.getByLabel("Field name").inputValue() : null;
  t.ok(value === "Typed but not saved", `after a map click the form holds: ${value}`);
  t.ok((await p.getByText("Save or cancel your changes first", { exact: false }).count()) > 0, "the refused click is explained");
  if (await form.count()) await form.getByRole("button", { name: "Cancel" }).click();
  t.ok(await row.isEnabled(), "cancelling unlocks the list");
  await context.close();

  // on a phone, closing and opening the bottom sheet must not empty the form either
  const phone = await fresh({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 1 }).catch(() => null);
  if (!t.ok(!!phone, "phone page opened")) return;
  const q = phone.page;
  await chooseFile(q, IMPORT_FILE);
  await q.getByRole("dialog").getByRole("button", { name: /^Import 2/ }).click();
  await q.getByRole("dialog").waitFor({ state: "detached" });
  await sleep(1000);
  const sheet = q.getByRole("region", { name: "My Land panel" });
  await sheet.getByRole("button", { name: /Expand|Collapse/ }).first().click();
  await sheet.getByRole("button", { name: /South orchard/ }).click();
  await sheet.getByRole("button", { name: "Edit details" }).click();
  await sheet.getByLabel("Field name").fill("Typed on a phone");
  await sleep(600);
  await sheet.getByRole("button", { name: "Collapse panel" }).click();
  await sleep(600);
  await sheet.getByRole("button", { name: "Expand panel" }).click();
  await sleep(600);
  const kept = await sheet.getByLabel("Field name").inputValue();
  t.ok(kept === "Typed on a phone", `after closing and opening the sheet the form holds: ${kept}`);
  await phone.context.close();
});

/** Open the analysis panel of the first imported field. */
async function openAnalysis(p) {
  await leftPanel(p).getByRole("button", { name: /South orchard/ }).click();
  await p.getByRole("button", { name: "Analyze field" }).click();
  const dlg = p.getByRole("dialog", { name: /South orchard/ });
  await dlg.waitFor();
  await dlg.getByText("No analysis to show", { exact: false }).or(dlg.getByText("Analysed", { exact: false })).or(dlg.getByText("out of date", { exact: false })).first().waitFor({ timeout: 5000 }).catch(() => {});
  return dlg;
}
const closeAnalysis = async (p) => {
  await p.getByRole("button", { name: "Close analysis" }).click();
  await p.getByRole("button", { name: "Analyze field" }).waitFor();
};

await check(27, "A watering typed in the analysis panel is still there after closing it and after a reload", async (t) => {
  const { context, page: p } = await fresh();
  await importTwo(p);
  let dlg = await openAnalysis(p);
  await dlg.getByRole("button", { name: "+ Add a watering" }).click();
  await dlg.getByLabel("Watering date 1").fill("2026-04-20");
  await dlg.getByLabel("Net depth in mm", { exact: true }).first().fill("42");
  await closeAnalysis(p);
  dlg = await openAnalysis(p);
  t.ok((await dlg.getByLabel("Watering date 1").count()) === 1, "watering row still there after closing");
  await p.reload();
  await waitMapReady(p);
  dlg = await openAnalysis(p);
  const row = dlg.getByLabel("Watering date 1");
  t.ok((await row.count()) === 1 && (await row.inputValue()) === "2026-04-20", "date kept after a reload");
  t.ok((await row.count()) === 1 && (await dlg.getByLabel("Net depth in mm", { exact: true }).first().inputValue()) === "42", "depth kept after a reload");
  await context.close();
});

await check(28, "An analysis run with no connection does not replace the last saved result", async (t) => {
  const { context, page: p } = await fresh();
  await importTwo(p);
  let dlg = await openAnalysis(p);
  const run = async (button) => {
    await dlg.getByRole("button", { name: button, exact: true }).click();
    const consent = p.getByRole("alertdialog");
    await consent.getByRole("checkbox").check();
    await consent.getByRole("button").last().click();
    await dlg.getByRole("button", { name: "Analyze again", exact: true }).and(dlg.locator(":enabled")).waitFor({ timeout: 60000 });
  };
  await run("Analyze field");
  const stored = () => p.evaluate(() => new Promise((resolve, reject) => {
    const open = indexedDB.open("dala-analysis");
    open.onsuccess = () => {
      const all = open.result.transaction("byField").objectStore("byField").getAll();
      all.onsuccess = () => { open.result.close(); resolve(all.result[0]?.result ?? null); };
      all.onerror = () => reject(all.error);
    };
    open.onerror = () => reject(open.error);
  }));
  await until(async () => !!(await stored()), { msg: "first result stored" });
  const before = await stored();
  const ok = (r) => ["observations", "history", "weather", "soil", "balance"].filter((n) => r[n].status === "ok");
  t.ok(ok(before).length > 0, `first run stored: ${ok(before).join(", ")}`);
  await context.route("**/api/v1/fields/analysis/**", (route) => route.abort("internetdisconnected"));
  await run("Analyze again");
  await sleep(500);
  const after = await stored();
  t.ok(after.createdAt === before.createdAt, `stored result is still the good one (${ok(after).length} sections ok)`);
  t.ok((await dlg.getByText("has not been replaced", { exact: false }).count()) === 1, "the panel says the saved result was kept");
  await closeAnalysis(p);
  dlg = await openAnalysis(p);
  t.ok((await dlg.getByText("The analysis service could not be reached", { exact: false }).count()) === 0, "no error sections after reopening");
  await context.close();
});

await check(29, "Typing in one tab does not undo what another tab saved for the same field", async (t) => {
  const { context, open, page: a } = await fresh();
  await importTwo(a);
  const b = await open();
  const da = await openAnalysis(a);
  const db = await openAnalysis(b);
  await db.getByRole("button", { name: "+ Add a watering" }).click();
  await db.getByLabel("Net depth in mm", { exact: true }).first().fill("44");
  await sleep(800);
  await da.getByLabel("Data saver").or(da.getByRole("checkbox").first()).first().check();
  await sleep(800);
  await a.reload();
  await waitMapReady(a);
  const again = await openAnalysis(a);
  const depth = again.getByLabel("Net depth in mm", { exact: true });
  t.ok((await depth.count()) === 1 && (await depth.first().inputValue()) === "44", "the other tab's watering is still saved");
  await context.close();
});

await check(30, "A field renamed in another tab during a run does not leave the panel stuck", async (t) => {
  const { context, open, page: a } = await fresh();
  await importTwo(a);
  const dlg = await openAnalysis(a);
  let release;
  const held = new Promise((r) => (release = r));
  await context.route("**/api/v1/fields/analysis/**", async (route) => { await held; await route.abort().catch(() => {}); });
  await dlg.getByRole("button", { name: "Analyze field", exact: true }).click();
  const consent = a.getByRole("alertdialog");
  await consent.getByRole("checkbox").check();
  await consent.getByRole("button").last().click();
  const b = await open();
  await leftPanel(b).getByRole("button", { name: /South orchard/ }).click();
  await b.getByRole("button", { name: "Edit details" }).click();
  await b.getByLabel("Field name").fill("South orchard renamed");
  await b.getByRole("button", { name: "Save changes" }).click();
  await sleep(1500);
  const button = a.getByRole("dialog").getByRole("button", { name: /^Analyze/ }).first();
  t.ok(await button.isEnabled(), "Analyze can be pressed again");
  t.ok((await a.getByText("changed while it was being analyzed", { exact: false }).count()) === 1, "and the panel says why the run stopped");
  release();
  await context.close();
});

await check(31, "On a phone, adjusting a new boundary keeps the typed name", async (t) => {
  const { context, page: p } = await fresh({ viewport: { width: 390, height: 844 } });
  await p.getByRole("button", { name: "Add field" }).first().click();
  await p.getByRole("toolbar", { name: "Drawing tools" }).waitFor();
  await sleep(800);
  for (const [x, y] of [[120, 300], [260, 300], [200, 440]]) {
    await p.mouse.click(x, y);
    await sleep(400);
  }
  await p.getByRole("button", { name: "Finish" }).click();
  const sheet = p.getByRole("region", { name: "My Land panel" });
  await sheet.getByLabel("Field name").fill("Typed before adjusting");
  await sheet.getByRole("button", { name: "Adjust boundary" }).click();
  await p.getByRole("toolbar", { name: "Boundary editing tools" }).getByRole("button", { name: "Done" }).click();
  await sleep(800);
  if (!(await sheet.getByLabel("Field name").isVisible())) await sheet.getByRole("button", { name: "Expand panel" }).click();
  const kept = await sheet.getByLabel("Field name").inputValue();
  t.ok(kept === "Typed before adjusting", `the form holds: ${kept}`);
  await context.close();
});

/* Separate-context pre-check of 5af034a: findings F1 to F7. */
/** Keeps the store of saved analyses busy, so that every other read and write waits, until releaseStore. */
const holdStore = (p) => p.evaluate(() => new Promise((ready, fail) => {
  const open = indexedDB.open("dala-analysis", 1);
  open.onupgradeneeded = () => open.result.createObjectStore("byField", { keyPath: "fieldId" });
  open.onerror = () => fail(open.error);
  open.onsuccess = () => {
    const tx = open.result.transaction("byField", "readwrite");
    window.__release = false;
    tx.oncomplete = () => open.result.close();
    const spin = () => { if (!window.__release) tx.objectStore("byField").count().onsuccess = spin; };
    spin();
    ready();
  };
}));
const releaseStore = (p) => p.evaluate(() => { window.__release = true; });
const storedRecord = (p) => p.evaluate(() => new Promise((resolve, reject) => {
  const open = indexedDB.open("dala-analysis");
  open.onsuccess = () => {
    const all = open.result.transaction("byField").objectStore("byField").getAll();
    all.onsuccess = () => { open.result.close(); resolve(all.result[0] ?? null); };
    all.onerror = () => reject(all.error);
  };
  open.onerror = () => reject(open.error);
}));
const addWatering = async (dlg, mm) => {
  await dlg.getByRole("button", { name: "+ Add a watering" }).click();
  await dlg.getByLabel("Net depth in mm", { exact: true }).last().fill(mm);
};
const depths = async (p) => ((await storedRecord(p))?.inputs?.irrigationLog ?? []).map((e) => e.netMm).join(",");
const startRun = async (p, dlg, button = "Analyze field") => {
  await dlg.getByRole("button", { name: button, exact: true }).click();
  const consent = p.getByRole("alertdialog");
  await consent.getByRole("checkbox").check();
  await consent.getByRole("button").last().click();
};

await check(32, "A watering saved after a slow read reaches the other open tab", async (t) => {
  const { context, open, page: a } = await fresh();
  await importTwo(a);
  const b = await open();
  const db = await openAnalysis(b);
  await sleep(500);
  await holdStore(a);
  const da = await openAnalysis(a);
  await da.getByText("could not be read", { exact: false }).waitFor({ timeout: 15000 });
  await addWatering(da, "44");
  await releaseStore(a);
  await sleep(1500);
  await addWatering(db, "10");
  await sleep(1000);
  t.ok((await depths(a)) === "44,10", `stored waterings: ${await depths(a)}`);
  await context.close();
});

await check(33, "Clearing in one tab stops a run in another from storing the field again", async (t) => {
  const { context, open, page: a } = await fresh();
  await importTwo(a);
  const da = await openAnalysis(a);
  await addWatering(da, "44");
  await startRun(a, da);
  await da.getByRole("button", { name: "Analyze again", exact: true }).and(da.locator(":enabled")).waitFor({ timeout: 60000 });
  let release;
  const held = new Promise((r) => (release = r));
  await context.route("**/api/v1/fields/analysis/**", async (route) => { await held; await route.abort().catch(() => {}); });
  const b = await open();
  const db = await openAnalysis(b);
  await startRun(a, da, "Analyze again");
  await db.getByRole("button", { name: /Clear stored analysis/ }).click();
  await sleep(1000);
  release();
  await sleep(2000);
  t.ok((await storedRecord(a)) === null, "nothing is stored again");
  t.ok((await da.getByLabel("Net depth in mm", { exact: true }).count()) === 0, "the cleared watering is gone from the first tab");
  t.ok(await da.getByRole("button", { name: /^Analyze/ }).first().isEnabled(), "Analyze can be pressed again");
  await context.close();
});

await check(34, "A failed save stays reported until the value is stored, and is retried", async (t) => {
  const { context, page: p } = await fresh();
  await importTwo(p);
  const dlg = await openAnalysis(p);
  await dlg.getByRole("checkbox").first().check();
  await sleep(500);
  await p.evaluate(() => {
    const put = IDBObjectStore.prototype.put;
    window.__failPut = false;
    IDBObjectStore.prototype.put = function (...args) {
      if (window.__failPut) throw new DOMException("full (test)", "QuotaExceededError");
      return put.apply(this, args);
    };
  });
  await p.evaluate(() => { window.__failPut = true; });
  await addWatering(dlg, "44");
  await dlg.getByText("could not be saved", { exact: false }).waitFor({ timeout: 5000 });
  await p.evaluate(() => { window.__failPut = false; });
  await dlg.getByRole("checkbox").first().uncheck();
  await sleep(1000);
  t.ok((await depths(p)) === "44", `the earlier watering is saved with the next change: ${await depths(p)}`);
  t.ok((await dlg.getByText("could not be saved", { exact: false }).count()) === 0, "and the warning goes once it is");
  await context.close();
});

await check(35, "Clearing removes what is shown, here and in other tabs; an unread record offers no blind clear", async (t) => {
  const { context, open, page: a } = await fresh();
  await importTwo(a);
  let da = await openAnalysis(a);
  await addWatering(da, "44");
  await startRun(a, da);
  await da.getByRole("button", { name: "Analyze again", exact: true }).and(da.locator(":enabled")).waitFor({ timeout: 60000 });
  await context.route("**/api/v1/fields/analysis/**", (route) => route.abort("internetdisconnected"));
  await startRun(a, da, "Analyze again");
  await da.getByText("has not been replaced", { exact: false }).waitFor({ timeout: 60000 });
  const b = await open();
  const db = await openAnalysis(b);
  await db.getByRole("button", { name: /Clear stored analysis/ }).click();
  await sleep(1000);
  t.ok((await db.getByLabel("Net depth in mm", { exact: true }).count()) === 0, "the clearing tab's form is emptied");
  t.ok((await da.getByText("has not been replaced", { exact: false }).count()) === 0, "the other tab no longer says a result was kept");
  await closeAnalysis(a);
  await holdStore(a);
  da = await openAnalysis(a);
  await da.getByText("could not be read", { exact: false }).waitFor({ timeout: 15000 });
  await addWatering(da, "7");
  t.ok((await da.getByRole("button", { name: /Clear stored analysis/ }).count()) === 0, "no Clear button for a record that was never shown");
  await releaseStore(a);
  await context.close();
});

/* Separate review of 10d14ac: ways to lose or change a grower's data. */
const failPuts = (p) => p.evaluate(() => {
  const put = IDBObjectStore.prototype.put;
  window.__failPut = true;
  IDBObjectStore.prototype.put = function (...args) {
    if (window.__failPut) throw new DOMException("full (test)", "QuotaExceededError");
    return put.apply(this, args);
  };
});
const runDone = (dlg) => dlg.getByRole("button", { name: "Analyze again", exact: true }).and(dlg.locator(":enabled")).waitFor({ timeout: 60000 });
const okSections = (r) => ["observations", "history", "weather", "soil", "balance"].filter((n) => r?.[n]?.status === "ok").join("+");
const CONFLICT = "changed or cleared in another tab";

await check(36, "A partly failed run does not replace a fuller saved result", async (t) => {
  const { context, page: p } = await fresh();
  await importTwo(p);
  const dlg = await openAnalysis(p);
  await startRun(p, dlg);
  await runDone(dlg);
  await sleep(500);
  const before = (await storedRecord(p)).result;
  await context.route(/analysis\/(soil|observations|history|water-balance)/, (r) => r.abort("internetdisconnected"));
  await startRun(p, dlg, "Analyze again");
  await sleep(300);
  await runDone(dlg);
  await sleep(600);
  const after = (await storedRecord(p)).result;
  t.ok(okSections(after) === okSections(before), `saved before ${okSections(before)}; after ${okSections(after)}`);
  t.ok((await dlg.getByText("your last fuller result", { exact: false }).count()) === 1, "the panel says which result is kept");
  await context.close();
});

await check(37, "A watering row without a depth is not stored or sent, and stops the analysis until filled or removed", async (t) => {
  const { context, page: p } = await fresh();
  await importTwo(p);
  let dlg = await openAnalysis(p);
  await dlg.getByRole("button", { name: "+ Add a watering" }).click();
  await sleep(500);
  t.ok(JSON.stringify((await storedRecord(p))?.inputs?.irrigationLog ?? []) === "[]", "nothing stored for an empty row");
  await dlg.getByRole("button", { name: /^Analyze/ }).first().click();
  t.ok((await p.getByRole("alertdialog").count()) === 0, "the analysis does not start over an empty row");
  await closeAnalysis(p);
  dlg = await openAnalysis(p);
  t.ok((await dlg.getByLabel("Net depth in mm", { exact: true }).count()) === 0, "the empty row is gone after closing");
  await context.close();
});

await check(38, "A not-saved warning stays through Analyze and Cancel", async (t) => {
  const { context, page: p } = await fresh();
  await importTwo(p);
  const dlg = await openAnalysis(p);
  await failPuts(p);
  await addWatering(dlg, "44");
  await dlg.getByText("could not be saved", { exact: false }).waitFor();
  await context.route("**/api/v1/fields/analysis/**", async (r) => { await sleep(4000); await r.abort().catch(() => {}); });
  await startRun(p, dlg);
  await sleep(400);
  await dlg.getByRole("button", { name: "Cancel", exact: true }).click();
  await sleep(500);
  t.ok((await dlg.getByText("could not be saved", { exact: false }).count()) === 1, "still shown while the watering is unsaved");
  await context.close();
});

/** Two tabs on the same field; returns both panels. */
async function twoPanels(noChannel = false) {
  const { context, open, page: first } = await fresh();
  await importTwo(first);
  if (noChannel) await context.addInitScript(() => { delete window.BroadcastChannel; });
  const a = await open();
  const b = await open();
  return { context, a, b, da: await openAnalysis(a), db: await openAnalysis(b) };
}

await check(39, "Two tabs never overwrite each other's watering: the one that is behind saves nothing and says so", async (t) => {
  let { context, a, da, db } = await twoPanels();
  await failPuts(a);
  await addWatering(da, "44");
  await sleep(500);
  await addWatering(db, "10");
  await sleep(800);
  await a.evaluate(() => { window.__failPut = false; });
  await da.getByRole("checkbox").first().check();
  await sleep(800);
  t.ok((await depths(a)) === "10", `after a failed save: stored ${await depths(a)}`);
  t.ok((await da.getByText(CONFLICT, { exact: false }).count()) === 1, "and the first tab says it is not saving");
  await context.close();

  ({ context, a, da, db } = await twoPanels(true));
  await addWatering(db, "10");
  await sleep(400);
  await addWatering(da, "44");
  await sleep(600);
  t.ok((await depths(a)) === "10" && (await da.getByText(CONFLICT, { exact: false }).count()) === 1, `without BroadcastChannel: stored ${await depths(a)}`);
  await context.close();

  ({ context, a, da, db } = await twoPanels());
  await holdStore(a);
  await addWatering(da, "44");
  await sleep(1000);
  await addWatering(db, "10");
  await sleep(1500);
  await releaseStore(a);
  await sleep(1500);
  t.ok((await depths(a)) === "44" && (await db.getByText(CONFLICT, { exact: false }).count()) === 1, `busy storage: stored ${await depths(a)}, second tab told`);
  await context.close();
});

await check(40, "After a watering typed offline the last result stays, marked with its date", async (t) => {
  const { context, page: p } = await fresh();
  await importTwo(p);
  let dlg = await openAnalysis(p);
  await startRun(p, dlg);
  await runDone(dlg);
  await sleep(500);
  await context.route("**/api/v1/fields/analysis/**", (r) => r.abort("internetdisconnected"));
  await addWatering(dlg, "44");
  const marked = () => dlg.getByText("does not include the changes you just made", { exact: false });
  t.ok((await marked().count()) === 1 && (await dlg.getByText("Analysed", { exact: false }).count()) === 1, "shown at once, marked");
  await closeAnalysis(p);
  dlg = await openAnalysis(p);
  await sleep(500);
  t.ok((await marked().count()) === 1 && (await dlg.getByText("Analysed", { exact: false }).count()) === 1, "and after reopening");
  await context.close();
});

await check(41, "A run started before another tab's change does not replace that tab's newer result", async (t) => {
  const { context, a, b, da, db } = await twoPanels();
  let release;
  const held = new Promise((r) => (release = r));
  await a.route("**/api/v1/fields/analysis/**", async (r) => { await held; await r.fallback(); });
  await startRun(a, da);
  await addWatering(db, "10");
  await sleep(500);
  await startRun(b, db);
  await runDone(db);
  await sleep(500);
  const theirs = (await storedRecord(b)).result.inputsHash;
  release();
  await sleep(6000);
  t.ok((await storedRecord(b)).result.inputsHash === theirs && (await depths(a)) === "10", "the newer result and its watering are stored");
  await context.close();
});

await check(42, "An offline run while storage is slow does not let the next watering wipe the saved result", async (t) => {
  const { context, page: p } = await fresh();
  await importTwo(p);
  const dlg = await openAnalysis(p);
  await startRun(p, dlg);
  await runDone(dlg);
  await sleep(500);
  const before = okSections((await storedRecord(p)).result);
  await context.route("**/api/v1/fields/analysis/**", (r) => r.abort("internetdisconnected"));
  await holdStore(p);
  await startRun(p, dlg, "Analyze again");
  await sleep(500);
  await runDone(dlg);
  await releaseStore(p);
  await sleep(800);
  await addWatering(dlg, "44");
  await sleep(800);
  const after = await storedRecord(p);
  t.ok(before.length > 0 && okSections(after.result) === before, `saved sections before "${before}", after "${okSections(after.result)}"`);
  t.ok((await depths(p)) === "44", "the watering is stored: " + (await depths(p)));
  await context.close();
});

await check(43, "The water section itself says when its figures are older than the inputs", async (t) => {
  const { context, page: p } = await fresh();
  await importTwo(p);
  const dlg = await openAnalysis(p);
  await startRun(p, dlg);
  await runDone(dlg);
  await sleep(500);
  const water = dlg.locator('section[aria-label^="Root-zone"]');
  const note = water.getByText("Older than your last changes", { exact: false });
  t.ok((await water.count()) === 1 && (await note.count()) === 0, "no mark on a current result");
  await context.route("**/api/v1/fields/analysis/**", (r) => r.abort("internetdisconnected"));
  await addWatering(dlg, "44");
  t.ok((await note.count()) === 1, "marked inside the water section");
  await context.close();
});

await check(44, "An import cannot be made before the field database has opened", async (t) => {
  const context = await browser.newContext({ ...DESKTOP, deviceScaleFactor: 1 });
  await installStubs(context);
  await context.addInitScript(() => {
    const open = IDBFactory.prototype.open;
    IDBFactory.prototype.open = function (...args) {
      const real = open.apply(this, args);
      const add = real.addEventListener.bind(real);
      real.addEventListener = (type, fn, o) => add(type, type === "success" ? (e) => setTimeout(() => fn.call(real, e), 4000) : fn, o);
      return real;
    };
  });
  const p = await context.newPage();
  await p.goto(BASE + "/my-land", { waitUntil: "domcontentloaded" });
  await chooseFile(p, IMPORT_FILE);
  const dialog = p.getByRole("dialog");
  await dialog.getByRole("button", { name: /^Import/ }).click();
  const closed = await dialog.waitFor({ state: "detached", timeout: 15000 }).then(() => true, () => false);
  t.ok(closed, "one press imports and closes the dialog");
  t.ok((await leftPanel(p).getByRole("button", { name: /South orchard/ }).count()) === 1, "the field is listed");
  await context.close();
});

await browser.close();

/* ───────────────────────── summary ───────────────────────── */

const failed = results.filter((r) => !r.ok);
const summary = {
  base: BASE,
  engine: useWebKit ? "webkit" : "chromium",
  at: new Date().toISOString(),
  results,
  notes,
  consoleByPage,
  perf,
  stubbedHosts: [...new Set(requestLog.map((r) => r.host).filter((h) => /eox|openfreemap|nominatim/.test(h)))],
  stubbedRequestCounts: Object.fromEntries(
    ["tiles.maps.eox.at", "tiles.openfreemap.org", "nominatim.openstreetmap.org"].map((h) => [h, requestLog.filter((r) => r.host === h).length]),
  ),
  bowtie: state.bowtie,
  bowtieFeedback: state.bowtieFeedback,
};
fs.writeFileSync(path.join(TMP, "summary.json"), JSON.stringify(summary, null, 2));
console.log(`\n${results.length - failed.length}/${results.length} checks passed. Summary JSON: ${path.join(TMP, "summary.json")}`);
console.log(`Screenshots: ${SHOTS}`);
process.exit(failed.length ? 1 : 0);
