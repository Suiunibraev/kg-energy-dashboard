#!/usr/bin/env node
/**
 * Bounded, deterministic stress sequence for field analysis: analyze, cancel, close, switch fields, edit, double
 * submit and reload, with random server delays. Looks for results shown or stored for the wrong field, duplicate
 * runs, requests left running after cancel/close, page errors and memory growth.
 *
 *   python scripts/fieldanalysis/fixture_backend.py --port 8000 &
 *   (cd frontend && npx next start -p 3200) &
 *   node frontend/e2e/stress.e2e.mjs            # STEPS=40 SEED=7 to change the sequence
 *
 * Chromium only. Fictional fields. Exits non-zero on any failed check.
 */
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
import { chooseFile } from "./lib/choose-file.mjs";

const require = createRequire(import.meta.url);
let playwright;
try { playwright = require("playwright"); } catch { playwright = require("/opt/node-tools/node_modules/playwright"); }
const BASE = (process.env.BASE_URL || "http://localhost:3200").replace(/\/$/, "");
const STEPS = Number(process.env.STEPS || 30);
let seed = Number(process.env.SEED || 7);
const rnd = () => ((seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648);
const pick = (xs) => xs[Math.floor(rnd() * xs.length)];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const NOW = new Date("2025-08-16T04:00:00Z");
const TMP = fs.mkdtempSync(path.join(process.env.TMPDIR || "/tmp", "stress-e2e-"));

const RAMP = [[74.63428, 42.811974], [74.639172, 42.811989], [74.639159, 42.814241], [74.634267, 42.814225], [74.63428, 42.811974]];
const shift = (ring, dx) => ring.map(([x, y]) => [x + dx, y]);
const FIELDS = [
  { name: "Stress maize", crop: "maize", ring: RAMP },
  { name: "Stress potato", crop: "potatoes", ring: shift(RAMP, 0.02) },
  { name: "Stress second maize", crop: "maize", ring: shift(RAMP, 0.04) },
];
const IMPORT = path.join(TMP, "stress.geojson");
fs.writeFileSync(IMPORT, JSON.stringify({ type: "FeatureCollection", features: FIELDS.map((f) => ({ type: "Feature", properties: { name: f.name, crop: f.crop, plantingDate: "2025-05-01" }, geometry: { type: "Polygon", coordinates: [f.ring] } })) }));
const STYLE = { version: 8, sources: {}, layers: [{ id: "bg", type: "background", paint: { "background-color": "#6b7a5a" } }] };

const fails = [];
const notes = [];
const inflight = new Map();
let wbRequests = [];

const browser = await playwright.chromium.launch({ args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1, timezoneId: "Asia/Bishkek" });
await ctx.route("https://tiles.maps.eox.at/**", (r) => r.fulfill({ status: 404, body: "" }));
await ctx.route("https://tiles.openfreemap.org/**", (r) => r.request().url().includes("/styles/")
  ? r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(STYLE), headers: { "access-control-allow-origin": "*" } })
  : r.fulfill({ status: 404, body: "" }));
await ctx.route("https://nominatim.openstreetmap.org/**", (r) => r.fulfill({ status: 200, contentType: "application/json", body: "[]" }));
// Random server delay (deterministic sequence) so cancel/switch land while requests are in flight.
await ctx.route("**/api/v1/fields/analysis/**", async (r) => {
  await sleep(150 + Math.floor(rnd() * 1200));
  try { await r.continue(); } catch { /* page navigated or request aborted */ }
});
ctx.on("request", (r) => {
  if (!r.url().includes("/api/v1/fields/analysis/")) return;
  inflight.set(r, r.url());
  if (r.url().endsWith("/water-balance")) {
    try { wbRequests.push(JSON.parse(r.postData() || "{}").crop); } catch { wbRequests.push("?"); }
  }
});
const done = (r) => inflight.delete(r);
ctx.on("requestfinished", done);
ctx.on("requestfailed", done);

