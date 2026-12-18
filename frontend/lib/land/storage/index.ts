/**
 * Entry point for My Land storage. Safe to import during SSR: nothing touches `window`,
 * `indexedDB` or `navigator` until a function is called.
 */
import type { LandRepository } from "../repository";
import { createIndexedDbRepository } from "./indexeddb";
import { createMemoryRepository } from "./memory";
import type { GeometryValidator } from "./validate";

export { LandStorageError, isLandStorageError, type LandStorageErrorCode } from "./errors";
export { createIndexedDbRepository, LAND_DB_NAME, LAND_DB_VERSION, type IndexedDbLandRepository } from "./indexeddb";
export { createMemoryRepository } from "./memory";
export { NAME_MAX_LENGTH, NOTES_MAX_LENGTH, isIsoDate, type GeometryValidator } from "./validate";

export interface LandRepositoryHandle {
  repo: LandRepository;
  /** false = data lives only in memory and is lost when the page closes (e.g. private browsing). */
  persistent: boolean;
}

let singleton: Promise<LandRepositoryHandle> | undefined;

/**
 * Browser singleton. Opens IndexedDB once; if that fails, falls back to an in-memory repository
 * with `persistent: false`. Never rejects. `validateGeometry` is only used on the first call.
 *
 * On the server (SSR) a fresh, non-cached memory repository is returned so no data can be shared
 * between requests.
 */
export function getLandRepository(opts: { validateGeometry?: GeometryValidator } = {}): Promise<LandRepositoryHandle> {
  if (typeof window === "undefined") {
    return Promise.resolve({ repo: createMemoryRepository(opts), persistent: false });
  }
  singleton ??= (async () => {
    if (typeof indexedDB !== "undefined") {
      const repo = createIndexedDbRepository(opts);
      try {
        await repo.ready();
        return { repo, persistent: true };
      } catch {
        repo.close();
      }
    }
    return { repo: createMemoryRepository(opts), persistent: false };
  })();
  return singleton;
}

/**
 * Ask the browser to protect this site's storage from automatic eviction.
 * Returns true/false for the browser's answer, or undefined when the API is unavailable.
 * Some browsers show a prompt, so only call this in response to a user action.
 */
export async function requestPersistentStorage(): Promise<boolean | undefined> {
  if (typeof navigator === "undefined" || !navigator.storage?.persist) return undefined;
  try {
    if (await navigator.storage.persisted?.()) return true;
    return await navigator.storage.persist();
  } catch {
    return undefined;
  }
}

/** Whether storage is already persistent (no prompt). undefined when the API is unavailable. */
export async function isStoragePersisted(): Promise<boolean | undefined> {
  if (typeof navigator === "undefined" || !navigator.storage?.persisted) return undefined;
  try {
    return await navigator.storage.persisted();
  } catch {
    return undefined;
  }
}
