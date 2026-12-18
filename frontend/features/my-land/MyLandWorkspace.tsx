"use client";

import {
  Check,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Compass,
  Download,
  FolderPlus,
  Layers,
  LoaderCircle,
  LocateFixed,
  Maximize2,
  Minimize2,
  Minus,
  Pencil,
  Plus,
  Redo2,
  Satellite,
  Scan,
  Sprout,
  Trash2,
  Undo2,
  Upload,
  X,
} from "lucide-react";
import { AnimatePresence, motion, MotionConfig } from "motion/react";
import dynamic from "next/dynamic";
import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { Label } from "@/components/ui";
import { formatAreaAuto, formatLngLat } from "@/lib/land/format";
import { measureLine, measurePolygon, validateBoundary } from "@/lib/land/geometry";
import { downloadText, exportFileName, fieldsToFeatureCollection, GeoJsonImportError, IMPORT_MAX_BYTES, parseGeoJsonImport, type ImportResult } from "@/lib/land/geojson";
import type { ImportTarget } from "@/lib/land/repository";
import { farmGroup, uniqueCandidates } from "@/lib/land/storage/batch";
import { requestPersistentStorage } from "@/lib/land/storage";
import { useApp } from "@/lib/store";
import { CROP_LABEL, IRRIGATION_LABEL, LAND_CLASS_LABEL, type CropType, type Farm, type Field, type FieldMeasurement, type LngLat, type PolygonGeometry, type ValidationIssue } from "@/lib/land/types";
import type { BasemapId, DrawMode, LandMapHandle, MapView } from "./map/LandMap";
import { AnalysisPanel } from "./analysis/AnalysisPanel";
import { CloudSyncButton } from "./sync/CloudSync";
import { getAnalysisStore } from "@/lib/land/analysis/store";
import { DRAFT_FIELD_ID } from "./map/constants";
import type { PlaceResult } from "./map/search";
import { ActionButton, AreaHeadline, ConfirmDialog, DeviceNotice, Dialog, emptyForm, FieldForm, IconButton, IssueList, MeasureTable, NEW_FARM, PlaceSearch, totalArea, type FieldFormValues } from "./parts";
import { errorMessage, useLand } from "./useLand";
import "./my-land.css";

const LandMap = dynamic(() => import("./map/LandMap").then((m) => m.LandMap), {
  ssr: false,
  loading: () => <MapLoading />,
});

/* ───────────────────────── layout helpers ───────────────────────── */

const DESKTOP = "(min-width: 1024px)";
function useDesktop() {
  return useSyncExternalStore(
    (cb) => {
      const mq = window.matchMedia(DESKTOP);
      mq.addEventListener("change", cb);
      return () => mq.removeEventListener("change", cb);
    },
    () => window.matchMedia(DESKTOP).matches,
    () => true,
  );
}

const LEFT_W = 336;
const RIGHT_W = 360;
const GAP = 12;

type Panel =
  | { kind: "none" }
  | { kind: "register" }
  | { kind: "details"; id: string }
  | { kind: "edit-details"; id: string }
  | { kind: "edit-boundary"; id: string };

interface Draft {
  geometry: PolygonGeometry | null;
  issues: ValidationIssue[];
}

interface Toast {
  id: number;
  text: string;
  tone: "ok" | "warn" | "error";
}

function MapLoading() {
  return (
    <div className="absolute inset-0 flex items-center justify-center bg-ink">
      <span className="t-label flex items-center gap-2"><LoaderCircle size={13} className="animate-spin" />Loading map</span>
    </div>
  );
}

/** Live measurement of whatever geometry is being drawn or edited. */
function measureDraft(g: PolygonGeometry | null, coords: LngLat[]): { m: FieldMeasurement | null; lineM: number | null } {
  if (g) {
    try {
      return { m: measurePolygon(g), lineM: null };
    } catch {
      return { m: null, lineM: null };
    }
  }
  return { m: null, lineM: coords.length >= 2 ? measureLine(coords) : null };
}

/**
 * Pointer and camera change on every mouse move. They live in a tiny external store so only the
 * info strip and the compass re-render, not the whole workspace.
 */
function createLiveStore() {
  let pointer: LngLat | null = null;
  let view: MapView | null = null;
  const listeners = new Set<() => void>();
  const emit = () => listeners.forEach((l) => l());
  return {
    setPointer: (p: LngLat | null) => {
      pointer = p;
      emit();
    },
    setView: (v: MapView) => {
      view = v;
      emit();
    },
    subscribe: (l: () => void) => {
      listeners.add(l);
      return () => {
        listeners.delete(l);
      };
    },
    pointer: () => pointer,
    view: () => view,
  };
}
type LiveStore = ReturnType<typeof createLiveStore>;
const useLivePointer = (s: LiveStore) => useSyncExternalStore(s.subscribe, s.pointer, () => null);
const useLiveView = (s: LiveStore) => useSyncExternalStore(s.subscribe, s.view, () => null);

function exportSlug(name: string, id: string) {
  const slug = name.toLowerCase().normalize("NFKD").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  return `dala-field-${slug || id.slice(0, 8)}`;
}

/* ───────────────────────── workspace ───────────────────────── */

