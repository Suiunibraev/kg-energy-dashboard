"use client";

import { useEffect } from "react";
import { hydratePrefs } from "@/lib/store";

/** Applies the phone's reduced-motion setting, which the website does in its own Providers. */
export function Prefs() {
  useEffect(() => hydratePrefs(), []);
  return null;
}
