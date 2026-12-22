#!/usr/bin/env node
/**
 * Phase 6 language checks (English / Russian / Kyrgyz) for My Land and field analysis.
 *
 *   python scripts/fieldanalysis/fixture_backend.py --port 8000 &
 *   (cd frontend && npx next start -p 3200) &
 *   node frontend/e2e/i18n.e2e.mjs
 *
 * Env: BASE_URL (default http://localhost:3200), SHOT_DIR (default <repo>/docs/screenshots/phase6), HEADFUL=1.
 *
 * Map tiles, styles and place search are stubbed to blanks (as in field-analysis.e2e.mjs). The browser clock is
 * frozen at 2025-08-16 10:00 Asia/Bishkek to line up with the fixture backend's recorded weather. All fields,
 * names and notes are fictional. Russian and Kyrgyz texts are drafts that have NOT been reviewed by native
 * speakers; these checks test mechanics (switching, persistence, layout, data integrity), not translation quality.
 *
 * Exits non-zero when any check fails.
 */
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chooseFile } from "./lib/choose-file.mjs";

const require = createRequire(import.meta.url);
const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(HERE, "..", "..");
let playwright;
try {
  playwright = require("playwright");
} catch {
  playwright = require("/opt/node-tools/node_modules/playwright");
}
const { chromium } = playwright;
const BASE = (process.env.BASE_URL || "http://localhost:3200").replace(/\/$/, "");
const SHOTS = process.env.SHOT_DIR || path.join(REPO, "docs", "screenshots", "phase6");
const TMP = fs.mkdtempSync(path.join(process.env.TMPDIR || "/tmp", "i18n-e2e-"));
fs.mkdirSync(SHOTS, { recursive: true });
const NOW = new Date("2025-08-16T04:00:00Z");

const results = [];
async function check(id, name, fn) {
  const fails = [], ev = [];
  const t = { ok: (c, m) => ((c ? ev : fails).push(m), !!c), note: (m) => ev.push(m) };
  try {
    await fn(t);
  } catch (e) {
    fails.push(`threw: ${String(e?.message ?? e).split("\n")[0]}`);
  }
  results.push({ id, name, ok: !fails.length, detail: fails.length ? fails.join("; ") : ev.join("; ") });
  console.log(`${fails.length ? "FAIL" : "PASS"} [${id}] ${name} — ${fails.length ? fails.join("; ") : ev.join("; ")}`);
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/* Fictional fields; A sits on the fixture backend's synthetic satellite ramp. */
const FIELD_A = [[74.63428, 42.811974], [74.639172, 42.811989], [74.639159, 42.814241], [74.634267, 42.814225], [74.63428, 42.811974]];
const FIELD_B = [[74.70, 42.85], [74.703, 42.85], [74.703, 42.852], [74.70, 42.852], [74.70, 42.85]];
const NAME_A = "Жүгөрү талаасы Ө-1";
const NAME_B = "Үй жанындагы Ң-участок";
const NOTE_A = "Ойдон чыгарылган эскертме: 12,5 мм; «кавычки» ёЁ ӨөҮүҢң";
const IMPORT = path.join(TMP, "i18n-fields.geojson");
fs.writeFileSync(IMPORT, JSON.stringify({
  type: "FeatureCollection",
  features: [
    { type: "Feature", properties: { name: NAME_A, crop: "maize", plantingDate: "2025-05-01", notes: NOTE_A, farm: "Сынак чарбасы" }, geometry: { type: "Polygon", coordinates: [FIELD_A] } },
    { type: "Feature", properties: { name: NAME_B, crop: "potato", farm: "Сынак чарбасы" }, geometry: { type: "Polygon", coordinates: [FIELD_B] } },
  ],
}));

const STYLE = { version: 8, sources: {}, layers: [{ id: "bg", type: "background", paint: { "background-color": "#6b7a5a" } }] };
const apiLog = [];
async function stub(ctx) {
  await ctx.route("https://tiles.maps.eox.at/**", (r) => r.fulfill({ status: 404, body: "" }));
  await ctx.route("https://tiles.openfreemap.org/**", (r) =>
    r.request().url().includes("/styles/") ? r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(STYLE), headers: { "access-control-allow-origin": "*" } }) : r.fulfill({ status: 404, body: "" }));
  await ctx.route("https://nominatim.openstreetmap.org/**", (r) => r.fulfill({ status: 200, contentType: "application/json", body: "[]" }));
  ctx.on("requestfinished", async (r) => {
    if (!r.url().includes("/api/v1/fields/analysis/")) return;
    let bytes = 0;
    try {
      bytes = (await r.response())?.headers()["content-length"] ? Number((await r.response()).headers()["content-length"]) : (await (await r.response()).body()).length;
    } catch { /* ignore */ }
    apiLog.push({ url: r.url(), body: r.postData() || "", bytes });
  });
}