export function MyLandWorkspace() {
  const land = useLand();
  const { farms, fields, measurements, actions } = land;
  const desktop = useDesktop();
  const map = useRef<LandMapHandle>(null);
  const root = useRef<HTMLDivElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  const [mode, setMode] = useState<DrawMode>("idle");
  const [panel, setPanel] = useState<Panel>({ kind: "none" });
  const [draft, setDraft] = useState<Draft | null>(null);
  const [live, setLive] = useState<{ g: PolygonGeometry | null; coords: LngLat[]; vertices: number }>({ g: null, coords: [], vertices: 0 });
  const [history, setHistory] = useState({ canUndo: false, canRedo: false });
  const [basemap, setBasemap] = useState<BasemapId>("satellite");
  const [showBoundaries, setShowBoundaries] = useState(true);
  const [showLabels, setShowLabels] = useState(false);
  const [layersOpen, setLayersOpen] = useState(false);
  const [leftOpen, setLeftOpen] = useState(true);
  const [sheetOpen, setSheetOpen] = useState(false);
  const [live$] = useState(createLiveStore);
  // Map errors (no WebGL) are shown by LandMap itself, on the map.
  const [, setMapStatus] = useState<{ state: "loading" | "ready" | "error"; message?: string }>({ state: "loading" });
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [confirm, setConfirm] = useState<null | { title: string; body: React.ReactNode; label: string; run: () => Promise<void> }>(null);
  const [importState, setImportState] = useState<null | { result: ImportResult; fileName: string }>(null);
  const [isFullscreen, setFullscreen] = useState(false);
  const reducedMotion = useApp((s) => s.reducedMotion);
  const persistAsked = useRef(false);

  // Mirrors of state for callbacks fired by the map (it reads callbacks through a ref, but the
  // values they compare against must be current at call time).
  const panelRef = useRef(panel);
  const savingBoundary = useRef(false);
  useEffect(() => {
    panelRef.current = panel;
  }, [panel]);

  const selectedId = panel.kind === "details" || panel.kind === "edit-details" || panel.kind === "edit-boundary" ? panel.id : null;
  const editingId = panel.kind === "edit-boundary" ? panel.id : null;
  const selected = selectedId ? fields.find((f) => f.id === selectedId) ?? null : null;

  const toast = useCallback((text: string, tone: Toast["tone"] = "ok") => {
    const id = Date.now() + Math.random();
    setToasts((t) => [...t.slice(-2), { id, text, tone }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), tone === "error" ? 7000 : 4200);
  }, []);

  useEffect(() => {
    const on = () => setFullscreen(document.fullscreenElement === root.current);
    document.addEventListener("fullscreenchange", on);
    return () => document.removeEventListener("fullscreenchange", on);
  }, []);

  const rightOpen = desktop && (panel.kind !== "none" || mode === "drawing");
  const padding = useMemo(
    () =>
      desktop
        ? { top: GAP, bottom: GAP, left: leftOpen ? LEFT_W + GAP * 2 : GAP, right: rightOpen ? RIGHT_W + GAP * 2 + 52 : 64 }
        : { top: 64, bottom: 160, left: 12, right: 12 },
    [desktop, leftOpen, rightOpen],
  );

  const mapFields = useMemo(() => fields.map((f) => ({ id: f.id, name: f.name, geometry: f.boundary.geometry, landClass: f.landClass })), [fields]);

  /* ── map callbacks ── */
  const onModeChange = useCallback((m: DrawMode) => {
    setMode(m);
    // The map can leave edit mode on its own (Escape, or editing failed to start). Bring the
    // panel back to the field instead of leaving it stuck in "editing".
    const p = panelRef.current;
    if (m === "idle" && p.kind === "edit-boundary" && !savingBoundary.current) setPanel({ kind: "details", id: p.id });
  }, []);

  const onDrawFinish = useCallback((g: PolygonGeometry) => {
    const v = validateBoundary(g);
    setDraft({ geometry: v.ok && v.geometry ? v.geometry : g, issues: v.issues });
    setFormError(null);
    setPanel({ kind: "register" });
    setSheetOpen(true);
  }, []);

  const onDraftChange = useCallback((g: PolygonGeometry | null, info: { vertexCount: number; coords: LngLat[] }) => {
    setLive({ g, coords: info.coords, vertices: info.vertexCount });
  }, []);

  const onSelect = useCallback(
    (id: string | null) => {
      if (mode !== "idle" || panel.kind === "register" || panel.kind === "edit-boundary") return;
      setPanel(id ? { kind: "details", id } : { kind: "none" });
      if (id) setSheetOpen(true);
    },
    [mode, panel.kind],
  );

  /* ── actions ── */
  const startDraw = () => {
    map.current?.setMarker(null);
    setPanel({ kind: "none" });
    setDraft(null);
    setSheetOpen(false);
    setLive({ g: null, coords: [], vertices: 0 });
    map.current?.startDrawing();
  };

  const cancelAll = () => {
    if (mode !== "idle") map.current?.cancel();
    if (panel.kind === "register") map.current?.deleteDraft();
    setDraft(null);
    setPanel(panel.kind === "edit-boundary" ? { kind: "details", id: panel.id } : { kind: "none" });
  };

  const focusField = (f: Field) => map.current?.fitGeometry(f.boundary.geometry);

  const openField = (f: Field) => {
    if (mode !== "idle") return;
    setPanel({ kind: "details", id: f.id });
    setSheetOpen(true);
    // Fit after the right panel has opened and its padding reached the map, so the field is
    // framed inside the visible area.
    requestAnimationFrame(() => requestAnimationFrame(() => focusField(f)));
  };

  /** Ask the browser once, after the first save (a user action), not to evict local data. */
  const askPersistence = () => {
    if (persistAsked.current || !land.persistent) return;
    persistAsked.current = true;
    void requestPersistentStorage();
  };

  const saveNew = async (v: FieldFormValues) => {
    if (!draft?.geometry || draft.issues.length) return;
    setBusy(true);
    setFormError(null);
    try {
      const data = {
        name: v.name, landClass: v.landClass, crop: v.crop as CropType,
        plantingDate: v.plantingDate || null, irrigation: v.irrigation, notes: v.notes,
        boundary: { geometry: draft.geometry, crs: "EPSG:4326", source: "drawn" } as const,
      };
      const field = v.farmId === NEW_FARM
        ? await actions.saveWithNewFarm(v.newFarmName || "My farm", { kind: "create", draft: data })
        : await actions.createField({ ...data, farmId: v.farmId });
      askPersistence();
      map.current?.deleteDraft();
      setDraft(null);
      setPanel({ kind: "details", id: field.id });
      toast(`Saved “${field.name}” on this device`);
    } catch (e) {
      setFormError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const saveDetails = async (id: string, v: FieldFormValues) => {
    setBusy(true);
    setFormError(null);
    try {
      const patch = {
        name: v.name, landClass: v.landClass, crop: v.crop as CropType,
        plantingDate: v.plantingDate || null, irrigation: v.irrigation, notes: v.notes,
      };
      if (v.farmId === NEW_FARM) {
        await actions.saveWithNewFarm(v.newFarmName || "My farm", { kind: "move", id, patch });
      } else {
        await actions.updateField(id, { ...patch, farmId: v.farmId });
      }
      setPanel({ kind: "details", id });
      toast("Changes saved");
    } catch (e) {
      setFormError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const editBoundary = (f: Field) => {
    setPanel({ kind: "edit-boundary", id: f.id });
    setLive({ g: f.boundary.geometry, coords: [], vertices: 0 });
    focusField(f);
    // Let the field layer hide before Terra Draw takes over the geometry.
    requestAnimationFrame(() => map.current?.startEditing(f.id));
  };

  // Editing could not start (e.g. map not ready): don't leave the panel stuck in "editing".
  useEffect(() => {
    if (panel.kind !== "edit-boundary" || mode === "editing") return;
    const t = setTimeout(() => {
      const p = panelRef.current;
      if (p.kind === "edit-boundary" && !savingBoundary.current) {
        setPanel({ kind: "details", id: p.id });
        toast("Boundary editing could not start. Try again once the map has loaded.", "warn");
      }
    }, 1500);
    return () => clearTimeout(t);
  }, [panel.kind, mode, toast]);

  const liveIssues = useMemo(() => (live.g && (mode === "editing") ? validateBoundary(live.g).issues : []), [live.g, mode]);

  const saveBoundary = async () => {
    if (panel.kind !== "edit-boundary") return;
    const id = panel.id;
    const field = fields.find((f) => f.id === id);
    // No change yet: just leave edit mode.
    if (!live.g || !field) {
      map.current?.cancel();
      setPanel({ kind: "details", id });
      return;
    }
    const v = validateBoundary(live.g);
    if (!v.ok || !v.geometry) {
      toast(v.issues[0]?.message ?? "This boundary is not valid.", "warn");
      return;
    }
    // Save first; only leave edit mode once the new boundary is stored, so a failed save keeps
    // the user's edits on the map.
    savingBoundary.current = true;
    setBusy(true);
    try {
      await actions.updateField(id, { boundary: { geometry: v.geometry, crs: "EPSG:4326", source: field.boundary.source } });
      map.current?.finishEditing();
      setPanel({ kind: "details", id });
      toast("Boundary updated");
    } catch (e) {
      toast(`${errorMessage(e)} Your edits are still on the map.`, "error");
    } finally {
      savingBoundary.current = false;
      setBusy(false);
    }
  };

  const editDraftBoundary = () => {
    map.current?.startEditing(DRAFT_FIELD_ID);
  };
  const finishDraftEdit = () => {
    const g = map.current?.finishEditing() ?? null;
    if (g) {
      const v = validateBoundary(g);
      setDraft({ geometry: v.ok && v.geometry ? v.geometry : g, issues: v.issues });
    }
  };

  const askDeleteField = (f: Field) =>
    setConfirm({
      title: `Delete “${f.name}”?`,
      body: <>The boundary and details will be removed from this device. This cannot be undone. Export it first if you want a copy.</>,
      label: "Delete field",
      run: async () => {
        await actions.deleteField(f.id);
        await getAnalysisStore().remove(f.id).catch(() => undefined);
        setPanel({ kind: "none" });
        toast(`Deleted “${f.name}”`);
      },
    });

  const askDeleteFarm = (farm: Farm) => {
    const ids = fields.filter((f) => f.farmId === farm.id).map((f) => f.id);
    const n = ids.length;
    setConfirm({
      title: `Delete farm “${farm.name}”?`,
      body: <>This also deletes {n === 1 ? "its 1 field" : `its ${n} fields`} from this device. This cannot be undone.</>,
      label: "Delete farm",
      run: async () => {
        await actions.deleteFarm(farm.id);
        const store = getAnalysisStore();
        await Promise.all(ids.map((id) => store.remove(id).catch(() => undefined)));
        setPanel({ kind: "none" });
        toast(`Deleted farm “${farm.name}”`);
      },
    });
  };

  const renameFarm = async (farm: Farm, name: string) => {
    try {
      await actions.renameFarm(farm.id, name);
    } catch (e) {
      toast(errorMessage(e), "error");
    }
  };

  const createFarm = async () => {
    try {
      const farm = await actions.createFarm(`Farm ${farms.length + 1}`);
      toast(`Created “${farm.name}”. Rename it with the pencil.`);
    } catch (e) {
      toast(errorMessage(e), "error");
    }
  };

  const exportFields = (list: Field[], prefix: string) => {
    if (!list.length) return;
    const fc = fieldsToFeatureCollection(list, farms, {
      measure: (g) => {
        const m = measurePolygon(g);
        return { areaHa: m.areaHa, perimeterM: m.perimeterM };
      },
    });
    downloadText(exportFileName(prefix), JSON.stringify(fc, null, 2));
    toast(`Exported ${list.length === 1 ? "1 field" : `${list.length} fields`} as GeoJSON`);
  };

  const onImportFile = async (file: File) => {
    if (file.size > IMPORT_MAX_BYTES) {
      toast(`${file.name} is ${(file.size / 1048576).toFixed(1)} MB. The limit is ${IMPORT_MAX_BYTES / 1048576} MB.`, "error");
      return;
    }
    try {
      const text = await file.text();
      const result = parseGeoJsonImport(text, { validate: validateBoundary });
      setImportState({ result, fileName: file.name });
    } catch (e) {
      toast(e instanceof GeoJsonImportError ? e.message : `Could not read ${file.name}.`, "error");
    }
  };

  const runImport = async (target: ImportTarget) => {
    if (!importState || busy) return;
    setBusy(true);
    try {
      const { fields: added, skipped } = await actions.importFields(importState.result.candidates, target);
      setImportState(null);
      const n = added.length;
      const skippedText = skipped ? " · " + skipped + (skipped === 1 ? " duplicate skipped" : " duplicates skipped") : "";
      toast("Imported " + n + (n === 1 ? " field" : " fields") + skippedText);
      if (n) {
        askPersistence();
        try {
          const bbox: [number, number, number, number] = [180, 90, -180, -90];
          for (const field of added) {
            const b = measurePolygon(field.boundary.geometry).bbox;
            bbox[0] = Math.min(bbox[0], b[0]);
            bbox[1] = Math.min(bbox[1], b[1]);
            bbox[2] = Math.max(bbox[2], b[2]);
            bbox[3] = Math.max(bbox[3], b[3]);
          }
          map.current?.fitBbox(bbox);
        } catch {
          toast("Fields saved. Could not zoom to the imported area.", "warn");
        }
      }
    } catch (e) {
      toast("Import failed. " + errorMessage(e), "error");
    } finally {
      setBusy(false);
    }
  };

  const pickPlace = (r: PlaceResult) => {
    if (r.bbox && r.source === "nominatim" && r.bbox[2] - r.bbox[0] > 0.002) map.current?.fitBbox(r.bbox);
    else map.current?.flyTo(r.lngLat, 15);
    map.current?.setMarker(r.lngLat, r.name);
    if (!desktop) setSheetOpen(false);
  };

  const locate = async () => {
    const at = await map.current?.locateUser();
    if (!at) toast("Your location is not available. Allow location access in the browser, or search instead.", "warn");
  };

  const toggleFullscreen = () => {
    if (document.fullscreenElement) void document.exitFullscreen();
    else void root.current?.requestFullscreen?.();
  };

  /* ── derived ── */
  const liveMeasure = useMemo(() => measureDraft(live.g, live.coords), [live]);
  const draftMeasure = useMemo(() => (draft?.geometry ? measureDraft(draft.geometry, []).m : null), [draft]);
  const total = totalArea([...measurements.values()]);
  const fieldsByFarm = useMemo(() => {
    const m = new Map<string, Field[]>();
    for (const f of fields) m.set(f.farmId, [...(m.get(f.farmId) ?? []), f]);
    return m;
  }, [fields]);

  /* ── panels ── */
  const left = (
    <FarmPanel
      farms={farms}
      fieldsByFarm={fieldsByFarm}
      measurements={measurements}
      selectedId={selectedId}
      totalM2={total}
      fieldCount={fields.length}
      loading={land.status === "loading"}
      error={land.error}
      persistent={land.persistent}
      busy={mode !== "idle" || panel.kind === "register" || panel.kind === "edit-boundary"}
      onAdd={startDraw}
      onImport={() => fileInput.current?.click()}
      onExportAll={() => exportFields(fields, "dala-fields")}
      onOpen={openField}
      onPickPlace={pickPlace}
      onNewFarm={createFarm}
      onRenameFarm={renameFarm}
      onDeleteFarm={askDeleteFarm}
    />
  );

  const right = (() => {
    if (mode === "drawing") {
      return (
        <section aria-label="Drawing a field" className="grid gap-4">
          <div>
            <Label className="text-agri">Drawing a field</Label>
            <p className="t-body mt-2 text-[13px]">{desktop ? "Click on the map to place each corner of the field. Click the first point, double-click, or press Enter to finish." : "Tap each corner of the field. Tap the first point or press Finish."}</p>
          </div>
          <p className="text-[11.5px] leading-relaxed text-faint">A point that would make the edges cross is ignored. Undo removes the last point.</p>
          <AreaHeadline m={liveMeasure.m} label="Live area" pending={liveMeasure.lineM !== null ? `Edge length so far: ${Math.round(liveMeasure.lineM).toLocaleString("en-US")} m` : "Place at least three points."} />
          {liveMeasure.m && <MeasureTable m={liveMeasure.m} coords={false} />}
        </section>
      );
    }
    if (panel.kind === "register" && draft) {
      const editingDraft = mode === "editing";
      const m = editingDraft ? liveMeasure.m : draftMeasure;
      return (
        <section aria-label="Register field" className="grid gap-4">
          <div className="flex items-center justify-between">
            <Label className="text-agri">New field</Label>
            <span className="chip">Not saved yet</span>
          </div>
          <AreaHeadline m={m} />
          {m && <MeasureTable m={m} />}
          <IssueList issues={editingDraft ? liveIssues : draft.issues} />
          <div className="flex gap-2">
            {editingDraft ? (
              <ActionButton onClick={finishDraftEdit} tone="default" className="flex-1"><Check size={14} />Done editing</ActionButton>
            ) : (
              <>
                <ActionButton onClick={editDraftBoundary} className="flex-1"><Pencil size={14} />Adjust boundary</ActionButton>
                <ActionButton onClick={startDraw} tone="ghost">Redraw</ActionButton>
              </>
            )}
          </div>
          {/* kept mounted while the boundary is adjusted, so typed details are not lost */}
          <div hidden={editingDraft}>
            <FieldForm
              key="register"
              initial={emptyForm(farms, fields.length)}
              farms={farms}
              onSubmit={saveNew}
              onCancel={cancelAll}
              submitLabel="Save field"
              busy={busy}
              disabled={!!draft.issues.length || editingDraft}
              error={formError}
            />
          </div>
        </section>
      );
    }
    if (selected && (panel.kind === "details" || panel.kind === "edit-boundary")) {
      const m = panel.kind === "edit-boundary" && live.g ? liveMeasure.m : measurements.get(selected.id) ?? null;
      return (
        <FieldDetails
          field={selected}
          farm={farms.find((f) => f.id === selected.farmId)}
          m={m}
          editingBoundary={panel.kind === "edit-boundary"}
          issues={panel.kind === "edit-boundary" ? liveIssues : []}
          onClose={() => setPanel({ kind: "none" })}
          onZoom={() => focusField(selected)}
          onEditDetails={() => { setFormError(null); setSheetOpen(true); setPanel({ kind: "edit-details", id: selected.id }); }}
          onEditBoundary={() => editBoundary(selected)}
          onSaveBoundary={saveBoundary}
          busy={busy}
          onCancelBoundary={cancelAll}
          onExport={() => exportFields([selected], exportSlug(selected.name, selected.id))}
          onDelete={() => askDeleteField(selected)}
        />
      );
    }
    if (selected && panel.kind === "edit-details") {
      return (
        <section aria-label="Edit field details" className="grid gap-4">
          <Label className="text-agri">Edit details</Label>
          <FieldForm
            key={`edit-${selected.id}`}
            initial={{ farmId: selected.farmId, newFarmName: "", name: selected.name, landClass: selected.landClass, crop: selected.crop, plantingDate: selected.plantingDate ?? "", irrigation: selected.irrigation, notes: selected.notes }}
            farms={farms}
            onSubmit={(v) => saveDetails(selected.id, v)}
            onCancel={() => setPanel({ kind: "details", id: selected.id })}
            submitLabel="Save changes"
            busy={busy}
            error={formError}
          />
        </section>
      );
    }
    return null;
  })();

  const toolbar = (mode === "drawing" || mode === "editing") && (
    <DrawToolbar
      centerLeft={desktop ? `calc(${padding.left}px + (100% - ${padding.left + padding.right}px) / 2)` : "50%"}
      mode={mode}
      desktop={desktop}
      vertices={live.vertices}
      area={liveMeasure.m}
      canUndo={history.canUndo}
      canRedo={history.canRedo}
      onUndo={() => map.current?.undo()}
      onRedo={() => map.current?.redo()}
      onFinish={() => (mode === "drawing" ? map.current?.finishDrawing() : panel.kind === "edit-boundary" ? saveBoundary() : finishDraftEdit())}
      onDeleteVertex={() => {
        if (!map.current?.deleteActiveVertex()) toast("Select a corner first. A field needs at least three corners.", "warn");
      }}
      onCancel={() => {
        if (mode === "editing" && panel.kind === "register") map.current?.cancel();
        else cancelAll();
      }}
    />
  );

  return (
    <MotionConfig reducedMotion={reducedMotion ? "always" : "user"}>
      <div ref={root} className="land-root fixed inset-x-0 bottom-0 top-[var(--nav-h)] flex flex-col bg-ink">
        <input
          ref={fileInput}
          type="file"
          accept=".geojson,.json,application/geo+json,application/json"
          className="hidden"
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) void onImportFile(f);
            e.target.value = "";
          }}
        />
        <div className="relative min-h-0 flex-1">
          <div className="absolute inset-0">
            <LandMap
              ref={map}
              fields={mapFields}
              selectedId={selectedId}
              editingId={editingId}
              basemap={basemap}
              showBoundaries={showBoundaries}
              showLabels={basemap === "satellite" ? showLabels : true}
              padding={padding}
              onSelect={onSelect}
              onModeChange={onModeChange}
              onDraftChange={onDraftChange}
              onDrawFinish={onDrawFinish}
              onHistoryChange={setHistory}
              onPointer={live$.setPointer}
              onView={live$.setView}
              onStatus={setMapStatus}
              onTileError={(b) => toast(b === "satellite" ? "Satellite imagery is not loading. Try the Map layer or check your connection." : "The standard map could not load. Showing satellite instead.", "warn")}
            />
          </div>

          {/* desktop: left management panel */}
          {desktop && (
            <AnimatePresence initial={false}>
              {leftOpen ? (
                <motion.aside
                  key="left"
                  initial={{ x: -24, opacity: 0 }}
                  animate={{ x: 0, opacity: 1 }}
                  exit={{ x: -24, opacity: 0 }}
                  transition={{ duration: 0.35, ease: [0.16, 1, 0.3, 1] }}
                  className="land-panel absolute bottom-3 left-3 top-3 z-10 flex flex-col"
                  style={{ width: LEFT_W }}
                  aria-label="My Land: farms and fields"
                >
                  <button type="button" onClick={() => setLeftOpen(false)} className="absolute -right-px top-4 z-10 flex h-8 w-5 translate-x-full items-center justify-center border border-line bg-surface/90 text-muted hover:text-fg" aria-label="Collapse panel">
                    <ChevronLeft size={13} />
                  </button>
                  {left}
                </motion.aside>
              ) : (
                <motion.button
                  key="left-tab"
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  exit={{ opacity: 0 }}
                  type="button"
                  onClick={() => setLeftOpen(true)}
                  className="land-panel absolute left-3 top-3 z-10 flex h-10 items-center gap-2 px-3 text-[13px]"
                  aria-label="Open My Land panel"
                >
                  <Sprout size={14} className="text-agri" />My Land<ChevronRight size={13} className="text-muted" />
                </motion.button>
              )}
            </AnimatePresence>
          )}

          {/* desktop: right contextual panel */}
          {desktop && (
            <AnimatePresence>
              {rightOpen && right && (
                <motion.aside
                  key="right"
                  initial={{ x: 24, opacity: 0 }}
                  animate={{ x: 0, opacity: 1 }}
                  exit={{ x: 24, opacity: 0 }}
                  transition={{ duration: 0.35, ease: [0.16, 1, 0.3, 1] }}
                  className="land-panel scroll-y absolute bottom-3 right-3 top-3 z-10 p-4"
                  style={{ width: RIGHT_W }}
                >
                  {right}
                </motion.aside>
              )}
            </AnimatePresence>
          )}

          {/* map controls */}
          <div className="absolute z-10 flex flex-col gap-2 transition-[right] duration-300" style={{ right: desktop && rightOpen && right ? RIGHT_W + GAP * 2 : GAP, top: desktop ? GAP : 64 }}>
            <div className="land-panel flex flex-col">
              <IconButton label="Zoom in" onClick={() => map.current?.zoomIn()}><Plus size={15} /></IconButton>
              <IconButton label="Zoom out" onClick={() => map.current?.zoomOut()}><Minus size={15} /></IconButton>
              <IconButton label="Reset north" onClick={() => map.current?.resetNorth()}>
                <LiveCompass store={live$} />
              </IconButton>
              <IconButton label="Show all of Kyrgyzstan" onClick={() => map.current?.resetView()}><Scan size={15} /></IconButton>
            </div>
            <div className="land-panel flex flex-col">
              <IconButton label="Map layers" onClick={() => setLayersOpen((o) => !o)} expanded={layersOpen}><Layers size={15} /></IconButton>
              <IconButton label="Show my location" onClick={locate}><LocateFixed size={15} /></IconButton>
              <IconButton label={isFullscreen ? "Exit full screen" : "Full screen"} onClick={toggleFullscreen}>{isFullscreen ? <Minimize2 size={15} /> : <Maximize2 size={15} />}</IconButton>
            </div>
            <AnimatePresence>
              {layersOpen && (
                <motion.div role="group" aria-label="Map layers" onKeyDown={(e) => e.key === "Escape" && setLayersOpen(false)} initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -6 }} className="land-panel absolute right-[calc(100%+8px)] top-[calc(4*36px+8px)] w-[220px] p-3">
                  <Label>Base map</Label>
                  <div className="seg mt-2 w-full" role="group" aria-label="Base map">
                    <button type="button" className="flex flex-1 items-center justify-center gap-1.5" aria-pressed={basemap === "satellite"} onClick={() => setBasemap("satellite")}><Satellite size={12} />Satellite</button>
                    <button type="button" className="flex-1" aria-pressed={basemap === "standard"} onClick={() => setBasemap("standard")}>Map</button>
                  </div>
                  <label className="mt-3 flex items-center justify-between gap-3 text-[12.5px] text-muted">
                    Oblast boundaries
                    <input type="checkbox" className="land-check" checked={showBoundaries} onChange={(e) => setShowBoundaries(e.target.checked)} />
                  </label>
                  {basemap === "satellite" && (
                    <label className="mt-2 flex items-center justify-between gap-3 text-[12.5px] text-muted">
                      Place labels
                      <input type="checkbox" className="land-check" checked={showLabels} onChange={(e) => setShowLabels(e.target.checked)} />
                    </label>
                  )}
                  <p className="mt-3 border-t border-line pt-2 text-[11px] leading-relaxed text-faint">
                    Satellite: Sentinel-2 cloudless 2025 mosaic, 10 m pixels. A cloud-free background picture, not today&apos;s image and not a measurement.
                  </p>
                </motion.div>
              )}
            </AnimatePresence>
          </div>

          {toolbar}

          {/* mobile: bottom sheet */}
          {!desktop && mode === "idle" && panel.kind !== "edit-boundary" && (
            <MobileSheet
              open={sheetOpen}
              onToggle={() => setSheetOpen((o) => !o)}
              summary={
                panel.kind === "none" || !right ? (
                  <div className="flex items-center justify-between gap-3">
                    <div>
                      <span className="block text-[15px]">My Land</span>
                      <span className="t-num block text-[11.5px] text-muted">{fields.length} {fields.length === 1 ? "field" : "fields"} · {formatAreaAuto(total)}</span>
                    </div>
                    <ActionButton tone="primary" onClick={startDraw} className="h-11"><Plus size={15} />Add field</ActionButton>
                  </div>
                ) : (
                  <span className="text-[14px]">{panel.kind === "register" ? "New field" : selected?.name ?? "Field"}</span>
                )
              }
            >
              {panel.kind === "none" || !right ? left : (
                <div className="p-4">
                  {right}
                </div>
              )}
            </MobileSheet>
          )}

          <div className="pointer-events-none absolute bottom-12 left-1/2 z-30 flex -translate-x-1/2 flex-col items-center gap-2" aria-live="polite">
            <AnimatePresence>
              {toasts.map((t) => (
                <motion.div key={t.id} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} className={`land-panel px-3 py-2 text-[12.5px] ${t.tone === "error" ? "text-crit" : t.tone === "warn" ? "text-warn" : "text-fg"}`}>
                  {t.text}
                </motion.div>
              ))}
            </AnimatePresence>
          </div>
        </div>

        <InfoStrip store={live$} basemap={basemap} />

        {land.refreshFailed && (
          <div role="alert" className="land-panel absolute inset-x-3 top-3 z-50 flex items-center justify-between gap-3 p-3 text-sm">
            Changes saved. The field list may be out of date. Refresh it before editing again.
            <ActionButton onClick={() => void land.retryRefresh()}>Refresh list</ActionButton>
          </div>
        )}
        {confirm && (
          <ConfirmDialog
            title={confirm.title}
            body={confirm.body}
            confirmLabel={confirm.label}
            busy={busy}
            onClose={() => setConfirm(null)}
            onConfirm={async () => {
              setBusy(true);
              try {
                await confirm.run();
              } catch (e) {
                toast(errorMessage(e), "error");
              } finally {
                setBusy(false);
                setConfirm(null);
              }
            }}
          />
        )}
        {importState && <ImportDialog state={importState} fields={fields} farms={farms} busy={busy} onClose={() => setImportState(null)} onImport={runImport} />}
      </div>
    </MotionConfig>
  );
}

