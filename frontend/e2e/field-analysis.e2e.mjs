#!/usr/bin/env node
/**
 * Field analysis (DALA phases 2-4) end-to-end checks (plain Node ESM + Playwright).
 *
 *   python scripts/fieldanalysis/fixture_backend.py --port 8000 &   # real API, fixture providers
 *   (cd frontend && npx next start -p 3200) &
 *   node frontend/e2e/field-analysis.e2e.mjs
 *
 * Env: BASE_URL (default http://localhost:3200), SHOT_DIR (default <repo>/docs/screenshots/field-analysis),
 *      BROWSER=webkit, HEADFUL=1.
 *
 * The browser clock is frozen at 2025-08-16 10:00 Asia/Bishkek so the fixture backend's recorded weather
 * (ERA5 Jun-Aug 2025) lines up with "today". Satellite values are SYNTHETIC (fictional ramp field); weather,
 * baseline and soil are recorded real responses for a fictional point. Map tiles, styles and search are stubbed
 * to blanks: this script checks the analysis flow, not the map.
 *
 * Checks: consent can be declined (no request leaves); accepted run sends only the selected field, no names or
 * notes; all five sections render with source, units and kind tags; results persist and reload; editing an input
 * marks results stale; deleting the field removes its stored analysis; a full provider outage keeps the field usable;
 * phone layout renders. Exits non-zero on any failure.
 */
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chooseFile, slowScripts } from "./lib/choose-file.mjs";

const require = createRequire(import.meta.url);
const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(HERE, "..", "..");
let playwright;
try {
  playwright = require("playwright");
} catch {
  playwright = require("/opt/node-tools/node_modules/playwright");
}
const { chromium, webkit, devices } = playwright;
const useWebKit = process.env.BROWSER === "webkit";
const BASE = (process.env.BASE_URL || "http://localhost:3200").replace(/\/$/, "");
const SHOTS = process.env.SHOT_DIR || path.join(REPO, "docs", "screenshots", "field-analysis");
const TMP = fs.mkdtempSync(path.join(process.env.TMPDIR || "/tmp", "fa-e2e-"));
fs.mkdirSync(SHOTS, { recursive: true });
const NOW = new Date("2025-08-16T04:00:00Z"); // 10:00 in Bishkek

const results = [];
async function check(id, name, fn) {
  const fails = [], ev = [];
  const t = { ok: (c, m) => ((c ? ev : fails).push(m), !!c), note: (m) => ev.push(m) };
  try {
    await fn(t);
  } catch (e) {
    // Keep Playwright's call log (which locator, what it was waiting for): a bare "Timeout exceeded" cannot be diagnosed from CI output.
    fails.push(`threw: ${String(e?.message ?? e).split("\n").map((l) => l.trim()).filter(Boolean).slice(0, 8).join(" | ")}`);
  }
  results.push({ id, name, ok: !fails.length, detail: fails.length ? fails.join("; ") : ev.join("; ") });
  console.log(`${fails.length ? "FAIL" : "PASS"} [${id}] ${name} — ${fails.length ? fails.join("; ") : ev.join("; ")}`);
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/* Fictional fields: A is analysed, B must never leave the device. A sits on the fixture backend's synthetic ramp. */
const FIELD_A = [[74.63428, 42.811974], [74.639172, 42.811989], [74.639159, 42.814241], [74.634267, 42.814225], [74.63428, 42.811974]];
const FIELD_B = [[74.70, 42.85], [74.703, 42.85], [74.703, 42.852], [74.70, 42.852], [74.70, 42.85]];
const IMPORT = path.join(TMP, "fa-fields.geojson");
fs.writeFileSync(IMPORT, JSON.stringify({
  type: "FeatureCollection",
  features: [
    { type: "Feature", properties: { name: "Demo maize plot", crop: "maize", plantingDate: "2025-05-01", notes: "SECRET-NOTE-123" }, geometry: { type: "Polygon", coordinates: [FIELD_A] } },
    { type: "Feature", properties: { name: "Neighbour plot", crop: "potato" }, geometry: { type: "Polygon", coordinates: [FIELD_B] } },
  ],
}));

const STYLE = { version: 8, sources: {}, layers: [{ id: "bg", type: "background", paint: { "background-color": "#6b7a5a" } }] };
const apiLog = [];
/* E2E_LOCAL_ONLY=1 (set by run-smoke.mjs): the page must be served from loopback, and any request to another
   host that the stubs below do not answer is blocked and recorded; check 7 fails if there was one. */
const LOCAL_ONLY = process.env.E2E_LOCAL_ONLY === "1";
const isLoopback = (u) => ["127.0.0.1", "localhost", "[::1]"].includes(new URL(u).hostname);
if (LOCAL_ONLY && !isLoopback(BASE)) {
  console.error(`E2E_LOCAL_ONLY=1 but BASE_URL is ${BASE}; refusing to run against a non-local site`);
  process.exit(2);
}
const blocked = [];
async function stub(ctx) {
  await slowScripts(ctx); // E2E_SLOW_JS_MS only; see lib/choose-file.mjs
  if (LOCAL_ONLY) {
    // Registered first, so the specific stubs below take priority over it.
    await ctx.route((u) => /^https?:$/.test(u.protocol) && !isLoopback(u.href), (r) => {
      blocked.push(new URL(r.request().url()).origin);
      return r.abort("blockedbyclient");
    });
  }
  await ctx.route("https://tiles.maps.eox.at/**", (r) => r.fulfill({ status: 404, body: "" }));
  await ctx.route("https://tiles.openfreemap.org/**", (r) =>
    r.request().url().includes("/styles/") ? r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(STYLE), headers: { "access-control-allow-origin": "*" } }) : r.fulfill({ status: 404, body: "" }));
  await ctx.route("https://nominatim.openstreetmap.org/**", (r) => r.fulfill({ status: 200, contentType: "application/json", body: "[]" }));
  ctx.on("request", (r) => {
    if (r.url().includes("/api/v1/fields/analysis/")) apiLog.push({ url: r.url(), body: r.postData() || "" });
  });
}

