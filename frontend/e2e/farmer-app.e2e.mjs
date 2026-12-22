/* The farmer app's packaged files (farmer-app/out), opened the way the phone opens them: from the device, with
   no connection. Every address except the local file server is refused. The fields are fictional.

   This checks the files, not the phone: Playwright WebKit is not an iPhone, and Capacitor is not running. The
   status bar area is emulated, which only Chromium offers, so check 4 measures it there.

     npm run build:farmer-app && npm run test:e2e:farmer-app            (BROWSER=webkit for WebKit) */
import assert from "node:assert/strict";
import { createReadStream, existsSync, statSync } from "node:fs";
import http from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";
import * as pw from "playwright";
import { chooseFile } from "./lib/choose-file.mjs";

const OUT = fileURLToPath(new URL("../farmer-app/out/", import.meta.url));
const engine = process.env.BROWSER ?? "chromium";
assert.ok(["chromium", "webkit"].includes(engine), `BROWSER must be chromium or webkit, got ${engine}`);
assert.ok(existsSync(path.join(OUT, "index.html")), "farmer-app/out is missing: run npm run build:farmer-app first");

// Capacitor asks iOS for a file's type and otherwise sends application/octet-stream. Its own table has no .mjs, so
// this server has none either: a script with that ending would not run here, and might not on a phone.
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".png": "image/png", ".woff2": "font/woff2", ".txt": "text/plain" };
const served = new Set();
const missing = new Set();
const server = http.createServer((req, res) => {
  const name = decodeURIComponent(new URL(req.url, "http://x").pathname);
  const file = path.join(OUT, name === "/" ? "index.html" : name);
  if (!file.startsWith(OUT) || !existsSync(file) || !statSync(file).isFile()) {
    missing.add(name);
    return res.writeHead(404).end();
  }
  served.add(name);
  res.writeHead(200, { "Content-Type": TYPES[path.extname(file)] ?? "application/octet-stream" });
  createReadStream(file).pipe(res);
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const app = `http://127.0.0.1:${server.address().port}`;

const NAME = "Fictional offline field";
const FIELD = JSON.stringify({
  type: "FeatureCollection",
  features: [{ type: "Feature", properties: { name: NAME }, geometry: { type: "Polygon", coordinates: [[[74.35, 42.92], [74.354, 42.92], [74.354, 42.923], [74.35, 42.923], [74.35, 42.92]]] } }],
});

const INSETS = { top: 59, bottom: 34, left: 0, right: 0 }; // an iPhone with a Dynamic Island, upright
const FIELD_COLOURS = [[0xa3, 0xc9, 0x8b], [0xee, 0xf7, 0xe8]]; // the outline and fill of a saved field

/** Pixels of the open map, away from the panel's green button, that have a saved field's colours. */
async function fieldPixels(page) {
  const png = (await page.screenshot({ clip: { x: 0, y: 60, width: 330, height: 540 } })).toString("base64");
  return page.evaluate(async ([b64, colours]) => {
    const img = new Image();
    img.src = `data:image/png;base64,${b64}`;
    await img.decode();
    const c = document.createElement("canvas");
    c.width = img.width;
    c.height = img.height;
    const g = c.getContext("2d");
    g.drawImage(img, 0, 0);
    const d = g.getImageData(0, 0, c.width, c.height).data;
    let n = 0;
    for (let i = 0; i < d.length; i += 4) if (colours.some(([r, gr, b]) => Math.abs(d[i] - r) + Math.abs(d[i + 1] - gr) + Math.abs(d[i + 2] - b) < 40)) n++;
    return n;
  }, [png, FIELD_COLOURS]);
}

/** The panel ignores taps for 450 ms after it appears or moves (MobileSheet in MyLandWorkspace), so a tap can be
    dropped by design. Tap again until the panel says it is open. */
async function expandPanel(page) {
  const collapse = page.getByRole("button", { name: "Collapse panel" });
  for (const end = Date.now() + 15_000; !(await collapse.count()); ) {
    assert.ok(Date.now() < end, "the panel did not open");
    await page.getByRole("button", { name: "Expand panel" }).click({ timeout: 2_000 }).catch(() => undefined);
    await page.waitForTimeout(500);
  }
}

const browser = await pw[engine].launch();
try {
  const ctx = await browser.newContext({ viewport: { width: 393, height: 852 }, hasTouch: true, isMobile: true });
  ctx.setDefaultTimeout(30_000);
  const refused = new Set();
  const dalaCalls = [];
  await ctx.route((u) => u.origin !== app, (r) => {
    const u = new URL(r.request().url());
    refused.add(u.host);
    if (u.pathname.startsWith("/api/")) dalaCalls.push({ path: u.pathname, body: r.request().postData() ?? "" });
    return r.abort("internetdisconnected");
  });
  const errors = [];
  const open = async () => {
    const page = await ctx.newPage();
    page.on("pageerror", (e) => errors.push(e.message));
    if (engine === "chromium") await (await ctx.newCDPSession(page)).send("Emulation.setSafeAreaInsetsOverride", { insets: INSETS });
    await page.goto(app);
    return page;
  };

  let page = await open();
  await chooseFile(page, { name: "field.geojson", mimeType: "application/geo+json", buffer: Buffer.from(FIELD) });
  await page.getByRole("dialog").getByRole("button", { name: /^Import/ }).click();
  await page.getByText("1 field").first().waitFor();
  let pixels = 0;
  for (const end = Date.now() + 20_000; pixels < 300 && Date.now() < end; await page.waitForTimeout(500)) pixels = await fieldPixels(page);
  assert.ok(pixels >= 300, `the field is not drawn on the map (${pixels} pixels in its colours)`);
  console.log(`ok 1 a field can be added with no connection, and the map draws it (${pixels} pixels)`);
  if (process.env.SHOT_DIR) await page.screenshot({ path: path.join(process.env.SHOT_DIR, `farmer-app-map-${engine}.png`) });
  await page.close();

  page = await open();
  await page.getByText("1 field").first().waitFor();
  await expandPanel(page);
  await page.getByRole("button", { name: new RegExp(NAME) }).first().waitFor();
  console.log("ok 2 the field is still there after closing and opening the app with no connection");

  assert.equal(await page.getByRole("link", { name: /Electricity|Methodology|Explore/ }).count(), 0, "a website page is linked from the app");
  assert.equal(await page.getByRole("banner").count(), 0, "the website header is in the app");
  console.log("ok 3 only My Land is in the app");

  if (process.env.SHOT_DIR) await page.screenshot({ path: path.join(process.env.SHOT_DIR, `farmer-app-${engine}.png`) });
  await page.getByRole("button", { name: new RegExp(NAME) }).first().click();
  await page.getByRole("button", { name: "Analyze field" }).first().click();
  const analysis = page.getByRole("dialog", { name: /Fictional/ });
  await analysis.waitFor();
  const inside = async (what, locator) => {
    const box = await locator.boundingBox();
    assert.ok(box.y >= INSETS.top && box.y + box.height <= 852 - INSETS.bottom, `${what} is under the status bar or home bar: ${JSON.stringify(box)}`);
  };
  if (engine === "chromium") {
    await inside("My Land", page.locator(".land-root"));
    await inside("the analysis screen", analysis);
    await inside("Close analysis", analysis.getByRole("button", { name: "Close analysis" }));
  }
  if (process.env.SHOT_DIR) await page.screenshot({ path: path.join(process.env.SHOT_DIR, `farmer-app-analysis-${engine}.png`) });
  console.log(`ok 4 the analysis screen opens${engine === "chromium" ? " clear of the status bar and home bar" : " (status bar not emulated in this engine)"}`);

  await analysis.getByRole("button", { name: "Analyze field" }).click();
  const consent = page.getByRole("alertdialog");
  await consent.waitFor();
  if (engine === "chromium") await inside("the consent question", consent);
  assert.ok(await consent.getByRole("button", { name: "Send and analyze" }).isDisabled(), "sending is possible before agreeing");
  await consent.getByRole("button", { name: "Don't send" }).click();
  await consent.waitFor({ state: "detached" });
  await page.waitForTimeout(1_000);
  assert.deepEqual(dalaCalls, [], "the app called the DALA server before the farmer agreed");
  await analysis.getByRole("button", { name: "Analyze field" }).click();
  await consent.getByRole("checkbox").check();
  await consent.getByRole("button", { name: "Send and analyze" }).click();
  for (const end = Date.now() + 15_000; dalaCalls.length === 0; await page.waitForTimeout(200)) assert.ok(Date.now() < end, "agreeing did not start an analysis");
  assert.ok(dalaCalls.every((c) => !c.body.includes(NAME)), "the field's name was sent");
  console.log("ok 5 nothing goes to DALA until the farmer agrees, and the field's name is not sent");

  assert.deepEqual([...missing], [], "the app asked for files that are not in the package");
  assert.ok(served.has("/geo/vectors.json"), "the map never loaded the region borders");
  assert.ok([...served].some((n) => n.includes("maplibre-gl-worker")), "the map never loaded its worker");
  assert.deepEqual(errors, []);
  console.log("ok 6 every file the app asked for is in the package, no page errors");
  console.log(`farmer-app: 6/6 passed (${engine}; refused: ${[...refused].join(", ") || "nothing"})`);
} finally {
  await browser.close();
  server.close();
}
