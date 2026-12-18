import { wrap, type DBSchema, type IDBPDatabase, type IDBPTransaction, type StoreNames } from "idb";
import { prepareImport, prepareNewFarm } from "./batch";
import type { LandRepository } from "../repository";
import type { Farm, Field, FieldDraft } from "../types";
import { LandStorageError, toLandStorageError } from "./errors";
import {
  buildFarm,
  buildField,
  byNameThenCreated,
  mergeField,
  notFound,
  renamedFarm,
  unknownFarm,
  validateFieldDraft,
  validateFieldPatch,
  validateName,
  type GeometryValidator,
} from "./validate";

export const LAND_DB_NAME = "dala-my-land";
export const LAND_DB_VERSION = 1;

export interface LandDbSchema extends DBSchema {
  farms: { key: string; value: Farm };
  fields: { key: string; value: Field; indexes: { byFarm: string } };
}

type LandDb = IDBPDatabase<LandDbSchema>;
type UpgradeTx = IDBPTransaction<LandDbSchema, StoreNames<LandDbSchema>[], "versionchange">;

/**
 * Schema migrations, keyed by the version they upgrade TO. On open, every step above the
 * stored version runs in order inside the single versionchange transaction, so a user jumping
 * from v1 to v3 gets v2 then v3. To change the schema: bump LAND_DB_VERSION and add a step;
 * never edit an existing step. Record-level changes should also bump Field.schemaVersion.
 */
const MIGRATIONS: Record<number, (db: LandDb, tx: UpgradeTx) => void> = {
  1: (db) => {
    db.createObjectStore("farms", { keyPath: "id" });
    const fields = db.createObjectStore("fields", { keyPath: "id" });
    fields.createIndex("byFarm", "farmId", { unique: false });
  },
};

function upgrade(db: LandDb, oldVersion: number, newVersion: number | null, tx: UpgradeTx): void {
  const target = newVersion ?? LAND_DB_VERSION;
  for (let v = oldVersion + 1; v <= target; v++) {
    const step = MIGRATIONS[v];
    if (!step) throw new Error(`Missing My Land database migration to version ${v}`);
    step(db, tx); // synchronous: only queue IDB requests, never await other work here
  }
}

export interface IndexedDbRepositoryOptions {
  dbName?: string;
  /** Defaults to the global `indexedDB`. Tests pass a fake-indexeddb IDBFactory. */
  idbFactory?: IDBFactory;
  validateGeometry?: GeometryValidator;
  now?: () => Date;
}

export interface IndexedDbLandRepository extends LandRepository {
  /** Opens the database (runs migrations). Rejects with LandStorageError if IndexedDB cannot be used. */
  ready(): Promise<void>;
  /** Closes the connection; the next call reopens it. */
  close(): void;
}

function openLandDb(factory: IDBFactory, name: string): Promise<LandDb> {
  return new Promise<LandDb>((resolve, rejectOnce) => {
    let settled = false;
    const reject = (e: LandStorageError) => {
      settled = true;
      rejectOnce(e);
    };
    let request: IDBOpenDBRequest;
    try {
      request = factory.open(name, LAND_DB_VERSION);
    } catch (e) {
      reject(toLandStorageError(e));
      return;
    }
    request.addEventListener("upgradeneeded", (event) => {
      try {
        upgrade(
          wrap(request.result) as unknown as LandDb,
          event.oldVersion,
          event.newVersion,
          wrap(request.transaction!) as unknown as UpgradeTx,
        );
      } catch (e) {
        request.transaction?.abort();
        reject(new LandStorageError("unavailable", "Your saved fields could not be upgraded to the new format.", { cause: e }));
      }
    });
    request.addEventListener("blocked", () => {
      reject(
        new LandStorageError(
          "blocked",
          "My Land is open in another tab with an older version. Close the other tabs and reload this page.",
        ),
      );
    });
    request.addEventListener("success", () => {
      // A blocked open can still succeed later; we already gave up, so release the connection.
      if (settled) request.result.close();
      else resolve(wrap(request.result) as unknown as LandDb);
    });
    request.addEventListener("error", (event) => {
      event.preventDefault();
      reject(toLandStorageError(request.error));
    });
  });
}