const browser = await chromium.launch({ headless: !process.env.HEADFUL, args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });

async function newCtx(opts = {}) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1, timezoneId: "Asia/Bishkek", acceptDownloads: true, ...opts });
  await stub(ctx);
  const page = await ctx.newPage();
  await page.clock.setFixedTime(NOW);
  page.setDefaultTimeout(20000);
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e.message || e)));
  page.on("console", (m) => { if (m.type() === "error" && /hydrat|did not match/i.test(m.text())) errors.push(m.text()); });
  return { ctx, page, errors };
}

const switcher = (page) => page.getByTestId("language-switcher").first();
const htmlLang = (page) => page.evaluate(() => document.documentElement.lang);

async function importFields(page, buttonName) {
  await chooseFile(page, IMPORT);
  const dlg = page.getByRole("dialog");
  await dlg.waitFor();
  const title = await dlg.locator("h2").innerText();
  const btn = dlg.getByRole("button", { name: buttonName });
  await btn.click();
  await dlg.waitFor({ state: "detached" });
  return title;
}

/* ───────────────────────── desktop flow ───────────────────────── */

const { ctx, page, errors } = await newCtx();

await check(1, "English is the default; switcher lists three languages; <html lang> follows", async (t) => {
  await page.goto(BASE + "/my-land", { waitUntil: "domcontentloaded" });
  await page.getByRole("heading", { name: "My Land" }).waitFor();
  t.ok(await htmlLang(page) === "en", "html lang=en");
  const opts = await switcher(page).locator("option").allInnerTexts();
  t.ok(JSON.stringify(opts) === JSON.stringify(["English", "Русский", "Кыргызча"]), `options ${opts.join("/")}`);
  t.ok(await page.getByRole("button", { name: "Add field" }).first().isVisible(), "Add field visible");
});

await check(2, "Switch to Kyrgyz: texts change, choice persists across reload, nothing else is stored", async (t) => {
  await switcher(page).selectOption("ky");
  await page.getByRole("heading", { name: "Менин жерим" }).waitFor();
  t.ok(await htmlLang(page) === "ky", "html lang=ky");
  t.ok(await page.getByRole("button", { name: "Талаа кошуу" }).first().isVisible(), "Add field → Талаа кошуу");
  t.ok(await page.getByText("долбоор").first().isVisible(), "draft marker visible");
  await page.reload({ waitUntil: "domcontentloaded" });
  await page.getByRole("heading", { name: "Менин жерим" }).waitFor();
  t.ok(await switcher(page).inputValue() === "ky", "switcher still ky after reload");
  const stored = await page.evaluate(() => localStorage.getItem("dala.locale"));
  t.ok(stored === "ky", `localStorage dala.locale=${stored}`);
  t.ok(errors.length === 0, `no page or hydration errors (${errors.length})`);
});

await check(3, "Import in Kyrgyz: dialog translated; names with Ө Ү Ң kept exactly; area uses га and a decimal comma", async (t) => {
  const title = await importFields(page, /талааны импорттоо/);
  t.ok(/импорттоо/.test(title), `dialog title "${title}"`);
  for (const n of [NAME_A, NAME_B]) t.ok(await page.getByText(n, { exact: true }).first().isVisible(), `listed: ${n}`);
  const total = await page.locator("text=/га$/").first().innerText().catch(() => "");
  t.ok(/\d,\d{2} га$/.test(total) && !/\d\.\d{2} га/.test(total), `area "${total}"`);
  t.ok(await page.getByText("Сынак чарбасы").first().isVisible(), "farm name kept");
  await page.screenshot({ path: path.join(SHOTS, "ky-desktop-list.png") });
});

