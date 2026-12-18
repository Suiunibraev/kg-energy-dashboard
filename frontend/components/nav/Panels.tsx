"use client";

import { AnimatePresence, motion } from "motion/react";
import { X } from "lucide-react";
import { useApi } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import { store, useApp, type Quality } from "@/lib/store";
import type { Status } from "@/lib/types";
import { Label, Segmented } from "@/components/ui";

const STATE: Record<string, { text: string; cls: string }> = {
  live: { text: "Live", cls: "text-hydro" },
  fallback: { text: "Backup copy", cls: "text-warn" },
  packaged: { text: "Packaged file", cls: "text-muted" },
  error: { text: "Error", cls: "text-crit" },
};

function Sheet({ open, onClose, title, children }: { open: boolean; onClose: () => void; title: string; children: React.ReactNode }) {
  return (
    <AnimatePresence>
      {open && (
        <motion.aside
          initial={{ opacity: 0, y: -8 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -8 }}
          transition={{ duration: 0.25, ease: [0.16, 1, 0.3, 1] }}
          className="panel ticks fixed right-3 top-[calc(var(--nav-h)+8px)] z-50 w-[min(420px,calc(100vw-24px))] bg-surface/95 backdrop-blur-md"
          role="dialog"
          aria-label={title}
        >
          <div className="flex items-center justify-between border-b border-line px-4 py-3">
            <Label>{title}</Label>
            <button type="button" onClick={onClose} className="text-muted hover:text-fg" aria-label="Close">
              <X size={14} />
            </button>
          </div>
          <div className="scroll-y max-h-[70vh] px-4 py-3">{children}</div>
        </motion.aside>
      )}
    </AnimatePresence>
  );
}

export function StatusPanel() {
  const open = useApp((s) => s.statusOpen);
  const status = useApi<Status>("/status");
  const s = status.data;
  return (
    <Sheet open={open} onClose={() => store.set({ statusOpen: false })} title="Data availability">
      {status.error && <p className="mb-3 text-[13px] text-crit">The analysis API is not reachable ({status.error.message}). The 3D map still works; charts will appear when it is back.</p>}
      {s && (
        <>
          <p className="mb-3 text-[12.5px] leading-relaxed text-muted">
            Sources are checked when the server cache refreshes. A live connection does not make the data real-time: each source has its own reporting period, shown below.
          </p>
          <ul className="divide-y divide-line">
            {s.sources.map((x) => (
              <li key={x.name} className="py-2.5">
                <div className="flex items-baseline justify-between gap-3">
                  <span className="text-[13px]">{x.name}</span>
                  <span className={`font-mono text-[10.5px] uppercase tracking-[0.12em] ${STATE[x.state]?.cls ?? "text-muted"}`}>{STATE[x.state]?.text ?? x.state}</span>
                </div>
                <p className="mt-0.5 line-clamp-2 text-[11.5px] text-faint" title={x.detail}>{x.detail}</p>
              </li>
            ))}
          </ul>
          <div className="mt-3 border-t border-line pt-3">
            <Label className="mb-2">Reporting periods</Label>
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-[12px]">
              {Object.entries(s.periods).map(([k, v]) => (
                <div key={k} className="contents">
                  <dt className="font-mono text-faint">{k.replace("_", " ")}</dt>
                  <dd className="text-muted">{v}</dd>
                </div>
              ))}
            </dl>
            <p className="mt-3 font-mono text-[10.5px] text-faint">
              Cache: electricity refreshed {timeAgo(s.national_loaded_at)}, river flow {timeAgo(s.water_loaded_at)} · API {s.api_version}
            </p>
          </div>
        </>
      )}
      {!s && !status.error && <div className="skeleton h-40" />}
    </Sheet>
  );
}

export function SettingsPanel() {
  const open = useApp((s) => s.settingsOpen);
  const quality = useApp((s) => s.quality);
  const reduced = useApp((s) => s.reducedMotion);
  return (
    <Sheet open={open} onClose={() => store.set({ settingsOpen: false })} title="Settings">
      <div className="space-y-5 py-1">
        <div>
          <Label className="mb-2">Map rendering</Label>
          <Segmented<Quality>
            label="Map rendering"
            value={quality}
            onChange={(q) => store.set({ quality: q })}
            options={[
              { value: "auto", label: "Auto" },
              { value: "high", label: "High" },
              { value: "low", label: "Low" },
              { value: "2d", label: "2D map" },
            ]}
          />
          <p className="mt-2 text-[12px] text-faint">Auto lowers resolution if frames drop. 2D uses a flat map with the same data and no WebGL.</p>
        </div>
        <div>
          <Label className="mb-2">Motion</Label>
          <Segmented<"full" | "reduced">
            label="Motion"
            value={reduced ? "reduced" : "full"}
            onChange={(v) => store.set({ reducedMotion: v === "reduced" })}
            options={[
              { value: "full", label: "Full" },
              { value: "reduced", label: "Reduced" },
            ]}
          />
          <p className="mt-2 text-[12px] text-faint">Defaults to your system setting. Reduced turns off camera easing, flowing rivers and number animation.</p>
        </div>
      </div>
    </Sheet>
  );
}
