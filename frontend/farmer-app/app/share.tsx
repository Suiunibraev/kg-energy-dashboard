"use client";

import { useEffect } from "react";
import { Capacitor } from "@capacitor/core";
import { Directory, Encoding, Filesystem } from "@capacitor/filesystem";
import { Share } from "@capacitor/share";
import { type FileSaver, setFileSaver } from "@/lib/land/geojson";

/** Opens the phone's share window with the file, so the farmer can save it to Files or send it. */
const shareFile: FileSaver = async (filename, text) => {
  const file = { path: filename, directory: Directory.Cache };
  const { uri } = await Filesystem.writeFile({ ...file, data: text, encoding: Encoding.UTF8 });
  try {
    await Share.share({ files: [uri] });
    return true;
  } catch (e) {
    // The plugin's own words when the farmer closes the window without choosing anything.
    if ((e as { message?: unknown } | null)?.message === "Share canceled") return false;
    throw e;
  } finally {
    // The temporary copy holds field boundaries.
    await Filesystem.deleteFile(file).catch(() => undefined);
  }
};

/** A download link does nothing inside the phone app, so exports go through the share window there. */
export function ShareExports() {
  useEffect(() => {
    if (!Capacitor.isNativePlatform()) return;
    setFileSaver(shareFile);
    return () => setFileSaver(null);
  }, []);
  return null;
}
