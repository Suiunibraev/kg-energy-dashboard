import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { BRAND } from "./brand";

const read = (rel: string) => readFileSync(fileURLToPath(new URL(`../${rel}`, import.meta.url)), "utf8");

describe("public site name (owner decision 2026-12-20, KNOWN_ISSUES DOC-03)", () => {
  it("keeps the descriptive name and adds the DALA byline", () => {
    expect(BRAND.fullName).toBe("Kyrgyzstan Water & Energy Intelligence");
    expect(BRAND.byline).toBe("by DALA");
    expect(BRAND.titleDefault).toBe("Kyrgyzstan · Water & Energy Intelligence, by DALA");
    expect(BRAND.titleTemplate).toBe("%s · Kyrgyzstan Water & Energy, by DALA");
    expect(BRAND.homeLabel).toBe("Kyrgyzstan Water & Energy Intelligence, by DALA, home");
  });

  // Each surface must use the wording that carries the byline, so dropping "by DALA" from any of them fails here.
  const uses: Record<string, string[]> = {
    "app/layout.tsx": ["title: { default: BRAND.titleDefault, template: BRAND.titleTemplate }"],
    "components/nav/SiteNav.tsx": ["aria-label={BRAND.homeLabel}", "{BRAND.descriptor} · {BRAND.byline}"],
    "features/explore/Story.tsx": ["{BRAND.descriptor} <span", "{BRAND.byline}</span>"],
  };

  it.each(Object.entries(uses))("%s shows the byline from lib/brand and repeats no name", (file, snippets) => {
    const source = read(file);
    for (const snippet of snippets) expect(source).toContain(snippet);
    expect(source).not.toMatch(/Energy Intelligence/);
  });

  it("every full-name string in lib/brand that a reader sees ends with the byline", () => {
    for (const value of [BRAND.titleDefault, BRAND.titleTemplate, BRAND.homeLabel]) expect(value).toMatch(/by DALA/);
  });
});
