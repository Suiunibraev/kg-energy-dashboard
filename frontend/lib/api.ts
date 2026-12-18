"use client";

import { useEffect, useState } from "react";

// Same-origin by default (Next.js rewrites /api/v1 to the backend). Override for static hosting.
export const API_BASE = (process.env.NEXT_PUBLIC_API_URL ?? "").replace(/\/$/, "") + "/api/v1";

type Entry = { at: number; promise: Promise<unknown>; value?: unknown; error?: Error };
const cache = new Map<string, Entry>();
const TTL = 5 * 60 * 1000;

export function fetchJson<T>(path: string): Promise<T> {
  const hit = cache.get(path);
  if (hit && Date.now() - hit.at < TTL && !hit.error) return hit.promise as Promise<T>;
  const entry: Entry = { at: Date.now(), promise: Promise.resolve() };
  entry.promise = fetch(API_BASE + path, { headers: { Accept: "application/json" } })
    .then(async (r) => {
      if (!r.ok) {
        let detail = r.statusText;
        try { detail = (await r.json()).detail ?? detail; } catch {}
        throw new Error(`${r.status}: ${detail}`);
      }
      return r.json();
    })
    .then((v) => { entry.value = v; return v; })
    .catch((e: Error) => { entry.error = e; throw e; });
  cache.set(path, entry);
  return entry.promise as Promise<T>;
}

export interface ApiState<T> { data: T | undefined; error: Error | undefined; loading: boolean }

/** Fetch with an in-memory cache. Keeps the previous value while a new key loads (smooth transitions). */
export function useApi<T>(path: string | null): ApiState<T> {
  const cached = path ? (cache.get(path)?.value as T | undefined) : undefined;
  const [state, setState] = useState<ApiState<T>>({ data: cached, error: undefined, loading: !cached && !!path });
  useEffect(() => {
    if (!path) return;
    let alive = true;
    const hit = cache.get(path)?.value as T | undefined;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- sync with the shared cache when the key changes
    if (hit) setState({ data: hit, error: undefined, loading: false });
    else setState((s) => ({ ...s, loading: true }));
    fetchJson<T>(path)
      .then((data) => alive && setState({ data, error: undefined, loading: false }))
      .catch((error: Error) => alive && setState((s) => ({ data: s.data, error, loading: false })));
    return () => { alive = false; };
  }, [path]);
  return state;
}

export const exportUrl = (id: string) => `${API_BASE}/exports/${id}.csv`;

/** Client-side CSV for a chart's current selection. */
export function downloadCsv(filename: string, rows: Record<string, unknown>[]) {
  if (!rows.length) return;
  const cols = Object.keys(rows[0]);
  const esc = (v: unknown) => {
    const s = v === null || v === undefined ? "" : String(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const csv = [cols.join(","), ...rows.map((r) => cols.map((c) => esc(r[c])).join(","))].join("\n");
  const url = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: filename });
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
