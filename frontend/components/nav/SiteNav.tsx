"use client";

import { Download, Settings2 } from "lucide-react";
import { motion } from "motion/react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useApi } from "@/lib/api";
import { BRAND } from "@/lib/brand";
import { store, useApp, type Mode } from "@/lib/store";
import type { Status } from "@/lib/types";
import { Logo } from "./Logo";

const ITEMS = [
  { id: "explore", label: "Explore", href: "/", mode: "explore" as Mode },
  { id: "overview", label: "Overview", href: "/?view=overview", mode: "overview" as Mode },
  { id: "my-land", label: "My Land", href: "/my-land" },
  { id: "water", label: "Water & Agriculture", href: "/water" },
  { id: "electricity", label: "Electricity", href: "/electricity" },
  { id: "methodology", label: "Methodology", href: "/methodology" },
];

export function SiteNav() {
  const pathname = usePathname();
  const router = useRouter();
  const mode = useApp((s) => s.mode);
  const status = useApi<Status>("/status");
  const [scrolled, setScrolled] = useState(false);
  const [menu, setMenu] = useState(false);

  useEffect(() => {
    const on = () => setScrolled(window.scrollY > window.innerHeight * 0.6);
    on();
    window.addEventListener("scroll", on, { passive: true });
    return () => window.removeEventListener("scroll", on);
  }, []);

  const active = pathname === "/" ? (mode === "explore" ? "explore" : "overview") : pathname.replace("/", "");
  const transparent = pathname === "/" && mode === "explore" && !scrolled;

  const go = (item: (typeof ITEMS)[number]) => (e: React.MouseEvent) => {
    setMenu(false);
    if (item.mode && pathname === "/") {
      e.preventDefault();
      window.dispatchEvent(new CustomEvent("kg:mode", { detail: item.mode }));
    } else if (item.mode) {
      e.preventDefault();
      store.set({ mode: item.mode });
      router.push(item.href);
    }
  };

  const s = status.data;
  const anyIssue = s?.sources.some((x) => x.state === "fallback" || x.state === "error");
  return (
    <header
      className={`fixed inset-x-0 top-0 z-50 h-[var(--nav-h)] transition-[background-color,border-color,backdrop-filter] duration-500 ${
        transparent ? "border-b border-transparent bg-transparent" : "border-b border-line bg-ink/85 backdrop-blur-md"
      }`}
    >
      <div className="mx-auto flex h-full max-w-[1680px] items-center gap-6 px-4 md:px-6">
        <Link href="/" onClick={go(ITEMS[0])} className="group flex items-center gap-2.5" aria-label={BRAND.homeLabel}>
          <Logo className="h-6 w-6 text-fg" />
          <span className="hidden leading-none sm:block">
            <span className="block text-[12.5px] font-medium tracking-[0.18em]">{BRAND.country}</span>{" "}
            <span className="block text-[10.5px] tracking-[0.02em] text-muted">{BRAND.descriptor} · {BRAND.byline}</span>
          </span>
        </Link>

        <nav className="ml-4 hidden items-center lg:flex" aria-label="Main">
          {ITEMS.map((item) => (
            <Link key={item.id} href={item.href} onClick={go(item)} className={`relative px-3 py-2 text-[13px] transition-colors duration-200 ${active === item.id ? "text-fg" : "text-muted hover:text-fg"}`} aria-current={active === item.id ? "page" : undefined}>
              {item.label}
              {active === item.id && <motion.span layoutId="nav-active" className="absolute inset-x-3 -bottom-[13px] h-px bg-fg" transition={{ type: "spring", stiffness: 420, damping: 38 }} />}
            </Link>
          ))}
        </nav>

        <div className="ml-auto flex items-center gap-1">
          <button type="button" onClick={() => store.set((st) => ({ statusOpen: !st.statusOpen, settingsOpen: false }))} className="flex h-8 items-center gap-2 px-2.5 text-[12px] text-muted transition-colors hover:text-fg" aria-label={`${status.error ? "API offline" : s ? (anyIssue ? "Partial data" : "All sources") : "Connecting"}: data availability`}>
            <span className={`h-1.5 w-1.5 ${status.error ? "bg-crit" : anyIssue ? "bg-warn" : s ? "bg-hydro" : "bg-faint"} pulse-dot`} />
            <span className="hidden font-mono text-[10.5px] uppercase tracking-[0.14em] md:inline">{status.error ? "API offline" : s ? (anyIssue ? "Partial data" : "All sources") : "Connecting"}</span>
          </button>
          <Link href="/methodology#downloads" className="hidden h-8 w-8 items-center justify-center text-muted hover:text-fg sm:flex" aria-label="Downloads" title="Downloads">
            <Download size={15} />
          </Link>
          <button type="button" onClick={() => store.set((st) => ({ settingsOpen: !st.settingsOpen, statusOpen: false }))} className="flex h-8 w-8 items-center justify-center text-muted hover:text-fg" aria-label="Settings" title="Settings">
            <Settings2 size={15} />
          </button>
          <button type="button" className="ml-1 flex h-8 items-center px-2 text-[12px] text-muted lg:hidden" onClick={() => setMenu((m) => !m)} aria-expanded={menu} aria-label="Menu">
            {menu ? "Close" : "Menu"}
          </button>
        </div>
      </div>
      {menu && (
        <nav className="border-b border-line bg-ink/95 px-4 pb-4 backdrop-blur-md lg:hidden" aria-label="Main mobile">
          {ITEMS.map((item) => (
            <Link key={item.id} href={item.href} onClick={go(item)} className={`block border-b border-line py-3 text-[15px] ${active === item.id ? "text-fg" : "text-muted"}`} aria-current={active === item.id ? "page" : undefined}>
              {item.label}
            </Link>
          ))}
        </nav>
      )}
    </header>
  );
}
