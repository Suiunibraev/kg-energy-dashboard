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
    expect(BRAND.homeLabel).toBe("Kyrgyzstan Water & Energy Intelligence by DALA, home");
  });

  it("is written in one place: the title, header and home page read it from lib/brand", () => {
    for (const file of ["app/layout.tsx", "components/nav/SiteNav.tsx", "features/explore/Story.tsx"]) {
      const source = read(file);
      expect(source, file).toContain("BRAND.");
      expect(source, file).not.toMatch(/Energy Intelligence/);
    }
  });
});
