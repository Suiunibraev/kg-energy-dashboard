"use client";

import { Html, Line } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { useCallback, useMemo, useRef, type RefObject } from "react";
import * as THREE from "three";
import type { Line2 } from "three-stdlib";
import { VSCALE, centroid, polygons, sampleHeight, toScene, type GeoMeta, type HeightField, type Vectors } from "@/lib/geo";
import { store, useApp, type Selection } from "@/lib/store";
import type { Plant, RegionRow } from "@/lib/types";
import { hiddenLabels } from "@/lib/declutter";
import { labelLayer, runtime } from "./runtime";
import type { Layers } from "./presets";

const lift = (hf: HeightField, lon: number, lat: number, dy = 0): THREE.Vector3 => {
  const [x, z] = toScene(lon, lat);
  return new THREE.Vector3(x, sampleHeight(hf, lon, lat) * VSCALE + dy, z);
};

/** Labels on the stage and their rank when two would be drawn on top of each other (higher stays). */
const labels = new Map<HTMLElement, number>();
const DECLUTTER_S = 0.25;

/** Hides labels that would overlap a more important one. Runs a few times a second: it has to read the layout. */
export function LabelDeclutter() {
  const wait = useRef(0);
  useFrame((_, dt) => {
    wait.current -= dt;
    if (wait.current > 0) return;
    wait.current = DECLUTTER_S;
    const shown = [...labels].map(([el, rank]) => ({ el, r: el.getBoundingClientRect(), weight: Number(el.style.opacity) * 10 + rank }))
      .filter((l) => l.r.width > 0 && Number(l.el.style.opacity) > 0.05);
    const hidden = hiddenLabels(shown.map(({ r, weight }) => ({ left: r.left, right: r.right, top: r.top, bottom: r.bottom, weight })));
    shown.forEach((l, i) => { l.el.style.visibility = hidden[i] ? "hidden" : ""; });
  });
  return null;
}

