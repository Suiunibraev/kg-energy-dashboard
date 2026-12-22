#!/usr/bin/env node
/**
 * Automated accessibility scan (axe-core, WCAG 2.0/2.1 A and AA rules) of the main My Land and field
 * analysis states in English, Russian and Kyrgyz, desktop and phone.
 *
 *   python scripts/fieldanalysis/fixture_backend.py --port 8000 &
 *   (cd frontend && npx next start -p 3200) &
 *   node frontend/e2e/a11y.e2e.mjs            # exits non-zero on any serious or critical violation
 *
 * Automated rules find roughly a third of accessibility problems; this is not a substitute for a screen-reader
 * or keyboard review by a person. Map canvas content is out of scope (tiles are stubbed). Fields are fictional.
 */
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
import { chooseFile } from "./lib/choose-file.mjs";

const require = createRequire(import.meta.url);
let playwright;
try { playwright = require("playwright"); } catch { playwright = require("/opt/node-tools/node_modules/playwright"); }
const AXE = fs.readFileSync(require.resolve("axe-core/axe.min.js"), "utf8");
const BASE = (process.env.BASE_URL || "http://localhost:3200").replace(/\/$/, "");
const NOW = new Date("2025-08-16T04:00:00Z");
const TMP = fs.mkdtempSync(path.join(process.env.TMPDIR || "/tmp", "a11y-e2e-"));
const IMPORT = path.join(TMP, "fields.geojson");
const FIELD_A = [[74.63428, 42.811974], [74.639172, 42.811989], [74.639159, 42.814241], [74.634267, 42.814225], [74.63428, 42.811974]];
fs.writeFileSync(IMPORT, JSON.stringify({ type: "FeatureCollection", features: [
  { type: "Feature", properties: { name: "Test field A", crop: "maize", plantingDate: "2025-05-01" }, geometry: { type: "Polygon", coordinates: [FIELD_A] } }] }));
const STYLE = { version: 8, sources: {}, layers: [{ id: "bg", type: "background", paint: { "background-color": "#6b7a5a" } }] };

const browser = await playwright.chromium.launch({ args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
const report = [];

async function ctxFor(viewport, locale) {
  const ctx = await browser.newContext({ viewport, deviceScaleFactor: 1, timezoneId: "Asia/Bishkek" });
  await ctx.route("https://tiles.maps.eox.at/**", (r) => r.fulfill({ status: 404, body: "" }));
  await ctx.route("https://tiles.openfreemap.org/**", (r) => r.request().url().includes("/styles/")
    ? r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(STYLE), headers: { "access-control-allow-origin": "*" } })
    : r.fulfill({ status: 404, body: "" }));
  await ctx.route("https://nominatim.openstreetmap.org/**", (r) => r.fulfill({ status: 200, contentType: "application/json", body: "[]" }));
  await ctx.addInitScript((loc) => { try { localStorage.setItem("dala.locale", loc); } catch {} }, locale);
  const page = await ctx.newPage();
  await page.clock.setFixedTime(NOW);
  page.setDefaultTimeout(30000);
  return { ctx, page };
}

async function scan(page, state) {
  await page.addScriptTag({ content: AXE });
  const res = await page.evaluate(async () => {
    const r = await axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] }, resultTypes: ["violations"] });
    return r.violations.map((v) => ({ id: v.id, impact: v.impact, help: v.help, nodes: v.nodes.length, targets: v.nodes.slice(0, 4).map((n) => `${n.target.join(" ")} ${n.any?.[0]?.data?.contrastRatio ? `(${n.any[0].data.fgColor} on ${n.any[0].data.bgColor} = ${n.any[0].data.contrastRatio})` : ""}`) }));
  });
  report.push({ state, violations: res });
  const bad = res.filter((v) => v.impact === "serious" || v.impact === "critical");
  console.log(`${bad.length ? "FAIL" : "PASS"} ${state} — ${res.length ? res.map((v) => `${v.id}(${v.impact}, ${v.nodes})`).join(", ") : "no violations"}`);
  if (process.env.A11Y_VERBOSE) for (const v of res) console.log(`   ${v.id}: ${v.targets.join(" | ")}`);
}

