"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { measurePolygon, validateBoundary } from "@/lib/land/geometry";
import type { ImportCandidate } from "@/lib/land/geojson";
import { commitAndRefresh, type ImportTarget, type LandRepository, type NewFarmEdit } from "@/lib/land/repository";
import { getLandRepository, isLandStorageError } from "@/lib/land/storage";
import type { Farm, Field, FieldDraft, FieldMeasurement } from "@/lib/land/types";
import { openLandChanges } from "@/lib/land/changes";

export interface LandState {
  status: "loading" | "ready" | "error";
  /** false when the browser refused IndexedDB and data lives only in memory. */
  persistent: boolean;
  farms: Farm[];
  fields: Field[];
  error?: string;
  refreshFailed?: boolean;
  /** Counts re-reads caused by a change made in another tab. */
  remoteRev: number;
}

/** User-readable message for any storage or validation error. */
export function errorMessage(e: unknown): string {
  if (isLandStorageError(e)) return e.message;
  if (e instanceof Error && e.message) return e.message;
  return "Something went wrong while saving. Your data was not changed.";
}

/**
 * Farms and fields from the browser-local repository (IndexedDB).
 * Every mutation re-reads the lists so the UI always shows what is actually stored.
 */
export function useLand() {
  const repoRef = useRef<LandRepository | null>(null);
  const [state, setState] = useState<LandState>({ status: "loading", persistent: true, farms: [], fields: [], remoteRev: 0 });
  const changes = useRef<ReturnType<typeof openLandChanges> | null>(null);

  const reload = useCallback(async (remote = false) => {
    const repo = repoRef.current;
    if (!repo) return;
    const [farms, fields] = await Promise.all([repo.listFarms(), repo.listFields()]);
    setState((s) => {
      // A field that did not change keeps its object, so an open panel is not restarted by an unrelated save.
      const before = new Map(s.fields.map((f) => [f.id, f]));
      const kept = fields.map((f) => (before.get(f.id)?.updatedAt === f.updatedAt ? before.get(f.id)! : f));
      return { ...s, status: "ready", farms, fields: kept, refreshFailed: false, error: undefined, remoteRev: s.remoteRev + (remote ? 1 : 0) };
    });
  }, []);

  useEffect(() => {
    const channel = openLandChanges();
    changes.current = channel;
    channel.subscribe(() => void reload(true).catch(() => setState((s) => ({ ...s, refreshFailed: true }))));
    return () => {
      channel.close();
      changes.current = null;
    };
  }, [reload]);

  useEffect(() => {
    let alive = true;
    getLandRepository({ validateGeometry: validateBoundary })
      .then(async ({ repo, persistent }) => {
        if (!alive) return;
        repoRef.current = repo;
        setState((s) => ({ ...s, persistent }));
        await reload();
      })
      .catch((e) => alive && setState((s) => ({ ...s, status: "error", error: errorMessage(e) })));
    return () => {
      alive = false;
    };
  }, [reload]);

  const run = useCallback(
    async <T,>(fn: (repo: LandRepository) => Promise<T>): Promise<T> => {
      const repo = repoRef.current;
      if (!repo) throw new Error("Storage is still opening. Try again in a moment.");
      const commit = async () => {
        const out = await fn(repo);
        changes.current?.announce();
        return out;
      };
      return commitAndRefresh(commit, () => reload(), () => setState((s) => ({ ...s, refreshFailed: true })));
    },
    [reload],
  );

  const actions = useMemo(
    () => ({
      saveWithNewFarm: (name: string, edit: NewFarmEdit) => run((r) => r.saveWithNewFarm(name, edit)),
      importFields: (rows: ImportCandidate[], target: ImportTarget) => run((r) => r.importFields(rows, target)),
      createFarm: (name: string) => run((r) => r.createFarm(name)),
      renameFarm: (id: string, name: string) => run((r) => r.renameFarm(id, name)),
      deleteFarm: (id: string) => run((r) => r.deleteFarm(id)),
      createField: (draft: FieldDraft) => run((r) => r.createField(draft)),
      updateField: (id: string, patch: Partial<FieldDraft>) => run((r) => r.updateField(id, patch)),
      deleteField: (id: string) => run((r) => r.deleteField(id)),
    }),
    [run],
  );

  // Measurements are derived from the stored geometry every time, never stored.
  const measurements = useMemo(() => {
    const m = new Map<string, FieldMeasurement>();
    for (const f of state.fields) {
      try {
        m.set(f.id, measurePolygon(f.boundary.geometry));
      } catch {
        /* a corrupt record is shown without measurements */
      }
    }
    return m;
  }, [state.fields]);

  return { ...state, measurements, actions, retryRefresh: () => reload().catch(() => setState((s) => ({ ...s, refreshFailed: true }))) };
}
