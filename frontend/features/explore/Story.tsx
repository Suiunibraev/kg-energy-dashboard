"use client";

import { useGSAP } from "@gsap/react";
import gsap from "gsap";
import { ArrowDown, ArrowRight } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { StageSlot } from "@/components/stage/StageSlot";
import { KindBadge, Label, Num } from "@/components/ui";
import { useBalance, useFlow, useGeography, useOverview, useReservoirs, useRisk, useSeasons } from "@/features/data";
import { MetricItem } from "@/features/MetricItem";
import { BRAND } from "@/lib/brand";
import { fmt, MONTH_NAMES, monthLabel, scoreTone, signed } from "@/lib/format";
import { loadGeo, type GeoMeta } from "@/lib/geo";
import { stage, useApp } from "@/lib/store";
import { EChart } from "@/visualizations/EChart";
import { chapterProgress } from "./chapterProgress";
import { balanceOption, climatologyOption, flowOption, reservoirOption, seasonsOption } from "@/visualizations/options";

/**
 * Scroll-tied reveal of the chapter texts. Each text has a paused timeline (fade in over the first 22 %, hold, fade
 * out over the last 22 %) whose progress follows the chapter's position: 0 when the chapter's top reaches 85 % of
 * the viewport height, 1 when its bottom reaches 15 %, eased towards that value over 0.6 s ("expo"). GSAP
 * ScrollTrigger did this here with `start: "top 85%", end: "bottom 15%", scrub: 0.6`: same positions, duration and
 * ease (gsap 3.15 ScrollTrigger.js creates its scrub tween with ease "expo"), but it retargets one tween with
 * resetTo where this starts a new one per scroll frame, so the motion during a scroll can differ slightly. ScrollTrigger was dropped
 * because, once enabled, it keeps a frame loop and a 250 ms timer running on every later page (KNOWN_ISSUES
 * T-07), and disabling and re-enabling it per visit left global listeners behind each time (fresh-thread review
 * of b89dee2, L1). Here work is scheduled only on scroll or resize, and every listener and tween is removed when
 * the story closes. The progress formula is in chapterProgress.ts, with hand-worked tests.
 */
function useChapterReveals(root: React.RefObject<HTMLDivElement | null>, reduced: boolean) {
  const timelines = useRef<{ el: HTMLElement; sec: HTMLElement; tl: gsap.core.Timeline }[]>([]);
  useGSAP(
    () => {
      timelines.current = [];
      if (reduced) return;
      gsap.utils.toArray<HTMLElement>("[data-chapter] [data-reveal]").forEach((el) => {
        const sec = el.closest("[data-chapter]") as HTMLElement;
        const tl = gsap
          .timeline({ paused: true })
          .fromTo(el, { autoAlpha: 0, y: 48 }, { autoAlpha: 1, y: 0, ease: "power2.out", duration: 0.22 })
          .to(el, { autoAlpha: 1, duration: 0.56 })
          .to(el, { autoAlpha: 0, y: -36, ease: "power2.in", duration: 0.22 });
        timelines.current.push({ el, sec, tl });
      });
      const vh = window.innerHeight;
      for (const { sec, tl } of timelines.current) {
        const r = sec.getBoundingClientRect();
        tl.progress(chapterProgress(r.top, r.bottom, vh));
      }
      // The progress tweens are made outside this context, so the revert below does not reach them.
      return () => { for (const { tl } of timelines.current) gsap.killTweensOf(tl); };
    },
    // revertOnUpdate: the motion preference is read after the story mounts. Without a revert, the timelines built
    // for full motion kept their hidden start state when `reduced` became true, and no chapter text was shown.
    { scope: root, dependencies: [reduced], revertOnUpdate: true },
  );
  useEffect(() => {
    let raf = 0;
    const update = () => {
      raf = 0;
      const vh = window.innerHeight;
      for (const { sec, tl } of timelines.current) {
        const r = sec.getBoundingClientRect();
        gsap.to(tl, { progress: chapterProgress(r.top, r.bottom, vh), duration: 0.6, ease: "expo", overwrite: true });
      }
    };
    const onScroll = () => { if (!raf) raf = requestAnimationFrame(update); };
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll);
    onScroll(); // a scroll between the timelines' creation and this effect would otherwise be missed
    return () => {
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onScroll);
      cancelAnimationFrame(raf);
      for (const { tl } of timelines.current) gsap.killTweensOf(tl);
    };
  }, []);
}

