"use client";

import { useFrame, useLoader, type ThreeEvent } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import * as THREE from "three";
import { BOUNDS, DEPTH, VSCALE, WIDTH, fromScene, sampleHeight, type HeightField } from "@/lib/geo";
import { runtime } from "./runtime";

const vert = /* glsl */ `
attribute float elev;
varying vec2 vUv;
varying float vElev;
void main() {
  vUv = uv;
  vElev = elev;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}`;

const frag = /* glsl */ `
uniform sampler2D tTerrain;
uniform sampler2D tData;
uniform float uTime, uSnow, uGlacier, uCrop, uTok, uContour, uDim, uLakes, uHover;
uniform vec4 uBounds; // W S E N
uniform vec2 uHoverLL;
varying vec2 vUv;
varying float vElev;

float gridLine(float v, float w) {
  float f = abs(fract(v - 0.5) - 0.5) / max(fwidth(v), 1e-5);
  return 1.0 - min(f / w, 1.0);
}

void main() {
  vec3 base = texture2D(tTerrain, vUv).rgb;
  vec4 d = texture2D(tData, vUv);
  float country = d.r;
  vec3 col = base;

  // contour lines from elevation: 250 m minor, 1000 m major
  float minor = gridLine(vElev / 250.0, 1.0);
  float major = gridLine(vElev / 1000.0, 1.2);
  col += vec3(0.55, 0.68, 0.78) * (minor * 0.05 + major * 0.11) * uContour * mix(0.3, 1.0, country);

  // snow above ~4000 m (illustrative shading) and Natural Earth glaciers (data)
  float lum = dot(base, vec3(0.299, 0.587, 0.114));
  float snow = smoothstep(3800.0, 4900.0, vElev) * uSnow * country;
  col = mix(col, vec3(0.80, 0.88, 0.94) * (0.55 + 1.1 * lum), snow * 0.7);
  col = mix(col, vec3(0.86, 0.96, 1.0), d.g * uGlacier * 0.55);

  // cropland (ESA WorldCover)
  col = mix(col, vec3(0.64, 0.79, 0.55) * (0.65 + 0.6 * lum), clamp(d.b * 1.3, 0.0, 1.0) * uCrop * 0.85);

  // water bodies: Toktogul ~1.0, other lakes ~0.55
  float tok = smoothstep(0.82, 0.96, d.a);
  float lake = smoothstep(0.35, 0.6, d.a) * (1.0 - tok);
  col = mix(col, vec3(0.05, 0.13, 0.19), lake * uLakes);
  float pulse = 0.5 + 0.5 * sin(uTime * 2.2);
  vec3 tokCol = mix(vec3(0.07, 0.24, 0.34), vec3(0.22, 0.74, 0.97), 0.3 + 0.55 * uTok * (0.6 + 0.4 * pulse));
  col = mix(col, tokCol, tok);

  // 1-degree graticule and half-degree ticks
  vec2 ll = vec2(mix(uBounds.x, uBounds.z, vUv.x), mix(uBounds.y, uBounds.w, vUv.y));
  float grat = max(gridLine(ll.x, 0.8), gridLine(ll.y, 0.8));
  col += vec3(0.5, 0.6, 0.7) * grat * 0.07;

  // hover crosshair ring
  if (uHover > 0.0) {
    float dist = length((ll - uHoverLL) * vec2(0.75, 1.0));
    float ring = 1.0 - smoothstep(0.0, fwidth(dist) * 1.5, abs(dist - 0.09));
    col += vec3(0.9, 0.95, 1.0) * ring * 0.6 * uHover;
  }

  col *= mix(uDim, 1.0, country);
  float edge = smoothstep(0.0, 0.07, vUv.x) * smoothstep(1.0, 0.93, vUv.x) * smoothstep(0.0, 0.14, vUv.y) * smoothstep(1.0, 0.86, vUv.y);
  gl_FragColor = vec4(col, edge);
}`;

export function Terrain({ hf, onHover, onPick, interactive }: { hf: HeightField; onHover?: (lon: number, lat: number, elev: number) => void; onPick?: (lon: number, lat: number, elev: number) => void; interactive: boolean }) {
  const [terrainTex, dataTex] = useLoader(THREE.TextureLoader, ["/geo/terrain.jpg", "/geo/data.png"]);
  useMemo(() => {
    for (const t of [terrainTex, dataTex]) {
      t.colorSpace = THREE.NoColorSpace;
      t.anisotropy = 4;
      t.needsUpdate = true;
    }
  }, [terrainTex, dataTex]);

  const geometry = useMemo(() => {
    const g = new THREE.PlaneGeometry(WIDTH, DEPTH, hf.w - 1, hf.h - 1);
    g.rotateX(-Math.PI / 2);
    const pos = g.attributes.position as THREE.BufferAttribute;
    const elev = new Float32Array(hf.w * hf.h);
    for (let i = 0; i < elev.length; i++) {
      elev[i] = hf.data[i];
      pos.setY(i, hf.data[i] * VSCALE);
    }
    g.setAttribute("elev", new THREE.BufferAttribute(elev, 1));
    g.computeVertexNormals();
    g.computeBoundingSphere();
    return g;
  }, [hf]);

  const material = useMemo(
    () =>
      new THREE.ShaderMaterial({
        vertexShader: vert,
        fragmentShader: frag,
        transparent: true,
        polygonOffset: true,
        polygonOffsetFactor: 1,
        polygonOffsetUnits: 1,
        uniforms: {
          tTerrain: { value: terrainTex },
          tData: { value: dataTex },
          uTime: { value: 0 },
          uSnow: { value: 0 },
          uGlacier: { value: 0 },
          uCrop: { value: 0 },
          uTok: { value: 0 },
          uContour: { value: 0.6 },
          uDim: { value: 0.5 },
          uLakes: { value: 1 },
          uHover: { value: 0 },
          uHoverLL: { value: new THREE.Vector2() },
          uBounds: { value: new THREE.Vector4(BOUNDS.W, BOUNDS.S, BOUNDS.E, BOUNDS.N) },
        },
      }),
    [terrainTex, dataTex],
  );
  const hoverTarget = useRef(0);

  useFrame(() => {
    const u = material.uniforms, L = runtime.layers;
    u.uTime.value = runtime.time;
    u.uSnow.value = L.snow;
    u.uGlacier.value = L.glacier;
    u.uCrop.value = L.cropland;
    u.uTok.value = L.toktogul;
    u.uContour.value = L.contour;
    u.uDim.value = L.dim;
    u.uHover.value += (hoverTarget.current - u.uHover.value) * 0.2;
  });

  const toLL = (e: ThreeEvent<PointerEvent | MouseEvent>) => {
    const [lon, lat] = fromScene(e.point.x, e.point.z);
    return [lon, lat, sampleHeight(hf, lon, lat)] as const;
  };

  return (
    <mesh
      geometry={geometry}
      material={material}
      renderOrder={0}
      onPointerMove={
        interactive
          ? (e) => {
              const [lon, lat, h] = toLL(e);
              material.uniforms.uHoverLL.value.set(lon, lat);
              hoverTarget.current = 1;
              onHover?.(lon, lat, h);
            }
          : undefined
      }
      onPointerOut={interactive ? () => { hoverTarget.current = 0; onHover?.(NaN, NaN, NaN); } : undefined}
      onClick={
        interactive
          ? (e) => {
              if (e.delta > 4) return; // a drag, not a click
              const [lon, lat, h] = toLL(e);
              onPick?.(lon, lat, h);
            }
          : undefined
      }
    />
  );
}