const page = await ctx.newPage();
await page.clock.setFixedTime(NOW);
page.setDefaultTimeout(20000);
const errors = [];
page.on("pageerror", (e) => errors.push(String(e.message || e)));
const cdp = await ctx.newCDPSession(page);
await cdp.send("Performance.enable");
async function heapMb() {
  await cdp.send("HeapProfiler.collectGarbage");
  const m = (await cdp.send("Performance.getMetrics")).metrics.find((x) => x.name === "JSHeapUsedSize");
  return m.value / 1048576;
}

await page.goto(BASE + "/my-land", { waitUntil: "domcontentloaded" });
await chooseFile(page, IMPORT);
const dlg = page.getByRole("dialog");
await dlg.waitFor();
await dlg.getByRole("button", { name: /^Import/ }).click();
await dlg.waitFor({ state: "detached" });
await sleep(500);

let open = null; // field name whose analysis panel is open
const panelFor = (name) => page.getByRole("dialog", { name: new RegExp(`Analysis of ${name}`) });
async function closePanel() {
  const b = page.getByRole("button", { name: "Close analysis" });
  if (await b.count()) await b.first().click();
  open = null;
  await sleep(150);
}
async function openPanel(f) {
  if (open && open !== f.name) await closePanel();
  if (open === f.name) return panelFor(f.name);
  await page.getByRole("button", { name: new RegExp(f.name) }).first().click();
  const det = page.locator(`section[aria-label="Field ${f.name}"]`);
  await det.waitFor();
  await det.getByRole("button", { name: "Analyze field" }).click();
  const p = panelFor(f.name);
  await p.waitFor();
  open = f.name;
  return p;
}
async function start(p, { double = false } = {}) {
  await p.getByRole("button", { name: /^(Analyze field|Analyze again|Re-run analysis)$/ }).first().click();
  const consent = page.getByRole("alertdialog");
  if (await consent.isVisible().catch(() => false)) {
    const box = consent.getByRole("checkbox");
    if (!(await box.isChecked())) await box.check();
    const send = consent.getByRole("button", { name: "Send and analyze" });
    if (double) await send.dblclick(); else await send.click();
  }
}
async function waitResult(p, before) {
  // A finished run = a new water-balance request was sent and nothing is in flight any more.
  const t0 = Date.now();
  while (Date.now() - t0 < 60000 && !(wbRequests.length > before && inflight.size === 0)) await sleep(100);
  if (wbRequests.length <= before) throw new Error("no water-balance request was sent for this run");
  await p.getByText(/^Analysed /).first().waitFor({ timeout: 10000 });
}
async function checkPanel(f, step) {
  // The open panel must only ever show this field's crop in the water-balance section.
  const txt = await panelFor(f.name).innerText().catch(() => "");
  const others = FIELDS.filter((x) => x.name !== f.name).map((x) => x.name);
  if (others.some((o) => txt.includes(o))) fails.push(`step ${step}: panel for ${f.name} mentions another field`);
}