await check(4, "Russian field details and export: labels translated, user data byte-for-byte unchanged", async (t) => {
  await switcher(page).selectOption("ru");
  await page.getByRole("heading", { name: "Моя земля" }).waitFor();
  await page.getByRole("button", { name: new RegExp(NAME_A) }).first().click();
  const det = page.locator(`section[aria-label="Поле ${NAME_A}"]`);
  await det.waitFor();
  t.ok(await det.getByText("Культура").count() > 0, "label Культура");
  t.ok(await det.getByText("Кукуруза").count() > 0, "crop label translated");
  t.ok(await det.getByText(NOTE_A).count() === 1, "note shown unchanged");
  t.ok(await det.getByText(/1 мая 2025|01\.05\.2025|1 мая 2025 г\./).count() > 0, "planting date in Russian format");
  const [dl] = await Promise.all([page.waitForEvent("download"), det.getByRole("button", { name: "GeoJSON" }).click()]);
  const file = path.join(TMP, "export.geojson");
  await dl.saveAs(file);
  const fc = JSON.parse(fs.readFileSync(file, "utf8"));
  const p = fc.features[0].properties;
  t.ok(p.name === NAME_A, `name round-trips (${p.name})`);
  t.ok(p.notes === NOTE_A, "notes round-trip");
  t.ok(typeof p.area_ha === "number", `area_ha is a JSON number (${p.area_ha})`);
  t.ok(JSON.stringify(fc.features[0].geometry.coordinates[0][0]) === JSON.stringify(FIELD_A[0]), "first vertex identical");
  t.ok(p.crop === "maize", "crop code stays an English code (maize)");
});

await check(5, "Kyrgyz analysis: consent, sections, explanations and chart summary in Kyrgyz; no names leave the device", async (t) => {
  await switcher(page).selectOption("ky");
  const det = page.locator(`section[aria-label="Талаа ${NAME_A}"]`);
  await det.waitFor();
  await det.getByRole("button", { name: "Талааны талдоо" }).click();
  const panel = page.getByRole("dialog", { name: new RegExp(`${NAME_A}: талдоо`) });
  await panel.waitFor();
  t.ok(await panel.getAttribute("lang") === "ky", "dialog lang=ky");
  await panel.getByRole("button", { name: "Талааны талдоо" }).click();
  const consent = page.getByRole("alertdialog");
  await consent.waitFor();
  t.ok(/DALA бул талааны талдоодон мурун/.test(await consent.innerText()), "consent title in Kyrgyz");
  await consent.getByRole("checkbox").check();
  apiLog.length = 0;
  await consent.getByRole("button", { name: "Жөнөтүү жана талдоо" }).click();
  await panel.getByText(/Талдоо: /).waitFor({ timeout: 120000 });
  const balance = panel.locator('section[aria-label^="Тамыр катмарындагы ным"]');
  await balance.waitFor();
  const paras = await balance.locator("p").allInnerTexts();
  const desc = paras.slice(0, 3).join(" ");
  t.ok(/[ӨөҮүҢң]/.test(desc), `balance text Kyrgyz: "${desc.slice(0, 90)}…"`);
  t.ok(!/\b(the|water|soil|without|today)\b/i.test(desc), "no English words in the balance explanation");
  const label = await balance.locator('svg[role="img"]').first().getAttribute("aria-label");
  t.ok(/График: .*мм/.test(label ?? ""), `chart summary "${(label ?? "").slice(0, 80)}…"`);
  const legend = await balance.locator("figcaption").first().innerText();
  t.ok(/нымдуу башталыш/.test(legend) && /кургак башталыш/.test(legend), `scenario legend "${legend.replace(/\n/g, " ").slice(0, 80)}"`);
  const leaks = apiLog.filter((x) => x.body.includes(NAME_A) || x.body.includes(NOTE_A) || x.body.includes("Сынак"));
  t.ok(apiLog.length >= 4 && leaks.length === 0, `${apiLog.length} API calls, none carries names/notes`);
  const full = apiLog.reduce((s, x) => s + x.bytes, 0);
  t.note(`full analysis responses ≈ ${(full / 1024).toFixed(0)} KB`);
  globalThis.__fullBytes = full;
  await panel.screenshot({ path: path.join(SHOTS, "ky-analysis-desktop.png") });
});

