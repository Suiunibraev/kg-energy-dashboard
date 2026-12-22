"use client";

/**
 * LandMap — the My Land field-boundary map (MapLibre GL + Terra Draw).
 *
 * Architecture (details in docs/ARCHITECTURE.md, "My Land"):
 *  - One style that we own. Basemaps are swappable groups of sources/layers inside it
 *    (EOX Sentinel-2 raster, or the OpenFreeMap "liberty" style merged in on first use with
 *    `std-` prefixed ids). `map.setStyle()` is never called, so Terra Draw and field layers persist.
 *  - Saved fields are plain MapLibre layers (fill + outline + label) fed from props.
 *  - Drawing uses TerraDrawPolygonMode (+ TerraDrawModeUndoRedo for vertex undo/redo while drawing).
 *  - Editing loads ONE polygon into the Terra Draw store and selects it with TerraDrawSelectMode
 *    (draggable vertices, draggable midpoints = insert, right-click delete). Editing undo/redo is a
 *    geometry snapshot stack kept here (Terra Draw's session stack deselects on replay).
 *  - All imperative logic lives in a plain class (LandMapController); React only mounts it and
 *    forwards prop changes, which keeps React 19 strict-mode double mounting trivial.
 *
 * Load with next/dynamic({ ssr: false }).
 */

import { getLocale, MESSAGES } from "@/lib/i18n";
import "maplibre-gl/dist/maplibre-gl.css";
import "./map.css";

import { forwardRef, useEffect, useImperativeHandle, useLayoutEffect, useRef } from "react";
import {
  AttributionControl,
  type ErrorEvent,
  Map as MlMap,
  Marker,
  ScaleControl,
  setWorkerUrl,
  type FilterSpecification,
  type GeoJSONSource,
  type LayerSpecification,
  type SourceSpecification,
  type StyleSpecification,
} from "maplibre-gl";
import {
  TerraDraw,
  TerraDrawModeUndoRedo,
  TerraDrawPolygonMode,
  TerraDrawSelectMode,
  ValidateNotSelfIntersecting,
  type GeoJSONStoreFeatures,
} from "terra-draw";
import { TerraDrawMapLibreGLAdapter } from "terra-draw-maplibre-gl-adapter";

import type { LandClass, LngLat, PolygonGeometry } from "@/lib/land/types";
import { ADMIN_BOUNDARIES, GLYPHS_URL, KG_BBOX, LABEL_FONT, getBasemap, type BasemapId } from "./basemaps";
import {
  COLORS,
  LAND_CLASS_COLOR,
  activeVertexRadius,
  handleSizes,
  polygonModeStyles,
  selectModeStyles,
} from "./drawStyles";

export type { BasemapId } from "./basemaps";

// MapLibre 6 loads its worker from a separate ES module next to its own file, which does not
// survive bundling. Point it at the packaged worker; Turbopack emits it as a static asset
// (`new URL(..., import.meta.url)` is an asset reference, see next/dist/docs lazy-loading.md).
if (typeof window !== "undefined") {
  // A full address: Turbopack gives a path, and MapLibre resolves a path against the bundle's file:// address when
  // the page's origin does not compare equal, which may happen at the phone app's capacitor://localhost.
  const worker = new URL("maplibre-gl/dist/maplibre-gl-worker.mjs", import.meta.url);
  setWorkerUrl(new URL(worker.href, window.location.href).href);
}

/* ───────────────────────────── public contract ───────────────────────────── */

export interface MapField {
  id: string;
  name: string;
  geometry: PolygonGeometry;
  landClass: LandClass;
}
export interface MapView {
  center: LngLat;
  zoom: number;
  bearing: number;
  metersPerPixel: number;
}
export type DrawMode = "idle" | "drawing" | "editing";
export interface DraftInfo {
  vertexCount: number;
  closed: boolean;
  coords: LngLat[];
}
type Padding = { top: number; bottom: number; left: number; right: number };

// Pass to startEditing() to edit the unsaved, just-drawn draft polygon (extension to the contract).
// Defined in a tiny module so the page can import it without pulling MapLibre into its bundle.
import { DRAFT_FIELD_ID } from "./constants";
export { DRAFT_FIELD_ID };

export interface LandMapHandle {
  startDrawing(): void;
  /** Extension: finish the polygon being drawn (same as Enter / clicking the first vertex). */
  finishDrawing(): void;
  /** Place a corner in the middle of the visible map, where the crosshair is (keyboard drawing). */
  addCornerAtCentre(): void;
  startEditing(fieldId: string): void;
  finishEditing(): PolygonGeometry | null;
  cancel(): void;
  undo(): void;
  redo(): void;
  deleteDraft(): void;
  /** Extension: delete the highlighted vertex while editing (same as Delete/Backspace). Returns false if refused. */
  deleteActiveVertex(): boolean;
  flyTo(lngLat: LngLat, zoom?: number): void;
  fitGeometry(g: PolygonGeometry, opts?: { padding?: number | Padding }): void;
  fitBbox(bbox: [number, number, number, number]): void;
  resetView(): void;
  resetNorth(): void;
  zoomIn(): void;
  zoomOut(): void;
  locateUser(): Promise<LngLat | null>;
  setMarker(lngLat: LngLat | null, label?: string): void;
}

export interface LandMapProps {
  fields: MapField[];
  selectedId: string | null;
  editingId: string | null;
  basemap: BasemapId;
  showBoundaries: boolean;
  /** Satellite: EOX labels overlay (default off). Standard map: its own place labels (default on). */
  showLabels?: boolean;
  padding?: Padding;
  /** The site's reduced-motion setting: the camera jumps instead of flying. MapLibre reads the system one itself. */
  reducedMotion?: boolean;
  /** A click that would make the edges of the field cross was not added. */
  onPointRefused?(): void;
  onSelect(id: string | null): void;
  onModeChange(mode: DrawMode): void;
  onDraftChange(g: PolygonGeometry | null, info: DraftInfo): void;
  onDrawFinish(g: PolygonGeometry): void;
  onHistoryChange(h: { canUndo: boolean; canRedo: boolean }): void;
  onPointer(lngLat: LngLat | null): void;
  onView(v: MapView): void;
  onStatus(s: { state: "loading" | "ready" | "error"; message?: string }): void;
  onTileError?(basemap: BasemapId): void;
  /** Optional class name for the map container. */
  className?: string;
}

/* ───────────────────────────── geometry helpers ───────────────────────────── */

const round9 = (n: number) => Math.round(n * 1e9) / 1e9;

/** Open ring (no repeated last position), consecutive duplicates removed. */
function openRing(ring: number[][]): LngLat[] {
  const out: LngLat[] = [];
  for (const p of ring) {
    const q: LngLat = [p[0], p[1]];
    const last = out[out.length - 1];
    if (!last || last[0] !== q[0] || last[1] !== q[1]) out.push(q);
  }
  if (out.length > 1) {
    const a = out[0];
    const b = out[out.length - 1];
    if (a[0] === b[0] && a[1] === b[1]) out.pop();
  }
  return out;
}

