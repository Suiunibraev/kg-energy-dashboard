import { ZERO, type Layers } from "./presets";

/** Mutable per-frame scene state shared by all scene components. */
export const runtime = {
  layers: { ...ZERO } as Layers,
  time: 0,
  reduced: false,
};