for (const [locale, viewport, label] of [["en", { width: 1440, height: 900 }, "desktop"], ["ky", { width: 1440, height: 900 }, "desktop"], ["ru", { width: 390, height: 780 }, "phone"]]) {
  const { ctx, page } = await ctxFor(viewport, locale);
  await page.goto(BASE + "/", { waitUntil: "networkidle" });
  await scan(page, `${locale} ${label}: home`);
  await page.goto(BASE + "/my-land", { waitUntil: "domcontentloaded" });
  await page.waitForFunction((l) => document.documentElement.lang === l, locale);
  await page.waitForTimeout(1500);
  await scan(page, `${locale} ${label}: My Land empty`);
  await chooseFile(page, IMPORT);
  const dlg = page.getByRole("dialog");
  await dlg.waitFor();
  await scan(page, `${locale} ${label}: import dialog`);
  await dlg.getByRole("button").filter({ hasNotText: /cancel|отмена|жокко/i }).last().click();
  await dlg.waitFor({ state: "detached" });
  await page.waitForTimeout(800);
  await scan(page, `${locale} ${label}: field saved`);
  if (viewport.width < 768) await page.locator("[aria-expanded]").last().click().catch(() => {});
  await page.getByRole("button", { name: /Test field A/ }).first().click();
  await page.waitForTimeout(800);
  await scan(page, `${locale} ${label}: field details`);
  const analyze = page.getByRole("button", { name: /Analyze field|Анализ поля|Талааны талдоо/ }).first();
  if (await analyze.isVisible().catch(() => false)) {
    await analyze.click();
    const panel = page.getByRole("dialog").last();
    await panel.waitFor();
    await scan(page, `${locale} ${label}: analysis panel`);
    await panel.getByRole("button", { name: /Analyze field|Анализ поля|Талааны талдоо/ }).click();
    const consent = page.getByRole("alertdialog");
    await consent.waitFor();
    await scan(page, `${locale} ${label}: consent`);
    await consent.getByRole("checkbox").check();
    await consent.getByRole("button").last().click();
    await page.getByText(/Analysed |Анализ от |Талдоо: /).first().waitFor({ timeout: 120000 });
    await page.waitForTimeout(1000);
    await scan(page, `${locale} ${label}: analysis results`);
    // known start, flow, a watering today and a plan: the per-day delivery table and notices
    await panel.locator('select:has(option[value="depletion"])').selectOption("depletion");
    const efficiency = panel.getByLabel(/^(Irrigation efficiency|КПД полива|Сугаттын натыйжалуулугу)/);
    await efficiency.fill("7");
    await scan(page, `${locale} ${label}: wrong value marked`);
    await efficiency.fill(locale === "en" ? "0.8" : "0,8");
    await panel.getByLabel(/\((L\/s|л\/с)\)/).fill("10");
    await panel.getByRole("button", { name: /Add a watering|Добавить полив|Сугат кошуу/ }).click();
    await panel.locator("input[type='date']").last().fill("2025-08-16");
    // a watering counts, and lets the run start, only once its depth is entered
    await panel.getByLabel(/^(Net depth in mm|Нетто-норма в мм|Таза норма, мм)$/).first().fill("30");
    await panel.getByRole("button", { name: /Analy[sz]e again|Анализировать снова|Повторить анализ|Кайра талдоо/ }).click();
    await page.getByRole("alertdialog").getByRole("checkbox").check();
    await page.getByRole("alertdialog").getByRole("button").last().click();
    await page.getByTestId("applied-today").waitFor({ timeout: 120000 });
    await page.waitForTimeout(800);
    await scan(page, `${locale} ${label}: delivery table`);
  } else {
    report.push({ state: `${locale} ${label}: analysis`, skipped: "Analyze button not visible" });
    console.log(`SKIP ${locale} ${label}: analysis (button not visible)`);
  }
  await ctx.close();
}
await browser.close();
const out = path.join(TMP, "a11y.json");
fs.writeFileSync(out, JSON.stringify(report, null, 1));
const serious = report.flatMap((r) => (r.violations || []).filter((v) => v.impact === "serious" || v.impact === "critical"));
console.log(`\n${report.length} states scanned; ${serious.length} serious/critical rule failures. Details: ${out}`);
process.exit(serious.length ? 1 : 0);
