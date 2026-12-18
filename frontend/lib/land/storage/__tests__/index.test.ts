import "fake-indexeddb/auto";
import { afterEach, describe, expect, it, vi } from "vitest";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.resetModules();
});

describe("getLandRepository", () => {
  it("returns a fresh non-persistent memory repository on the server (no window)", async () => {
    const { getLandRepository } = await import("../index");
    const a = await getLandRepository();
    const b = await getLandRepository();
    expect(a.persistent).toBe(false);
    expect(a.repo).not.toBe(b.repo);
  });

  it("uses IndexedDB in the browser and caches the instance", async () => {
    vi.stubGlobal("window", {});
    const { getLandRepository } = await import("../index");
    const a = await getLandRepository();
    expect(a.persistent).toBe(true);
    expect(await getLandRepository()).toBe(a);
    await a.repo.clear();
  });

  it("falls back to memory when IndexedDB cannot be opened", async () => {
    vi.stubGlobal("window", {});
    vi.stubGlobal("indexedDB", {
      open() {
        throw new DOMException("denied", "InvalidStateError");
      },
    });
    const { getLandRepository } = await import("../index");
    const h = await getLandRepository();
    expect(h.persistent).toBe(false);
    const farm = await h.repo.createFarm("Works in memory");
    expect(await h.repo.listFarms()).toEqual([farm]);
  });
});

describe("requestPersistentStorage", () => {
  it("returns undefined without the Storage API", async () => {
    vi.stubGlobal("navigator", {});
    const { requestPersistentStorage } = await import("../index");
    expect(await requestPersistentStorage()).toBeUndefined();
  });

  it("returns the browser's answer", async () => {
    const persist = vi.fn(async () => true);
    vi.stubGlobal("navigator", { storage: { persist, persisted: async () => false } });
    const { requestPersistentStorage } = await import("../index");
    expect(await requestPersistentStorage()).toBe(true);
    expect(persist).toHaveBeenCalledOnce();
  });
});
