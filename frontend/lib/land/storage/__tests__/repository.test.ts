import "fake-indexeddb/auto";
import { IDBFactory } from "fake-indexeddb";
import { describe, expect, it, vi } from "vitest";
import { fieldsToFeatureCollection, parseGeoJsonImport, type ImportCandidate } from "../../geojson";
import { commitAndRefresh, type LandRepository } from "../../repository";
import type { FieldDraft, PolygonGeometry, ValidationResult } from "../../types";
import { LandStorageError } from "../errors";
import { createIndexedDbRepository, LAND_DB_VERSION } from "../indexeddb";
import { createMemoryRepository } from "../memory";
import type { GeometryValidator } from "../validate";

/** Synthetic square near 0,0 — not a real field. Deliberately clockwise to test normalisation. */
const SQUARE_CW: PolygonGeometry = {
  type: "Polygon",
  coordinates: [[[0, 0], [0, 0.001], [0.001, 0.001], [0.001, 0], [0, 0]]],
};

/** Local fake: accepts closed rings of ≥ 4 positions, "normalises" by reversing to CCW. */
const fakeValidator: GeometryValidator = (input: unknown): ValidationResult => {
  const g = input as PolygonGeometry;
  const ring = g?.type === "Polygon" ? g.coordinates?.[0] : undefined;
  if (!ring || ring.length < 4) return { ok: false, issues: [{ code: "too_few_vertices", message: "Need at least 3 corners." }] };
  return { ok: true, issues: [], geometry: { type: "Polygon", coordinates: [[...ring].reverse()] } };
};

/** Clock that advances one second per call, so updatedAt changes are observable. */
function fakeClock(start = Date.UTC(2026, 0, 1)) {
  let t = start;
  return () => new Date((t += 1000));
}

function draft(farmId: string, over: Partial<FieldDraft> = {}): FieldDraft {
  return {
    farmId,
    name: "Test field A",
    landClass: "agricultural_field",
    crop: "wheat",
    plantingDate: "2026-04-15",
    irrigation: "furrow",
    notes: "synthetic test record",
    boundary: { geometry: SQUARE_CW, crs: "EPSG:4326", source: "drawn" },
    ...over,
  };
}

type Factory = (o: { validateGeometry?: GeometryValidator; now?: () => Date }) => LandRepository;

let dbCounter = 0;
const implementations: [string, Factory][] = [
  ["memory", (o) => createMemoryRepository(o)],
  ["indexeddb", (o) => createIndexedDbRepository({ ...o, idbFactory: new IDBFactory(), dbName: `test-${++dbCounter}` })],
];

async function expectStorageError(p: Promise<unknown>, code: string, property?: string) {
  const err = await p.then(
    () => undefined,
    (e: unknown) => e,
  );
  expect(err).toBeInstanceOf(LandStorageError);
  expect((err as LandStorageError).code).toBe(code);
  if (property) expect((err as LandStorageError).property).toBe(property);
  expect((err as LandStorageError).message.length).toBeGreaterThan(5);
}

