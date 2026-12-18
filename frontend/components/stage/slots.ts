"use client";

import { useSyncExternalStore } from "react";

export interface Slot { id: string; el: HTMLElement; preset: string; interactive: boolean; story: boolean }

let stack: Slot[] = [];
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());

export const slots = {
  push(s: Slot) {
    stack = [...stack.filter((x) => x.id !== s.id), s];
    emit();
  },
  update(id: string, patch: Partial<Slot>) {
    stack = stack.map((x) => (x.id === id ? { ...x, ...patch } : x));
    emit();
  },
  remove(id: string) {
    stack = stack.filter((x) => x.id !== id);
    emit();
  },
  subscribe(l: () => void) {
    listeners.add(l);
    return () => listeners.delete(l);
  },
  top: () => stack[stack.length - 1] ?? null,
};

export const useActiveSlot = () => useSyncExternalStore(slots.subscribe, slots.top, () => null);