await check(6, "Data saver: fewer bytes, no pixel maps or earlier-season requests, same water numbers", async (t) => {
  const panel = page.getByRole("dialog", { name: new RegExp(`${NAME_A}: талдоо`) });
  const before = await panel.locator('section[aria-label^="Тамыр катмарындагы ным"] p').first().innerText();
  await panel.getByRole("checkbox", { name: /Трафикти үнөмдөө/ }).check();
  t.ok(await panel.getByText(/Акыркы талдоодон кийин маалымат өзгөрдү/).count() > 0, "results marked stale after toggling");
  const eff = panel.getByLabel(/Сугаттын натыйжалуулугу/);
  await eff.fill("0,6x");
  t.ok(await eff.getAttribute("aria-invalid") === "true", "\"0,6x\" flagged as not a number");
  await eff.fill("0,65");
  t.ok(await eff.getAttribute("aria-invalid") === null, "\"0,65\" accepted");
  await panel.getByRole("button", { name: "Кайра талдоо" }).click();
  const consent = page.getByRole("alertdialog");
  await consent.getByRole("checkbox").check();
  apiLog.length = 0;
  await consent.getByRole("button", { name: "Жөнөтүү жана талдоо" }).click();
  await panel.getByText(/Талдоо: /).waitFor({ timeout: 120000 });
  const obs = apiLog.find((x) => x.url.endsWith("/observations"));
  t.ok(obs && JSON.parse(obs.body).layers === false, "observations asked without layers");
  t.ok(!apiLog.some((x) => x.url.endsWith("/history")), "no history request");
  const wb = apiLog.find((x) => x.url.endsWith("/water-balance"));
  t.ok(wb && JSON.parse(wb.body).sensitivity === false, "water balance asked without sensitivity");
  t.ok(wb && JSON.parse(wb.body).efficiency === 0.65, `decimal comma reached the model as 0.65 (${wb && JSON.parse(wb.body).efficiency})`);
  const saver = apiLog.reduce((s, x) => s + x.bytes, 0);
  t.ok(saver < globalThis.__fullBytes, `responses ${(saver / 1024).toFixed(0)} KB vs ${(globalThis.__fullBytes / 1024).toFixed(0)} KB full`);
  const after = await panel.locator('section[aria-label^="Тамыр катмарындагы ным"] p').first().innerText();
  t.ok(after === before, "first balance sentence (current depletion) identical");
  t.ok(await panel.getByText(/Трафикти үнөмдөө үчүн өткөрүлдү/).count() > 0, "history section says why it was skipped");
  await panel.getByRole("button", { name: "Талдоону жабуу" }).click();
});

