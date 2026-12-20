#!/usr/bin/env node
/**
 * Browser smoke test runner (local and CI). Starts the fixture backend and the built frontend on loopback,
 * waits for both with a bounded timeout, runs one existing Playwright suite, then shuts everything down.
 *
 *   cd frontend && npm ci && npx playwright install chromium     # once
 *   npm run build                                                # BACKEND_URL unset or loopback
 *   npm run test:e2e:smoke                                       # = node e2e/run-smoke.mjs
 *
 * Options (environment):
 *   BROWSER=webkit            run the suite in Playwright WebKit (not Safari, not a physical iPhone)
 *   SMOKE_SUITE=<file>        suite in frontend/e2e (default field-analysis.e2e.mjs). Any of the suites can be
 *                             run this way; their own options (QA_NO_SHIM, ONLY, STEPS, SEED, HEADFUL,
 *                             A11Y_VERBOSE) are passed through. my-land needs SMOKE_SUITE_MS=1500000.
 *   SMOKE_BACKEND_PORT=8000   SMOKE_FRONTEND_PORT=3200
 *   SMOKE_READY_MS=90000      readiness budget per server
 *   SMOKE_SUITE_MS=600000     time budget for the suite
 *   SHOT_DIR=<dir>            screenshots (default: a new scratch directory, never docs/screenshots)
 *   PYTHON=python3            interpreter for the fixture backend
 *   DEBUG=pw:api              Playwright's own call log with timestamps, passed to the suite (add ,pw:browser
 *                             for the browser's stderr). Use it to see which step is slow on a CI runner.
 *   E2E_SLOW_JS_MS=1500       field-analysis suite only: delay the app's scripts, so hydration finishes late as on
 *                             a slow runner (KNOWN_ISSUES T-08). A regression aid, never set in CI.
 *
 * Safety:
 *   - Refuses to run unless the build forwards /api/v1 to this runner's loopback backend, so a build made
 *     with a production BACKEND_URL can never be exercised.
 *   - Refuses to start if either port is already in use (a stale server would give false results). It never
 *     stops a process it did not start: on exit it signals only the process groups of its own children.
 *   - Writes only to a new scratch directory (or SHOT_DIR). It does not touch the working tree.
 *   - Child processes get a minimal environment: no tokens or deployment variables are passed on. The
 *     backend's outbound HTTP is pointed at a closed loopback port, so no provider can be reached.
 *   - The suite runs with E2E_LOCAL_ONLY=1: any browser request to a non-loopback host that the suite does
 *     not stub is blocked and fails the run.
 *
 * Inputs are fixtures: satellite values are synthetic, weather and soil are recorded responses for a
 * fictional point, map tiles are stubs. A pass says nothing about live providers or field accuracy.
 * Exit code: the suite's exit code; 2 for a refused or failed setup; 3 for a timeout.
 */
import { spawn } from "node:child_process";
import fs from "node:fs";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const FRONTEND = path.resolve(HERE, "..");
const REPO = path.resolve(FRONTEND, "..");
const HOST = "127.0.0.1";
const int = (name, dflt) => {
  const v = Number(process.env[name] ?? dflt);
  if (!Number.isInteger(v) || v <= 0) {
    console.error(`[smoke] ${name} must be a positive integer`);
    process.exit(2);
  }
  return v;
};
const BACK_PORT = int("SMOKE_BACKEND_PORT", 8000);
const FRONT_PORT = int("SMOKE_FRONTEND_PORT", 3200);
const READY_MS = int("SMOKE_READY_MS", 90000);
const SUITE_MS = int("SMOKE_SUITE_MS", 600000);
const SUITE = path.basename(process.env.SMOKE_SUITE || "field-analysis.e2e.mjs");
const PYTHON = process.env.PYTHON || "python3";
const BACKEND = `http://${HOST}:${BACK_PORT}`;
const BASE = `http://${HOST}:${FRONT_PORT}`;

const children = [];
let stopping = false;

function log(msg) {
  console.log(`[smoke] ${msg}`);
}

function fail(code, msg) {
  console.error(`[smoke] ${msg}`);
  process.exitCode = code;
  throw Object.assign(new Error(msg), { smokeExit: code });
}

