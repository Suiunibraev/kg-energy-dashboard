/* The farmer app's build settings end up inside an installed app, so a wrong one must stop the build. */
import fs from "node:fs";
import path from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";

async function load(api: string, sync = "") {
  vi.resetModules();
  vi.stubEnv("NEXT_PUBLIC_API_URL", api);
  vi.stubEnv("NEXT_PUBLIC_LAND_SYNC", sync);
  return (await import("../farmer-app/next.config")).default;
}
afterEach(() => vi.unstubAllEnvs());

describe("farmer app build settings", () => {
  it("builds for an https backend, or one on this computer", async () => {
    expect((await load("https://api.example")).output).toBe("export");
    expect((await load("http://127.0.0.1:8000")).output).toBe("export");
  });
  it("refuses a missing or unencrypted backend address", async () => {
    await expect(load("")).rejects.toThrow("NEXT_PUBLIC_API_URL");
    await expect(load("http://api.example")).rejects.toThrow("https://");
    await expect(load("http://localhost.example")).rejects.toThrow("https://");
  });
  it("refuses cloud copy, which cannot work from the app's origin yet", async () => {
    await expect(load("https://api.example", "1")).rejects.toThrow("LAND_SYNC");
  });
});

describe("farmer app plugins", () => {
  it("are the same version on the page's side and the phone's side", () => {
    const versions = (lock: string) => {
      const { packages } = JSON.parse(fs.readFileSync(path.join(__dirname, "..", lock), "utf8"));
      return ["core", "share", "filesystem"].map((n) => packages[`node_modules/@capacitor/${n}`].version);
    };
    expect(versions("package-lock.json")).toEqual(versions("../mobile/package-lock.json"));
  });
  it("have the reason Apple asks for when an app reads file dates (the filesystem plugin does)", () => {
    const app = path.join(__dirname, "../../mobile/ios/App");
    expect(fs.readFileSync(path.join(app, "App/PrivacyInfo.xcprivacy"), "utf8")).toMatch(/FileTimestamp<\/string>[^]*<string>C617\.1<\/string>/);
    const resources = fs.readFileSync(path.join(app, "App.xcodeproj/project.pbxproj"), "utf8").split("Begin PBXResourcesBuildPhase")[1].split("End PBXResourcesBuildPhase")[0];
    expect(resources).toContain("PrivacyInfo.xcprivacy in Resources");
  });
});