function polygonFrom(open: LngLat[]): PolygonGeometry {
  const ring = open.map((p) => [round9(p[0]), round9(p[1])] as LngLat);
  return { type: "Polygon", coordinates: [[...ring, [ring[0][0], ring[0][1]]]] };
}

function bboxOf(points: LngLat[]): [number, number, number, number] {
  let w = Infinity,
    s = Infinity,
    e = -Infinity,
    n = -Infinity;
  for (const [x, y] of points) {
    if (x < w) w = x;
    if (x > e) e = x;
    if (y < s) s = y;
    if (y > n) n = y;
  }
  return [w, s, e, n];
}

function pointInRing(pt: LngLat, ring: LngLat[]): boolean {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i];
    const [xj, yj] = ring[j];
    if (yi > pt[1] !== yj > pt[1] && pt[0] < ((xj - xi) * (pt[1] - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

/** A point inside the polygon for its label: area centroid if inside, else the middle of the widest chord. */
function labelPoint(open: LngLat[]): LngLat {
  let a = 0,
    cx = 0,
    cy = 0;
  for (let i = 0; i < open.length; i++) {
    const [x0, y0] = open[i];
    const [x1, y1] = open[(i + 1) % open.length];
    const f = x0 * y1 - x1 * y0;
    a += f;
    cx += (x0 + x1) * f;
    cy += (y0 + y1) * f;
  }
  if (a !== 0) {
    const c: LngLat = [cx / (3 * a), cy / (3 * a)];
    if (pointInRing(c, open)) return c;
  }
  const [w, s, e, n] = bboxOf(open);
  let best: LngLat = [(w + e) / 2, (s + n) / 2];
  let bestW = -1;
  for (let k = 1; k < 8; k++) {
    const y = s + ((n - s) * k) / 8;
    const xs: number[] = [];
    for (let i = 0; i < open.length; i++) {
      const [x0, y0] = open[i];
      const [x1, y1] = open[(i + 1) % open.length];
      if (y0 > y !== y1 > y) xs.push(x0 + ((y - y0) * (x1 - x0)) / (y1 - y0));
    }
    xs.sort((p, q) => p - q);
    for (let i = 0; i + 1 < xs.length; i += 2) {
      if (xs[i + 1] - xs[i] > bestW) {
        bestW = xs[i + 1] - xs[i];
        best = [(xs[i] + xs[i + 1]) / 2, y];
      }
    }
  }
  return best;
}

function webgl2Available(): boolean {
  try {
    const c = document.createElement("canvas");
    return !!c.getContext("webgl2");
  } catch {
    return false;
  }
}

/* ───────────────────────────── ids ───────────────────────────── */

const SRC = {
  sat: "sat",
  satLabels: "sat-labels",
  admin: "land-admin",
  fields: "land-fields",
  fieldLabels: "land-field-labels",
  activeVertex: "land-active-vertex",
} as const;

const LYR = {
  bg: "land-bg",
  sat: "sat",
  satLabels: "sat-labels",
  anchor: "land-anchor-basemap",
  adminNeighbour: "land-admin-neighbour",
  adminRegion: "land-admin-region",
  adminCountry: "land-admin-country",
  adminRegionLabel: "land-admin-region-label",
  fieldsFill: "land-fields-fill",
  fieldsCasing: "land-fields-selected-casing",
  fieldsOutline: "land-fields-outline",
  fieldsLabel: "land-fields-label",
  activeVertex: "land-active-vertex",
} as const;

const STD_PREFIX = "std-";
const ADMIN_LAYERS = [LYR.adminNeighbour, LYR.adminRegion, LYR.adminCountry, LYR.adminRegionLabel];
const EMPTY_FC: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };
const TILE_ERROR_THROTTLE_MS = 15000;
const DEFAULT_PADDING: Padding = { top: 0, bottom: 0, left: 0, right: 0 };

/* ───────────────────────────── controller ───────────────────────────── */

type Getter = () => LandMapProps;

interface EditSession {
  tdId: string | number;
  /** Field id, or DRAFT_FIELD_ID when editing the unsaved draft. */
  fieldId: string;
  original: PolygonGeometry;
  history: PolygonGeometry[];
  index: number;
}

class LandMapController {
  private map: MlMap | null = null;
  private draw: TerraDraw | null = null;
  private ready = false;
  private destroyed = false;
  private mode: DrawMode = "idle";
  private modeChangedAt = 0;
  private drawingId: string | number | null = null;
  private draftId: string | number | null = null;
  private edit: EditSession | null = null;
  private activeVertex: number | null = null;
  private coarse = false;
  private stdState: "idle" | "loading" | "loaded" | "error" = "idle";
  private stdLayers: string[] = [];
  private stdSymbolLayers: string[] = [];
  private tileErrorAt: Record<BasemapId, number> = { satellite: 0, standard: 0 };
  private searchMarker: Marker | null = null;
  private userMarker: Marker | null = null;
  private viewFrame = 0;
  private crosshair: HTMLDivElement | null = null;
  private pointerFrame = 0;
  private pendingPointer: LngLat | null = null;
  private mql: MediaQueryList | null = null;
  private lastHistory = { canUndo: false, canRedo: false };

  constructor(
    private container: HTMLDivElement,
    private props: Getter,
  ) {
    this.props().onStatus({ state: "loading" });
    this.mql = typeof window.matchMedia === "function" ? window.matchMedia("(pointer: coarse)") : null;
    this.coarse = !!this.mql?.matches;

    if (!webgl2Available()) {
      this.fail(MESSAGES[getLocale()].map.noWebgl);
      return;
    }

    try {
      this.map = new MlMap({
        container,
        style: this.baseStyle(),
        minZoom: 2,
        maxZoom: 19,
        maxPitch: 0,
        pitchWithRotate: false,
        touchPitch: false,
        rollEnabled: false,
        dragRotate: true,
        attributionControl: false,
        renderWorldCopies: false,
        canvasContextAttributes: { antialias: true },
      });
    } catch (err) {
      this.fail(`The map could not start: ${(err as Error)?.message ?? "unknown error"}.`);
      return;
    }

    const map = this.map;
    map.setPadding(this.props().padding ?? DEFAULT_PADDING);
    map.fitBounds(
      [
        [KG_BBOX[0], KG_BBOX[1]],
        [KG_BBOX[2], KG_BBOX[3]],
      ],
      { padding: this.extraPadding(24), animate: false },
    );
    map.touchZoomRotate.enableRotation();
    map.addControl(new AttributionControl({}), "bottom-right");
    map.addControl(new ScaleControl({ unit: "metric", maxWidth: 110 }), "bottom-left");

    map.on("load", this.onLoad);
    map.on("error", this.onMapError);
    map.on("move", this.scheduleView);
    map.on("mousemove", this.onMouseMove);
    map.on("click", this.onMapClick);
    map.on("webglcontextlost", this.onContextLost);
    map.on("webglcontextrestored", this.onContextRestored);
    map.getCanvas().addEventListener("mouseleave", this.onMouseLeave);
    map.getCanvas().addEventListener("pointerdown", this.onPointerDown, true);
    map.getCanvas().addEventListener("keydown", this.onCanvasKeyDown);
    this.crosshair = document.createElement("div");
    this.crosshair.className = "land-crosshair";
    this.crosshair.dataset.crosshair = "";
    this.crosshair.setAttribute("aria-hidden", "true");
    container.appendChild(this.crosshair);
    document.addEventListener("keydown", this.onKeyDown);
    this.mql?.addEventListener?.("change", this.onCoarseChange);
  }

  /* ── lifecycle ── */

  destroy() {
    this.destroyed = true;
    document.removeEventListener("keydown", this.onKeyDown);
    this.mql?.removeEventListener?.("change", this.onCoarseChange);
    cancelAnimationFrame(this.viewFrame);
    cancelAnimationFrame(this.pointerFrame);
    this.searchMarker?.remove();
    this.userMarker?.remove();
    const map = this.map;
    if (map) {
      map.getCanvas().removeEventListener("mouseleave", this.onMouseLeave);
      map.getCanvas().removeEventListener("pointerdown", this.onPointerDown, true);
      map.getCanvas().removeEventListener("keydown", this.onCanvasKeyDown);
    }
    try {
      this.draw?.stop();
    } catch {
      /* map may already be torn down */
    }
    this.draw = null;
    try {
      map?.remove();
    } catch {
      /* ignore */
    }
    this.map = null;
    this.ready = false;
  }

  private fail(message: string) {
    const div = document.createElement("div");
    div.className = "land-map__error";
    div.setAttribute("role", "alert");
    div.textContent = message;
    this.container.appendChild(div);
    this.props().onStatus({ state: "error", message });
  }

  /**
   * Panel padding (props.padding) lives on the MapLibre transform via setPadding, so getCenter()
   * is the centre of the visible area and every camera call frames inside it. Camera methods
   * only pass their own extra margin; MapLibre adds the two (cameraForBoxAndBearing).
   */
  private extraPadding(extra: number | Padding = 0): Padding {
    return typeof extra === "number" ? { top: extra, bottom: extra, left: extra, right: extra } : extra;
  }

  /** Apply props.padding to the transform (called when panels open or close). */
  syncPadding() {
    const map = this.map;
    if (!map) return;
    const p = this.props().padding ?? DEFAULT_PADDING;
    const cur = map.getPadding();
    if (cur.top === p.top && cur.bottom === p.bottom && cur.left === p.left && cur.right === p.right) return;
    // Don't interrupt a camera animation (e.g. a fit to a field); apply once it ends.
    if (map.isMoving()) {
      map.once("moveend", () => this.syncPadding());
      return;
    }
    // Change the padding without moving the picture: the new padded centre is whatever is
    // currently drawn at that screen point.
    const { clientWidth: w, clientHeight: h } = map.getContainer();
    const center = map.unproject([(w + p.left - p.right) / 2, (h + p.top - p.bottom) / 2]);
    map.jumpTo({ padding: p, center });
  }

  /* ── style ── */

  private baseStyle(): StyleSpecification {
    const sat = getBasemap("satellite");
    const p = this.props();
    const satVisible = p.basemap === "satellite";
    const vis = (v: boolean) => (v ? "visible" : "none") as "visible" | "none";
    const sources: Record<string, SourceSpecification> = {
      [SRC.sat]: {
        type: "raster",
        tiles: sat.tiles,
        tileSize: sat.tileSize,
        minzoom: sat.minzoom,
        maxzoom: sat.maxzoom,
        attribution: sat.attribution,
      },
      [SRC.admin]: { type: "geojson", data: ADMIN_BOUNDARIES.url, attribution: ADMIN_BOUNDARIES.attribution },
      [SRC.fields]: { type: "geojson", data: EMPTY_FC },
      [SRC.fieldLabels]: { type: "geojson", data: EMPTY_FC },
    };
    if (sat.labels) {
      sources[SRC.satLabels] = {
        type: "raster",
        tiles: sat.labels.tiles,
        tileSize: sat.labels.tileSize,
        minzoom: sat.labels.minzoom,
        maxzoom: sat.labels.maxzoom,
        attribution: sat.labels.attribution,
      };
    }
    const kind = (k: string): FilterSpecification => ["==", ["get", "kind"], k];
    const layers: LayerSpecification[] = [
      { id: LYR.bg, type: "background", paint: { "background-color": "#0b1015" } },
      { id: LYR.sat, type: "raster", source: SRC.sat, layout: { visibility: vis(satVisible) }, paint: { "raster-fade-duration": 150 } },
    ];
    if (sat.labels) {
      layers.push({
        id: LYR.satLabels,
        type: "raster",
        source: SRC.satLabels,
        layout: { visibility: vis(satVisible && p.showLabels === true) },
      });
    }
    layers.push(
      { id: LYR.anchor, type: "background", layout: { visibility: "none" }, paint: { "background-opacity": 0 } },
      {
        id: LYR.adminNeighbour,
        type: "line",
        source: SRC.admin,
        filter: kind("neighbour"),
        layout: { visibility: vis(p.showBoundaries), "line-join": "round" },
        paint: { "line-color": "#f1f5f9", "line-opacity": 0.35, "line-width": 0.8 },
      },
      {
        id: LYR.adminRegion,
        type: "line",
        source: SRC.admin,
        filter: kind("region"),
        layout: { visibility: vis(p.showBoundaries), "line-join": "round" },
        paint: { "line-color": "#f1f5f9", "line-opacity": 0.55, "line-width": 0.9, "line-dasharray": [3, 2] },
      },
      {
        id: LYR.adminCountry,
        type: "line",
        source: SRC.admin,
        filter: kind("country"),
        layout: { visibility: vis(p.showBoundaries), "line-join": "round" },
        paint: { "line-color": "#f1f5f9", "line-opacity": 0.85, "line-width": ["interpolate", ["linear"], ["zoom"], 4, 1.2, 10, 2] },
      },
      {
        id: LYR.adminRegionLabel,
        type: "symbol",
        source: SRC.admin,
        filter: kind("region"),
        maxzoom: 9,
        layout: {
          visibility: vis(p.showBoundaries),
          "text-field": ["upcase", ["get", "name"]],
          "text-font": LABEL_FONT,
          "text-size": 10,
          "text-letter-spacing": 0.2,
          "symbol-placement": "point",
        },
        paint: { "text-color": "#e2e8f0", "text-halo-color": COLORS.ink, "text-halo-width": 1.2, "text-opacity": 0.85 },
      },
      {
        id: LYR.fieldsFill,
        type: "fill",
        source: SRC.fields,
        paint: {
          "fill-color": ["get", "color"],
          "fill-opacity": ["case", ["get", "selected"], 0.38, 0.16],
        },
      },
      {
        id: LYR.fieldsCasing,
        type: "line",
        source: SRC.fields,
        filter: ["==", ["get", "selected"], true],
        layout: { "line-join": "round" },
        paint: { "line-color": COLORS.ink, "line-opacity": 0.55, "line-width": 6 },
      },
      {
        id: LYR.fieldsOutline,
        type: "line",
        source: SRC.fields,
        layout: { "line-join": "round" },
        paint: {
          "line-color": ["case", ["get", "selected"], "#eef7e8", ["get", "color"]],
          "line-width": ["case", ["get", "selected"], 2.6, 1.4],
        },
      },
      {
        id: LYR.fieldsLabel,
        type: "symbol",
        source: SRC.fieldLabels,
        minzoom: 10,
        layout: {
          "text-field": ["upcase", ["get", "name"]],
          "text-font": LABEL_FONT,
          "text-size": ["case", ["get", "selected"], 12, 11],
          "text-letter-spacing": 0.12,
          "text-max-width": 10,
          "text-padding": 4,
        },
        paint: {
          "text-color": ["case", ["get", "selected"], "#ffffff", "#f1f5f9"],
          "text-halo-color": COLORS.ink,
          "text-halo-width": 1.4,
        },
      },
    );
    return { version: 8, glyphs: GLYPHS_URL, sources, layers };
  }

  private onLoad = () => {
    const map = this.map;
    if (!map || this.destroyed) return;
    try {
      this.setupDraw(map);
    } catch (err) {
      this.props().onStatus({ state: "error", message: `Drawing tools failed to start: ${(err as Error).message}` });
      return;
    }
    map.addSource(SRC.activeVertex, { type: "geojson", data: EMPTY_FC });
    map.addLayer({
      id: LYR.activeVertex,
      type: "circle",
      source: SRC.activeVertex,
      paint: {
        "circle-radius": activeVertexRadius(this.coarse),
        "circle-color": "rgba(0,0,0,0)",
        "circle-stroke-color": COLORS.warn,
        "circle-stroke-width": 2.5,
      },
    });
    this.ready = true;
    this.renderFields();
    this.applyBasemap();
    this.emitView();
    this.props().onStatus({ state: "ready" });
  };

  /* ── Terra Draw ── */

  private setupDraw(map: MlMap) {
    const sizes = handleSizes(this.coarse);
    const polygon = new TerraDrawPolygonMode({
      pointerDistance: sizes.pointerDistance,
      showCoordinatePoints: true,
      editable: false,
      keyEvents: { cancel: null, finish: "Enter" },
      styles: polygonModeStyles(this.coarse),
      // Block self-intersections when a vertex is committed or the ring is closed; the moving
      // preview is not validated so the cursor keeps following the pointer.
      validation: (feature, ctx) => {
        const t = ctx.updateType as string;
        if (t === "commit" || t === "finish") {
          const result = ValidateNotSelfIntersecting(feature);
          if (!result.valid) this.props().onPointRefused?.();
          return result;
        }
        return { valid: true };
      },
    });
    const select = new TerraDrawSelectMode({
      pointerDistance: sizes.pointerDistance,
      keyEvents: null, // Delete must never delete the whole field; vertex delete is handled here
      allowManualDeselection: false,
      allowManualSelection: false,
      styles: selectModeStyles(this.coarse),
      flags: {
        polygon: {
          feature: {
            draggable: false,
            rotateable: false,
            scaleable: false,
            selfIntersectable: false,
            validation: (feature) => ValidateNotSelfIntersecting(feature),
            coordinates: { draggable: true, midpoints: { draggable: true }, deletable: true },
          },
        },
      },
    });
    const draw = new TerraDraw({
      adapter: new TerraDrawMapLibreGLAdapter({ map, coordinatePrecision: 9, prefixId: "td" }),
      modes: [polygon, select],
      undoRedo: { modeLevel: new TerraDrawModeUndoRedo() },
    });
    draw.start();
    draw.on("change", this.onDrawChange);
    draw.on("finish", this.onDrawFinish);
    draw.on("history", this.emitHistory);
    this.draw = draw;
  }

  private applyPointerProfile(coarse: boolean) {
    if (coarse === this.coarse) return;
    this.coarse = coarse;
    const draw = this.draw;
    if (!draw || !this.map) return;
    const sizes = handleSizes(coarse);
    try {
      draw.updateModeOptions<typeof TerraDrawPolygonMode>("polygon", {
        styles: polygonModeStyles(coarse),
        pointerDistance: sizes.pointerDistance,
      });
      draw.updateModeOptions<typeof TerraDrawSelectMode>("select", {
        styles: selectModeStyles(coarse),
        pointerDistance: sizes.pointerDistance,
      });
      if (this.map.getLayer(LYR.activeVertex)) {
        this.map.setPaintProperty(LYR.activeVertex, "circle-radius", activeVertexRadius(coarse));
      }
    } catch {
      /* styles are cosmetic */
    }
  }

  private onCoarseChange = () => this.applyPointerProfile(!!this.mql?.matches);

  private setMode(m: DrawMode) {
    if (this.mode === m) return;
    this.mode = m;
    this.modeChangedAt = performance.now();
    this.container.dataset.mode = m;
    if (this.map && m !== "idle") this.map.getCanvas().style.cursor = "";
    this.props().onModeChange(m);
    this.emitHistory();
  }

  private snapshotPolygon(id: string | number | null): GeoJSONStoreFeatures | null {
    if (id == null || !this.draw || !this.draw.hasFeature(id)) return null;
    const f = this.draw.getSnapshotFeature(id);
    return f && f.geometry.type === "Polygon" ? f : null;
  }

  private geometryOf(id: string | number | null): PolygonGeometry | null {
    const f = this.snapshotPolygon(id);
    if (!f) return null;
    const open = openRing((f.geometry as GeoJSON.Polygon).coordinates[0]);
    return open.length >= 3 ? polygonFrom(open) : null;
  }

  private emitDraft(g: PolygonGeometry | null, closed: boolean, vertexCount?: number, coords?: LngLat[]) {
    const open = coords ?? (g ? openRing(g.coordinates[0]) : []);
    this.props().onDraftChange(g, { vertexCount: vertexCount ?? open.length, closed, coords: open });
  }

  private emitCurrentDraft() {
    if (this.edit) {
      this.emitDraft(this.geometryOf(this.edit.tdId), true);
    } else if (this.draftId != null) {
      this.emitDraft(this.geometryOf(this.draftId), true);
    } else {
      this.emitDraft(null, false);
    }
  }

  private onDrawChange = (ids: (string | number)[], type: string) => {
    if (this.destroyed || !this.draw) return;
    if (this.mode === "drawing") {
      if (type === "delete" && this.drawingId != null && ids.includes(this.drawingId)) {
        this.drawingId = null;
        this.emitDraft(null, false);
        this.emitHistory();
        return;
      }
      for (const id of ids) {
        const f = this.snapshotPolygon(id);
        if (!f || !f.properties.currentlyDrawing) continue;
        this.drawingId = id;
        const open = openRing((f.geometry as GeoJSON.Polygon).coordinates[0]);
        const committed = Number(f.properties.committedCoordinateCount ?? open.length);
        this.emitDraft(open.length >= 3 ? polygonFrom(open) : null, false, committed, open);
      }
      this.emitHistory();
    } else if (this.mode === "editing" && this.edit && ids.includes(this.edit.tdId)) {
      this.emitDraft(this.geometryOf(this.edit.tdId), true);
      this.renderActiveVertex();
    }
  };

  private onDrawFinish = (id: string | number, ctx: { mode: string; action: string }) => {
    if (this.destroyed || !this.draw) return;
    if (ctx.mode === "polygon" && ctx.action === "draw") {
      const g = this.geometryOf(id);
      this.drawingId = null;
      if (!g) return;
      this.draftId = id;
      // Leave the polygon tool after Terra Draw has finished its own click handling.
      queueMicrotask(() => {
        if (this.destroyed || !this.draw) return;
        if (this.draw.getMode() === "polygon") this.draw.setMode("static");
        this.draw.clearUndoRedoHistory();
        this.setMode("idle");
        this.emitDraft(g, true);
        this.props().onDrawFinish(g);
      });
      return;
    }
    if (this.edit && id === this.edit.tdId && ctx.mode === "select") {
      const g = this.geometryOf(id);
      if (!g) return;
      if (ctx.action === "insertMidpoint" || ctx.action === "deleteCoordinate") this.setActiveVertex(null);
      this.pushEdit(g);
    }
  };

  private pushEdit(g: PolygonGeometry) {
    const e = this.edit;
    if (!e) return;
    const cur = e.history[e.index];
    if (cur && JSON.stringify(cur.coordinates) === JSON.stringify(g.coordinates)) return;
    e.history = e.history.slice(0, e.index + 1);
    e.history.push(g);
    e.index = e.history.length - 1;
    this.emitDraft(g, true);
    this.emitHistory();
  }

  private emitHistory = () => {
    if (this.destroyed) return;
    let h = { canUndo: false, canRedo: false };
    if (this.mode === "drawing" && this.draw) {
      try {
        h = { canUndo: this.draw.canUndo(), canRedo: this.draw.canRedo() };
      } catch {
        /* not enabled */
      }
    } else if (this.mode === "editing" && this.edit) {
      h = { canUndo: this.edit.index > 0, canRedo: this.edit.index < this.edit.history.length - 1 };
    }
    if (h.canUndo === this.lastHistory.canUndo && h.canRedo === this.lastHistory.canRedo) return;
    this.lastHistory = h;
    this.props().onHistoryChange(h);
  };

  /* ── active vertex (keyboard delete target) ── */

  private onPointerDown = (ev: PointerEvent) => {
    this.applyPointerProfile(ev.pointerType !== "mouse");
    if (this.mode !== "editing" || !this.edit || !this.draw) return;
    const hits = this.draw.getFeaturesAtPointerEvent(ev, {
      ignoreSelectFeatures: false,
      pointerDistance: handleSizes(this.coarse).pointerDistance,
    });
    const tdId = this.edit.tdId;
    const pt = hits.find(
      (f) => f.properties.selectionPoint && f.properties.selectionPointFeatureId === tdId && typeof f.properties.index === "number",
    );
    this.setActiveVertex(pt ? (pt.properties.index as number) : null);
  };

  private setActiveVertex(i: number | null) {
    this.activeVertex = i;
    this.renderActiveVertex();
  }

  private renderActiveVertex() {
    const map = this.map;
    if (!map) return;
    const src = map.getSource(SRC.activeVertex) as GeoJSONSource | undefined;
    if (!src) return;
    const g = this.edit && this.activeVertex != null ? this.geometryOf(this.edit.tdId) : null;
    const open = g ? openRing(g.coordinates[0]) : [];
    const p = this.activeVertex != null ? open[this.activeVertex] : undefined;
    src.setData(
      p
        ? { type: "FeatureCollection", features: [{ type: "Feature", properties: {}, geometry: { type: "Point", coordinates: p } }] }
        : EMPTY_FC,
    );
    if (p && map.getLayer(LYR.activeVertex)) map.moveLayer(LYR.activeVertex);
  }

  deleteActiveVertex(): boolean {
    const e = this.edit;
    if (!e || !this.draw || this.activeVertex == null) return false;
    const g = this.geometryOf(e.tdId);
    if (!g) return false;
    const open = openRing(g.coordinates[0]);
    if (open.length <= 3 || this.activeVertex >= open.length) return false;
    open.splice(this.activeVertex, 1);
    const next = polygonFrom(open);
    const check = ValidateNotSelfIntersecting({ type: "Feature", id: e.tdId, geometry: next, properties: {} } as GeoJSONStoreFeatures);
    if (!check.valid) return false;
    try {
      this.draw.updateFeatureGeometry(e.tdId, next);
    } catch {
      return false;
    }
    this.setActiveVertex(null);
    this.pushEdit(next);
    return true;
  }

  /* ── drawing / editing API ── */

  startDrawing() {
    const draw = this.draw;
    if (!draw || !this.ready) return;
    if (this.mode === "editing") this.cancel();
    if (this.mode === "drawing") return;
    if (this.draftId != null) {
      if (draw.hasFeature(this.draftId)) draw.removeFeatures([this.draftId]);
      this.draftId = null;
      this.emitDraft(null, false);
    }
    draw.setMode("polygon");
    draw.clearUndoRedoHistory();
    this.setMode("drawing");
    this.map?.getCanvas().focus({ preventScroll: true });
  }

  finishDrawing() {
    if (this.mode !== "drawing" || !this.map) return;
    // Terra Draw's polygon mode closes on its configured key (Enter), listened to on the canvas.
    this.map.getCanvas().dispatchEvent(new KeyboardEvent("keyup", { key: "Enter", bubbles: true }));
  }

  addCornerAtCentre() {
    const map = this.map;
    if (this.mode !== "drawing" || !map) return;
    // Terra Draw takes corners from pointer events on the canvas only, so send it the ones a click would.
    const canvas = map.getCanvas();
    const box = canvas.getBoundingClientRect();
    const at = map.project(map.getCenter());
    const init: PointerEventInit = {
      bubbles: true,
      clientX: box.left + at.x,
      clientY: box.top + at.y,
      pointerId: 1,
      isPrimary: true,
      pointerType: this.coarse ? "touch" : "mouse",
    };
    canvas.dispatchEvent(new PointerEvent("pointermove", { ...init, button: -1 }));
    canvas.dispatchEvent(new PointerEvent("pointerdown", { ...init, button: 0, buttons: 1 }));
    canvas.dispatchEvent(new PointerEvent("pointerup", { ...init, button: 0 }));
  }

  /** While drawing, the arrow keys move in small steps: MapLibre's own 100 px is too coarse for a corner. */
  private onCanvasKeyDown = (e: KeyboardEvent) => {
    if (this.mode !== "drawing" || !this.map || e.ctrlKey || e.metaKey || e.altKey || e.shiftKey) return;
    const step: Record<string, [number, number]> = { ArrowLeft: [-20, 0], ArrowRight: [20, 0], ArrowUp: [0, -20], ArrowDown: [0, 20] };
    const by = step[e.key];
    if (!by && e.key !== " ") return;
    e.preventDefault();
    e.stopPropagation();
    if (by) this.map.panBy(by, { duration: 0 });
    else if (!e.repeat) this.addCornerAtCentre();
  };

  startEditing(fieldId: string) {
    const draw = this.draw;
    if (!draw || !this.ready) return;
    if (this.mode === "drawing") this.cancel();
    if (this.edit) {
      if (this.edit.fieldId === fieldId) return;
      this.cancel();
    }
    let tdId: string | number;
    let original: PolygonGeometry | null;
    if (fieldId === DRAFT_FIELD_ID || (this.draftId != null && fieldId === String(this.draftId))) {
      if (this.draftId == null) return;
      tdId = this.draftId;
      original = this.geometryOf(tdId);
      fieldId = DRAFT_FIELD_ID;
    } else {
      const field = this.props().fields.find((f) => f.id === fieldId);
      if (!field) return;
      const open = openRing(field.geometry.coordinates[0] ?? []);
      if (open.length < 3) return;
      original = polygonFrom(open);
      tdId = draw.getFeatureId();
      const res = draw.addFeatures([{ type: "Feature", id: tdId, geometry: original, properties: { mode: "polygon" } }]);
      if (!res[0]?.valid) {
        console.warn("[LandMap] field could not be loaded for editing:", res[0]?.reason);
        return;
      }
    }
    if (!original) return;
    this.edit = { tdId, fieldId, original, history: [original], index: 0 };
    this.renderFields();
    draw.selectFeature(tdId);
    this.setMode("editing");
    this.emitDraft(original, true);
    this.emitHistory();
    this.map?.getCanvas().focus({ preventScroll: true });
  }

  finishEditing(): PolygonGeometry | null {
    const e = this.edit;
    const draw = this.draw;
    if (!e || !draw) return null;
    const g = this.geometryOf(e.tdId);
    this.endEdit(false);
    return g;
  }

  private endEdit(restore: boolean) {
    const e = this.edit;
    const draw = this.draw;
    if (!e || !draw) return;
    try {
      if (draw.getMode() === "select") draw.deselectFeature(e.tdId);
    } catch {
      /* not selected */
    }
    if (e.fieldId === DRAFT_FIELD_ID) {
      if (restore && draw.hasFeature(e.tdId)) {
        try {
          draw.updateFeatureGeometry(e.tdId, e.original);
        } catch {
          /* keep current */
        }
      }
    } else if (draw.hasFeature(e.tdId)) {
      draw.removeFeatures([e.tdId]);
    }
    draw.setMode("static");
    draw.clearUndoRedoHistory();
    this.edit = null;
    this.setActiveVertex(null);
    this.renderFields();
    this.setMode("idle");
    this.emitCurrentDraft();
  }

  cancel() {
    const draw = this.draw;
    if (!draw) return;
    if (this.mode === "drawing") {
      draw.setMode("static"); // polygon mode cleanUp removes the in-progress feature
      draw.clearUndoRedoHistory();
      this.drawingId = null;
      this.setMode("idle");
      this.emitCurrentDraft();
    } else if (this.edit) {
      this.endEdit(true);
    }
  }

  deleteDraft() {
    const draw = this.draw;
    if (!draw) return;
    if (this.mode === "drawing") {
      this.cancel();
      return;
    }
    if (this.edit?.fieldId === DRAFT_FIELD_ID) this.endEdit(true);
    if (this.draftId != null) {
      if (draw.hasFeature(this.draftId)) draw.removeFeatures([this.draftId]);
      this.draftId = null;
      this.emitDraft(null, false);
    }
  }

  undo() {
    if (this.mode === "drawing") {
      try {
        this.draw?.undo();
      } catch {
        /* nothing to undo */
      }
      this.emitHistory();
      return;
    }
    const e = this.edit;
    if (this.mode === "editing" && e && e.index > 0) {
      e.index -= 1;
      this.applyEditSnapshot();
    }
  }

  redo() {
    if (this.mode === "drawing") {
      try {
        this.draw?.redo();
      } catch {
        /* nothing to redo */
      }
      this.emitHistory();
      return;
    }
    const e = this.edit;
    if (this.mode === "editing" && e && e.index < e.history.length - 1) {
      e.index += 1;
      this.applyEditSnapshot();
    }
  }

  private applyEditSnapshot() {
    const e = this.edit;
    if (!e || !this.draw) return;
    const g = e.history[e.index];
    try {
      this.draw.updateFeatureGeometry(e.tdId, g);
    } catch (err) {
      console.warn("[LandMap] undo/redo failed:", (err as Error).message);
    }
    this.setActiveVertex(null);
    this.emitDraft(g, true);
    this.emitHistory();
  }

  /* ── fields / basemap / overlays ── */

  renderFields() {
    const map = this.map;
    if (!map || !this.ready) return;
    const p = this.props();
    const hidden = this.edit && this.edit.fieldId !== DRAFT_FIELD_ID ? this.edit.fieldId : p.editingId;
    const polys: GeoJSON.Feature[] = [];
    const labels: GeoJSON.Feature[] = [];
    for (const f of p.fields) {
      if (f.id === hidden) continue;
      const open = openRing(f.geometry?.coordinates?.[0] ?? []);
      if (open.length < 3) continue;
      const selected = f.id === p.selectedId;
      const props = { id: f.id, name: f.name, selected, color: LAND_CLASS_COLOR[f.landClass] ?? COLORS.agri };
      polys.push({ type: "Feature", properties: props, geometry: f.geometry });
      labels.push({ type: "Feature", properties: props, geometry: { type: "Point", coordinates: labelPoint(open) } });
    }
    (map.getSource(SRC.fields) as GeoJSONSource | undefined)?.setData({ type: "FeatureCollection", features: polys });
    (map.getSource(SRC.fieldLabels) as GeoJSONSource | undefined)?.setData({ type: "FeatureCollection", features: labels });
  }

  applyBasemap() {
    const map = this.map;
    if (!map || !this.ready) return;
    const p = this.props();
    const wantStd = p.basemap === "standard";
    if (wantStd && this.stdState === "idle") void this.loadStandard();
    const stdUsable = this.stdState === "loaded";
    // While the vector style loads (or if it failed) keep the imagery visible rather than a blank map.
    const showSat = !wantStd || !stdUsable;
    const setVis = (id: string, v: boolean) => {
      if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", v ? "visible" : "none");
    };
    setVis(LYR.sat, showSat);
    setVis(LYR.satLabels, showSat && !wantStd && p.showLabels === true);
    const symbols = new Set(this.stdSymbolLayers);
    for (const id of this.stdLayers) {
      setVis(id, wantStd && stdUsable && (!symbols.has(id) || p.showLabels !== false));
    }
  }

  private async loadStandard() {
    const map = this.map;
    if (!map) return;
    const std = getBasemap("standard");
    this.stdState = "loading";
    try {
      const res = await fetch(std.styleUrl);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const style = (await res.json()) as StyleSpecification;
      if (this.destroyed || this.map !== map) return;
      if (style.glyphs && style.glyphs !== GLYPHS_URL) map.setGlyphs(style.glyphs);
      if (typeof style.sprite === "string") map.addSprite("default", style.sprite);
      else if (Array.isArray(style.sprite)) for (const s of style.sprite) map.addSprite(s.id, s.url);
      for (const [id, src] of Object.entries(style.sources ?? {})) {
        const spec = { ...src } as SourceSpecification & { attribution?: string };
        spec.attribution = std.attribution;
        map.addSource(STD_PREFIX + id, spec);
      }
      const ids: string[] = [];
      const symbols: string[] = [];
      for (const layer of style.layers ?? []) {
        const l = { ...layer, id: STD_PREFIX + layer.id } as LayerSpecification & { source?: string; layout?: Record<string, unknown> };
        if ("source" in layer && typeof layer.source === "string") l.source = STD_PREFIX + layer.source;
        l.layout = { ...(layer.layout ?? {}), visibility: "none" };
        map.addLayer(l as LayerSpecification, LYR.anchor);
        ids.push(l.id);
        if (layer.type === "symbol") symbols.push(l.id);
      }
      this.stdLayers = ids;
      this.stdSymbolLayers = symbols;
      this.stdState = "loaded";
    } catch (err) {
      if (this.destroyed) return;
      console.warn("[LandMap] standard basemap failed to load:", (err as Error).message);
      this.stdState = "error";
      this.reportTileError("standard", true);
      // allow a retry on the next switch
      setTimeout(() => {
        if (this.stdState === "error") this.stdState = "idle";
      }, TILE_ERROR_THROTTLE_MS);
    }
    this.applyBasemap();
  }

  setBoundaries(show: boolean) {
    const map = this.map;
    if (!map || !this.ready) return;
    for (const id of ADMIN_LAYERS) if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", show ? "visible" : "none");
  }

  private reportTileError(b: BasemapId, force = false) {
    const now = Date.now();
    if (!force && now - this.tileErrorAt[b] < TILE_ERROR_THROTTLE_MS) return;
    this.tileErrorAt[b] = now;
    this.props().onTileError?.(b);
  }

  private onMapError = (e: ErrorEvent) => {
    const sid = (e as ErrorEvent & { sourceId?: string }).sourceId;
    if (!sid) return;
    if (sid === SRC.sat || sid === SRC.satLabels) this.reportTileError("satellite");
    else if (sid.startsWith(STD_PREFIX)) this.reportTileError("standard");
  };

  private onContextLost = () => {
    this.props().onStatus({ state: "error", message: MESSAGES[getLocale()].map.contextLost });
  };
  private onContextRestored = () => this.props().onStatus({ state: "ready" });

  /* ── pointer / view ── */

  private onMouseMove = (e: { lngLat: { lng: number; lat: number }; point: { x: number; y: number } }) => {
    this.pendingPointer = [e.lngLat.lng, e.lngLat.lat];
    if (!this.pointerFrame) {
      this.pointerFrame = requestAnimationFrame(() => {
        this.pointerFrame = 0;
        if (!this.destroyed) this.props().onPointer(this.pendingPointer);
      });
    }
    const map = this.map;
    if (map && this.mode === "idle" && this.ready) {
      const hit = map.queryRenderedFeatures([e.point.x, e.point.y], { layers: [LYR.fieldsFill] }).length > 0;
      map.getCanvas().style.cursor = hit ? "pointer" : "";
    }
  };

  private onMouseLeave = () => {
    this.pendingPointer = null;
    this.props().onPointer(null);
  };

  private onMapClick = (e: { point: { x: number; y: number } }) => {
    const map = this.map;
    if (!map || !this.ready || this.mode !== "idle") return;
    if (performance.now() - this.modeChangedAt < 350) return; // the click that finished a drawing
    const hits = map.queryRenderedFeatures([e.point.x, e.point.y], { layers: [LYR.fieldsFill] });
    const id = hits[0]?.properties?.id;
    this.props().onSelect(typeof id === "string" ? id : null);
  };

  private scheduleView = () => {
    if (this.viewFrame) return;
    this.viewFrame = requestAnimationFrame(() => {
      this.viewFrame = 0;
      this.emitView();
    });
  };

  private emitView() {
    const map = this.map;
    if (!map || this.destroyed) return;
    const c = map.getCenter();
    const zoom = map.getZoom();
    // MapLibre zoom is defined on a 512 px world: m/px = C·cos(φ) / (512·2^z)
    const metersPerPixel = (40075016.686 * Math.cos((c.lat * Math.PI) / 180)) / (512 * Math.pow(2, zoom));
    if (this.crosshair) {
      const at = map.project(c);
      this.crosshair.style.transform = `translate(${at.x}px, ${at.y}px)`;
    }
    this.props().onView({ center: [c.lng, c.lat], zoom, bearing: map.getBearing(), metersPerPixel });
  }

  /* ── keyboard ── */

  private onKeyDown = (e: KeyboardEvent) => {
    if (e.defaultPrevented || !this.map) return;
    const t = e.target as HTMLElement | null;
    const onPage = !t || t === document.body || t === document.documentElement || this.container.contains(t);
    if (!onPage) return;
    if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
    const canvas = this.map.getCanvas();
    const mod = e.ctrlKey || e.metaKey;
    const key = e.key.toLowerCase();
    if (mod && key === "z") {
      if (this.mode === "idle") return;
      e.preventDefault();
      if (e.shiftKey) this.redo();
      else this.undo();
      return;
    }
    if (mod && key === "y") {
      if (this.mode === "idle") return;
      e.preventDefault();
      this.redo();
      return;
    }
    if (e.key === "Escape" && this.mode !== "idle") {
      e.preventDefault();
      this.cancel();
      return;
    }
    if (e.key === "Enter" && this.mode === "drawing") {
      e.preventDefault();
      if (t !== canvas) this.finishDrawing(); // on the canvas Terra Draw handles Enter itself (keyup)
      return;
    }
    if ((e.key === "Delete" || e.key === "Backspace") && this.mode === "editing" && this.activeVertex != null) {
      e.preventDefault();
      this.deleteActiveVertex();
    }
  };

  /* ── camera ── */

  private motion() {
    return this.props().reducedMotion ? { animate: false } : {};
  }

  flyTo(lngLat: LngLat, zoom?: number) {
    // No padding here: the panel padding is already on the transform (see extraPadding). Passing
    // it again made later fitBounds calls double it (QA-2: "Show all" after a search).
    this.map?.flyTo({
      center: lngLat,
      zoom: zoom ?? Math.max(this.map.getZoom(), 14),
      ...this.motion(),
    });
  }

  fitBbox(bbox: [number, number, number, number], extra: number | Padding = 48) {
    const map = this.map;
    if (!map) return;
    const [w, s, e, n] = bbox;
    const pad = 0.0005;
    map.fitBounds(
      [
        [w === e ? w - pad : w, s === n ? s - pad : s],
        [w === e ? e + pad : e, s === n ? n + pad : n],
      ],
      { padding: this.extraPadding(extra), maxZoom: 18, ...this.motion() },
    );
  }

  fitGeometry(g: PolygonGeometry, opts?: { padding?: number | Padding }) {
    const open = openRing(g.coordinates[0] ?? []);
    if (!open.length) return;
    this.fitBbox(bboxOf(open), opts?.padding ?? 48);
  }

  resetView() {
    this.map?.fitBounds(
      [
        [KG_BBOX[0], KG_BBOX[1]],
        [KG_BBOX[2], KG_BBOX[3]],
      ],
      { padding: this.extraPadding(24), bearing: 0, ...this.motion() },
    );
  }

  resetNorth() {
    this.map?.resetNorth(this.motion());
  }
  zoomIn() {
    this.map?.zoomIn(this.motion());
  }
  zoomOut() {
    this.map?.zoomOut(this.motion());
  }

  setMarker(lngLat: LngLat | null, label?: string) {
    this.searchMarker?.remove();
    this.searchMarker = null;
    if (!lngLat || !this.map) return;
    const el = document.createElement("div");
    el.className = "land-pin";
    const dot = document.createElement("div");
    dot.className = "land-pin__dot";
    el.appendChild(dot);
    if (label) {
      const l = document.createElement("div");
      l.className = "land-pin__label";
      l.textContent = label;
      el.appendChild(l);
    }
    this.searchMarker = new Marker({ element: el, anchor: "center" }).setLngLat(lngLat).addTo(this.map);
  }

  locateUser(): Promise<LngLat | null> {
    return new Promise((resolve) => {
      if (typeof navigator === "undefined" || !navigator.geolocation) return resolve(null);
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          if (this.destroyed || !this.map) return resolve(null);
          const ll: LngLat = [pos.coords.longitude, pos.coords.latitude];
          this.userMarker?.remove();
          const el = document.createElement("div");
          el.className = "land-user";
          el.setAttribute("aria-label", MESSAGES[getLocale()].map.myLocation);
          this.userMarker = new Marker({ element: el, anchor: "center" }).setLngLat(ll).addTo(this.map);
          this.flyTo(ll, 15);
          resolve(ll);
        },
        () => resolve(null),
        { enableHighAccuracy: true, timeout: 10000, maximumAge: 60000 },
      );
    });
  }
}

