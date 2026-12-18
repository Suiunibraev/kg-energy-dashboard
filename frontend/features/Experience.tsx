"use client";

import gsap from "gsap";
import { Flip } from "gsap/Flip";
import { BarChart3, LayoutGrid, Mountain } from "lucide-react";
import { motion } from "motion/react";
import { useCallback, useEffect, useLayoutEffect, useRef } from "react";
import { Analytics } from "@/features/analytics/Analytics";
import { Story } from "@/features/explore/Story";
import { Overview } from "@/features/overview/Overview";
import { store, useApp, type AnalysisId, type Mode } from "@/lib/store";

gsap.registerPlugin(Flip);

const MODES: { id: Mode; label: string; icon: typeof Mountain }[] = [
  { id: "explore", label: "Explore", icon: Mountain },
  { id: "overview", label: "Overview", icon: LayoutGrid },
  { id: "analytics", label: "Analytics", icon: BarChart3 },
];

function visibleFlipTargets() {
  const vh = window.innerHeight;
  return Array.from(document.querySelectorAll<HTMLElement>("[data-flip-id]")).filter((el) => {
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.bottom > 0 && r.top < vh;
  });
}

/**
 * Explore, Overview and Analytics are one interface. Switching captures every element that
 * carries a data-flip-id, re-renders the new layout, and lets GSAP Flip move each element from
 * where it was to where it now belongs (metrics, titles, chart cards). The map moves with them.
 */
export function Experience({ initial }: { initial?: Mode }) {
  const mode = useApp((s) => s.mode);
  const reduced = useApp((s) => s.reducedMotion);
  const flipState = useRef<Flip.FlipState | null>(null);
  const root = useRef<HTMLDivElement>(null);

  const switchTo = useCallback(
    (next: Mode, analysisId?: AnalysisId) => {
      const cur = store.get().mode;
      if (next === cur && !analysisId) return;
      flipState.current = Flip.getState(visibleFlipTargets(), { props: "opacity" });
      store.set({ mode: next, ...(analysisId ? { analysis: analysisId } : {}), selection: null, focus: null });
      const url = next === "explore" ? "/" : `/?view=${next}`;
      window.history.replaceState(null, "", url);
    },
    [],
  );

  // initial mode from URL or prop (direct dashboard entry for returning users)
  useEffect(() => {
    const v = new URLSearchParams(window.location.search).get("view") as Mode | null;
    const m = v && ["explore", "overview", "analytics"].includes(v) ? v : initial ?? "explore";
    store.set({ mode: m });
    const onMode = (e: Event) => switchTo((e as CustomEvent<Mode>).detail);
    window.addEventListener("kg:mode", onMode);
    return () => window.removeEventListener("kg:mode", onMode);
  }, [initial, switchTo]);

  useLayoutEffect(() => {
    const state = flipState.current;
    if (!state) return;
    flipState.current = null;
    if (mode !== "explore") window.scrollTo(0, 0);
    const targets = Array.from(document.querySelectorAll<HTMLElement>("[data-flip-id]"));
    Flip.from(state, {
      targets,
      duration: reduced ? 0 : 0.95,
      ease: "power3.inOut",
      absolute: true,
      nested: true,
      prune: true,
      zIndex: 30,
      onEnter: (els) => gsap.fromTo(els, { autoAlpha: 0, y: 18 }, { autoAlpha: 1, y: 0, duration: reduced ? 0 : 0.6, delay: reduced ? 0 : 0.35, stagger: 0.035, ease: "expo.out" }),
      onLeave: (els) => gsap.to(els, { autoAlpha: 0, duration: reduced ? 0 : 0.3 }),
    });
    // non-flip content: progressive reveal
    if (!reduced && root.current) {
      gsap.fromTo(root.current.querySelectorAll("[data-stagger]"), { autoAlpha: 0, y: 12 }, { autoAlpha: 1, y: 0, stagger: 0.04, duration: 0.5, delay: 0.4 });
    }
  }, [mode, reduced]);

  return (
    <div ref={root}>
      {mode === "explore" && <Story onOpenDashboard={() => switchTo("overview")} />}
      {mode === "overview" && <Overview onOpen={(id) => switchTo("analytics", id)} />}
      {mode === "analytics" && <Analytics />}
      <ViewSwitcher mode={mode} onChange={(m) => switchTo(m)} />
    </div>
  );
}

function ViewSwitcher({ mode, onChange }: { mode: Mode; onChange: (m: Mode) => void }) {
  return (
    <div className="fixed bottom-5 left-1/2 z-40 -translate-x-1/2">
      <div className="flex items-center border border-line-strong bg-ink/80 p-1 backdrop-blur-md" role="tablist" aria-label="View">
        {MODES.map((m) => {
          const Icon = m.icon;
          const on = mode === m.id;
          return (
            <button
              key={m.id}
              type="button"
              role="tab"
              aria-selected={on}
              onClick={() => onChange(m.id)}
              className={`relative flex h-9 items-center gap-2 px-3.5 text-[12.5px] transition-colors duration-200 ${on ? "text-ink" : "text-muted hover:text-fg"}`}
            >
              {on && <motion.span layoutId="view-pill" className="absolute inset-0 bg-fg" transition={{ type: "spring", stiffness: 500, damping: 40 }} />}
              <Icon size={13} className="relative" />
              <span className="relative">{m.label}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
