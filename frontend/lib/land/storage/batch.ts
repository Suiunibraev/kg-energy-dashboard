import type { ImportCandidate } from "../geojson";
import type { ImportBatch, ImportTarget, NewFarmEdit } from "../repository";
import type { Farm, Field, PolygonGeometry } from "../types";
import {
  buildFarm, buildField, mergeField, notFound, unknownFarm, validateFieldDraft,
  validateFieldPatch, type GeometryValidator,
} from "./validate";

export function prepareNewFarm(
  name: string, edit: NewFarmEdit, existing: Field | undefined,
  now: () => Date, validate?: GeometryValidator,
) {
  const farm = buildFarm(name, now);
  if (edit.kind === "create") {
    const draft = validateFieldDraft({ ...edit.draft, farmId: farm.id }, validate);
    return { farm, field: buildField(draft, now) };
  }
  if (!existing || existing.id !== edit.id) throw notFound("Field");
  const patch = validateFieldPatch({ ...edit.patch, farmId: farm.id }, validate);
  return { farm, field: mergeField(existing, patch, now) };
}

// Validated single rings have unique corners and one closing vertex.
// Rotate to the smallest corner and choose one direction, without a tolerance
// that could accidentally collapse separate neighboring plots.
function boundaryKey(g: PolygonGeometry) {
  const ring = g.coordinates[0].slice(0, -1).map(([x, y]) => x + "," + y);
  let start = 0;
  for (let i = 1; i < ring.length; i++) if (ring[i] < ring[start]) start = i;
  const rotated = ring.slice(start).concat(ring.slice(0, start));
  if (rotated[1] > rotated[rotated.length - 1]) return [rotated[0], ...rotated.slice(1).reverse()].join(";");
  return rotated.join(";");
}

export function uniqueCandidates(rows: ImportCandidate[], saved: Field[]) {
  const ids = new Set(saved.map((f) => f.id));
  const shapes = new Set(saved.map((f) => boundaryKey(f.boundary.geometry)));
  return rows.filter((r) => {
    const key = boundaryKey(r.geometry);
    if (shapes.has(key) || (r.sourceFieldId && ids.has(r.sourceFieldId))) return false;
    shapes.add(key);
    if (r.sourceFieldId) ids.add(r.sourceFieldId);
    return true;
  });
}

export function farmGroup(row: ImportCandidate) {
  if (row.sourceFarmId) return "id:" + row.sourceFarmId;
  return row.properties.farm ? "name:" + row.properties.farm : "unassigned";
}

export function prepareImport(
  rows: ImportCandidate[], target: ImportTarget, farms: Farm[], saved: Field[],
  now: () => Date, validate?: GeometryValidator,
): ImportBatch {
  const pending = uniqueCandidates(rows, saved);
  const added: Farm[] = [];
  const destinations = new Map<string, Farm>();
  const claimed = new Set<string>();
  const byId = new Map(farms.map((f) => [f.id, f]));
  // Reserve exact matches first, including when the local farm has been renamed.
  if (target.kind === "preserve") {
    for (const row of pending) {
      const match = row.sourceFarmId && byId.get(row.sourceFarmId);
      if (match) {
        destinations.set(farmGroup(row), match);
        claimed.add(match.id);
      }
    }
  }
  const fields = pending.map((r, i) => {
    const key = target.kind === "preserve" ? farmGroup(r) : "single";
    const p = r.properties;
    let farm = destinations.get(key);
    if (!farm && target.kind === "existing") {
      farm = byId.get(target.id);
      if (!farm) throw unknownFarm();
    }
    if (!farm && target.kind === "preserve" && p.farm) {
      const matches = farms.filter((f) => f.name === p.farm);
      if (matches.length === 1 && !claimed.has(matches[0].id)) farm = matches[0];
    }
    if (!farm) {
      farm = buildFarm(target.kind === "new" ? target.name : p.farm || "Imported fields", now);
      added.push(farm);
    }
    claimed.add(farm.id);
    destinations.set(key, farm);
    const draft = validateFieldDraft({
      farmId: farm.id, name: r.name?.trim() || "Imported field " + (i + 1),
      landClass: p.landClass ?? "agricultural_field", crop: p.crop ?? "other",
      plantingDate: p.plantingDate ?? null, irrigation: p.irrigation ?? "unknown", notes: p.notes ?? "",
      boundary: { geometry: r.geometry, crs: "EPSG:4326", source: "imported" },
    }, validate);
    return buildField(draft, now);
  });
  return { farms: added, fields, skipped: rows.length - pending.length };
}
