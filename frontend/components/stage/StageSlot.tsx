"use client";

import { useEffect, useId, useRef } from "react";
import { slots } from "./slots";

/** Marks where the persistent map should sit. The map flies here when this mounts. */
export function StageSlot({ preset, interactive = true, story = false, className = "", children }: { preset: string; interactive?: boolean; story?: boolean; className?: string; children?: React.ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const id = useId();
  useEffect(() => {
    if (!ref.current) return;
    slots.push({ id, el: ref.current, preset, interactive, story });
    return () => slots.remove(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);
  useEffect(() => {
    slots.update(id, { preset, interactive, story });
  }, [id, preset, interactive, story]);
  return (
    <div ref={ref} data-stage-slot className={`pointer-events-none relative ${className}`} style={{ background: "transparent" }}>
      {children}
    </div>
  );
}