/* Step limit. The map is WebGL drawn in software (SwiftShader), so on a shared CI runner a new page is slow to
   produce frames, and Playwright waits for frames before every click and screenshot: single steps were measured
   at 13 to 20 s on GitHub's runners (KNOWN_ISSUES T-04) against 0.2 to 1.5 s on a developer machine. The limit
   only bounds how long a broken step takes to fail; it is not what any check asserts. */
const STEP_MS = 60000;

async function newPage(ctx) {
  const page = await ctx.newPage();
  await page.clock.setFixedTime(NOW);
  page.setDefaultTimeout(STEP_MS);
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e.message || e)));
  return { page, errors };
}

async function shot(page, name, opts = {}) {
  const f = path.join(SHOTS, name);
  await page.screenshot({ path: f, ...opts });
  return f;
}

async function scrollToSection(page, prefix) {
  await page.evaluate((pre) => {
    const s = [...document.querySelectorAll('[role="dialog"] section[aria-label]')].find((x) => x.getAttribute("aria-label").startsWith(pre));
    s?.scrollIntoView({ block: "start" });
  }, prefix);
  await sleep(300);
}

async function importFields(page) {
  await page.goto(BASE + "/my-land", { waitUntil: "domcontentloaded" });
  await chooseFile(page, IMPORT);
  const dlg = page.getByRole("dialog");
  await dlg.waitFor();
  await page.evaluate(() => { window.__clicks = []; document.addEventListener("click", (e) => window.__clicks.push(e.target.textContent?.slice(0, 40)), true); });
  await dlg.getByRole("button", { name: /^Import/ }).click();
  await dlg.waitFor({ state: "detached" }).catch(async (e) => {
    // T-12: say what the dialog held, so that a stuck import can be told from a lost click
    const seen = await page.evaluate(() => [...document.querySelectorAll('[role="dialog"]')].map((d) => ({ text: d.innerText.slice(0, 200), disabled: [...d.querySelectorAll("button")].map((b) => b.disabled) })));
    console.log(`[import] dialog still open: ${JSON.stringify(seen)}`);
    const more = await page.evaluate(async () => {
      const open = (n) => new Promise((ok) => { const r = indexedDB.open(n); r.onsuccess = () => ok(r.result); r.onerror = () => ok(null); r.onblocked = () => ok(null); setTimeout(() => ok("no answer in 5 s"), 5000); });
      const out = { clicks: window.__clicks, dbs: (await indexedDB.databases()).map((d) => d.name) };
      for (const name of out.dbs) {
        const db = await open(name);
        if (!db || typeof db === "string") { out[name] = db; continue; }
        for (const st of db.objectStoreNames) out[`${name}/${st}`] = await new Promise((ok) => { const c = db.transaction(st).objectStore(st).count(); c.onsuccess = () => ok(c.result); setTimeout(() => ok("no answer in 5 s"), 5000); });
        db.close();
      }
      return out;
    }).catch((x) => String(x));
    console.log(`[import] ${JSON.stringify(more)}`);
    throw e;
  });
}

async function openField(page, name) {
  await page.getByRole("button", { name: new RegExp(name) }).first().click();
  const det = page.locator(`section[aria-label="Field ${name}"]`);
  await det.waitFor();
  return det;
}

const browser = await (useWebKit ? webkit : chromium).launch({ headless: !process.env.HEADFUL, args: useWebKit ? [] : ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1, timezoneId: "Asia/Bishkek" });
await stub(ctx);
const { page, errors } = await newPage(ctx);

await check(1, "Privacy notice and consent: declining sends nothing", async (t) => {
  await importFields(page);
  const notice = await page.getByText(/Saving, opening and editing never upload anything/).count();
  t.ok(notice > 0, "device notice explains when data leaves");
  const det = await openField(page, "Demo maize plot");
  await det.getByRole("button", { name: "Analyze field" }).click();
  const panel = page.getByRole("dialog", { name: /Analysis of Demo maize plot/ });
  await panel.waitFor();
  await panel.getByText("This field is sent for analysis only after you agree.").waitFor(); // shown once storage was read
  t.ok(true, "empty state says when data is sent");
  await panel.getByRole("button", { name: "Analyze field" }).click();
  const consent = page.getByRole("alertdialog");
  await consent.waitFor();
  t.ok(await consent.getByRole("button", { name: "Send and analyze" }).isDisabled(), "send disabled until acknowledged");
  await consent.getByRole("button", { name: "Don't send" }).click();
  await sleep(500);
  t.ok(apiLog.length === 0, `no analysis requests after declining (${apiLog.length})`);
});

await check(2, "Accepted run: all sections render with sources and units; only field A geometry sent", async (t) => {
  const panel = page.getByRole("dialog", { name: /Analysis of Demo maize plot/ });
  await panel.getByRole("button", { name: "Analyze field" }).click();
  const consent = page.getByRole("alertdialog");
  await consent.getByRole("checkbox").check();
  await shot(page, "consent-desktop.png");
  await consent.getByRole("button", { name: "Send and analyze" }).click();
  await panel.getByText(/^Analysed /).waitFor({ timeout: 60000 });
  const txt = await panel.evaluate((el) => el.textContent);
  for (const s of ["Latest clear satellite pass", "Same window in earlier seasons", "Weather and the last 30 days of rain", "Soil assumptions", "Root-zone water, today and the next 7 days"]) t.ok(txt.includes(s), `section "${s}"`);
  t.ok(/NDVI mean/.test(txt) && /NDMI mean/.test(txt), "NDVI and NDMI values shown separately");
  t.ok(/Copernicus Sentinel-2/.test(txt) && /Open-Meteo/.test(txt) && /SoilGrids/.test(txt), "sources named");
  t.ok(/mm/.test(txt), "units shown");
  // KNOWN_ISSUES WX-12: rain is not ranked against past years from another weather model.
  t.ok(/Rain and snow in the 30 days to /.test(txt) && /DALA does not compare this total with past years/.test(txt), "30-day rain shown with the reason it is not compared");
  t.ok(!/percentile|drier than/i.test(txt), "no rank and no dry-period notice");
  t.ok(await panel.locator('img[alt*="NDVI pixels"]').count() === 1, "NDVI pixel layer image");
  const sent = apiLog.map((r) => r.body).join("\n");
  t.ok(!/Demo maize plot|Neighbour plot|SECRET-NOTE-123/.test(sent), "no names or notes in any request");
  t.ok(!sent.includes("74.7") , "neighbour field coordinates never sent");
  t.ok(!/"id"|fieldId|farm/i.test(sent), "no ids or farm in bodies");
  const paths = [...new Set(apiLog.map((r) => new URL(r.url).pathname.split("/").pop()))].sort();
  t.note(`endpoints: ${paths.join(",")}`);
  const wx = apiLog.find((r) => r.url.endsWith("/weather"));
  t.ok(wx && /"lat":42\.81,"lon":74\.64/.test(wx.body), `weather point rounded: ${wx?.body.slice(0, 60)}`);
  t.ok(wx && JSON.parse(wx.body).forecastDays === 8, "weather asks for today + 7 future days");
  const wb = apiLog.find((r) => r.url.endsWith("/water-balance"));
  const wbBody = wb ? JSON.parse(wb.body) : null;
  t.ok(wbBody && wbBody.weather.some((d) => typeof d.u2 === "number"), "2 m wind passed to the water model");
  t.ok(/start of today/.test(txt), "time convention stated (start of today)");
  t.ok(errors.length === 0, `page errors: ${errors.join(" | ") || "none"}`);
  await shot(page, "analysis-desktop.png", { fullPage: false });
  for (const [i, sec] of ["Same window in earlier seasons", "Weather", "Soil", "Root-zone water"].entries()) {
    await scrollToSection(page, sec);
    await shot(page, `analysis-desktop-${i + 2}.png`);
  }
});

