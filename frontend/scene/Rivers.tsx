"use client";

import { Line } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import * as THREE from "three";
import type { Line2 } from "three-stdlib";
import { VSCALE, lines as featureLines, sampleHeight, toScene, type HeightField, type Streams, type Vectors } from "@/lib/geo";
import { runtime } from "./runtime";

const LIFT = 0.006;

const vert = /* glsl */ `
attribute float along;
attribute float area;
attribute float elev;
varying float vAlong;
varying float vArea;
varying float vElev;
void main() {
  vAlong = along; vArea = area; vElev = elev;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}`;
const frag = /* glsl */ `
uniform float uTime, uReveal, uMelt;
uniform vec3 uColor;
varying float vAlong;
varying float vArea;
varying float vElev;
void main() {
  // bigger rivers appear first as uReveal grows (area is log-normalised 0..1)
  float show = smoothstep(1.0 - uReveal * 1.05, 1.0 - uReveal * 1.05 + 0.15, vArea);
  if (show <= 0.001) discard;
  float flow = 0.5 + 0.5 * sin(vAlong * 90.0 - uTime * 3.0);
  float high = smoothstep(2600.0, 3600.0, vElev);
  float melt = uMelt * high * pow(flow, 3.0);
  float a = show * (0.18 + 0.55 * vArea) + melt * 0.9;
  gl_FragColor = vec4(uColor * (0.7 + 0.6 * vArea + melt), a);
}`;

/** Drainage network derived from the Copernicus DEM (illustrative river courses). */
export function Rivers({ hf, streams }: { hf: HeightField; streams: Streams }) {
  const { geometry, material } = useMemo(() => {
    const pos: number[] = [], along: number[] = [], area: number[] = [], elev: number[] = [];
    const maxA = Math.log(Math.max(...streams.streams.map((s) => s.a)));
    const minA = Math.log(streams.min_area_km2);
    for (const s of streams.streams) {
      const an = (Math.log(s.a) - minA) / (maxA - minA);
      let dist = 0;
      let prev: [number, number, number] | null = null;
      for (const [lon, lat] of s.c) {
        const h = sampleHeight(hf, lon, lat);
        const [x, z] = toScene(lon, lat);
        const p: [number, number, number] = [x, h * VSCALE + LIFT, z];
        if (prev) {
          const d = Math.hypot(p[0] - prev[0], p[2] - prev[2]);
          pos.push(...prev, ...p);
          along.push(dist, dist + d);
          dist += d;
          area.push(an, an);
          elev.push(prev[1] / VSCALE, h);
        }
        prev = p;
      }
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
    g.setAttribute("along", new THREE.Float32BufferAttribute(along, 1));
    g.setAttribute("area", new THREE.Float32BufferAttribute(area, 1));
    g.setAttribute("elev", new THREE.Float32BufferAttribute(elev, 1));
    const m = new THREE.ShaderMaterial({
      vertexShader: vert,
      fragmentShader: frag,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      uniforms: { uTime: { value: 0 }, uReveal: { value: 0 }, uMelt: { value: 0 }, uColor: { value: new THREE.Color("#38bdf8").convertLinearToSRGB() } },
    });
    return { geometry: g, material: m };
  }, [hf, streams]);

  useFrame(() => {
    material.uniforms.uTime.value = runtime.reduced ? 0 : runtime.time;
    material.uniforms.uReveal.value = runtime.layers.rivers;
    material.uniforms.uMelt.value = runtime.reduced ? 0 : runtime.layers.melt;
  });

  return <lineSegments geometry={geometry} material={material} renderOrder={2} />;
}

/** The Naryn (Natural Earth centreline), traced from its source downstream as the layer grows. */
export function Naryn({ hf, vectors }: { hf: HeightField; vectors: Vectors }) {
  const points = useMemo(() => {
    const parts = vectors.features.filter((f) => f.properties.kind === "river" && f.properties.name === "Naryn").flatMap(featureLines);
    // Join parts into one path flowing east -> west (source in the east).
    const all = parts.map((p) => (p[0][0] < p[p.length - 1][0] ? [...p].reverse() : p)).sort((a, b) => b[0][0] - a[0][0]);
    const path = all.flat();
    return path.map(([lon, lat]) => {
      const [x, z] = toScene(lon, lat);
      return new THREE.Vector3(x, sampleHeight(hf, lon, lat) * VSCALE + LIFT * 2, z);
    });
  }, [hf, vectors]);
  const length = useMemo(() => points.reduce((acc, p, i) => (i ? acc + p.distanceTo(points[i - 1]) : 0), 0), [points]);
  const glow = useRef<Line2>(null);
  const core = useRef<Line2>(null);

  useFrame(() => {
    const t = runtime.layers.naryn;
    for (const l of [glow.current, core.current]) {
      if (!l) continue;
      const m = l.material;
      // dash trick: a single dash of the full length revealed by offset
      m.dashOffset = length * (1 - t) ;
      m.opacity = Math.min(1, t * 3) * (l === glow.current ? 0.35 : 1);
      l.visible = t > 0.002;
    }
  });

  if (points.length < 2) return null;
  return (
    <group renderOrder={3}>
      <Line ref={glow} points={points} color="#38bdf8" lineWidth={7} transparent dashed dashSize={length} gapSize={length * 2} dashOffset={length} depthWrite={false} toneMapped={false} />
      <Line ref={core} points={points} color="#bae6fd" lineWidth={1.8} transparent dashed dashSize={length} gapSize={length * 2} dashOffset={length} depthWrite={false} toneMapped={false} />
    </group>
  );
}
