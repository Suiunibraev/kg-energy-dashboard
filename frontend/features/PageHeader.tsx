"use client";

import { motion } from "motion/react";
import { Label } from "@/components/ui";

export function PageHeader({ kicker, title, lead, children }: { kicker: string; title: string; lead?: React.ReactNode; children?: React.ReactNode }) {
  return (
    <header className="mx-auto max-w-[1680px] px-4 pt-[calc(var(--nav-h)+36px)] md:px-6">
      <motion.div initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.7, ease: [0.16, 1, 0.3, 1] }}>
        <Label className="flex items-center gap-3"><span className="h-px w-6 bg-water" />{kicker}</Label>
        <h1 className="t-title mt-4 text-[40px] md:text-[64px]">{title}</h1>
        {lead && <p className="t-body mt-4 max-w-[680px] text-[15.5px]">{lead}</p>}
      </motion.div>
      {children}
    </header>
  );
}

export function Section({ id, n, title, children, className = "" }: { id: string; n: string; title: string; children: React.ReactNode; className?: string }) {
  return (
    <section id={id} className={`mx-auto max-w-[1680px] scroll-mt-[calc(var(--nav-h)+16px)] px-4 py-8 md:px-6 ${className}`}>
      <div className="mb-4 flex items-center gap-3">
        <span className="t-num text-[11px] text-water">{n}</span>
        <span className="h-px w-8 bg-line-strong" />
        <Label as="h2">{title}</Label>
      </div>
      {children}
    </section>
  );
}