const heap0 = await heapMb();
const actions = ["analyze_wait", "analyze_cancel", "analyze_close", "analyze_switch", "double_submit", "reload", "analyze_wait"];
const log = [];
for (let step = 1; step <= STEPS; step++) {
  const a = pick(actions);
  const f = pick(FIELDS);
  const before = wbRequests.length;
  try {
    if (a === "reload") {
      await page.reload({ waitUntil: "domcontentloaded" });
      open = null;
      await sleep(800);
    } else {
      const p = await openPanel(f);
      if (a === "analyze_wait" || a === "double_submit") {
        await start(p, { double: a === "double_submit" });
        await waitResult(p, before);
        await checkPanel(f, step);
        const n = wbRequests.length - before;
        if (n > 1) fails.push(`step ${step} ${a}: ${n} water-balance requests for one run`);
      } else if (a === "analyze_cancel") {
        await start(p);
        await sleep(100 + Math.floor(rnd() * 700));
        const c = p.getByRole("button", { name: "Cancel" });
        if (await c.count()) await c.first().click();
      } else if (a === "analyze_close") {
        await start(p);
        await sleep(100 + Math.floor(rnd() * 700));
        await closePanel();
      } else if (a === "analyze_switch") {
        await start(p);
        await sleep(100 + Math.floor(rnd() * 700));
        const g = pick(FIELDS.filter((x) => x.name !== f.name));
        await openPanel(g);
        await checkPanel(g, step);
      }
    }
  } catch (e) {
    fails.push(`step ${step} ${a} on ${f.name}: ${String(e.message || e).split("\n")[0]}`);
    await closePanel().catch(() => {});
  }
  log.push(`${step}:${a}:${f.crop}`);
}
await closePanel().catch(() => {});
await sleep(2500);
const stuck = [...inflight.values()];
if (stuck.length) fails.push(`${stuck.length} analysis request(s) still running after everything was closed: ${stuck.slice(0, 3).join(", ")}`);

// Stored results: at most one per field, and each one is for that field's crop (My Land "potatoes" = model "potato").
const stored = await page.evaluate(() => new Promise((res) => {
  const rq = indexedDB.open("dala-analysis");
  rq.onsuccess = () => {
    const db = rq.result;
    const names = [...db.objectStoreNames];
    if (!names.length) return res([]);
    const g = db.transaction(names[0], "readonly").objectStore(names[0]).getAll();
    g.onsuccess = () => res(g.result.map((r) => ({ fieldId: r.fieldId, resultFieldId: r.result?.fieldId ?? null, crop: r.result?.balance?.data?.crop?.key ?? null })));
    g.onerror = () => res([]);
  };
  rq.onerror = () => res([]);
}));
const fieldCrops = await page.evaluate(() => new Promise((res) => {
  const rq = indexedDB.open("dala-my-land");
  rq.onsuccess = () => {
    const db = rq.result;
    if (![...db.objectStoreNames].includes("fields")) return res({});
    const g = db.transaction("fields", "readonly").objectStore("fields").getAll();
    g.onsuccess = () => res(Object.fromEntries(g.result.map((f) => [f.id, f.crop ?? f.attributes?.crop ?? null])));
    g.onerror = () => res({});
  };
  rq.onerror = () => res({});
}));
const ids = stored.map((s) => s.fieldId);
if (new Set(ids).size !== ids.length) fails.push("more than one stored analysis for a field");
for (const s of stored) {
  const want = { maize: "maize", potatoes: "potato" }[fieldCrops[s.fieldId]] ?? fieldCrops[s.fieldId];
  if (s.resultFieldId && s.resultFieldId !== s.fieldId) fails.push(`stored analysis under ${s.fieldId} carries result for ${s.resultFieldId}`);
  if (want && s.crop && s.crop !== want) fails.push(`stored analysis for field ${s.fieldId} (${want}) holds a ${s.crop} result`);
}
const heap1 = await heapMb();
notes.push(`${STEPS} steps (seed ${process.env.SEED || 7}): ${log.join(" ")}`);
notes.push(`water-balance requests ${wbRequests.length}; stored analyses ${stored.length} (${stored.map((s) => s.crop).join(", ")}); field crops known ${Object.keys(fieldCrops).length}`);
notes.push(`JS heap after GC ${heap0.toFixed(1)} → ${heap1.toFixed(1)} MB`);
if (heap1 - heap0 > 40) fails.push(`JS heap grew by ${(heap1 - heap0).toFixed(1)} MB`);
if (errors.length) fails.push(`page errors: ${errors.slice(0, 3).join(" | ")}`);
await browser.close();
for (const n of notes) console.log(n);
console.log(fails.length ? `FAIL\n- ${fails.join("\n- ")}` : "PASS: no wrong-field results, no duplicate runs, nothing left running, no page errors");
process.exit(fails.length ? 1 : 0);
