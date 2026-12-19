"use client";
/**
 * Locale store for My Land and field analysis. The choice persists in localStorage
 * ("dala.locale") and is mirrored on <html lang>. A module-level store (useSyncExternalStore)
 * instead of a context provider, so any component, including portalled overlays, can read it.
 * The server snapshot is always English; the stored choice applies right after hydration.
 */
import { useSyncExternalStore } from "react";
import { DEFAULT_LOCALE, INTL_TAG, isLocale, LOCALE_STORAGE_KEY, type Locale } from "./core";
import en, { type Messages } from "./en";
import ky from "./ky";
import ru from "./ru";
import { setFormatLocale } from "@/lib/land/format";

export * from "./core";
export type { Messages } from "./en";

export const MESSAGES: Record<Locale, Messages> = { en, ru, ky };

let current: Locale | null = null;
const listeners = new Set<() => void>();

function readStored(): Locale {
  try {
    const v = window.localStorage.getItem(LOCALE_STORAGE_KEY);
    return isLocale(v) ? v : DEFAULT_LOCALE;
  } catch {
    return DEFAULT_LOCALE; // storage blocked: still usable, just not persisted
  }
}

function apply(l: Locale) {
  current = l;
  setFormatLocale(l);
  if (typeof document !== "undefined") document.documentElement.lang = INTL_TAG[l].split("-")[0];
}

export function getLocale(): Locale {
  if (current === null) {
    if (typeof window === "undefined") return DEFAULT_LOCALE;
    apply(readStored());
  }
  return current as Locale;
}

export function setLocale(l: Locale) {
  if (!isLocale(l)) return;
  apply(l);
  try {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, l);
  } catch {
    /* not persisted; the choice still applies for this tab */
  }
  listeners.forEach((fn) => fn());
}

function subscribe(fn: () => void) {
  listeners.add(fn);
  const onStorage = (e: StorageEvent) => {
    if (e.key === LOCALE_STORAGE_KEY && isLocale(e.newValue) && e.newValue !== current) {
      apply(e.newValue);
      listeners.forEach((f) => f());
    }
  };
  window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(fn);
    window.removeEventListener("storage", onStorage);
  };
}

/** Test hook: forget the cached locale so the next read goes back to storage. */
export function resetLocaleForTests() {
  current = null;
  setFormatLocale(DEFAULT_LOCALE);
}

export function useLocale(): Locale {
  return useSyncExternalStore(subscribe, getLocale, () => DEFAULT_LOCALE);
}

export function useI18n(): { locale: Locale; t: Messages } {
  const locale = useLocale();
  return { locale, t: MESSAGES[locale] };
}
