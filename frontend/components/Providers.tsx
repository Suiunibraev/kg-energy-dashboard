"use client";

import { useEffect } from "react";
import { SettingsPanel, StatusPanel } from "@/components/nav/Panels";
import { SiteNav } from "@/components/nav/SiteNav";
import { StageHost } from "@/components/stage/StageHost";
import { hydratePrefs } from "@/lib/store";

export function Providers({ children }: { children: React.ReactNode }) {
  useEffect(() => hydratePrefs(), []);
  return (
    <>
      <StageHost />
      <SiteNav />
      <StatusPanel />
      <SettingsPanel />
      <main id="main" className="relative z-[2]">
        {children}
      </main>
      <div className="grain" aria-hidden />
    </>
  );
}