/** Only what the children need. Tokens, deployment and DALA_* variables are deliberately not passed on. */
function baseEnv(extra = {}) {
  const env = {};
  for (const k of ["PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "PLAYWRIGHT_BROWSERS_PATH", "VIRTUAL_ENV", "pythonLocation", "LD_LIBRARY_PATH"]) {
    if (process.env[k]) env[k] = process.env[k];
  }
  return { ...env, ...extra };
}

/** Options that belong to the suites themselves. Nothing else from the caller's environment is passed on. */
function suiteOptions() {
  const out = {};
  for (const k of ["BROWSER", "QA_NO_SHIM", "ONLY", "STEPS", "SEED", "HEADFUL", "A11Y_VERBOSE", "DEBUG", "E2E_SLOW_JS_MS"]) {
    if (process.env[k]) out[k] = process.env[k];
  }
  return out;
}

function portFree(port) {
  return new Promise((resolve) => {
    const s = net.createServer();
    s.once("error", () => resolve(false));
    s.once("listening", () => s.close(() => resolve(true)));
    s.listen(port, HOST);
  });
}

function start(name, cmd, args, opts) {
  const child = spawn(cmd, args, { stdio: ["ignore", "pipe", "pipe"], detached: true, ...opts });
  const tail = [];
  const keep = (d) => {
    tail.push(...String(d).split("\n").filter(Boolean));
    while (tail.length > 40) tail.shift();
  };
  child.stdout?.on("data", keep);
  child.stderr?.on("data", keep);
  const entry = { name, child, tail, exited: false };
  child.on("exit", (code, signal) => {
    entry.exited = true;
    entry.code = code;
    entry.signal = signal;
  });
  child.on("error", (e) => {
    entry.exited = true;
    tail.push(`spawn error: ${e.message}`);
  });
  children.push(entry);
  return entry;
}

async function waitFor(entry, url, accept) {
  const deadline = Date.now() + READY_MS;
  let last = "no response";
  while (Date.now() < deadline) {
    if (entry.exited) fail(2, `${entry.name} exited before it was ready (code ${entry.code}):\n${entry.tail.join("\n")}`);
    try {
      const r = await fetch(url, { signal: AbortSignal.timeout(3000) });
      const body = await r.text();
      if (r.ok && accept(body)) return;
      last = `HTTP ${r.status}`;
    } catch (e) {
      last = String(e?.cause?.code ?? e?.name ?? e);
    }
    await new Promise((r) => setTimeout(r, 500));
  }
  fail(3, `${entry.name} not ready at ${url} after ${READY_MS} ms (last: ${last}):\n${entry.tail.join("\n")}`);
}

function killGroup(entry, signal) {
  if (entry.exited) return;
  try {
    process.kill(-entry.child.pid, signal);
  } catch {
    try { entry.child.kill(signal); } catch { /* already gone */ }
  }
}

async function shutdown() {
  if (stopping) return;
  stopping = true;
  for (const e of children) killGroup(e, "SIGTERM");
  const deadline = Date.now() + 5000;
  while (children.some((e) => !e.exited) && Date.now() < deadline) await new Promise((r) => setTimeout(r, 100));
  for (const e of children) killGroup(e, "SIGKILL");
}

/** The build bakes the /api/v1 rewrite in. Refuse anything that does not point at this runner's backend. */
function checkBuild() {
  const manifest = path.join(FRONTEND, ".next", "routes-manifest.json");
  if (!fs.existsSync(manifest)) fail(2, "no production build found: run `npm run build` in frontend/ first");
  const rw = JSON.parse(fs.readFileSync(manifest, "utf8")).rewrites;
  const all = Array.isArray(rw) ? rw : [...(rw?.beforeFiles ?? []), ...(rw?.afterFiles ?? []), ...(rw?.fallback ?? [])];
  const api = all.filter((r) => String(r.source).startsWith("/api/v1"));
  if (!api.length) fail(2, "the build has no /api/v1 rewrite; cannot prove the API is local");
  for (const r of api) {
    let u;
    try { u = new URL(r.destination); } catch { fail(2, `unreadable rewrite destination: ${r.destination}`); }
    const local = ["127.0.0.1", "localhost", "[::1]"].includes(u.hostname);
    if (!local || Number(u.port) !== BACK_PORT) {
      fail(2, `the build forwards /api/v1 to ${u.origin}, not to ${BACKEND}. Rebuild with BACKEND_URL unset or BACKEND_URL=${BACKEND}. Refusing to run.`);
    }
  }
}

async function main() {
  if (!fs.existsSync(path.join(HERE, SUITE))) fail(2, `suite not found: frontend/e2e/${SUITE}`);
  if (process.env.E2E_SLOW_JS_MS && SUITE !== "field-analysis.e2e.mjs") {
    fail(2, `E2E_SLOW_JS_MS only works with field-analysis.e2e.mjs; ${SUITE} would ignore it and look as if it passed when slow`);
  }
  if (process.env.NEXT_PUBLIC_API_URL) fail(2, "NEXT_PUBLIC_API_URL is set; the smoke test only runs against the same-origin local API");
  checkBuild();
  for (const p of [BACK_PORT, FRONT_PORT]) {
    if (!(await portFree(p))) fail(2, `port ${p} is already in use by a process this run did not start. Leave it alone unless it is yours; use SMOKE_FRONTEND_PORT for another frontend port (another backend port also needs a rebuild with BACKEND_URL)`);
  }
  const shots = process.env.SHOT_DIR || fs.mkdtempSync(path.join(os.tmpdir(), "dala-smoke-"));
  log(`suite ${SUITE}, browser ${process.env.BROWSER === "webkit" ? "webkit" : "chromium"}, output ${shots}`);

  // A closed loopback port as proxy: any outbound call from the backend fails at once and takes its fallback path.
  const closed = `http://${HOST}:9`;
  const backend = start("fixture backend", PYTHON, [path.join(REPO, "scripts", "fieldanalysis", "fixture_backend.py"), "--port", String(BACK_PORT)], {
    cwd: REPO,
    env: baseEnv({ HTTP_PROXY: closed, HTTPS_PROXY: closed, http_proxy: closed, https_proxy: closed, NO_PROXY: "127.0.0.1,localhost", no_proxy: "127.0.0.1,localhost", PYTHONDONTWRITEBYTECODE: "1" }),
  });
  await waitFor(backend, `${BACKEND}/health`, (b) => b.includes('"ok"'));
  log(`fixture backend ready on ${BACKEND}`);

  const nextBin = path.join(FRONTEND, "node_modules", "next", "dist", "bin", "next");
  const web = start("frontend", process.execPath, [nextBin, "start", "-p", String(FRONT_PORT), "-H", HOST], {
    cwd: FRONTEND,
    env: baseEnv({ NODE_ENV: "production", NEXT_TELEMETRY_DISABLED: "1" }),
  });
  // Ready means: the page is served and the API answers through the frontend's own rewrite.
  await waitFor(web, `${BASE}/my-land`, (b) => b.includes("<html"));
  await waitFor(web, `${BASE}/api/v1/fields/analysis/status`, (b) => b.includes("waterBalanceSchema"));
  log(`frontend ready on ${BASE}, API reachable through the rewrite`);

  const suite = start("suite", process.execPath, [path.join(HERE, SUITE)], {
    cwd: FRONTEND,
    stdio: ["ignore", "inherit", "inherit"],
    env: baseEnv({ BASE_URL: BASE, SHOT_DIR: shots, E2E_LOCAL_ONLY: "1", ...suiteOptions() }),
  });
  const code = await new Promise((resolve) => {
    const timer = setTimeout(() => {
      console.error(`[smoke] suite exceeded ${SUITE_MS} ms; stopping it`);
      killGroup(suite, "SIGKILL");
      resolve(3);
    }, SUITE_MS);
    suite.child.on("exit", (c, sig) => {
      clearTimeout(timer);
      resolve(sig ? 3 : c ?? 1);
    });
  });
  for (const e of [backend, web]) {
    if (e.exited) {
      console.error(`[smoke] ${e.name} died during the run (code ${e.code}):\n${e.tail.join("\n")}`);
      return code || 2;
    }
  }
  log(code === 0 ? "PASS" : `FAIL (suite exit code ${code})`);
  return code;
}

for (const sig of ["SIGINT", "SIGTERM"]) {
  process.on(sig, async () => {
    await shutdown();
    process.exit(130);
  });
}

let exit = 2;
try {
  exit = await main();
} catch (e) {
  exit = e?.smokeExit ?? 2;
  if (!e?.smokeExit) console.error(`[smoke] ${e?.stack ?? e}`);
} finally {
  await shutdown();
}
process.exit(exit);