function LiveCompass({ store }: { store: LiveStore }) {
  const view = useLiveView(store);
  return <Compass size={15} style={{ transform: `rotate(${-(view?.bearing ?? 0) - 45}deg)` }} className="transition-transform" />;
}

/* ───────────────────────── left panel ───────────────────────── */

function FarmPanel(props: {
  farms: Farm[];
  fieldsByFarm: Map<string, Field[]>;
  measurements: Map<string, FieldMeasurement>;
  selectedId: string | null;
  totalM2: number;
  fieldCount: number;
  loading: boolean;
  error?: string;
  persistent: boolean;
  busy: boolean;
  onAdd: () => void;
  onImport: () => void;
  onExportAll: () => void;
  onOpen: (f: Field) => void;
  onPickPlace: (r: PlaceResult) => void;
  onNewFarm: () => void;
  onRenameFarm: (farm: Farm, name: string) => void;
  onDeleteFarm: (farm: Farm) => void;
}) {
  const { farms, fieldsByFarm, measurements } = props;
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="border-b border-line p-4">
        <Label className="flex items-center gap-2.5"><span className="h-px w-5 bg-agri" />DALA · Field mapping</Label>
        <h1 className="t-title mt-2 text-[28px]">My Land</h1>
        <div className="mt-3">
          <PlaceSearch onPick={props.onPickPlace} />
        </div>
        <div className="mt-3 flex gap-2">
          <ActionButton tone="primary" onClick={props.onAdd} disabled={props.busy} className="flex-1"><Plus size={15} />Add field</ActionButton>
          <ActionButton onClick={props.onImport} disabled={props.busy} title="Import GeoJSON"><Upload size={14} /><span className="sr-only sm:not-sr-only">Import</span></ActionButton>
        </div>
      </div>

      <div className="scroll-y min-h-0 flex-1 px-4 py-3">
        <div className="flex items-center justify-between">
          <Label as="h2">Saved farms</Label>
          <button type="button" onClick={props.onNewFarm} className="flex items-center gap-1 text-[11.5px] text-muted hover:text-fg" disabled={props.busy}>
            <FolderPlus size={12} />New farm
          </button>
        </div>
        {props.loading ? (
          <div className="mt-3 grid gap-2" aria-label="Loading saved fields">
            <div className="skeleton h-10" />
            <div className="skeleton h-10" />
          </div>
        ) : props.error ? (
          <p role="alert" className="mt-3 text-[12.5px] text-crit">{props.error}</p>
        ) : farms.length === 0 ? (
          <div className="mt-3 border border-dashed border-line-strong p-4 text-[12.5px] leading-relaxed text-muted">
            <p className="text-fg">No fields yet.</p>
            <p className="mt-1">Search for your village, zoom in until you can see the field edges, then press <span className="text-agri">Add field</span> and click each corner.</p>
          </div>
        ) : (
          <ul className="mt-2 grid gap-3">
            {farms.map((farm) => (
              <FarmGroup key={farm.id} farm={farm} fields={fieldsByFarm.get(farm.id) ?? []} measurements={measurements} selectedId={props.selectedId} disabled={props.busy} onOpen={props.onOpen} onRename={props.onRenameFarm} onDelete={props.onDeleteFarm} />
            ))}
          </ul>
        )}
      </div>

      <div className="grid gap-3 border-t border-line p-4">
        <div className="flex items-end justify-between">
          <div>
            <Label>Total registered area</Label>
            <div className="mt-1 flex items-baseline gap-1.5">
              <span className="t-num text-[22px] font-light text-agri">{formatAreaAuto(props.totalM2)}</span>
              <span className="text-[11.5px] text-faint">· {props.fieldCount} {props.fieldCount === 1 ? "field" : "fields"}</span>
            </div>
          </div>
          <ActionButton onClick={props.onExportAll} disabled={!props.fieldCount} tone="ghost" title="Download every field as GeoJSON"><Download size={14} />Export all</ActionButton>
        </div>
        <CloudSyncButton farms={farms} fields={[...fieldsByFarm.values()].flat()} onExportAll={props.onExportAll} />
        <DeviceNotice persistent={props.persistent} />
      </div>
    </div>
  );
}

