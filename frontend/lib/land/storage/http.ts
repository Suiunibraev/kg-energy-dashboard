/**
 * Phase 5 (development flag): LandRepository backed by the DALA land API (docs/API_REFERENCE.md §6.2).
 *
 * Only constructed when cloud sync is explicitly enabled and the user is signed in; the default
 * repository stays IndexedDB on this device. Requests carry an OpenID Connect bearer token from
 * `getToken`; they are never cached (`no-store`) and never send cookies.
 */
import type { LandRepository } from "../repository";
import type { Farm, Field, FieldDraft } from "../types";
import { prepareImport, prepareNewFarm } from "./batch";
import { LandStorageError, type LandStorageErrorCode } from "./errors";
import { validateFieldDraft, validateFieldPatch, validateName, type GeometryValidator } from "./validate";

export const LAND_API_BASE = (process.env.NEXT_PUBLIC_API_URL ?? "").replace(/\/$/, "") + "/api/v1/land";

export interface HttpRepositoryOptions {
  /** Returns a current access token, or null when signed out. */
  getToken: () => Promise<string | null>;
  fetcher?: typeof fetch;
  base?: string;
  validateGeometry?: GeometryValidator;
  now?: () => Date;
  signal?: AbortSignal;
}

/** Server error codes that need their own message in the UI (others map to LandStorageError codes). */
export type SyncErrorCode = "signed_out" | "session_expired" | "invalid_token" | "sync_unavailable" | "conflict" | "id_conflict" | "farm_not_empty";

export class SyncError extends LandStorageError {
  constructor(code: LandStorageErrorCode, readonly syncCode: string, message: string) {
    super(code, message);
  }
}

function mapStatus(status: number): LandStorageErrorCode {
  if (status === 422) return "validation";
  if (status === 404) return "not_found";
  if (status === 413 || status === 507) return "quota";
  return "unavailable";
}

const ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function createHttpRepository(opts: HttpRepositoryOptions): LandRepository & {
  request<T>(method: string, path: string, body?: unknown): Promise<T>;
} {
  const base = opts.base ?? LAND_API_BASE;
  const now = opts.now ?? (() => new Date());
  const f = opts.fetcher ?? fetch;

  async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
    const token = await opts.getToken();
    if (!token) throw new SyncError("unavailable", "signed_out", "Sign in to use cloud sync. Your fields are still on this device.");
    let r: Response;
    try {
      r = await f(base + path, {
        method,
        headers: { Authorization: `Bearer ${token}`, Accept: "application/json", ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
        body: body === undefined ? undefined : JSON.stringify(body),
        cache: "no-store",
        credentials: "omit",
        signal: opts.signal,
      });
    } catch (e) {
      if (opts.signal?.aborted) throw new SyncError("unavailable", "aborted", "Cancelled.");
      throw new SyncError("unavailable", "network", "The sync service could not be reached. Your fields are still on this device.");
      void e;
    }
    if (r.status === 204) return undefined as T;
    let j: unknown = null;
    try {
      j = await r.json();
    } catch {
      /* empty or non-JSON body */
    }
    if (!r.ok) {
      const d = (j as { detail?: { code?: string; message?: string } } | null)?.detail;
      const code = typeof d === "object" && d?.code ? d.code : `http_${r.status}`;
      throw new SyncError(r.status === 412 || r.status === 409 ? "validation" : mapStatus(r.status), code, d?.message ?? "The sync request failed.");
    }
    return j as T;
  }

  const enc = encodeURIComponent;
  const checkId = (id: string, what: "Farm" | "Field") => {
    if (!ID.test(id)) throw new LandStorageError("not_found", `${what} not found.`);
  };

  return {
    request,
    listFarms: () => request<Farm[]>("GET", "/farms"),
    async createFarm(name) {
      return request<Farm>("POST", "/farms", { id: crypto.randomUUID(), name: validateName(name, "Farm name") });
    },
    async renameFarm(id, name) {
      checkId(id, "Farm");
      return request<Farm>("PATCH", `/farms/${enc(id)}`, { name: validateName(name, "Farm name") });
    },
    async deleteFarm(id) {
      checkId(id, "Farm");
      try {
        await request<void>("DELETE", `/farms/${enc(id)}`);
      } catch (e) {
        if (!(e instanceof SyncError && e.code === "not_found")) throw e; // deleting twice is fine
      }
    },
    async saveWithNewFarm(name, edit) {
      const existing = edit.kind === "move" ? await this.getField(edit.id) : undefined;
      const next = prepareNewFarm(name, edit, existing, now, opts.validateGeometry);
      if (edit.kind === "move") {
        // farm creation and the move happen in one server transaction
        const patch = validateFieldPatch(edit.patch, opts.validateGeometry);
        return fromWire(await request<Field>("PATCH", `/fields/${enc(edit.id)}`, { ...patch, newFarm: { id: next.farm.id, name: next.farm.name } }));
      }
      await request("POST", "/import", { farms: [next.farm], fields: [toWire(next.field)] });
      return (await this.getField(next.field.id))!;
    },
    async importFields(rows, target) {
      const exp = await request<{ farms: Farm[]; fields: Field[] }>("GET", "/export");
      const batch = prepareImport(rows, target, exp.farms, exp.fields, now, opts.validateGeometry);
      await request("POST", "/import", { farms: batch.farms, fields: batch.fields.map(toWire) });
      return batch;
    },
    async listFields(farmId) {
      return request<Field[]>("GET", farmId ? `/fields?farmId=${enc(farmId)}` : "/fields").then((xs) => xs.map(fromWire));
    },
    async getField(id) {
      if (!ID.test(id)) return undefined;
      try {
        return fromWire(await request<Field>("GET", `/fields/${enc(id)}`));
      } catch (e) {
        if (e instanceof SyncError && e.code === "not_found") return undefined;
        throw e;
      }
    },
    async createField(draft: FieldDraft) {
      const clean = validateFieldDraft(draft, opts.validateGeometry);
      return fromWire(await request<Field>("POST", "/fields", { ...clean, id: crypto.randomUUID() }));
    },
    async updateField(id, patch) {
      checkId(id, "Field");
      return fromWire(await request<Field>("PATCH", `/fields/${enc(id)}`, validateFieldPatch(patch, opts.validateGeometry)));
    },
    async deleteField(id) {
      checkId(id, "Field");
      try {
        await request<void>("DELETE", `/fields/${enc(id)}`);
      } catch (e) {
        if (!(e instanceof SyncError && e.code === "not_found")) throw e;
      }
    },
    async clear() {
      await request<void>("DELETE", "");
    },
  };
}

/** Field as sent to the server (no schemaVersion/areaM2 extras beyond the contract). */
export function toWire(f: Field) {
  const { schemaVersion, ...rest } = f;
  return { ...rest, schemaVersion };
}

/** Drop server-only derived properties so records compare equal to local ones. */
export function fromWire(f: Field & { areaM2?: number }): Field {
  const { areaM2, ...rest } = f;
  void areaM2;
  return rest as Field;
}