describe.each(implementations)("LandRepository (%s)", (_label, make) => {
  const row = (group: string, shift: number): ImportCandidate => ({
    geometry: {
      type: "Polygon",
      coordinates: [SQUARE_CW.coordinates[0].map(([x, y]) => [x + shift, y] as [number, number])],
    },
    name: "Plot " + shift, properties: { farm: group, crop: "wheat" }, raw: {},
  });

  it("moves a field with its identity intact and rejects an invalid move atomically", async () => {
    const repo = make({});
    const original = await repo.createFarm("Old");
    const f = await repo.createField(draft(original.id));
    await expect(repo.saveWithNewFarm("Bad", { kind: "move", id: f.id, patch: { name: "" } })).rejects.toThrow();
    expect(await repo.listFarms()).toEqual([original]);
    expect(await repo.getField(f.id)).toEqual(f);
    const saved = await repo.saveWithNewFarm("New", { kind: "move", id: f.id, patch: { name: "Moved" } });
    expect(saved.farmId).not.toBe(original.id);
    expect(await repo.getField(f.id)).toMatchObject({ farmId: saved.farmId, name: "Moved", createdAt: f.createdAt });
    expect(await repo.listFields()).toHaveLength(1);
  });

  it("keeps a moved field after a failed refresh and warns without trying the write again", async () => {
    const repo = make({});
    const old = await repo.createFarm("Old");
    const f = await repo.createField(draft(old.id));
    const write = vi.fn(() => repo.saveWithNewFarm("New", { kind: "move", id: f.id, patch: {} }));
    const stale = vi.fn();
    const saved = await commitAndRefresh(write, async () => { throw new Error("read failed"); }, stale);
    expect(stale).toHaveBeenCalledTimes(1);
    expect(write).toHaveBeenCalledTimes(1);
    expect(saved.farmId).not.toBe(old.id);
    expect(await repo.getField(f.id)).toEqual(saved);
    expect(await repo.listFarms()).toHaveLength(2);
  });

  it("commits a new farm and its first field together", async () => {
    const repo = make({});
    const data = draft("unused");
    await expect(repo.saveWithNewFarm("Bad", { kind: "create", draft: { ...data, name: " " } })).rejects.toThrow();
    expect(await repo.listFarms()).toHaveLength(0);
    const saved = await repo.saveWithNewFarm("Farm", { kind: "create", draft: data });
    expect((await repo.listFarms())[0].id).toBe(saved.farmId);
    expect(await repo.getField(saved.id)).toEqual(saved);
  });

  it("skips rotated and reversed rings within and across imports without creating empty farms", async () => {
    const repo = make({});
    const r = row("Farm", 0);
    const other = row("Farm", 0);
    const [a, b, c, d] = other.geometry.coordinates[0];
    other.geometry.coordinates = [[c, b, a, d, c]];
    const first = await repo.importFields([r, other, row("Farm", 1)], { kind: "preserve" });
    expect(first.skipped).toBe(1);
    expect(first.fields).toHaveLength(2);
    const second = await repo.importFields([other], { kind: "new", name: "No empty farm" });
    expect(second.skipped).toBe(1);
    expect(await repo.listFarms()).toHaveLength(1);
    expect(await repo.listFields()).toHaveLength(2);
  });

  it("restores separate farms, even with equal names, and skips reimports after an edit", async () => {
    const source = make({});
    for (const shift of [0, 1]) await source.importFields([row("Same", shift)], { kind: "new", name: "Same" });
    const fields = await source.listFields();
    const fc = fieldsToFeatureCollection(fields, await source.listFarms());
    const { candidates } = parseGeoJsonImport(JSON.stringify(fc), { validate: fakeValidator });
    const repo = make({});
    const restored = await repo.importFields(candidates, { kind: "preserve" });
    expect(new Set(restored.fields.map((f) => f.farmId)).size).toBe(2);
    expect(restored.farms.map((f) => f.name)).toEqual(["Same", "Same"]);
    await source.updateField(fields[0].id, { boundary: { ...fields[0].boundary, geometry: row("Same", 3).geometry } });
    expect((await source.importFields(candidates, { kind: "preserve" })).skipped).toBe(2);
    expect(await source.listFields()).toHaveLength(2);
  });

  it("supports an explicit single destination and never commits a partial invalid batch", async () => {
    const repo = make({});
    const dest = await repo.createFarm("Chosen");
    const rows = [row("A", 0), row("B", 1)];
    await expect(repo.importFields([...rows, { ...row("C", 2), name: "x".repeat(121) }], { kind: "preserve" })).rejects.toThrow();
    expect(await repo.listFarms()).toEqual([dest]);
    expect(await repo.listFields()).toHaveLength(0);
    const result = await repo.importFields(rows, { kind: "existing", id: dest.id });
    expect(result.fields.map((f) => f.farmId)).toEqual([dest.id, dest.id]);
    expect(result.farms).toHaveLength(0);
  });

  it("prevents two concurrent imports of the same polygon from creating duplicates", async () => {
    const repo = make({});
    await Promise.all([1, 2].map(() => repo.importFields([row("Farm", 0)], { kind: "preserve" })));
    expect(await repo.listFields()).toHaveLength(1);
    expect(await repo.listFarms()).toHaveLength(1);
  });

  it("creates, lists (sorted by name) and renames farms", async () => {
    const repo = make({ now: fakeClock() });
    const b = await repo.createFarm("  Beta farm ");
    const a = await repo.createFarm("alpha farm");
    expect(b.name).toBe("Beta farm");
    expect(b.id).toMatch(/^[0-9a-f-]{36}$/);
    expect(b.createdAt).toBe(b.updatedAt);
    expect((await repo.listFarms()).map((f) => f.name)).toEqual(["alpha farm", "Beta farm"]);

    const renamed = await repo.renameFarm(a.id, "Gamma");
    expect(renamed.name).toBe("Gamma");
    expect(renamed.createdAt).toBe(a.createdAt);
    expect(renamed.updatedAt > a.updatedAt).toBe(true);
  });

  it("creates, reads, updates and deletes fields", async () => {
    const repo = make({ now: fakeClock() });
    const farm = await repo.createFarm("Farm");
    const field = await repo.createField(draft(farm.id));
    expect(field.schemaVersion).toBe(1);
    expect(field.createdAt).toBe(field.updatedAt);
    expect(await repo.getField(field.id)).toEqual(field);

    const updated = await repo.updateField(field.id, { crop: "barley", notes: "  changed  " });
    expect(updated.crop).toBe("barley");
    expect(updated.notes).toBe("changed");
    expect(updated.name).toBe(field.name);
    expect(updated.id).toBe(field.id);
    expect(updated.createdAt).toBe(field.createdAt);
    expect(updated.updatedAt > field.updatedAt).toBe(true);

    await repo.deleteField(field.id);
    expect(await repo.getField(field.id)).toBeUndefined();
    expect(await repo.listFields()).toEqual([]);
  });

  it("updatedAt moves forward even if the clock does not", async () => {
    const fixed = () => new Date(Date.UTC(2026, 5, 1));
    const repo = make({ now: fixed });
    const farm = await repo.createFarm("Farm");
    const f = await repo.createField(draft(farm.id));
    const u1 = await repo.updateField(f.id, { name: "B" });
    const u2 = await repo.updateField(f.id, { name: "C" });
    expect(u1.updatedAt > f.updatedAt).toBe(true);
    expect(u2.updatedAt > u1.updatedAt).toBe(true);
  });

  it("ignores attempts to change id, createdAt and schemaVersion", async () => {
    const repo = make({ now: fakeClock() });
    const farm = await repo.createFarm("Farm");
    const f = await repo.createField(draft(farm.id));
    const sneaky = { id: "x", createdAt: "1999-01-01T00:00:00.000Z", schemaVersion: 9, name: "New" } as unknown as Partial<FieldDraft>;
    const u = await repo.updateField(f.id, sneaky);
    expect(u).toMatchObject({ id: f.id, createdAt: f.createdAt, schemaVersion: 1, name: "New" });
  });

  it("filters fields by farm", async () => {
    const repo = make({ now: fakeClock() });
    const f1 = await repo.createFarm("One");
    const f2 = await repo.createFarm("Two");
    await repo.createField(draft(f1.id, { name: "b" }));
    await repo.createField(draft(f1.id, { name: "a" }));
    await repo.createField(draft(f2.id, { name: "c" }));
    expect((await repo.listFields(f1.id)).map((f) => f.name)).toEqual(["a", "b"]);
    expect((await repo.listFields(f2.id)).map((f) => f.name)).toEqual(["c"]);
    expect(await repo.listFields()).toHaveLength(3);
    expect(await repo.listFields("missing")).toEqual([]);
  });

  it("deleting a farm deletes its fields only", async () => {
    const repo = make({ now: fakeClock() });
    const keep = await repo.createFarm("Keep");
    const drop = await repo.createFarm("Drop");
    const kept = await repo.createField(draft(keep.id));
    await repo.createField(draft(drop.id));
    await repo.createField(draft(drop.id));
    await repo.deleteFarm(drop.id);
    expect((await repo.listFarms()).map((f) => f.id)).toEqual([keep.id]);
    expect((await repo.listFields()).map((f) => f.id)).toEqual([kept.id]);
    // Deleting something that no longer exists is a no-op.
    await expect(repo.deleteFarm(drop.id)).resolves.toBeUndefined();
    await expect(repo.deleteField("nope")).resolves.toBeUndefined();
  });

  it("clear() removes everything", async () => {
    const repo = make({});
    const farm = await repo.createFarm("Farm");
    await repo.createField(draft(farm.id));
    await repo.clear();
    expect(await repo.listFarms()).toEqual([]);
    expect(await repo.listFields()).toEqual([]);
  });

  it("returned objects are copies", async () => {
    const repo = make({});
    const farm = await repo.createFarm("Farm");
    const f = await repo.createField(draft(farm.id));
    f.name = "mutated";
    f.boundary.geometry.coordinates[0][0][0] = 99;
    const again = await repo.getField(f.id);
    expect(again?.name).toBe("Test field A");
    expect(again?.boundary.geometry.coordinates[0][0][0]).toBe(0);
  });

  describe("validation", () => {
    it("rejects bad farm names", async () => {
      const repo = make({});
      await expectStorageError(repo.createFarm("   "), "validation", "name");
      await expectStorageError(repo.createFarm("x".repeat(121)), "validation", "name");
      await expectStorageError(repo.createFarm(42 as unknown as string), "validation", "name");
      await expect(repo.createFarm("x".repeat(120))).resolves.toBeTruthy();
      const farm = await repo.createFarm("ok");
      await expectStorageError(repo.renameFarm(farm.id, ""), "validation", "name");
      await expectStorageError(repo.renameFarm("missing", "Fine"), "not_found");
    });

    it("rejects bad field drafts", async () => {
      const repo = make({});
      const farm = await repo.createFarm("Farm");
      const bad = (over: Record<string, unknown>) => repo.createField({ ...draft(farm.id), ...over } as FieldDraft);
      await expectStorageError(bad({ name: "" }), "validation", "name");
      await expectStorageError(bad({ name: "y".repeat(121) }), "validation", "name");
      await expectStorageError(bad({ crop: "soybean" }), "validation", "crop");
      await expectStorageError(bad({ landClass: "forest" }), "validation", "landClass");
      await expectStorageError(bad({ irrigation: "magic" }), "validation", "irrigation");
      await expectStorageError(bad({ plantingDate: "2026-02-30" }), "validation", "plantingDate");
      await expectStorageError(bad({ plantingDate: "15/04/2026" }), "validation", "plantingDate");
      await expectStorageError(bad({ notes: "n".repeat(2001) }), "validation", "notes");
      await expectStorageError(bad({ boundary: undefined }), "validation", "boundary");
      await expectStorageError(
        bad({ boundary: { geometry: SQUARE_CW, crs: "EPSG:3857", source: "drawn" } }),
        "validation",
        "boundary",
      );
      await expectStorageError(bad({ boundary: { geometry: { type: "Point", coordinates: [0, 0] }, crs: "EPSG:4326", source: "drawn" } }), "validation", "boundary");
      await expectStorageError(bad({ farmId: "missing-farm" }), "validation", "farmId");
      expect(await repo.listFields()).toEqual([]);

      // Null date and missing notes are fine.
      const ok = await bad({ plantingDate: null, notes: undefined });
      expect(ok.plantingDate).toBeNull();
      expect(ok.notes).toBe("");
    });

    it("rejects bad updates and unknown ids", async () => {
      const repo = make({});
      const farm = await repo.createFarm("Farm");
      const f = await repo.createField(draft(farm.id));
      await expectStorageError(repo.updateField(f.id, { crop: "nope" as never }), "validation", "crop");
      await expectStorageError(repo.updateField(f.id, { farmId: "missing" }), "validation", "farmId");
      await expectStorageError(repo.updateField("missing", { name: "x" }), "not_found");
      expect(await repo.getField(f.id)).toEqual(f);

      const other = await repo.createFarm("Other");
      const moved = await repo.updateField(f.id, { farmId: other.id });
      expect(moved.farmId).toBe(other.id);
    });
  });

  describe("injected geometry validator", () => {
    it("is called and its normalised geometry is stored", async () => {
      const validate = vi.fn(fakeValidator);
      const repo = make({ validateGeometry: validate });
      const farm = await repo.createFarm("Farm");
      const f = await repo.createField(draft(farm.id));
      expect(validate).toHaveBeenCalledWith(SQUARE_CW);
      expect(f.boundary.geometry.coordinates[0]).toEqual([...SQUARE_CW.coordinates[0]].reverse());
      expect((await repo.getField(f.id))?.boundary.geometry).toEqual(f.boundary.geometry);

      await repo.updateField(f.id, { boundary: { geometry: SQUARE_CW, crs: "EPSG:4326", source: "imported" } });
      expect(validate).toHaveBeenCalledTimes(2);
    });

    it("rejects invalid boundaries with the validator's issues", async () => {
      const repo = make({ validateGeometry: fakeValidator });
      const farm = await repo.createFarm("Farm");
      const tiny: PolygonGeometry = { type: "Polygon", coordinates: [[[0, 0], [1, 1], [0, 0]]] };
      const err = await repo
        .createField(draft(farm.id, { boundary: { geometry: tiny, crs: "EPSG:4326", source: "drawn" } }))
        .catch((e: unknown) => e);
      expect(err).toBeInstanceOf(LandStorageError);
      expect((err as LandStorageError).code).toBe("validation");
      expect((err as LandStorageError).issues.map((i) => i.code)).toEqual(["too_few_vertices"]);
      expect((err as LandStorageError).message).toBe("Need at least 3 corners.");
    });
  });
});

