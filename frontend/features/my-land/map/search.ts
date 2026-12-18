/**
 * Place search for My Land — a Nominatim client that follows the OSMF usage policy:
 *  - at most 1 request per second (requests are serialised through a module-level queue)
 *  - NO autocomplete: call `searchPlaces` only on explicit submit
 *  - results cached in memory (same query → no second request)
 *  - abortable (AbortSignal); an aborted call that is still waiting in the queue never hits the network
 *  - attribution: show NOMINATIM_ATTRIBUTION next to results
 * The browser sets Referer automatically; a custom User-Agent cannot be set from browser fetch.
 *
 * Plain "lat, lon" input (e.g. "42.87, 74.59") is parsed locally without any request.
 */
import { parseCoordinateQuery } from "@/lib/land/coords";
import type { LngLat } from "@/lib/land/types";

export const NOMINATIM_ENDPOINT = "https://nominatim.openstreetmap.org/search";
export const NOMINATIM_ATTRIBUTION_HTML =
  'Search by <a href="https://nominatim.openstreetmap.org" target="_blank" rel="noopener">Nominatim</a>, ' +
  'data <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap contributors</a>';
export const NOMINATIM_ATTRIBUTION_TEXT = "Search: Nominatim · © OpenStreetMap contributors";

/** Kyrgyzstan viewbox used to bias results (lon1,lat1,lon2,lat2). */
const KG_VIEWBOX = "69.2,43.3,80.3,39.1";
const MIN_INTERVAL_MS = 1000;
const CACHE_MAX = 100;

export interface PlaceResult {
  id: string;
  /** Short name (first part of display name). */
  name: string;
  /** Full Nominatim display name. */
  displayName: string;
  lngLat: LngLat;
  /** [west, south, east, north] or null. */
  bbox: [number, number, number, number] | null;
  category: string;
  type: string;
  /** "coordinates" when parsed locally, "nominatim" otherwise. */
  source: "nominatim" | "coordinates";
}

export type SearchErrorCode = "aborted" | "rate_limited" | "http" | "network" | "bad_response";

export class SearchError extends Error {
  constructor(
    public code: SearchErrorCode,
    message: string,
  ) {
    super(message);
    this.name = "SearchError";
  }
}

export interface SearchOptions {
  signal?: AbortSignal;
  /** ISO 3166-1 alpha-2 codes, comma separated. Default "kg". Pass null to search worldwide. */
  countryCodes?: string | null;
  limit?: number;
}

/* ───────────────────────── coordinates ───────────────────────── */

/** Coordinate input ("42.87, 74.59", DMS, hemisphere letters) is parsed by lib/land/coords.ts. */
export function parseCoordinates(input: string): LngLat | null {
  return parseCoordinateQuery(input)?.lngLat ?? null;
}

/* ───────────────────────── throttle + cache ───────────────────────── */

const cache = new Map<string, PlaceResult[]>();
let queue: Promise<unknown> = Promise.resolve();
let lastRequestAt = 0;

function abortError(): SearchError {
  return new SearchError("aborted", "Search cancelled");
}

function wait(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(abortError());
    const t = setTimeout(() => {
      signal?.removeEventListener("abort", onAbort);
      resolve();
    }, ms);
    const onAbort = () => {
      clearTimeout(t);
      reject(abortError());
    };
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

interface NominatimItem {
  place_id: number;
  lat: string;
  lon: string;
  display_name: string;
  name?: string;
  category?: string;
  class?: string;
  type?: string;
  boundingbox?: [string, string, string, string]; // [south, north, west, east]
}

function toResult(item: NominatimItem): PlaceResult | null {
  const lon = Number(item.lon);
  const lat = Number(item.lat);
  if (!Number.isFinite(lon) || !Number.isFinite(lat)) return null;
  let bbox: PlaceResult["bbox"] = null;
  if (item.boundingbox?.length === 4) {
    const [s, n, w, e] = item.boundingbox.map(Number);
    if ([s, n, w, e].every(Number.isFinite)) bbox = [w, s, e, n];
  }
  return {
    id: String(item.place_id),
    name: item.name || item.display_name.split(",")[0].trim(),
    displayName: item.display_name,
    lngLat: [lon, lat],
    bbox,
    category: item.category ?? item.class ?? "",
    type: item.type ?? "",
    source: "nominatim",
  };
}

/**
 * Search places. Call only on explicit user submit (never per keystroke).
 * Rejects with SearchError (code "aborted" when the signal fires).
 */
export async function searchPlaces(query: string, opts: SearchOptions = {}): Promise<PlaceResult[]> {
  const q = query.trim().replace(/\s+/g, " ");
  if (!q) return [];

  const parsed = parseCoordinateQuery(q);
  const coords = parsed?.lngLat;
  if (coords) {
    return [
      {
        id: `coord:${coords[0]},${coords[1]}`,
        name: `${coords[1].toFixed(5)}, ${coords[0].toFixed(5)}`,
        displayName: parsed?.note ?? "Coordinates (latitude, longitude)",
        lngLat: coords,
        bbox: null,
        category: "coordinates",
        type: "coordinates",
        source: "coordinates",
      },
    ];
  }

  const countryCodes = opts.countryCodes === undefined ? "kg" : opts.countryCodes;
  const limit = Math.min(Math.max(opts.limit ?? 6, 1), 20);
  const key = `${q.toLowerCase()}|${countryCodes ?? "*"}|${limit}`;
  const hit = cache.get(key);
  if (hit) return hit;

  const params = new URLSearchParams({ format: "jsonv2", limit: String(limit), "accept-language": "en", q });
  if (countryCodes) params.set("countrycodes", countryCodes);
  params.set("viewbox", KG_VIEWBOX); // bias only (bounded=0)
  const url = `${NOMINATIM_ENDPOINT}?${params.toString()}`;

  // Serialise through the queue so two concurrent calls still respect 1 req/s.
  const run = async (): Promise<PlaceResult[]> => {
    if (opts.signal?.aborted) throw abortError();
    const again = cache.get(key);
    if (again) return again;
    const since = Date.now() - lastRequestAt;
    if (since < MIN_INTERVAL_MS) await wait(MIN_INTERVAL_MS - since, opts.signal);
    lastRequestAt = Date.now();
    let res: Response;
    try {
      res = await fetch(url, { signal: opts.signal, headers: { Accept: "application/json" } });
    } catch (err) {
      if ((err as Error)?.name === "AbortError") throw abortError();
      throw new SearchError("network", "Place search is unreachable. Check your connection and try again.");
    }
    if (res.status === 429) throw new SearchError("rate_limited", "Too many searches. Wait a few seconds and try again.");
    if (!res.ok) throw new SearchError("http", `Place search failed (HTTP ${res.status}).`);
    let body: unknown;
    try {
      body = await res.json();
    } catch {
      throw new SearchError("bad_response", "Place search returned an unreadable response.");
    }
    if (!Array.isArray(body)) throw new SearchError("bad_response", "Place search returned an unexpected response.");
    const results = (body as NominatimItem[]).map(toResult).filter((r): r is PlaceResult => r !== null);
    cache.set(key, results);
    if (cache.size > CACHE_MAX) cache.delete(cache.keys().next().value as string);
    return results;
  };

  const p = queue.then(run, run);
  queue = p.catch(() => undefined);
  return p;
}

/** Test helper: forget cached results and the throttle clock. */
export function _resetSearchState(): void {
  cache.clear();
  lastRequestAt = 0;
  queue = Promise.resolve();
}