/** IndexedDB-backed LandRepository. Data stays in this browser profile; nothing is sent anywhere. */
export function createIndexedDbRepository(opts: IndexedDbRepositoryOptions = {}): IndexedDbLandRepository {
  const dbName = opts.dbName ?? LAND_DB_NAME;
  const now = opts.now ?? (() => new Date());
  const validateGeometry = opts.validateGeometry;
  let dbPromise: Promise<LandDb> | undefined;

  function db(): Promise<LandDb> {
    if (!dbPromise) {
      const factory = opts.idbFactory ?? (typeof indexedDB === "undefined" ? undefined : indexedDB);
      if (!factory) {
        return Promise.reject(new LandStorageError("unavailable", "This browser cannot save data on this device."));
      }
      const p = openLandDb(factory, dbName).then((conn) => {
        // Another tab wants to upgrade: step aside so it is not blocked; we reopen on next use.
        conn.addEventListener("versionchange", () => {
          conn.close();
          if (dbPromise === p) dbPromise = undefined;
        });
        conn.addEventListener("close", () => {
          if (dbPromise === p) dbPromise = undefined;
        });
        return conn;
      });
      p.catch(() => {
        if (dbPromise === p) dbPromise = undefined; // allow a retry
      });
      dbPromise = p;
    }
    return dbPromise;
  }

  /** Run `fn` in one transaction; aborts (rolls back) if it throws. Errors become LandStorageError. */
  async function inTx<T, S extends ("farms" | "fields")[], M extends IDBTransactionMode>(
    stores: S,
    mode: M,
    fn: (tx: IDBPTransaction<LandDbSchema, S, M>) => Promise<T>,
  ): Promise<T> {
    try {
      const conn = await db();
      const tx = conn.transaction(stores, mode);
      try {
        const result = await fn(tx);
        await tx.done;
        return result;
      } catch (e) {
        tx.done.catch(() => {});
        try {
          tx.abort();
        } catch {
          // already finished
        }
        throw e;
      }
    } catch (e) {
      throw toLandStorageError(e);
    }
  }

  return {
    async ready() {
      try {
        await db();
      } catch (e) {
        throw toLandStorageError(e);
      }
    },

    close() {
      const p = dbPromise;
      dbPromise = undefined;
      p?.then((conn) => conn.close()).catch(() => {});
    },

    async listFarms() {
      const farms = await inTx(["farms"], "readonly", (tx) => tx.objectStore("farms").getAll());
      return farms.sort(byNameThenCreated);
    },

    async createFarm(name: string) {
      const farm = buildFarm(name, now);
      await inTx(["farms"], "readwrite", (tx) => tx.objectStore("farms").add(farm));
      return farm;
    },

    async renameFarm(id: string, name: string) {
      const clean = validateName(name, "Farm name");
      return inTx(["farms"], "readwrite", async (tx) => {
        const store = tx.objectStore("farms");
        const farm = await store.get(id);
        if (!farm) throw notFound("Farm");
        const next = renamedFarm(farm, clean, now);
        await store.put(next);
        return next;
      });
    },

    async deleteFarm(id: string) {
      await inTx(["farms", "fields"], "readwrite", async (tx) => {
        const fields = tx.objectStore("fields");
        const fieldIds = await fields.index("byFarm").getAllKeys(id);
        await Promise.all([...fieldIds.map((k) => fields.delete(k)), tx.objectStore("farms").delete(id)]);
      });
    },

    async saveWithNewFarm(name, edit) {
      return inTx(["farms", "fields"], "readwrite", async (tx) => {
        const fields = tx.objectStore("fields");
        const existing = edit.kind === "move" ? await fields.get(edit.id) : undefined;
        const next = prepareNewFarm(name, edit, existing, now, validateGeometry);
        await tx.objectStore("farms").add(next.farm);
        if (edit.kind === "move") await fields.put(next.field);
        else await fields.add(next.field);
        return next.field;
      });
    },

    async importFields(rows, target) {
      return inTx(["farms", "fields"], "readwrite", async (tx) => {
        const farms = tx.objectStore("farms");
        const fields = tx.objectStore("fields");
        const [parents, saved] = await Promise.all([farms.getAll(), fields.getAll()]);
        const batch = prepareImport(rows, target, parents, saved, now, validateGeometry);
        const writes: Promise<unknown>[] = [];
        try {
          for (const farm of batch.farms) writes.push(farms.add(farm));
          for (const field of batch.fields) writes.push(fields.add(field));
        } catch (e) {
          // A request that throws at once aborts the transaction; the earlier requests then
          // reject with AbortError and must not surface as unhandled rejections.
          for (const w of writes) w.catch(() => {});
          throw e;
        }
        await Promise.all(writes);
        return batch;
      });
    },

    async listFields(farmId?: string) {
      const list = await inTx(["fields"], "readonly", (tx) => {
        const store = tx.objectStore("fields");
        return farmId === undefined ? store.getAll() : store.index("byFarm").getAll(farmId);
      });
      return list.sort(byNameThenCreated);
    },

    async getField(id: string) {
      return inTx(["fields"], "readonly", (tx) => tx.objectStore("fields").get(id));
    },

    async createField(draft: FieldDraft) {
      const clean = validateFieldDraft(draft, validateGeometry);
      return inTx(["farms", "fields"], "readwrite", async (tx) => {
        if (!(await tx.objectStore("farms").getKey(clean.farmId))) throw unknownFarm();
        const field = buildField(clean, now);
        await tx.objectStore("fields").add(field);
        return field;
      });
    },

    async updateField(id: string, patch: Partial<FieldDraft>) {
      const clean = validateFieldPatch(patch, validateGeometry);
      return inTx(["farms", "fields"], "readwrite", async (tx) => {
        const store = tx.objectStore("fields");
        const existing = await store.get(id);
        if (!existing) throw notFound("Field");
        if (clean.farmId !== undefined && !(await tx.objectStore("farms").getKey(clean.farmId))) throw unknownFarm();
        const next = mergeField(existing, clean, now);
        await store.put(next);
        return next;
      });
    },

    async deleteField(id: string) {
      await inTx(["fields"], "readwrite", (tx) => tx.objectStore("fields").delete(id));
    },

    async clear() {
      await inTx(["farms", "fields"], "readwrite", (tx) =>
        Promise.all([tx.objectStore("farms").clear(), tx.objectStore("fields").clear()]),
      );
    },
  };
}
