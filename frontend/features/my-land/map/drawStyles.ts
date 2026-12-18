/**
 * Visual styling for the My Land map: Terra Draw mode styles (draft polygon + handles) and the
 * MapLibre paint for saved fields / admin boundaries. Colours follow app/globals.css tokens.
 */
import type { LandClass } from "@/lib/land/types";

type Hex = `#${string}`;

export const COLORS = {
  ink: "#06090d" as Hex,
  agri: "#a3c98b" as Hex,
  agriStrong: "#c6e3b3" as Hex,
  white: "#ffffff" as Hex,
  fg: "#f1f5f9" as Hex,
  muted: "#94a3b8" as Hex,
  water: "#38bdf8" as Hex,
  warn: "#f5b942" as Hex,
};

/** Fill colour per land class — all in the agri family so fields read as one system. */
export const LAND_CLASS_COLOR: Record<LandClass, Hex> = {
  agricultural_field: "#a3c98b",
  pasture: "#c8d48a",
  orchard: "#7fc79a",
  greenhouse: "#dbe7ef",
  other: "#94a3b8",
};

/** Handle sizes (px radius) — finger-sized on coarse pointers. */
export function handleSizes(coarse: boolean) {
  return coarse
    ? { vertex: 9, vertexOutline: 3, midpoint: 6, closing: 11, pointerDistance: 36 }
    : { vertex: 5, vertexOutline: 2, midpoint: 3.5, closing: 7, pointerDistance: 20 };
}

/** TerraDrawPolygonMode styles: agri-green draft with white vertex handles. */
export function polygonModeStyles(coarse: boolean) {
  const s = handleSizes(coarse);
  return {
    fillColor: COLORS.agri,
    fillOpacity: 0.22,
    outlineColor: COLORS.agri,
    outlineOpacity: 1,
    outlineWidth: 2.5,
    coordinatePointWidth: s.vertex,
    coordinatePointColor: COLORS.white,
    coordinatePointOpacity: 1,
    coordinatePointOutlineWidth: s.vertexOutline,
    coordinatePointOutlineColor: COLORS.ink,
    coordinatePointOutlineOpacity: 1,
    closingPointWidth: s.closing,
    closingPointColor: COLORS.agri,
    closingPointOpacity: 1,
    closingPointOutlineWidth: s.vertexOutline,
    closingPointOutlineColor: COLORS.white,
    closingPointOutlineOpacity: 1,
    snappingPointWidth: s.vertex,
    snappingPointColor: COLORS.white,
    snappingPointOpacity: 0.8,
    snappingPointOutlineWidth: s.vertexOutline,
    snappingPointOutlineColor: COLORS.ink,
    snappingPointOutlineOpacity: 1,
    editedPointWidth: s.closing,
    editedPointColor: COLORS.white,
    editedPointOpacity: 1,
    editedPointOutlineWidth: s.vertexOutline,
    editedPointOutlineColor: COLORS.agri,
    editedPointOutlineOpacity: 1,
  };
}

/** TerraDrawSelectMode styles (editing): agri polygon, white vertices, translucent midpoints. */
export function selectModeStyles(coarse: boolean) {
  const s = handleSizes(coarse);
  return {
    selectedPolygonColor: COLORS.agri,
    selectedPolygonFillOpacity: 0.24,
    selectedPolygonOutlineColor: COLORS.agriStrong,
    selectedPolygonOutlineWidth: 2.5,
    selectedPolygonOutlineOpacity: 1,
    selectionPointWidth: s.vertex,
    selectionPointColor: COLORS.white,
    selectionPointOpacity: 1,
    selectionPointOutlineColor: COLORS.ink,
    selectionPointOutlineWidth: s.vertexOutline,
    selectionPointOutlineOpacity: 1,
    midPointWidth: s.midpoint,
    midPointColor: COLORS.agri,
    midPointOpacity: 0.9,
    midPointOutlineColor: COLORS.white,
    midPointOutlineWidth: 1.5,
    midPointOutlineOpacity: 0.9,
  };
}

/** Radius of the "active vertex" ring (the vertex Delete/Backspace removes). */
export function activeVertexRadius(coarse: boolean) {
  return handleSizes(coarse).vertex + 5;
}
