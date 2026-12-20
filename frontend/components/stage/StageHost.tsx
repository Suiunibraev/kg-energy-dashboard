"use client";

import dynamic from "next/dynamic";
import { useEffect, useRef, useState } from "react";
import { useApi } from "@/lib/api";
import { stage, useApp } from "@/lib/store";
import type { Geography } from "@/lib/types";
import { GeoSvg } from "./GeoSvg";
import { useActiveSlot } from "./slots";

const Scene = dynamic(() => import("@/scene/Scene"), { ssr: false });

function hasWebGL() {
  try {
    const c = document.createElement("canvas");
    return !!(c.getContext("webgl2") || c.getContext("webgl"));
  } catch {
    return false;
  }
}

/** How long the scene outlives its last slot: the 500 ms fade, plus room for a slot that is replaced a moment later. */
const LINGER_MS = 600;

const easeInOut = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);

/** 2D fallback map. It alone needs the plant list here; the 3D scene fetches its own data. */
function Fallback2d({ noWebgl }: { noWebgl: boolean }) {
  const geography = useApi<Geography>("/geography");
  return (
    <div className="grid-bg h-full w-full">
      <GeoSvg plants={geography.data?.plants} className="h-full w-full" />
      {noWebgl && <p className="t-label absolute bottom-3 left-3">2D map · WebGL unavailable</p>}
    </div>
  );
}

/**
 * The persistent map. One fixed layer that physically moves to whichever <StageSlot> is
 * active: full screen in the story, a grid cell in Overview, an inset in Analytics.
 *
 * A page without a slot (My Land, Methodology) gets none of it: no scene, no WebGL context, no three.js
 * download, no data request and no animation-frame loop. The scene is created when the first slot appears
 * and removed LINGER_MS after the last one goes (KNOWN_ISSUES T-05).
 */
export function StageHost() {
  const slot = useActiveSlot();
  const quality = useApp((s) => s.quality);
  const reduced = useApp((s) => s.reducedMotion);
  const box = useRef<HTMLDivElement>(null);
  const [webgl, setWebgl] = useState<boolean | null>(null);
  const [visible, setVisible] = useState(false);
  const [lingering, setLingering] = useState(false);
  const anim = useRef<{ from: DOMRect | null; start: number; id: string | null }>({ from: null, start: 0, id: null });
  const wanted = !!slot || lingering;

  // While a slot is active the scene must outlive it briefly; set during render so no frame is missed.
  if (slot && !lingering) setLingering(true);

  useEffect(() => {
    if (slot || !lingering) return;
    const timer = setTimeout(() => setLingering(false), LINGER_MS);
    return () => clearTimeout(timer);
  }, [slot, lingering]);

  // WebGL support is only knowable in the browser; checked once, when a page first asks for the map.
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (wanted && webgl === null) setWebgl(hasWebGL());
  }, [wanted, webgl]);

  useEffect(() => {
    if (!slot) return;
    const onMove = (e: PointerEvent) => {
      stage.pointer.x = (e.clientX / window.innerWidth) * 2 - 1;
      stage.pointer.y = (e.clientY / window.innerHeight) * 2 - 1;
    };
    window.addEventListener("pointermove", onMove, { passive: true });
    return () => window.removeEventListener("pointermove", onMove);
  }, [slot]);

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const a = anim.current;
    if (!slot) {
      /* Nothing to follow: fade out and stop after one frame. A route change can commit the old page's removal
         before the new page's slot; acting at once would cut the flight between the two slots and dip the
         opacity, so, as the per-frame loop did before, only a slot gap that lasts into the next frame counts.
         One frame is requested, then none until a slot appears again. */
      const raf = requestAnimationFrame(() => {
        el.style.opacity = "0";
        a.id = null;
        setVisible(false);
      });
      return () => cancelAnimationFrame(raf);
    }
    let raf = 0;
    // Starts unknown so the first frame always reports, whatever an earlier slot left in the state.
    let lastVisible: boolean | null = null;
    const tick = (now: number) => {
      if (a.id !== slot.id) {
        a.from = a.id ? el.getBoundingClientRect() : null;
        a.start = now;
        a.id = slot.id;
      }
      const live = slot.el.getBoundingClientRect();
      const dur = reduced || !a.from ? 0 : 950;
      const k = dur ? easeInOut(Math.min(1, (now - a.start) / dur)) : 1;
      const f = a.from ?? live;
      const x = f.left + (live.left - f.left) * k;
      const y = f.top + (live.top - f.top) * k;
      const w = f.width + (live.width - f.width) * k;
      const h = f.height + (live.height - f.height) * k;
      el.style.transform = `translate3d(${x}px, ${y}px, 0)`;
      el.style.width = `${Math.max(1, w)}px`;
      el.style.height = `${Math.max(1, h)}px`;
      el.style.opacity = "1";
      const vis = y < window.innerHeight && y + h > 0 && w > 2;
      if (vis !== lastVisible) {
        lastVisible = vis;
        setVisible(vis);
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [slot, reduced]);

  useEffect(() => {
    stage.storyActive = !!slot?.story;
  }, [slot]);

  const use2d = webgl === false || quality === "2d";
  const interactive = !!slot?.interactive;

  return (
    <div
      ref={box}
      data-stage-host
      className="fixed left-0 top-0 z-[1] transition-opacity duration-500"
      style={{ width: "100vw", height: "100vh", pointerEvents: interactive ? "auto" : "none", opacity: 0 }}
      aria-hidden={!slot}
    >
      {!wanted || webgl === null ? null : use2d ? (
        <Fallback2d noWebgl={webgl === false} />
      ) : (
        <Scene interactive={interactive && !slot?.story} preset={slot?.preset ?? "national"} active={visible && !!slot} />
      )}
    </div>
  );
}
