"use client";

/**
 * Phase 5 (development flag NEXT_PUBLIC_LAND_SYNC=1): opt-in copy of this device's fields to an
 * account. Hidden entirely when the flag is off. Without a configured sign-in provider it says
 * so and does nothing (fail closed). The fields on this device are never changed here.
 */
import { CloudUpload, LoaderCircle } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { measurePolygon } from "@/lib/land/geometry";
import { createHttpRepository, LAND_API_BASE, SyncError } from "@/lib/land/storage/http";
import { previewMigration, rollbackMigration, runMigration, type MigrationReceipt } from "@/lib/land/sync/migration";
import { beginSignIn, completeSignIn, currentToken, oidcConfigFromEnv, signOut } from "@/lib/land/sync/oidc";
import type { Farm, Field } from "@/lib/land/types";
import { ActionButton, Dialog } from "../parts";

export const CLOUD_SYNC_FLAG = process.env.NEXT_PUBLIC_LAND_SYNC === "1";
const RECEIPT_KEY = "dala.sync.lastReceipt";

const syncMessage = (e: unknown) =>
  e instanceof SyncError
    ? e.syncCode === "session_expired" ? "Your session has expired. Sign in again; your fields are still on this device."
      : e.syncCode === "sync_unavailable" ? "Cloud sync is not available on this server."
      : e.message
    : e instanceof Error ? e.message : "Something went wrong.";

export function CloudSyncButton({ farms, fields, onExportAll }: { farms: Farm[]; fields: Field[]; onExportAll: () => void }) {
  const [open, setOpen] = useState(false);
  const [returnError, setReturnError] = useState<string | null>(null);
  // finish a sign-in that returned to this page
  useEffect(() => {
    if (!CLOUD_SYNC_FLAG) return;
    const cfg = oidcConfigFromEnv(window.location.origin);
    if (!cfg) return;
    completeSignIn(cfg, window.location.href, sessionStorage).then(
      (s) => { if (s) { history.replaceState(null, "", window.location.pathname); setOpen(true); } },
      (e) => { history.replaceState(null, "", window.location.pathname); setReturnError(syncMessage(e)); setOpen(true); },
    );
  }, []);
  if (!CLOUD_SYNC_FLAG) return null;
  return (
    <>
      <ActionButton tone="ghost" onClick={() => setOpen(true)} title="Copy fields to an account (development preview)"><CloudUpload size={14} />Cloud sync</ActionButton>
      {open && <CloudSyncDialog farms={farms} fields={fields} onExportAll={onExportAll} initialError={returnError} onClose={() => setOpen(false)} />}
    </>
  );
}