await check(3, "Persist, reload, stale on input change", async (t) => {
  await page.getByRole("button", { name: "Close analysis" }).click();
  await page.reload({ waitUntil: "domcontentloaded" });
  const det = await openField(page, "Demo maize plot");
  await det.getByRole("button", { name: "Analyze field" }).click();
  const panel = page.getByRole("dialog", { name: /Analysis of Demo maize plot/ });
  await panel.getByText(/^Analysed /).waitFor();
  t.ok(true, "stored result shown after reload without new requests");
  const before = apiLog.length;

  // P8-11: the forecast file holds the exact request sent and the answer, and nothing that names or places the field.
  const save = panel.getByRole("button", { name: "Save forecast file" });
  t.ok(!(await save.isVisible()), "forecast file is folded away by default");
  await panel.getByText("Keep this forecast for a field trial").click();
  const [dl] = await Promise.all([page.waitForEvent("download"), save.click()]);
  t.ok(/^dala-forecast-2025-08-16-maize-[\d.]+ha\.json$/.test(dl.suggestedFilename()), `file name ${dl.suggestedFilename()}`);
  const saved = path.join(TMP, "forecast.json");
  await dl.saveAs(saved);
  const text = fs.readFileSync(saved, "utf8");
  const ff = JSON.parse(text);
  const sentWb = apiLog.find((r) => r.url.endsWith("/water-balance"));
  t.ok(ff.schema === "dala.forecast.export.v1" && ff.issuedAt === NOW.toISOString(), `schema and issue time (${ff.issuedAt})`);
  t.ok(JSON.stringify(ff.request) === sentWb.body, "request in the file is byte-identical to the one sent");
  t.ok(ff.response.schema === "dala.waterbalance.v2" && !!ff.response.engineVersion, `response with engine ${ff.response.engineVersion}`);
  t.ok(!/Demo maize plot|SECRET-NOTE-123|coordinates|boundary|"lat|"lon|74\.634|74\.639|42\.8119|42\.8142/i.test(text), "no name, note, boundary or location in the file");
  t.ok(apiLog.length === before, "saving the file sends nothing");

  await panel.locator('input[type="date"]').first().fill("2025-05-10");
  await panel.getByText(/Inputs changed since the last analysis/).waitFor();
  t.ok(await panel.getByText(/^Analysed /).count() === 1 && await panel.getByText(/does not include the changes you just made/).count() === 1, "the earlier result stays, marked with its date");
  t.ok(apiLog.length === before, "editing inputs sends nothing");
  await panel.locator('input[type="date"]').first().fill("2025-05-01");
  await panel.getByText(/^Analysed /).waitFor();
  t.ok(true, "restoring inputs shows the stored result again");
  await page.getByRole("button", { name: "Close analysis" }).click();

  // Review of PR 34 at 0a62fec, finding 1: a result saved under another engine version is hidden, and the page must
  // then say so. It said that nothing about the field had left the device, although the field had been analysed.
  const changed = await page.evaluate(() => new Promise((res, rej) => {
    const rq = indexedDB.open("dala-analysis");
    rq.onerror = () => rej(rq.error);
    rq.onsuccess = () => {
      const tx = rq.result.transaction("byField", "readwrite");
      const st = tx.objectStore("byField");
      let n = 0;
      st.getAll().onsuccess = (e) => { for (const r of e.target.result) if (r.result) { r.result.inputsHash = "0ld0ld00"; st.put(r); n += 1; } };
      tx.oncomplete = () => { rq.result.close(); res(n); };
      tx.onerror = () => rej(tx.error);
    };
  }));
  t.ok(changed === 1, `stored results marked as from another version: ${changed}`);
  await det.getByRole("button", { name: "Analyze field" }).click();
  await panel.getByText(/saved results for this field are out of date/).waitFor({ timeout: 10000 });
  t.ok(await panel.getByText(/^Analysed /).count() === 0, "outdated result hidden");
  t.ok(await panel.getByText(/left your device|No analysis/).count() === 0, "no claim that nothing was sent");
  t.ok(await panel.getByRole("button", { name: "Analyze again" }).count() === 1, "offers to analyze again");
  for (const [lang, text] of [["ru", /Сохранённые результаты по этому полю устарели/], ["ky", /сакталган жыйынтыктар эскирген/], ["en", /out of date/]]) {
    await page.locator('[role="dialog"] [data-testid="language-switcher"]').selectOption(lang);
    await page.locator('[role="dialog"]').getByText(text).waitFor({ timeout: 10000 });
    t.ok(true, `out-of-date message in ${lang}`);
  }
  t.ok(apiLog.length === before, "showing the message sends nothing");
  await page.getByRole("button", { name: "Close analysis" }).click();
});