await check("6b", "Number entry: malformed values refused, typed and pasted values reach the model unchanged, survive reload and language switches; per-day delivery table in ky/en/ru", async (t) => {
  const det = page.locator(`section[aria-label="Талаа ${NAME_A}"]`);
  await det.getByRole("button", { name: "Талааны талдоо" }).click();
  const panel = page.getByRole("dialog", { name: new RegExp(`${NAME_A}: талдоо`) });
  await panel.waitFor();
  await panel.locator('select:has(option[value="depletion"])').selectOption("depletion");
  const eff = panel.getByLabel(/Сугаттын натыйжалуулугу/);
  for (const bad of ["1 2", "0,8,1", "1e1", "NaN"]) {
    await eff.fill(bad);
    t.ok(await eff.getAttribute("aria-invalid") === "true", `efficiency "${bad}" refused`);
  }
  await eff.fill("");
  await eff.focus();
  await page.keyboard.insertText("0,8"); // paste-like insertion
  t.ok(await eff.getAttribute("aria-invalid") === null, "pasted \"0,8\" accepted");
  const flow = panel.getByLabel(/Бул талаага суунун агымы/);
  await flow.fill("1 234,5");
  t.ok(await flow.getAttribute("aria-invalid") === null, "grouped \"1 234,5\" accepted");
  await flow.fill("1 2,3 4");
  t.ok(await flow.getAttribute("aria-invalid") === "true", "\"1 2,3 4\" refused");
  await flow.fill("10");
  await panel.getByRole("button", { name: "+ Сугат кошуу" }).click();
  const net = panel.getByLabel("Таза норма, мм", { exact: true }).first();
  await net.fill("12,5");
  t.ok(await net.getAttribute("aria-invalid") === null, "irrigation \"12,5\" accepted");
  await panel.getByLabel("Пландалган сугаттын күнү").fill("2025-08-16");
  const planned = panel.getByLabel("Пландалган таза норма, мм");
  await planned.fill("1 2");
  t.ok(await planned.getAttribute("aria-invalid") === "true", "planned \"1 2\" refused");
  await planned.fill("25");
  await panel.getByRole("button", { name: "Кайра талдоо" }).click();
  const consent = page.getByRole("alertdialog");
  await consent.getByRole("checkbox").check();
  apiLog.length = 0;
  await consent.getByRole("button", { name: "Жөнөтүү жана талдоо" }).click();
  await panel.getByText(/Талдоо: /).waitFor({ timeout: 120000 });
  const wb = JSON.parse(apiLog.find((x) => x.url.endsWith("/water-balance"))?.body ?? "{}");
  t.ok(wb.efficiency === 0.8 && wb.flowLps === 10, `efficiency ${wb.efficiency}, flow ${wb.flowLps}`);
  t.ok(JSON.stringify(wb.irrigationLog) === JSON.stringify({ "2025-08-16": 12.5 }), `irrigation log ${JSON.stringify(wb.irrigationLog)}`);
  t.ok(JSON.stringify(wb.schedules) === JSON.stringify({ your_plan: { "2025-08-16": 25 } }), `schedule ${JSON.stringify(wb.schedules)}`);
  const applied = panel.getByTestId("applied-today");
  t.ok(/Бүгүн сугарылганы: 12,5 мм/.test(await applied.innerText()), `applied line "${(await applied.innerText()).slice(0, 60)}"`);
  const head = (await panel.locator("table thead").allInnerTexts()).join(" | ");
  t.ok(/Кошумча таза суу/.test(head) && /Кошумча насос сааттары/.test(head), "Kyrgyz 'to add' columns");
  const kyRow = await panel.locator("table", { hasText: "Кошумча таза суу" }).innerText();
  t.ok(/12,5 мм сугарылган/.test(kyRow) && !/\d\.\d мм/.test(kyRow), `Kyrgyz delivery text uses decimal commas: "${(kyRow.match(/жок: [^\n]*/) ?? [""])[0].slice(0, 90)}"`);
  const tbl = panel.locator("table", { hasText: "Кошумча таза суу" });
  await tbl.scrollIntoViewIfNeeded();
  await panel.locator('section[aria-label^="Тамыр катмарындагы ным"]').screenshot({ path: path.join(SHOTS, "ky-delivery-table.png") });
  // reload: stored inputs come back unchanged
  // exact: true below, because "planned net depth" contains the same words and is on screen before the saved
  // inputs are read, so .first() could read that empty box instead of the watering (KNOWN_ISSUES T-06)
  await page.reload({ waitUntil: "domcontentloaded" });
  await page.getByRole("button", { name: new RegExp(NAME_A) }).first().click();
  await det.waitFor();
  await det.getByRole("button", { name: "Талааны талдоо" }).click();
  await panel.waitFor();
  t.ok(await panel.getByLabel(/Сугаттын натыйжалуулугу/).inputValue() === "0,8", "efficiency shown as 0,8 after reload");
  t.ok(await panel.getByLabel("Таза норма, мм", { exact: true }).first().inputValue() === "12,5", "irrigation shown as 12,5 after reload");
  t.ok(await panel.getByTestId("applied-today").count() === 1, "stored result shown after reload");
  // language switches show the same numbers
  await panel.getByRole("button", { name: "Талдоону жабуу" }).click();
  await switcher(page).selectOption("en");
  const detEn = page.locator(`section[aria-label="Field ${NAME_A}"]`);
  await detEn.getByRole("button", { name: "Analyze field" }).click();
  const pEn = page.getByRole("dialog", { name: `Analysis of ${NAME_A}` });
  await pEn.waitFor();
  t.ok(await pEn.getByLabel(/Irrigation efficiency/i).inputValue() === "0.8", "English shows 0.8");
  t.ok(await pEn.getByLabel("Net depth in mm", { exact: true }).first().inputValue() === "12.5", "English shows 12.5");
  t.ok(/Already applied today: 12\.5 mm/.test(await pEn.getByTestId("applied-today").innerText()), "English applied line");
  const delivEn = (await pEn.locator("table", { hasText: "Net to add" }).innerText());
  t.note(`English table: ${delivEn.replace(/\s+/g, " ").slice(0, 200)}`);
  await pEn.getByRole("button", { name: /Close analysis/i }).click();
  await switcher(page).selectOption("ru");
  const detRu = page.locator(`section[aria-label="Поле ${NAME_A}"]`);
  await detRu.getByRole("button", { name: "Анализ поля" }).click();
  const pRu = page.getByRole("dialog", { name: `Анализ: ${NAME_A}` });
  await pRu.waitFor();
  const shown = await pRu.getByLabel("Нетто-норма в мм", { exact: true }).first().inputValue(); t.ok(shown === "12,5", `Russian shows 12,5 (read "${shown}")`);
  t.ok(/Уже полито сегодня: 12,5 мм/.test(await pRu.getByTestId("applied-today").innerText()), "Russian applied line");
  await pRu.getByRole("button", { name: /Закрыть анализ/i }).click();
  await switcher(page).selectOption("ky");
});

