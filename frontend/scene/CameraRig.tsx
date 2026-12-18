"use client";

import { OrbitControls } from "@react-three/drei";
import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";
import { stage, useApp } from "@/lib/store";
import { toScene } from "@/lib/geo";
import { PRESETS, PRESET_LAYERS, STORY, ZERO, type Layers } from "./presets";
import { runtime } from "./runtime";

const smooth = (t: number) => t * t * (3 - 2 * t);

function storyLayers(p: number): Layers {
  const i = Math.max(0, Math.min(STORY.length - 1, Math.floor(p)));
  const j = Math.min(STORY.length - 1, i + 1);
  const f = smooth(Math.max(0, Math.min(1, p - i)));
  const a = { ...ZERO, ...STORY[i].layers }, b = { ...ZERO, ...STORY[j].layers };
  const out = { ...ZERO };
  (Object.keys(out) as (keyof Layers)[]).forEach((k) => (out[k] = a[k] + (b[k] - a[k]) * f));
  return out;
}

export function CameraRig({ interactive, preset }: { interactive: boolean; preset: string }) {
  const { camera, size } = useThree();
  // narrow (portrait) viewports need the camera further back to fit the country
  const fit = Math.pow(Math.max(1, 1.25 / (size.width / Math.max(1, size.height))), 0.8);
  const fitRef = useRef(fit);
  fitRef.current = fit;
  const controls = useRef<OrbitControlsImpl>(null);
  const layers = useApp((s) => s.layers);
  const selection = useApp((s) => s.selection);
  const reduced = useApp((s) => s.reducedMotion);
  const goal = useRef<{ pos: THREE.Vector3; target: THREE.Vector3 } | null>(null);
  const lookAt = useRef(new THREE.Vector3());

  const curves = useMemo(() => {
    const pos = new THREE.CatmullRomCurve3(STORY.map((c) => new THREE.Vector3(...c.shot.pos)), false, "centripetal");
    const tgt = new THREE.CatmullRomCurve3(STORY.map((c) => new THREE.Vector3(...c.shot.target)), false, "centripetal");
    return { pos, tgt };
  }, []);

  // New preset or focus: fly there.
  useEffect(() => {
    if (!interactive) return;
    const shot = PRESETS[preset] ?? PRESETS.national;
    goal.current = { pos: new THREE.Vector3(...shot.pos), target: new THREE.Vector3(...shot.target) };
  }, [interactive, preset]);

  const focus = useApp((s) => s.focus);
  useEffect(() => {
    if (!interactive || !focus) return;
    const { lon, lat, distance = 2.2 } = focus;
    const [x, z] = toScene(lon, lat);
    const target = new THREE.Vector3(x, 0.05, z);
    goal.current = { target, pos: target.clone().add(new THREE.Vector3(0.35 * distance, 0.75 * distance, 0.65 * distance)) };
  }, [interactive, focus]);

  useEffect(() => {
    const onReset = () => {
      const shot = PRESETS[preset] ?? PRESETS.national;
      goal.current = { pos: new THREE.Vector3(...shot.pos), target: new THREE.Vector3(...shot.target) };
    };
    window.addEventListener("kg:reset", onReset);
    return () => window.removeEventListener("kg:reset", onReset);
  }, [preset]);

  useEffect(() => {
    runtime.reduced = reduced;
  }, [reduced]);

  useFrame((_, dt) => {
    runtime.time += Math.min(dt, 0.05);
    const k = reduced ? 1 : 1 - Math.pow(0.0015, Math.min(dt, 0.05)); // frame-rate independent damping

    // ---- layers
    let target: Layers;
    if (!interactive) {
      target = storyLayers(stage.storyProgress);
    } else {
      target = { ...ZERO, contour: 0.55, dim: 0.45, labels: layers.labels ? 1 : 0 };
      if (layers.rivers) Object.assign(target, { rivers: 0.85, naryn: 0.9 });
      if (layers.reservoirs) target.toktogul = selection?.kind === "toktogul" ? 1 : 0.55;
      if (layers.glaciers) Object.assign(target, { glacier: 1, snow: 0.55 });
      if (layers.cropland) target.cropland = 1;
      if (layers.plants) target.plants = 1;
      if (layers.regions) target.regions = 1;
      const extra = PRESET_LAYERS[preset];
      if (extra) for (const [key, v] of Object.entries(extra) as [keyof Layers, number][]) {
        const gate: Partial<Record<keyof Layers, boolean>> = { plants: layers.plants, flows: layers.plants, regions: layers.regions, naryn: layers.rivers, rivers: layers.rivers, toktogul: layers.reservoirs, glacier: layers.glaciers, snow: layers.glaciers };
        if (gate[key] !== false) target[key] = Math.max(target[key], v);
      }
    }
    const L = runtime.layers;
    (Object.keys(L) as (keyof Layers)[]).forEach((key) => (L[key] += (target[key] - L[key]) * Math.min(1, k * 0.9)));

    // ---- camera
    if (!interactive) {
      const t = Math.max(0, Math.min(1, stage.storyProgress / (STORY.length - 1)));
      const tgt = curves.tgt.getPointAt(t);
      const pos = curves.pos.getPointAt(t).sub(tgt).multiplyScalar(fitRef.current).add(tgt);
      if (!reduced) {
        pos.x += stage.pointer.x * 0.18;
        pos.y += stage.pointer.y * 0.1;
      }
      camera.position.lerp(pos, k);
      lookAt.current.lerp(tgt, k);
      camera.lookAt(lookAt.current);
    } else if (goal.current && controls.current) {
      const c = controls.current;
      const goalPos = goal.current.pos.clone().sub(goal.current.target).multiplyScalar(fitRef.current).add(goal.current.target);
      camera.position.lerp(goalPos, k * 0.85);
      c.target.lerp(goal.current.target, k * 0.85);
      lookAt.current.copy(c.target);
      if (camera.position.distanceTo(goalPos) < 0.01 && c.target.distanceTo(goal.current.target) < 0.005) goal.current = null;
      c.update();
    }
  });

  if (!interactive) return null;
  return (
    <OrbitControls
      ref={controls}
      makeDefault
      enableDamping
      dampingFactor={0.08}
      minDistance={0.9}
      maxDistance={11}
      maxPolarAngle={Math.PI * 0.42}
      zoomSpeed={0.7}
      rotateSpeed={0.5}
      panSpeed={0.7}
      screenSpacePanning={false}
      target={lookAt.current}
      onStart={() => (goal.current = null)}
    />
  );
}