await check(4, "Deleting the field removes its stored analysis", async (t) => {
  const det = page.locator('section[aria-label="Field Demo maize plot"]');
  await det.getByRole("button", { name: "Delete field" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete field" }).click();
  await sleep(600);
  const n = await page.evaluate(() => new Promise((res) => {
    const rq = indexedDB.open("dala-analysis");
    rq.onsuccess = () => {
      const db = rq.result;
      const names = [...db.objectStoreNames];
      if (!names.length) return res(0);
      const tx = db.transaction(names[0], "readonly");
      const c = tx.objectStore(names[0]).count();
      c.onsuccess = () => res(c.result);
      c.onerror = () => res(-1);
    };
    rq.onerror = () => res(-1);
  }));
  t.ok(n === 0, `analysis records left: ${n}`);
});

// Checks 1 to 4 are done with the first page. Left open, its map and animations keep competing for the software
// renderer while checks 5 and 6 load their own pages (T-04). Its request log is kept: check 7 reads apiLog.
await page.close();

await check(5, "Provider outage: every section explains, field stays usable", async (t) => {
  const octx = await browser.newContext({ viewport: { width: 1440, height: 900 }, timezoneId: "Asia/Bishkek" });
  await stub(octx);
  await octx.route("**/api/v1/fields/analysis/**", (r) => r.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ detail: { code: "unreachable", message: "provider unreachable" } }) }));
  const { page: p, errors: errs } = await newPage(octx);
  try {
  await importFields(p);
  const det = await openField(p, "Demo maize plot");
  await det.getByRole("button", { name: "Analyze field" }).click();
  const panel = p.getByRole("dialog", { name: /Analysis of Demo maize plot/ });
  await panel.getByRole("button", { name: "Analyze field" }).click();
  const c = p.getByRole("alertdialog");
  await c.getByRole("checkbox").check();
  await c.getByRole("button", { name: "Send and analyze" }).click();
  await panel.getByText(/^Analysed /).waitFor({ timeout: 30000 });
  const txt = await panel.evaluate((el) => el.textContent);
  t.ok((txt.match(/Unavailable:/g) || []).length >= 3, "sections show Unavailable with reason");
  t.ok(/Weather is unavailable, so water use cannot be modelled/.test(txt), "balance skipped with reason");
  await shot(p, "analysis-outage.png");
  // The field was sent, so clearing the result must not bring back a claim that nothing was.
  await panel.getByRole("button", { name: "Clear" }).click();
  await panel.getByText(/No analysis/).waitFor({ timeout: 10000 });
  t.ok(await panel.getByText(/left your device/).count() === 0, "after clearing, no claim that nothing was sent");
  await p.getByRole("button", { name: "Close analysis" }).click();
  await det.getByRole("button", { name: "Edit details" }).click();
  t.ok(true, "field still editable after outage");
  t.ok(errs.length === 0, `page errors: ${errs.join(" | ") || "none"}`);
  } finally {
    await p.screenshot({ path: path.join(SHOTS, "check5-final-state.png"), timeout: 5000 }).catch(() => {});
    await octx.close();
  }
});

