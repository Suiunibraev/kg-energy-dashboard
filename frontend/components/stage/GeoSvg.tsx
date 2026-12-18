"use client";

import { useEffect, useMemo, useState } from "react";
import { BOUNDS, KX, lines, loadGeo, polygons, type Ring, type Vectors } from "@/lib/geo";
import { store, useApp } from "@/lib/store";
import type { Plant } from "@/lib/types";

const S = 100;
const px = (lon: number) => (lon - BOUNDS.W) * KX * S;
const py = (lat: number) => (BOUNDS.N - lat) * S;
const VW = (BOUNDS.E - BOUNDS.W) * KX * S;
const VH = (BOUNDS.N - BOUNDS.S) * S;
const path = (rings: Ring[]) => rings.map((r) => "M" + r.map(([x, y]) => `${px(x).toFixed(1)},${py(y).toFixed(1)}`).join("L") + "Z").join("");
const linePath = (r: Ring) => "M" + r.map(([x, y]) => `${px(x).toFixed(1)},${py(y).toFixed(1)}`).join("L");

export function useVectors() {
  const [v, setV] = useState<Vectors | null>(null);
  useEffect(() => { loadGeo().then((g) => setV(g.vectors)); }, []);
  return v;
}

/**
 * Lightweight 2D map: the same hillshade texture as the 3D model with vector overlays.
 * Used as the WebGL fallback and for the regional choropleth.
 */
export function GeoSvg({
  plants = [],
  fills,
  showTerrain = true,
  crop = true,
  className = "",
  onRegion,
  label,
}: {
  plants?: Plant[];
  fills?: Record<string, string>;
  showTerrain?: boolean;
  crop?: boolean;
  className?: string;
  onRegion?: (name: string) => void;
  label?: (name: string) => string | null;
}) {
  const vectors = useVectors();
  const selection = useApp((s) => s.selection);
  const layers = useApp((s) => s.layers);
  const shapes = useMemo(() => {
    if (!vectors) return null;
    const f = vectors.features;
    return {
      country: f.filter((x) => x.properties.kind === "country").map((x) => path(polygons(x).flat())),
      regions: f.filter((x) => x.properties.kind === "region").map((x) => {
        const rings = polygons(x);
        // label at bbox centre of the largest ring
        const big = rings.map((p) => p[0]).sort((a, b) => b.length - a.length)[0];
        const xs = big.map((p) => p[0]), ys = big.map((p) => p[1]);
        return { name: x.properties.name, d: path(rings.flat()), c: [(Math.min(...xs) + Math.max(...xs)) / 2, (Math.min(...ys) + Math.max(...ys)) / 2] };
      }),
      lakes: f.filter((x) => x.properties.kind === "lake").map((x) => ({ name: x.properties.name, d: path(polygons(x).flat()) })),
      naryn: f.filter((x) => x.properties.kind === "river").flatMap((x) => lines(x).map(linePath)),
    };
  }, [vectors]);

  // crop view to the country with a margin
  const vb = crop ? `${px(69.1)} ${py(43.4)} ${px(80.4) - px(69.1)} ${py(39.05) - py(43.4)}` : `0 0 ${VW} ${VH}`;
  if (!shapes) return <div className={`skeleton ${className}`} />;
  const selRegion = selection?.kind === "region" ? selection.name : null;

  return (
    <svg viewBox={vb} className={className} role="img" aria-label="Map of Kyrgyzstan" preserveAspectRatio="xMidYMid meet">
      {showTerrain && <image href="/geo/terrain.jpg" x={0} y={0} width={VW} height={VH} preserveAspectRatio="none" opacity={0.95} />}
      {shapes.regions.map((r) => (
        <path
          key={r.name}
          d={r.d}
          fill={fills?.[r.name] ?? "transparent"}
          stroke={selRegion === r.name ? "#f5b942" : "rgba(148,163,184,0.45)"}
          strokeWidth={selRegion === r.name ? 2.4 : 0.8}
          vectorEffect="non-scaling-stroke"
          className="cursor-pointer transition-[fill,stroke] duration-200 hover:stroke-[#f1f5f9]"
          onClick={() => (onRegion ? onRegion(r.name) : store.set({ selection: { kind: "region", name: r.name } }))}
        >
          <title>{r.name}</title>
        </path>
      ))}
      {shapes.country.map((d, i) => (
        <path key={i} d={d} fill="none" stroke="#e2e8f0" strokeWidth={1.3} vectorEffect="non-scaling-stroke" pointerEvents="none" />
      ))}
      {layers.reservoirs &&
        shapes.lakes.map((l) => (
          <path
            key={l.name}
            d={l.d}
            fill={l.name === "Toktogul" ? "#38bdf8" : "#0b2230"}
            fillOpacity={l.name === "Toktogul" ? 0.85 : 0.9}
            stroke={l.name === "Toktogul" ? "#bae6fd" : "none"}
            vectorEffect="non-scaling-stroke"
            className={l.name === "Toktogul" ? "cursor-pointer" : ""}
            onClick={l.name === "Toktogul" ? () => store.set({ selection: { kind: "toktogul" } }) : undefined}
          >
            <title>{l.name}</title>
          </path>
        ))}
      {layers.rivers && shapes.naryn.map((d, i) => <path key={i} d={d} fill="none" stroke="#38bdf8" strokeWidth={2} vectorEffect="non-scaling-stroke" pointerEvents="none" />)}
      {layers.plants &&
        plants.map((p) => (
          <g key={p.id} transform={`translate(${px(p.lon)},${py(p.lat)})`} className="cursor-pointer" onClick={() => store.set({ selection: { kind: "plant", id: p.id } })}>
            <rect x={-5} y={-5} width={10} height={10} transform="rotate(45)" fill={p.fuel === "Hydro" ? "#2dd4bf" : "#f5b942"} stroke="#06090d" strokeWidth={1.5} />
            <title>{`${p.name} · ${p.capacity_mw} MW`}</title>
          </g>
        ))}
      {label &&
        shapes.regions.map((r) => {
          const t = label(r.name);
          return t ? (
            <text key={r.name} x={px(r.c[0])} y={py(r.c[1])} textAnchor="middle" className="fill-[#f1f5f9] font-mono text-[13px]" style={{ paintOrder: "stroke", stroke: "#06090d", strokeWidth: 3 }} pointerEvents="none">
              {t}
            </text>
          ) : null;
        })}
    </svg>
  );
}
