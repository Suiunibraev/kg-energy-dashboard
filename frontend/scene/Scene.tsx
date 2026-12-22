"use client";

import { AdaptiveDpr, PerformanceMonitor } from "@react-three/drei";
import { Canvas } from "@react-three/fiber";
import { Suspense, useEffect, useState } from "react";
import { useApi } from "@/lib/api";
import { centroid, contains, loadGeo, REGION_TO_PES, type GeoMeta, type HeightField, type Streams, type Vectors } from "@/lib/geo";
import { stage, store, useApp } from "@/lib/store";
import type { Envelope, Geography, RegionsData } from "@/lib/types";
import { CameraRig } from "./CameraRig";
import { Flows, Gauge, LabelDeclutter, PlaceLabels, Plants, Regions, Toktogul } from "./Markers";
import { Naryn, Rivers } from "./Rivers";
import { labelLayer } from "./runtime";
import { Terrain } from "./Terrain";

type Geo = { hf: HeightField; vectors: Vectors; streams: Streams; meta: GeoMeta };

export function useGeo() {
  const [geo, setGeo] = useState<Geo | null>(null);
  useEffect(() => {
    let alive = true;
    loadGeo().then((g) => alive && setGeo(g));
    return () => { alive = false; };
  }, []);
  return geo;
}

function emitHover(lon: number, lat: number, elevation: number) {
  stage.hover = Number.isNaN(lon) ? null : { lon, lat, elevation };
  stage.hoverListeners.forEach((l) => l());
}

export default function Scene({ interactive, preset, active }: { interactive: boolean; preset: string; active: boolean }) {
  const geo = useGeo();
  const quality = useApp((s) => s.quality);
  const geography = useApi<Geography>("/geography");
  const regions = useApi<Envelope<RegionsData>>("/electricity/regions");
  const [degraded, setDegraded] = useState(false);
  const low = quality === "low" || (quality === "auto" && degraded);

  const pick = (lon: number, lat: number, elevation: number) => {
    if (!geo) return;
    const lake = geo.vectors.features.find((f) => f.properties.kind === "lake" && f.properties.name === "Toktogul");
    if (lake && contains(lake, lon, lat)) return store.set({ selection: { kind: "toktogul" }, focus: { lon: 72.9, lat: 41.8, distance: 1.5 } });
    const region = geo.vectors.features.find((f) => f.properties.kind === "region" && contains(f, lon, lat));
    if (region && REGION_TO_PES[region.properties.name]) {
      const [clon, clat] = centroid(region);
      return store.set({ selection: { kind: "region", name: region.properties.name }, focus: { lon: clon, lat: clat, distance: 3 } });
    }
    store.set({ selection: { kind: "point", lon, lat, elevation } });
  };

  return (
    <div className="relative h-full w-full">
      {/* Labels: an element this component owns for its whole life (see labelLayer). It comes first so its ref is
          set before any label mounts, and z-10 keeps it above the canvas. */}
      <div ref={labelLayer} className="pointer-events-none absolute inset-0 z-10 overflow-hidden" />
      <Canvas
        frameloop={active ? "always" : "never"}
        dpr={low ? [0.7, 1] : [1, 2]}
        gl={{ antialias: !low, alpha: true, powerPreference: "high-performance" }}
        camera={{ fov: 32, near: 0.05, far: 60, position: [0, 6, 7] }}
        resize={{ debounce: 0, scroll: false }}
        style={{ touchAction: interactive ? "none" : "auto" }}
        aria-label="3D terrain model of Kyrgyzstan"
        role="img"
      >
        <PerformanceMonitor onDecline={() => setDegraded(true)} />
        <AdaptiveDpr pixelated={false} />
        <fog attach="fog" args={["#06090d", 9, 22]} />
        <CameraRig interactive={interactive} preset={preset} />
        {geo && (
          <Suspense fallback={null}>
            <Terrain hf={geo.hf} interactive={interactive} onHover={emitHover} onPick={pick} />
            <Rivers hf={geo.hf} streams={geo.streams} />
            <Naryn hf={geo.hf} vectors={geo.vectors} />
            <Toktogul hf={geo.hf} vectors={geo.vectors} interactive={interactive} />
            <Regions hf={geo.hf} vectors={geo.vectors} interactive={interactive} />
            <LabelDeclutter />
            <PlaceLabels hf={geo.hf} meta={geo.meta} vectors={geo.vectors} />
            {geography.data && (
              <>
                <Gauge hf={geo.hf} lon={geography.data.gauge.lon} lat={geography.data.gauge.lat} />
                <Plants hf={geo.hf} plants={geography.data.plants} interactive={interactive} />
                {regions.data && <Flows hf={geo.hf} regions={regions.data.data.rows} plants={geography.data.plants} />}
              </>
            )}
          </Suspense>
        )}
      </Canvas>
    </div>
  );
}
