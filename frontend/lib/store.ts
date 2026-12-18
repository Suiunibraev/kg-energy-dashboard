"use client";

import { useSyncExternalStore } from "react";
import type { Scenario } from "./types";

export type Mode = "explore" | "overview" | "analytics";
export type Quality = "auto" | "high" | "low" | "2d";
export type LayerId = "terrain" | "rivers" | "reservoirs" | "glaciers" | "cropland" | "plants" | "regions" | "labels";
export type AnalysisId = "flow" | "seasons" | "heatmap" | "reservoir" | "carryover" | "balance" | "mix" | "trade" | "forecast" | "risk" | "regions";

export type Selection =
  | { kind: "toktogul" }
  | { kind: "gauge" }
  | { kind: "plant"; id: string }
  | { kind: "region"; name: string }
  | { kind: "point"; lon: number; lat: number; elevation: number }
  | null;

export interface AppState {
  mode: Mode;
  scenario: Scenario;
  horizon: number;
  yearRange: [number, number] | null; // shared date range across analyses
  analysis: AnalysisId;
  selection: Selection;
  focus: { lon: number; lat: number; distance?: number } | null;
  layers: Record<LayerId, boolean>;
  quality: Quality;
  reducedMotion: boolean;
  statusOpen: boolean;
  settingsOpen: boolean;
}

const initial: AppState = {
  mode: "explore",
  scenario: "Normal year",
  horizon: 18,
  yearRange: null,
  analysis: "flow",
  selection: null,
  focus: null,
  layers: { terrain: true, rivers: true, reservoirs: true, glaciers: true, cropland: false, plants: true, regions: false, labels: true },
  quality: "auto",
  reducedMotion: false,
  statusOpen: false,
  settingsOpen: false,
};

let state = initial;
const listeners = new Set<() => void>();

export const store = {
  get: () => state,
  set(patch: Partial<AppState> | ((s: AppState) => Partial<AppState>)) {
    const p = typeof patch === "function" ? patch(state) : patch;
    state = { ...state, ...p };
    if (typeof window !== "undefined" && ("quality" in p || "reducedMotion" in p)) {
      try { localStorage.setItem("kg.prefs", JSON.stringify({ quality: state.quality, reducedMotion: state.reducedMotion })); } catch {}
    }
    listeners.forEach((l) => l());
  },
  subscribe(l: () => void) {
    listeners.add(l);
    return () => listeners.delete(l);
  },
};

export function hydratePrefs() {
  try {
    const raw = localStorage.getItem("kg.prefs");
    const prefs = raw ? JSON.parse(raw) : {};
    const sysReduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    store.set({ quality: prefs.quality ?? "auto", reducedMotion: prefs.reducedMotion ?? sysReduced });
  } catch {}
}

export function useApp<T>(selector: (s: AppState) => T): T {
  return useSyncExternalStore(store.subscribe, () => selector(state), () => selector(initial));
}

/** Per-frame values the WebGL scene reads without React re-renders. */
export const stage = {
  storyProgress: 0, // 0..6 continuous through the chapters
  pointer: { x: 0, y: 0 },
  preset: "hero" as string, // camera preset when not in story mode
  storyActive: true,
  hover: null as null | { lon: number; lat: number; elevation: number },
  hoverListeners: new Set<() => void>(),
};