function useGeoMeta() {
  const [m, setM] = useState<GeoMeta | null>(null);
  useEffect(() => { loadGeo().then((g) => setM(g.meta)); }, []);
  return m;
}

/** Map scroll position to story progress 0..6 between section centres. Direct, reversible, no hijacking. */
function useStoryProgress(root: React.RefObject<HTMLDivElement | null>) {
  useEffect(() => {
    let raf = 0;
    const update = () => {
      raf = 0;
      const el = root.current;
      if (!el) return;
      const secs = Array.from(el.querySelectorAll<HTMLElement>("[data-chapter]"));
      const mid = window.innerHeight / 2;
      const centers = secs.map((s) => {
        const r = s.getBoundingClientRect();
        return r.top + r.height / 2 - mid;
      });
      let p = 0;
      if (centers[0] >= 0) p = 0;
      else if (centers[centers.length - 1] <= 0) p = centers.length - 1;
      else
        for (let i = 0; i < centers.length - 1; i++)
          if (centers[i] <= 0 && centers[i + 1] > 0) {
            p = i + -centers[i] / (centers[i + 1] - centers[i]);
            break;
          }
      stage.storyProgress = p;
      el.style.setProperty("--story", String(p));
    };
    const onScroll = () => { if (!raf) raf = requestAnimationFrame(update); };
    update();
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll);
    return () => {
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onScroll);
      cancelAnimationFrame(raf);
    };
  }, [root]);
}