/** An HTML label whose opacity follows one layer. */
function Label({ position, layer, children, className = "", min = 0, rank = 1, yieldToFlows = false }: { position: THREE.Vector3; layer: keyof Layers; children: React.ReactNode; className?: string; min?: number; rank?: number; yieldToFlows?: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  // A ref callback, not an effect: drei renders the label in a React root of its own, after this component's effects.
  const register = useCallback((el: HTMLDivElement | null) => {
    if (ref.current) labels.delete(ref.current);
    ref.current = el;
    if (el) labels.set(el, rank);
  }, [rank]);
  useFrame(() => {
    // context labels step back while the supply arcs carry their own labels
    const k = yieldToFlows ? 1 - 0.85 * runtime.layers.flows : 1;
    if (ref.current) ref.current.style.opacity = String(Math.max(min, runtime.layers[layer]) * runtime.layers.labels * k);
  });
  return (
    <Html position={position} center zIndexRange={[10, 0]} style={{ pointerEvents: "none" }} portal={labelLayer as RefObject<HTMLElement>}>
      <div ref={register} className={`geo-label ${className}`} style={{ opacity: 0 }}>
        {children}
      </div>
    </Html>
  );
}

const PLACES: [string, number, number][] = [
  ["Bishkek", 74.583, 42.875],
  ["Osh", 72.79, 40.54],
  ["Naryn", 75.991, 41.426],
  ["Karakol", 78.382, 42.492],
  ["Jalal-Abad", 73.003, 40.943],
  ["Talas", 72.243, 42.518],
];

export function PlaceLabels({ hf, meta, vectors }: { hf: HeightField; meta: GeoMeta; vectors: Vectors }) {
  const lakes = useMemo(
    () => vectors.features.filter((f) => f.properties.kind === "lake" && ["Issyk-Kul"].includes(f.properties.name)).map((f) => ({ name: f.properties.name, c: centroid(f) })),
    [vectors],
  );
  return (
    <group>
      {PLACES.map(([name, lon, lat]) => (
        <group key={name}>
          <mesh position={lift(hf, lon, lat, 0.004)}>
            <sphereGeometry args={[0.012, 8, 8]} />
            <meshBasicMaterial color="#f1f5f9" />
          </mesh>
          <Label position={lift(hf, lon, lat, 0.05)} layer="labels" min={1} rank={2} yieldToFlows>
            {name}
          </Label>
        </group>
      ))}
      {lakes.map((l) => (
        <Label key={l.name} position={lift(hf, l.c[0], l.c[1], 0.02)} layer="labels" min={1} yieldToFlows className="!text-sky-300/80">
          {l.name}
        </Label>
      ))}
      {meta.peaks.map((p) => (
        <Label key={p.name} position={lift(hf, p.lon, p.lat, 0.08)} layer="snow">
          ▲ {p.name}
        </Label>
      ))}
      <Label position={lift(hf, 77.6, 41.55, 0.22)} layer="snow">
        Tian Shan
      </Label>
      <Label position={lift(hf, 71.9, 40.75, 0.06)} layer="cropland">
        Fergana Valley
      </Label>
    </group>
  );
}

function Ring({ position, color, layer, scale = 1 }: { position: THREE.Vector3; color: string; layer: keyof Layers; scale?: number }) {
  const ref = useRef<THREE.Mesh>(null);
  useFrame(() => {
    const m = ref.current;
    if (!m) return;
    const k = runtime.layers[layer];
    const t = runtime.reduced ? 0.5 : (runtime.time * 0.6) % 1;
    m.scale.setScalar(scale * (0.4 + t * 1.6));
    (m.material as THREE.MeshBasicMaterial).opacity = k * (1 - t) * 0.9;
    m.visible = k > 0.01;
  });
  return (
    <mesh ref={ref} position={position} rotation={[-Math.PI / 2, 0, 0]} renderOrder={5}>
      <ringGeometry args={[0.09, 0.1, 64]} />
      <meshBasicMaterial color={color} transparent depthWrite={false} toneMapped={false} />
    </mesh>
  );
}

export function Toktogul({ hf, vectors, interactive }: { hf: HeightField; vectors: Vectors; interactive: boolean }) {
  const c = useMemo(() => {
    const f = vectors.features.find((x) => x.properties.kind === "lake" && x.properties.name === "Toktogul");
    return f ? centroid(f) : ([72.9, 41.8] as [number, number]);
  }, [vectors]);
  const pos = lift(hf, c[0], c[1], 0.004);
  return (
    <group>
      <Ring position={pos} color="#38bdf8" layer="toktogul" scale={1.4} />
      <mesh
        position={pos}
        visible={false}
        onClick={interactive ? (e) => { e.stopPropagation(); store.set({ selection: { kind: "toktogul" }, focus: { lon: c[0], lat: c[1], distance: 1.5 } }); } : undefined}
        onPointerOver={interactive ? () => (document.body.style.cursor = "pointer") : undefined}
        onPointerOut={interactive ? () => (document.body.style.cursor = "") : undefined}
      >
        <sphereGeometry args={[0.12, 12, 12]} />
      </mesh>
      <Label position={lift(hf, c[0], c[1], 0.12)} layer="toktogul" min={0.55} className="!text-sky-200">
        Toktogul Reservoir
      </Label>
    </group>
  );
}

export function Gauge({ hf, lon, lat }: { hf: HeightField; lon: number; lat: number }) {
  return <Ring position={lift(hf, lon, lat, 0.004)} color="#bae6fd" layer="naryn" scale={0.5} />;
}

export function Plants({ hf, plants, interactive }: { hf: HeightField; plants: Plant[]; interactive: boolean }) {
  const selection = useApp((s) => s.selection);
  const group = useRef<THREE.Group>(null);
  useFrame(() => {
    const k = runtime.layers.plants;
    const g = group.current;
    if (!g) return;
    g.visible = k > 0.01;
    g.scale.set(1, Math.max(0.001, k), 1);
  });
  return (
    <group ref={group}>
      {plants.map((p) => {
        const base = lift(hf, p.lon, p.lat);
        const h = 0.08 + Math.sqrt(p.capacity_mw) * 0.012;
        const hydro = p.fuel === "Hydro";
        const active = selection?.kind === "plant" && selection.id === p.id;
        return (
          <group key={p.id} position={base}>
            <mesh position={[0, h / 2, 0]} renderOrder={6}>
              <cylinderGeometry args={[0.004, 0.004, h, 6]} />
              <meshBasicMaterial color={hydro ? "#2dd4bf" : "#f5b942"} transparent opacity={0.85} toneMapped={false} />
            </mesh>
            <mesh
              position={[0, h, 0]}
              rotation={[0, Math.PI / 4, 0]}
              onClick={interactive ? (e) => { e.stopPropagation(); store.set({ selection: { kind: "plant", id: p.id }, focus: { lon: p.lon, lat: p.lat, distance: 1.1 } }); } : undefined}
              onPointerOver={interactive ? () => (document.body.style.cursor = "pointer") : undefined}
              onPointerOut={interactive ? () => (document.body.style.cursor = "") : undefined}
            >
              <octahedronGeometry args={[active ? 0.034 : 0.022, 0]} />
              <meshBasicMaterial color={hydro ? "#2dd4bf" : "#f5b942"} toneMapped={false} />
            </mesh>
            <Label position={new THREE.Vector3(0, h + 0.05, 0)} layer="flows">
              {p.name.replace(/ \(listed as .*\)/, "")} · {p.capacity_mw.toLocaleString()} MW
            </Label>
          </group>
        );
      })}
    </group>
  );
}

/** Arcs from the Naryn cascade to each distribution area, width ∝ 2024 useful supply. Routing is illustrative. */
export function Flows({ hf, regions, plants }: { hf: HeightField; regions: RegionRow[]; plants: Plant[] }) {
  const origin = plants.find((p) => p.name === "Toktogul HPP") ?? plants[0];
  const arcs = useMemo(() => {
    if (!origin) return [];
    const max = Math.max(...regions.map((r) => r.useful_supply_gwh));
    return regions.map((r) => {
      const a = lift(hf, origin.lon, origin.lat, 0.01);
      const b = lift(hf, r.lon, r.lat, 0.01);
      const mid = a.clone().lerp(b, 0.5);
      mid.y += 0.25 + a.distanceTo(b) * 0.25;
      const curve = new THREE.QuadraticBezierCurve3(a, mid, b);
      return { key: r.region, points: curve.getPoints(48), width: 0.8 + (r.useful_supply_gwh / max) * 3.2, end: b, row: r };
    });
  }, [hf, regions, origin]);
  const refs = useRef<(Line2 | null)[]>([]);
  useFrame(() => {
    const k = runtime.layers.flows;
    refs.current.forEach((l) => {
      if (!l) return;
      l.visible = k > 0.01;
      l.material.opacity = k * (0.45 + (runtime.reduced ? 0.2 : 0.2 * Math.sin(runtime.time * 2.4)));
    });
  });
  return (
    <group>
      {arcs.map((a, i) => (
        <group key={a.key}>
          <Line ref={(el) => { refs.current[i] = el as Line2 | null; }} points={a.points} color="#2dd4bf" lineWidth={a.width} transparent depthWrite={false} toneMapped={false} />
          <Label position={a.end.clone().add(new THREE.Vector3(0, 0.16, 0))} layer="flows" rank={3} className="!text-teal-200/90">
            {a.row.region.replace(" service territory", "")} {Math.round(a.row.useful_supply_gwh).toLocaleString()} GWh
          </Label>
        </group>
      ))}
    </group>
  );
}

export function Regions({ hf, vectors, interactive }: { hf: HeightField; vectors: Vectors; interactive: boolean }) {
  const selection = useApp((s) => s.selection);
  const rings = useMemo(
    () =>
      vectors.features
        .filter((f) => f.properties.kind === "region")
        .map((f) => ({
          name: f.properties.name,
          c: centroid(f),
          lines: polygons(f).map((poly) => poly[0].filter((_, i) => i % 2 === 0).map(([lon, lat]) => lift(hf, lon, lat, 0.008))),
        })),
    [hf, vectors],
  );
  const border = useMemo(() => {
    const f = vectors.features.find((x) => x.properties.kind === "country");
    return f ? polygons(f).map((poly) => poly[0].map(([lon, lat]) => lift(hf, lon, lat, 0.01))) : [];
  }, [hf, vectors]);
  const refs = useRef<(Line2 | null)[]>([]);
  useFrame(() => {
    refs.current.forEach((l) => {
      if (!l) return;
      const sel = l.userData.selected as boolean;
      l.material.opacity = sel ? 1 : runtime.layers.regions * 0.55;
      l.visible = sel || runtime.layers.regions > 0.01;
    });
  });
  let i = 0;
  return (
    <group>
      {border.map((pts, k) => (
        <Line key={`b${k}`} points={pts} color="#e2e8f0" lineWidth={1.2} transparent opacity={0.55} depthWrite={false} />
      ))}
      {rings.map((r) =>
        r.lines.map((pts, k) => {
          const sel = selection?.kind === "region" && selection.name === r.name;
          const idx = i++;
          return (
            <Line
              key={`${r.name}${k}`}
              ref={(el) => {
                refs.current[idx] = el as Line2 | null;
                if (el) el.userData.selected = sel;
              }}
              points={pts}
              color={sel ? "#f5b942" : "#94a3b8"}
              lineWidth={sel ? 2.2 : 0.9}
              transparent
              depthWrite={false}
            />
          );
        }),
      )}
      {rings.map((r) => (
        <Label key={r.name} position={lift(hf, r.c[0], r.c[1], 0.1)} layer="regions" yieldToFlows>
          {r.name}
        </Label>
      ))}
      {interactive ? null : null}
    </group>
  );
}

export type { Selection };