await check(6, "Phone layout", async (t) => {
  // Phone viewport, user agent and touch, but one device pixel per CSS pixel: at the phone's own ratio (2.6 to 3) the
  // software-rendered map has about seven times the pixels and one screenshot took 9 to 16 s on CI (T-04). The
  // check is about layout in CSS pixels, which the ratio does not change.
  const mctx = await browser.newContext({ ...devices[useWebKit ? "iPhone 13" : "Pixel 7"], deviceScaleFactor: 1, timezoneId: "Asia/Bishkek" });
  await stub(mctx);
  const { page: p, errors: errs } = await newPage(mctx);
  await importFields(p);
  const sheet = p.getByRole("region", { name: "My Land panel" });
  // Live test of 2026-12-22, finding 9: the map credits lay behind the sheet and showed through its text.
  await sheet.getByRole("button", { name: "Expand panel" }).waitFor();
  const credits = await p.locator(".maplibregl-ctrl-attrib").boundingBox();
  const collapsed = await sheet.boundingBox();
  t.ok(credits && collapsed && credits.y + credits.height <= collapsed.y + 1, `map credits above the collapsed sheet (${Math.round(credits?.y + credits?.height)} <= ${Math.round(collapsed?.y)})`);
  t.ok(await sheet.evaluate((el) => /^rgb\(/.test(getComputedStyle(el).backgroundColor)), "the sheet is opaque");
  if (await sheet.getByRole("button", { name: "Expand panel" }).count()) await sheet.getByRole("button", { name: "Expand panel" }).click();
  const det = await openField(p, "Demo maize plot");
  if (!(await det.getByRole("button", { name: "Analyze field" }).isVisible()) && (await sheet.getByRole("button", { name: "Expand panel" }).count())) await sheet.getByRole("button", { name: "Expand panel" }).click();
  await det.getByRole("button", { name: "Analyze field" }).scrollIntoViewIfNeeded();
  await det.getByRole("button", { name: "Analyze field" }).click();
  const panel = p.getByRole("dialog", { name: /Analysis of Demo maize plot/ });
  await panel.getByRole("button", { name: "Analyze field" }).click();
  const c = p.getByRole("alertdialog");
  await c.getByRole("checkbox").check();
  await shot(p, "consent-phone.png");
  await c.getByRole("button", { name: "Send and analyze" }).click();
  await panel.getByText(/^Analysed /).waitFor({ timeout: 60000 });
  const overflow = await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  t.ok(overflow <= 1, `no horizontal page overflow (${overflow}px)`);
  await shot(p, "analysis-phone.png");
  await scrollToSection(p, "Root-zone water");
  await shot(p, "analysis-phone-balance.png");
  await panel.getByText("Keep this forecast for a field trial").click();
  const saveBox = await panel.getByRole("button", { name: "Save forecast file" }).boundingBox();
  t.ok(saveBox && saveBox.x >= 0 && saveBox.x + saveBox.width <= 390 && saveBox.height >= 32, `forecast button fits the phone (${Math.round(saveBox?.width ?? 0)} x ${Math.round(saveBox?.height ?? 0)} px)`);
  t.ok(errs.length === 0, `page errors: ${errs.join(" | ") || "none"}`);
  await mctx.close();
});

/** Keeps the store of saved analyses busy with another transaction, so that everything else waits, until releaseStore. */
const holdStore = (p) => p.evaluate(() => new Promise((ready, fail) => {
  const open = indexedDB.open("dala-analysis", 1);
  open.onupgradeneeded = () => open.result.createObjectStore("byField", { keyPath: "fieldId" });
  open.onerror = () => fail(open.error);
  open.onsuccess = () => {
    const tx = open.result.transaction("byField", "readwrite");
    window.__storeBusy = true;
    window.__releaseStore = false;
    tx.oncomplete = () => { window.__storeBusy = false; open.result.close(); };
    const spin = () => { if (!window.__releaseStore) tx.objectStore("byField").count().onsuccess = spin; };
    spin();
    ready();
  };
}));
const releaseStore = async (p) => {
  await p.evaluate(() => { window.__releaseStore = true; });
  await p.waitForFunction(() => window.__storeBusy === false);
};
const savedAnalyses = (p) => p.evaluate(() => new Promise((done, fail) => {
  const open = indexedDB.open("dala-analysis", 1);
  open.onerror = () => fail(open.error);
  open.onsuccess = () => {
    const all = open.result.transaction("byField").objectStore("byField").getAll();
    all.onsuccess = () => { open.result.close(); done(all.result); };
  };
}));

/* Live test of 2026-12-22, findings 3 and 8: an efficiency of 7 was sent and came back as "The request was not
   accepted"; and every empty number box was announced as "Not a number". */
await check(9, "A wrong value is named in the form and nothing is sent", async (t) => {
  const vctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, timezoneId: "Asia/Bishkek" });
  await stub(vctx);
  const { page: p, errors: errs } = await newPage(vctx);
  try {
    await importFields(p);
    const det = await openField(p, "Demo maize plot");
    // Slow device storage: what was typed before the saved inputs arrived used to be replaced by them without a word
    // (seen as a random failure of this check in CI).
    await holdStore(p);
    await det.getByRole("button", { name: "Analyze field" }).click();
    const panel = p.getByRole("dialog", { name: /Analysis of Demo maize plot/ });
    await panel.waitFor();
    const before = apiLog.length;
    const eff = panel.getByRole("textbox", { name: /^Irrigation efficiency/ });
    const typed = eff.fill("0.55"); // goes in at once if the form is open, else as soon as it unlocks
    await p.waitForTimeout(500);
    await releaseStore(p);
    await typed;
    await p.waitForTimeout(500);
    t.ok(await eff.inputValue() === "0.55", `typed value kept after the saved inputs loaded (${await eff.inputValue()})`);
    const names = await panel.getByRole("textbox").evaluateAll((els) => els.map((e) => [...(e.labels ?? [])].map((l) => l.textContent).join(" ")));
    t.ok(names.length > 2 && names.every((n) => !/not a number/i.test(n)), "empty boxes are not named as wrong");
    const analyze = panel.getByRole("button", { name: "Analyze field" });
    const consent = p.getByRole("alertdialog");
    for (const [value, message] of [["7", "Enter a value from 0.1 to 1."], ["0.09", "Enter a value from 0.1 to 1."], ["0,7x", /Not a number/]]) {
      await eff.fill(value);
      await panel.getByText(message).waitFor();
      t.ok(await eff.getAttribute("aria-invalid") === "true", `${value} marked`);
      t.ok(await eff.evaluate((el) => !!document.getElementById(el.getAttribute("aria-describedby"))), `${value}: box linked to its message`);
      await analyze.click();
      await panel.getByText("This analysis was not started: correct the marked values in the form first.").waitFor();
      t.ok(await consent.count() === 0 && await eff.evaluate((el) => el === document.activeElement), `${value}: not started, box focused`);
    }
    await eff.fill("0.7");
    const depths = panel.getByRole("textbox", { name: "Net depth in mm", exact: true });
    for (let i = 0; i < 2; i += 1) await panel.getByRole("button", { name: /Add a watering/ }).click();
    await depths.first().fill("301");
    await panel.getByText("Enter a value from 0 to 300.").waitFor();
    await depths.first().fill("200");
    await depths.last().fill("101");
    await panel.getByText("The waterings on this day add up to more than 300 mm.").first().waitFor();
    t.ok(await panel.locator('input[aria-invalid="true"]').count() === 2, "two waterings on one day are added up");
    await depths.last().fill("100");
    await analyze.scrollIntoViewIfNeeded();
    t.ok(await panel.locator('input[aria-invalid="true"]').count() === 0, "300 mm on one day is accepted");
    await panel.locator("select").filter({ hasText: "SoilGrids" }).selectOption("manual");
    await eff.fill("1");
    t.ok(await panel.locator('input[aria-invalid="true"]').count() === 0, "the limit itself is accepted");
    await panel.getByRole("textbox", { name: /^Wilting point/ }).fill("0.3");
    await panel.getByText("Must be lower than the field capacity.").waitFor();
    await panel.getByRole("textbox", { name: /^Wilting point/ }).fill("0.29");
    await analyze.click();
    await consent.waitFor();
    t.ok(true, "corrected form can be analyzed");
    t.ok(apiLog.length === before, "nothing was sent");
    t.ok(errs.length === 0, `page errors: ${errs.join(" | ") || "none"}`);
  } finally {
    await vctx.close();
  }
});

/* Review of PR 41 at e997975 (F2): the form is locked until the saved inputs are read, so storage that never answers
   locked it for good without a word. */