await check(7, "Keyboard: the switcher is reachable by Tab and operable with arrow keys", async (t) => {
  await page.goto(BASE + "/my-land", { waitUntil: "domcontentloaded" });
  await page.getByRole("heading", { name: "Менин жерим" }).waitFor();
  let reached = false;
  for (let i = 0; i < 40 && !reached; i++) {
    await page.keyboard.press("Tab");
    reached = await page.evaluate(() => document.activeElement?.getAttribute("data-testid") === "language-switcher");
  }
  t.ok(reached, "focus reached the switcher by Tab");
  const ring = await page.evaluate(() => getComputedStyle(document.activeElement).outlineStyle + " " + getComputedStyle(document.activeElement).borderColor);
  t.note(`focus style: ${ring}`);
  await page.keyboard.press("ArrowUp");
  await page.getByRole("heading", { name: "Моя земля" }).waitFor({ timeout: 3000 }).catch(() => {});
  const v = await switcher(page).inputValue();
  t.ok(v === "ru", `ArrowUp moved ky → ${v}`);
  const name = await switcher(page).evaluate((el) => el.labels?.[0]?.textContent);
  t.ok(name === "Язык", `accessible name "${name}"`);
});
await ctx.close();

/* ───────────────────────── layout: widths × languages ───────────────────────── */