describe("IndexedDB specifics", () => {
  it("data survives re-opening the database (page refresh)", async () => {
    const idbFactory = new IDBFactory();
    const first = createIndexedDbRepository({ idbFactory, dbName: "refresh-test" });
    const farm = await first.createFarm("Persistent farm");
    const field = await first.createField(draft(farm.id));
    first.close();

    const second = createIndexedDbRepository({ idbFactory, dbName: "refresh-test" });
    expect(await second.listFarms()).toEqual([farm]);
    expect(await second.getField(field.id)).toEqual(field);
    expect(await second.listFields(farm.id)).toEqual([field]);
    second.close();
  });

  it("creates the documented schema", async () => {
    const idbFactory = new IDBFactory();
    const repo = createIndexedDbRepository({ idbFactory, dbName: "schema-test" });
    await repo.ready();
    repo.close();
    const db = await new Promise<IDBDatabase>((res, rej) => {
      const r = idbFactory.open("schema-test");
      r.onsuccess = () => res(r.result);
      r.onerror = () => rej(r.error);
    });
    expect(db.version).toBe(LAND_DB_VERSION);
    expect([...db.objectStoreNames].sort()).toEqual(["farms", "fields"]);
    const tx = db.transaction("fields");
    const store = tx.objectStore("fields");
    expect(store.keyPath).toBe("id");
    expect(store.index("byFarm").keyPath).toBe("farmId");
    db.close();
  });

  it("reports a newer on-disk version as unavailable", async () => {
    const idbFactory = new IDBFactory();
    await new Promise<void>((res, rej) => {
      const r = idbFactory.open("future-test", LAND_DB_VERSION + 5);
      r.onsuccess = () => {
        r.result.close();
        res();
      };
      r.onerror = () => rej(r.error);
    });
    const repo = createIndexedDbRepository({ idbFactory, dbName: "future-test" });
    await expectStorageError(repo.listFarms(), "unavailable");
  });

  it("reports a missing IndexedDB as unavailable", async () => {
    const repo = createIndexedDbRepository({ idbFactory: undefined, dbName: "x" });
    const saved = globalThis.indexedDB;
    // @ts-expect-error simulate a browser without IndexedDB
    delete globalThis.indexedDB;
    try {
      await expectStorageError(repo.ready(), "unavailable");
    } finally {
      globalThis.indexedDB = saved;
    }
  });

  it("maps quota errors to a readable LandStorageError", async () => {
    const { toLandStorageError } = await import("../errors");
    const e = toLandStorageError(new DOMException("full", "QuotaExceededError"));
    expect(e.code).toBe("quota");
    expect(e.message).toMatch(/storage space/);
  });

  it("rolls back an import whose write throws immediately, without stray rejections", async () => {
    const factory = new IDBFactory();
    const repo = createIndexedDbRepository({ idbFactory: factory, dbName: "throwing-import" });
    const strays: unknown[] = [];
    const onStray = (e: unknown) => strays.push(e);
    process.on("unhandledRejection", onStray);
    const rows = [0, 0.01].map((dx): ImportCandidate => ({
      geometry: { type: "Polygon", coordinates: [SQUARE_CW.coordinates[0].map(([x, y]) => [x + dx, y] as [number, number])] },
      name: "Plot", properties: { farm: "Farm" }, raw: {},
    }));
    const add = IDBObjectStore.prototype.add;
    const spy = vi.spyOn(IDBObjectStore.prototype, "add").mockImplementation(function (this: IDBObjectStore, ...args) {
      if (this.name === "fields") throw new DOMException("forced", "DataError");
      return add.apply(this, args);
    });
    try {
      await expect(repo.importFields(rows, { kind: "preserve" })).rejects.toThrow();
      await new Promise((r) => setTimeout(r, 20));
    } finally {
      spy.mockRestore();
      process.off("unhandledRejection", onStray);
    }
    expect(strays).toEqual([]);
    expect(await repo.listFarms()).toEqual([]);
    expect(await repo.listFields()).toEqual([]);
  });
});