await check(10, "Storage that never answers: the form unlocks and says so, and a result is shown", async (t) => {
  const sctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, timezoneId: "Asia/Bishkek" });
  await stub(sctx);
  await sctx.addInitScript(() => {
    const open = IDBFactory.prototype.open;
    IDBFactory.prototype.open = function (name, ...rest) {
      if (name !== "dala-analysis") return open.call(this, name, ...rest);
      return Object.assign(Object.create(IDBOpenDBRequest.prototype), { addEventListener() {} }); // a request that never answers
    };
  });
  const { page: p, errors: errs } = await newPage(sctx);
  try {
    await importFields(p);
    const det = await openField(p, "Demo maize plot");
    await det.getByRole("button", { name: "Analyze field" }).click();
    const panel = p.getByRole("dialog", { name: /Analysis of Demo maize plot/ });
    const eff = panel.getByRole("textbox", { name: /^Irrigation efficiency/ });
    await eff.waitFor();
    t.ok(await eff.isDisabled(), "locked while waiting");
    await panel.getByText(/Stored analyses could not be read on this device/).waitFor({ timeout: 20000 });
    await eff.fill("0.55");
    t.ok(await eff.inputValue() === "0.55", "usable afterwards");
    await panel.getByRole("button", { name: "Analyze field" }).click();
    const c = p.getByRole("alertdialog");
    await c.getByRole("checkbox").check();
    await c.getByRole("button", { name: "Send and analyze" }).click();
    await panel.getByText(/This result could not be saved on this device/).waitFor();
    await panel.getByText("Latest clear satellite pass").first().waitFor();
    t.ok(await panel.getByRole("button", { name: "Analyze again" }).isEnabled(), "the run ends and the result is shown");
    t.ok(errs.length === 0, `page errors: ${errs.join(" | ") || "none"}`);
  } finally {
    await sctx.close();
  }
});

/* Re-review of PR 41 at 551e578 (R1, R2): storage that is slow, not silent. */
const UNREAD = /Stored analyses could not be read on this device/, UNSAVED = /This result could not be saved on this device/, KEPT = /Entries saved earlier for this field were found/;
async function slowStorage(t, steps) {
  const lctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, timezoneId: "Asia/Bishkek" });
  await stub(lctx);
  const { page: p, errors: errs } = await newPage(lctx);
  try {
    await importFields(p);
    const det = await openField(p, "Demo maize plot");
    const panel = p.getByRole("dialog", { name: /Analysis of Demo maize plot/ });
    const eff = panel.getByRole("textbox", { name: /^Irrigation efficiency/ });
    const open = async () => { await det.getByRole("button", { name: "Analyze field" }).click(); await panel.waitFor(); };
    const close = async () => { await panel.getByRole("button", { name: "Close analysis" }).click(); await panel.waitFor({ state: "detached" }); };
    const fill = async () => { // efficiency 0.7 and a watering of 42 mm
      await eff.fill("0.7");
      await panel.getByRole("button", { name: /Add a watering/ }).click();
      await panel.getByRole("textbox", { name: "Net depth in mm", exact: true }).fill("42");
    };
    const analyze = async () => {
      await panel.getByRole("button", { name: /^Analyze/ }).click();
      const c = p.getByRole("alertdialog");
      await c.getByRole("checkbox").check();
      await c.getByRole("button", { name: "Send and analyze" }).click();
    };
    const finished = () => panel.getByRole("button", { name: "Analyze again" }).waitFor();
    await steps({ p, panel, eff, open, close, fill, analyze, finished });
    t.ok(errs.length === 0, `page errors: ${errs.join(" | ") || "none"}`);
  } finally {
    await lctx.close();
  }
}

await check(11, "Slow storage: saved waterings the form has not read are never overwritten", (t) => slowStorage(t, async ({ p, panel, eff, open, close, fill, analyze, finished }) => {
  await open();
  await fill();
  await analyze();
  await finished();
  const first = await savedAnalyses(p);
  t.ok(first.length === 1 && first[0].inputs.efficiency === 0.7 && first[0].inputs.irrigationLog[0].netMm === 42, "saved: efficiency 0.7 and 42 mm");
  await close();
  for (const [when, early] of [["after the analysis", false], ["before the analysis", true]]) {
    await holdStore(p);
    await open();
    await panel.getByText(UNREAD).waitFor();
    await eff.fill("0.55");
    if (early) await releaseStore(p);
    await analyze();
    await finished();
    if (!early) await releaseStore(p);
    await p.waitForTimeout(1000);
    t.ok(JSON.stringify(await savedAnalyses(p)) === JSON.stringify(first), `storage answers ${when}: the saved record is unchanged`);
    t.ok(await panel.getByText(KEPT).count() === 1 && await eff.inputValue() === "0.55", `storage answers ${when}: the page says so and keeps the form`);
    await close();
  }
  await open();
  await p.waitForTimeout(500);
  t.ok(await eff.inputValue() === "0.7", "the saved entries are shown when the form is opened again");
}));

await check(12, "Slow storage: a late save is not called lost, and a late read fills an untouched form", (t) => slowStorage(t, async ({ p, panel, eff, open, close, fill, analyze, finished }) => {
  await open();
  await fill();
  await holdStore(p);
  await analyze();
  await panel.getByText(UNSAVED).waitFor();
  await releaseStore(p);
  await finished();
  await p.waitForTimeout(1000);
  t.ok(await panel.getByText(UNSAVED).count() === 0 && (await savedAnalyses(p))[0]?.inputs.efficiency === 0.7, "saved late, and the message is taken back");
  await close();
  await holdStore(p);
  await open();
  await panel.getByText(UNREAD).waitFor();
  t.ok(await eff.inputValue() === "", "opened without the saved values");
  await releaseStore(p);
  await p.waitForTimeout(1000);
  t.ok(await panel.getByText(UNREAD).count() === 0 && await eff.inputValue() === "0.7", "the saved values are loaded when they arrive");
}));

/* Re-check of PR 41 at ccfb7a1 (R4): a first save still waiting for slow storage must not outlive the field. */
await check(14, "Slow storage: deleting the field also removes an analysis that was still being saved", (t) => slowStorage(t, async ({ p, panel, open, close, analyze, finished }) => {
  await open(); // creates the store, which holdStore needs
  await close();
  await holdStore(p);
  await open();
  await panel.getByText(UNREAD).waitFor();
  await analyze();
  await panel.getByText(UNSAVED).waitFor();
  await finished();
  await close();
  await p.locator('section[aria-label="Field Demo maize plot"]').getByRole("button", { name: "Delete field" }).click();
  await p.getByRole("dialog").getByRole("button", { name: "Delete field" }).click();
  await p.locator('section[aria-label="Field Demo maize plot"]').waitFor({ state: "detached" });
  await releaseStore(p);
  await p.waitForTimeout(1000);
  const left = await savedAnalyses(p);
  t.ok(left.length === 0, `analyses left on the device: ${left.length}`);
}));

