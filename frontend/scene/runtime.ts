import type { RefObject } from "react";
import { ZERO, type Layers } from "./presets";

/** Mutable per-frame scene state shared by all scene components. */
export const runtime = {
  layers: { ...ZERO } as Layers,
  time: 0,
  reduced: false,
};

/**
 * The element that holds the scene's HTML labels. Without it, drei's <Html> picks its parent from the canvas
 * events state, which changes once the canvas connects: a label mounted before that moment is attached to one
 * parent and later removed from another, and React throws "removeChild … not a child of this node" when the
 * scene unmounts (KNOWN_ISSUES T-05). One scene exists at a time, so one shared ref is enough.
 */
export const labelLayer: RefObject<HTMLDivElement | null> = { current: null };