/* ───────────────────────────── React wrapper ───────────────────────────── */

export const LandMap = forwardRef<LandMapHandle, LandMapProps>(function LandMap(props, ref) {
  const containerRef = useRef<HTMLDivElement>(null);
  const propsRef = useRef(props);
  const ctrlRef = useRef<LandMapController | null>(null);

  useLayoutEffect(() => {
    propsRef.current = props;
  });

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const ctrl = new LandMapController(el, () => propsRef.current);
    ctrlRef.current = ctrl;
    return () => {
      ctrl.destroy();
      if (ctrlRef.current === ctrl) ctrlRef.current = null;
      // remove anything MapLibre or the error overlay left behind (strict-mode remount)
      el.replaceChildren();
    };
  }, []);

  const { fields, selectedId, editingId, basemap, showLabels, showBoundaries } = props;
  useEffect(() => {
    ctrlRef.current?.renderFields();
  }, [fields, selectedId, editingId]);
  useEffect(() => {
    ctrlRef.current?.applyBasemap();
  }, [basemap, showLabels]);
  useEffect(() => {
    ctrlRef.current?.setBoundaries(showBoundaries);
  }, [showBoundaries]);
  const padKey = props.padding ? `${props.padding.top},${props.padding.right},${props.padding.bottom},${props.padding.left}` : "";
  useEffect(() => {
    ctrlRef.current?.syncPadding();
  }, [padKey]);

  useImperativeHandle(
    ref,
    (): LandMapHandle => ({
      startDrawing: () => ctrlRef.current?.startDrawing(),
      finishDrawing: () => ctrlRef.current?.finishDrawing(),
      addCornerAtCentre: () => ctrlRef.current?.addCornerAtCentre(),
      startEditing: (id) => ctrlRef.current?.startEditing(id),
      finishEditing: () => ctrlRef.current?.finishEditing() ?? null,
      cancel: () => ctrlRef.current?.cancel(),
      undo: () => ctrlRef.current?.undo(),
      redo: () => ctrlRef.current?.redo(),
      deleteDraft: () => ctrlRef.current?.deleteDraft(),
      deleteActiveVertex: () => ctrlRef.current?.deleteActiveVertex() ?? false,
      flyTo: (ll, z) => ctrlRef.current?.flyTo(ll, z),
      fitGeometry: (g, o) => ctrlRef.current?.fitGeometry(g, o),
      fitBbox: (b) => ctrlRef.current?.fitBbox(b),
      resetView: () => ctrlRef.current?.resetView(),
      resetNorth: () => ctrlRef.current?.resetNorth(),
      zoomIn: () => ctrlRef.current?.zoomIn(),
      zoomOut: () => ctrlRef.current?.zoomOut(),
      locateUser: () => ctrlRef.current?.locateUser() ?? Promise.resolve(null),
      setMarker: (ll, label) => ctrlRef.current?.setMarker(ll, label),
    }),
    [],
  );

  return (
    <div
      ref={containerRef}
      className={`land-map${props.className ? ` ${props.className}` : ""}`}
      data-mode="idle"
      aria-label="Field map"
      role="application"
    />
  );
});

export default LandMap;