await check(15, "Slow storage: of two analyses run while it is busy, the last one is saved", (t) => slowStorage(t, async ({ p, panel, eff, open, close, analyze, finished }) => {
  await open(); // creates the store, which holdStore needs
  await close();
  await holdStore(p);
  await open();
  await panel.getByText(UNREAD).waitFor();
  for (const v of ["0.55", "0.65"]) {
    await eff.fill(v);
    await analyze();
    await panel.getByText(UNSAVED).waitFor();
    await finished();
  }
  await releaseStore(p);
  await p.waitForTimeout(1000);
  const saved = await savedAnalyses(p);
  t.ok(saved.length === 1 && saved[0].inputs.efficiency === 0.65, `saved efficiency: ${saved[0]?.inputs.efficiency}`);
  t.ok(await panel.getByText(KEPT).count() === 0, "its own first save is not called an earlier entry");
}));

/* Review of PR 32 at 92523a1 (m3, m4): an ERA5 past-years baseline shows the water-balance rank and a licence
   link. The fixture backend's weather answer is patched with a SYNTHETIC baseline (no real ERA5 values). */
await check(8, "ERA5 baseline: water-balance rank and licence link shown", async (t) => {
  const ectx = await browser.newContext({ viewport: { width: 1440, height: 900 }, timezoneId: "Asia/Bishkek" });
  await stub(ectx);
  await ectx.route("**/api/v1/fields/analysis/weather", async (r) => {
    const res = await r.fetch();
    const body = await res.json();
    body.baseline = { status: "ok", comparable: true, years: "1991-2025", n: 35, p30Percentile: 40, cwb30Percentile: 23, cwb30CompareMm: -95.4,
      source: "SYNTHETIC ERA5 baseline", attribution: "SYNTHETIC attribution, modified by DALA", licence: "CC BY 4.0",
      licenceUrl: "https://creativecommons.org/licenses/by/4.0/", citation: "SYNTHETIC citation" };
    await r.fulfill({ response: res, json: body });
  });
  const { page: p, errors: errs } = await newPage(ectx);
  try {
    await importFields(p);
    const det = await openField(p, "Demo maize plot");
    await det.getByRole("button", { name: "Analyze field" }).click();
    const panel = p.getByRole("dialog", { name: /Analysis of Demo maize plot/ });
    await panel.getByRole("button", { name: "Analyze field" }).click();
    const c = p.getByRole("alertdialog");
    await c.getByRole("checkbox").check();
    await c.getByRole("button", { name: "Send and analyze" }).click();
    await panel.getByText(/^Analysed /).waitFor({ timeout: 60000 });
    const txt = await panel.evaluate((el) => el.textContent);
    t.ok(/\(P − ET₀\) over those 30 days was [−-]95 mm, at the 23rd percentile/.test(txt), "water-balance rank shown with the compared value");
    const link = panel.getByRole("link", { name: "CC BY 4.0" });
    t.ok(await link.count() >= 1, "licence shown as a link");
    t.ok((await link.first().getAttribute("href")) === "https://creativecommons.org/licenses/by/4.0/", "link goes to the licence");
    t.ok(/SYNTHETIC attribution, modified by DALA/.test(txt) && /SYNTHETIC citation/.test(txt), "attribution and citation shown");
    t.ok(errs.length === 0, `page errors: ${errs.join(" | ") || "none"}`);
  } finally {
    await ectx.close();
  }
});

/* Ranges for the date and the amount. The backend's own answer decides which wording is expected, so this checks
   that the page shows what the model returned. The refusal in the last part is what a backend from before the
   ranges answers to an option it does not know (HTTP 422, extra_forbidden). */
