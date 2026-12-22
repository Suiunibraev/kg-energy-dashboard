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
// The points are skipped and listed, which makes the import dialog taller than a phone held sideways.
const FIELD = JSON.stringify({
  type: "FeatureCollection",
  features: [{ type: "Feature", properties: { name: NAME }, geometry: { type: "Polygon", coordinates: [[[74.35, 42.92], [74.354, 42.92], [74.354, 42.923], [74.35, 42.923], [74.35, 42.92]]] } },
    ...[1, 2, 3, 4, 5, 6, 7, 8].map((n) => ({ type: "Feature", properties: { name: `Point ${n}` }, geometry: { type: "Point", coordinates: [74.35 + n / 1000, 42.93] } })),
  ],
});

// An iPhone with a Dynamic Island: the edges its bars and rounded corners cover.
const UPRIGHT = { name: "upright", size: { width: 393, height: 852 }, insets: { top: 59, bottom: 34, left: 0, right: 0 } };
const SIDEWAYS = { name: "sideways", size: { width: 852, height: 393 }, insets: { top: 0, bottom: 21, left: 59, right: 59 } };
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
  const refused = new Set();
  const dalaCalls = [];
  const errors = [];
  /** A phone with no connection: every address except the package is refused. */
  const phone = async () => {
    const ctx = await browser.newContext({ viewport: UPRIGHT.size, hasTouch: true, isMobile: true });
    ctx.setDefaultTimeout(30_000);
    await ctx.route((u) => u.origin !== app, (r) => {
      const u = new URL(r.request().url());
      refused.add(u.host);
      if (u.pathname.startsWith("/api/")) dalaCalls.push({ path: u.pathname, body: r.request().postData() ?? "" });
      return r.abort("internetdisconnected");
    });
    return ctx;
  };
  /** Only Chromium can emulate the bars. */
  const hold = async (page, way) => {
    if (engine !== "chromium") return;
    await page.setViewportSize(way.size);
    const cdp = await page.context().newCDPSession(page);
    await cdp.send("Emulation.setSafeAreaInsetsOverride", { insets: way.insets });
  };
  const open = async (ctx) => {
    const page = await ctx.newPage();
    page.on("pageerror", (e) => errors.push(e.message));
    await hold(page, UPRIGHT);
    await page.goto(app);
    return page;
  };
  const inside = async (what, locator, { name, size, insets: i }) => {
    const b = await locator.boundingBox();
    const ok = b && b.x >= i.left - 0.5 && b.y >= i.top - 0.5 && b.x + b.width <= size.width - i.right + 0.5 && b.y + b.height <= size.height - i.bottom + 0.5;
    assert.ok(ok, `${name}: ${what} is under the status bar, notch or home bar: ${JSON.stringify(b)}`);
  };
  /** The box, and each of its buttons once scrolled to, clear of the bars both ways up. */
  const clearOfBars = async (page, what, box, buttons) => {
    if (engine !== "chromium") return;
    for (const way of [SIDEWAYS, UPRIGHT]) {
      await hold(page, way);
      await page.waitForTimeout(500); // panels and dialogs animate for up to 350 ms
      if (process.env.SHOT_DIR) await page.screenshot({ path: path.join(process.env.SHOT_DIR, `farmer-app-${what.replaceAll(" ", "-")}-${way.name}.png`) });
      await inside(what, box, way);
      const all = buttons ? await buttons.all() : [];
      assert.ok(!buttons || all.length, `no buttons found in ${what}`);
      for (const b of all) {
        await b.scrollIntoViewIfNeeded();
        await inside(`${what}, button ${(await b.getAttribute("aria-label")) ?? (await b.innerText())}`, b, way);
      }
    }
  };
  const addField = async (page) => {
    await chooseFile(page, { name: "field.geojson", mimeType: "application/geo+json", buffer: Buffer.from(FIELD) });
    const dialog = page.getByRole("dialog");
    await dialog.waitFor();
    await clearOfBars(page, "import", dialog, dialog.getByRole("button"));
    await dialog.getByRole("button", { name: /^Import/ }).click();
    await page.getByText("1 field").first().waitFor();
    let pixels = 0;
    for (const end = Date.now() + 20_000; pixels < 300 && Date.now() < end; await page.waitForTimeout(500)) pixels = await fieldPixels(page);
    assert.ok(pixels >= 300, `the field is not drawn on the map (${pixels} pixels in its colours)`);
    return pixels;
  };

  const ctx = await phone();
  let page = await open(ctx);
  const drawn = await addField(page);
  if (process.env.SHOT_DIR) await page.screenshot({ path: path.join(process.env.SHOT_DIR, `farmer-app-map-${engine}.png`) });
  await page.close();
  // MapLibre loads its worker another way when the page's origin and its files' origin do not compare equal. A URL
  // parser may say "null" for the app's capacitor://localhost, so the field must be drawn that way too.
  const other = await phone();
  await other.addInitScript(() => Object.defineProperty(globalThis, "origin", { value: "capacitor://localhost", configurable: true }));
  // Stand-ins for the phone's own file and share functions, reached through the real Capacitor library.
  await other.addInitScript(() => {
    const phone = (globalThis.__phone = { files: {}, shared: [], downloads: 0, opened: 0, answer: "done" });
    const native = {
      Filesystem: {
        writeFile: async ({ path, data, directory }) => { phone.files[`${directory}/${path}`] = data; return { uri: `file:///${directory}/${path}` }; },
        deleteFile: async ({ path, directory }) => { delete phone.files[`${directory}/${path}`]; },
      },
      Share: { share: async ({ files }) => {
        phone.opened += 1;
        await new Promise((done) => setTimeout(done, 500)); // the farmer takes a moment in the share window
        if (phone.answer !== "done") throw new Error(phone.answer);
        phone.shared.push(phone.files[files[0].replace("file:///", "")]);
        return {};
      } },
    };
    // What Capacitor's iPhone side puts on the page before the app's scripts run.
    Object.defineProperty(globalThis, "webkit", { value: { messageHandlers: { bridge: {} } }, configurable: true });
    globalThis.Capacitor = {
      PluginHeaders: Object.entries(native).map(([name, m]) => ({ name, methods: Object.keys(m).map((k) => ({ name: k, rtype: "promise" })) })),
      nativePromise: (plugin, method, options) => native[plugin][method](options),
    };
    document.addEventListener("click", (e) => { if (e.target.closest?.("a[download]")) phone.downloads += 1; }, true);
  });
  const appPage = await open(other);
  const drawnAsApp = await addField(appPage);
  await expandPanel(appPage);
  const exportAs = async (answer, says) => {
    await appPage.evaluate((a) => { globalThis.__phone.answer = a; }, answer);
    await appPage.getByRole("button", { name: "Export all" }).click();
    if (says) await appPage.getByText(says).waitFor({ timeout: 5_000 });
    else await appPage.waitForTimeout(1_000);
  };
  // Closing the share window comes first, so a message from another export cannot be mistaken for this one's.
  await exportAs("Share canceled", null);
  assert.equal(await appPage.getByText(/Exported 1 field|was not saved/).count(), 0, "closing the share window was reported as an export or a failure");
  await exportAs("Error sharing item", "The file was not saved");
  assert.equal(await appPage.getByText("Exported 1 field").count(), 0, "a failed export was reported as done");
  await exportAs("done", "Exported 1 field");
  // Two quick taps share one file name, so a second export would fail and delete the copy the first is sharing.
  const before = await appPage.evaluate(() => globalThis.__phone.opened);
  await appPage.getByRole("button", { name: "Export all" }).evaluate((b) => { b.click(); b.click(); });
  await appPage.waitForTimeout(1_500);
  assert.equal(await appPage.evaluate(() => globalThis.__phone.opened) - before, 1, "a second tap on Export opened a second share window");
  const phoneNow = await appPage.evaluate(() => globalThis.__phone);
  assert.equal(phoneNow.downloads, 0, "the app used a download link, which does nothing on the phone");
  assert.equal(JSON.parse(phoneNow.shared[0]).features[0].properties.name, NAME);
  assert.deepEqual(phoneNow.files, {}, "a copy of the field was left behind");
  await other.close();
  console.log(`ok 1 a field can be added with no connection, and the map draws it (${drawn} pixels; ${drawnAsApp} with the app's origin)`);

  page = await open(ctx);
  await page.getByText("1 field").first().waitFor();
  await expandPanel(page);
  const field = page.getByRole("button", { name: new RegExp(NAME) }).first();
  await field.waitFor();
  console.log("ok 2 the field is still there after closing and opening the app with no connection");

  assert.equal(await page.getByRole("link", { name: /Electricity|Methodology|Explore/ }).count(), 0, "a website page is linked from the app");
  assert.equal(await page.getByRole("banner").count(), 0, "the website header is in the app");
  console.log("ok 3 only My Land is in the app");

  await clearOfBars(page, "My Land", page.locator(".land-root"));
  await page.getByRole("button", { name: /^Delete/ }).first().click();
  const remove = page.getByRole("dialog", { name: /^Delete/ });
  await remove.waitFor();
  await clearOfBars(page, "delete", remove, remove.getByRole("button"));
  await remove.getByRole("button", { name: "Keep it" }).click();
  await field.click();
  await page.getByRole("button", { name: "Analyze field" }).first().click();
  const analysis = page.getByRole("dialog", { name: /Fictional/ });
  await analysis.waitFor();
  await clearOfBars(page, "analysis", analysis, analysis.locator("header").getByRole("button"));
  await analysis.getByRole("button", { name: "Analyze field" }).click();
  const consent = page.getByRole("alertdialog");
  await consent.waitFor();
  await clearOfBars(page, "consent", consent.locator("> div"), consent.getByRole("button"));
  console.log(`ok 4 the import, delete, analysis and consent dialogs open${engine === "chromium" ? " clear of the phone's bars, upright and sideways" : " (the phone's bars are not emulated in this engine)"}`);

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

  // The rest of this run is offline too: what the farmer typed and the last good result must survive it (APP-02).
  const analysisRecord = () => page.evaluate(() => new Promise((done, fail) => {
    const req = indexedDB.open("dala-analysis");
    req.onerror = () => fail(req.error);
    req.onsuccess = () => {
      const all = req.result.transaction("byField").objectStore("byField").getAll();
      all.onsuccess = () => { req.result.close(); done(all.result[0]); };
    };
  }));
  const openAnalysis = async () => {
    await page.close();
    page = await open(ctx);
    await page.getByText("1 field").first().waitFor();
    await expandPanel(page);
    await page.getByRole("button", { name: new RegExp(NAME) }).first().click();
    await page.getByRole("button", { name: "Analyze field" }).first().click();
    return page.getByRole("dialog", { name: /Fictional/ });
  };
  let panel = await openAnalysis();
  await panel.getByRole("button", { name: "+ Add a watering" }).click();
  await panel.getByLabel("Net depth in mm", { exact: true }).fill("37");
  await page.waitForTimeout(500);
  panel = await openAnalysis();
  await panel.getByLabel("Net depth in mm", { exact: true }).waitFor({ timeout: 5_000 }).catch(() => assert.fail("a watering typed offline was lost when the app was closed"));
  assert.equal(await panel.getByLabel("Net depth in mm", { exact: true }).inputValue(), "37");
  // Stand-in for a result from a day with signal; SYNTHETIC.
  await page.evaluate(() => new Promise((done, fail) => {
    const req = indexedDB.open("dala-analysis");
    req.onsuccess = () => {
      const tx = req.result.transaction("byField", "readwrite");
      const all = tx.objectStore("byField").getAll();
      all.onsuccess = () => {
        const failed = { status: "error", code: "network" };
        const result = { fieldId: all.result[0].fieldId, inputsHash: "synthetic", createdAt: "2026-12-01T00:00:00.000Z", observations: failed, history: failed, weather: failed, balance: failed, soil: { status: "ok", data: { synthetic: true } } };
        tx.objectStore("byField").put({ ...all.result[0], result });
      };
      tx.oncomplete = () => { req.result.close(); done(); };
      tx.onerror = () => fail(tx.error);
    };
  }));
  panel = await openAnalysis();
  await panel.getByRole("button", { name: /^Analyze/ }).click();
  await page.getByRole("alertdialog").getByRole("checkbox").check();
  await page.getByRole("alertdialog").getByRole("button", { name: "Send and analyze" }).click();
  await panel.getByRole("button", { name: "Cancel" }).waitFor({ state: "detached", timeout: 60_000 });
  await page.waitForTimeout(1_000);
  const kept = await analysisRecord();
  assert.equal(kept.result?.soil?.data?.synthetic, true, "an analysis run offline replaced the saved result");
  assert.equal(kept.inputs?.irrigationLog?.[0]?.netMm, 37, "an analysis run offline lost the watering");
  console.log("ok 6 a watering typed offline is kept, and an offline analysis does not replace the saved result");

  console.log("ok 7 an export goes to the phone's share window, and is reported as done only when it is");

  assert.deepEqual([...missing], [], "the app asked for files that are not in the package");
  assert.ok(served.has("/geo/vectors.json"), "the map never loaded the region borders");
  assert.ok([...served].some((n) => n.includes("maplibre-gl-worker")), "the map never loaded its worker");
  assert.deepEqual(errors, []);
  console.log("ok 8 every file the app asked for is in the package, no page errors");
  console.log(`farmer-app: 8/8 passed (${engine}; refused: ${[...refused].join(", ") || "nothing"})`);
} finally {
  await browser.close();
  server.close();
}