const WIDTHS = [320, 375, 390, 768, 1440];
await check(8, "No horizontal overflow or clipped buttons at 320/375/390/768/1440 px in en/ru/ky", async (t) => {
  for (const loc of ["en", "ru", "ky"]) {
    for (const w of WIDTHS) {
      const { ctx: c, page: p } = await newCtx({ viewport: { width: w, height: w < 768 ? 740 : 900 }, hasTouch: w < 1024, isMobile: w < 768 });
      await p.addInitScript((l) => localStorage.setItem("dala.locale", l), loc);
      await p.goto(BASE + "/my-land", { waitUntil: "domcontentloaded" });
      await p.waitForSelector('[data-testid="language-switcher"]');
      await p.waitForFunction((l) => document.documentElement.lang === l, loc);
      if (w < 1024) {
        await chooseFile(p, IMPORT);
        const dlg = p.getByRole("dialog");
        await dlg.waitFor();
        await dlg.locator("button.border-agri, button").last().click();
        await dlg.waitFor({ state: "detached" });
        await p.locator('[aria-expanded]').filter({ has: p.locator("svg") }).last().click().catch(() => {});
        await sleep(500);
      }
      const r = await p.evaluate(() => {
        const doc = document.documentElement;
        const overflowX = doc.scrollWidth - doc.clientWidth;
        const clipped = [...document.querySelectorAll("button, label, select, h1, h2")]
          .filter((el) => el.offsetParent && el.getClientRects().length && !el.closest(".sr-only"))
          .filter((el) => el.scrollWidth > el.clientWidth + 1 && getComputedStyle(el).overflow !== "visible" && !el.classList.contains("truncate"))
          .map((el) => (el.getAttribute("aria-label") || el.textContent || "").trim().slice(0, 30));
        const offscreen = [...document.querySelectorAll("button")]
          .filter((el) => el.offsetParent && el.getClientRects().length)
          .filter((el) => { const b = el.getBoundingClientRect(); return b.width > 0 && (b.right > window.innerWidth + 1 || b.left < -1); })
          .map((el) => (el.getAttribute("aria-label") || el.textContent || "").trim().slice(0, 30));
        return { overflowX, clipped, offscreen };
      });
      const ok = r.overflowX <= 0 && r.clipped.length === 0 && r.offscreen.length === 0;
      t.ok(ok, `${loc}@${w}: overflowX=${r.overflowX}${r.clipped.length ? ` clipped=[${r.clipped.join(" | ")}]` : ""}${r.offscreen.length ? ` offscreen=[${r.offscreen.join(" | ")}]` : ""}`);
      if ((loc === "ky" && (w === 320 || w === 768)) || (loc === "ru" && w === 375)) await p.screenshot({ path: path.join(SHOTS, `${loc}-${w}.png`) });
      await c.close();
    }
  }
});

await check(9, "Page zoom 200% (1440×900 window → 720×450 CSS px) in Russian keeps controls usable", async (t) => {
  const { ctx: c, page: p } = await newCtx({ viewport: { width: 720, height: 450 } });
  await p.addInitScript(() => localStorage.setItem("dala.locale", "ru"));
  await p.goto(BASE + "/my-land", { waitUntil: "domcontentloaded" });
  await p.waitForSelector('[data-testid="language-switcher"]');
  await p.waitForFunction(() => document.documentElement.lang === "ru");
  const r = await p.evaluate(() => ({ overflowX: document.documentElement.scrollWidth - document.documentElement.clientWidth }));
  t.ok(r.overflowX <= 0, `overflowX=${r.overflowX}`);
  t.ok(await p.getByRole("button", { name: "Добавить поле" }).first().isVisible(), "Добавить поле visible");
  await p.screenshot({ path: path.join(SHOTS, "ru-zoom200.png") });
  await c.close();
});

await check(10, "Slow network (≈400 kbit/s, 400 ms RTT): Kyrgyz page usable; bytes recorded", async (t) => {
  const { ctx: c, page: p, errors: errs } = await newCtx({ viewport: { width: 390, height: 780 }, isMobile: true, hasTouch: true });
  const cdp = await c.newCDPSession(p);
  await cdp.send("Network.enable");
  await cdp.send("Network.emulateNetworkConditions", { offline: false, latency: 400, downloadThroughput: 50_000, uploadThroughput: 50_000 });
  let bytes = 0;
  cdp.on("Network.loadingFinished", (e) => { bytes += e.encodedDataLength || 0; });
  await p.addInitScript(() => localStorage.setItem("dala.locale", "ky"));
  const t0 = Date.now();
  await p.goto(BASE + "/my-land", { waitUntil: "domcontentloaded", timeout: 120000 });
  await p.getByRole("button", { name: "Талаа кошуу" }).first().waitFor({ timeout: 120000 });
  const ms = Date.now() - t0;
  t.note(`Add field visible after ${(ms / 1000).toFixed(1)} s; ${(bytes / 1024).toFixed(0)} KB transferred by then (map tiles stubbed)`);
  t.ok(ms < 60000, "usable within 60 s on the throttled link");
  t.ok(errs.length === 0, `no page errors (${errs.length})`);
  await c.close();
});