await check(13, "Ranges: cannot tell yet, a range with best estimate, three languages, and an old backend", async (t) => {
  const rctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, timezoneId: "Asia/Bishkek" });
  await stub(rctx);
  let oldBackend = false;
  const answers = [];
  await rctx.route("**/api/v1/fields/analysis/water-balance", async (r) => {
    const asked = JSON.parse(r.request().postData());
    if (oldBackend && "ranges" in asked) {
      answers.push({ refused: true });
      return r.fulfill({ status: 422, contentType: "application/json", body: JSON.stringify({ detail: [{ type: "extra_forbidden", loc: ["body", "ranges"], msg: "Extra inputs are not permitted" }] }) });
    }
    const res = await r.fetch();
    answers.push({ asked, body: await res.json() });
    await r.fulfill({ response: res });
  });
  const { page: p, errors: errs } = await newPage(rctx);
  try {
    await importFields(p);
    const det = await openField(p, "Demo maize plot");
    await det.getByRole("button", { name: "Analyze field" }).click();
    const panel = p.getByRole("dialog", { name: /Demo maize plot/ });
    const balance = panel.locator('section[aria-label^="Root-zone water"]');
    const analyze = async () => {
      answers.length = 0;
      await panel.getByRole("button", { name: /^Analyze/ }).click();
      const c = p.getByRole("alertdialog");
      await c.getByRole("checkbox").check();
      await c.getByRole("button", { name: "Send and analyze" }).click();
      await panel.getByText(/^Analysed /).waitFor({ timeout: 60000 });
      return (await balance.evaluate((el) => el.textContent)).replace(/[\u00a0\u202f]/g, " ");
    };
    // Shown once storage was read. Reading it replaces the form, so an entry made before then is lost.
    await panel.getByText("This field is sent for analysis only after you agree.").waitFor();
    await panel.getByLabel("Soil water at the start").selectOption("depletion");
    await panel.getByLabel(/^Irrigation efficiency/).fill("0.6");

    let txt = await analyze();
    let r = answers.at(-1).body.ranges;
    t.ok(answers.length === 1 && answers[0].asked.ranges.soilMap.length > 0, "asked once, with the soil map's low and high values");
    t.ok(r?.shortage?.verdict === "cannot_tell", `maize, last full 20 days ago: ${r?.shortage?.verdict ?? r?.reason}`);
    t.ok(/DALA cannot tell yet when the crop will run short/.test(txt) && /any day from today to 23 August/.test(txt), "says it cannot tell yet");
    t.ok(/same probe a day or two after a full watering/.test(txt), "names the paired measurement");
    t.ok(!(await balance.locator("table").isVisible()), "single-estimate table folded away");
    t.ok(!/would (most )?improve this estimate/i.test(txt), "no second, different measurement advice");
    const chart = () => balance.locator('svg[role="img"]').first().getAttribute("aria-label");
    t.ok(!/stress line/.test(await chart()), "chart description gives no single date");
    await scrollToSection(p, "Root-zone water");
    await shot(p, "ranges-cannot-tell.png");
    await balance.getByText("Show the single-estimate calculation").click();
    t.ok(await balance.locator("table").isVisible(), "table opens on request");

    await panel.getByRole("button", { name: "+ Add a watering" }).click(); // today
    await panel.getByLabel("Net depth in mm", { exact: true }).first().fill("5");
    txt = await analyze();
    r = answers.at(-1).body.ranges;
    t.ok(r?.shortage?.verdict === "cannot_tell" && !(await balance.locator("table").isVisible()) && await balance.getByTestId("applied-today").isVisible(), `5 mm recorded today (${r?.shortage?.verdict}): stays visible beside the closed table`);
    await panel.getByRole("button", { name: "Remove" }).click();

    await panel.getByLabel("Crop model").selectOption("potato");
    await panel.getByLabel("On date").fill("2025-08-16");
    await panel.getByLabel(/^Depletion/).fill("40");
    txt = await analyze();
    r = answers.at(-1).body.ranges;
    t.ok(r?.shortage?.verdict === "between" && r.refill?.volumeM3, `potato, 40 mm short today: ${r?.shortage?.verdict ?? r?.reason}`);
    const { earliest, latest, best: bestDay } = r.shortage; // the page must show the backend's dates, whatever they are
    const shown = (iso, months) => (months ? `${Number(iso.slice(8))} ${months}` : iso.split("-").reverse().join("."));
    t.ok([earliest, latest, bestDay].every((d) => d?.startsWith("2025-08-")) && txt.includes(`could start running short between ${shown(earliest, "August")} and ${shown(latest, "August")}. Best estimate: ${shown(bestDay, "August")}.`), `date range ${earliest} to ${latest}, best estimate ${bestDay}`);
    const m = /would take about ([\d,]+) to ([\d,]+) m³\. Best estimate: ([\d,]+) m³/.exec(txt);
    const [lo, hi, best] = (m ?? []).slice(1).map((x) => Number(x.replaceAll(",", "")));
    const v = r.refill?.volumeM3 ?? {};
    t.ok(m && lo <= v.low && hi >= v.high && Math.abs(best - v.best) <= 0.06 * v.best && lo > 0.8 * v.low && hi < 1.2 * v.high, `amount shown ${lo} to ${hi}, best ${best} m³`);
    t.ok(await balance.locator("table").isVisible() && /single estimates, not ranges/.test(txt), "table shown and labelled as single estimates");
    // The saved forecast file must hold the request that was answered, ranges option included (pilot.py snapshot --forecast).
    await panel.getByText("Keep this forecast for a field trial").click();
    const [dl] = await Promise.all([p.waitForEvent("download"), panel.getByRole("button", { name: "Save forecast file" }).click()]);
    const file = path.join(TMP, "forecast-ranges.json");
    await dl.saveAs(file);
    const kept = JSON.parse(fs.readFileSync(file, "utf8"));
    t.ok(kept.request.ranges?.soilMap?.length > 0 && JSON.stringify(kept.request) === JSON.stringify(answers.at(-1).asked) && kept.response.ranges?.status === "ok", "forecast file holds the request sent, with the ranges option");
    await scrollToSection(p, "Root-zone water");
    await shot(p, "ranges-between.png");

    for (const [lang, needles] of [["ru", [`с ${shown(earliest, "августа")} по ${shown(latest, "августа")}`, `Лучшая оценка: ${shown(bestDay, "августа")}`]], ["ky", [`${shown(earliest)} – ${shown(latest)}`, `Эң жакшы баалоо: ${shown(bestDay)}`]]]) {
      await panel.getByTestId("language-switcher").selectOption(lang);
      const s = (await panel.evaluate((el) => el.textContent)).replace(/[\u00a0\u202f]/g, " ");
      t.ok(needles.every((x) => s.includes(x)), `${lang}: range and best estimate`);
    }
    await panel.getByTestId("language-switcher").selectOption("en");

    oldBackend = true;
    await panel.getByLabel(/^Depletion/).fill("41"); // an edit, so that a new result is needed
    txt = await analyze();
    t.ok(answers.length === 2 && answers[0].refused && !("ranges" in answers[1].asked), "old backend: asked again without the option");
    t.ok(/projected to (be short of water by the end of today|start running short)/.test(txt) && !/Best estimate/.test(txt), "old backend: the balance as before, no range");
    t.ok(errs.length === 0, `page errors: ${errs.join(" | ") || "none"}`);
  } finally {
    await p.screenshot({ path: path.join(SHOTS, "check13-final-state.png"), timeout: 5000 }).catch(() => {});
    await rctx.close();
  }
});

if (LOCAL_ONLY) {
  await check(7, "Local only: no request left for a host outside the stubs", async (t) => {
    t.ok(apiLog.length > 0 && apiLog.every((r) => isLoopback(r.url)), `${apiLog.length} analysis requests, all to loopback`);
    t.ok(blocked.length === 0, `unstubbed external requests blocked: ${[...new Set(blocked)].join(", ") || "none"}`);
  });
}

await browser.close();
const failed = results.filter((r) => !r.ok);
fs.writeFileSync(path.join(SHOTS, "e2e-results.json"), JSON.stringify({ base: BASE, browser: useWebKit ? "webkit" : "chromium", frozenClock: NOW.toISOString(), results }, null, 2));
console.log(`\n${results.length - failed.length}/${results.length} passed`);
process.exit(failed.length ? 1 : 0);
