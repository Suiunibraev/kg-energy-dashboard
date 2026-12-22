/* Finishes the exported files for the phone, after `next build farmer-app` (npm run build:farmer-app):

   1. Copies the region borders the map draws. They are in the website's public folder, which this project does
      not have; the other files there belong to the energy pages.
   2. Renames the map's .mjs files to .js. Capacitor asks iOS for each file's type, and its own fallback table has
      no .mjs, so a phone that does not know the ending would refuse to run the map's worker and draw no fields. */
import { copyFileSync, existsSync, mkdirSync, readFileSync, readdirSync, renameSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const OUT = fileURLToPath(new URL("./out/", import.meta.url));
const MEDIA = "/_next/static/media/";

mkdirSync(path.join(OUT, "geo"), { recursive: true });
copyFileSync(fileURLToPath(new URL("../public/geo/vectors.json", import.meta.url)), path.join(OUT, "geo/vectors.json"));

const media = path.join(OUT, MEDIA);
const names = readdirSync(media).filter((n) => n.endsWith(".mjs"));
const packed = readdirSync(media).some((n) => /^maplibre-gl-worker\..*\.js$/.test(n));
if (packed && names.length) throw new Error("The files are only partly packed: run npm run build:farmer-app again.");
if (!packed && !names.some((n) => n.startsWith("maplibre-gl-worker."))) throw new Error("The map's worker file is not in the export: check farmer-app/pack.mjs against this Next.js or MapLibre version.");
const renamed = names.map((n) => [n, n.replace(/\.mjs$/, ".js")]);

let links = 0;
let left = 0;
for (const entry of readdirSync(OUT, { recursive: true })) {
  if (!/\.(html|js|mjs|json|txt)$/.test(entry)) continue;
  const file = path.join(OUT, entry);
  const before = readFileSync(file, "utf8");
  const after = renamed.reduce((s, [from, to]) => s.replaceAll(MEDIA + from, MEDIA + to), before);
  if (/\/_next\/static\/media\/[^"'`\s]*\.mjs/.test(after)) left += 1;
  if (after === before) continue;
  writeFileSync(file, after);
  links += 1;
}
if (!packed && !links) throw new Error("No page file refers to the map's .mjs files: check farmer-app/pack.mjs against this Next.js version.");
if (left) throw new Error(`${left} page files still refer to an .mjs file: check farmer-app/pack.mjs.`);
for (const [from, to] of renamed) {
  if (existsSync(path.join(media, to))) throw new Error(`${to} already exists`);
  renameSync(path.join(media, from), path.join(media, to));
}
console.log(packed ? "farmer app already packed: checked, nothing renamed" : `farmer app packed: region borders added, ${renamed.length} map files renamed to .js`);
