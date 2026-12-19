/**
 * Phase 5 migration. Unit tests run everywhere with a fake server; the integration block runs only
 * when LAND_IT_TOKENS points at a running disposable stack (scripts/land/dev_stack.py).
 */
import { readFileSync, existsSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { measurePolygon, validateBoundary } from "../../geometry";
import { createHttpRepository, SyncError } from "../../storage/http";
import { createMemoryRepository } from "../../storage/memory";
import type { Field, FieldDraft } from "../../types";
import { migrationBatches, MIGRATION_BATCH_MAX, previewMigration, rollbackMigration, runMigration, type MigrationReceipt, type Requester } from "../migration";

const ring = (x: number, y: number, d = 0.004) => [[x, y], [x + d, y], [x + d, y + d / 2], [x, y + d / 2], [x, y]] as [number, number][];
const draft = (farmId: string, name: string, x: number, notes = ""): FieldDraft => ({
  farmId, name, landClass: "agricultural_field", crop: "maize", plantingDate: "2026-05-01", irrigation: "furrow", notes,
  boundary: { geometry: { type: "Polygon", coordinates: [ring(x, 42.8)] }, crs: "EPSG:4326", source: "drawn" },
});
const areaHa = (g: Parameters<typeof measurePolygon>[0]) => measurePolygon(g).areaHa;

async function localProfile() {
  const repo = createMemoryRepository({ validateGeometry: validateBoundary });
  const a = await repo.createFarm("Fictional farm Ө");
  const b = await repo.createFarm("Fictional farm Ү");
  await repo.createField(draft(a.id, "Талаа Ң 1", 74.6, "private note"));
  await repo.createField(draft(a.id, "Plot 2", 74.61));
  await repo.createField(draft(b.id, "Plot 3", 74.62));
  return { repo, farms: await repo.listFarms(), fields: await repo.listFields() };
}

/**
 * A fake server with the same contract as the API: idempotent import, 500-item cap per array (422),
 * version-guarded rollback that keeps edited records and farms that still have fields.
 * ``failImport`` / ``loseImport`` make the n-th import fail before / after it is applied.
 */
function fakeServer(opts: { failImport?: number; loseImport?: number; failRollback?: number } = {}) {
  const farms = new Map<string, { id: string; updatedAt: string }>();
  const fields = new Map<string, Field>();
  const calls: string[] = [];
  const bodies: { path: string; body: any }[] = []; // eslint-disable-line @typescript-eslint/no-explicit-any
  let imports = 0, rollbacks = 0;
  const cap = (xs: unknown[] | undefined) => { if ((xs?.length ?? 0) > 500) throw Object.assign(new Error("422 validation"), { status: 422 }); };
  const request: Requester = async <T,>(method: string, path: string, body?: unknown): Promise<T> => {
    calls.push(`${method} ${path}`);
    bodies.push({ path, body });
    if (method === "GET" && path === "/farms") return [...farms.values()] as T;
    if (method === "GET" && path === "/fields") return [...fields.values()] as T;
    if (path === "/import") {
      const b = body as { farms: { id: string; updatedAt: string }[]; fields: Field[] };
      cap(b.farms); cap(b.fields);
      imports++;
      if (imports === opts.failImport) throw new Error("network down");
      const out = { createdFarms: [] as string[], createdFields: [] as string[], unchanged: 0, conflicts: [] };
      for (const f of b.farms) {
        if (farms.has(f.id)) out.unchanged++;
        else { farms.set(f.id, { id: f.id, updatedAt: f.updatedAt }); out.createdFarms.push(f.id); }
      }
      for (const f of b.fields) {
        if (!farms.has(f.farmId)) throw new Error("422 unknown_farm");
        if (fields.has(f.id)) out.unchanged++;
        else { fields.set(f.id, f); out.createdFields.push(f.id); }
      }
      if (imports === opts.loseImport) throw new Error("response lost");
      return out as T;
    }
    if (path === "/rollback") {
      const b = body as { farmIds: string[]; fieldIds: string[]; versions?: { id: string; updatedAt: string }[] };
      cap(b.farmIds); cap(b.fieldIds);
      rollbacks++;
      if (rollbacks === opts.failRollback) throw new Error("network down");
      const v = new Map((b.versions ?? []).map((x) => [x.id, x.updatedAt]));
      const keptEdited: string[] = [];
      let deletedFields = 0, deletedFarms = 0;
      for (const id of b.fieldIds) {
        const f = fields.get(id);
        if (!f) continue;
        if (v.has(id) && v.get(id) !== f.updatedAt) { keptEdited.push(id); continue; }
        fields.delete(id); deletedFields++;
      }
      const keptNonEmptyFarms: string[] = [];
      for (const id of b.farmIds) {
        const f = farms.get(id);
        if (!f) continue;
        if (v.has(id) && v.get(id) !== f.updatedAt) { keptEdited.push(id); continue; }
        if ([...fields.values()].some((x) => x.farmId === id)) { keptNonEmptyFarms.push(id); continue; }
        farms.delete(id); deletedFarms++;
      }
      return { deletedFields, deletedFarms, keptEdited, keptNonEmptyFarms } as T;
    }
    throw new Error("unexpected " + path);
  };
  return { request, farms, fields, calls, bodies };
}

const uuid = (i: number) => `00000000-0000-4000-8000-${i.toString().padStart(12, "0")}`;
const TS = "2026-05-01T08:00:00.000Z";
const farmN = (i: number) => ({ id: uuid(i), name: `Fictional farm ${i}`, createdAt: TS, updatedAt: TS });
const fieldN = (i: number, farmId: string, base: Field) => ({ ...base, id: uuid(100000 + i), farmId });

describe("migration preview and batches", () => {
  it("counts fields, areas and says what is not included", async () => {
    const { farms, fields } = await localProfile();
    const p = previewMigration(farms, fields, false, areaHa);
    expect(p).toMatchObject({ farms: 2, fields: 3, fieldsWithNotes: 1, notesIncluded: false });
    expect(p.totalAreaHa).toBeCloseTo(p.perFarm.reduce((s, x) => s + x.areaHa, 0), 9);
    expect(p.notIncluded).toContain("Field notes");
    expect(p.notIncluded.join(" ")).toMatch(/analysis/);
  });
  it("leaves notes out unless asked and keeps every farm a batch needs", async () => {
    const { farms, fields } = await localProfile();
    const [b] = migrationBatches(farms, fields, false);
    expect(b.fields.every((f) => f.notes === "")).toBe(true);
    expect(migrationBatches(farms, fields, true)[0].fields.some((f) => f.notes === "private note")).toBe(true);
    const many = Array.from({ length: MIGRATION_BATCH_MAX * 2 + 1 }, (_, i) => ({ ...fields[0], id: `id-${i}` }));
    const bs = migrationBatches(farms, many, false);
    // farm b has no field in `many`, so it goes alone first; each farm is sent once, before its fields
    expect(bs.map((x) => x.fields.length)).toEqual([0, MIGRATION_BATCH_MAX, MIGRATION_BATCH_MAX, 1]);
    const sent = new Set<string>();
    for (const x of bs) { x.farms.forEach((f) => sent.add(f.id)); for (const f of x.fields) expect(sent.has(f.farmId)).toBe(true); }
    expect(bs.flatMap((x) => x.farms).length).toBe(farms.length);
  });
  it("refuses orphan fields", () => {
    expect(() => migrationBatches([], [{ farmId: "nope" } as Field], false)).toThrow(/missing farm/);
  });
});

describe("migration run", () => {
  it("is idempotent, cancellable between batches and rolls back exactly what it created", async () => {
    const { repo, farms, fields } = await localProfile();
    const s = fakeServer();
    const r1 = await runMigration(s.request, farms, fields, { includeNotes: false });
    expect(r1).toMatchObject({ complete: true, unchanged: 0 });
    expect(r1.createdFields).toHaveLength(3);
    const r2 = await runMigration(s.request, farms, fields, { includeNotes: false });
    expect(r2.createdFields).toEqual([]);
    expect(r2.unchanged).toBe(5);
    const ctrl = new AbortController();
    ctrl.abort();
    const r3 = await runMigration(s.request, farms, fields, { includeNotes: false, signal: ctrl.signal });
    expect(r3).toMatchObject({ complete: false, batchesDone: 0 });
    await rollbackMigration(s.request, r1);
    expect(s.fields.size).toBe(0);
    expect(s.farms.size).toBe(0);
    expect(await repo.listFields()).toHaveLength(3); // local original untouched
  });
  it("nothing is sent before the user starts it", async () => {
    const s = fakeServer();
    const { farms, fields } = await localProfile();
    previewMigration(farms, fields, false, areaHa);
    migrationBatches(farms, fields, false);
    expect(s.calls).toEqual([]);
  });
});

describe("large copies (morning review 19 Dec, finding 5)", () => {
  const sizes = (s: ReturnType<typeof fakeServer>) => s.bodies.filter((b) => b.body && (b.path === "/import" || b.path === "/rollback"))
    .map((b) => b.path === "/import" ? [b.body.farms.length, b.body.fields.length] : [b.body.farmIds.length, b.body.fieldIds.length]);
  it.each([499, 500, 501, 1001])("%i empty farms: every request within 500, receipt exact, rollback complete", async (n) => {
    const farms = Array.from({ length: n }, (_, i) => farmN(i));
    const s = fakeServer();
    const r = await runMigration(s.request, farms, [], { includeNotes: false });
    expect(r.complete).toBe(true);
    expect(r.createdFarms).toHaveLength(n);
    expect(new Set(r.createdFarms).size).toBe(n);
    for (const [a, b] of sizes(s)) { expect(a).toBeLessThanOrEqual(500); expect(b).toBeLessThanOrEqual(500); }
    const rb = await rollbackMigration(s.request, r);
    expect(rb).toEqual({ deletedFields: 0, deletedFarms: n, keptEdited: [], keptNonEmptyFarms: [] });
    expect(s.farms.size).toBe(0);
    for (const [a, b] of sizes(s)) { expect(a).toBeLessThanOrEqual(500); expect(b).toBeLessThanOrEqual(500); }
  });
  it("mixed empty and populated farms keep parents before children and delete fields before farms", async () => {
    const { fields: base } = await localProfile();
    const farms = Array.from({ length: 603 }, (_, i) => farmN(i));
    const fields = Array.from({ length: 250 }, (_, i) => fieldN(i, farms[600 + (i % 3)].id, base[0]));
    const s = fakeServer();
    const r = await runMigration(s.request, farms, fields, { includeNotes: false });
    expect(r).toMatchObject({ complete: true, unchanged: 0 });
    expect(r.createdFarms).toHaveLength(603);
    expect(r.createdFields).toHaveLength(250);
    const seen = new Set<string>();
    for (const b of s.bodies.filter((x) => x.path === "/import")) {
      b.body.farms.forEach((f: { id: string }) => seen.add(f.id));
      for (const f of b.body.fields) expect(seen.has(f.farmId)).toBe(true);
    }
    await rollbackMigration(s.request, r);
    const rb = s.bodies.filter((x) => x.path === "/rollback").map((x) => x.body);
    const firstFarmReq = rb.findIndex((x) => x.farmIds.length > 0);
    expect(rb.slice(firstFarmReq).every((x) => x.fieldIds.length === 0)).toBe(true);
    expect(rb.slice(0, firstFarmReq).reduce((n, x) => n + x.fieldIds.length, 0)).toBe(250);
    expect(s.farms.size + s.fields.size).toBe(0);
  });
  it("interrupted copy continues from its receipt and claims nothing that existed before", async () => {
    const { fields: base } = await localProfile();
    const farms = Array.from({ length: 4 }, (_, i) => farmN(i));
    const fields = Array.from({ length: 250 }, (_, i) => fieldN(i, farms[i % 4].id, base[0]));
    const s = fakeServer({ failImport: 2 });
    s.farms.set(uuid(9999), { id: uuid(9999), updatedAt: TS }); // the account's own earlier farm
    let partial: MigrationReceipt | null = null;
    await expect(runMigration(s.request, [...farms, { ...farmN(9999) }], fields, { includeNotes: false, onProgress: (x) => { partial = x; } })).rejects.toThrow("network down");
    expect(partial!.batchesDone).toBe(1);
    const r = await runMigration(s.request, [...farms, { ...farmN(9999) }], fields, { includeNotes: false, previous: partial });
    expect(r.complete).toBe(true);
    expect(r.createdFields).toHaveLength(250);
    expect(r.createdFarms).toHaveLength(4);
    expect(r.createdFarms).not.toContain(uuid(9999));
    await rollbackMigration(s.request, r);
    expect([...s.farms.keys()]).toEqual([uuid(9999)]); // pre-existing farm kept
  });
  it("a lost response is recovered on retry: the records it created are still this copy's", async () => {
    const { fields: base } = await localProfile();
    const farms = [farmN(1)];
    const fields = [fieldN(1, farms[0].id, base[0])];
    const s = fakeServer({ loseImport: 1 });
    let partial: MigrationReceipt | null = null;
    await expect(runMigration(s.request, farms, fields, { includeNotes: false, onProgress: (x) => { partial = x; } })).rejects.toThrow("response lost");
    expect(s.fields.size).toBe(1); // the server did apply it
    const r = await runMigration(s.request, farms, fields, { includeNotes: false, previous: partial });
    expect(r.createdFarms).toEqual([farms[0].id]);
    expect(r.createdFields).toEqual([fields[0].id]);
    expect(r.unchanged).toBe(0);
    await rollbackMigration(s.request, r);
    expect(s.farms.size + s.fields.size).toBe(0);
  });
  it("rollback keeps a field edited after the copy, and its farm", async () => {
    const { fields: base } = await localProfile();
    const farms = [farmN(1), farmN(2)];
    const fields = [fieldN(1, farms[0].id, { ...base[0], updatedAt: TS }), fieldN(2, farms[1].id, { ...base[0], updatedAt: TS })];
    const s = fakeServer();
    const r = await runMigration(s.request, farms, fields, { includeNotes: false });
    s.fields.set(fields[0].id, { ...s.fields.get(fields[0].id)!, name: "edited on phone", updatedAt: "2026-06-01T00:00:00.000Z" });
    const rb = await rollbackMigration(s.request, r);
    expect(rb).toEqual({ deletedFields: 1, deletedFarms: 1, keptEdited: [fields[0].id], keptNonEmptyFarms: [farms[0].id] });
    expect([...s.fields.keys()]).toEqual([fields[0].id]);
  });
  it("an interrupted rollback can be run again", async () => {
    const farms = Array.from({ length: 1001 }, (_, i) => farmN(i));
    const s = fakeServer({ failRollback: 2 });
    const r = await runMigration(s.request, farms, [], { includeNotes: false });
    await expect(rollbackMigration(s.request, r)).rejects.toThrow("network down");
    expect(s.farms.size).toBe(501);
    const again = await rollbackMigration(s.request, r);
    expect(again.deletedFarms).toBe(501);
    expect(s.farms.size).toBe(0);
  });
});

describe("http repository", () => {
  it("signed out: refuses without a request", async () => {
    let calls = 0;
    const repo = createHttpRepository({ getToken: async () => null, fetcher: (async () => { calls++; return new Response("[]"); }) as unknown as typeof fetch });
    await expect(repo.listFarms()).rejects.toMatchObject({ syncCode: "signed_out" });
    expect(calls).toBe(0);
  });
  it("maps server errors and never caches or sends cookies", async () => {
    const seen: RequestInit[] = [];
    const repo = createHttpRepository({
      getToken: async () => "t",
      fetcher: (async (_u: string, init: RequestInit) => {
        seen.push(init);
        return new Response(JSON.stringify({ detail: { code: "session_expired", message: "expired" } }), { status: 401 });
      }) as unknown as typeof fetch,
    });
    const e = await repo.listFields().catch((x) => x);
    expect(e).toBeInstanceOf(SyncError);
    expect(e).toMatchObject({ code: "unavailable", syncCode: "session_expired" });
    expect(seen[0]).toMatchObject({ cache: "no-store", credentials: "omit" });
    expect(await repo.getField("not-a-uuid")).toBeUndefined();
  });
});

const TOKENS = process.env.LAND_IT_TOKENS;
describe.runIf(TOKENS && existsSync(TOKENS))("integration with a disposable stack", () => {
  const t = TOKENS && existsSync(TOKENS) ? JSON.parse(readFileSync(TOKENS, "utf8")) : {};
  const http = (token: string | null) => createHttpRepository({ base: t.base, getToken: async () => token });

  it("second empty profile retrieves exactly the opted-in fields; other owner sees nothing; rollback restores", async () => {
    const a = http(t.ownerA);
    const b = http(t.ownerB);
    await a.clear();
    const { repo, farms, fields } = await localProfile();
    const receipt = await runMigration(a.request, farms, fields, { includeNotes: false });
    expect(receipt).toMatchObject({ complete: true });
    expect(receipt.createdFields).toHaveLength(3);
    // a new device profile: empty local store, same account
    const profile2 = createMemoryRepository();
    expect(await profile2.listFields()).toEqual([]);
    const server = await a.listFields();
    expect(server.map((f) => f.name).sort()).toEqual(fields.map((f) => f.name).sort());
    for (const f of fields) {
      const s = server.find((x) => x.id === f.id)!;
      expect(s.boundary.geometry.coordinates).toEqual(f.boundary.geometry.coordinates);
      expect(s.notes).toBe(""); // notes were not included
      expect(s.createdAt).toBe(f.createdAt);
    }
    expect(server.find((x) => x.name === "Талаа Ң 1")).toBeDefined(); // Kyrgyz letters round-trip
    expect(await b.listFields()).toEqual([]);
    // retry is safe
    const again = await runMigration(a.request, farms, fields, { includeNotes: false });
    expect(again.createdFields).toEqual([]);
    // expired session
    await expect(http(t.expiredA).listFarms()).rejects.toMatchObject({ syncCode: "session_expired" });
    // rollback deletes exactly what was created; the local original stays
    await rollbackMigration(a.request, receipt);
    expect(await a.listFields()).toEqual([]);
    expect(await repo.listFields()).toHaveLength(3);
  });

  it("1,001 empty farms and 250 fields copy and roll back within the API caps", async () => {
    const a = http(t.ownerA);
    await a.clear();
    const { fields: base } = await localProfile();
    const farms = Array.from({ length: 1001 }, (_, i) => farmN(i));
    const fields = Array.from({ length: 250 }, (_, i) => ({ ...fieldN(i, farms[i % 3].id, base[0]), createdAt: TS, updatedAt: TS }));
    const r = await runMigration(a.request, farms, fields, { includeNotes: false });
    expect(r).toMatchObject({ complete: true, unchanged: 0 });
    expect(r.createdFarms).toHaveLength(1001);
    expect(r.createdFields).toHaveLength(250);
    expect(await a.listFarms()).toHaveLength(1001);
    // a field edited after the copy survives the rollback, with its farm
    const f0 = (await a.getField(fields[0].id))!;
    await a.updateField(f0.id, { name: "edited after copy" });
    const rb = await rollbackMigration(a.request, r);
    expect(rb.keptEdited).toEqual([f0.id]);
    expect(rb.keptNonEmptyFarms).toEqual([f0.farmId]);
    expect(rb.deletedFields).toBe(249);
    expect(rb.deletedFarms).toBe(1000);
    expect((await a.listFields()).map((x) => x.id)).toEqual([f0.id]);
    await a.clear();
  });

  it("repository CRUD against the server", async () => {
    const a = http(t.ownerA);
    await a.clear();
    const farm = await a.createFarm("Fictional farm");
    const f = await a.createField(draft(farm.id, "Plot", 74.6));
    expect((await a.getField(f.id))?.name).toBe("Plot");
    const moved = await a.saveWithNewFarm("Second farm", { kind: "move", id: f.id, patch: {} });
    expect(moved.farmId).not.toBe(farm.id);
    const up = await a.updateField(f.id, { name: "Plot renamed" });
    expect(up.name).toBe("Plot renamed");
    await a.deleteFarm(moved.farmId);
    expect(await a.getField(f.id)).toBeUndefined();
    await a.clear();
  });
});
