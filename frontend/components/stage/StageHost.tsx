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

const easeInOut = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);

/**
 * The persistent map. One fixed layer that physically moves to whichever <StageSlot> is
 * active: full screen in the story, a grid cell in Overview, an inset in Analytics.
 */
export function StageHost() {
  const slot = useActiveSlot();
  const quality = useApp((s) => s.quality);
  const reduced = useApp((s) => s.reducedMotion);
  const box = useRef<HTMLDivElement>(null);
  const [webgl, setWebgl] = useState<boolean | null>(null);
  const [visible, setVisible] = useState(true);
  const geography = useApi<Geography>("/geography");
  const anim = useRef<{ from: DOMRect | null; start: number; id: string | null }>({ from: null, start: 0, id: null });

  // WebGL support is only knowable in the browser; checked once after hydration.
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => setWebgl(hasWebGL()), []);

  useEffect(() => {
    const onMove = (e: PointerEvent) => {
      stage.pointer.x = (e.clientX / window.innerWidth) * 2 - 1;
      stage.pointer.y = (e.clientY / window.innerHeight) * 2 - 1;
    };
    window.addEventListener("pointermove", onMove, { passive: true });
    return () => window.removeEventListener("pointermove", onMove);
  }, []);

  useEffect(() => {
    let raf = 0;
    let lastVisible = true;
    const tick = (now: number) => {
      const el = box.current;
      if (el) {
        const a = anim.current;
        if (slot && a.id !== slot.id) {
          a.from = a.id ? el.getBoundingClientRect() : null;
          a.start = now;
          a.id = slot.id;
        }
        if (slot) {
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
        } else {
          el.style.opacity = "0";
          a.id = null;
          if (lastVisible) {
            lastVisible = false;
            setVisible(false);
          }
        }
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
      className="fixed left-0 top-0 z-[1] transition-opacity duration-500"
      style={{ width: "100vw", height: "100vh", pointerEvents: interactive ? "auto" : "none", opacity: 0 }}
      aria-hidden={!slot}
    >
      {webgl === null ? null : use2d ? (
        <div className="grid-bg h-full w-full">
          <GeoSvg plants={geography.data?.plants} className="h-full w-full" />
          {webgl === false && <p className="t-label absolute bottom-3 left-3">2D map · WebGL unavailable</p>}
        </div>
      ) : (
        <Scene interactive={interactive && !slot?.story} preset={slot?.preset ?? "national"} active={visible && !!slot} />
      )}
    </div>
  );
}
