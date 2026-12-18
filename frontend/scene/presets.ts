import { toScene } from "@/lib/geo";

export type Vec3 = [number, number, number];
export interface Shot { pos: Vec3; target: Vec3 }

/** Layer intensities, 0..1, blended per frame. */
export interface Layers {
  snow: number; // elevation-based snow shading (illustrative)
  glacier: number; // Natural Earth glaciated areas
  melt: number; // animated flow on headwater streams (illustrative)
  rivers: number; // reveal of derived drainage network
  naryn: number; // trace of the Naryn (Natural Earth)
  toktogul: number; // reservoir highlight
  cropland: number; // ESA WorldCover cropland
  plants: number; // power plants
  flows: number; // supply arcs to distribution areas (illustrative routing)
  regions: number; // oblast outlines
  labels: number;
  contour: number;
  dim: number; // brightness outside the country (0 dark .. 1 equal)
}

export const ZERO: Layers = { snow: 0, glacier: 0, melt: 0, rivers: 0, naryn: 0, toktogul: 0, cropland: 0, plants: 0, flows: 0, regions: 0, labels: 0, contour: 0.6, dim: 0.5 };

const at = (lon: number, lat: number, y = 0): Vec3 => {
  const [x, z] = toScene(lon, lat);
  return [x, y, z];
};
const off = (v: Vec3, dx: number, dy: number, dz: number): Vec3 => [v[0] + dx, v[1] + dy, v[2] + dz];

export interface Chapter { id: string; shot: Shot; layers: Partial<Layers> }

// One entry per story stop: hero + six chapters. Scroll progress p runs 0..6.
export const STORY: Chapter[] = [
  { id: "hero", shot: { target: at(73.0, 41.0), pos: off(at(73.0, 41.0), 0.5, 7.9, 8.6) }, layers: { rivers: 0.35, labels: 0.5, contour: 0.5, snow: 0.35 } },
  { id: "source", shot: { target: at(78.6, 41.95, 0.12), pos: off(at(78.6, 41.95), -1.4, 1.45, 2.2) }, layers: { snow: 1, glacier: 1, melt: 1, rivers: 0.45, contour: 1, labels: 0.7 } },
  { id: "river", shot: { target: at(75.2, 41.45), pos: off(at(75.2, 41.45), 2.3, 1.9, 1.9) }, layers: { snow: 0.6, glacier: 0.6, melt: 0.5, rivers: 1, naryn: 1, labels: 1, contour: 0.7 } },
  { id: "reservoir", shot: { target: at(72.85, 41.75), pos: off(at(72.85, 41.75), 0.65, 1.05, 1.15) }, layers: { snow: 0.3, rivers: 0.8, naryn: 1, toktogul: 1, labels: 1, contour: 0.7 } },
  { id: "agriculture", shot: { target: at(72.4, 40.85), pos: off(at(72.4, 40.85), 0.9, 1.6, 2.0) }, layers: { rivers: 0.7, naryn: 0.8, toktogul: 0.5, cropland: 1, labels: 1, contour: 0.5 } },
  { id: "electricity", shot: { target: at(73.6, 41.6), pos: off(at(73.6, 41.6), 0.4, 3.2, 3.0) }, layers: { rivers: 0.5, naryn: 0.8, toktogul: 0.6, plants: 1, flows: 1, labels: 1, contour: 0.45 } },
  { id: "outlook", shot: { target: at(74.75, 41.3), pos: off(at(74.75, 41.3), 0, 7.4, 4.2) }, layers: { rivers: 0.6, naryn: 0.7, toktogul: 0.6, plants: 0.6, regions: 1, labels: 0.8, contour: 0.45, snow: 0.35 } },
];

/** Camera presets for the interactive map (overview, analytics, pages). */
export const PRESETS: Record<string, Shot> = {
  national: { target: at(74.75, 41.25), pos: off(at(74.75, 41.25), 0, 6.4, 4.8) },
  overview: { target: at(74.75, 41.2), pos: off(at(74.75, 41.2), 0, 7.6, 5.2) },
  inset: { target: at(74.75, 41.25), pos: off(at(74.75, 41.25), 0, 8.6, 5.4) },
  water: { target: at(73.9, 41.55), pos: off(at(73.9, 41.55), 1.4, 3.0, 2.8) },
  electricity: { target: at(74.3, 41.4), pos: off(at(74.3, 41.4), 0, 4.9, 3.6) },
  toktogul: STORY[3].shot,
  naryn: STORY[2].shot,
  source: STORY[1].shot,
  fergana: STORY[4].shot,
};

export const PRESET_LAYERS: Record<string, Partial<Layers>> = {
  water: { naryn: 1, toktogul: 1, rivers: 1, snow: 0.5, glacier: 0.8 },
  electricity: { plants: 1, flows: 0.7, regions: 1, naryn: 0.6 },
};
