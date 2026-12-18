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
import { migrationBatches, MIGRATION_BATCH_MAX, previewMigration, rollbackMigration, runMigration, type Requester } from "../migration";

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

/** A fake server with the same idempotent import contract as the API. */
function fakeServer() {
  const farms = new Map<string, unknown>();
  const fields = new Map<string, Field>();
  const calls: string[] = [];
  const request: Requester = async <T,>(method: string, path: string, body?: unknown): Promise<T> => {
    calls.push(`${method} ${path}`);
    if (path === "/import") {
      const b = body as { farms: { id: string }[]; fields: Field[] };
      const out = { createdFarms: [] as string[], createdFields: [] as string[], unchanged: 0, conflicts: [] };
      for (const f of b.farms) {
        if (farms.has(f.id)) out.unchanged++;
        else { farms.set(f.id, f); out.createdFarms.push(f.id); }
      }
      for (const f of b.fields) {
        if (fields.has(f.id)) out.unchanged++;
        else { fields.set(f.id, f); out.createdFields.push(f.id); }
      }
      return out as T;
    }
    if (path === "/rollback") {
      const b = body as { farmIds: string[]; fieldIds: string[] };
      b.fieldIds.forEach((id) => fields.delete(id));
      b.farmIds.forEach((id) => farms.delete(id));
      return { deletedFields: b.fieldIds.length, deletedFarms: b.farmIds.length } as T;
    }
    throw new Error("unexpected " + path);
  };
  return { request, farms, fields, calls };
}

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
    expect(bs.map((x) => x.fields.length)).toEqual([MIGRATION_BATCH_MAX, MIGRATION_BATCH_MAX, 1]);
    for (const x of bs) for (const f of x.fields) expect(x.farms.some((fa) => fa.id === f.farmId)).toBe(true);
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
