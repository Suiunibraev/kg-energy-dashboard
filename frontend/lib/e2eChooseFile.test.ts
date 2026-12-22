import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

/* KNOWN_ISSUES T-08: a browser suite that sets a file before the page has hydrated loses the change event.
   Suites must go through e2e/lib/choose-file.mjs, which waits for hydration. CI runs only one of the suites
   in a browser, so this static check covers the rest. */

const E2E = path.join(__dirname, "..", "e2e");

describe("browser suites choose files through chooseFile", () => {
  const suites = fs.readdirSync(E2E).filter((f) => f.endsWith(".mjs"));

  it("finds the suites", () => {
    expect(suites).toContain("field-analysis.e2e.mjs");
  });

  it.each(suites)("%s does not call setInputFiles directly", (name) => {
    const lines = fs.readFileSync(path.join(E2E, name), "utf8").split("\n");
    const direct = lines.map((text, i) => ({ line: i + 1, text })).filter((l) => l.text.includes("setInputFiles("));
    expect(direct, `use chooseFile from ./lib/choose-file.mjs in ${name}`).toEqual([]);
  });

  it("the helper waits for hydration before it sets the file", () => {
    const src = fs.readFileSync(path.join(E2E, "lib", "choose-file.mjs"), "utf8");
    expect(src.indexOf("__reactProps")).toBeGreaterThan(-1);
    expect(src.indexOf("waitForFunction")).toBeLessThan(src.indexOf("input.setInputFiles(file)"));
  });
});

describe("E2E_SLOW_JS_MS", () => {
  it("is off when unset or empty and refuses what it cannot use", async () => {
    const { slowScriptsMs } = await import("../e2e/lib/choose-file.mjs");
    expect(slowScriptsMs(undefined)).toBe(0);
    expect(slowScriptsMs("")).toBe(0);
    expect(slowScriptsMs("1500")).toBe(1500);
    for (const bad of ["abc", "0", "-5", "1.5", "1500ms", " 1500"]) expect(() => slowScriptsMs(bad)).toThrow(/E2E_SLOW_JS_MS/);
  });
});