function FarmGroup({ farm, fields, measurements, selectedId, disabled, onOpen, onRename, onDelete }: { farm: Farm; fields: Field[]; measurements: Map<string, FieldMeasurement>; selectedId: string | null; disabled: boolean; onOpen: (f: Field) => void; onRename: (farm: Farm, name: string) => void; onDelete: (farm: Farm) => void }) {
  const [renaming, setRenaming] = useState(false);
  const [name, setName] = useState(farm.name);
  const area = totalArea(fields.map((f) => measurements.get(f.id)));
  return (
    <li className="border border-line">
      <div className="flex items-center gap-2 border-b border-line bg-fg/[0.02] px-3 py-2">
        {renaming ? (
          <form
            className="flex flex-1 gap-1"
            onSubmit={(e) => {
              e.preventDefault();
              onRename(farm, name);
              setRenaming(false);
            }}
          >
            <label className="sr-only" htmlFor={`farm-${farm.id}`}>Farm name</label>
            <input id={`farm-${farm.id}`} autoFocus className="land-input h-8 flex-1" value={name} maxLength={120} onChange={(e) => setName(e.target.value)} onKeyDown={(e) => e.key === "Escape" && setRenaming(false)} />
            <IconButton label="Save farm name" onClick={() => { onRename(farm, name); setRenaming(false); }}><Check size={14} /></IconButton>
          </form>
        ) : (
          <>
            <div className="min-w-0 flex-1">
              <span className="block truncate text-[13px]">{farm.name}</span>
              <span className="t-num block text-[10.5px] text-faint">{fields.length} {fields.length === 1 ? "field" : "fields"} · {formatAreaAuto(area)}</span>
            </div>
            <IconButton label={`Rename ${farm.name}`} onClick={() => { setName(farm.name); setRenaming(true); }} disabled={disabled}><Pencil size={13} /></IconButton>
            <IconButton label={`Delete ${farm.name}`} onClick={() => onDelete(farm)} disabled={disabled}><Trash2 size={13} /></IconButton>
          </>
        )}
      </div>
      {fields.length === 0 ? (
        <p className="px-3 py-2 text-[11.5px] text-faint">No fields in this farm yet.</p>
      ) : (
        <ul>
          {fields.map((f) => {
            const m = measurements.get(f.id);
            const sel = f.id === selectedId;
            return (
              <li key={f.id}>
                <button type="button" onClick={() => onOpen(f)} disabled={disabled} aria-current={sel ? "true" : undefined} className={`flex w-full items-center gap-3 border-b border-line px-3 py-2 text-left last:border-b-0 transition-colors disabled:cursor-default ${sel ? "bg-agri/[0.09]" : "hover:bg-fg/[0.03]"}`}>
                  <span className={`h-2 w-2 shrink-0 rotate-45 ${sel ? "bg-agri" : "border border-agri/70"}`} />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-[13px] text-fg">{f.name}</span>
                    <span className="block truncate text-[11px] text-faint">{CROP_LABEL[f.crop]} · {LAND_CLASS_LABEL[f.landClass]}</span>
                  </span>
                  <span className="t-num shrink-0 text-[12px] text-muted">{m ? formatAreaAuto(m.areaM2) : "—"}</span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </li>
  );
}

/* ───────────────────────── right panel: field details ───────────────────────── */

function FieldDetails({ field, farm, m, editingBoundary, issues, onClose, onZoom, onEditDetails, onEditBoundary, onSaveBoundary, busy, onCancelBoundary, onExport, onDelete }: {
  field: Field;
  farm?: Farm;
  m: FieldMeasurement | null;
  editingBoundary: boolean;
  issues: ValidationIssue[];
  onClose: () => void;
  onZoom: () => void;
  onEditDetails: () => void;
  onEditBoundary: () => void;
  onSaveBoundary: () => void;
  busy?: boolean;
  onCancelBoundary: () => void;
  onExport: () => void;
  onDelete: () => void;
}) {
  const [analysisOpen, setAnalysisOpen] = useState(false);
  const [analysisFor, setAnalysisFor] = useState(field.id);
  if (analysisFor !== field.id) {
    setAnalysisFor(field.id);
    setAnalysisOpen(false);
  }
  const attrs: [string, string][] = [
    ["Farm", farm?.name ?? "—"],
    ["Land type", LAND_CLASS_LABEL[field.landClass]],
    ["Crop", CROP_LABEL[field.crop]],
    ["Irrigation", IRRIGATION_LABEL[field.irrigation]],
    ["Planting date", field.plantingDate ?? "Not set"],
    ["Boundary", field.boundary.source === "imported" ? "Imported GeoJSON" : "Drawn on map"],
    ["Updated", new Date(field.updatedAt).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" })],
  ];
  return (
    <section aria-label={`Field ${field.name}`} className="grid gap-4">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <Label className="text-agri">{editingBoundary ? "Editing boundary" : "Selected field"}</Label>
          <h2 className="mt-1.5 truncate text-[22px] tracking-[-0.02em]">{field.name}</h2>
        </div>
        {!editingBoundary && (
          <button type="button" onClick={onClose} className="-mr-1 flex h-8 w-8 shrink-0 items-center justify-center text-muted hover:text-fg" aria-label="Close field panel"><X size={16} /></button>
        )}
      </div>
      <AreaHeadline m={m} label={editingBoundary ? "Live area" : "Area"} />
      {m && <MeasureTable m={m} />}
      {editingBoundary ? (
        <>
          <p className="t-body text-[12.5px]">Drag a corner to move it. Drag a small midpoint to add a corner. Right-click a corner, or select it and press Delete, to remove it.</p>
          <IssueList issues={issues} />
          <div className="flex gap-2">
            <ActionButton tone="primary" onClick={onSaveBoundary} disabled={!!issues.length || busy} className="flex-1">{busy ? <LoaderCircle size={14} className="animate-spin" /> : <Check size={14} />}Save boundary</ActionButton>
            <ActionButton tone="ghost" onClick={onCancelBoundary}>Cancel</ActionButton>
          </div>
        </>
      ) : (
        <>
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 text-[12.5px]">
            {attrs.map(([k, v]) => (
              <div key={k} className="contents">
                <dt className="border-b border-line py-1.5 text-faint">{k}</dt>
                <dd className="border-b border-line py-1.5 text-right text-fg">{v}</dd>
              </div>
            ))}
          </dl>
          {field.notes && <p className="whitespace-pre-wrap border-l border-line-strong pl-3 text-[12.5px] text-muted">{field.notes}</p>}
          <div className="grid grid-cols-2 gap-2">
            <ActionButton onClick={onEditDetails}><Pencil size={13} />Edit details</ActionButton>
            <ActionButton onClick={onEditBoundary}><Pencil size={13} />Edit boundary</ActionButton>
            <ActionButton onClick={onZoom}><Scan size={13} />Zoom to field</ActionButton>
            <ActionButton onClick={onExport}><Download size={13} />GeoJSON</ActionButton>
          </div>
          <div className="grid gap-2 border border-line-strong p-3">
            <div className="flex items-center justify-between">
              <Label>Field analysis</Label>
              <span className="chip">Sends boundary on request</span>
            </div>
            <p className="text-[12px] leading-relaxed text-faint">Satellite NDVI and NDMI, past seasons, weather and a 7-day soil-water estimate. Nothing is sent until you confirm.</p>
            <ActionButton tone="primary" onClick={() => setAnalysisOpen(true)} disabled={!m}><Satellite size={13} />Analyze field</ActionButton>
          </div>
          {analysisOpen && m && <AnalysisPanel key={field.id} field={field} m={m} onClose={() => setAnalysisOpen(false)} />}
          <ActionButton tone="danger" onClick={onDelete}><Trash2 size={13} />Delete field</ActionButton>
        </>
      )}
    </section>
  );
}

/* ───────────────────────── drawing toolbar ───────────────────────── */

function DrawToolbar({ centerLeft, mode, desktop, vertices, area, canUndo, canRedo, onUndo, onRedo, onFinish, onCancel, onDeleteVertex }: {
  centerLeft: string;
  mode: DrawMode;
  desktop: boolean;
  vertices: number;
  area: FieldMeasurement | null;
  canUndo: boolean;
  canRedo: boolean;
  onUndo: () => void;
  onRedo: () => void;
  onFinish: () => void;
  onCancel: () => void;
  onDeleteVertex: () => void;
}) {
  const size = desktop ? "md" : "lg";
  return (
    <motion.div
      initial={{ opacity: 0, y: desktop ? -8 : 8 }}
      animate={{ opacity: 1, y: 0 }}
      role="toolbar"
      aria-label={mode === "drawing" ? "Drawing tools" : "Boundary editing tools"}
      style={{ left: centerLeft }}
      className={`land-panel absolute z-20 flex -translate-x-1/2 items-center gap-1 p-1 ${desktop ? "top-3" : "bottom-14"}`}
    >
      <span className="block px-2">
        <span className="t-label block !text-[9.5px] text-agri">{mode === "drawing" ? "Drawing" : "Editing"}</span>
        <span className="t-num block text-[12px]">{area ? formatAreaAuto(area.areaM2) : `${vertices} ${vertices === 1 ? "point" : "points"}`}</span>
      </span>
      <IconButton size={size} label="Undo" onClick={onUndo} disabled={!canUndo}><Undo2 size={16} /></IconButton>
      <IconButton size={size} label="Redo" onClick={onRedo} disabled={!canRedo}><Redo2 size={16} /></IconButton>
      {mode === "editing" && (
        <IconButton size={size} label="Delete selected corner" onClick={onDeleteVertex}><Trash2 size={15} /></IconButton>
      )}
      <ActionButton tone="primary" onClick={onFinish} disabled={mode === "drawing" && vertices < 3} className={size === "lg" ? "h-11" : "h-9"}>
        <Check size={14} />{mode === "drawing" ? "Finish" : "Done"}
      </ActionButton>
      <ActionButton tone="ghost" onClick={onCancel} className={size === "lg" ? "h-11" : "h-9"}>Cancel</ActionButton>
    </motion.div>
  );
}

/* ───────────────────────── mobile sheet ───────────────────────── */

function MobileSheet({ open, onToggle, summary, children }: { open: boolean; onToggle: () => void; summary: React.ReactNode; children: React.ReactNode }) {
  // A tap that finishes a drawing is followed by the browser's compatibility "click" at the same
  // spot. The sheet opens under the finger at that moment, so that click would land on the handle
  // and close it again. Ignore handle clicks right after the sheet appears or changes state.
  const changedAt = useRef(0);
  useEffect(() => {
    changedAt.current = performance.now();
  }, [open]);
  const toggle = () => {
    if (performance.now() - changedAt.current < 450) return;
    onToggle();
  };
  return (
    <motion.div
      className="land-panel absolute inset-x-0 bottom-0 z-20 flex max-h-[72%] flex-col !border-x-0 !border-b-0"
      initial={false}
      animate={{ height: open ? "72%" : "auto" }}
      transition={{ duration: 0.35, ease: [0.16, 1, 0.3, 1] }}
      aria-label="My Land panel"
      role="region"
    >
      <button type="button" onClick={toggle} className="flex w-full flex-col items-center pt-2" aria-expanded={open} aria-label={open ? "Collapse panel" : "Expand panel"}>
        <span className="h-1 w-10 bg-line-strong" />
        <ChevronUp size={14} className={`mt-1 text-faint transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      <div className="px-4 pb-3">{summary}</div>
      {open && <div className="scroll-y min-h-0 flex-1 border-t border-line">{children}</div>}
    </motion.div>
  );
}

/* ───────────────────────── bottom strip ───────────────────────── */

function InfoStrip({ store, basemap }: { store: LiveStore; basemap: BasemapId }) {
  const pointer = useLivePointer(store);
  const view = useLiveView(store);
  return (
    <div className="flex h-8 shrink-0 items-center gap-4 overflow-hidden border-t border-line bg-ink px-3 font-mono text-[10.5px] tracking-[0.04em] text-faint lg:px-4">
      <span className="t-num min-w-[210px] text-muted" aria-live="off">{pointer ? formatLngLat(pointer, "decimal") : view ? formatLngLat(view.center, "decimal") : "—"}</span>
      {view && (
        <>
          <span className="hidden sm:inline">Zoom {view.zoom.toFixed(1)}</span>
          <span className="hidden sm:inline">{view.metersPerPixel < 1 ? `${(view.metersPerPixel * 100).toFixed(0)} cm` : `${view.metersPerPixel.toFixed(1)} m`} / px</span>
          <span className="hidden md:inline">Bearing {Math.round(((view.bearing % 360) + 360) % 360)}°</span>
        </>
      )}
      <span className="ml-auto hidden truncate md:inline">{basemap === "satellite" ? "Sentinel-2 cloudless 2025 mosaic · 10 m · background imagery, not analysis" : "OpenStreetMap data via OpenFreeMap"}</span>
      <span className="hidden lg:inline">WGS 84 · geodesic measurements</span>
    </div>
  );
}

/* ───────────────────────── import dialog ───────────────────────── */

const KEEP_FARMS = "__keep_farms__";

function ImportDialog({ state, farms, fields, busy, onClose, onImport }: {
  state: { result: ImportResult; fileName: string };
  farms: Farm[];
  fields: Field[];
  busy: boolean;
  onClose: () => void;
  onImport: (target: ImportTarget) => void;
}) {
  const { result, fileName } = state;
  const pending = useMemo(() => uniqueCandidates(result.candidates, fields), [result, fields]);
  const duplicates = result.candidates.length - pending.length;
  const n = pending.length;
  const groups = new Set(pending.map(farmGroup)).size;
  const preserve = groups > 1 || pending.some((row) => row.sourceFarmId);
  const suggested = pending.find((c) => c.properties.farm)?.properties.farm;
  const existing = suggested ? farms.find((f) => f.name === suggested) : undefined;
  const [farmId, setFarmId] = useState(preserve ? KEEP_FARMS : existing?.id ?? (farms.length && !suggested ? farms[0].id : NEW_FARM));
  const [newName, setNewName] = useState(suggested ?? "Imported fields");
  const target: ImportTarget = farmId === KEEP_FARMS ? { kind: "preserve" }
    : farmId === NEW_FARM ? { kind: "new", name: newName.trim() || "Imported fields" }
    : { kind: "existing", id: farmId };
  return (
    <Dialog title={`Import ${fileName}`} onClose={onClose}>
      <div className="grid gap-3 text-[13px]">
        <p className="text-muted">
          {n ? <><span className="text-fg">{n} valid {n === 1 ? "field" : "fields"}</span> found.</> : duplicates ? "No new fields to import." : "No valid fields were found."}
          {result.rejected.length > 0 && <> {result.rejected.length} skipped.</>}
        </p>
        {duplicates > 0 && (
          <p role="status" className="text-warn">
            {duplicates} duplicate {duplicates === 1 ? "field" : "fields"} skipped. Matching field IDs or identical boundaries are kept once. Existing details stay unchanged.
          </p>
        )}
        {result.rejected.length > 0 && (
          <ul className="scroll-y max-h-28 border border-line p-2 text-[12px] text-warn">
            {result.rejected.map((r) => (
              <li key={r.index}>Feature {r.index + 1}{r.name ? ` (${r.name})` : ""}: {r.reasons.join(" ")}</li>
            ))}
          </ul>
        )}
        {result.warnings.map((w) => (
          <p key={w} className="text-[12px] text-warn">{w}</p>
        ))}
        {n > 0 && (
          <>
            <label className="grid gap-1.5">
              <span className="t-label !text-[10px]">Add to farm</span>
              <select className="land-input" value={farmId} onChange={(e) => setFarmId(e.target.value)}>
                {preserve && <option value={KEEP_FARMS}>Keep original farms ({groups})</option>}
                {farms.map((f) => (
                  <option key={f.id} value={f.id}>{f.name}</option>
                ))}
                <option value={NEW_FARM}>+ New farm…</option>
              </select>
            </label>
            {groups > 1 && farmId !== KEEP_FARMS && (
              <p className="text-warn">All {groups} source groups will be combined in the selected farm.</p>
            )}
            {farmId === NEW_FARM && (
              <label className="grid gap-1.5">
                <span className="t-label !text-[10px]">New farm name</span>
                <input className="land-input" value={newName} maxLength={120} onChange={(e) => setNewName(e.target.value)} />
              </label>
            )}
            <p className="text-[11.5px] text-faint">Fields are saved only on this device. You can set the crop and land type after import if the file omits them.</p>
          </>
        )}
        <div className="mt-1 flex justify-end gap-2">
          <ActionButton tone="ghost" onClick={onClose}>Cancel</ActionButton>
          {n > 0 && <ActionButton tone="primary" onClick={() => onImport(target)} disabled={busy}>{busy ? <LoaderCircle size={14} className="animate-spin" /> : <Upload size={14} />}Import {n === 1 ? "field" : `${n} fields`}</ActionButton>}
        </div>
      </div>
    </Dialog>
  );
}