await check(11, "Phone (390 px) analysis panel in Kyrgyz: inputs fit, consent fits, no sideways scroll", async (t) => {
  const { ctx: c, page: p } = await newCtx({ viewport: { width: 390, height: 780 }, isMobile: true, hasTouch: true });
  await p.addInitScript(() => localStorage.setItem("dala.locale", "ky"));
  await p.goto(BASE + "/my-land", { waitUntil: "domcontentloaded" });
  await p.waitForFunction(() => document.documentElement.lang === "ky");
  await chooseFile(p, IMPORT);
  const dlg = p.getByRole("dialog");
  await dlg.waitFor();
  await dlg.getByRole("button", { name: /талааны импорттоо/ }).click();
  await dlg.waitFor({ state: "detached" });
  await p.locator('[aria-expanded]').last().click().catch(() => {});
  await p.getByRole("button", { name: new RegExp(NAME_A) }).first().click();
  await p.getByRole("button", { name: "Талааны талдоо" }).first().click();
  const panel = p.getByRole("dialog", { name: new RegExp(`${NAME_A}: талдоо`) });
  await panel.waitFor();
  const over = await panel.evaluate((el) => {
    const box = el.firstElementChild.getBoundingClientRect();
    const wide = [...el.querySelectorAll("input, select, button, label, p, h2, h3")].filter((x) => x.getClientRects().length && x.getBoundingClientRect().right > box.right + 1).map((x) => (x.getAttribute("aria-label") || x.textContent || "").trim().slice(0, 30));
    return { wide, sx: el.firstElementChild.scrollWidth - el.firstElementChild.clientWidth };
  });
  t.ok(over.wide.length === 0 && over.sx <= 0, `elements past the right edge: [${over.wide.join(" | ")}], panel overflow ${over.sx}`);
  await p.screenshot({ path: path.join(SHOTS, "ky-analysis-390.png") });
  await panel.getByRole("button", { name: "Талааны талдоо" }).click();
  const consent = p.getByRole("alertdialog");
  await consent.waitFor();
  const cb = await consent.evaluate((el) => { const b = el.firstElementChild.getBoundingClientRect(); return { right: b.right, w: window.innerWidth, sh: el.firstElementChild.scrollHeight, ch: el.firstElementChild.clientHeight, h: window.innerHeight, bottom: b.bottom }; });
  t.ok(cb.right <= cb.w, `consent box inside the screen (${cb.right.toFixed(0)} ≤ ${cb.w})`);
  const sendVisible = await consent.getByRole("button", { name: "Жөнөтүү жана талдоо" }).isVisible();
  t.ok(sendVisible, "send button visible");
  const inView = await consent.getByRole("button", { name: "Жөнөтүү жана талдоо" }).evaluate((b) => { const r = b.getBoundingClientRect(); return r.bottom <= window.innerHeight && r.top >= 0; }).catch(() => false);
  t.note(`send button within the first screen: ${inView}; consent box bottom ${cb.bottom.toFixed(0)} / ${cb.h}`);
  await p.screenshot({ path: path.join(SHOTS, "ky-consent-390.png") });
  await c.close();
});

await browser.close();
const failed = results.filter((r) => !r.ok);
fs.writeFileSync(path.join(TMP, "results.json"), JSON.stringify(results, null, 2));
console.log(`\n${results.length - failed.length}/${results.length} checks passed. Results: ${path.join(TMP, "results.json")}`);
process.exit(failed.length ? 1 : 0);