function Chapter({ n, kicker, title, children, data, note, side = "left" }: { n: number; kicker: string; title: string; children: React.ReactNode; data?: React.ReactNode; note: React.ReactNode; side?: "left" | "right" }) {
  return (
    <section data-chapter={n} className="relative h-[190vh]" aria-labelledby={`ch-${n}`}>
      <div className="sticky top-[var(--nav-h)] flex h-[calc(100svh-var(--nav-h))] items-end px-4 pb-6 md:items-center md:px-10 md:pb-0">
        <div className={`grid w-full gap-6 md:grid-cols-12 ${side === "right" ? "" : ""}`}>
          <div data-reveal className={`md:col-span-5 lg:col-span-4 ${side === "right" ? "md:col-start-8 lg:col-start-9" : ""}`}>
            <div className="bg-gradient-to-t from-ink via-ink/85 to-transparent p-1 pt-10 md:bg-none md:p-0">
              <div className="flex items-center gap-3">
                <span className="t-num text-[11px] text-water">{String(n).padStart(2, "0")}</span>
                <span className="h-px w-8 bg-line-strong" />
                <Label>{kicker}</Label>
              </div>
              <h2 id={`ch-${n}`} className="t-title mt-4 text-[34px] md:text-[52px]">{title}</h2>
              <div className="t-body mt-4 max-w-[440px] text-[15px]">{children}</div>
              <div className="mt-4 flex flex-wrap items-center gap-2 text-[11px] text-faint">{note}</div>
            </div>
          </div>
          {data && (
            <div data-reveal className={`hidden md:block md:col-span-5 lg:col-span-4 ${side === "right" ? "md:col-start-1 md:row-start-1" : "md:col-start-8 lg:col-start-9"}`}>
              <div className="panel ticks bg-ink/70 p-4 backdrop-blur-md">{data}</div>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}

function Stat({ value, unit, label, digits = 0, signed: s = false, color }: { value: number | null | undefined; unit: string; label: string; digits?: number; signed?: boolean; color?: string }) {
  return (
    <div>
      <div className="flex items-baseline gap-1 text-[28px] font-light" style={{ color }}>
        <Num value={value} digits={digits} signed={s} />
        <span className="text-[12px] text-muted">{unit}</span>
      </div>
      <div className="t-label mt-1 !text-[9.5px]">{label}</div>
    </div>
  );
}

export function Story({ onOpenDashboard }: { onOpenDashboard: () => void }) {
  const root = useRef<HTMLDivElement>(null);
  const reduced = useApp((s) => s.reducedMotion);
  const overview = useOverview();
  const flow = useFlow();
  const seasons = useSeasons();
  const res = useReservoirs();
  const balance = useBalance();
  const risk = useRisk();
  const geo = useGeography();
  const meta = useGeoMeta();
  useStoryProgress(root);
  useChapterReveals(root, reduced);

  useGSAP(
    () => {
      if (reduced) return;
      gsap.fromTo("[data-hero] > *", { autoAlpha: 0, y: 24 }, { autoAlpha: 1, y: 0, stagger: 0.08, duration: 1, ease: "expo.out", delay: 0.2 });
    },
    { scope: root, dependencies: [reduced] },
  );

  const metrics = overview.data?.data.metrics ?? [];
  const pick = (k: string) => metrics.find((m) => m.key === k);
  const heroKeys = ["season_deviation", "domestic_coverage", "net_imports", "security_score"];
  const clim = flow.data?.data.climatology;
  const peak = clim ? [...clim].sort((a, b) => b.normal_m3s - a.normal_m3s)[0] : null;
  const low = clim ? [...clim].sort((a, b) => a.normal_m3s - b.normal_m3s)[0] : null;
  const recentFlow = useMemo(() => {
    if (!flow.data) return null;
    const last = Number(flow.data.data.rows.at(-1)!.month.slice(0, 4));
    return flowOption(flow.data.data, false, [last - 6, last]);
  }, [flow.data]);
  const seasonsOpt = useMemo(() => (seasons.data ? seasonsOption(seasons.data.data, false) : null), [seasons.data]);
  const balanceOpt = useMemo(() => (balance.data ? balanceOption(balance.data.data.rows, false, [2010, 2100]) : null), [balance.data]);
  const lastSeason = seasons.data?.data.rows.at(-1);
  const lastFlow = flow.data?.data.rows.at(-1);
  const lastBal = balance.data?.data.rows.at(-1);
  const cascadeMw = geo.data?.plants.filter((p) => p.on_naryn).reduce((a, p) => a + p.capacity_mw, 0);
  const reports = res.data?.data.reports ?? [];
  const r = risk.data?.data;

  return (
    <div ref={root} className="relative">
      <StageSlot preset="story" interactive={false} story className="!fixed inset-0 -z-10 h-[100svh] w-screen" />
      {/* atmospheric vignette over the terrain */}
      <div className="pointer-events-none fixed inset-0 -z-[5] bg-[radial-gradient(ellipse_at_65%_45%,transparent_30%,rgba(6,9,13,0.75)_85%)]" />
      <div className="pointer-events-none fixed inset-y-0 left-0 -z-[5] w-[55vw] bg-gradient-to-r from-ink/80 via-ink/35 to-transparent" />

      {/* ───────── hero ───────── */}
      <section data-chapter={0} className="relative flex h-[100svh] min-h-[640px] flex-col justify-between px-4 pb-20 pt-[calc(var(--nav-h)+5vh)] md:px-10" aria-label="Introduction">
        <div data-hero className="max-w-[720px]">
          <Label className="flex items-center gap-3">
            <span className="h-px w-6 bg-water" /> Central Asia / Kyrgyz Republic
          </Label>
          <h1 className="t-display mt-6 text-[clamp(64px,13vw,184px)]">{BRAND.country}</h1>
          <p className="t-title mt-4 text-[clamp(22px,3vw,34px)] text-fg/90">
            {BRAND.descriptor} <span className="whitespace-nowrap text-[0.6em] tracking-[0.04em] text-muted">{BRAND.byline}</span>
          </p>
          <p className="t-body mt-5 max-w-[420px] text-[15.5px]">Explore the relationship between rivers, agriculture and electricity across Kyrgyzstan.</p>
          <div className="mt-8 flex flex-wrap gap-3">
            <button type="button" className="btn btn-primary" onClick={() => document.querySelector('[data-chapter="1"]')?.scrollIntoView({ behavior: reduced ? "auto" : "smooth" })}>
              Explore the system <ArrowDown size={15} />
            </button>
            <button type="button" className="btn" onClick={onOpenDashboard}>
              Open dashboard <ArrowRight size={15} />
            </button>
          </div>
        </div>
        <div data-hero>
          <div className="hairline mb-4" />
          <div className="grid grid-cols-2 gap-x-6 gap-y-5 md:grid-cols-4">
            {metrics.length
              ? heroKeys.map((k) => pick(k)).filter(Boolean).map((m, i) => (
                  <div key={m!.key} className={`md:pl-6 ${i ? "md:border-l md:border-line" : ""}`}>
                    <MetricItem m={m!} />
                  </div>
                ))
              : overview.error
                ? <p className="col-span-4 text-[12.5px] text-muted">Live indicators unavailable: the analysis API is not reachable. The story and map still work.</p>
                : heroKeys.map((k) => <div key={k} className="skeleton h-[74px]" />)}
          </div>
          <div className="mt-4 flex items-center justify-between">
            <span className="t-num text-[10.5px] text-muted">41.20°N 74.77°E · Copernicus DEM GLO-90 · vertical ×3.2</span>
            <span className="t-label hidden !text-[9.5px] md:block">Scroll to follow the water</span>
          </div>
        </div>
      </section>

      <Chapter
        n={1}
        kicker="The source"
        title="It begins in the mountains."
        note={<><KindBadge kind="illustrative" /> snow shading and meltwater motion <KindBadge kind="measured" /> elevation, glaciers <KindBadge kind="modelled" /> chart</>}
        data={
          clim && peak && low ? (
            <>
              <Label>Usual Naryn flow by month · 1997–2024</Label>
              <EChart option={climatologyOption(flow.data!.data)} className="mt-2 h-[150px]" ariaLabel="Usual flow by month" />
              <div className="mt-3 grid grid-cols-2 gap-4 border-t border-line pt-3">
                <Stat value={peak.normal_m3s} unit="m³/s" label={`${MONTH_NAMES[peak.month_num - 1]} · highest`} color="var(--color-water)" />
                <Stat value={low.normal_m3s} unit="m³/s" label={`${MONTH_NAMES[low.month_num - 1]} · lowest`} />
              </div>
            </>
          ) : <div className="skeleton h-[220px]" />
        }
      >
        <p>The Naryn starts as snow and glacier ice in the Tian Shan{meta ? `, where the terrain model reaches ${meta.country_max_m.toLocaleString()} m` : ""}. Flow is lowest in late winter and rises through spring as the snow melts, peaking in early summer.</p>
      </Chapter>

      <Chapter
        n={2}
        kicker="The river"
        title="Following the Naryn."
        side="right"
        note={<><KindBadge kind="measured" /> river course (Natural Earth) <KindBadge kind="illustrative" /> tributary network derived from elevation <KindBadge kind="modelled" /> flow</>}
        data={
          recentFlow && lastFlow ? (
            <>
              <div className="flex items-start justify-between">
                <Label>Modelled monthly flow · last 7 years</Label>
                <span className="t-num text-[11px]" style={{ color: (lastFlow.anomaly_pct ?? 0) < 0 ? "var(--color-crit)" : "var(--color-water)" }}>{signed(lastFlow.anomaly_pct)}%</span>
              </div>
              <EChart option={recentFlow} className="mt-2 h-[210px]" ariaLabel="Recent modelled river flow" />
              <p className="mt-2 text-[11.5px] text-faint">Shaded: usual range (10th–90th percentile). Hover to inspect a month.</p>
            </>
          ) : <div className="skeleton h-[250px]" />
        }
      >
        <p>The Naryn gathers its tributaries across the central highlands and runs west into the Toktogul Reservoir, then on to the Fergana Valley, where it joins the Kara Darya to form the Syr Darya.</p>
        {lastFlow && <p className="mt-3">In {monthLabel(lastFlow.month)} the modelled flow was <span className="t-num text-fg">{signed(lastFlow.anomaly_pct)}%</span> against a usual {MONTH_NAMES[Number(lastFlow.month.slice(5)) - 1]}.</p>}
      </Chapter>

      <Chapter
        n={3}
        kicker="The reservoir"
        title="One reservoir. Two competing needs."
        note={<><KindBadge kind="measured" /> reservoir outline <KindBadge kind="reported" /> volumes quoted by officials</>}
        data={
          reports.length ? (
            <>
              <Label>Publicly reported volume · bn m³</Label>
              <EChart option={reservoirOption(reports)} className="mt-1 h-[150px]" ariaLabel="Reported Toktogul volumes" />
              <div className="mt-3 border-t border-line pt-3">
                <Label className="!text-[9.5px]">Release calendar · Syr Darya basin convention</Label>
                <div className="mt-2 grid grid-cols-12 gap-px">
                  {MONTH_NAMES.map((m, i) => (
                    <div key={m} className="text-center">
                      <div className="h-2" style={{ background: i >= 3 && i <= 8 ? "var(--color-agri)" : "var(--color-hydro)", opacity: 0.75 }} />
                      <span className="t-num text-[9px] text-faint">{m[0]}</span>
                    </div>
                  ))}
                </div>
                <div className="mt-2 flex gap-4 text-[11px] text-muted">
                  <span><span className="mr-1.5 inline-block h-2 w-2 bg-agri" />Irrigation, Apr–Sep</span>
                  <span><span className="mr-1.5 inline-block h-2 w-2 bg-hydro" />Winter power, Oct–Mar</span>
                </div>
              </div>
            </>
          ) : <div className="skeleton h-[250px]" />
        }
      >
        <p>Toktogul holds the Naryn&apos;s water. Farms downstream need it released in summer; the power system needs it in winter, when electricity demand peaks. Water released for one is not available for the other.</p>
        <p className="mt-3">Regular volume figures have been restricted since May 2025, so only a handful of officially quoted numbers are public.</p>
      </Chapter>

      <Chapter
        n={4}
        kicker="Agriculture"
        title="Water for the growing season."
        side="right"
        note={<><KindBadge kind="measured" /> cropland (ESA WorldCover 2021) <KindBadge kind="modelled" /> seasonal flow</>}
        data={
          seasonsOpt && lastSeason ? (
            <>
              <Label>April–September flow vs 1997–2024 average</Label>
              <EChart option={seasonsOpt} className="mt-1 h-[190px]" ariaLabel="Growing season water by year" />
              <div className="mt-3 grid grid-cols-2 gap-4 border-t border-line pt-3">
                <Stat value={lastSeason.anomaly_pct} unit="%" signed label={`Apr–Sep ${lastSeason.year}`} color={lastSeason.anomaly_pct < -20 ? "var(--color-crit)" : undefined} />
                <Stat value={seasons.data!.data.dry_season_streak} unit="seasons" label="below average in a row" />
              </div>
            </>
          ) : <div className="skeleton h-[260px]" />
        }
      >
        <p>Irrigated farmland lines the Fergana, Chuy and Talas valleys{meta ? `: cropland covers about ${fmt(meta.cropland_share_of_country_pct, 1)}% of the country in satellite land cover` : ""}. The April–September flow decides how much water reaches the canals.</p>
        {lastSeason && <p className="mt-3">The {lastSeason.year} growing season brought <span className="t-num text-fg">{signed(lastSeason.anomaly_pct)}%</span> compared with the 1997–2024 average.</p>}
      </Chapter>

      <Chapter
        n={5}
        kicker="Electricity"
        title="From water to electricity."
        note={<><KindBadge kind="reported" /> plant locations and capacity (WRI) <KindBadge kind="illustrative" /> arc routing <KindBadge kind="measured" /> arc width = 2024 delivered supply</>}
        data={
          balanceOpt && lastBal ? (
            <>
              <Label>Produced vs used · TWh</Label>
              <EChart option={balanceOpt} className="mt-1 h-[180px]" ariaLabel="Electricity production and consumption" />
              <div className="mt-3 grid grid-cols-3 gap-3 border-t border-line pt-3">
                <Stat value={lastBal.hydro_share_pct} unit="%" label={`hydro, ${lastBal.year}`} color="var(--color-hydro)" />
                <Stat value={lastBal.coverage_pct} unit="%" label="made at home" />
                <Stat value={cascadeMw} unit="MW" label="Naryn cascade" />
              </div>
            </>
          ) : <div className="skeleton h-[260px]" />
        }
      >
        {lastBal ? (
          <p>Hydropower made {fmt(lastBal.hydro_share_pct, 0)}% of the electricity generated in {lastBal.year}. Five plants on the Naryn below Toktogul hold {cascadeMw ? `${cascadeMw.toLocaleString()} MW` : "most"} of listed capacity. Domestic production covered {fmt(lastBal.coverage_pct, 0)}% of use; the rest was imported.</p>
        ) : (
          <p>Hydropower on the Naryn cascade makes most of the country&apos;s electricity.</p>
        )}
      </Chapter>

      <section data-chapter={6} className="relative min-h-[140vh]" aria-labelledby="ch-6">
        <div className="sticky top-[var(--nav-h)] flex min-h-[calc(100svh-var(--nav-h))] items-center px-4 md:px-10">
          <div data-reveal className="w-full">
            <div className="flex items-center gap-3">
              <span className="t-num text-[11px] text-water">06</span>
              <span className="h-px w-8 bg-line-strong" />
              <Label>The outlook</Label>
            </div>
            <h2 id="ch-6" data-flip-id="title" className="t-title mt-4 max-w-[760px] text-[36px] md:text-[60px]">Where does Kyrgyzstan stand today?</h2>
            <div className="mt-8 grid max-w-[1100px] grid-cols-2 gap-x-8 gap-y-6 border-t border-line pt-6 md:grid-cols-4">
              {heroKeys.map((k) => pick(k)).filter(Boolean).map((m) => <MetricItem key={m!.key} m={m!} showKind />)}
            </div>
            {r && (
              <div className="mt-8 grid max-w-[1100px] gap-6 md:grid-cols-[1fr_1.4fr]">
                <p className="t-body text-[14.5px]">
                  The security score adds four parts: making enough at home (35 points), reliance on hydropower (20), demand growth (20) and the cushion for the next 12 months (25). Under a {r.scenario.toLowerCase()} it is <span className="t-num" style={{ color: scoreTone(r.score) }}>{r.score.toFixed(0)}/100, {r.label.toLowerCase()}</span>. The weights are planning assumptions, not an official method.
                </p>
                <div className="grid grid-cols-4 gap-3">
                  {r.components.map((c) => (
                    <div key={c.key}>
                      <div className="h-1 bg-line"><div className="h-1" style={{ width: `${(c.score / c.weight) * 100}%`, background: scoreTone((c.score / c.weight) * 100) }} /></div>
                      <p className="t-num mt-2 text-[15px]">{c.score.toFixed(1)}<span className="text-faint">/{c.weight}</span></p>
                      <p className="mt-0.5 text-[11.5px] leading-snug text-muted">{c.label}</p>
                    </div>
                  ))}
                </div>
              </div>
            )}
            <button type="button" className="btn btn-primary mt-10" onClick={onOpenDashboard}>
              Enter the dashboard <ArrowRight size={15} />
            </button>
          </div>
        </div>
      </section>
      <div className="h-[20vh]" />
    </div>
  );
}
