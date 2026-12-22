/* The farmer app's packaged files (farmer-app/out), opened the way the phone opens them: from the device, with
   no connection. Every address except the local file server is refused. The field is fictional.

   This checks the files, not the phone: Playwright WebKit is not an iPhone, and Capacitor is not running.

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

const TYPES = { ".html": "text/html", ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".json": "application/json", ".png": "image/png", ".woff2": "font/woff2", ".txt": "text/plain" };
const server = http.createServer((req, res) => {
  const name = decodeURIComponent(new URL(req.url, "http://x").pathname);
  const file = path.join(OUT, name === "/" ? "index.html" : name);
  if (!file.startsWith(OUT) || !existsSync(file) || !statSync(file).isFile()) return res.writeHead(404).end();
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

const browser = await pw[engine].launch();
try {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
  ctx.setDefaultTimeout(30_000);
  const refused = new Set();
  await ctx.route((u) => u.origin !== app, (r) => {
    const u = new URL(r.request().url());
    refused.add(u.host + (u.pathname.startsWith("/api/") ? u.pathname : ""));
    return r.abort("internetdisconnected");
  });
  const errors = [];
  const open = async () => {
    const page = await ctx.newPage();
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto(app);
    return page;
  };

  let page = await open();
  await chooseFile(page, { name: "field.geojson", mimeType: "application/geo+json", buffer: Buffer.from(FIELD) });
  await page.getByRole("dialog").getByRole("button", { name: /^Import/ }).click();
  await page.getByText("1 field").first().waitFor();
  console.log("ok 1 a field can be added with no connection");
  await page.close();

  page = await open();
  await page.getByText("1 field").first().waitFor();
  const expand = page.getByRole("button", { name: "Expand panel" });
  if (await expand.count()) await expand.click();
  await page.getByRole("button", { name: new RegExp(NAME) }).first().waitFor();
  console.log("ok 2 the field is still there after closing and opening the app with no connection");

  assert.equal(await page.getByRole("link", { name: /Electricity|Methodology|Explore/ }).count(), 0, "a website page is linked from the app");
  assert.equal(await page.getByRole("banner").count(), 0, "the website header is in the app");
  assert.deepEqual([...refused].filter((h) => h.includes("/api/")), [], "the app called the DALA server without the farmer asking");
  assert.deepEqual(errors, []);
  console.log("ok 3 only My Land is in the app, nothing was sent to DALA, no page errors");
  if (process.env.SHOT_DIR) await page.screenshot({ path: path.join(process.env.SHOT_DIR, `farmer-app-${engine}.png`) });
  console.log(`farmer-app: 3/3 passed (${engine}; refused: ${[...refused].join(", ") || "nothing"})`);
} finally {
  await browser.close();
  server.close();
}