function CloudSyncDialog({ farms, fields, onExportAll, initialError, onClose }: { farms: Farm[]; fields: Field[]; onExportAll: () => void; initialError: string | null; onClose: () => void }) {
  const cfg = useMemo(() => oidcConfigFromEnv(window.location.origin), []);
  const [token, setToken] = useState(() => currentToken(sessionStorage));
  const [includeNotes, setIncludeNotes] = useState(false);
  const [exported, setExported] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(initialError);
  const [receipt, setReceipt] = useState<MigrationReceipt | null>(() => {
    try { return JSON.parse(sessionStorage.getItem(RECEIPT_KEY) ?? "null"); } catch { return null; }
  });
  const [serverAvailable, setServerAvailable] = useState<boolean | null>(null);
  const ctrl = useRef<AbortController | null>(null);
  const preview = useMemo(() => previewMigration(farms, fields, includeNotes, (g) => measurePolygon(g).areaHa), [farms, fields, includeNotes]);

  useEffect(() => {
    fetch(`${LAND_API_BASE}/status`, { cache: "no-store", credentials: "omit" })
      .then((r) => r.json()).then((j) => setServerAvailable(!!j.available), () => setServerAvailable(false));
  }, []);

  const repo = () => createHttpRepository({ getToken: async () => currentToken(sessionStorage), signal: ctrl.current?.signal });
  const keepReceipt = (r: MigrationReceipt | null) => {
    setReceipt(r);
    if (r) sessionStorage.setItem(RECEIPT_KEY, JSON.stringify(r)); else sessionStorage.removeItem(RECEIPT_KEY);
  };

  async function copy() {
    setBusy(true); setError(null);
    ctrl.current = new AbortController();
    try {
      // An interrupted copy continues from its stored receipt, so records it created stay undoable.
      const r = await runMigration(repo().request, farms, fields, { includeNotes, signal: ctrl.current.signal, onProgress: keepReceipt, previous: receipt });
      keepReceipt(r);
    } catch (e) {
      setError(syncMessage(e) + " Nothing on this device was changed. Copying again is safe.");
      if (e instanceof SyncError && e.syncCode === "session_expired") { signOut(sessionStorage); setToken(null); }
    } finally {
      setBusy(false);
    }
  }

  async function rollback() {
    if (!receipt) return;
    setBusy(true); setError(null);
    try {
      const r = await rollbackMigration(repo().request, receipt);
      keepReceipt(null);
      const kept = r.keptEdited.length + r.keptNonEmptyFarms.length;
      if (kept) setError(`Removed ${r.deletedFields} field(s) and ${r.deletedFarms} farm(s). Kept ${r.keptEdited.length} record(s) changed in the account after the copy and ${r.keptNonEmptyFarms.length} farm(s) that still have other fields.`);
    } catch (e) {
      setError(syncMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog title="Cloud sync (development preview)" onClose={() => { ctrl.current?.abort(); onClose(); }}>
      <div className="grid gap-3 text-[12.5px] leading-relaxed">
        <p>Your fields are saved on this device. Cloud sync copies them to an account so you can open them on another device. It is off unless you start it, and it never deletes or changes the fields here.</p>
        {serverAvailable === false && <p role="status" className="text-warn">Cloud sync is not available on this server. Your fields stay on this device.</p>}
        {!cfg && <p role="status" className="text-warn">No sign-in provider is configured, so cloud sync cannot be used here.</p>}
        {error && <p role="alert" className="text-warn">{error}</p>}
        {cfg && serverAvailable && !token && (
          <ActionButton tone="primary" onClick={async () => { try { window.location.assign(await beginSignIn(cfg, sessionStorage)); } catch (e) { setError(syncMessage(e)); } }}>Sign in</ActionButton>
        )}
        {cfg && serverAvailable && token && (
          <>
            <div className="border border-line p-2">
              <p><strong>{preview.fields}</strong> fields in <strong>{preview.farms}</strong> farms, {preview.totalAreaHa.toFixed(2)} ha in total, will be copied.</p>
              <ul className="list-disc pl-5 text-faint">{preview.perFarm.map((f) => <li key={f.id}>{f.name}: {f.fields} fields, {f.areaHa.toFixed(2)} ha</li>)}</ul>
              <p className="text-faint">Not copied: {preview.notIncluded.join("; ")}.</p>
            </div>
            <label className="flex items-center gap-2"><input type="checkbox" checked={includeNotes} onChange={(e) => setIncludeNotes(e.target.checked)} />Include field notes ({preview.fieldsWithNotes} fields have notes)</label>
            <div className="flex flex-wrap gap-2">
              <ActionButton tone="ghost" onClick={() => { onExportAll(); setExported(true); }}>1. Download a backup (GeoJSON)</ActionButton>
              <ActionButton tone="primary" disabled={!exported || busy || !preview.fields} onClick={copy}>{busy ? <LoaderCircle size={14} className="animate-spin" /> : null}2. Copy to my account</ActionButton>
              {busy && <ActionButton tone="ghost" onClick={() => ctrl.current?.abort()}>Stop after this batch</ActionButton>}
            </div>
            {receipt && (
              <div role="status" className="border border-line p-2">
                <p>{receipt.complete ? "Copy finished." : `Copy stopped after ${receipt.batchesDone} of ${receipt.batchesTotal} batches; copy again to continue.`} New on the account: {receipt.createdFields.length} fields, {receipt.createdFarms.length} farms. Already there: {receipt.unchanged}.{receipt.conflicts.length ? ` ${receipt.conflicts.length} records differ from the account copy and were not overwritten.` : ""}</p>
                <ActionButton tone="ghost" disabled={busy} onClick={rollback}>Undo this copy (removes only what it added to the account)</ActionButton>
              </div>
            )}
            <ActionButton tone="ghost" onClick={() => { signOut(sessionStorage); setToken(null); }}>Sign out on this device (fields here stay)</ActionButton>
          </>
        )}
      </div>
    </Dialog>
  );
}
